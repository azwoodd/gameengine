#include "forge/store/WorldStore.hpp"

#include <sqlite3.h>

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <map>

#include "forge/store/Ops.hpp"

namespace forge {

namespace fs = std::filesystem;

namespace {

constexpr int kEditLayerTerrain = 0;
constexpr int kRasterFormatCm16 = 1;  // int16 little-endian centimetres, 129 x 129, index j * 129 + i

struct Stmt {
    sqlite3_stmt* s = nullptr;
    ~Stmt() { sqlite3_finalize(s); }
};

// Saves may come from elsewhere: never assume a text column is non-NULL.
std::string col_text(sqlite3_stmt* s, int i) {
    const unsigned char* t = sqlite3_column_text(s, i);
    return t ? reinterpret_cast<const char*>(t) : std::string();
}

std::string utf8(const fs::path& p) {
    const auto u = p.u8string();
    return std::string(reinterpret_cast<const char*>(u.data()), u.size());
}

bool exec(sqlite3* db, const std::string& sql, std::string& err) {
    char* msg = nullptr;
    if (sqlite3_exec(db, sql.c_str(), nullptr, nullptr, &msg) == SQLITE_OK) return true;
    err = sql.substr(0, 80) + ": " + (msg ? msg : sqlite3_errmsg(db));
    sqlite3_free(msg);
    return false;
}

bool prepare(sqlite3* db, const char* sql, Stmt& st, std::string& err) {
    if (sqlite3_prepare_v2(db, sql, -1, &st.s, nullptr) == SQLITE_OK) return true;
    err = std::string(sql).substr(0, 80) + ": " + sqlite3_errmsg(db);
    return false;
}

bool query_int(sqlite3* db, const char* sql, int64_t& out, std::string& err) {
    Stmt st;
    if (!prepare(db, sql, st, err)) return false;
    if (sqlite3_step(st.s) != SQLITE_ROW) {
        err = std::string(sql) + ": " + sqlite3_errmsg(db);
        return false;
    }
    out = sqlite3_column_int64(st.s, 0);
    return true;
}

bool query_text(sqlite3* db, const char* sql, std::string& out, std::string& err) {
    Stmt st;
    if (!prepare(db, sql, st, err)) return false;
    if (sqlite3_step(st.s) != SQLITE_ROW) {
        err = std::string(sql) + ": " + sqlite3_errmsg(db);
        return false;
    }
    const unsigned char* t = sqlite3_column_text(st.s, 0);
    out = t ? reinterpret_cast<const char*>(t) : "";
    return true;
}

bool meta_get(sqlite3* db, const char* key, std::string& out, std::string& err) {
    Stmt st;
    if (!prepare(db, "SELECT value FROM meta WHERE key = ?", st, err)) return false;
    sqlite3_bind_text(st.s, 1, key, -1, SQLITE_STATIC);
    if (sqlite3_step(st.s) != SQLITE_ROW) {
        err = std::string("store has no meta '") + key + "'";
        return false;
    }
    out = col_text(st.s, 0);
    return true;
}

// The schema of an opened save must be exactly ours in the parts we rely on: required columns present
// and NOT NULL, and no triggers or views (which could run code on our writes).
bool check_schema(sqlite3* db, std::string& err) {
    std::string quick;
    if (!query_text(db, "PRAGMA quick_check", quick, err)) return false;
    if (quick != "ok") {
        err = "the save is damaged (quick_check: " + quick + ")";
        return false;
    }
    int64_t extra = 0;
    if (!query_int(db, "SELECT COUNT(*) FROM sqlite_schema WHERE type IN ('trigger', 'view')", extra, err)) return false;
    if (extra != 0) {
        err = "unexpected triggers or views in the save; refusing to open it";
        return false;
    }
    struct Required {
        const char* table;
        std::vector<const char*> columns;
    };
    const Required required[] = {{"meta", {"key", "value"}},
                                 {"pins", {"generator", "major", "minor"}},
                                 {"pin_history", {"generator", "new_major", "new_minor", "at_op"}},
                                 {"ops", {"op_type", "op_version", "payload", "state_after"}},
                                 {"field_edits", {"tile_key", "layer", "format", "data"}}};
    for (const Required& r : required) {
        Stmt st;
        if (!prepare(db, "SELECT name, \"notnull\" FROM pragma_table_info(?)", st, err)) return false;
        sqlite3_bind_text(st.s, 1, r.table, -1, SQLITE_STATIC);
        std::map<std::string, int> cols;
        while (sqlite3_step(st.s) == SQLITE_ROW) cols[col_text(st.s, 0)] = sqlite3_column_int(st.s, 1);
        for (const char* c : r.columns) {
            auto it = cols.find(c);
            if (it == cols.end() || it->second != 1) {
                err = std::string("save schema differs from WorldForge's: ") + r.table + "." + c + " missing or nullable";
                return false;
            }
        }
    }
    return true;
}

bool meta_set(sqlite3* db, const char* key, const std::string& value, std::string& err) {
    Stmt st;
    if (!prepare(db, "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", st, err)) return false;
    sqlite3_bind_text(st.s, 1, key, -1, SQLITE_STATIC);
    sqlite3_bind_text(st.s, 2, value.c_str(), -1, SQLITE_TRANSIENT);
    if (sqlite3_step(st.s) != SQLITE_DONE) {
        err = std::string("meta ") + key + ": " + sqlite3_errmsg(db);
        return false;
    }
    return true;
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
    // Hardening for files from untrusted sources (SQLite "defense against dark arts").
    sqlite3_db_config(db, SQLITE_DBCONFIG_DEFENSIVE, 1, nullptr);
    sqlite3_db_config(db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, 0, nullptr);
    // The store uses no triggers, views or foreign keys: switch them off for the connection so that a
    // crafted file cannot run actions on our writes whatever its schema says.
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

bool backup_db(sqlite3* src, const fs::path& dst, std::string& err) {
    if (fs::exists(dst)) {
        err = "backup target already exists: " + dst.string();
        return false;
    }
    sqlite3* out = nullptr;
    if (sqlite3_open_v2(utf8(dst).c_str(), &out, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nullptr) != SQLITE_OK) {
        err = "cannot create backup " + dst.string();
        sqlite3_close(out);
        return false;
    }
    sqlite3_backup* b = sqlite3_backup_init(out, "main", src, "main");
    int rc = SQLITE_ERROR;
    if (b) {
        rc = sqlite3_backup_step(b, -1);
        sqlite3_backup_finish(b);
    }
    const bool ok = rc == SQLITE_DONE && sqlite3_errcode(out) == SQLITE_OK;
    if (!ok) err = "backup to " + dst.string() + " failed: " + sqlite3_errmsg(out);
    sqlite3_close(out);
    return ok;
}

std::vector<Migration> all_migrations(const StoreConfig& cfg, std::string& err) {
    std::vector<Migration> m = builtin_migrations();
    m.insert(m.end(), cfg.extra_migrations.begin(), cfg.extra_migrations.end());
    for (size_t k = 0; k < m.size(); ++k) {
        const int expect_from = k == 0 ? 0 : m[k - 1].to;
        if (m[k].from != expect_from || m[k].to != m[k].from + 1) {
            err = "migration list is not a contiguous chain at v" + std::to_string(m[k].from);
            return {};
        }
    }
    return m;
}

bool run_migrations(sqlite3* db, const std::vector<Migration>& ms, int from, std::string& err) {
    for (const Migration& m : ms) {
        if (m.from < from) continue;
        std::string e;
        if (!exec(db, "BEGIN IMMEDIATE", e)) {
            err = "migration v" + std::to_string(m.from) + "->v" + std::to_string(m.to) + ": " + e;
            return false;
        }
        if (!exec(db, m.sql, e) || !exec(db, "PRAGMA user_version=" + std::to_string(m.to), e)) {
            std::string ignore;
            exec(db, "ROLLBACK", ignore);
            err = "migration v" + std::to_string(m.from) + "->v" + std::to_string(m.to) + " (" + m.description +
                  ") failed and was rolled back; the store is unchanged at v" + std::to_string(m.from) + ": " + e;
            return false;
        }
        if (!exec(db, "COMMIT", e)) {
            err = "migration commit: " + e;
            return false;
        }
    }
    return true;
}

bool read_rasters(sqlite3* db, EditSet& out, std::string& err) {
    Stmt st;
    if (!prepare(db, "SELECT tile_key, layer, format, data FROM field_edits ORDER BY tile_key, layer", st, err)) return false;
    int rc;
    while ((rc = sqlite3_step(st.s)) == SQLITE_ROW) {
        const uint64_t key = (uint64_t)sqlite3_column_int64(st.s, 0);
        const int layer = sqlite3_column_int(st.s, 1), format = sqlite3_column_int(st.s, 2);
        const int bytes = sqlite3_column_bytes(st.s, 3);
        // Unknown layers or formats are refused, never skipped: skipping would silently lose edits.
        if (layer != kEditLayerTerrain || format != kRasterFormatCm16 || bytes != kRasterSize * 2) {
            err = "unsupported edit row (layer " + std::to_string(layer) + ", format " + std::to_string(format) + ", " +
                  std::to_string(bytes) + " bytes); this build cannot load this save without losing data";
            return false;
        }
        Raster r((size_t)kRasterSize);
        std::memcpy(r.data(), sqlite3_column_blob(st.s, 3), (size_t)bytes);
        out.set(key, std::move(r));
    }
    if (rc != SQLITE_DONE) {
        err = std::string("reading edits: ") + sqlite3_errmsg(db);
        return false;
    }
    return true;
}

}  // namespace

const std::vector<Migration>& builtin_migrations() {
    static const std::vector<Migration> m = {
        {0, 1, "initial WorldForge store schema",
         "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;"
         "CREATE TABLE pins(generator TEXT PRIMARY KEY, major INTEGER NOT NULL, minor INTEGER NOT NULL) WITHOUT ROWID;"
         "CREATE TABLE pin_history(id INTEGER PRIMARY KEY, generator TEXT NOT NULL, old_major INTEGER, old_minor INTEGER,"
         " new_major INTEGER NOT NULL, new_minor INTEGER NOT NULL, at_op INTEGER NOT NULL,"
         " changed_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));"
         "CREATE TABLE ops(seq INTEGER PRIMARY KEY, op_type TEXT NOT NULL, op_version INTEGER NOT NULL,"
         " payload BLOB NOT NULL, state_after INTEGER NOT NULL,"
         " created_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));"
         "CREATE TABLE field_edits(tile_key INTEGER NOT NULL, layer INTEGER NOT NULL, format INTEGER NOT NULL,"
         " data BLOB NOT NULL, PRIMARY KEY(tile_key, layer)) WITHOUT ROWID;"},
    };
    return m;
}

std::unique_ptr<WorldStore> WorldStore::create(const fs::path& path, const StoreConfig& cfg, std::string& err) {
    if (fs::exists(path)) {
        err = "refusing to create over an existing file: " + path.string();
        return nullptr;
    }
    const std::vector<Migration> ms = all_migrations(cfg, err);
    if (ms.empty()) return nullptr;
    std::unique_ptr<WorldStore> s(new WorldStore());
    s->path_ = path;
    // A failed create removes the partial file so it can never be mistaken for a save.
    struct Abandon {
        std::unique_ptr<WorldStore>& s;
        fs::path path;
        ~Abandon() {
            if (!s) return;  // success: the store was moved to the caller
            sqlite3_close(s->db_);
            s->db_ = nullptr;
            std::error_code ec;
            for (const char* suffix : {"", "-wal", "-shm"}) fs::remove(path.string() + suffix, ec);
        }
    } abandon{s, path};
    s->db_ = open_db(path, true, err);
    if (!s->db_) return nullptr;
    if (!exec(s->db_, "PRAGMA application_id=" + std::to_string(kStoreApplicationId), err) ||
        !run_migrations(s->db_, ms, 0, err) || !exec(s->db_, "BEGIN IMMEDIATE", err))
        return nullptr;
    bool ok = meta_set(s->db_, "format", "worldforge.store", err) && meta_set(s->db_, "template_digest", cfg.template_digest, err) &&
              meta_set(s->db_, "world_seed", std::to_string(cfg.world_seed), err) && meta_set(s->db_, "state_hash", "0", err) &&
              meta_set(s->db_, "op_count", "0", err);
    for (const GeneratorPin& g : cfg.generators) {
        if (!ok) break;
        Stmt st, hist;
        ok = prepare(s->db_, "INSERT INTO pins(generator, major, minor) VALUES(?, ?, ?)", st, err) &&
             prepare(s->db_, "INSERT INTO pin_history(generator, new_major, new_minor, at_op) VALUES(?, ?, ?, 0)", hist, err);
        for (Stmt* p : {&st, &hist}) {
            if (!ok) break;
            sqlite3_bind_text(p->s, 1, g.name.c_str(), -1, SQLITE_TRANSIENT);
            sqlite3_bind_int(p->s, 2, g.major);
            sqlite3_bind_int(p->s, 3, g.minor);
            ok = sqlite3_step(p->s) == SQLITE_DONE;
            if (!ok) err = std::string("pinning ") + g.name + ": " + sqlite3_errmsg(s->db_);
        }
    }
    if (!ok || !exec(s->db_, "COMMIT", err)) return nullptr;
    if (!s->load(cfg, err)) return nullptr;
    return s;
}

std::unique_ptr<WorldStore> WorldStore::open(const fs::path& path, const StoreConfig& cfg, std::string& err) {
    if (!fs::is_regular_file(path)) {
        err = "no such store: " + path.string();
        return nullptr;
    }
    const std::vector<Migration> ms = all_migrations(cfg, err);
    if (ms.empty()) return nullptr;
    const int latest = ms.back().to;
    std::unique_ptr<WorldStore> s(new WorldStore());
    s->path_ = path;
    s->db_ = open_db(path, false, err);
    if (!s->db_) return nullptr;
    int64_t app = 0, version = 0;
    if (!query_int(s->db_, "PRAGMA application_id", app, err) || !query_int(s->db_, "PRAGMA user_version", version, err)) return nullptr;
    if ((uint32_t)app != kStoreApplicationId || version < 1) {
        err = path.string() + " is not a WorldForge store";
        return nullptr;
    }
    if (version > latest) {
        err = "store schema v" + std::to_string(version) + " is newer than this build supports (v" + std::to_string(latest) +
              "); open it with a newer build";
        return nullptr;
    }
    if (version < latest) {
        // Pre-migration backup: the rollback path if a migrated store turns out to be wrong.
        fs::path bak = path.string() + ".pre-v" + std::to_string(latest) + ".bak";
        for (int n = 1; fs::exists(bak); ++n) bak = path.string() + ".pre-v" + std::to_string(latest) + "." + std::to_string(n) + ".bak";
        if (!backup_db(s->db_, bak, err) || !run_migrations(s->db_, ms, (int)version, err)) return nullptr;
    }
    if (!s->load(cfg, err)) return nullptr;
    return s;
}

WorldStore::~WorldStore() { sqlite3_close(db_); }

bool WorldStore::load(const StoreConfig& cfg, std::string& err) {
    int64_t version = 0;
    if (!query_int(db_, "PRAGMA user_version", version, err) || !check_schema(db_, err)) return false;
    schema_version_ = (int)version;

    std::string digest;
    if (!meta_get(db_, "template_digest", digest, err)) return false;
    if (digest != cfg.template_digest) {
        err = "template digest mismatch: the save belongs to '" + digest + "', this world is '" + cfg.template_digest + "'";
        return false;
    }

    // Generator pins: decide everything before changing anything.
    std::vector<GeneratorPin> pinned;
    if (!read_pins(pinned, err)) return false;
    std::vector<std::pair<GeneratorPin, GeneratorPin>> upgrades;  // (old, new); old.major < 0 = newly pinned
    for (const GeneratorPin& p : pinned) {
        auto it = std::find_if(cfg.generators.begin(), cfg.generators.end(), [&](const GeneratorPin& g) { return g.name == p.name; });
        const std::string pv = std::to_string(p.major) + "." + std::to_string(p.minor);
        if (it == cfg.generators.end()) {
            err = "pinned generator '" + p.name + "' " + pv + " is not available in this build";
            return false;
        }
        const std::string cv = std::to_string(it->major) + "." + std::to_string(it->minor);
        if (it->major != p.major) {
            err = "generator '" + p.name + "' major version mismatch: the save is pinned to " + pv + ", this build has " + cv +
                  "; an explicit upgrade is required";
            return false;
        }
        if (it->minor < p.minor) {
            err = "generator '" + p.name + "' " + cv + " in this build is older than the save's pinned " + pv;
            return false;
        }
        if (it->minor > p.minor) upgrades.push_back({p, *it});
    }
    for (const GeneratorPin& g : cfg.generators)
        if (std::none_of(pinned.begin(), pinned.end(), [&](const GeneratorPin& p) { return p.name == g.name; }))
            upgrades.push_back({GeneratorPin{g.name, -1, -1}, g});

    // Truth: rasters, checked against the stored hash and the op log.
    EditSet edits;
    if (!read_rasters(db_, edits, err)) return false;
    std::string stored_hash, stored_count;
    if (!meta_get(db_, "state_hash", stored_hash, err) || !meta_get(db_, "op_count", stored_count, err)) return false;
    const uint64_t h = edits.state_hash();
    if (std::to_string(h) != stored_hash) {
        err = "state hash mismatch: stored " + stored_hash + ", rasters give " + std::to_string(h) + "; the store is damaged";
        return false;
    }
    int64_t n = 0, max_seq = 0, last_after = 0;
    if (!query_int(db_, "SELECT COUNT(*) FROM ops", n, err) || !query_int(db_, "SELECT COALESCE(MAX(seq), 0) FROM ops", max_seq, err) ||
        !query_int(db_, "SELECT COALESCE((SELECT state_after FROM ops ORDER BY seq DESC LIMIT 1), 0)", last_after, err))
        return false;
    if (std::to_string(n) != stored_count || max_seq != n || (n > 0 && (uint64_t)last_after != h)) {
        err = "op log inconsistent with the stored state (" + std::to_string(n) + " ops, meta says " + stored_count + ")";
        return false;
    }

    if (!upgrades.empty()) {
        if (!exec(db_, "BEGIN IMMEDIATE", err)) return false;
        for (auto& [old, now] : upgrades) {
            Stmt up, hist;
            bool ok = prepare(db_, "INSERT OR REPLACE INTO pins(generator, major, minor) VALUES(?, ?, ?)", up, err) &&
                      prepare(db_,
                              "INSERT INTO pin_history(generator, old_major, old_minor, new_major, new_minor, at_op) "
                              "VALUES(?, ?, ?, ?, ?, ?)",
                              hist, err);
            if (ok) {
                sqlite3_bind_text(up.s, 1, now.name.c_str(), -1, SQLITE_TRANSIENT);
                sqlite3_bind_int(up.s, 2, now.major);
                sqlite3_bind_int(up.s, 3, now.minor);
                sqlite3_bind_text(hist.s, 1, now.name.c_str(), -1, SQLITE_TRANSIENT);
                if (old.major < 0) sqlite3_bind_null(hist.s, 2), sqlite3_bind_null(hist.s, 3);
                else sqlite3_bind_int(hist.s, 2, old.major), sqlite3_bind_int(hist.s, 3, old.minor);
                sqlite3_bind_int(hist.s, 4, now.major);
                sqlite3_bind_int(hist.s, 5, now.minor);
                sqlite3_bind_int64(hist.s, 6, n);
                ok = sqlite3_step(up.s) == SQLITE_DONE && sqlite3_step(hist.s) == SQLITE_DONE;
                if (!ok) err = std::string("recording generator pin: ") + sqlite3_errmsg(db_);
            }
            if (!ok) {
                std::string ignore;
                exec(db_, "ROLLBACK", ignore);
                return false;
            }
        }
        if (!exec(db_, "COMMIT", err)) return false;
    }

    edits_ = std::move(edits);
    state_hash_ = h;
    op_count_ = n;
    return true;
}

bool WorldStore::commit_brush(const BrushOp& op, const HeightSource& base, std::string& err) {
    const std::map<uint64_t, Raster> changes = compute_brush(op, base, edits_);
    uint64_t next_hash = state_hash_;
    for (auto& [k, r] : changes) {
        if (const Raster* old = edits_.find(k)) next_hash -= EditSet::row_hash(k, *old);
        next_hash += EditSet::row_hash(k, r);
    }
    const std::vector<uint8_t> payload = encode_brush(op);

    if (!exec(db_, "BEGIN IMMEDIATE", err)) return false;
    fault(FaultPoint::AfterBegin);
    auto fail = [&](const std::string& what) {
        err = what + ": " + sqlite3_errmsg(db_);
        std::string ignore;
        exec(db_, "ROLLBACK", ignore);
        return false;
    };
    {
        Stmt st;
        if (!prepare(db_, "INSERT INTO ops(seq, op_type, op_version, payload, state_after) VALUES(?, ?, ?, ?, ?)", st, err))
            return fail("op row");
        sqlite3_bind_int64(st.s, 1, op_count_ + 1);
        sqlite3_bind_text(st.s, 2, kOpTerrainBrush, -1, SQLITE_STATIC);
        sqlite3_bind_int(st.s, 3, kOpTerrainBrushVersion);
        sqlite3_bind_blob(st.s, 4, payload.data(), (int)payload.size(), SQLITE_STATIC);
        sqlite3_bind_int64(st.s, 5, (int64_t)next_hash);
        if (sqlite3_step(st.s) != SQLITE_DONE) return fail("op row");
    }
    fault(FaultPoint::AfterOpRow);
    {
        Stmt st;
        if (!prepare(db_, "INSERT OR REPLACE INTO field_edits(tile_key, layer, format, data) VALUES(?, ?, ?, ?)", st, err))
            return fail("edit rows");
        for (auto& [k, r] : changes) {
            sqlite3_reset(st.s);
            sqlite3_bind_int64(st.s, 1, (int64_t)k);
            sqlite3_bind_int(st.s, 2, kEditLayerTerrain);
            sqlite3_bind_int(st.s, 3, kRasterFormatCm16);
            sqlite3_bind_blob(st.s, 4, r.data(), (int)(r.size() * sizeof(int16_t)), SQLITE_STATIC);
            if (sqlite3_step(st.s) != SQLITE_DONE) return fail("edit row");
        }
    }
    fault(FaultPoint::AfterRasters);
    if (!meta_set(db_, "state_hash", std::to_string(next_hash), err) || !meta_set(db_, "op_count", std::to_string(op_count_ + 1), err))
        return fail("meta");
    fault(FaultPoint::BeforeCommit);
    if (!exec(db_, "COMMIT", err)) return fail("commit");
    fault(FaultPoint::AfterCommit);

    apply_changes(edits_, changes);
    state_hash_ = next_hash;
    ++op_count_;
    return true;
}

bool WorldStore::read_ops(std::vector<StoredOp>& out, std::string& err) const {
    Stmt st;
    if (!prepare(db_, "SELECT seq, op_type, op_version, payload, state_after FROM ops ORDER BY seq", st, err)) return false;
    out.clear();
    int rc;
    while ((rc = sqlite3_step(st.s)) == SQLITE_ROW) {
        StoredOp o;
        o.seq = sqlite3_column_int64(st.s, 0);
        o.type = col_text(st.s, 1);
        o.version = sqlite3_column_int(st.s, 2);
        const auto* p = static_cast<const uint8_t*>(sqlite3_column_blob(st.s, 3));
        if (p) o.payload.assign(p, p + sqlite3_column_bytes(st.s, 3));
        o.state_after = (uint64_t)sqlite3_column_int64(st.s, 4);
        out.push_back(std::move(o));
    }
    if (rc != SQLITE_DONE) {
        err = std::string("reading ops: ") + sqlite3_errmsg(db_);
        return false;
    }
    return true;
}

bool WorldStore::read_pins(std::vector<GeneratorPin>& out, std::string& err) const {
    Stmt st;
    if (!prepare(db_, "SELECT generator, major, minor FROM pins ORDER BY generator", st, err)) return false;
    out.clear();
    while (sqlite3_step(st.s) == SQLITE_ROW)
        out.push_back({col_text(st.s, 0), sqlite3_column_int(st.s, 1), sqlite3_column_int(st.s, 2)});
    return true;
}

int64_t WorldStore::pin_history_count() const {
    int64_t n = -1;
    std::string err;
    query_int(db_, "SELECT COUNT(*) FROM pin_history WHERE old_major IS NOT NULL", n, err);
    return n;
}

bool WorldStore::verify(std::string& err) const {
    std::string ok;
    if (!query_text(db_, "PRAGMA integrity_check", ok, err)) return false;
    if (ok != "ok") {
        err = "integrity_check: " + ok;
        return false;
    }
    EditSet stored;
    if (!read_rasters(db_, stored, err)) return false;
    std::string meta_hash;
    if (!meta_get(db_, "state_hash", meta_hash, err)) return false;
    if (stored.state_hash() != state_hash_ || std::to_string(state_hash_) != meta_hash || stored.rasters() != edits_.rasters()) {
        err = "stored rasters, stored hash and live state disagree";
        return false;
    }
    return true;
}

bool WorldStore::backup_to(const fs::path& dst, std::string& err) const { return backup_db(db_, dst, err); }

bool WorldStore::checkpoint(std::string& err) {
    Stmt st;
    if (!prepare(db_, "PRAGMA wal_checkpoint(TRUNCATE)", st, err)) return false;
    if (sqlite3_step(st.s) != SQLITE_ROW || sqlite3_column_int(st.s, 0) != 0) {
        err = "checkpoint did not complete (database busy)";
        return false;
    }
    return true;
}

bool WorldStore::restore_backup(const fs::path& backup, const fs::path& target, std::string& err) {
    if (!fs::is_regular_file(backup)) {
        err = "no such backup: " + backup.string();
        return false;
    }
    std::error_code ec;
    for (const char* suffix : {"-wal", "-shm"}) {
        const fs::path side = target.string() + suffix;
        if (fs::exists(side) && !fs::remove(side, ec)) {
            err = "cannot remove " + side.string() + " (is the world still open?): " + ec.message();
            return false;
        }
    }
    const fs::path tmp = target.string() + ".restore-tmp";
    if (!fs::copy_file(backup, tmp, fs::copy_options::overwrite_existing, ec)) {
        err = "copying backup: " + ec.message();
        return false;
    }
    fs::rename(tmp, target, ec);  // replaces the old file in one step
    if (ec) {
        err = "replacing " + target.string() + ": " + ec.message();
        return false;
    }
    return true;
}

bool WorldStore::replay(const WorldStore& src, WorldStore& dst, const HeightSource& base, std::string& err) {
    if (dst.op_count() != 0) {
        err = "replay target is not empty";
        return false;
    }
    std::vector<StoredOp> ops;
    if (!src.read_ops(ops, err)) return false;
    for (const StoredOp& o : ops) {
        BrushOp op;
        if (o.type != kOpTerrainBrush || o.version != kOpTerrainBrushVersion || !decode_brush(o.payload.data(), o.payload.size(), op)) {
            err = "op " + std::to_string(o.seq) + ": unknown type or version '" + o.type + "' v" + std::to_string(o.version);
            return false;
        }
        if (!dst.commit_brush(op, base, err)) return false;
        if (dst.state_hash() != o.state_after) {
            err = "replay diverged at op " + std::to_string(o.seq);
            return false;
        }
    }
    return true;
}

}  // namespace forge
