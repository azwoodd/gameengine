#include "forge/runtime/TileStreamer.hpp"

#include <algorithm>
#include <cmath>
#include <condition_variable>
#include <deque>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <unordered_set>

namespace forge {

namespace {
using Clock = std::chrono::steady_clock;
double ms_since(Clock::time_point t) { return std::chrono::duration<double, std::milli>(Clock::now() - t).count(); }

struct TileState {
    Tile tile;
    uint64_t version = 1;
    bool collision = false;
    bool waiting = true;  // needs a (re)build that has not been queued yet
    bool edit = false;    // the waiting version was caused by an edit
    double dist = 0;
    double rank = 0;
    double reach = 0;     // horizontal centre-to-corner radius
    DVec3 center;         // anchor-local
    Clock::time_point requested = Clock::now();
};

struct Job {
    uint64_t key;
    Tile tile;
    uint64_t version;
    bool collision, edit;
    Clock::time_point requested;
    double priority;
    EditSet snapshot;
};

double priority_of(const TileState& s) {
    const double group = s.edit ? 0.0 : s.collision ? 1.0 : 2.0;
    return group * 1e7 + std::max(0.0, s.rank);
}
}  // namespace

struct TileStreamer::Impl {
    const HeightSource& base;
    StreamConfig cfg;
    WorkerHook hook;
    LocalFrame anchor;
    // Frame thread only.
    std::unordered_map<uint64_t, TileState> tiles;
    std::vector<uint64_t> unloads;
    // Shared with workers.
    mutable std::mutex m;
    std::condition_variable cv;
    std::deque<Job> queue;
    std::vector<TileResult> results;
    size_t in_flight = 0;
    bool stop = false;
    StreamStats stats;
    std::vector<std::thread> workers;

    Impl(const HeightSource& b, StreamConfig c, WorkerHook h, const LocalFrame& a) : base(b), cfg(c), hook(std::move(h)), anchor(a) {}

    void worker() {
        for (;;) {
            Job job;
            {
                std::unique_lock<std::mutex> lk(m);
                cv.wait(lk, [&] { return stop || (!queue.empty() && results.size() < cfg.max_results); });
                if (stop) return;
                job = std::move(queue.front());
                queue.pop_front();
                ++in_flight;
            }
            TileResult r;
            r.tile = job.tile;
            r.key = job.key;
            r.version = job.version;
            r.collision = job.collision;
            r.edit = job.edit;
            r.requested = job.requested;
            const auto t0 = Clock::now();
            EditedHeight heights(base, job.snapshot);
            r.mesh = build_tile_mesh(job.tile, heights);
            r.build_ms = ms_since(t0);
            if (hook) {
                const auto t1 = Clock::now();
                r.payload = hook(r.mesh);
                r.hook_ms = ms_since(t1);
            }
            std::lock_guard<std::mutex> lk(m);
            --in_flight;
            ++stats.built;
            results.push_back(std::move(r));
            stats.max_results = std::max(stats.max_results, results.size());
        }
    }

    void fill(TileState& s, const DVec3& focus) const {
        s.center = anchor.to_local(tile_center_ecef(s.tile));
        s.reach = 0;
        for (int c = 0; c < 4; ++c) {
            const DVec3 p = anchor.to_local(lattice_ecef(tile_corner(s.tile, c & 1, c >> 1, kChunkLevel), 0.0));
            s.reach = std::max(s.reach, std::hypot(p.x - s.center.x, p.z - s.center.z));
        }
        s.dist = std::hypot(s.center.x - focus.x, s.center.z - focus.z) - s.reach;
    }

    EditSet snapshot(const Tile& t, const EditSet& edits) const {
        EditSet snap;
        for (int dj = -1; dj <= 1; ++dj)
            for (int di = -1; di <= 1; ++di) {
                Tile n = t;
                if ((di || dj) && !tile_neighbor(t, di, dj, n)) continue;
                const uint64_t k = tile_key(n);
                if (const Raster* r = edits.find(k)) snap.set(k, *r);
            }
        return snap;
    }

