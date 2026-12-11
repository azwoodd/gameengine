// Cube-sphere tiles, the canonical sample lattice and stable identities (contracts A1, A2, A5).
#include <algorithm>
#include <cmath>
#include <map>
#include <random>
#include <set>

#include "TestHarness.hpp"
#include "forge/geo/CubeTile.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/geo/Geodesy.hpp"
#include "forge/geo/Hash.hpp"

using namespace forge;

namespace {

double angle_between(DVec3 a, DVec3 b) { return std::atan2(length(cross(a, b)), dot(a, b)); }

std::set<std::vector<int64_t>> corner_set(const Tile& t) {
    std::set<std::vector<int64_t>> s;
    for (int ci = 0; ci < 2; ++ci)
        for (int cj = 0; cj < 2; ++cj) {
            CubeInt c = tile_corner(t, ci, cj, t.level);
            s.insert({c.c[0], c.c[1], c.c[2]});
        }
    return s;
}

int shared_corners(const Tile& a, const Tile& b) {
    auto sa = corner_set(a), sb = corner_set(b);
    int n = 0;
    for (auto& x : sa) n += (int)sb.count(x);
    return n;
}

}  // namespace

FT_TEST(face_axes_are_right_handed) {
    for (int f = 0; f < 6; ++f) {
        int n[3], u[3], v[3];
        face_axes(f, n, u, v);
        const DVec3 N{(double)n[0], (double)n[1], (double)n[2]}, U{(double)u[0], (double)u[1], (double)u[2]},
            V{(double)v[0], (double)v[1], (double)v[2]};
        CHECK_MSG(length(cross(U, V) - N) == 0.0, "face " << f);
        CHECK(length(N) == 1.0 && dot(N, U) == 0.0 && dot(N, V) == 0.0);
    }
}

FT_TEST(tile_key_round_trip_and_validation) {
    std::mt19937_64 rng(3);
    for (int level = 0; level <= kMaxTileLevel; ++level) {
        for (int k = 0; k < 200; ++k) {
            Tile t;
            t.face = (int)(rng() % 6);
            t.level = level;
            const uint64_t span = 1ull << level;
            t.i = (uint32_t)(rng() % span);
            t.j = (uint32_t)(rng() % span);
            Tile back;
            CHECK(tile_from_key(tile_key(t), back));
            CHECK_MSG(back == t, "level " << level);
        }
    }
    Tile out;
    CHECK(!tile_from_key((uint64_t)6 << 61, out));                 // face 6
    CHECK(!tile_from_key((uint64_t)28 << 56, out));                // level 28
    CHECK(!tile_from_key(((uint64_t)2 << 56) | (4ull << 28), out));  // i = 4 at level 2
    CHECK(!tile_valid(Tile{0, 3, 8, 0}));
}

FT_TEST(tile_keys_globally_unique_levels_0_to_6) {
    std::set<uint64_t> keys;
    size_t count = 0;
    for (int level = 0; level <= 6; ++level) {
        const uint32_t span = 1u << level;
        for (int f = 0; f < 6; ++f)
            for (uint32_t i = 0; i < span; ++i)
                for (uint32_t j = 0; j < span; ++j) {
                    keys.insert(tile_key(Tile{f, level, i, j}));
                    ++count;
                }
    }
    CHECK_MSG(keys.size() == count, keys.size() << " of " << count);
    CHECK(count == 6 * (1 + 4 + 16 + 64 + 256 + 1024 + 4096));
}

