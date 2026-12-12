#pragma once
// Shared synthetic fixture for the tree tests: a pilot stand centred on a chunk-tile corner near the
// Loweswater spawn, on the synthetic terrain (no baked pack, no game data).
#include <algorithm>
#include <cmath>
#include <map>
#include <vector>

#include "forge/ecology/TreeStand.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/geo/Geodesy.hpp"

namespace treefx {

using namespace forge;
using namespace forge::eco;

constexpr uint64_t kWorldSeed = 0x57414C4B53454544ull;  // "WALKSEED", the forge tests' synthetic world
constexpr double kSpawnLat = 54.57750791559553, kSpawnLon = -3.351243678446849;

inline StandConfig stand_config(uint64_t seed = kWorldSeed, uint32_t major = 1, uint32_t minor = 0, double density = 0.14) {
    StandConfig c;
    c.world_seed = seed;
    c.generator = {major, minor};
    c.exclusion_radius_m = 3.0;
    c.density = [density](const DVec3&) { return density; };
    return c;
}

struct StandArea {
    Tile corner_tile;   // the stand centre is this tile's (1, 1) corner
    LocalFrame frame;   // at the stand centre; engine axes (+X east, +Y up, -Z north)
    double half = 125;  // half the square's side (m)
    double halo = 3;    // halo band beyond the square (m)
    std::vector<Tile> tiles;  // chunk tiles intersecting the square plus halo, key order
};

inline std::vector<Tile> tiles_covering(const LocalFrame& f, double half) {
    std::map<uint64_t, Tile> found;
    const double reach = half + 25.0;  // tiles are ~150 m: a 25 m sampling step cannot miss one
    for (double z = -reach; z <= reach + 1e-9; z += 25.0)
        for (double x = -reach; x <= reach + 1e-9; x += 25.0) {
            const Tile t = tile_at(f.to_ecef({x, 0.0, z}), kChunkLevel);
            found.emplace(tile_key(t), t);
        }
    std::vector<Tile> out;
    for (auto& [k, t] : found) out.push_back(t);
    return out;
}

inline StandArea pilot_area(double half = 125.0, double halo = 3.0) {
    StandArea a;
    a.corner_tile = tile_at(geodetic_to_ecef({deg2rad(kSpawnLat), deg2rad(kSpawnLon), 0.0}), kChunkLevel);
    a.frame = LocalFrame::at_ecef(lattice_ecef(tile_corner(a.corner_tile, 1, 1, kSampleLevel), 0.0));
    a.half = half;
    a.halo = halo;
    a.tiles = tiles_covering(a.frame, half + halo);
    return a;
}

enum class Zone { Outside, Core, Halo };
inline Zone zone(const StandArea& a, const DVec3& foot) {
    const DVec3 l = a.frame.to_local(foot);
    const double m = std::max(std::abs(l.x), std::abs(l.z));
    return m <= a.half ? Zone::Core : m <= a.half + a.halo ? Zone::Halo : Zone::Outside;
}

inline std::vector<TreeSite> make_sites(const std::vector<Candidate>& cands, const HeightSource& h) {
    std::vector<TreeSite> out;
    out.reserve(cands.size());
    for (const Candidate& c : cands) out.push_back(make_site(c, h));
    return out;
}

inline std::vector<uint64_t> keys_of(const std::vector<Candidate>& cands) {
    std::vector<uint64_t> k;
    for (const Candidate& c : cands) k.push_back(c.key);
    return k;
}

}  // namespace treefx
