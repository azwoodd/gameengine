#pragma once
// Canonical terrain tile streaming (M1b, S2). Engine-independent: the frame thread asks for the tiles
// around a focus point; worker threads build tile meshes (and, through an optional hook, collision
// shapes) from immutable snapshots of the edit rasters; the frame thread takes finished results and
// owns every GPU and physics change.
//
// Guarantees:
// - Bounded work: at most `max_queued` jobs wait for a worker, at most `max_results` finished results
//   wait for the frame thread (workers pause when it is full). Other wanted tiles wait as keys only.
// - Priority: edit regenerations first, then tiles inside the collision radius, then the rest, each
//   nearest first.
// - No stale overwrites: every tile has a version, bumped by each edit that touches it; a result whose
//   version is not the tile's current version (or whose tile was unloaded) is dropped.
// - Nothing disappears early: an edit never unloads a tile; the caller keeps the old mesh and body until
//   the newer result replaces them. Tiles unload only beyond load_radius + unload_margin.
#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <vector>

#include "forge/geo/Frames.hpp"
#include "forge/terrain/TerrainEdits.hpp"
#include "forge/terrain/TileMesh.hpp"

namespace forge {

struct StreamConfig {
    double load_radius = 600.0;       // horizontal distance from the focus to a tile's nearest point (m)
    double collision_radius = 220.0;  // tiles this close are "collision" tiles (higher priority)
    double unload_margin = 80.0;      // hysteresis before a tile is released
    int workers = 2;
    size_t max_queued = 12;
    size_t max_results = 12;
    std::function<bool(const Tile&)> source_ready;
};

struct TileResult {
    Tile tile;
    uint64_t key = 0;
    uint64_t version = 0;
    bool collision = false;            // inside the collision radius when it was queued
    TileMesh mesh;
    std::shared_ptr<void> payload;     // from the worker hook (e.g. a collision shape)
    double build_ms = 0;               // mesh build time on the worker
    double hook_ms = 0;                // worker hook time
    std::chrono::steady_clock::time_point requested;  // when this version was requested (edit latency)
    bool edit = false;                 // this version was caused by an edit
};

struct StreamStats {
    size_t wanted = 0, waiting = 0, queued = 0, in_flight = 0, results = 0;
    size_t max_waiting = 0, max_queued = 0, max_results = 0;
    uint64_t built = 0, dropped_stale = 0, unloaded = 0;
};

class TileStreamer {
public:
    using WorkerHook = std::function<std::shared_ptr<void>(const TileMesh&)>;
    TileStreamer(const HeightSource& base, const LocalFrame& anchor, StreamConfig cfg, WorkerHook hook = {});
    ~TileStreamer();
    TileStreamer(const TileStreamer&) = delete;
    TileStreamer& operator=(const TileStreamer&) = delete;

    // Frame thread. focus is in the anchor's local frame (metres, engine axes). `edits` is the frame
    // thread's live edit set; jobs copy the rasters they need when they are queued.
    void update(const DVec3& focus_local, const EditSet& edits, DVec3 lead = {});
    // Frame thread: these tiles' rasters changed. The tiles and their 8 neighbours (normals read one sample
    // across tile edges) get new versions and are rebuilt first. With with_neighbours = false only the
    // given tiles are rebuilt: the caller has already chosen every tile the edit reaches (halo included).
    void invalidate(const std::vector<Tile>& changed, const EditSet& edits, bool with_neighbours = true);
    std::vector<TileResult> take_results(size_t max);
    std::vector<uint64_t> take_unloads();
    // Horizontal distance (m) from the focus to the nearest point of the tile (approximate: centre distance
    // minus the tile's half-diagonal), in the anchor frame.
    double tile_distance(const Tile& t, const DVec3& focus_local) const;
    bool wanted(uint64_t key) const;
    bool collision_tile(uint64_t key) const;
    uint64_t version(uint64_t key) const;
    StreamStats stats() const;
    const LocalFrame& anchor() const { return anchor_; }

    struct Impl;

private:
    std::unique_ptr<Impl> d_;
    LocalFrame anchor_;
};

}  // namespace forge
