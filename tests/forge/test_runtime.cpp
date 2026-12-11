// M1b runtime foundation: bounded, prioritised tile streaming with stale-result rejection, and the
// asynchronous edit journal (ordered durable commits, honest states, bounded queue, surfaced failures,
// crash recovery). Headless; the engine integration is tested by the in-engine route.
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <future>
#include <map>
#include <mutex>
#include <random>
#include <set>
#include <thread>

#include "TestHarness.hpp"
#include "forge/geo/Geodesy.hpp"
#include "forge/runtime/EditJournal.hpp"
#include "forge/runtime/TileStreamer.hpp"

using namespace forge;
namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

int forge_run_journal_child(const fs::path& db, uint64_t seed, int nops, int wait_for);  // test_store.cpp

namespace {

constexpr uint64_t kSeed = 0x5741'4C4B'5345'4544ull;
// About 520 m west of the edge between cube faces 0 (+X) and 2 (+Y) (longitude 45 degrees at this latitude).
constexpr double kAnchorLatDeg = 20.0, kAnchorLonDeg = 44.995;

LocalFrame anchor() { return LocalFrame::at_geodetic(deg2rad(kAnchorLatDeg), deg2rad(kAnchorLonDeg), 0.0); }

StoreConfig journal_config() {
    StoreConfig c;
    c.template_digest = "synthetic-template:seed=5741-4c4b-5345-4544:v1";
    c.world_seed = kSeed;
    c.generators = {{SyntheticHeight::kGenerator, SyntheticHeight::kMajor, SyntheticHeight::kMinor}, {"terrain.mesh", 1, 0}};
    return c;
}

// Brush near the anchor, at a local (x, z) position.
BrushOp op_at(const LocalFrame& a, double x, double z, BrushKind kind, double radius, double amount) {
    BrushOp op;
    op.kind = kind;
    op.center = a.to_ecef({x, 0, z});
    op.radius = radius;
    op.amount = amount;
    op.target_h = 150.0;
    return op;
}

BrushOp random_local_op(const LocalFrame& a, std::mt19937_64& rng) {
    std::uniform_real_distribution<double> pos(-700, 700), rad(4, 30), amt(0.1, 2.0);
    std::uniform_int_distribution<int> kind(1, 4);
    const auto k = (BrushKind)kind(rng);
    return op_at(a, pos(rng), pos(rng), k, rad(rng), k == BrushKind::Flatten || k == BrushKind::Smooth ? 0.5 : amt(rng));
}

// Pumps results until every wanted tile has a current result or the timeout passes.
std::map<uint64_t, TileResult> pump(TileStreamer& s, const DVec3& focus, const EditSet& edits, double timeout_s,
                                    std::vector<uint64_t>* order = nullptr) {
    std::map<uint64_t, TileResult> got;
    const auto t0 = Clock::now();
    for (;;) {
        s.update(focus, edits);
        for (auto& r : s.take_results(64)) {
            if (order) order->push_back(r.key);
            got[r.key] = std::move(r);
        }
        bool all = true;
        for (auto& [k, r] : got)
            if (s.version(k) != r.version) all = false;
        if (all && got.size() == s.stats().wanted && s.stats().waiting == 0 && s.stats().queued == 0 && s.stats().in_flight == 0) break;
        if (std::chrono::duration<double>(Clock::now() - t0).count() > timeout_s) break;
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
    return got;
}

}  // namespace

FT_TEST(streamer_loads_bounded_tiles_across_a_face_edge_and_unloads) {
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    StreamConfig cfg;
    cfg.load_radius = 600;  // the face edge is about 523 m east of the anchor
    cfg.max_queued = 6;
    cfg.max_results = 4;
    TileStreamer s(base, a, cfg);
    EditSet none;
    const auto got = pump(s, {0, 0, 0}, none, 60);
    const auto st = s.stats();
    CHECK_MSG(got.size() == st.wanted && st.wanted > 40, got.size() << " results for " << st.wanted << " wanted tiles");
    std::set<int> faces;
    for (auto& [k, r] : got) {
        faces.insert(r.tile.face);
        CHECK(s.tile_distance(r.tile, {0, 0, 0}) <= cfg.load_radius);
        CHECK(r.mesh.heights_mm.size() == (size_t)kChunkSamples * kChunkSamples);
    }
    CHECK_MSG(faces.count(0) && faces.count(2), "tiles from both faces 0 and 2 expected near the face edge");
    CHECK_MSG(st.max_queued <= cfg.max_queued, st.max_queued);
    CHECK_MSG(st.max_results <= cfg.max_results + (size_t)cfg.workers, st.max_results);
    double total_ms = 0;
    for (auto& [k, r] : got) total_ms += r.build_ms;
    ft::measure("stream.tiles_within_600m", (double)got.size(), "tiles");
    ft::measure("stream.tile_build_ms.mean", total_ms / (double)got.size(), "ms");
    ft::measure("stream.max_waiting_keys", (double)st.max_waiting, "tiles");
    // Seams between delivered neighbours: shared canonical samples have identical heights.
    std::map<uint64_t, int32_t> by_sample;
    size_t shared = 0, mismatched = 0;
    for (auto& [k, r] : got)
        for (size_t v = 0; v < r.mesh.sample_keys.size(); ++v) {
            auto [it, fresh] = by_sample.emplace(r.mesh.sample_keys[v], r.mesh.heights_mm[v]);
            if (!fresh) {
                ++shared;
                mismatched += it->second != r.mesh.heights_mm[v];
            }
        }
    CHECK_MSG(shared > 1000 && mismatched == 0, shared << " shared samples, " << mismatched << " mismatched");
    // Travel 3 km: everything near the origin is released.
    pump(s, {3000, 0, 0}, none, 60);
    const auto unloads = s.take_unloads();
    size_t released = 0;
    for (uint64_t k : unloads) released += got.count(k);
    CHECK_MSG(released == got.size(), released << " of " << got.size() << " original tiles released");
}

FT_TEST(streamer_builds_collision_tiles_first) {
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    StreamConfig cfg;
    cfg.load_radius = 450;
    cfg.collision_radius = 120;
    cfg.workers = 1;  // deterministic completion order
    TileStreamer s(base, a, cfg);
    EditSet none;
    std::vector<uint64_t> order;
    const auto got = pump(s, {0, 0, 0}, none, 60, &order);
    size_t collision = 0;
    for (auto& [k, r] : got) collision += r.collision;
    CHECK(collision >= 4 && collision < got.size());
    for (size_t i = 0; i < collision && i < order.size(); ++i)
        CHECK_MSG(got.at(order[i]).collision, "result " << i << " is not a collision tile");
}

FT_TEST(streamer_drops_stale_and_unloaded_results) {
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    // The hook holds the first job on the worker until released, so we can change the tile meanwhile.
    std::mutex m;
    std::condition_variable cv;
    bool release = false;
    std::atomic<int> calls{0};
    auto hook = [&](const TileMesh&) -> std::shared_ptr<void> {
        if (calls++ == 0) {
            std::unique_lock<std::mutex> lk(m);
            cv.wait(lk, [&] { return release; });
        }
        return std::make_shared<int>(1);
    };
    StreamConfig cfg;
    cfg.load_radius = 100;
    cfg.workers = 1;
    TileStreamer s(base, a, cfg, hook);
    EditSet edits;
    s.update({0, 0, 0}, edits);
    while (calls.load() == 0) std::this_thread::sleep_for(std::chrono::milliseconds(1));
    // The first (nearest) tile is now in flight at version 1. Edit it: version 2.
    const Tile first = tile_at(a.to_ecef({0, 0, 0}), kChunkLevel);
    const auto changes = compute_brush(op_at(a, 0, 0, BrushKind::Raise, 12, 2.0), base, edits);
    apply_changes(edits, changes);
    std::vector<Tile> changed;
    for (auto& [k, r] : changes) {
        Tile t;
        if (tile_from_key(k, t)) changed.push_back(t);
    }
    s.invalidate(changed, edits);
    CHECK(s.version(tile_key(first)) == 2);
    {
        std::lock_guard<std::mutex> lk(m);
        release = true;
    }
    cv.notify_all();
    const auto got = pump(s, {0, 0, 0}, edits, 60);
    CHECK(s.stats().dropped_stale >= 1);
    for (auto& [k, r] : got) CHECK(r.version == s.version(k));
    // The delivered edited tile has the edit: equal to a direct build from the full edit set.
    const auto it = got.find(tile_key(first));
    CHECK(it != got.end());
    if (it != got.end()) {
        const TileMesh direct = build_tile_mesh(first, EditedHeight(base, edits));
        CHECK(direct.heights_mm == it->second.mesh.heights_mm);
        CHECK(it->second.edit);
    }
    // Unload while pending: hold a job again, move away, release; nothing for the old tiles comes back.
    calls = 0;
    {
        std::lock_guard<std::mutex> lk(m);
        release = false;
    }
    s.invalidate(changed, edits);
    while (calls.load() == 0) std::this_thread::sleep_for(std::chrono::milliseconds(1));
    s.update({5000, 0, 0}, edits);  // everything near the origin unloads
    const auto unloaded = s.take_unloads();
    {
        std::lock_guard<std::mutex> lk(m);
        release = true;
    }
    cv.notify_all();
    const auto later = pump(s, {5000, 0, 0}, edits, 60);
    for (uint64_t k : unloaded) CHECK_MSG(!later.count(k), "an unloaded tile's result was delivered");
    CHECK(!unloaded.empty());
}

FT_TEST(streamer_edit_snapshots_match_live_edits_across_the_face_edge) {
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    StreamConfig cfg;
    cfg.load_radius = 700;
    TileStreamer s(base, a, cfg);
    EditSet edits;
    pump(s, {450, 0, 0}, edits, 120);
    // Brushes straddling the face edge (about 520 m east of the anchor) and repeated on one spot.
    std::vector<BrushOp> ops;
    for (int k = 0; k < 6; ++k) ops.push_back(op_at(a, 500 + 8 * k, 20, BrushKind::Raise, 25, 1.5));
    ops.push_back(op_at(a, 520, 20, BrushKind::Flatten, 30, 0.8));
    ops.push_back(op_at(a, 520, 20, BrushKind::Smooth, 30, 1.0));
    ops.push_back(op_at(a, 520, 20, BrushKind::Lower, 10, 3.0));
    std::set<int> faces;
    for (const auto& op : ops) {
        const auto changes = compute_brush(op, base, edits);
        apply_changes(edits, changes);
        std::vector<Tile> changed;
        for (auto& [k, r] : changes) {
            Tile t;
            if (tile_from_key(k, t)) {
                changed.push_back(t);
                faces.insert(t.face);
            }
        }
        s.invalidate(changed, edits);
    }
    CHECK_MSG(faces.count(0) && faces.count(2), "the edits should change tiles on both faces");
    const auto got = pump(s, {450, 0, 0}, edits, 120);
    size_t checked = 0;
    for (auto& [k, r] : got) {
        if (!r.edit) continue;
        const TileMesh direct = build_tile_mesh(r.tile, EditedHeight(base, edits));
        CHECK_MSG(direct.heights_mm == r.mesh.heights_mm && direct.normals == r.mesh.normals, "tile " << std::hex << k);
        ++checked;
    }
    CHECK_MSG(checked >= 4, checked);
    std::map<uint64_t, int32_t> by_sample;
    size_t mismatched = 0;
    for (auto& [k, r] : got)
        for (size_t v = 0; v < r.mesh.sample_keys.size(); ++v) {
            auto [it, fresh] = by_sample.emplace(r.mesh.sample_keys[v], r.mesh.heights_mm[v]);
            if (!fresh) mismatched += it->second != r.mesh.heights_mm[v];
        }
    CHECK(mismatched == 0);
}

FT_TEST(journal_commits_in_order_and_never_reports_pending_as_saved) {
    const fs::path db = ft::scratch_dir("journal_order") / "world.wfsave";
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    std::string err;
    std::vector<int64_t> seqs;
    uint64_t live = 0;
    {
        auto j = EditJournal::open(db, journal_config(), base, 256, err);
        CHECK_MSG(j != nullptr, err);
        if (!j) return;
        std::mt19937_64 rng(11);
        bool saw_pending = false;
        for (int k = 0; k < 60; ++k) {
            const int64_t seq = j->submit(random_local_op(a, rng));
            CHECK(seq == k + 1);
            seqs.push_back(seq);
            const OpState st = j->state(seq);
            CHECK(st == OpState::Pending || st == OpState::Committed);
            saw_pending |= st == OpState::Pending;
            // Committed sequence numbers are a prefix: no later op is committed before an earlier one.
            const auto stats = j->stats();
            CHECK(stats.committed <= seq);
            for (int64_t q = 1; q <= stats.committed; ++q) CHECK(j->state(q) == OpState::Committed);
        }
        CHECK_MSG(saw_pending, "60 rapid submissions should find some ops still pending");
        CHECK_MSG(j->flush(120, err), err);
        for (int64_t q : seqs) CHECK(j->state(q) == OpState::Committed);
        const auto lat = j->take_durable_latencies();
        CHECK(lat.size() == seqs.size());
        double mx = 0, sum = 0;
        for (double v : lat) { mx = std::max(mx, v); sum += v; }
        ft::measure("journal.edit_to_durable_ms.mean_60_rapid", sum / (double)lat.size(), "ms");
        ft::measure("journal.edit_to_durable_ms.max_60_rapid", mx, "ms");
        live = j->live_hash();
    }
    auto s = WorldStore::open(db, journal_config(), err);
    CHECK_MSG(s != nullptr, err);
    if (s) {
        CHECK(s->op_count() == 60);
        CHECK(s->state_hash() == live);
    }
    // Reopening the journal continues the sequence.
    s.reset();
    auto j = EditJournal::open(db, journal_config(), base, 16, err);
    CHECK_MSG(j != nullptr, err);
    if (j) {
        CHECK(j->live_hash() == live);
        CHECK(j->submit(op_at(a, 0, 0, BrushKind::Raise, 5, 0.5)) == 61);
    }
}

FT_TEST(journal_queue_is_bounded_and_refusals_change_nothing) {
    const fs::path db = ft::scratch_dir("journal_bounded") / "world.wfsave";
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    std::string err;
    auto j = EditJournal::open(db, journal_config(), base, 4, err);
    CHECK_MSG(j != nullptr, err);
    if (!j) return;
    std::mt19937_64 rng(12);
    int accepted = 0;
    for (int k = 0; k < 200; ++k) {
        const uint64_t before = j->live_hash();
        const int64_t seq = j->submit(random_local_op(a, rng));
        if (seq) ++accepted;
        else CHECK(j->live_hash() == before);
        CHECK(j->stats().queued <= 4);
    }
    const auto st = j->stats();
    CHECK_MSG(st.refused > 0 && st.max_queued <= 4, "refused " << st.refused << ", max queued " << st.max_queued);
    CHECK(st.accepted == accepted);
    CHECK_MSG(j->flush(120, err), err);
    const uint64_t live = j->live_hash();
    j.reset();
    auto s = WorldStore::open(db, journal_config(), err);
    CHECK(s && s->op_count() == accepted && s->state_hash() == live);
    ft::measure("journal.refused_of_200_rapid_queue4", (double)st.refused, "ops");
}

FT_TEST(journal_write_failure_is_surfaced_not_dropped) {
    const fs::path db = ft::scratch_dir("journal_failure") / "world.wfsave";
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    std::string err;
    auto j = EditJournal::open(db, journal_config(), base, 64, err);
    CHECK_MSG(j != nullptr, err);
    if (!j) return;
    j->fail_at(3);
    for (int k = 0; k < 5; ++k) CHECK(j->submit(op_at(a, 10.0 * k, 0, BrushKind::Raise, 6, 0.5)) == k + 1);
    CHECK(!j->flush(60, err));
    CHECK_MSG(err.find("not saved") != std::string::npos, err);
    CHECK(j->state(1) == OpState::Committed && j->state(2) == OpState::Committed);
    for (int64_t q = 3; q <= 5; ++q) CHECK(j->state(q) == OpState::Failed);
    CHECK(j->stats().failed);
    CHECK(j->submit(op_at(a, 0, 0, BrushKind::Raise, 6, 0.5)) == 0);  // refused once failed
    j.reset();
    auto s = WorldStore::open(db, journal_config(), err);
    CHECK(s && s->op_count() == 2);
}

// Crash with ops still pending: the child submits 40 ops, waits until at least 8 are durable, then
// terminates without closing anything. The store must reopen at a committed prefix of the op sequence.
FT_TEST(journal_crash_recovers_the_last_durable_state) {
    const fs::path db = ft::scratch_dir("journal_crash") / "world.wfsave";
    const int code = forge_run_journal_child(db, 21, 40, 8);
    CHECK_MSG(code == 77, "child exit " << code);
    std::string err;
    auto s = WorldStore::open(db, journal_config(), err);
    CHECK_MSG(s != nullptr, err);
    if (!s) return;
    const int64_t n = s->op_count();
    CHECK_MSG(n >= 8 && n <= 40, n);
    // Replaying the first n ops of the same sequence reproduces the durable state exactly.
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    std::mt19937_64 rng(21);
    EditSet e;
    for (int64_t k = 0; k < n; ++k) apply_changes(e, compute_brush(random_local_op(a, rng), base, e));
    CHECK(e.state_hash() == s->state_hash());
    CHECK_MSG(s->verify(err), err);
    ft::measure("journal.crash.durable_ops_of_40", (double)n, "ops");
}

int forge_journal_child(int argc, char** argv) {
    if (argc != 4) return 2;
    const fs::path db = argv[0];
    const uint64_t seed = std::strtoull(argv[1], nullptr, 10);
    const int nops = std::atoi(argv[2]), wait_for = std::atoi(argv[3]);
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    std::string err;
    auto j = EditJournal::open(db, journal_config(), base, 256, err);
    if (!j) {
        std::fprintf(stderr, "journal child: %s\n", err.c_str());
        return 3;
    }
    std::mt19937_64 rng(seed);
    for (int k = 0; k < nops; ++k)
        if (!j->submit(random_local_op(a, rng))) return 4;
    while (j->stats().committed < wait_for) std::this_thread::sleep_for(std::chrono::milliseconds(1));
    std::_Exit(77);  // pending ops are lost; committed ones must survive
}
