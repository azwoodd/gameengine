#include "forge/store/FieldStore.hpp"

#include <sqlite3.h>

#include <chrono>

#include "forge/geo/Hash.hpp"

namespace forge::play {

namespace {

struct Stmt {
    sqlite3_stmt* s = nullptr;
    Stmt(sqlite3* db, const char* sql) { sqlite3_prepare_v2(db, sql, -1, &s, nullptr); }
    ~Stmt() { sqlite3_finalize(s); }
    Stmt(const Stmt&) = delete;
};
bool run(sqlite3* db, const std::string& sql) { return sqlite3_exec(db, sql.c_str(), nullptr, nullptr, nullptr) == SQLITE_OK; }
bool number(sqlite3* db, const char* sql, int64_t& out) {
    Stmt st(db, sql);
    if (!st.s || sqlite3_step(st.s) != SQLITE_ROW || sqlite3_column_type(st.s, 0) != SQLITE_INTEGER) return false;
    out = sqlite3_column_int64(st.s, 0);
    return true;
}
bool says(sqlite3* db, const char* sql, const std::string& want) {
    Stmt st(db, sql);
    if (!st.s || sqlite3_step(st.s) != SQLITE_ROW) return false;
    const unsigned char* t = sqlite3_column_text(st.s, 0);
    return t && want == reinterpret_cast<const char*>(t);
}

}  // namespace

std::unique_ptr<FieldStore> FieldStore::open(const std::filesystem::path& file, const std::string& identity, const LocalFrame& landing,
                                             const std::function<bool(const Change&, std::string&)>& replay, std::string& err) {
    std::unique_ptr<FieldStore> f(new FieldStore);
    f->landing_ = landing;
    auto no = [&](std::string why) { return err = std::move(why), std::unique_ptr<FieldStore>(); };
    const bool fresh = !std::filesystem::exists(file);
    const auto name = file.u8string();
    if (sqlite3_open_v2(reinterpret_cast<const char*>(name.c_str()), &f->db_, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOFOLLOW, nullptr) != SQLITE_OK)
        return no("the file cannot be opened");
    sqlite3* db = f->db_;
    sqlite3_db_config(db, SQLITE_DBCONFIG_DEFENSIVE, 1, nullptr);
    sqlite3_limit(db, SQLITE_LIMIT_LENGTH, 4 << 20);
    if (!run(db, "PRAGMA trusted_schema=OFF; PRAGMA locking_mode=EXCLUSIVE; PRAGMA synchronous=FULL; BEGIN EXCLUSIVE")) return no("the file is in use or is not a store");
    const std::string full = "field-v" + std::to_string(kVersion) + "/change-" + std::to_string(kChangeFormat) + "/" + identity;
    const uint64_t first = hash_bytes(full.data(), full.size(), 0x4649'454C'4453'544Full);  // "FIELDSTO"
    f->chain_ = first;
    if (fresh) {
        if (!run(db, "CREATE TABLE field(version INTEGER NOT NULL, identity TEXT NOT NULL, head INTEGER NOT NULL, chain INTEGER NOT NULL);"
                     "CREATE TABLE changes(seq INTEGER PRIMARY KEY, payload BLOB NOT NULL, chain INTEGER NOT NULL)"))
            return no("the store cannot be created");
        Stmt st(db, "INSERT INTO field VALUES(?,?,0,?)");
        sqlite3_bind_int(st.s, 1, kVersion);
        sqlite3_bind_text(st.s, 2, full.c_str(), -1, SQLITE_STATIC);
        sqlite3_bind_int64(st.s, 3, (int64_t)first);
        if (sqlite3_step(st.s) != SQLITE_DONE) return no("the store cannot be created");
    }
    int64_t n = 0, head = 0, chain = 0;
    if (!says(db, "PRAGMA quick_check", "ok")) return no("the file is damaged");
    if (!number(db, "SELECT count(*) FROM sqlite_schema WHERE type<>'table' OR name NOT IN ('field','changes')", n) || n) return no("the file holds something unknown");
    if (!number(db, "SELECT count(*) FROM field", n) || n != 1 || !number(db, "SELECT version FROM field", n)) return no("the file has no single header");
    if (n != kVersion) return no("the file was written by another version");
    if (!says(db, "SELECT identity FROM field", full)) return no("the file belongs to another world or other rules");
    if (!number(db, "SELECT head FROM field", head) || !number(db, "SELECT chain FROM field", chain)) return no("the header is damaged");
    {
        Stmt q(db, "SELECT seq, payload, chain FROM changes ORDER BY seq");
        int rc = SQLITE_ERROR;
        while (q.s && (rc = sqlite3_step(q.s)) == SQLITE_ROW) {
            const std::string at = "change " + std::to_string(f->seq_ + 1);
            const auto* data = static_cast<const uint8_t*>(sqlite3_column_blob(q.s, 1));
            const size_t size = (size_t)sqlite3_column_bytes(q.s, 1);
            if (sqlite3_column_int64(q.s, 0) != ++f->seq_ || sqlite3_column_type(q.s, 1) != SQLITE_BLOB || !data) return no(at + " is missing");
            f->chain_ = hash_bytes(data, size, f->chain_);
            if ((int64_t)f->chain_ != sqlite3_column_int64(q.s, 2)) return no(at + " is damaged");
            Change c;
            std::string why;
            if (!decode_change(data, size, landing, c)) return no(at + " cannot be read");
            if (!replay(c, why)) return no(at + " does not follow from the ones before it: " + why);
        }
        if (rc != SQLITE_DONE || f->seq_ != head || (int64_t)f->chain_ != chain) return no("the history is cut short");
    }
    if (!run(db, "COMMIT")) return no("the store cannot be written");
    f->written_ = f->seq_;
    f->thread_ = std::thread([p = f.get()] { p->writer(); });
    return f;
}

FieldStore::~FieldStore() {
    {
        std::lock_guard lock(mutex_);
        stop_ = true;
    }
    wake_.notify_one();
    if (thread_.joinable()) thread_.join();
    sqlite3_close(db_);
}

void FieldStore::set_fault(std::function<bool(int64_t)> f) {
    std::lock_guard lock(mutex_);
    fault_ = std::move(f);
}

bool FieldStore::enqueue(const Change& c) {
    std::vector<uint8_t> bytes = encode_change(c, landing_);
    std::lock_guard lock(mutex_);
    if (failed_ || pending_ >= kMostPending || bytes.empty()) return false;
    queue_.push_back(std::move(bytes));
    ++pending_;
    wake_.notify_one();
    return true;
}

bool FieldStore::flush(int milliseconds) {
    std::unique_lock lock(mutex_);
    idle_.wait_for(lock, std::chrono::milliseconds(milliseconds), [&] { return failed_ || pending_ == 0; });
    return !failed_ && pending_ == 0;
}

void FieldStore::writer() {
    for (;;) {
        std::deque<std::vector<uint8_t>> batch;
        std::function<bool(int64_t)> fault;
        {
            std::unique_lock lock(mutex_);
            wake_.wait(lock, [&] { return stop_ || !queue_.empty(); });
            if (queue_.empty()) return;
            batch.swap(queue_);
            fault = fault_;
        }
        uint64_t chain = chain_;
        int64_t seq = seq_;
        bool ok = run(db_, "BEGIN IMMEDIATE");
        for (const auto& bytes : batch) {
            if (!ok) break;
            chain = hash_bytes(bytes.data(), bytes.size(), chain);
            Stmt q(db_, "INSERT INTO changes VALUES(?,?,?)");
            sqlite3_bind_int64(q.s, 1, ++seq);
            sqlite3_bind_blob(q.s, 2, bytes.data(), (int)bytes.size(), SQLITE_STATIC);
            sqlite3_bind_int64(q.s, 3, (int64_t)chain);
            ok = !(fault && fault(seq)) && sqlite3_step(q.s) == SQLITE_DONE;
        }
        ok = ok && run(db_, "UPDATE field SET head=" + std::to_string(seq) + ", chain=" + std::to_string((int64_t)chain) + "; COMMIT");
        if (!ok) run(db_, "ROLLBACK");
        {
            std::lock_guard lock(mutex_);
            if (ok) chain_ = chain, seq_ = seq, written_ = seq, pending_ -= (int)batch.size();
            else failed_ = true;  // pending stays up: those changes are not on disk
        }
        idle_.notify_all();
        if (!ok) return;
    }
}

}  // namespace forge::play
