// Checkpoint 3: experimental tree persistence, TEST-ONLY (TreeStore.hpp). Restart after every stage, a fall
// rehydrated once, crash recovery in child processes at pre- and post-commit points of felling and
// gathering, malformed and incompatible stores, a same-major minor upgrade with a felled tree, and cache
// deletion with stand regeneration. The shipping WorldStore and EditJournal are untouched.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>

#include "TestHarness.hpp"
#include "TreeFixture.hpp"
#include "TreeStore.hpp"

#include <sqlite3.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

using namespace treefx;
using namespace forge::play;
using treestore::TreeStore;
namespace fs = std::filesystem;

namespace {

constexpr uint64_t kEpochMs = 1'797'000'000'000ull;
const Rules kRules{};

treestore::Config store_config(uint32_t gen_minor = 0, int schema_minor = 0) {
    treestore::Config c;
    c.world_seed = kWorldSeed;
    c.gen_major = 1;
    c.gen_minor = gen_minor;
    c.schema_minor = schema_minor;
    return c;
}

// Stand off the trunk on the side away from the nearest neighbour, facing the trunk.
Pose strike_pose(const std::vector<TreeSite>& sites, const TreeSite& t) {
    const TreeSite* nb = nullptr;
    double nd = 1e18;
    for (const TreeSite& s : sites) {
        const double d = length(s.anchor.ecef - t.anchor.ecef);
        if (s.key() != t.key() && d < nd) nd = d, nb = &s;
    }
    const DVec3 up = t.anchor.up();
    DVec3 away = t.anchor.ecef - nb->anchor.ecef;
    away = normalize(away - up * dot(away, up));
    return {t.anchor.ecef + away * (t.dims.base_diameter_mm / 2000.0 + 0.45), away * -1.0};
}

struct Scene {
    std::vector<TreeSite> sites;  // the 250 m pilot stand, regenerated from the seed alone
    uint64_t target = 0;          // the oak nearest the stand centre
    Pose strike;
    std::vector<uint64_t> keys;   // sorted
};

Scene build_scene(uint32_t gen_minor = 0) {
    Scene sc;
    const StandArea a = pilot_area();
    const SyntheticHeight h(kWorldSeed);
    sc.sites = make_sites(accept_owned(a.tiles, stand_config(kWorldSeed, 1, gen_minor)), h);
    const TreeSite* t = nullptr;
    double best = 1e18;
    for (const TreeSite& s : sc.sites) {
        const double d = length(s.anchor.ecef - a.frame.origin);
        if (s.species == Species::Oak && d < best) best = d, t = &s;
    }
    sc.target = t->key();
    sc.strike = strike_pose(sc.sites, *t);
    for (const TreeSite& s : sc.sites) sc.keys.push_back(s.key());
    std::sort(sc.keys.begin(), sc.keys.end());
    return sc;
}
const Scene& scene() {
    static const Scene s = build_scene();
    return s;
}

using Plan = std::map<int64_t, std::vector<Command>>;
void add(Plan& p, const Command& c) { p[c.tick].push_back(c); }
Command swing(int64_t t, uint32_t actor, uint64_t id) { return {CmdKind::Swing, t, actor, id, 0, {}}; }
Command settle(int64_t t, uint64_t site) { return {CmdKind::Settle, t, 0, 0, site, {}}; }  // rest pose filled at delivery
Command gather(int64_t t, uint32_t actor, uint64_t id, uint64_t site) { return {CmdKind::Gather, t, actor, id, site, {}}; }

// One worker's script: swings first..last every 0.5 s from t0, then (if given) settle and gather.
void add_work(Plan& p, uint32_t actor, uint64_t site, uint64_t first, uint64_t last, int64_t t0, int64_t settle_at,
              int64_t gather_at, uint64_t request) {
    for (uint64_t id = first; id <= last; ++id) add(p, swing(t0 + 30 * (int64_t)(id - first), actor, id));
    if (settle_at) add(p, settle(settle_at, site));
    if (gather_at) add(p, gather(gather_at, actor, request, site));
}
// The uncrashed session: contacts at 19 .. 199 (ops 1-7), the eighth at 229 fells (op 8), settle at 260
// (op 9), gather request 1 at 300 (op 10).
Plan original_plan(const Scene& sc) {
    Plan p;
    add_work(p, 1, sc.target, 1, 8, 10, 260, 300, 1);
    return p;
}
// After a restart the same swing and request ids are sent again, later.
Plan retry_plan(const Scene& sc) {
    Plan p;
    add_work(p, 1, sc.target, 8, 8, 1000, 1100, 1200, 1);
    return p;
}

// The worker stands at its strike pose while its tree stands, then beside where the stem lies.
Pose worker_pose(const TreeSim& sim, uint64_t site, const Pose& strike) {
    const TreeRecord* r = sim.record(site);
    if (!r || r->state == TreeState::Standing) return strike;
    return {r->fall.pivot + r->fall.direction * 2.0, r->fall.direction};
}

std::vector<Event> drive(TreeSim& sim, const Plan& plan, int64_t from, int64_t to, const PoseFn& pose) {
    const BlockerFn clear = [](const DVec3& a, const DVec3& b) { return length(b - a) + 1.0; };
    std::vector<Event> ev;
    for (int64_t t = from; t <= to; ++t) {
        std::vector<Command> cmds;
        if (auto it = plan.find(t); it != plan.end()) cmds = it->second;
        for (Command& c : cmds)
            if (c.kind == CmdKind::Settle)
                if (const TreeRecord* r = sim.record(c.site)) c.rest = {t, r->fall.pivot, r->fall.direction};
        sim.step(t, cmds, pose, clear, ev);
    }
    return ev;
}
std::vector<Event> drive_one(TreeSim& sim, const Scene& sc, const Plan& plan, int64_t from, int64_t to) {
    return drive(sim, plan, from, to, [&](uint32_t, int64_t) { return worker_pose(sim, sc.target, sc.strike); });
}

int count_kind(const std::vector<Event>& ev, EvKind k) {
    return (int)std::count_if(ev.begin(), ev.end(), [&](const Event& e) { return e.kind == k; });
}
const Event* find_kind(const std::vector<Event>& ev, EvKind k, uint64_t ref) {
    for (const Event& e : ev)
        if (e.kind == k && e.ref == ref) return &e;
    return nullptr;
}
bool same_bits(const DVec3& a, const DVec3& b) { return std::memcmp(&a, &b, sizeof(DVec3)) == 0; }

// A simulation bound to a test store: every op is offered to the store before it is applied.
struct Session {
    FixtureIds ids;
    TreeSim sim;
    std::unique_ptr<TreeStore> store;
    std::string err;
    explicit Session(const Scene& sc, uint64_t epoch_ms = kEpochMs) : ids(epoch_ms, kRules.tick_hz), sim(kRules, sc.sites, ids) {}
    bool create(const fs::path& db, const Scene& sc, const treestore::Config& c = store_config()) {
        store = TreeStore::create(db, c, kRules, sc.sites, err);
        attach();
        return store != nullptr;
    }
    bool open(const fs::path& db, const Scene& sc, const treestore::Config& c = store_config(), treestore::OpenStats* st = nullptr) {
        store = TreeStore::open(db, c, kRules, sc.sites, sim, err, st);
        attach();
        return store != nullptr;
    }
    void attach() {
        if (!store) return;
        sim.set_commit([this](const TreeOp& op) {
            std::string e;
            const bool ok = store->commit(op, e);
            if (!ok) err = e;
            return ok;
        });
    }
};

uint64_t bytes_of(const fs::path& p) {
    std::error_code ec;
    const auto n = fs::file_size(p, ec);
    return ec ? 0 : (uint64_t)n;
}
fs::path wal_of(const fs::path& p) { return fs::path(p.string() + "-wal"); }

bool raw_sql(const fs::path& db, const std::string& sql) {
    sqlite3* h = nullptr;
    const auto u = db.u8string();
    const bool ok = sqlite3_open(reinterpret_cast<const char*>(u.c_str()), &h) == SQLITE_OK &&
                    sqlite3_exec(h, sql.c_str(), nullptr, nullptr, nullptr) == SQLITE_OK;
    if (!ok) std::printf("    raw sqlite: %s\n", sqlite3_errmsg(h));
    sqlite3_close(h);
    return ok;
}

// Runs this executable as a tree crash child; returns its exit code (77 when it died at the fault).
int run_tree_child(const fs::path& db, int kind, int point) {
#ifdef _WIN32
    std::wstring cmd = L"\"" + ft::ctx().exe.wstring() + L"\" --tree-child \"" + db.wstring() + L"\" " + std::to_wstring(kind) +
                       L" " + std::to_wstring(point);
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
    const int rc = std::system(("\"" + ft::ctx().exe.string() + "\" --tree-child \"" + db.string() + "\" " + std::to_string(kind) +
                                " " + std::to_string(point))
                                   .c_str());
    return WIFEXITED(rc) ? WEXITSTATUS(rc) : -1;
#endif
}

}  // namespace

