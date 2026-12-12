// Synthetic terrain, tile meshes, seams and terrain edits (S2).
#include <algorithm>
#include <bit>
#include <cmath>
#include <map>
#include <random>
#include <set>
#include <stdexcept>

#include "TestHarness.hpp"
#include "forge/geo/CubeTile.hpp"
#include "forge/geo/Geodesy.hpp"
#include "forge/geo/Hash.hpp"
#include "forge/terrain/BakedHeight.hpp"
#include "forge/terrain/HeightSource.hpp"
#include "forge/terrain/TerrainEdits.hpp"
#include "forge/terrain/TileMesh.hpp"

using namespace forge;

namespace {

constexpr uint64_t kSeed = 0x5741'4C4B'5345'4544ull;

Tile loweswater_tile() {
    return tile_at(geodetic_to_ecef({deg2rad(54.58), deg2rad(-3.35), 0.0}), kChunkLevel);
}

DVec3 frame_to_ecef_f(const TileMesh& m, size_t v) {
    const DVec3 l{(double)m.positions[3 * v], (double)m.positions[3 * v + 1], (double)m.positions[3 * v + 2]};
    return m.frame.to_ecef(l);
}
DVec3 normal_ecef(const TileMesh& m, size_t v) {
    return m.frame.dir_to_ecef({(double)m.normals[3 * v], (double)m.normals[3 * v + 1], (double)m.normals[3 * v + 2]});
}

struct SeamStats {
    int shared = 0;
    double max_float_gap = 0.0;  // metres, after transforming float local positions to ECEF
    double max_normal_angle = 0.0;
    int height_mismatch = 0;
    int ecef_mismatch = 0;
};

SeamStats compare_seam(const TileMesh& a, const TileMesh& b) {
    SeamStats s;
    std::map<uint64_t, size_t> index_b;
    for (size_t v = 0; v < b.sample_keys.size(); ++v) index_b[b.sample_keys[v]] = v;
    for (size_t v = 0; v < a.sample_keys.size(); ++v) {
        auto it = index_b.find(a.sample_keys[v]);
        if (it == index_b.end()) continue;
        const size_t w = it->second;
        ++s.shared;
        if (a.heights_mm[v] != b.heights_mm[w]) ++s.height_mismatch;
        const DVec3 pa = a.ecef[v], pb = b.ecef[w];
        if (!(pa.x == pb.x && pa.y == pb.y && pa.z == pb.z)) ++s.ecef_mismatch;
        s.max_float_gap = std::max(s.max_float_gap, length(frame_to_ecef_f(a, v) - frame_to_ecef_f(b, w)));
        const DVec3 na = normal_ecef(a, v), nb = normal_ecef(b, w);
        s.max_normal_angle = std::max(s.max_normal_angle, std::atan2(length(cross(na, nb)), dot(na, nb)));
    }
    return s;
}

// Float tolerance: positions are float32 in a frame at the tile centre, at most ~110 m away, where the
// float spacing is 7.6e-6 m. 0.1 mm leaves a wide margin; canonical heights and double positions must be
// exactly equal.
void check_seam(const TileMesh& a, const TileMesh& b, int expected_shared, const char* what) {
    const SeamStats s = compare_seam(a, b);
    CHECK_MSG(s.shared == expected_shared, what << ": shared " << s.shared);
    CHECK_MSG(s.height_mismatch == 0, what);
    CHECK_MSG(s.ecef_mismatch == 0, what);
    CHECK_MSG(s.max_float_gap < 1e-4, what << ": gap " << s.max_float_gap);
    CHECK_MSG(s.max_normal_angle < 1e-5, what << ": normal angle " << s.max_normal_angle);
}

BrushOp random_op(std::mt19937_64& rng, const std::vector<DVec3>& hotspots) {
    std::uniform_real_distribution<double> u(-1.0, 1.0), u01(0.0, 1.0);
    const DVec3 hs = hotspots[rng() % hotspots.size()];
    const LocalFrame f = LocalFrame::at_ecef(hs);
    BrushOp op;
    op.kind = (BrushKind)(1 + rng() % 4);
    op.center = f.to_ecef({u(rng) * 250.0, 0.0, u(rng) * 250.0});
    op.radius = 4.0 + 36.0 * u01(rng);
    op.amount = (op.kind == BrushKind::Raise || op.kind == BrushKind::Lower) ? 0.2 + 3.0 * u01(rng) : 0.2 + 0.8 * u01(rng);
    op.target_h = 100.0 + 200.0 * u01(rng);
    return op;
}

}  // namespace