// Every point on every cube edge (6 faces x 4 edges) and corner resolves to one CubeInt whichever face
// reaches it; the owner is the lowest face index; and the sample key is identical from every face.
FT_TEST(shared_lattice_points_on_all_face_edges_and_corners) {
    for (int level : {1, 4, 8, kSampleLevel}) {
        const int64_t S = (int64_t)1 << level;
        const int64_t step = std::max<int64_t>(1, S / 64);
        std::set<std::vector<int64_t>> corners;
        int edges_checked = 0;
        for (int f = 0; f < 6; ++f) {
            for (int edge = 0; edge < 4; ++edge) {
                ++edges_checked;
                std::vector<int64_t> ks;
                for (int64_t k = 0; k < S; k += step) ks.push_back(k);
                ks.push_back(S);
                for (int64_t k : ks) {
                    int64_t I = 0, J = 0;
                    switch (edge) {
                        case 0: I = 0, J = k; break;
                        case 1: I = S, J = k; break;
                        case 2: I = k, J = 0; break;
                        default: I = k, J = S; break;
                    }
                    CubeInt c;
                    CHECK(lattice_point(f, level, I, J, c));
                    int faces = 0, lowest = 99;
                    for (int g = 0; g < 6; ++g) {
                        if (!on_face(c, g)) continue;
                        ++faces;
                        lowest = std::min(lowest, g);
                        int64_t I2, J2;
                        face_coords(c, g, I2, J2);
                        CubeInt c2;
                        CHECK(lattice_point(g, level, I2, J2, c2));
                        CHECK_MSG(c2 == c, "face " << f << " edge " << edge << " via face " << g);
                        CHECK(canonical_sample_key(c2) == canonical_sample_key(c));
                        // direction computed from either face is bit-identical
                        const DVec3 d1 = lattice_direction(c), d2 = lattice_direction(c2);
                        CHECK(d1.x == d2.x && d1.y == d2.y && d1.z == d2.z);
                    }
                    const bool is_corner = (I == 0 || I == S) && (J == 0 || J == S);
                    CHECK_MSG(faces == (is_corner ? 3 : 2), "faces " << faces);
                    CHECK(canonical_face(c) == lowest);
                    if (is_corner) corners.insert({c.c[0], c.c[1], c.c[2]});
                }
            }
        }
        CHECK(edges_checked == 24);
        CHECK_MSG(corners.size() == 8, corners.size());
    }
}

FT_TEST(interior_lattice_points_have_one_face) {
    std::mt19937_64 rng(5);
    const int64_t S = (int64_t)1 << kSampleLevel;
    for (int k = 0; k < 5000; ++k) {
        const int f = (int)(rng() % 6);
        const int64_t I = 1 + (int64_t)(rng() % (uint64_t)(S - 1)), J = 1 + (int64_t)(rng() % (uint64_t)(S - 1));
        CubeInt c;
        CHECK(lattice_point(f, kSampleLevel, I, J, c));
        CHECK(canonical_face(c) == f);
        int64_t I2, J2;
        face_coords(c, f, I2, J2);
        CHECK(I2 == I && J2 == J);
        // finer level represents the same point exactly
        const CubeInt fine = to_level(c, kSampleLevel + 2);
        int64_t I3, J3;
        face_coords(fine, f, I3, J3);
        CHECK(I3 == I * 4 && J3 == J * 4);
        const DVec3 d1 = lattice_direction(c), d2 = lattice_direction(fine);
        CHECK(length(d1 - d2) < 1e-15);
    }
}

// One lattice step across a face edge has the same angular size as one step inside the face.
FT_TEST(lattice_fold_across_edges_is_one_step) {
    const int level = kSampleLevel;
    const int64_t S = (int64_t)1 << level;
    const double step = kPi / (2.0 * (double)S);
    for (int f = 0; f < 6; ++f) {
        const int64_t mid = S / 2;
        struct Case { int64_t I0, J0, I1, J1, Iin, Jin; };
        const Case cases[4] = {{0, mid, -1, mid, 1, mid}, {S, mid, S + 1, mid, S - 1, mid},
                               {mid, 0, mid, -1, mid, 1}, {mid, S, mid, S + 1, mid, S - 1}};
        for (const Case& cs : cases) {
            CubeInt edge, out, in;
            CHECK(lattice_point(f, level, cs.I0, cs.J0, edge));
            CHECK(lattice_point(f, level, cs.I1, cs.J1, out));
            CHECK(lattice_point(f, level, cs.Iin, cs.Jin, in));
            CHECK(!on_face(out, f));
            const double a_out = angle_between(lattice_direction(edge), lattice_direction(out));
            const double a_in = angle_between(lattice_direction(edge), lattice_direction(in));
            CHECK_MSG(std::abs(a_out - step) < step * 1e-6, a_out / step);
            CHECK_MSG(std::abs(a_in - step) < step * 1e-6, a_in / step);
        }
        CubeInt c;
        CHECK(!lattice_point(f, level, -1, -1, c));  // two overhangs: no such point
    }
}