// Child: opens the store, runs the original session and dies abruptly at fault `point` while committing
// the first op of `kind` (2 = tree.fell, 4 = tree.gather).
int forge_tree_child(int argc, char** argv) {
    if (argc != 3) return 2;
    const fs::path db = argv[0];
    const int kind = std::atoi(argv[1]), point = std::atoi(argv[2]);
    const Scene& sc = scene();
    Session s(sc);
    if (!s.open(db, sc)) {
        std::fprintf(stderr, "tree child: %s\n", s.err.c_str());
        return 3;
    }
    int current = 0;
    s.store->set_fault_hook([&](treestore::Fault f) {
        if (current == kind && (int)f == point) std::_Exit(77);  // no cleanup, no SQLite close
    });
    TreeStore* store = s.store.get();
    s.sim.set_commit([&](const TreeOp& op) {
        current = (int)op.kind;
        std::string e;
        return store->commit(op, e);
    });
    drive_one(s.sim, sc, original_plan(sc), 1, 320);
    return 5;  // the fault point was never reached
}

FT_TEST(tree_store_reopens_after_each_stage_and_rehydrates_a_fall_once) {
    const Scene& sc = scene();
    const fs::path db = ft::scratch_dir("tree_store_stages") / "trees.db";
    {
        Session s(sc);
        CHECK_MSG(s.create(db, sc), s.err);
        if (!s.store) return;
        Plan p;
        add_work(p, 1, sc.target, 1, 3, 10, 0, 0, 0);
        drive_one(s.sim, sc, p, 1, 100);
        CHECK(s.store->op_count() == 3 && s.err.empty());
    }
    FallRecord fall;
    uint64_t h_fell = 0;
    {  // after partial hits
        Session s(sc);
        CHECK_MSG(s.open(db, sc), s.err);
        if (!s.store) return;
        const TreeRecord* r = s.sim.record(sc.target);
        CHECK(r && r->contacts == 3 && r->state == TreeState::Standing && s.sim.actor(1).last_swing == 3);
        std::vector<Event> ev;
        s.sim.rehydrate(0, ev);
        CHECK(ev.empty());
        Plan p;
        add(p, swing(200, 1, 3));                      // the last applied swing id, sent again after the restart
        add_work(p, 1, sc.target, 4, 8, 240, 0, 0, 0);  // contacts 249 .. 369; the last fells
        const auto ev2 = drive_one(s.sim, sc, p, 200, 400);
        CHECK(find_kind(ev2, EvKind::SwingRefused, 3) && find_kind(ev2, EvKind::SwingRefused, 3)->reason == Reject::Duplicate);
        CHECK(count_kind(ev2, EvKind::Contact) == 5 && count_kind(ev2, EvKind::FallStarted) == 1);  // swings 4 .. 8
        CHECK(s.sim.state_of(sc.target) == TreeState::Falling && s.store->op_count() == 8);
        if (!s.sim.record(sc.target)) return;
        fall = s.sim.record(sc.target)->fall;
        h_fell = s.sim.state_hash();
    }
    for (int k = 0; k < 2; ++k) {  // after the final hit, twice: reported once per load, never re-applied
        Session s(sc);
        CHECK_MSG(s.open(db, sc), s.err);
        if (!s.store) return;
        std::vector<Event> ev;
        s.sim.rehydrate(500, ev);
        CHECK(ev.size() == 1 && ev[0].kind == EvKind::FallRehydrated && ev[0].site == sc.target && ev[0].value == fall.start_tick);
        const TreeRecord* r = s.sim.record(sc.target);
        CHECK(r && r->state == TreeState::Falling && s.sim.state_hash() == h_fell && s.store->op_count() == 8);
        CHECK(r && same_bits(r->fall.pivot, fall.pivot) && same_bits(r->fall.direction, fall.direction) && r->fall.swing == 8);
    }
    Uuid stump, stem;
    std::vector<Piece> pieces;
    {  // settle
        Session s(sc);
        CHECK_MSG(s.open(db, sc), s.err);
        if (!s.store) return;
        Plan p;
        add(p, settle(600, sc.target));
        drive_one(s.sim, sc, p, 600, 610);
        const TreeRecord* r = s.sim.record(sc.target);
        CHECK(r && r->state == TreeState::Downed && s.store->op_count() == 9);
        if (!r) return;
        stump = r->stump, stem = r->stem, pieces = r->on_stem;
    }
    std::vector<uint8_t> inventory;
    {  // after settling, with an id source that would mint different ids: the recorded ones are reused
        Session s(sc, kEpochMs + 86'400'000ull);
        CHECK_MSG(s.open(db, sc), s.err);
        if (!s.store) return;
        const TreeRecord* r = s.sim.record(sc.target);
        CHECK(r && r->state == TreeState::Downed && r->stump == stump && r->stem == stem && r->on_stem.size() == pieces.size());
        for (size_t i = 0; r && i < std::min(pieces.size(), r->on_stem.size()); ++i) CHECK(r->on_stem[i].id == pieces[i].id);
        Plan p;
        add(p, gather(700, 1, 1, sc.target));
        drive_one(s.sim, sc, p, 700, 710);
        CHECK(s.sim.state_of(sc.target) == TreeState::Cleared && s.sim.actor(1).items.size() == pieces.size());
        inventory = encode_actor(s.sim.actor(1));
    }
    {  // after collection
        Session s(sc);
        treestore::OpenStats st;
        CHECK_MSG(s.open(db, sc, store_config(), &st), s.err);
        if (!s.store) return;
        const TreeRecord* r = s.sim.record(sc.target);
        CHECK(r && r->state == TreeState::Cleared && r->stump == stump && encode_actor(s.sim.actor(1)) == inventory);
        CHECK(st.ops == 10 && st.trees == 1 && st.actors == 1 && s.sim.records().size() == 1);
        const Balance b = s.sim.balance(sc.target);
        CHECK(b.total == b.recovered + b.waste && b.remainder == 0);
        ft::measure("trees.store.one_site.reopen", st.open_ms, "ms");
        ft::measure("trees.store.one_site.replay", st.replay_ms, "ms");
        ft::measure("trees.store.one_site.tree_row", (double)st.tree_bytes, "bytes");
        ft::measure("trees.store.one_site.actor_row", (double)st.actor_bytes, "bytes");
        ft::measure("trees.store.one_site.op_log", (double)st.op_bytes, "bytes");
    }
}

