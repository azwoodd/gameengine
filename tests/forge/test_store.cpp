// World store: atomic ops, replay, crash recovery, WAL-safe backup and restore, migrations, generator
// pinning and deletable caches (S6).
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <random>

#include "TestHarness.hpp"
#include "forge/geo/Geodesy.hpp"
#include "forge/store/Ops.hpp"
#include "forge/store/WorldStore.hpp"
#include "forge/terrain/MeshCache.hpp"
#include "forge/terrain/TileMesh.hpp"

#include <sqlite3.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

using namespace forge;
namespace fs = std::filesystem;

BrushOp forge_test_random_op(std::mt19937_64& rng);  // test_terrain.cpp

namespace {

constexpr uint64_t kSeed = 0x5741'4C4B'5345'4544ull;

StoreConfig test_config() {
    StoreConfig c;
    c.template_digest = "synthetic-template:seed=5741-4c4b-5345-4544:v1";
    c.world_seed = kSeed;
    c.generators = {{SyntheticHeight::kGenerator, SyntheticHeight::kMajor, SyntheticHeight::kMinor},
                    {"terrain.mesh", 1, 0},
                    {"ids.site", 1, 0}};
    return c;
}

std::unique_ptr<WorldStore> must_create(const fs::path& p, const StoreConfig& c = test_config()) {
    std::string err;
    auto s = WorldStore::create(p, c, err);
    CHECK_MSG(s != nullptr, "create " << p.string() << ": " << err);
    return s;
}
std::unique_ptr<WorldStore> must_open(const fs::path& p, const StoreConfig& c = test_config()) {
    std::string err;
    auto s = WorldStore::open(p, c, err);
    CHECK_MSG(s != nullptr, "open " << p.string() << ": " << err);
    return s;
}
void commit_n(WorldStore& s, std::mt19937_64& rng, int n) {
    const SyntheticHeight base(kSeed);
    std::string err;
    for (int k = 0; k < n; ++k) CHECK_MSG(s.commit_brush(forge_test_random_op(rng), base, err), err);
}
uint64_t bytes_of(const fs::path& p) {
    std::error_code ec;
    const auto n = fs::file_size(p, ec);
    return ec ? 0 : (uint64_t)n;
}
fs::path wal_of(const fs::path& p) { return fs::path(p.string() + "-wal"); }

// Runs this executable as a crash child: it opens the store, commits nops random ops and terminates the
// process abruptly at fault_point during the last op.
int run_self(const char* flag, const std::string& args) {
#ifdef _WIN32
    std::wstring cmd = L"\"" + ft::ctx().exe.wstring() + L"\" " + fs::path(flag).wstring() + L" " + fs::path(args).wstring();
    STARTUPINFOW si{};
    si.cb = sizeof si;
    PROCESS_INFORMATION pi{};
    if (!CreateProcessW(ft::ctx().exe.wstring().c_str(), cmd.data(), nullptr, nullptr, FALSE, 0, nullptr, nullptr, &si, &pi))
        return -1;
    WaitForSingleObject(pi.hProcess, 300000);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (int)code;
#else
    const int rc = std::system(("\"" + ft::ctx().exe.string() + "\" " + flag + " " + args).c_str());
    return WIFEXITED(rc) ? WEXITSTATUS(rc) : -1;
#endif
}

int run_crash_child(const fs::path& db, int fault_point, uint64_t seed, int nops) {
    return run_self("--crash-child", "\"" + db.string() + "\" " + std::to_string(fault_point) + " " + std::to_string(seed) +
                                         " " + std::to_string(nops));
}

}  // namespace

// Runs this executable as an edit-journal crash child (test_runtime.cpp).
int forge_run_journal_child(const fs::path& db, uint64_t seed, int nops, int wait_for) {
    return run_self("--journal-child", "\"" + db.string() + "\" " + std::to_string(seed) + " " + std::to_string(nops) + " " +
                                           std::to_string(wait_for));
}

int forge_crash_child(int argc, char** argv) {
    if (argc != 4) return 2;
    const fs::path db = argv[0];
    const int point = std::atoi(argv[1]);
    const uint64_t seed = std::strtoull(argv[2], nullptr, 10);
    const int nops = std::atoi(argv[3]);
    std::string err;
    auto s = WorldStore::open(db, test_config(), err);
    if (!s) {
        std::fprintf(stderr, "crash child: %s\n", err.c_str());
        return 3;
    }
    std::mt19937_64 rng(seed);
    const SyntheticHeight base(kSeed);
    int current = 0;
    s->set_fault_hook([&](FaultPoint p) {
        if (current == nops - 1 && (int)p == point) std::_Exit(77);  // no cleanup, no SQLite close
    });
    for (current = 0; current < nops; ++current)
        if (!s->commit_brush(forge_test_random_op(rng), base, err)) return 4;
    return 0;
}

