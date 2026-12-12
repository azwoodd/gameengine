// TEST-ONLY experimental tree persistence (checkpoint 3). See TreeStore.hpp.
#include "TreeStore.hpp"

#include <sqlite3.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <set>

#include "forge/geo/Hash.hpp"

namespace treestore {

namespace fs = std::filesystem;
using clock_type = std::chrono::steady_clock;

namespace {

constexpr int64_t kApplicationId = 0x57465431;  // "WFT1": the test tree store, never a world save

const char* kSchemaSql =
    "CREATE TABLE meta(key TEXT PRIMARY KEY NOT NULL, value TEXT NOT NULL);"
    "CREATE TABLE ops(seq INTEGER PRIMARY KEY NOT NULL, op_uuid BLOB NOT NULL UNIQUE, op_type TEXT NOT NULL,"
    " op_version INTEGER NOT NULL, tick INTEGER NOT NULL, site INTEGER NOT NULL, payload BLOB NOT NULL,"
    " state_after TEXT NOT NULL);"
    "CREATE TABLE trees(site INTEGER PRIMARY KEY NOT NULL, record BLOB NOT NULL);"
    "CREATE TABLE actors(actor INTEGER PRIMARY KEY NOT NULL, record BLOB NOT NULL);"
    "CREATE TABLE upgrades(seq INTEGER PRIMARY KEY NOT NULL, at_op INTEGER NOT NULL, item TEXT NOT NULL,"
    " from_v TEXT NOT NULL, to_v TEXT NOT NULL);";

struct Stmt {
    sqlite3_stmt* s = nullptr;
    ~Stmt() { sqlite3_finalize(s); }
};

std::string utf8(const fs::path& p) {
    const auto u = p.u8string();
    return std::string(reinterpret_cast<const char*>(u.data()), u.size());
}
std::string col_text(sqlite3_stmt* s, int i) {
    const unsigned char* t = sqlite3_column_text(s, i);
    return t ? reinterpret_cast<const char*>(t) : std::string();
}
bool exec(sqlite3* db, const std::string& sql, std::string& err) {
    char* msg = nullptr;
    if (sqlite3_exec(db, sql.c_str(), nullptr, nullptr, &msg) == SQLITE_OK) return true;
    err = sql.substr(0, 60) + ": " + (msg ? msg : sqlite3_errmsg(db));
    sqlite3_free(msg);
    return false;
}
bool prepare(sqlite3* db, const char* sql, Stmt& st, std::string& err) {
    if (sqlite3_prepare_v2(db, sql, -1, &st.s, nullptr) == SQLITE_OK) return true;
    err = std::string(sql).substr(0, 60) + ": " + sqlite3_errmsg(db);
    return false;
}
bool query_int(sqlite3* db, const char* sql, int64_t& out, std::string& err) {
    Stmt st;
    if (!prepare(db, sql, st, err)) return false;
    if (sqlite3_step(st.s) != SQLITE_ROW) return err = std::string(sql) + ": " + sqlite3_errmsg(db), false;
    out = sqlite3_column_int64(st.s, 0);
    return true;
}
bool query_text(sqlite3* db, const char* sql, std::string& out, std::string& err) {
    Stmt st;
    if (!prepare(db, sql, st, err)) return false;
    if (sqlite3_step(st.s) != SQLITE_ROW) return err = std::string(sql) + ": " + sqlite3_errmsg(db), false;
    out = col_text(st.s, 0);
    return true;
}
bool meta_get(sqlite3* db, const char* key, std::string& out, std::string& err) {
    Stmt st;
    if (!prepare(db, "SELECT value FROM meta WHERE key = ?", st, err)) return false;
    sqlite3_bind_text(st.s, 1, key, -1, SQLITE_STATIC);
    if (sqlite3_step(st.s) != SQLITE_ROW) return err = std::string("tree store has no meta '") + key + "'", false;
    out = col_text(st.s, 0);
    return true;
}
bool meta_set(sqlite3* db, const char* key, const std::string& value, std::string& err) {
    Stmt st;
    if (!prepare(db, "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", st, err)) return false;
    sqlite3_bind_text(st.s, 1, key, -1, SQLITE_STATIC);
    sqlite3_bind_text(st.s, 2, value.c_str(), -1, SQLITE_TRANSIENT);
    if (sqlite3_step(st.s) != SQLITE_DONE) return err = std::string("meta ") + key + ": " + sqlite3_errmsg(db), false;
    return true;
}

std::string hex64(uint64_t v) {
    char b[24];
    std::snprintf(b, sizeof b, "%016llx", (unsigned long long)v);
    return b;
}
bool parse_hex64(const std::string& s, uint64_t& v) {
    if (s.size() != 16) return false;
    for (char c : s)
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    v = std::strtoull(s.c_str(), nullptr, 16);
    return true;
}
bool parse_int(const std::string& s, int64_t& v) {
    if (s.empty() || s.size() > 18) return false;
    for (char c : s)
        if (c < '0' || c > '9') return false;
    v = std::strtoll(s.c_str(), nullptr, 10);
    return true;
}
bool parse_version(const std::string& s, int64_t& major, int64_t& minor) {
    const size_t dot = s.find('.');
    return dot != std::string::npos && parse_int(s.substr(0, dot), major) && parse_int(s.substr(dot + 1), minor);
}
std::string version(int64_t major, int64_t minor) { return std::to_string(major) + "." + std::to_string(minor); }

bool blob_of(sqlite3_stmt* s, int col, const uint8_t*& data, size_t& size) {
    if (sqlite3_column_type(s, col) != SQLITE_BLOB) return false;
    data = static_cast<const uint8_t*>(sqlite3_column_blob(s, col));
    size = (size_t)sqlite3_column_bytes(s, col);
    return data != nullptr && size > 0;
}

sqlite3* open_db(const fs::path& path, bool create, std::string& err) {
    sqlite3* db = nullptr;
    const int flags = SQLITE_OPEN_READWRITE | (create ? SQLITE_OPEN_CREATE : 0);
    if (sqlite3_open_v2(utf8(path).c_str(), &db, flags, nullptr) != SQLITE_OK) {
        err = "cannot open " + path.string() + ": " + (db ? sqlite3_errmsg(db) : "out of memory");
        sqlite3_close(db);
        return nullptr;
    }
    sqlite3_busy_timeout(db, 5000);
    // The same hardening as the M1a WorldStore: the file may have been edited by anyone.
    sqlite3_db_config(db, SQLITE_DBCONFIG_DEFENSIVE, 1, nullptr);
    sqlite3_db_config(db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, 0, nullptr);
    sqlite3_db_config(db, SQLITE_DBCONFIG_ENABLE_TRIGGER, 0, nullptr);
    sqlite3_db_config(db, SQLITE_DBCONFIG_ENABLE_VIEW, 0, nullptr);
    std::string mode;
    if (!query_text(db, "PRAGMA journal_mode=WAL", mode, err) || mode != "wal" ||
        !exec(db, "PRAGMA synchronous=FULL; PRAGMA foreign_keys=OFF;", err)) {
        if (err.empty()) err = "cannot enable WAL journal (mode '" + mode + "')";
        err = path.string() + ": " + err;
        sqlite3_close(db);
        return nullptr;
    }
    return db;
}

bool check_schema(sqlite3* db, std::string& err) {
    std::string quick;
    if (!query_text(db, "PRAGMA quick_check", quick, err)) return false;
    if (quick != "ok") return err = "the tree store is damaged (quick_check: " + quick + ")", false;
    int64_t extra = 0;
    if (!query_int(db, "SELECT COUNT(*) FROM sqlite_schema WHERE type IN ('trigger', 'view')", extra, err)) return false;
    if (extra != 0) return err = "unexpected triggers or views in the tree store; refusing to open it", false;
    struct Required {
        const char* table;
        std::vector<const char*> columns;
    };
    const Required required[] = {{"meta", {"key", "value"}},
                                 {"ops", {"seq", "op_uuid", "op_type", "op_version", "tick", "site", "payload", "state_after"}},
                                 {"trees", {"site", "record"}},
                                 {"actors", {"actor", "record"}},
                                 {"upgrades", {"seq", "at_op", "item", "from_v", "to_v"}}};
    for (const Required& r : required) {
        Stmt st;
        if (!prepare(db, "SELECT name, \"notnull\" FROM pragma_table_info(?)", st, err)) return false;
        sqlite3_bind_text(st.s, 1, r.table, -1, SQLITE_STATIC);
        std::map<std::string, int> cols;
        while (sqlite3_step(st.s) == SQLITE_ROW) cols[col_text(st.s, 0)] = sqlite3_column_int(st.s, 1);
        for (const char* c : r.columns) {
            auto it = cols.find(c);
            // INTEGER PRIMARY KEY columns are rowid aliases and report notnull 0 unless declared; ours are.
            if (it == cols.end() || it->second != 1)
                return err = std::string("tree store schema differs: ") + r.table + "." + c + " missing or nullable", false;
        }
    }
    return true;
}

uint64_t op_context(const TreeOp& op, int64_t seq) {
    uint64_t h = hash_combine(0x54524545'4F504944ull, (uint64_t)seq);  // "TREEOPID"
    h = hash_combine(h, op.site);
    h = hash_combine(h, ((uint64_t)op.kind << 32) | op.actor);
    return hash_combine(h, op.ref);
}

}  // namespace

TreeStore::TreeStore(const Rules& rules, const std::vector<eco::TreeSite>& sites)
    : ids_(0, rules.tick_hz), shadow_(std::make_unique<TreeSim>(rules, sites, ids_)) {}

TreeStore::~TreeStore() { sqlite3_close(db_); }

uint64_t TreeStore::state_hash() const { return shadow_->state_hash(); }

std::unique_ptr<TreeStore> TreeStore::create(const fs::path& path, const Config& cfg, const Rules& rules,
                                             const std::vector<eco::TreeSite>& sites, std::string& err) {
    if (fs::exists(path)) return err = "tree store already exists: " + path.string(), nullptr;
    std::unique_ptr<TreeStore> s(new TreeStore(rules, sites));
    s->db_ = open_db(path, true, err);
    if (!s->db_) return nullptr;
    sqlite3* db = s->db_;
    std::string ignore;
    bool ok = exec(db, "PRAGMA application_id=" + std::to_string(kApplicationId), err) && exec(db, "BEGIN IMMEDIATE", err) &&
              exec(db, kSchemaSql, err) && meta_set(db, "application", "worldforge.trees.test", err) &&
              meta_set(db, "schema_major", std::to_string(cfg.schema_major), err) &&
              meta_set(db, "schema_minor", std::to_string(cfg.schema_minor), err) &&
              meta_set(db, "world_seed", hex64(cfg.world_seed), err) &&
              meta_set(db, (std::string("gen.") + kGenerator).c_str(), version(cfg.gen_major, cfg.gen_minor), err) &&
              meta_set(db, "state_hash", hex64(s->shadow_->state_hash()), err) && meta_set(db, "op_count", "0", err);
    if (!ok || !exec(db, "COMMIT", err)) {
        exec(db, "ROLLBACK", ignore);
        return nullptr;
    }
    return s;
}

std::unique_ptr<TreeStore> TreeStore::open(const fs::path& path, const Config& cfg, const Rules& rules,
                                           const std::vector<eco::TreeSite>& sites, TreeSim& sim, std::string& err,
                                           OpenStats* stats) {
    const auto t0 = clock_type::now();
    if (!fs::exists(path)) return err = "no tree store at " + path.string(), nullptr;
    std::unique_ptr<TreeStore> s(new TreeStore(rules, sites));
    s->db_ = open_db(path, false, err);
    if (!s->db_) return nullptr;
    sqlite3* db = s->db_;

    // 1. Identity, integrity and versions.
    int64_t app = 0;
    if (!query_int(db, "PRAGMA application_id", app, err)) return nullptr;
    if (app != kApplicationId) return err = "not a WorldForge test tree store (application_id " + std::to_string(app) + ")", nullptr;
    if (!check_schema(db, err)) return nullptr;
    std::string v;
    int64_t major = 0, minor = 0, gmajor = 0, gminor = 0, nops = 0;
    uint64_t seed = 0, committed = 0;
    const std::string gkey = std::string("gen.") + kGenerator;
    if (!meta_get(db, "schema_major", v, err)) return nullptr;
    if (!parse_int(v, major)) return err = "malformed schema_major '" + v + "'", nullptr;
    if (!meta_get(db, "schema_minor", v, err)) return nullptr;
    if (!parse_int(v, minor)) return err = "malformed schema_minor '" + v + "'", nullptr;
    if (major != cfg.schema_major)
        return err = "tree store schema " + version(major, minor) + " is incompatible with this build (major " +
                     std::to_string(cfg.schema_major) + ")",
               nullptr;
    if (minor > cfg.schema_minor)
        return err = "tree store schema " + version(major, minor) + " was written by a newer build (this build reads up to " +
                     version(cfg.schema_major, cfg.schema_minor) + ")",
               nullptr;
    if (!meta_get(db, "world_seed", v, err)) return nullptr;
    if (!parse_hex64(v, seed)) return err = "malformed world_seed '" + v + "'", nullptr;
    if (seed != cfg.world_seed) return err = "tree store belongs to another world seed (" + v + ")", nullptr;
    if (!meta_get(db, gkey.c_str(), v, err)) return nullptr;
    if (!parse_version(v, gmajor, gminor)) return err = "malformed generator pin '" + v + "'", nullptr;
    if (gmajor != cfg.gen_major)
        return err = std::string(kGenerator) + " " + v + " is pinned; this build generates major " + std::to_string(cfg.gen_major) +
                     " and its natural-site keys would not match",
               nullptr;
    if (gminor > cfg.gen_minor) return err = std::string(kGenerator) + " " + v + " is newer than this build's generator", nullptr;
    if (!meta_get(db, "state_hash", v, err)) return nullptr;
    if (!parse_hex64(v, committed)) return err = "malformed state_hash '" + v + "'", nullptr;
    if (!meta_get(db, "op_count", v, err)) return nullptr;
    if (!parse_int(v, nops)) return err = "malformed op_count '" + v + "'", nullptr;

    // 2. Replay the whole op log into the store's own state, checking every recorded hash. Replay reuses
    //    the logged ids and poses; it never mints.
    const auto t1 = clock_type::now();
    int64_t n = 0;
    {
        Stmt st;
        if (!prepare(db, "SELECT seq, op_uuid, op_type, op_version, tick, site, payload, state_after FROM ops ORDER BY seq", st, err))
            return nullptr;
        std::set<Uuid> seen;
        int rc;
        while ((rc = sqlite3_step(st.s)) == SQLITE_ROW) {
            ++n;
            const std::string at = "op " + std::to_string(n);
            if (sqlite3_column_int64(st.s, 0) != n) return err = at + ": the op log has a gap or is out of order", nullptr;
            const uint8_t* data = nullptr;
            size_t size = 0;
            Uuid id;
            if (!blob_of(st.s, 1, data, size) || size != 16) return err = at + ": malformed op uuid", nullptr;
            std::copy(data, data + 16, id.b.begin());
            if (!is_uuid7(id) || !seen.insert(id).second) return err = at + ": op uuid is not a unique UUIDv7", nullptr;
            if (sqlite3_column_int64(st.s, 3) != kTreeOpVersion)
                return err = at + ": op version " + std::to_string(sqlite3_column_int64(st.s, 3)) + " is unknown", nullptr;
            TreeOp op;
            if (!blob_of(st.s, 6, data, size) || !decode_op(data, size, op)) return err = at + ": malformed op payload", nullptr;
            if (col_text(st.s, 2) != op_name(op.kind) || sqlite3_column_int64(st.s, 4) != op.tick ||
                (uint64_t)sqlite3_column_int64(st.s, 5) != op.site)
                return err = at + ": op columns disagree with its payload", nullptr;
            std::string e;
            if (!s->shadow_->apply(op, e)) return err = at + " does not replay: " + e, nullptr;
            if (col_text(st.s, 7) != hex64(s->shadow_->state_hash()))
                return err = at + ": replayed state hash differs from the recorded one", nullptr;
        }
        if (rc != SQLITE_DONE) return err = std::string("reading the op log: ") + sqlite3_errmsg(db), nullptr;
    }
    if (n != nops) return err = "op_count " + std::to_string(nops) + " but the log holds " + std::to_string(n), nullptr;
    const auto t2 = clock_type::now();

    // 3. The materialised rows must decode, pass the simulation's own validation and equal the replay.
    std::vector<TreeRecord> records;
    std::vector<Actor> actors;
    int64_t tree_bytes = 0, actor_bytes = 0;
    {
        Stmt st;
        if (!prepare(db, "SELECT site, record FROM trees ORDER BY site", st, err)) return nullptr;
        while (sqlite3_step(st.s) == SQLITE_ROW) {
            const uint8_t* data = nullptr;
            size_t size = 0;
            TreeRecord r;
            if (!blob_of(st.s, 1, data, size) || !decode_record(data, size, r)) return err = "malformed tree record", nullptr;
            if ((uint64_t)sqlite3_column_int64(st.s, 0) != r.site) return err = "tree record filed under another site", nullptr;
            if (!sim.site(r.site)) return err = "tree record for a site this generator does not place", nullptr;
            tree_bytes += (int64_t)size;
            records.push_back(std::move(r));
        }
    }
    {
        Stmt st;
        if (!prepare(db, "SELECT actor, record FROM actors ORDER BY actor", st, err)) return nullptr;
        while (sqlite3_step(st.s) == SQLITE_ROW) {
            const uint8_t* data = nullptr;
            size_t size = 0;
            Actor a;
            if (!blob_of(st.s, 1, data, size) || !decode_actor(data, size, a)) return err = "malformed actor record", nullptr;
            if (sqlite3_column_int64(st.s, 0) != (int64_t)a.id) return err = "actor record filed under another id", nullptr;
            actor_bytes += (int64_t)size;
            actors.push_back(std::move(a));
        }
    }
    std::string e;
    if (!sim.load(records, actors, e)) return err = "materialised rows refused: " + e, nullptr;
    const uint64_t loaded = sim.state_hash();
    if (loaded != committed || loaded != s->shadow_->state_hash()) {
        std::string ignore;
        sim.load({}, {}, ignore);
        return err = loaded != committed ? "materialised rows do not match the committed state hash"
                                         : "materialised rows do not match the replayed op log",
               nullptr;
    }
    s->op_count_ = n;

    // 4. Same-major minor upgrades, in one transaction, recorded.
    bool upgraded = false;
    if (minor < cfg.schema_minor || gminor < cfg.gen_minor) {
        std::string ignore;
        bool ok = exec(db, "BEGIN IMMEDIATE", err);
        auto note = [&](const char* item, const std::string& from, const std::string& to) {
            Stmt st;
            if (!prepare(db, "INSERT INTO upgrades(at_op, item, from_v, to_v) VALUES(?, ?, ?, ?)", st, err)) return false;
            sqlite3_bind_int64(st.s, 1, n);
            sqlite3_bind_text(st.s, 2, item, -1, SQLITE_STATIC);
            sqlite3_bind_text(st.s, 3, from.c_str(), -1, SQLITE_TRANSIENT);
            sqlite3_bind_text(st.s, 4, to.c_str(), -1, SQLITE_TRANSIENT);
            return sqlite3_step(st.s) == SQLITE_DONE || (err = sqlite3_errmsg(db), false);
        };
        if (ok && minor < cfg.schema_minor)
            ok = note("schema", version(major, minor), version(cfg.schema_major, cfg.schema_minor)) &&
                 meta_set(db, "schema_minor", std::to_string(cfg.schema_minor), err);
        if (ok && gminor < cfg.gen_minor)
            ok = note(gkey.c_str(), version(gmajor, gminor), version(cfg.gen_major, cfg.gen_minor)) &&
                 meta_set(db, gkey.c_str(), version(cfg.gen_major, cfg.gen_minor), err);
        if (!ok || !exec(db, "COMMIT", err)) {
            exec(db, "ROLLBACK", ignore);
            sim.load({}, {}, ignore);
            err = "minor upgrade failed: " + err;
            return nullptr;
        }
        upgraded = true;
    }

    if (stats) {
        stats->open_ms = std::chrono::duration<double, std::milli>(clock_type::now() - t0).count();
        stats->replay_ms = std::chrono::duration<double, std::milli>(t2 - t1).count();
        stats->ops = n;
        stats->trees = records.size();
        stats->actors = actors.size();
        stats->tree_bytes = tree_bytes;
        stats->actor_bytes = actor_bytes;
        int64_t ob = 0;
        std::string ignore;
        query_int(db, "SELECT COALESCE(SUM(length(payload)) + SUM(length(op_uuid)) + SUM(length(state_after)), 0) FROM ops", ob, ignore);
        stats->op_bytes = ob;
        stats->upgraded_minor = upgraded;
    }
    return s;
}

bool TreeStore::commit(const TreeOp& op, std::string& err) {
    std::vector<TreeRecord> rs;
    std::vector<Actor> as;
    for (auto& [k, r] : shadow_->records()) rs.push_back(r);
    for (auto& [k, a] : shadow_->actors()) as.push_back(a);
    if (!shadow_->apply(op, err)) return false;  // refused: nothing written
    const int64_t seq = op_count_ + 1;
    const uint64_t after = shadow_->state_hash();
    const std::vector<uint8_t> payload = encode_op(op);
    const Uuid id = ids_.make(op_context(op, seq), op.tick);
    std::string e, ignore;
    bool ok = exec(db_, "BEGIN IMMEDIATE", e);
    if (ok) fault(Fault::AfterBegin);
    if (ok) {
        Stmt st;
        ok = prepare(db_, "INSERT INTO ops(seq, op_uuid, op_type, op_version, tick, site, payload, state_after) VALUES(?,?,?,?,?,?,?,?)",
                     st, e);
        if (ok) {
            const std::string h = hex64(after);
            sqlite3_bind_int64(st.s, 1, seq);
            sqlite3_bind_blob(st.s, 2, id.b.data(), 16, SQLITE_TRANSIENT);
            sqlite3_bind_text(st.s, 3, op_name(op.kind), -1, SQLITE_STATIC);
            sqlite3_bind_int64(st.s, 4, kTreeOpVersion);
            sqlite3_bind_int64(st.s, 5, op.tick);
            sqlite3_bind_int64(st.s, 6, (int64_t)op.site);
            sqlite3_bind_blob(st.s, 7, payload.data(), (int)payload.size(), SQLITE_TRANSIENT);
            sqlite3_bind_text(st.s, 8, h.c_str(), -1, SQLITE_TRANSIENT);
            ok = sqlite3_step(st.s) == SQLITE_DONE || (e = sqlite3_errmsg(db_), false);
        }
    }
    if (ok) fault(Fault::AfterOpRow);
    if (ok) {
        const std::vector<uint8_t> rec = encode_record(*shadow_->record(op.site));
        Stmt st;
        ok = prepare(db_, "INSERT OR REPLACE INTO trees(site, record) VALUES(?, ?)", st, e);
        if (ok) {
            sqlite3_bind_int64(st.s, 1, (int64_t)op.site);
            sqlite3_bind_blob(st.s, 2, rec.data(), (int)rec.size(), SQLITE_TRANSIENT);
            ok = sqlite3_step(st.s) == SQLITE_DONE || (e = sqlite3_errmsg(db_), false);
        }
    }
    if (ok && shadow_->actors().count(op.actor)) {
        const std::vector<uint8_t> rec = encode_actor(shadow_->actors().at(op.actor));
        Stmt st;
        ok = prepare(db_, "INSERT OR REPLACE INTO actors(actor, record) VALUES(?, ?)", st, e);
        if (ok) {
            sqlite3_bind_int64(st.s, 1, (int64_t)op.actor);
            sqlite3_bind_blob(st.s, 2, rec.data(), (int)rec.size(), SQLITE_TRANSIENT);
            ok = sqlite3_step(st.s) == SQLITE_DONE || (e = sqlite3_errmsg(db_), false);
        }
    }
    if (ok) fault(Fault::AfterRows);
    ok = ok && meta_set(db_, "state_hash", hex64(after), e) && meta_set(db_, "op_count", std::to_string(seq), e);
    if (ok) fault(Fault::BeforeCommit);
    ok = ok && exec(db_, "COMMIT", e);
    if (!ok) {
        exec(db_, "ROLLBACK", ignore);
        shadow_->load(rs, as, ignore);  // the store's state stays the committed one
        err = "tree store commit failed: " + e;
        return false;
    }
    fault(Fault::AfterCommit);
    op_count_ = seq;
    return true;
}

}  // namespace treestore