FT_TEST(tree_store_crash_recovery_in_felling_and_gathering) {
    const Scene& sc = scene();
    // Reference: the uncrashed session, and the state hash after every op.
    FixtureIds ids(kEpochMs, kRules.tick_hz);
    TreeSim ref(kRules, sc.sites, ids);
    std::vector<TreeOp> log;
    ref.set_commit([&](const TreeOp& op) { return log.push_back(op), true; });
    drive_one(ref, sc, original_plan(sc), 1, 320);
    CHECK(log.size() == 10 && ref.state_of(sc.target) == TreeState::Cleared);
    if (log.size() != 10) return;
    CHECK(log[7].kind == OpKind::Fell && log[8].kind == OpKind::Settle && log[9].kind == OpKind::Gather);
    TreeSim rep(kRules, sc.sites, ids);
    std::vector<uint64_t> after{rep.state_hash()};
    std::string err;
    for (const TreeOp& op : log) {
        CHECK_MSG(rep.apply(op, err), err);
        after.push_back(rep.state_hash());
    }
    CHECK(after.back() == ref.state_hash());
    const Balance want = ref.balance(sc.target);

    int cases = 0;
    for (int kind : {(int)OpKind::Fell, (int)OpKind::Gather})
        for (int point = 1; point <= 5; ++point) {
            const std::string name = std::string(op_name((OpKind)kind)) + " fault " + std::to_string(point);
            const fs::path db = ft::scratch_dir("tree_crash_" + std::to_string(kind) + "_" + std::to_string(point)) / "trees.db";
            {
                Session s(sc);
                CHECK_MSG(s.create(db, sc), s.err);
            }
            const int rc = run_tree_child(db, kind, point);
            CHECK_MSG(rc == 77, name << ": child exit " << rc);
            const int64_t op_index = kind == (int)OpKind::Fell ? 8 : 10;
            const int64_t expect = point == (int)treestore::Fault::AfterCommit ? op_index : op_index - 1;
            Session s(sc);
            treestore::OpenStats st;
            CHECK_MSG(s.open(db, sc, store_config(), &st), name << ": " << s.err);
            if (!s.store) continue;
            // Recovery gives the complete previous or the complete next state: log, rows and replay agree.
            CHECK_MSG(st.ops == expect && s.sim.state_hash() == after[(size_t)expect], name << ": recovered " << st.ops << " ops");
            std::vector<Event> rh;
            s.sim.rehydrate(999, rh);
            CHECK(count_kind(rh, EvKind::FallRehydrated) == (expect == 8 ? 1 : 0));
            // Retry with the same swing and request ids.
            const auto ev = drive_one(s.sim, sc, retry_plan(sc), 1000, 1220);
            const Balance b = s.sim.balance(sc.target);
            CHECK_MSG(s.sim.state_of(sc.target) == TreeState::Cleared && s.store->op_count() == 10, name);
            CHECK_MSG(b.total == want.total && b.recovered == want.recovered && b.waste == want.waste && b.remainder == 0, name);
            CHECK(s.sim.actor(1).items.size() == ref.actor(1).items.size() && s.err.empty());
            if (kind == (int)OpKind::Gather) CHECK_MSG(s.sim.state_hash() == ref.state_hash(), name);  // ids were fixed at settle
            if (point == (int)treestore::Fault::AfterCommit) {  // the committed op is not paid twice
                const Event* dup = find_kind(ev, kind == (int)OpKind::Fell ? EvKind::SwingRefused : EvKind::GatherRefused,
                                             kind == (int)OpKind::Fell ? 8 : 1);
                CHECK_MSG(dup && dup->reason == Reject::Duplicate, name);
            }
            const uint64_t h = s.sim.state_hash();
            s.store.reset();
            Session again(sc);
            CHECK_MSG(again.open(db, sc) && again.sim.state_hash() == h && again.store->op_count() == 10, name << ": " << again.err);
            std::printf("    CRASH %s: child exit %d, recovered %lld ops, retried to 10, hash %016llx\n", name.c_str(), rc,
                        (long long)st.ops, (unsigned long long)h);
            ++cases;
        }
    ft::measure("trees.store.crash_cases", cases, "cases");
}