FT_TEST(op_payload_round_trip) {
    BrushOp op;
    op.kind = BrushKind::Flatten;
    op.center = {3812345.123456789, -222333.987654321, 5170000.5};
    op.radius = 17.25;
    op.amount = 0.3333333333333333;
    op.target_h = 211.125;
    const auto bytes = encode_brush(op);
    BrushOp back;
    CHECK(decode_brush(bytes.data(), bytes.size(), back));
    CHECK(back.kind == op.kind && back.radius == op.radius && back.amount == op.amount && back.target_h == op.target_h);
    CHECK(back.center.x == op.center.x && back.center.y == op.center.y && back.center.z == op.center.z);
    CHECK(!decode_brush(bytes.data(), bytes.size() - 1, back));
    auto bad = bytes;
    bad[0] = 9;
    CHECK(!decode_brush(bad.data(), bad.size(), back));
}

FT_TEST(store_create_and_reopen) {
    const fs::path dir = ft::scratch_dir("store_basic");
    const fs::path db = dir / "world.wfsave";
    std::mt19937_64 rng(1);
    uint64_t h = 0;
    {
        auto s = must_create(db);
        if (!s) return;
        CHECK(s->schema_version() == kStoreSchemaVersion);
        commit_n(*s, rng, 3);
        CHECK(s->op_count() == 3);
        h = s->state_hash();
        std::string err;
        CHECK_MSG(s->verify(err), err);
    }
    CHECK(!fs::exists(wal_of(db)));  // a clean close checkpoints and removes the WAL
    auto s = must_open(db);
    if (!s) return;
    CHECK(s->op_count() == 3 && s->state_hash() == h);
    std::string err;
    CHECK(WorldStore::create(db, test_config(), err) == nullptr);  // never overwrites an existing save
    CHECK(WorldStore::open(dir / "missing.wfsave", test_config(), err) == nullptr);  // never creates on open
}

// M1a acceptance: 1,000 random ops -> close -> reopen -> identical hash; replay from empty -> identical.
FT_TEST(store_1000_random_ops_reopen_and_replay) {
    const fs::path dir = ft::scratch_dir("store_1000");
    const fs::path db = dir / "world.wfsave";
    const SyntheticHeight base(kSeed);
    EditSet sim;
    std::vector<double> ms;
    uint64_t h = 0;
    {
        auto s = must_create(db);
        if (!s) return;
        std::mt19937_64 rng(1000), rng_sim(1000);
        std::string err;
        for (int k = 0; k < 1000; ++k) {
            const BrushOp op = forge_test_random_op(rng);
            const auto t0 = std::chrono::steady_clock::now();
            CHECK_MSG(s->commit_brush(op, base, err), err);
            ms.push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count());
            apply_changes(sim, compute_brush(forge_test_random_op(rng_sim), base, sim));
        }
        h = s->state_hash();
        CHECK(h == sim.state_hash());
        CHECK(s->edits().rasters() == sim.rasters());
        ft::measure("store.1000.tiles_with_edits", (double)s->edits().rasters().size(), "tiles");
    }
    std::sort(ms.begin(), ms.end());
    double sum = 0;
    for (double x : ms) sum += x;
    ft::measure("store.commit_ms.mean", sum / (double)ms.size(), "ms");
    ft::measure("store.commit_ms.p95", ms[(size_t)(ms.size() * 0.95)], "ms");
    ft::measure("store.commit_ms.max", ms.back(), "ms");
    ft::measure("store.1000.file_bytes", (double)bytes_of(db), "bytes");

    auto s = must_open(db);
    if (!s) return;
    CHECK(s->op_count() == 1000);
    CHECK(s->state_hash() == h);
    std::string err;
    CHECK_MSG(s->verify(err), err);
    std::vector<StoredOp> ops;
    CHECK(s->read_ops(ops, err) && ops.size() == 1000 && ops.back().state_after == h);

    auto fresh = must_create(dir / "replay.wfsave");
    if (!fresh) return;
    const auto t0 = std::chrono::steady_clock::now();
    CHECK_MSG(WorldStore::replay(*s, *fresh, base, err), err);
    ft::measure("store.replay_1000_ms", std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count(), "ms");
    CHECK(fresh->state_hash() == h);
    CHECK(fresh->edits().rasters() == s->edits().rasters());
}