std::vector<DVec3> forge_test_hotspots() {
    // an ordinary place, a cube face edge and a cube corner, so edits cross every kind of boundary
    CubeInt edge, corner;
    lattice_point(0, kSampleLevel, (int64_t)1 << kSampleLevel, ((int64_t)1 << kSampleLevel) / 3, edge);
    lattice_point(0, kSampleLevel, (int64_t)1 << kSampleLevel, (int64_t)1 << kSampleLevel, corner);
    return {geodetic_to_ecef({deg2rad(54.58), deg2rad(-3.35), 0.0}), lattice_ecef(edge, 0.0), lattice_ecef(corner, 0.0)};
}
BrushOp forge_test_random_op(std::mt19937_64& rng) { return random_op(rng, forge_test_hotspots()); }

FT_TEST(baked_height_integer_blend_and_seams) {
    constexpr int K = kChunkIntervals, S = kChunkSamples;
    const Tile a = loweswater_tile();
    Tile b, outside;
    CHECK(tile_neighbor(a, 1, 0, b));
    CHECK(tile_neighbor(a, -1, 0, outside));
    BakedHeight::Region region;
    for (Tile tile : {a, b}) {
        auto& c = region[tile_key(tile)];
        c.millimetres.assign(S*S, -17000);
        c.blend.assign(S*S, 0);
        for (int y = 1; y < K; ++y)
            for (int x = 0; x <= K; ++x) {
                const int d = tile == a ? x : K-x;
                c.blend[y*S+x] = uint16_t((65535*d+K/2)/K);
            }
    }
    BakedHeight baked(kSeed, region);
    SyntheticHeight synthetic(kSeed);
    auto point = [&](int x, int level) {
        CubeInt p;
        const int64_t scale = int64_t{1} << (level-kSampleLevel);
        CHECK(lattice_point(a.face, level, a.i*K*scale+x, (a.j*K+64)*scale, p));
        return p;
    };
    const auto middle = point(K/2, kSampleLevel);
    CHECK(baked.height_mm(point(K, kSampleLevel)) == -17000);
    CHECK(baked.height_mm(point(K*2, kSampleLevel+1)) == -17000);
    CHECK(baked.height_mm(point(-1, kSampleLevel)) == synthetic.height_mm(point(-1, kSampleLevel)));
    CHECK(baked.height_mm(middle) == std::llround((32767.*synthetic.height_mm(middle)-32768.*17000)/65535.));
    const auto m = build_tile_mesh(a, baked);
    check_seam(m, build_tile_mesh(b, baked), S, "baked interior");
    check_seam(m, build_tile_mesh(outside, baked), S, "baked boundary");
    CHECK(m.heights_mm[64*S+K] == -17000);
    CHECK(m.heights_mm[64*S] == synthetic.height_mm(point(0, kSampleLevel)));
    for (int defect = 0; defect < 5; ++defect) {
        auto bad = region;
        auto& c = bad.at(tile_key(b));
        if (defect == 0) c.millimetres[64*S]++;
        if (defect == 1) c.blend[64*S]--;
        if (defect == 2) c.blend[K] = 1;
        if (defect == 3) c.blend.pop_back();
        if (defect == 4) c.millimetres[64*S+1] = INT32_MAX;
        bool refused = false;
        try { BakedHeight invalid(kSeed, std::move(bad)); }
        catch (const std::invalid_argument&) { refused = true; }
        CHECK(refused);
    }
}

FT_TEST(baked_height_face_boundary_is_synthetic) {
    constexpr int S = kChunkSamples;
    const Tile t{4, kChunkLevel, 65535, 30000};
    BakedHeight::Chunk c;
    c.millimetres.assign(S*S, 150000);
    c.blend.assign(S*S, 0);
    c.blend[64*S+64] = 65535;
    BakedHeight h(kSeed, {{tile_key(t), std::move(c)}});
    Tile across;
    CHECK(tile_neighbor(t, 1, 0, across));
    CHECK(across.face != t.face);
    check_seam(build_tile_mesh(t, h), build_tile_mesh(across, h), S, "baked cube edge");
    CHECK(build_tile_mesh(across, h).heights_mm == build_tile_mesh(across, SyntheticHeight(kSeed)).heights_mm);
}