FT_TEST(tree_store_refuses_malformed_and_tampered_stores) {
    const Scene& sc = scene();
    const fs::path dir = ft::scratch_dir("tree_store_malformed");
    const fs::path pristine = dir / "pristine.db";
    {
        Session s(sc);
        CHECK_MSG(s.create(pristine, sc), s.err);
        if (!s.store) return;
        drive_one(s.sim, sc, original_plan(sc), 1, 320);
        CHECK(s.store->op_count() == 10);
    }
    CHECK(!fs::exists(wal_of(pristine)));  // a clean close folds the WAL into the file
    {
        Session s(sc);
        CHECK_MSG(s.open(pristine, sc), s.err);
    }
    struct Case {
        const char* name;
        const char* sql;  // nullptr: replace the file with junk
        const char* expect;
    };
    const Case cases[] = {
        {"truncated tree record", "UPDATE trees SET record = substr(record, 1, length(record) - 3)", "malformed tree record"},
        {"actor record with a trailing byte", "UPDATE actors SET record = record || x'00'", "malformed actor record"},
        {"text in a record column", "UPDATE trees SET record = 'oak'", "malformed tree record"},
        {"tree record filed under another site", "UPDATE trees SET site = site + 1", "filed under another site"},
        {"truncated op payload", "UPDATE ops SET payload = substr(payload, 1, 10) WHERE seq = 2", "malformed op payload"},
        {"unknown op version", "UPDATE ops SET op_version = 2 WHERE seq = 1", "op version 2 is unknown"},
        {"op column moved to another site", "UPDATE ops SET site = site + 1 WHERE seq = 4", "disagree with its payload"},
        {"edited recorded hash", "UPDATE ops SET state_after = '0000000000000000' WHERE seq = 5", "replayed state hash differs"},
        {"gap in the op log", "DELETE FROM ops WHERE seq = 3", "gap"},
        {"op log cut short", "DELETE FROM ops WHERE seq = 10", "op_count 10 but the log holds 9"},
        {"edited committed hash", "UPDATE meta SET value = '0123456789abcdef' WHERE key = 'state_hash'", "committed state hash"},
        {"tree rows lost", "DELETE FROM trees", "materialised rows refused"},
        {"inventory lost", "DELETE FROM actors", "materialised rows refused"},
        {"trigger added", "CREATE TRIGGER t AFTER INSERT ON ops BEGIN SELECT 1; END", "triggers"},
        {"another application", "PRAGMA application_id = 1", "not a WorldForge test tree store"},
        {"malformed schema major", "UPDATE meta SET value = '1x' WHERE key = 'schema_major'", "malformed schema_major"},
        {"junk file", nullptr, "not a database"},
    };
    int refused = 0;
    for (const Case& c : cases) {
        const fs::path db = dir / (std::to_string(refused) + ".db");
        fs::copy_file(pristine, db, fs::copy_options::overwrite_existing);
        if (c.sql) {
            CHECK_MSG(raw_sql(db, c.sql), c.name);
        } else {
            std::ofstream(db, std::ios::binary | std::ios::trunc) << std::string(4096, 'x');
        }
        Session s(sc);
        const bool opened = s.open(db, sc);
        CHECK_MSG(!opened && s.err.find(c.expect) != std::string::npos, c.name << ": " << (opened ? "opened" : s.err));
        CHECK_MSG(s.sim.records().empty() && s.sim.actors().empty(), c.name << ": state leaked from a refused store");
        std::printf("    REFUSED %s: %s\n", c.name, s.err.c_str());
        ++refused;
    }
    ft::measure("trees.store.malformed_cases_refused", refused, "cases");
}