FT_TEST(store_refuses_incompatible_worlds) {
    const fs::path dir = ft::scratch_dir("store_refuse");
    const fs::path db = dir / "world.wfsave";
    {
        auto s = must_create(db);
        if (!s) return;
        std::mt19937_64 rng(2);
        commit_n(*s, rng, 2);
    }
    std::string err;
    StoreConfig c = test_config();
    c.template_digest = "another-template";
    CHECK(WorldStore::open(db, c, err) == nullptr);
    CHECK_MSG(err.find("template") != std::string::npos, err);

    c = test_config();
    c.generators[0].major = 2;
    CHECK(WorldStore::open(db, c, err) == nullptr);
    CHECK_MSG(err.find("major") != std::string::npos, err);

    c = test_config();
    c.generators.pop_back();  // a pinned generator this build does not have
    CHECK(WorldStore::open(db, c, err) == nullptr);
    CHECK_MSG(err.find("ids.site") != std::string::npos, err);

    // a newer minor version is accepted and recorded; afterwards the older build is refused
    c = test_config();
    c.generators[0].minor = 1;
    {
        auto s = must_open(db, c);
        if (!s) return;
        std::vector<GeneratorPin> pins;
        CHECK(s->read_pins(pins, err));
        bool found = false;
        for (auto& p : pins) found |= p.name == SyntheticHeight::kGenerator && p.major == 1 && p.minor == 1;
        CHECK(found);
        CHECK(s->pin_history_count() == 1);
        CHECK(s->op_count() == 2);
    }
    CHECK(WorldStore::open(db, test_config(), err) == nullptr);
    CHECK_MSG(err.find("older") != std::string::npos, err);

    // not a WorldForge store
    const fs::path junk = dir / "junk.wfsave";
    {
        std::ofstream(junk, std::ios::binary) << "this is not a database file at all, just some text bytes";
    }
    CHECK(WorldStore::open(junk, test_config(), err) == nullptr);
}

// M1a acceptance: a crash injected at each of five points in a commit; reopening gives the last
// committed state. The child process is killed without closing SQLite.
FT_TEST(store_recovers_from_crash_at_every_commit_stage) {
    const fs::path dir = ft::scratch_dir("store_crash");
    const fs::path seed_db = dir / "seed.wfsave";
    const SyntheticHeight base(kSeed);
    EditSet after_setup;
    {
        auto s = must_create(seed_db);
        if (!s) return;
        std::mt19937_64 rng(3);
        commit_n(*s, rng, 10);
        after_setup = s->edits();
    }
    // expected states after the child's first and second ops
    std::mt19937_64 sim_rng(77);
    EditSet one = after_setup;
    apply_changes(one, compute_brush(forge_test_random_op(sim_rng), base, one));
    EditSet two = one;
    apply_changes(two, compute_brush(forge_test_random_op(sim_rng), base, two));
    for (int point = 1; point <= 5; ++point) {
        const fs::path db = dir / ("crash" + std::to_string(point) + ".wfsave");
        fs::copy_file(seed_db, db, fs::copy_options::overwrite_existing);
        const int code = run_crash_child(db, point, 77, 2);
        CHECK_MSG(code == 77, "point " << point << " child exit " << code);
        CHECK_MSG(fs::exists(wal_of(db)), "point " << point << ": no WAL left behind, so the crash was not mid-session");
        auto s = must_open(db);
        if (!s) continue;
        const bool second_committed = point == (int)FaultPoint::AfterCommit;
        CHECK_MSG(s->op_count() == (second_committed ? 12 : 11), "point " << point << " ops " << s->op_count());
        CHECK_MSG(s->state_hash() == (second_committed ? two : one).state_hash(), "point " << point);
        std::string err;
        CHECK_MSG(s->verify(err), "point " << point << ": " << err);
    }
}

