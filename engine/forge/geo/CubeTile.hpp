#pragma once
// Cube-sphere planet addressing (contracts A1, A2; research/worldforge/systems/S18-planet-addressing.md).
//
// Six faces, equal-angle (tangent) warp, hierarchical tiles. A tile key packs
//   face (3 bits) | level (5 bits) | i (28 bits) | j (28 bits)
// so keys are globally unique for levels 0..27.
//
// Terrain samples live on an integer lattice. A lattice point is stored as integer cube coordinates
// (CubeInt): for lattice level L every component is in [-2^L, 2^L] and at least one has magnitude 2^L.
// The same physical point has the same CubeInt whichever face it is reached from, so its direction
// and its height are face-independent by construction. Points on cube edges and corners belong to
// 2 or 3 faces; the canonical owner is the lowest face index (see canonical_face).
#include <cstdint>

#include "forge/geo/Vec.hpp"

namespace forge {

constexpr int kMaxTileLevel = 27;
constexpr int kChunkLevel = 16;                       // canonical runtime chunk (~150 m)
constexpr int kChunkIntervals = 128;                  // sample intervals per chunk edge
constexpr int kChunkSamples = kChunkIntervals + 1;    // 129 x 129 samples
constexpr int kSampleLevel = kChunkLevel + 7;         // lattice level of chunk samples (23)

struct Tile {
    int face = 0;
    int level = 0;
    uint32_t i = 0, j = 0;
    bool operator==(const Tile&) const = default;
};

uint64_t tile_key(const Tile& t);
// Returns false for keys that do not name a valid tile.
bool tile_from_key(uint64_t key, Tile& out);
bool tile_valid(const Tile& t);

struct CubeInt {
    int64_t c[3] = {0, 0, 0};
    int level = 0;
    bool operator==(const CubeInt&) const = default;
};

// Face axes: normal n, tangents u (i direction) and v (j direction); u x v = n.
void face_axes(int face, int n[3], int u[3], int v[3]);

// Lattice point (I, J) of a face at lattice level L. I and J may lie one step outside [0, 2^L]; the
// point is then folded onto the adjacent face. Returns false only when both overhang (cube corner).
bool lattice_point(int face, int level, int64_t I, int64_t J, CubeInt& out);
int canonical_face(const CubeInt& p);
bool on_face(const CubeInt& p, int face);
void face_coords(const CubeInt& p, int face, int64_t& I, int64_t& J);
// face (3) | level (5) | I (28) | J (28) of the canonical face. Valid for lattice levels <= 27.
uint64_t canonical_sample_key(const CubeInt& p);
// Same point expressed at a finer lattice level (exact).
CubeInt to_level(const CubeInt& p, int level);

// Unit direction from the planet centre. Face-independent and deterministic.
DVec3 lattice_direction(const CubeInt& p);
// Point on the WGS84 ellipsoid along a geocentric direction, raised by h along the ellipsoid normal.
DVec3 ellipsoid_point(DVec3 dir, double h, DVec3* normal_out = nullptr);
DVec3 lattice_ecef(const CubeInt& p, double h, DVec3* normal_out = nullptr);

// Tile containing the foot point of ecef on the ellipsoid; independent of height.
Tile tile_at(DVec3 ecef, int level);
// Neighbour across (di, dj) in {-1, 0, 1}^2. Crosses face edges. Returns false where the diagonal
// neighbour does not exist (cube corners).
bool tile_neighbor(const Tile& t, int di, int dj, Tile& out);
// Corner (ci, cj) in {0,1}^2 of a tile as a lattice point at lattice level L >= t.level.
CubeInt tile_corner(const Tile& t, int ci, int cj, int lattice_level);
// Centre of a tile on the ellipsoid surface (h = 0).
DVec3 tile_center_ecef(const Tile& t);

}  // namespace forge
