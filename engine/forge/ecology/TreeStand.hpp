#pragma once
// Pilot tree stand: immutable candidates, gameplay acceptance and physical anchors (S3; contracts A3, A5;
// D-24, D-25). Headless and independent of the visual scatterer in engine/app/WorldForgeNature.cpp: no
// draw vectors, material variants, camera distance, visual scale or visual RNG.
//
// Candidates. Each chunk tile (level kChunkLevel, 128 x 128 sample intervals) has one tree candidate per
// 2 x 2 stratum, index (j / 2) * 64 + (i / 2). Its position is a pure integer function of its natural-site
// key: tile-relative sample coordinates in units of 1/65536 interval, jittered within (0.12, 1.88)
// intervals of the stratum origin, so every candidate lies strictly inside its owning tile. The foot point
// (on the ellipsoid) never changes. The root is on the terrain triangle that TileMesh draws (cell diagonal
// a-c, triangles (a, b, c) and (a, c, d)), so a brush edit moves the root height only.
//
// Acceptance (gameplay, never display): a candidate passes the density test when
// hash01(key, density salt) < density(foot), with the density taken from pinned base fields only. It is
// accepted when it passes and no stronger passing candidate lies within the exclusion radius (foot-point
// chord distance). Strength is (priority hash, key). The rule reads only a fixed neighbourhood, so any
// evaluation order, tile subset or halo gives the same answer. Player terrain edits do not enter it.
#include <cstdint>
#include <functional>
#include <vector>

#include "forge/ecology/NaturalSite.hpp"
#include "forge/geo/CubeTile.hpp"
#include "forge/terrain/HeightSource.hpp"

namespace forge::eco {

constexpr int kStrataPerEdge = kChunkIntervals / 2;              // 64
constexpr int kStrataPerTile = kStrataPerEdge * kStrataPerEdge;  // 4096
constexpr int64_t kSubUnits = 65536;                              // candidate quantum per sample interval
constexpr const char* kTreeGenerator = "ecology.trees";

struct GeneratorVersion {
    uint32_t major = 1;
    uint32_t minor = 0;  // never part of a key
};

struct Candidate {
    NaturalSiteTuple tuple;
    uint64_t key = 0;
    Tile tile;
    int64_t s_q = 0, t_q = 0;  // tile-relative sample coordinates, units of 1/kSubUnits interval
    DVec3 foot;                // ECEF on the ellipsoid (h = 0)
};

struct StandConfig {
    uint64_t world_seed = 0;
    GeneratorVersion generator;
    double exclusion_radius_m = 3.0;  // trunk spacing; also the halo width
    // Gameplay acceptance probability in [0, 1] at a foot point, from pinned base fields only.
    std::function<double(const DVec3& foot)> density;
};

Candidate make_candidate(const Tile& t, uint32_t index, const StandConfig& cfg);
std::vector<Candidate> tile_candidates(const Tile& t, const StandConfig& cfg);  // index order, 4096
bool passes_density(const Candidate& c, const StandConfig& cfg);

// Species variants are attributes chosen from the key, never part of it.
enum class Species : uint8_t { Oak = 1, Birch = 2, Hazel = 3 };
const char* species_name(Species s);

// Physical dimensions in integer millimetres (independent of meshes and rendering).
struct TreeDimensions {
    int32_t height_mm = 0;
    int32_t dbh_mm = 0;            // stem diameter at 1.3 m
    int32_t base_diameter_mm = 0;  // trunk diameter at the root (finite trunk geometry for contact)
    int32_t bole_mm = 0;           // clear trunk height (finite trunk geometry for contact)
    int32_t crown_radius_mm = 0;
    bool operator==(const TreeDimensions&) const = default;
};

// Canonical anchor (A3): owning tile, root point in ECEF doubles, orientation whose columns are the body
// X, Y and Z axes in ECEF. Body Y is the ellipsoid normal at the root (trees grow vertically).
struct Anchor {
    uint64_t tile_key = 0;
    DVec3 ecef;
    DMat3 orient;
    DVec3 up() const { return orient.col(1); }
};

struct TreeSite {
    Candidate cand;
    Species species = Species::Oak;
    TreeDimensions dims;
    Anchor anchor;
    uint64_t key() const { return cand.key; }
};

Species site_species(uint64_t key);
TreeDimensions site_dimensions(uint64_t key, Species s);
// Root on the TileMesh terrain triangle under the candidate, from `heights` (base or edited).
DVec3 root_point(const Candidate& c, const HeightSource& heights);
TreeSite make_site(const Candidate& c, const HeightSource& heights);
// Algebraic ellipsoid frame at a point: east, north, up (no transcendental functions).
void ellipsoid_enu(const DVec3& p, DVec3& east, DVec3& north, DVec3& up);

struct AcceptStats {
    size_t tiles_generated = 0;   // owners plus halo tiles whose candidates were generated
    size_t candidates = 0;        // candidates generated (owners and halo)
    size_t owned = 0;             // candidates of the owner tiles
    size_t passed_density = 0;    // owned candidates passing the density test
    size_t accepted = 0;          // owned candidates accepted
};
// Accepted candidates owned by `owners`, sorted by (tile key, site index). Neighbouring tiles are
// generated as a halo. Calling it once per tile or once for all tiles gives the same union.
std::vector<Candidate> accept_owned(const std::vector<Tile>& owners, const StandConfig& cfg, AcceptStats* stats = nullptr);

// D-24: a renderer drawing a fraction of the stand selects sites by key; the gameplay stand is unaffected
// and nothing is renumbered. Nested: shown at f1 implies shown at f2 >= f1.
bool shown_at_display_density(uint64_t key, double fraction);

// Order-independent digests over sorted keys, and over keys with immutable coordinates, species,
// dimensions and root position (0.1 mm).
uint64_t keys_digest(std::vector<uint64_t> keys);
uint64_t sites_digest(const std::vector<TreeSite>& sites);

}  // namespace forge::eco