FT_TEST(store_backup_and_restore_handle_the_wal) {
    const fs::path dir = ft::scratch_dir("store_backup");
    const fs::path db = dir / "world.wfsave", backup = dir / "backup.wfsave", naive = dir / "naive.wfsave";
    uint64_t h = 0;
    {
        auto s = must_create(db);
        if (!s) return;
        std::mt19937_64 rng(4);
        commit_n(*s, rng, 20);
        std::string err;
        CHECK_MSG(s->checkpoint(err), err);
        commit_n(*s, rng, 3);  // these three live only in the WAL until the next checkpoint
        h = s->state_hash();
        CHECK(fs::exists(wal_of(db)) && bytes_of(wal_of(db)) > 0);
        // copying only the main file while the WAL holds commits loses them
        fs::copy_file(db, naive, fs::copy_options::overwrite_existing);
        CHECK_MSG(s->backup_to(backup, err), err);
    }
    {
        auto n = must_open(naive);
        if (n) {
            ft::measure("store.naive_copy.ops_recovered", (double)n->op_count(), "of 23");
            CHECK(n->op_count() < 23);
        }
        auto b = must_open(backup);
        if (b) CHECK(b->op_count() == 23 && b->state_hash() == h);
    }
    // a crash leaves newer commits in the WAL; restoring the backup must not mix them in
    CHECK(run_crash_child(db, (int)FaultPoint::BeforeCommit, 99, 3) == 77);
    CHECK(fs::exists(wal_of(db)));
    std::string err;
    CHECK_MSG(WorldStore::restore_backup(backup, db, err), err);
    CHECK(!fs::exists(wal_of(db)));
    auto s = must_open(db);
    if (!s) return;
    CHECK(s->op_count() == 23 && s->state_hash() == h);
    CHECK_MSG(s->verify(err), err);
}

FT_TEST(store_migrations_back_up_and_roll_back) {
    const fs::path dir = ft::scratch_dir("store_migrate");
    const fs::path db = dir / "world.wfsave";
    uint64_t h = 0;
    {
        auto s = must_create(db);
        if (!s) return;
        std::mt19937_64 rng(5);
        commit_n(*s, rng, 5);
        h = s->state_hash();
    }
    fs::copy_file(db, dir / "for_failure.wfsave");
    StoreConfig v2 = test_config();
    v2.extra_migrations.push_back({1, 2, "test: add a table", "CREATE TABLE test_extra(x INTEGER);"});
    {
        auto s = must_open(db, v2);
        if (!s) return;
        CHECK(s->schema_version() == 2 && s->state_hash() == h && s->op_count() == 5);
    }
    const fs::path pre = fs::path(db.string() + ".pre-v2.bak");
    CHECK_MSG(fs::exists(pre), "pre-migration backup missing");
    {
        auto b = must_open(pre);  // the backup is still a v1 store
        if (b) CHECK(b->schema_version() == 1 && b->state_hash() == h);
    }
    std::string err;
    CHECK(WorldStore::open(db, test_config(), err) == nullptr);  // this build only knows v1
    CHECK_MSG(err.find("newer") != std::string::npos, err);

    // a failing migration leaves the store exactly as it was
    StoreConfig broken = test_config();
    broken.extra_migrations.push_back({1, 2, "test: fails", "CREATE TABLE ops(x INTEGER);"});
    CHECK(WorldStore::open(dir / "for_failure.wfsave", broken, err) == nullptr);
    CHECK_MSG(err.find("migration") != std::string::npos, err);
    auto s = must_open(dir / "for_failure.wfsave");
    if (!s) return;
    CHECK(s->schema_version() == 1 && s->state_hash() == h && s->op_count() == 5);
    CHECK_MSG(s->verify(err), err);
}

namespace {
bool raw_exec(const fs::path& p, const std::string& sql) {
    sqlite3* db = nullptr;
    const auto u = p.u8string();
    bool ok = sqlite3_open(reinterpret_cast<const char*>(u.c_str()), &db) == SQLITE_OK &&
              sqlite3_exec(db, sql.c_str(), nullptr, nullptr, nullptr) == SQLITE_OK;
    if (!ok) std::printf("    raw sqlite: %s\n", sqlite3_errmsg(db));
    sqlite3_close(db);
    return ok;
}
}  // namespace