    // Queues the waiting tiles by priority; keeps at most max_queued jobs (lowest priority go back to waiting).
    void dispatch(const EditSet& edits) {
        std::vector<uint64_t> ready;
        for (auto& [k, s] : tiles)
            if (s.waiting) ready.push_back(k);
        std::lock_guard<std::mutex> lk(m);
        // Re-prioritise queued jobs for the current focus; drop jobs of unloaded or superseded tiles.
        std::deque<Job> keep;
        for (auto& j : queue) {
            auto it = tiles.find(j.key);
            if (it == tiles.end() || it->second.version != j.version) continue;
            j.priority = priority_of(it->second);
            keep.push_back(std::move(j));
        }
        queue.swap(keep);
        std::sort(ready.begin(), ready.end(), [&](uint64_t a, uint64_t b) { return priority_of(tiles.at(a)) < priority_of(tiles.at(b)); });
        for (uint64_t k : ready) {
            TileState& s = tiles.at(k);
            const double p = priority_of(s);
            if (queue.size() >= cfg.max_queued && p >= queue.back().priority) break;
            Job j{k, s.tile, s.version, s.collision, s.edit, s.requested, p, snapshot(s.tile, edits)};
            auto pos = std::upper_bound(queue.begin(), queue.end(), p, [](double v, const Job& x) { return v < x.priority; });
            queue.insert(pos, std::move(j));
            s.waiting = false;
            if (queue.size() > cfg.max_queued) {  // evict the lowest priority job back to waiting
                tiles.at(queue.back().key).waiting = true;
                queue.pop_back();
            }
        }
        size_t waiting = 0;
        for (auto& [k, s] : tiles) waiting += s.waiting;
        stats.waiting = waiting;
        stats.max_waiting = std::max(stats.max_waiting, waiting);
        stats.queued = queue.size();
        stats.max_queued = std::max(stats.max_queued, queue.size());
        cv.notify_all();
    }
};

TileStreamer::TileStreamer(const HeightSource& base, const LocalFrame& anchor, StreamConfig cfg, WorkerHook hook)
    : d_(std::make_unique<Impl>(base, cfg, std::move(hook), anchor)), anchor_(anchor) {
    for (int i = 0; i < std::max(1, cfg.workers); ++i) d_->workers.emplace_back(&Impl::worker, d_.get());
}

TileStreamer::~TileStreamer() {
    {
        std::lock_guard<std::mutex> lk(d_->m);
        d_->stop = true;
    }
    d_->cv.notify_all();
    for (auto& w : d_->workers) w.join();
}

double TileStreamer::tile_distance(const Tile& t, const DVec3& focus) const {
    TileState s;
    s.tile = t;
    d_->fill(s, focus);
    return s.dist;
}

void TileStreamer::update(const DVec3& focus, const EditSet& edits, DVec3 lead) {
    auto& tiles = d_->tiles;
    const double keep_radius = d_->cfg.load_radius + d_->cfg.unload_margin;
    // Wanted set: flood fill from the focus tile over edge neighbours while tiles are within the radius.
    const Tile start = tile_at(anchor_.to_ecef(focus), kChunkLevel);
    std::unordered_set<uint64_t> seen{tile_key(start)};
    std::vector<Tile> frontier{start};
    std::unordered_set<uint64_t> want;
    while (!frontier.empty()) {
        const Tile t = frontier.back();
        frontier.pop_back();
        const uint64_t k = tile_key(t);
        auto it = tiles.find(k);
        double dist;
        if (it != tiles.end()) {
            it->second.dist = std::hypot(it->second.center.x - focus.x, it->second.center.z - focus.z) - it->second.reach;
            dist = it->second.dist;
        } else {
            dist = tile_distance(t, focus);
        }
        if (dist > d_->cfg.load_radius && !(t == start)) continue;
        if (it==tiles.end() && d_->cfg.source_ready && !d_->cfg.source_ready(t)) continue;
        want.insert(k);
        if (it == tiles.end()) {
            TileState s;
            s.tile = t;
            d_->fill(s, focus);
            tiles.emplace(k, s);
        }
        static const int dirs[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
        for (auto& dd : dirs) {
            Tile n;
            if (tile_neighbor(t, dd[0], dd[1], n) && seen.insert(tile_key(n)).second) frontier.push_back(n);
        }
    }
    for (auto it = tiles.begin(); it != tiles.end();) {
        TileState& s = it->second;
        if (!want.count(it->first)) s.dist = std::hypot(s.center.x - focus.x, s.center.z - focus.z) - s.reach;
        if (!want.count(it->first) && s.dist > keep_radius) {
            d_->unloads.push_back(it->first);
            ++d_->stats.unloaded;
            it = tiles.erase(it);
            continue;
        }
        s.collision = s.dist <= d_->cfg.collision_radius;
        // Bias work toward the route without shifting the unload or collision horizon.
        s.rank=s.dist;
        if (s.dist>24 && (lead.x!=0 || lead.z!=0)) {
            double future=std::hypot(s.center.x-focus.x-lead.x,s.center.z-focus.z-lead.z)-s.reach;
            s.rank=std::max(24.,s.dist*.35+future*.65);
        }
        ++it;
    }
    d_->stats.wanted = tiles.size();
    d_->dispatch(edits);
}

void TileStreamer::invalidate(const std::vector<Tile>& changed, const EditSet& edits, bool with_neighbours) {
    const auto now = Clock::now();
    std::unordered_set<uint64_t> done;
    const int span = with_neighbours ? 1 : 0;
    for (const Tile& t : changed)
        for (int dj = -span; dj <= span; ++dj)
            for (int di = -span; di <= span; ++di) {
                Tile n = t;
                if ((di || dj) && !tile_neighbor(t, di, dj, n)) continue;
                const uint64_t k = tile_key(n);
                if (!done.insert(k).second) continue;
                auto it = d_->tiles.find(k);
                if (it == d_->tiles.end()) continue;  // not resident: it is built from current edits when it loads
                ++it->second.version;
                it->second.waiting = true;
                it->second.edit = true;
                it->second.requested = now;
            }
    d_->dispatch(edits);
}

std::vector<TileResult> TileStreamer::take_results(size_t max) {
    std::vector<TileResult> got;
    {
        std::lock_guard<std::mutex> lk(d_->m);
        const size_t n = std::min(max, d_->results.size());
        for (size_t i = 0; i < n; ++i) got.push_back(std::move(d_->results[i]));
        d_->results.erase(d_->results.begin(), d_->results.begin() + std::ptrdiff_t(n));
        d_->stats.results = d_->results.size();
    }
    d_->cv.notify_all();  // room for workers that paused on a full result list
    std::vector<TileResult> current;
    for (auto& r : got) {
        auto it = d_->tiles.find(r.key);
        if (it == d_->tiles.end() || it->second.version != r.version) {
            std::lock_guard<std::mutex> lk(d_->m);
            ++d_->stats.dropped_stale;
            continue;
        }
        if (!it->second.waiting) it->second.edit = false;
        current.push_back(std::move(r));
    }
    return current;
}

std::vector<uint64_t> TileStreamer::take_unloads() { return std::exchange(d_->unloads, {}); }

bool TileStreamer::wanted(uint64_t key) const { return d_->tiles.count(key) != 0; }

bool TileStreamer::collision_tile(uint64_t key) const {
    auto it = d_->tiles.find(key);
    return it != d_->tiles.end() && it->second.collision;
}

uint64_t TileStreamer::version(uint64_t key) const {
    auto it = d_->tiles.find(key);
    return it == d_->tiles.end() ? 0 : it->second.version;
}

StreamStats TileStreamer::stats() const {
    std::lock_guard<std::mutex> lk(d_->m);
    StreamStats s = d_->stats;
    s.in_flight = d_->in_flight;
    s.results = d_->results.size();
    s.queued = d_->queue.size();
    return s;
}

}  // namespace forge