FT_TEST(tile_neighbors_across_all_face_edges) {
    int cross_face = 0;
    for (int level : {0, 1, 3, kChunkLevel, kMaxTileLevel}) {
        const uint32_t T = 1u << level;
        for (int f = 0; f < 6; ++f) {
            std::vector<uint32_t> along = {0, T / 2, T - 1};
            for (uint32_t a : along) {
                const Tile edge_tiles[4] = {{f, level, 0, a}, {f, level, T - 1, a}, {f, level, a, 0}, {f, level, a, T - 1}};
                const int dirs[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
                for (int e = 0; e < 4; ++e) {
                    const Tile t = edge_tiles[e];
                    Tile n;
                    CHECK(tile_neighbor(t, dirs[e][0], dirs[e][1], n));
                    CHECK(tile_valid(n));
                    CHECK_MSG(n.face != f, "level " << level << " face " << f << " edge " << e);
                    ++cross_face;
                    // shared edge: exactly two corners in common
                    CHECK_MSG(shared_corners(t, n) == 2, "shared " << shared_corners(t, n));
                    // and t is one of n's four edge neighbours
                    bool back = false;
                    for (auto& d : dirs) {
                        Tile m;
                        if (tile_neighbor(n, d[0], d[1], m) && m == t) back = true;
                    }
                    CHECK(back);
                }
            }
            // a diagonal step off a cube corner does not exist
            Tile n;
            CHECK(!tile_neighbor(Tile{f, level, 0, 0}, -1, -1, n));
            CHECK(!tile_neighbor(Tile{f, level, T - 1, T - 1}, 1, 1, n));
        }
    }
    CHECK(cross_face == 5 * 6 * 3 * 4);
    // inside a face neighbours are plain index steps
    Tile n;
    CHECK(tile_neighbor(Tile{2, 10, 5, 7}, 1, -1, n) && n == (Tile{2, 10, 6, 6}));
}

FT_TEST(tile_at_finds_containing_tile) {
    std::mt19937_64 rng(9);
    for (int level : {0, 2, 8, kChunkLevel, 20}) {
        const uint32_t T = 1u << level;
        for (int k = 0; k < 2000; ++k) {
            const Tile t{(int)(rng() % 6), level, (uint32_t)(rng() % T), (uint32_t)(rng() % T)};
            const DVec3 c = tile_center_ecef(t);
            CHECK_MSG(tile_at(c, level) == t, "level " << level);
            const Geodetic g = ecef_to_geodetic(c);
            CHECK(tile_at(geodetic_to_ecef({g.lat, g.lon, 8000.0}), level) == t);  // height does not change the tile
        }
    }
    // poles and the date line resolve deterministically
    const Tile np = tile_at(geodetic_to_ecef({deg2rad(90.0), 0.0, 0.0}), kChunkLevel);
    CHECK(np.face == 4);
    const Tile dl1 = tile_at(geodetic_to_ecef({deg2rad(10.0), deg2rad(179.999), 0.0}), kChunkLevel);
    const Tile dl2 = tile_at(geodetic_to_ecef({deg2rad(10.0), deg2rad(-179.999), 0.0}), kChunkLevel);
    CHECK(dl1.face == 1 && dl2.face == 1);
    Tile n;
    CHECK(tile_neighbor(dl1, 0, 1, n) || tile_neighbor(dl1, 0, -1, n));
}

// Measured tile sizes at the canonical chunk level, over every face (owner request). Edges are chord
// lengths between corner points on the ellipsoid (h = 0).
FT_TEST(tile_dimensions_at_chunk_level) {
    const int level = kChunkLevel;
    const uint32_t T = 1u << level;
    double emin = 1e30, emax = 0, esum = 0, amin = 1e30, amax = 0;
    size_t n = 0;
    for (int f = 0; f < 6; ++f) {
        double fmin = 1e30, fmax = 0;
        for (uint32_t a = 0; a <= 256; ++a)
            for (uint32_t b = 0; b <= 256; ++b) {
                const Tile t{f, level, std::min(T - 1, a * (T / 256)), std::min(T - 1, b * (T / 256))};
                DVec3 p[2][2];
                for (int ci = 0; ci < 2; ++ci)
                    for (int cj = 0; cj < 2; ++cj) p[ci][cj] = lattice_ecef(tile_corner(t, ci, cj, level), 0.0);
                const double e[4] = {length(p[1][0] - p[0][0]), length(p[1][1] - p[0][1]), length(p[0][1] - p[0][0]),
                                     length(p[1][1] - p[1][0])};
                for (double x : e) {
                    emin = std::min(emin, x), emax = std::max(emax, x), esum += x, ++n;
                    fmin = std::min(fmin, x), fmax = std::max(fmax, x);
                }
                const double area = 0.5 * length(cross(p[1][0] - p[0][0], p[0][1] - p[0][0])) +
                                    0.5 * length(cross(p[1][0] - p[1][1], p[0][1] - p[1][1]));
                amin = std::min(amin, area), amax = std::max(amax, area);
            }
        ft::measure("tile.L16.face" + std::to_string(f) + ".edge_min", fmin, "m");
        ft::measure("tile.L16.face" + std::to_string(f) + ".edge_max", fmax, "m");
    }
    ft::measure("tile.L16.edge_min", emin, "m");
    ft::measure("tile.L16.edge_max", emax, "m");
    ft::measure("tile.L16.edge_mean", esum / (double)n, "m");
    ft::measure("tile.L16.edge_max_over_min", emax / emin, "");
    ft::measure("tile.L16.area_min", amin, "m2");
    ft::measure("tile.L16.area_max", amax, "m2");
    ft::measure("tile.L16.area_max_over_min", amax / amin, "");
    CHECK(emin > 100.0 && emax < 200.0);
    CHECK_MSG(emax / emin < 1.6, emax / emin);
    CHECK_MSG(amax / amin < 2.0, amax / amin);
    // sample spacing at the chunk lattice level
    ft::measure("sample.L23.spacing_mean", esum / (double)n / kChunkIntervals, "m");
}

FT_TEST(hash_reference_vectors) {
    // SplitMix64 outputs for seed 0 (published reference sequence).
    CHECK(mix64(0x9e3779b97f4a7c15ull) == 0xe220a8397b1dcdafull);
    CHECK(mix64(0x3c6ef372fe94f82aull) == 0x6e789e6aa1b965f4ull);
    CHECK(mix64(0xdaa66d2c7ddf743full) == 0x06c45d188009454full);
    CHECK(hash01(0) == 0.0);
    CHECK(hash01(~0ull) < 1.0);
    const char text[] = "WorldForge";
    CHECK(hash_bytes(text, 10, 1) != hash_bytes(text, 10, 2));
    CHECK(hash_bytes(text, 10, 1) != hash_bytes(text, 9, 1));
}

FT_TEST(site_ids_are_distinct_and_golden) {
    std::set<uint64_t> ids;
    size_t n = 0;
    for (uint32_t t = 0; t < 50; ++t)
        for (uint32_t layer = 0; layer < 4; ++layer)
            for (uint32_t idx = 0; idx < 500; ++idx) {
                ids.insert(site_id(tile_key(Tile{(int)(t % 6), kChunkLevel, t * 1000, t * 7}), layer, idx));
                ++n;
            }
    CHECK_MSG(ids.size() == n, ids.size() << " of " << n);
    ft::golden("site_id.f0.L16.0.0.layer1.idx0", site_id(tile_key(Tile{0, kChunkLevel, 0, 0}), 1, 0));
    ft::golden("site_id.f5.L16.max.layer3.idx77", site_id(tile_key(Tile{5, kChunkLevel, 65535, 65535}), 3, 77));
    ft::golden("hash_bytes.WorldForge.seed1", hash_bytes("WorldForge", 10, 1));
    ft::golden("tile_key.f3.L16.1234.4321", tile_key(Tile{3, kChunkLevel, 1234, 4321}));
}

FT_TEST(tile_keys_for_reference_places_are_golden) {
    struct Place { const char* name; double lat, lon; };
    const Place places[] = {{"loweswater", 54.5800, -3.3500}, {"north_pole", 90.0, 0.0}, {"south_pole", -90.0, 0.0},
                            {"dateline_eq", 0.5, 179.9}, {"cube_corner", 35.0, 45.2}, {"null_island", 0.001, 0.001}};
    for (const Place& p : places) {
        const Tile t = tile_at(geodetic_to_ecef({deg2rad(p.lat), deg2rad(p.lon), 0.0}), kChunkLevel);
        ft::golden(std::string("tile_at.L16.") + p.name, tile_key(t));
    }
}

// Identities do not depend on which local frame a position passed through (regions are temporary).
FT_TEST(identities_stable_across_region_frames) {
    std::mt19937_64 rng(21);
    std::uniform_real_distribution<double> u(-0.4, 0.4);
    const LocalFrame frames[3] = {LocalFrame::at_geodetic(deg2rad(54.58), deg2rad(-3.35), 0),
                                  LocalFrame::at_geodetic(deg2rad(54.59), deg2rad(-3.30), 0),
                                  LocalFrame::at_geodetic(deg2rad(54.50), deg2rad(-3.45), 0)};
    for (int k = 0; k < 500; ++k) {
        // a point inside a random tile near the reference area, away from its boundary by > 10% of its size
        const Tile base = tile_at(frames[0].to_ecef({0, 0, 0}), kChunkLevel);
        const Tile t{base.face, kChunkLevel, base.i + (uint32_t)(rng() % 40) - 20, base.j + (uint32_t)(rng() % 40) - 20};
        const DVec3 c = tile_center_ecef(t);
        const DVec3 a = lattice_ecef(tile_corner(t, 1, 0, kChunkLevel), 0) - lattice_ecef(tile_corner(t, 0, 0, kChunkLevel), 0);
        const DVec3 b = lattice_ecef(tile_corner(t, 0, 1, kChunkLevel), 0) - lattice_ecef(tile_corner(t, 0, 0, kChunkLevel), 0);
        const DVec3 p = c + a * u(rng) + b * u(rng);
        const uint64_t key = tile_key(tile_at(p, kChunkLevel));
        CHECK(key == tile_key(t));
        const uint64_t id = site_id(key, 2, (uint32_t)k);
        CHECK(id != site_id(key, 2, (uint32_t)k + 1));
        for (const LocalFrame& f : frames) {
            for (const LocalFrame& g : frames) {
                const DVec3 through = g.to_ecef(g.to_local(f.to_ecef(f.to_local(p))));
                CHECK(length(through - p) < 1e-6);
                const uint64_t key2 = tile_key(tile_at(through, kChunkLevel));
                CHECK(key2 == key);
                CHECK(site_id(key2, 2, (uint32_t)k) == id);
            }
        }
    }
}