FT_TEST(tree_store_refuses_other_majors_and_upgrades_a_minor_with_a_felled_tree) {
    const Scene& sc = scene();
    const fs::path db = ft::scratch_dir("tree_store_versions") / "trees.db";
    uint64_t h = 0;
    Uuid stump;
    {  // ecology.trees 1.0, schema 1.0: fell and settle one tree
        Session s(sc);
        CHECK_MSG(s.create(db, sc, store_config(0, 0)), s.err);
        if (!s.store) return;
        Plan p;
        add_work(p, 1, sc.target, 1, 8, 10, 260, 0, 0);
        drive_one(s.sim, sc, p, 1, 280);
        CHECK(s.sim.state_of(sc.target) == TreeState::Downed);
        h = s.sim.state_hash();
        if (s.sim.record(sc.target)) stump = s.sim.record(sc.target)->stump;
    }
    auto refused = [&](const treestore::Config& c, const Scene& with, const char* expect) {
        Session s(with);
        const bool opened = s.open(db, with, c);
        CHECK_MSG(!opened && s.err.find(expect) != std::string::npos, (opened ? "opened" : s.err));
        CHECK(s.sim.records().empty());
        std::printf("    REFUSED %s\n", s.err.c_str());
    };
    treestore::Config c = store_config();
    c.schema_major = 2;
    refused(c, sc, "incompatible");
    c = store_config();
    c.gen_major = 2;
    refused(c, sc, "would not match");
    c = store_config();
    c.world_seed ^= 1;
    refused(c, sc, "another world seed");

    // Minor bumps of the schema and of the generator: natural-site keys exclude the minor, so the stand
    // regenerated by ecology.trees 1.1 holds the same sites and the felled tree keeps its record.
    const Scene sc11 = build_scene(1);
    CHECK(sc11.keys == sc.keys && sites_digest(sc11.sites) == sites_digest(sc.sites));
    {
        Session s(sc11);
        treestore::OpenStats st;
        CHECK_MSG(s.open(db, sc11, store_config(1, 1), &st), s.err);
        if (!s.store) return;
        const TreeRecord* r = s.sim.record(sc.target);
        CHECK(st.upgraded_minor && r && r->state == TreeState::Downed && r->stump == stump && s.sim.state_hash() == h);
        Plan p;
        add(p, gather(300, 1, 1, sc.target));
        drive_one(s.sim, sc11, p, 300, 310);
        CHECK(s.sim.state_of(sc.target) == TreeState::Cleared && s.store->op_count() == 10);
    }
    {
        Session s(sc11);
        treestore::OpenStats st;
        CHECK_MSG(s.open(db, sc11, store_config(1, 1), &st), s.err);
        CHECK(!st.upgraded_minor && s.sim.state_of(sc.target) == TreeState::Cleared);
    }
    refused(store_config(0, 0), sc, "newer build");  // the older build does not write a newer minor
    sqlite3* raw = nullptr;
    int64_t notes = -1;
    if (sqlite3_open_v2(reinterpret_cast<const char*>(db.u8string().c_str()), &raw, SQLITE_OPEN_READONLY, nullptr) == SQLITE_OK) {
        sqlite3_stmt* st = nullptr;
        if (sqlite3_prepare_v2(raw, "SELECT COUNT(*) FROM upgrades WHERE at_op = 9", -1, &st, nullptr) == SQLITE_OK &&
            sqlite3_step(st) == SQLITE_ROW)
            notes = sqlite3_column_int64(st, 0);
        sqlite3_finalize(st);
    }
    sqlite3_close(raw);
    CHECK_MSG(notes == 2, "upgrade notes: " << notes);  // schema 1.0 -> 1.1 and ecology.trees 1.0 -> 1.1, at op 9
}

