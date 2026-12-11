// M1b runtime foundation: bounded, prioritised tile streaming with stale-result rejection, and the
// asynchronous edit journal (ordered durable commits, honest states, bounded queue, surfaced failures,
// crash recovery). Headless; the engine integration is tested by the in-engine route.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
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
#include "forge/runtime/BrushStroke.hpp"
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

FT_TEST(streamer_exact_invalidation_rebuilds_only_the_given_tiles) {
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    StreamConfig cfg;
    cfg.load_radius = 300;
    cfg.workers = 1;
    TileStreamer s(base, a, cfg);
    EditSet edits;
    pump(s, {0, 0, 0}, edits, 120);
    const Tile t = tile_at(a.to_ecef({0, 0, 0}), kChunkLevel);
    Tile n;
    CHECK(tile_neighbor(t, 1, 0, n));
    const uint64_t vt = s.version(tile_key(t)), vn = s.version(tile_key(n));
    s.invalidate({t}, edits, false);
    CHECK(s.version(tile_key(t)) == vt + 1);
    CHECK(s.version(tile_key(n)) == vn);  // neighbour untouched
    s.invalidate({t}, edits);              // default: neighbours too
    CHECK(s.version(tile_key(n)) == vn + 1);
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

FT_TEST(stroke_coalescing_preserves_the_held_amount_at_any_frame_rate) {
    const LocalFrame a = anchor();
    for (double fps : {30.0, 60.0, 144.0, 500.0}) {
        StrokeCoalescer c;
        StrokeInput in;
        in.held = in.valid = true;
        in.kind = BrushKind::Raise;
        in.radius = 8;
        in.center = a.to_ecef({0, 0, 0});
        const int frames = int(2.0 * fps);
        double total = 0;
        int ops = 0;
        for (int f = 0; f < frames; ++f)
            if (auto op = c.update(1.0 / fps, in, true)) total += op->amount, ++ops;
        in.held = false;
        if (auto op = c.update(1.0 / fps, in, true)) total += op->amount, ++ops;  // release flushes the remainder
        const double expect = c.config().rate_m_per_s * frames / fps;
        CHECK_MSG(std::abs(total - expect) < 1e-9, fps << " fps: total " << total << " vs " << expect);
        CHECK_MSG(ops >= 19 && ops <= 21, fps << " fps: " << ops << " ops for a 2 s hold");  // ~ one per 100 ms
        CHECK(!c.active());
    }
}

FT_TEST(stroke_spacing_emits_early_on_fast_drags) {
    const LocalFrame a = anchor();
    StrokeCoalescer c;
    StrokeInput in;
    in.held = in.valid = true;
    in.kind = BrushKind::Smooth;
    in.radius = 4;
    int ops = 0;
    for (int f = 0; f < 60; ++f) {  // 1 s at 60 fps, dragging 40 m/s: 0.67 m per frame, spacing 2 m
        in.center = a.to_ecef({f * 0.6667, 0, 0});
        if (auto op = c.update(1.0 / 60, in, true)) {
            ++ops;
            CHECK(op->amount > 0 && op->amount <= 1.0);
        }
    }
    CHECK_MSG(ops >= 18, ops << " ops: a fast drag must leave a continuous trail");
}

FT_TEST(stroke_backpressure_holds_input_instead_of_refusing) {
    const LocalFrame a = anchor();
    StrokeCoalescer c;
    StrokeInput in;
    in.held = in.valid = true;
    in.kind = BrushKind::Lower;
    in.radius = 8;
    in.center = a.to_ecef({0, 0, 0});
    double total = 0;
    for (int f = 0; f < 60; ++f)  // 1 s with the save queue full: nothing is emitted, nothing is lost
        if (auto op = c.update(1.0 / 60, in, false)) total += op->amount;
    CHECK(total == 0 && c.held_frames_blocked() > 0);
    in.held = false;  // released while still blocked: the remainder waits
    CHECK(!c.update(1.0 / 60, in, false));
    CHECK(c.active());
    auto op = c.update(1.0 / 60, in, true);  // room again: one op covers the whole second
    CHECK(op && std::abs(op->amount - c.config().rate_m_per_s * 1.0) < 1e-9);
    CHECK(!c.active());
    // Flatten keeps the target fixed at the start of the stroke.
    StrokeCoalescer f;
    in = {};
    in.held = in.valid = true;
    in.kind = BrushKind::Flatten;
    in.radius = 6;
    in.center = a.to_ecef({0, 0, 0});
    in.surface_h = 120.0;
    double target = -1;
    for (int k = 0; k < 30; ++k) {
        in.surface_h = 120.0 + k;  // the surface changes under the brush; the target must not follow it
        if (auto o = f.update(1.0 / 60, in, true)) target = o->target_h;
    }
    CHECK(target == 120.0);
}

// The 200-op burst test above shows refusal is bounded; this is the realistic case: a player holding the
// brush for 12 s at 60 fps (moving, switching brushes), with the real store writer. Nothing may be refused.
FT_TEST(journal_realistic_held_strokes_are_never_refused) {
    const fs::path db = ft::scratch_dir("journal_strokes") / "world.wfsave";
    const SyntheticHeight base(kSeed);
    const LocalFrame a = anchor();
    std::string err;
    auto j = EditJournal::open(db, journal_config(), base, 64, err);
    CHECK_MSG(j != nullptr, err);
    if (!j) return;
    StrokeCoalescer c;
    StrokeInput in;
    in.valid = true;
    in.radius = 8;
    in.surface_h = 140.0;
    const BrushKind kinds[4] = {BrushKind::Raise, BrushKind::Smooth, BrushKind::Lower, BrushKind::Flatten};
    double raise_total = 0, lower_total = 0;
    int raise_frames = 0, lower_frames = 0;  // frames the brush was actually held, per kind
    int64_t refused = 0, ops = 0;
    size_t max_q = 0;
    const auto t0 = Clock::now();
    for (int f = 0; f < 720; ++f) {
        const double t = f / 60.0;
        const int phase = int(t / 3.0);
        in.kind = kinds[phase % 4];
        in.held = std::fmod(t, 3.0) < 2.6;  // 2.6 s strokes with short pauses
        in.center = a.to_ecef({40 * std::cos(t * 0.1), 0, 40 * std::sin(t * 0.1)});  // 4 m/s along a circle
        if (in.held && in.kind == BrushKind::Raise) ++raise_frames;
        if (in.held && in.kind == BrushKind::Lower) ++lower_frames;
        if (auto op = c.update(1.0 / 60, in, j->can_accept())) {
            const int64_t seq = j->submit(*op);
            if (!seq) ++refused;
            else {
                ++ops;
                if (op->kind == BrushKind::Raise) raise_total += op->amount;
                if (op->kind == BrushKind::Lower) lower_total += op->amount;
            }
        }
        max_q = std::max(max_q, j->stats().queued);
        std::this_thread::sleep_until(t0 + std::chrono::microseconds(int64_t((f + 1) * 1e6 / 60)));
    }
    in.held = false;
    for (int f = 0; f < 600 && c.active(); ++f) {
        if (auto op = c.update(1.0 / 60, in, j->can_accept())) {
            if (!j->submit(*op)) ++refused;
            else ++ops;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(16));
    }
    CHECK_MSG(refused == 0 && j->stats().refused == 0, refused << " ops refused");
    CHECK(!c.active());
    // The total applied equals rate x held time exactly, however the ops were cut (about 2.6 s each).
    const double rate = c.config().rate_m_per_s;
    CHECK_MSG(std::abs(raise_total - rate * raise_frames / 60.0) < 1e-9, "raise total " << raise_total << " for " << raise_frames << " frames");
    CHECK_MSG(std::abs(lower_total - rate * lower_frames / 60.0) < 1e-9, "lower total " << lower_total << " for " << lower_frames << " frames");
    CHECK(raise_frames >= 155 && lower_frames >= 155);
    CHECK_MSG(j->flush(120, err), err);
    const auto lat = j->take_durable_latencies();
    std::vector<double> sorted = lat;
    std::sort(sorted.begin(), sorted.end());
    const double p95 = sorted.empty() ? 0 : sorted[size_t(0.95 * (sorted.size() - 1))];
    const uint64_t live = j->live_hash();
    const int64_t accepted = j->stats().accepted;
    j.reset();
    auto s = WorldStore::open(db, journal_config(), err);
    CHECK(s && s->op_count() == accepted && s->state_hash() == live);
    ft::measure("stroke.ops_per_12s_held", double(ops), "ops");
    ft::measure("stroke.refused", double(refused), "ops");
    ft::measure("stroke.max_queued", double(max_q), "ops");
    ft::measure("stroke.blocked_frames", double(c.held_frames_blocked()), "frames");
    ft::measure("stroke.edit_to_durable_ms.p95", p95, "ms");
    ft::measure("stroke.edit_to_durable_ms.max", sorted.empty() ? 0 : sorted.back(), "ms");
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
    // Ops 1-3 are always accepted (the failure happens when the writer reaches op 3). Ops 4-5 are accepted
    // or, if the writer already failed, refused: which one depends on thread timing, not on correctness.
    int64_t accepted = 0;
    for (int k = 0; k < 5; ++k) {
        const int64_t seq = j->submit(op_at(a, 10.0 * k, 0, BrushKind::Raise, 6, 0.5));
        if (k < 3) CHECK(seq == k + 1);
        CHECK(seq == 0 || seq == accepted + 1);  // sequence numbers stay consecutive
        if (seq) accepted = seq;
    }
    CHECK(!j->flush(60, err));
    CHECK_MSG(err.find("not saved") != std::string::npos, err);
    CHECK(j->state(1) == OpState::Committed && j->state(2) == OpState::Committed);
    for (int64_t q = 3; q <= accepted; ++q) CHECK(j->state(q) == OpState::Failed);  // surfaced, not dropped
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
