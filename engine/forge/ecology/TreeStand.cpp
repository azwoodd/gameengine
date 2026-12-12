#include "forge/ecology/TreeStand.hpp"

#include <algorithm>
#include <cmath>
#include <map>
#include <set>
#include <unordered_map>

#include "forge/geo/Geodesy.hpp"
#include "forge/geo/Hash.hpp"

namespace forge::eco {

namespace {

// Salts separate the independent per-site draws. Changing any of them is a generator major change.
constexpr uint64_t kSaltJitterS = 0x4A49'5454'4552'5F53ull;   // "JITTER_S"
constexpr uint64_t kSaltJitterT = 0x4A49'5454'4552'5F54ull;   // "JITTER_T"
constexpr uint64_t kSaltDensity = 0x4445'4E53'4954'5931ull;   // "DENSITY1"
constexpr uint64_t kSaltPriority = 0x5052'494F'5249'5459ull;  // "PRIORITY"
constexpr uint64_t kSaltSpecies = 0x5350'4543'4945'5331ull;   // "SPECIES1"
constexpr uint64_t kSaltSize1 = 0x5349'5A45'5F5F'5F31ull;     // "SIZE___1"
constexpr uint64_t kSaltSize2 = 0x5349'5A45'5F5F'5F32ull;     // "SIZE___2"
constexpr uint64_t kSaltYaw = 0x5941'575F'5F5F'5F31ull;       // "YAW____1"
constexpr uint64_t kSaltDisplay = 0x4449'5350'4C41'5931ull;   // "DISPLAY1"
constexpr uint64_t kDigestSeed = 0x5354'414E'4444'4731ull;    // "STANDDG1"

constexpr int64_t kJitterLo = 7864;      // 0.12 interval
constexpr int64_t kJitterSpan = 115343;  // 1.76 interval

uint64_t salted(uint64_t key, uint64_t salt) { return mix64(key ^ salt); }

// Lattice point (i, j) of a chunk tile's sample grid. Candidates lie strictly inside their tile, so
// 0 <= i, j <= 128 and no folding onto another face is needed.
CubeInt sample_point(const Tile& t, int64_t i, int64_t j) {
    CubeInt c;
    lattice_point(t.face, kSampleLevel, (int64_t)t.i * kChunkIntervals + i, (int64_t)t.j * kChunkIntervals + j, c);
    return c;
}

// TileMesh's cell triangulation: diagonal a-c, triangles (a, b, c) for fs > ft and (a, c, d) otherwise.
DVec3 on_triangle(DVec3 a, DVec3 b, DVec3 c, DVec3 d, double fs, double ft) {
    return fs > ft ? a * (1.0 - fs) + b * (fs - ft) + c * ft : a * (1.0 - ft) + c * fs + d * (ft - fs);
}

template <class Corner>
DVec3 interpolate(int64_t s_q, int64_t t_q, Corner corner) {
    const int64_t ci = s_q / kSubUnits, cj = t_q / kSubUnits;
    const double fs = (double)(s_q - ci * kSubUnits) / (double)kSubUnits;
    const double ft = (double)(t_q - cj * kSubUnits) / (double)kSubUnits;
    return on_triangle(corner(ci, cj), corner(ci + 1, cj), corner(ci + 1, cj + 1), corner(ci, cj + 1), fs, ft);
}

// Identity and immutable coordinates; foot point left for the caller.
Candidate candidate_core(const Tile& t, uint32_t index, const StandConfig& cfg) {
    Candidate c;
    c.tile = t;
    c.tuple = {cfg.world_seed, kLayerTrees, kGroupWoody, cfg.generator.major, tile_key(t), index};
    c.key = natural_site_key(c.tuple);
    const int64_t si = index % kStrataPerEdge, sj = index / kStrataPerEdge;
    c.s_q = 2 * si * kSubUnits + kJitterLo + (int64_t)(salted(c.key, kSaltJitterS) % (uint64_t)kJitterSpan);
    c.t_q = 2 * sj * kSubUnits + kJitterLo + (int64_t)(salted(c.key, kSaltJitterT) % (uint64_t)kJitterSpan);
    return c;
}

struct Strength {
    uint64_t priority, key;
    bool operator<(const Strength& o) const { return priority != o.priority ? priority < o.priority : key < o.key; }
};
Strength strength(const Candidate& c) { return {salted(c.key, kSaltPriority), c.key}; }

uint64_t cell_key(int64_t x, int64_t y, int64_t z) {
    return hash_combine(hash_combine(hash_combine(0, (uint64_t)x), (uint64_t)y), (uint64_t)z);
}

}  // namespace

Candidate make_candidate(const Tile& t, uint32_t index, const StandConfig& cfg) {
    Candidate c = candidate_core(t, index, cfg);
    c.foot = interpolate(c.s_q, c.t_q, [&](int64_t i, int64_t j) { return lattice_ecef(sample_point(t, i, j), 0.0); });
    return c;
}

std::vector<Candidate> tile_candidates(const Tile& t, const StandConfig& cfg) {
    // Same arithmetic as make_candidate, with the 129 x 129 foot points computed once.
    std::vector<DVec3> grid((size_t)kChunkSamples * kChunkSamples);
    for (int j = 0; j < kChunkSamples; ++j)
        for (int i = 0; i < kChunkSamples; ++i) grid[(size_t)j * kChunkSamples + i] = lattice_ecef(sample_point(t, i, j), 0.0);
    std::vector<Candidate> out;
    out.reserve(kStrataPerTile);
    for (uint32_t index = 0; index < (uint32_t)kStrataPerTile; ++index) {
        Candidate c = candidate_core(t, index, cfg);
        c.foot = interpolate(c.s_q, c.t_q, [&](int64_t i, int64_t j) { return grid[(size_t)j * kChunkSamples + (size_t)i]; });
        out.push_back(c);
    }
    return out;
}

bool passes_density(const Candidate& c, const StandConfig& cfg) {
    const double d = cfg.density ? cfg.density(c.foot) : 0.0;
    return hash01(salted(c.key, kSaltDensity)) < d;
}

const char* species_name(Species s) {
    switch (s) {
        case Species::Oak: return "oak";
        case Species::Birch: return "birch";
        case Species::Hazel: return "hazel";
    }
    return "unknown";
}

Species site_species(uint64_t key) {
    const double u = hash01(salted(key, kSaltSpecies));
    return u < 0.50 ? Species::Oak : u < 0.80 ? Species::Birch : Species::Hazel;
}

TreeDimensions site_dimensions(uint64_t key, Species s) {
    struct Range {
        int32_t h_lo, h_hi, d_lo, d_hi;
    };
    // Species table v1 (test values; tuned later with the owner). Integer millimetres.
    const Range r = s == Species::Oak ? Range{12000, 22000, 300, 700}
                  : s == Species::Birch ? Range{10000, 18000, 180, 400}
                                        : Range{4000, 7000, 80, 160};
    const double u1 = hash01(salted(key, kSaltSize1)), u2 = hash01(salted(key, kSaltSize2));
    TreeDimensions d;
    d.height_mm = r.h_lo + (int32_t)std::llround((double)(r.h_hi - r.h_lo) * u1);
    d.dbh_mm = r.d_lo + (int32_t)std::llround((double)(r.d_hi - r.d_lo) * (0.7 * u1 + 0.3 * u2));
    d.base_diameter_mm = d.dbh_mm * 115 / 100;
    d.bole_mm = std::max<int32_t>(2000, d.height_mm * 35 / 100);
    d.crown_radius_mm = d.height_mm * 22 / 100;
    return d;
}

DVec3 root_point(const Candidate& c, const HeightSource& heights) {
    return interpolate(c.s_q, c.t_q, [&](int64_t i, int64_t j) {
        const CubeInt p = sample_point(c.tile, i, j);
        return lattice_ecef(p, heights.height_mm(p) / 1000.0);
    });
}

void ellipsoid_enu(const DVec3& p, DVec3& east, DVec3& north, DVec3& up) {
    constexpr double a2 = wgs84::a * wgs84::a, b2 = wgs84::b * wgs84::b;
    up = normalize(DVec3{p.x / a2, p.y / a2, p.z / b2});
    const DVec3 e{-p.y, p.x, 0.0};
    east = length(e) > 1e-9 ? normalize(e) : DVec3{0.0, 1.0, 0.0};
    north = cross(up, east);
}

TreeSite make_site(const Candidate& c, const HeightSource& heights) {
    TreeSite s;
    s.cand = c;
    s.species = site_species(c.key);
    s.dims = site_dimensions(c.key, s.species);
    // Orientation from the foot point, so terrain edits never rotate a tree; yaw from a hashed unit disc
    // sample (algebraic: no sin/cos).
    DVec3 east, north, up;
    ellipsoid_enu(c.foot, east, north, up);
    double cx = 1.0, cy = 0.0;
    const uint64_t seed = salted(c.key, kSaltYaw);
    for (uint64_t k = 0; k < 32; ++k) {
        const double x = 2.0 * hash01(hash_combine(seed, 2 * k)) - 1.0, y = 2.0 * hash01(hash_combine(seed, 2 * k + 1)) - 1.0;
        const double r2 = x * x + y * y;
        if (r2 > 0.0625 && r2 <= 1.0) {
            const double l = std::sqrt(r2);
            cx = x / l, cy = y / l;
            break;
        }
    }
    const DVec3 bx = east * cx + north * cy, by = up, bz = cross(bx, by);
    s.anchor.tile_key = tile_key(c.tile);
    s.anchor.ecef = root_point(c, heights);
    s.anchor.orient = transpose(DMat3::from_rows(bx, by, bz));  // columns are the body axes
    return s;
}

std::vector<Candidate> accept_owned(const std::vector<Tile>& owners, const StandConfig& cfg, AcceptStats* stats) {
    std::set<uint64_t> owner_keys;
    std::map<uint64_t, Tile> tiles;  // owners and their halo, in key order
    for (const Tile& o : owners) {
        owner_keys.insert(tile_key(o));
        for (int dj = -1; dj <= 1; ++dj)
            for (int di = -1; di <= 1; ++di) {
                Tile n;
                if (tile_neighbor(o, di, dj, n)) tiles.emplace(tile_key(n), n);
            }
    }
    std::vector<Candidate> pool;
    std::vector<uint8_t> owned, pass;
    pool.reserve(tiles.size() * kStrataPerTile);
    for (const auto& [k, t] : tiles) {
        const bool own = owner_keys.count(k) != 0;
        for (Candidate& c : tile_candidates(t, cfg)) {
            pass.push_back(passes_density(c, cfg) ? 1 : 0);
            owned.push_back(own ? 1 : 0);
            pool.push_back(c);
        }
    }
    const double r = cfg.exclusion_radius_m, r2 = r * r, h = std::max(r, 0.5);
    std::unordered_map<uint64_t, std::vector<uint32_t>> grid;
    auto cell = [&](double v) { return (int64_t)std::floor(v / h); };
    for (uint32_t k = 0; k < (uint32_t)pool.size(); ++k)
        if (pass[k]) grid[cell_key(cell(pool[k].foot.x), cell(pool[k].foot.y), cell(pool[k].foot.z))].push_back(k);

    std::vector<Candidate> out;
    AcceptStats st;
    st.tiles_generated = tiles.size();
    st.candidates = pool.size();
    for (uint32_t k = 0; k < (uint32_t)pool.size(); ++k) {
        if (!owned[k]) continue;
        ++st.owned;
        if (!pass[k]) continue;
        ++st.passed_density;
        const Candidate& c = pool[k];
        const Strength sc = strength(c);
        const int64_t x0 = cell(c.foot.x), y0 = cell(c.foot.y), z0 = cell(c.foot.z);
        bool beaten = false;
        for (int64_t dz = -1; dz <= 1 && !beaten; ++dz)
            for (int64_t dy = -1; dy <= 1 && !beaten; ++dy)
                for (int64_t dx = -1; dx <= 1 && !beaten; ++dx) {
                    auto it = grid.find(cell_key(x0 + dx, y0 + dy, z0 + dz));
                    if (it == grid.end()) continue;
                    for (uint32_t o : it->second) {
                        if (o == k) continue;
                        const DVec3 d = pool[o].foot - c.foot;
                        if (dot(d, d) < r2 && strength(pool[o]) < sc) {
                            beaten = true;
                            break;
                        }
                    }
                }
        if (!beaten) out.push_back(c);
    }
    st.accepted = out.size();
    if (stats) *stats = st;
    std::sort(out.begin(), out.end(), [](const Candidate& a, const Candidate& b) {
        const uint64_t ka = tile_key(a.tile), kb = tile_key(b.tile);
        return ka != kb ? ka < kb : a.tuple.site_index < b.tuple.site_index;
    });
    return out;
}

bool shown_at_display_density(uint64_t key, double fraction) { return hash01(salted(key, kSaltDisplay)) < fraction; }

uint64_t keys_digest(std::vector<uint64_t> keys) {
    std::sort(keys.begin(), keys.end());
    return hash_bytes(keys.data(), keys.size() * sizeof(uint64_t), kDigestSeed);
}

uint64_t sites_digest(const std::vector<TreeSite>& sites) {
    std::vector<const TreeSite*> order;
    for (const TreeSite& s : sites) order.push_back(&s);
    std::sort(order.begin(), order.end(), [](const TreeSite* a, const TreeSite* b) { return a->key() < b->key(); });
    std::vector<int64_t> q;
    for (const TreeSite* s : order) {
        const TreeDimensions& d = s->dims;
        q.insert(q.end(), {(int64_t)s->key(), s->cand.s_q, s->cand.t_q, (int64_t)s->species, d.height_mm, d.dbh_mm,
                           d.base_diameter_mm, d.bole_mm, d.crown_radius_mm, std::llround(s->anchor.ecef.x * 1e4),
                           std::llround(s->anchor.ecef.y * 1e4), std::llround(s->anchor.ecef.z * 1e4)});
    }
    return hash_bytes(q.data(), q.size() * sizeof(int64_t), kDigestSeed ^ 1);
}

}  // namespace forge::eco