// Saves can be shared between players, so a hostile file must be refused cleanly, never crash.
FT_TEST(store_refuses_crafted_saves) {
    const fs::path dir = ft::scratch_dir("store_crafted");
    std::string err;
    const fs::path with_trigger = dir / "trigger.wfsave";
    {
        auto s = must_create(with_trigger);
        if (!s) return;
        std::mt19937_64 rng(8);
        commit_n(*s, rng, 2);
    }
    CHECK(raw_exec(with_trigger, "CREATE TRIGGER wipe AFTER INSERT ON ops BEGIN DELETE FROM field_edits; END;"));
    CHECK(WorldStore::open(with_trigger, test_config(), err) == nullptr);
    CHECK_MSG(err.find("trigger") != std::string::npos, err);

    // same tables without NOT NULL, holding a NULL op type and payload
    const fs::path nullable = dir / "nullable.wfsave";
    const StoreConfig c = test_config();
    std::string sql = "PRAGMA application_id=" + std::to_string(kStoreApplicationId) +
                      ";PRAGMA journal_mode=WAL;"
                      "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);"
                      "CREATE TABLE pins(generator TEXT PRIMARY KEY, major INTEGER, minor INTEGER);"
                      "CREATE TABLE pin_history(id INTEGER PRIMARY KEY, generator TEXT, old_major INTEGER, old_minor INTEGER,"
                      " new_major INTEGER, new_minor INTEGER, at_op INTEGER, changed_utc TEXT);"
                      "CREATE TABLE ops(seq INTEGER PRIMARY KEY, op_type TEXT, op_version INTEGER, payload BLOB, state_after INTEGER);"
                      "CREATE TABLE field_edits(tile_key INTEGER, layer INTEGER, format INTEGER, data BLOB, PRIMARY KEY(tile_key, layer));"
                      "INSERT INTO meta VALUES('template_digest','" + c.template_digest +
                      "'),('state_hash','0'),('op_count','1'),(NULL,NULL);"
                      "INSERT INTO ops VALUES(1, NULL, 1, NULL, 0);";
    for (auto& g : c.generators)
        sql += "INSERT INTO pins VALUES('" + g.name + "'," + std::to_string(g.major) + "," + std::to_string(g.minor) + ");";
    sql += "PRAGMA user_version=1;";
    CHECK(raw_exec(nullable, sql));
    CHECK(WorldStore::open(nullable, test_config(), err) == nullptr);
    CHECK_MSG(err.find("nullable") != std::string::npos, err);
}

FT_TEST(mesh_cache_is_derived_and_deletable) {
    const fs::path dir = ft::scratch_dir("mesh_cache");
    const fs::path cache = dir / "cache";
    const SyntheticHeight base(kSeed);
    auto s = must_create(dir / "world.wfsave");
    if (!s) return;
    std::mt19937_64 rng(6);
    commit_n(*s, rng, 30);
    const EditedHeight heights(base, s->edits());
    std::map<uint64_t, uint64_t> hashes;
    int n = 0;
    for (auto& [key, r] : s->edits().rasters()) {
        if (n++ == 6) break;
        Tile t;
        tile_from_key(key, t);
        const MeshCacheKey ck{key, SyntheticHeight::kMajor, SyntheticHeight::kMinor, tile_edit_hash(s->edits(), t)};
        const TileMesh m = build_tile_mesh(t, heights);
        hashes[key] = mesh_hash(m);
        CHECK(write_mesh_cache(cache, ck, m));
        TileMesh back;
        back.tile = t;
        CHECK(read_mesh_cache(cache, ck, back));
        CHECK(back.positions == m.positions && back.normals == m.normals && back.indices == m.indices);
    }
    std::error_code ec;
    fs::remove_all(cache, ec);
    CHECK(!fs::exists(cache));
    for (auto& [key, hsh] : hashes) {
        Tile t;
        tile_from_key(key, t);
        TileMesh m;
        const MeshCacheKey ck{key, SyntheticHeight::kMajor, SyntheticHeight::kMinor, tile_edit_hash(s->edits(), t)};
        CHECK(!read_mesh_cache(cache, ck, m));
        CHECK(mesh_hash(build_tile_mesh(t, heights)) == hsh);  // rebuilt identically from the store
    }
    // an edit to a tile changes its cache key, so a stale entry is never used
    const uint64_t first = hashes.begin()->first;
    Tile t;
    tile_from_key(first, t);
    const uint64_t before = tile_edit_hash(s->edits(), t);
    BrushOp op;
    op.kind = BrushKind::Raise;
    op.center = tile_center_ecef(t);
    op.radius = 10.0;
    op.amount = 1.0;
    std::string err;
    CHECK(s->commit_brush(op, base, err));
    CHECK(tile_edit_hash(s->edits(), t) != before);
}