FT_TEST(tree_store_survives_cache_deletion_and_stand_regeneration) {
    const Scene& sc = scene();
    const fs::path dir = ft::scratch_dir("tree_store_regen");
    const fs::path db = dir / "trees.db", cache = dir / "cache";
    fs::create_directories(cache);
    {  // a deletable cache of the generated stand, as a streamer might keep: key and anchor per site
        std::ofstream out(cache / "stand.bin", std::ios::binary);
        for (const TreeSite& s : sc.sites) {
            const uint64_t k = s.key();
            out.write(reinterpret_cast<const char*>(&k), sizeof k);
            out.write(reinterpret_cast<const char*>(&s.anchor.ecef), sizeof(DVec3));
        }
    }
    std::vector<uint8_t> inventory;
    {
        Session s(sc);
        CHECK_MSG(s.create(db, sc), s.err);
        if (!s.store) return;
        drive_one(s.sim, sc, original_plan(sc), 1, 320);
        inventory = encode_actor(s.sim.actor(1));
        CHECK(s.sim.state_of(sc.target) == TreeState::Cleared);
    }
    const uint64_t cache_bytes = bytes_of(cache / "stand.bin");
    fs::remove_all(cache);  // only the cache
    CHECK(!fs::exists(cache) && fs::exists(db));

    const Scene regen = build_scene();  // from the seed alone
    CHECK(regen.keys == sc.keys && sites_digest(regen.sites) == sites_digest(sc.sites) && regen.target == sc.target);
    Session s(regen);
    CHECK_MSG(s.open(db, regen), s.err);
    if (!s.store) return;
    size_t standing = 0;
    for (const TreeSite& t : regen.sites) standing += s.sim.state_of(t.key()) == TreeState::Standing;
    const TreeRecord* r = s.sim.record(sc.target);
    CHECK(standing == regen.sites.size() - 1);                              // the harvested tree is absent
    CHECK(r && r->state == TreeState::Cleared && is_uuid7(r->stump));      // its stump remains
    CHECK(encode_actor(s.sim.actor(1)) == inventory);                       // the inventory is unchanged
    ft::measure("trees.store.regen.sites", (double)regen.sites.size(), "sites");
    ft::measure("trees.store.regen.standing_after", (double)standing, "sites");
    ft::measure("trees.store.regen.deleted_cache", (double)cache_bytes, "bytes");
}