FT_TEST(synthetic_height_deterministic_continuous_and_golden) {
    const SyntheticHeight h1(kSeed), h2(kSeed), other(kSeed + 1);
    std::mt19937_64 rng(31);
    const int64_t S = (int64_t)1 << kSampleLevel;
    int64_t lo = INT64_MAX, hi = INT64_MIN;
    int64_t max_step = 0;
    int differ = 0;
    for (int k = 0; k < 20000; ++k) {
        const int f = (int)(rng() % 6);
        const int64_t I = (int64_t)(rng() % (uint64_t)S), J = (int64_t)(rng() % (uint64_t)S);
        CubeInt c, n;
        lattice_point(f, kSampleLevel, I, J, c);
        lattice_point(f, kSampleLevel, I + 1, J, n);
        const int32_t a = h1.height_mm(c);
        CHECK(a == h2.height_mm(c));
        differ += a != other.height_mm(c);
        lo = std::min<int64_t>(lo, a), hi = std::max<int64_t>(hi, a);
        max_step = std::max<int64_t>(max_step, std::llabs((int64_t)h1.height_mm(n) - a));
        // the same point expressed at a finer lattice level has the same height
        CHECK(h1.height_mm(to_level(c, kSampleLevel + 3)) == a);
    }
    ft::measure("synthetic.height_min", lo / 1000.0, "m");
    ft::measure("synthetic.height_max", hi / 1000.0, "m");
    ft::measure("synthetic.max_step_per_sample", max_step / 1000.0, "m");
    CHECK(lo > -1000 * 1000 && hi < 2000 * 1000);
    CHECK_MSG(max_step < 5000, max_step);
    CHECK(differ > 19000);
    // golden: the heights of the reference tile, and points at the pole and a cube corner
    const Tile t = loweswater_tile();
    std::vector<int32_t> grid;
    for (int j = 0; j < kChunkSamples; ++j)
        for (int i = 0; i < kChunkSamples; ++i) {
            CubeInt c;
            lattice_point(t.face, kSampleLevel, (int64_t)t.i * kChunkIntervals + i, (int64_t)t.j * kChunkIntervals + j, c);
            grid.push_back(h1.height_mm(c));
        }
    ft::golden("synthetic.loweswater_tile_heights", hash_bytes(grid.data(), grid.size() * sizeof(int32_t), 0));
    CubeInt pole, corner;
    lattice_point(4, kSampleLevel, S / 2, S / 2, pole);
    lattice_point(2, kSampleLevel, S, S, corner);
    ft::golden("synthetic.north_pole_mm", (uint64_t)(int64_t)h1.height_mm(pole));
    ft::golden("synthetic.cube_corner_mm", (uint64_t)(int64_t)h1.height_mm(corner));
}

FT_TEST(tile_mesh_structure_and_winding) {
    const SyntheticHeight h(kSeed);
    const TileMesh m = build_tile_mesh(loweswater_tile(), h);
    const size_t nv = (size_t)kChunkSamples * kChunkSamples;
    CHECK(m.positions.size() == nv * 3 && m.normals.size() == nv * 3 && m.uvs.size() == nv * 2);
    CHECK(m.indices.size() == (size_t)kChunkIntervals * kChunkIntervals * 6);
    CHECK(m.heights_mm.size() == nv && m.sample_keys.size() == nv && m.ecef.size() == nv);
    double max_extent = 0.0, worst_norm = 0.0;
    for (size_t v = 0; v < nv; ++v) {
        for (int k = 0; k < 3; ++k) CHECK(std::isfinite(m.positions[3 * v + k]) && std::isfinite(m.normals[3 * v + k]));
        max_extent = std::max({max_extent, (double)std::abs(m.positions[3 * v]), (double)std::abs(m.positions[3 * v + 2])});
        const double l = std::sqrt((double)m.normals[3 * v] * m.normals[3 * v] + (double)m.normals[3 * v + 1] * m.normals[3 * v + 1] +
                                   (double)m.normals[3 * v + 2] * m.normals[3 * v + 2]);
        worst_norm = std::max(worst_norm, std::abs(l - 1.0));
        CHECK(m.normals[3 * v + 1] > 0.0f);  // terrain normals point up
    }
    int down = 0;
    for (size_t t = 0; t < m.indices.size(); t += 3) {
        auto P = [&](uint32_t v) { return DVec3{m.positions[3 * v], m.positions[3 * v + 1], m.positions[3 * v + 2]}; };
        const DVec3 n = cross(P(m.indices[t + 1]) - P(m.indices[t]), P(m.indices[t + 2]) - P(m.indices[t]));
        down += n.y <= 0.0;
    }
    ft::measure("mesh.max_horizontal_extent_from_centre", max_extent, "m");
    CHECK_MSG(down == 0, down << " triangles face down");
    CHECK(worst_norm < 1e-6);
    CHECK(max_extent < 120.0);
    // determinism within a build
    CHECK(mesh_hash(m) == mesh_hash(build_tile_mesh(loweswater_tile(), h)));
}