FT_TEST(tree_store_storage_per_site_and_reopen_time) {
    const Scene& sc = scene();
    constexpr int kTrees = 32;  // the 32 sites nearest the pilot oak, each worked by its own actor at once
    const TreeSite* centre = nullptr;
    for (const TreeSite& t : sc.sites)
        if (t.key() == sc.target) centre = &t;
    CHECK(centre != nullptr);
    if (!centre) return;
    std::vector<const TreeSite*> order;
    for (const TreeSite& t : sc.sites) order.push_back(&t);
    std::sort(order.begin(), order.end(), [&](const TreeSite* a, const TreeSite* b) {
        const double da = length(a->anchor.ecef - centre->anchor.ecef), db = length(b->anchor.ecef - centre->anchor.ecef);
        return da != db ? da < db : a->key() < b->key();
    });
    order.resize(kTrees);
    std::vector<Pose> strikes;
    Plan p;
    for (int k = 0; k < kTrees; ++k) {
        strikes.push_back(strike_pose(sc.sites, *order[k]));
        add_work(p, (uint32_t)k + 1, order[k]->key(), 1, 8, 10, 260, 300, 1);
    }
    const fs::path db = ft::scratch_dir("tree_store_storage") / "trees.db";
    int64_t ops = 0;
    double session_ms = 0;
    {
        Session s(sc);
        CHECK_MSG(s.create(db, sc), s.err);
        if (!s.store) return;
        const auto t0 = std::chrono::steady_clock::now();
        drive(s.sim, p, 1, 320, [&](uint32_t actor, int64_t) { return worker_pose(s.sim, order[actor - 1]->key(), strikes[actor - 1]); });
        session_ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
        ops = s.store->op_count();
        int done = 0, balanced = 0;
        for (int k = 0; k < kTrees; ++k) {
            done += s.sim.state_of(order[k]->key()) >= TreeState::Downed;
            const Balance b = s.sim.balance(order[k]->key());
            balanced += b.total > 0 && b.total == b.recovered + b.remainder + b.waste;
        }
        CHECK_MSG(done == kTrees && balanced == kTrees && s.err.empty(), done << " felled, " << balanced << " balanced; " << s.err);
    }
    const uint64_t file = bytes_of(db) + bytes_of(wal_of(db));
    Session s(sc);
    treestore::OpenStats st;
    CHECK_MSG(s.open(db, sc, store_config(), &st), s.err);
    CHECK(st.ops == ops && st.trees == (size_t)kTrees && st.actors == (size_t)kTrees);
    ft::measure("trees.store.32_sites.ops", (double)ops, "ops");
    ft::measure("trees.store.32_sites.commit_per_op", ops ? session_ms / (double)ops : 0.0, "ms");
    ft::measure("trees.store.32_sites.reopen", st.open_ms, "ms");
    ft::measure("trees.store.32_sites.replay", st.replay_ms, "ms");
    ft::measure("trees.store.per_site.file", (double)file / kTrees, "bytes");
    ft::measure("trees.store.per_site.tree_row", (double)st.tree_bytes / kTrees, "bytes");
    ft::measure("trees.store.per_site.actor_row", (double)st.actor_bytes / kTrees, "bytes");
    ft::measure("trees.store.per_site.op_log", (double)st.op_bytes / kTrees, "bytes");
}