FT_TEST(tile_mesh_seams_inside_a_face) {
    const SyntheticHeight h(kSeed);
    const Tile t = loweswater_tile();
    const TileMesh a = build_tile_mesh(t, h);
    Tile n;
    CHECK(tile_neighbor(t, 1, 0, n));
    check_seam(a, build_tile_mesh(n, h), kChunkSamples, "east neighbour");
    CHECK(tile_neighbor(t, 0, 1, n));
    check_seam(a, build_tile_mesh(n, h), kChunkSamples, "north neighbour");
    CHECK(tile_neighbor(t, 1, 1, n));
    check_seam(a, build_tile_mesh(n, h), 1, "diagonal neighbour");
}

// Seams across all 24 face edges (6 faces x 4 edges) and at all 8 cube corners.
FT_TEST(tile_mesh_seams_across_all_face_edges_and_corners) {
    const SyntheticHeight h(kSeed);
    const uint32_t T = 1u << kChunkLevel;
    int edges = 0;
    for (int f = 0; f < 6; ++f) {
        const Tile tiles[4] = {{f, kChunkLevel, 0, T / 3}, {f, kChunkLevel, T - 1, T / 3}, {f, kChunkLevel, T / 3, 0},
                               {f, kChunkLevel, T / 3, T - 1}};
        const int dirs[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
        for (int e = 0; e < 4; ++e) {
            Tile n;
            CHECK(tile_neighbor(tiles[e], dirs[e][0], dirs[e][1], n));
            CHECK(n.face != f);
            check_seam(build_tile_mesh(tiles[e], h), build_tile_mesh(n, h), kChunkSamples, "face edge");
            ++edges;
        }
    }
    CHECK(edges == 24);
    // cube corners: the three corner tiles share exactly the corner sample pairwise
    std::set<std::vector<int64_t>> done;
    int corners = 0;
    for (int f = 0; f < 6; ++f)
        for (uint32_t ci : {0u, T - 1})
            for (uint32_t cj : {0u, T - 1}) {
                const Tile t{f, kChunkLevel, ci, cj};
                const CubeInt corner = tile_corner(t, ci ? 1 : 0, cj ? 1 : 0, kSampleLevel);
                if (!done.insert({corner.c[0], corner.c[1], corner.c[2]}).second) continue;
                ++corners;
                std::vector<TileSample> owners = containing_tiles(corner);
                CHECK_MSG(owners.size() == 3, owners.size());
                std::vector<TileMesh> meshes;
                for (auto& o : owners) meshes.push_back(build_tile_mesh(o.tile, h));
                for (size_t a = 0; a < meshes.size(); ++a)
                    for (size_t b = a + 1; b < meshes.size(); ++b) {
                        const SeamStats s = compare_seam(meshes[a], meshes[b]);
                        CHECK(s.height_mismatch == 0 && s.ecef_mismatch == 0 && s.max_float_gap < 1e-4);
                        CHECK_MSG(s.shared == kChunkSamples, "corner tiles share an edge: " << s.shared);
                    }
            }
    CHECK(corners == 8);
}

FT_TEST(owner_and_containing_tiles) {
    const int64_t S = (int64_t)1 << kSampleLevel;
    // interior sample: one tile; tile-corner sample inside a face: four tiles; face-edge sample: four
    CubeInt c;
    lattice_point(2, kSampleLevel, 1000 * 128 + 5, 77 * 128 + 9, c);
    CHECK(containing_tiles(c).size() == 1);
    lattice_point(2, kSampleLevel, 1000 * 128, 77 * 128, c);
    CHECK(containing_tiles(c).size() == 4);
    lattice_point(2, kSampleLevel, S, 77 * 128 + 9, c);
    CHECK(containing_tiles(c).size() == 2);
    lattice_point(2, kSampleLevel, S, 77 * 128, c);
    CHECK(containing_tiles(c).size() == 4);
    lattice_point(2, kSampleLevel, S, S, c);
    CHECK(containing_tiles(c).size() == 3);
    for (auto& ts : containing_tiles(c)) {
        CubeInt back;
        lattice_point(ts.tile.face, kSampleLevel, (int64_t)ts.tile.i * 128 + ts.ri, (int64_t)ts.tile.j * 128 + ts.rj, back);
        CHECK(back == c);
    }
    int ri, rj;
    const Tile o = owner_tile(c, ri, rj);
    CHECK(o.face == canonical_face(c));
}

FT_TEST(brush_raise_is_local_and_correct) {
    const SyntheticHeight base(kSeed);
    EditSet edits;
    const Tile t = loweswater_tile();
    BrushOp op;
    op.kind = BrushKind::Raise;
    op.center = tile_center_ecef(t);
    op.radius = 20.0;
    op.amount = 2.0;
    const auto changes = compute_brush(op, base, edits);
    CHECK(edits.rasters().empty());  // compute_brush does not modify the current state
    CHECK(!changes.empty());
    std::set<uint64_t> allowed;
    for (const Tile& bt : brush_tiles(op)) allowed.insert(tile_key(bt));
    for (auto& [k, r] : changes) {
        CHECK(allowed.count(k) == 1);
        CHECK(r.size() == (size_t)kRasterSize);
    }
    apply_changes(edits, changes);
    const EditedHeight edited(base, edits);
    // centre raised by ~2 m, outside the radius unchanged
    const TileMesh before = build_tile_mesh(t, base), after = build_tile_mesh(t, edited);
    int raised = 0;
    double max_gain = 0.0;
    for (size_t v = 0; v < before.heights_mm.size(); ++v) {
        const int32_t gain = after.heights_mm[v] - before.heights_mm[v];
        // horizontal distance from the brush centre (the tile frame's origin)
        const double dist = std::hypot((double)before.positions[3 * v], (double)before.positions[3 * v + 2]);
        if (dist > op.radius + 5.0) CHECK(gain == 0);
        raised += gain > 0;
        max_gain = std::max(max_gain, gain / 1000.0);
    }
    ft::measure("brush.raise.max_gain", max_gain, "m");
    CHECK(raised > 500);
    CHECK_MSG(std::abs(max_gain - 2.0) < 0.02, max_gain);
}

FT_TEST(brushes_on_face_edges_and_corners_keep_shared_samples_equal) {
    const SyntheticHeight base(kSeed);
    EditSet edits;
    std::mt19937_64 rng(41);
    const auto hs = forge_test_hotspots();
    for (int k = 0; k < 60; ++k) {
        BrushOp op = random_op(rng, {hs[1], hs[2]});
        apply_changes(edits, compute_brush(op, base, edits));
    }
    CHECK(edits.rasters().size() > 6);
    int faces_touched_mask = 0, checked = 0, mismatched = 0;
    for (auto& [key, r] : edits.rasters()) {
        Tile t;
        CHECK(tile_from_key(key, t));
        faces_touched_mask |= 1 << t.face;
        for (int j = 0; j < kChunkSamples; ++j)
            for (int i = 0; i < kChunkSamples; ++i) {
                if (i != 0 && i != kChunkIntervals && j != 0 && j != kChunkIntervals) continue;
                CubeInt c;
                lattice_point(t.face, kSampleLevel, (int64_t)t.i * 128 + i, (int64_t)t.j * 128 + j, c);
                ++checked;
                const int16_t mine = r[(size_t)j * kChunkSamples + i];
                if ((int32_t)mine * 10 != edits.delta_mm(c)) ++mismatched;
                for (auto& ts : containing_tiles(c)) {
                    const Raster* other = edits.find(tile_key(ts.tile));
                    const int16_t v = other ? (*other)[(size_t)ts.rj * kChunkSamples + ts.ri] : 0;
                    if (v != mine) ++mismatched;
                }
            }
    }
    CHECK_MSG(mismatched == 0, mismatched << " of " << checked);
    CHECK_MSG(std::popcount((unsigned)faces_touched_mask) >= 3, "faces touched mask " << faces_touched_mask);
    // seams of edited tiles are still exact
    const EditedHeight edited(base, edits);
    for (auto& [key, r] : edits.rasters()) {
        Tile t;
        tile_from_key(key, t);
        const TileMesh a = build_tile_mesh(t, edited);
        for (auto& d : std::vector<std::pair<int, int>>{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
            Tile n;
            if (!tile_neighbor(t, d.first, d.second, n)) continue;
            const SeamStats s = compare_seam(a, build_tile_mesh(n, edited));
            CHECK(s.height_mismatch == 0 && s.ecef_mismatch == 0 && s.max_float_gap < 1e-4);
        }
        break;  // one tile with all four neighbours is enough here; the full corpus runs in the store tests
    }
}

FT_TEST(brush_edits_change_only_tiles_within_bounds) {
    const SyntheticHeight base(kSeed);
    EditSet edits;
    std::mt19937_64 rng(43);
    for (int k = 0; k < 150; ++k) {
        const BrushOp op = forge_test_random_op(rng);
        std::set<uint64_t> allowed;
        for (const Tile& bt : brush_tiles(op)) allowed.insert(tile_key(bt));
        const auto changes = compute_brush(op, base, edits);
        for (auto& [key, r] : changes) CHECK_MSG(allowed.count(key) == 1, "op " << k);
        CHECK(allowed.size() <= 9);
        apply_changes(edits, changes);
    }
}

FT_TEST(flatten_and_smooth_behave) {
    const SyntheticHeight base(kSeed);
    EditSet edits;
    const Tile t = loweswater_tile();
    BrushOp op;
    op.kind = BrushKind::Flatten;
    op.center = tile_center_ecef(t);
    op.radius = 30.0;
    op.amount = 1.0;
    op.target_h = 200.0;
    apply_changes(edits, compute_brush(op, base, edits));
    const EditedHeight edited(base, edits);
    const TileMesh m = build_tile_mesh(t, edited);
    // full strength flattens the inner half of the radius to the target (to the 1 cm storage step)
    double worst_core = 0.0;
    int core = 0;
    for (size_t v = 0; v < m.heights_mm.size(); ++v)
        if (std::hypot((double)m.positions[3 * v], (double)m.positions[3 * v + 2]) < 14.0) {
            ++core;
            worst_core = std::max(worst_core, std::abs(m.heights_mm[v] / 1000.0 - 200.0));
        }
    ft::measure("brush.flatten.core_error", worst_core, "m");
    CHECK(core > 300);
    CHECK_MSG(worst_core <= 0.006, worst_core);
    // smoothing reduces curvature (squared second differences); it should not flatten the overall slope
    auto roughness = [&](const HeightSource& hs) {
        const TileMesh mm = build_tile_mesh(t, hs);
        auto H = [&](int i, int j) { return (double)mm.heights_mm[(size_t)j * kChunkSamples + i]; };
        double r = 0;
        for (int j = 40; j < 88; ++j)
            for (int i = 40; i < 88; ++i) {
                const double lap = H(i - 1, j) + H(i + 1, j) + H(i, j - 1) + H(i, j + 1) - 4.0 * H(i, j);
                r += lap * lap;
            }
        return r;
    };
    EditSet rough;
    BrushOp sm = op;
    sm.kind = BrushKind::Smooth;
    sm.amount = 1.0;
    sm.radius = 60.0;
    // one pass is one Jacobi step (mild); a held brush applies it repeatedly
    const double r0 = roughness(base);
    const EditedHeight smoothed(base, rough);
    apply_changes(rough, compute_brush(sm, base, rough));
    const double r1 = roughness(smoothed);
    for (int pass = 1; pass < 8; ++pass) apply_changes(rough, compute_brush(sm, base, rough));
    const double r8 = roughness(smoothed);
    ft::measure("brush.smooth.curvature_ratio_1_pass", r1 / r0, "");
    ft::measure("brush.smooth.curvature_ratio_8_passes", r8 / r0, "");
    CHECK_MSG(r1 < r0 * 0.97, r1 / r0);
    CHECK_MSG(r8 < r1 * 0.8, r8 / r0);
}

FT_TEST(edit_sequences_replay_identically) {
    const SyntheticHeight base(kSeed);
    EditSet a, b;
    std::mt19937_64 r1(47), r2(47);
    for (int k = 0; k < 200; ++k) {
        apply_changes(a, compute_brush(forge_test_random_op(r1), base, a));
        apply_changes(b, compute_brush(forge_test_random_op(r2), base, b));
    }
    CHECK(a.state_hash() == b.state_hash());
    CHECK(a.rasters() == b.rasters());
    CHECK(a.state_hash() != EditSet{}.state_hash());
    ft::measure("edits.200ops.tiles", (double)a.rasters().size(), "tiles");
}
