#include "forge/geo/CubeTile.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>

#include "forge/geo/Geodesy.hpp"

namespace forge {

namespace {

// Faces: 0 +X, 1 -X, 2 +Y, 3 -Y, 4 +Z, 5 -Z. u x v = n for every face.
constexpr int kN[6][3] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
constexpr int kU[6][3] = {{0, 1, 0}, {0, 0, 1}, {0, 0, 1}, {1, 0, 0}, {1, 0, 0}, {0, 1, 0}};
constexpr int kV[6][3] = {{0, 0, 1}, {0, 1, 0}, {1, 0, 0}, {0, 0, 1}, {0, 1, 0}, {1, 0, 0}};

int normal_axis(int face) { return face / 2; }

int64_t dot_i(const int64_t c[3], const int a[3]) { return c[0] * a[0] + c[1] * a[1] + c[2] * a[2]; }
void add_i(int64_t c[3], const int a[3], int64_t s) {
    for (int k = 0; k < 3; ++k) c[k] += a[k] * s;
}

// Folds a point given in a face's (n, u, v) coordinates, of which at most one tangent coordinate lies
// beyond the face (|t| > S), onto the adjacent face. Returns false if both overhang.
bool fold(int face, int64_t S, int64_t cu, int64_t cv, int64_t out[3]) {
    const bool over_u = std::llabs(cu) > S, over_v = std::llabs(cv) > S;
    if (over_u && over_v) return false;
    out[0] = out[1] = out[2] = 0;
    if (!over_u && !over_v) {
        add_i(out, kN[face], S);
        add_i(out, kU[face], cu);
        add_i(out, kV[face], cv);
    } else if (over_u) {
        const int64_t over = std::llabs(cu) - S;
        add_i(out, kU[face], cu > 0 ? S : -S);
        add_i(out, kN[face], S - over);
        add_i(out, kV[face], cv);
    } else {
        const int64_t over = std::llabs(cv) - S;
        add_i(out, kV[face], cv > 0 ? S : -S);
        add_i(out, kN[face], S - over);
        add_i(out, kU[face], cu);
    }
    return true;
}

int face_of_point(const int64_t c[3], int64_t S) {
    for (int f = 0; f < 6; ++f) {
        const int ax = normal_axis(f);
        if (c[ax] == kN[f][ax] * S) return f;
    }
    return -1;
}

double warp(int64_t k, int64_t S) {
    if (k == S) return 1.0;
    if (k == -S) return -1.0;
    const double a = (double)std::llabs(k) / (double)S;  // exact: S is a power of two
    const double t = std::tan(a * (kPi / 4.0));
    return k < 0 ? -t : t;
}

}  // namespace

bool tile_valid(const Tile& t) {
    if (t.face < 0 || t.face > 5 || t.level < 0 || t.level > kMaxTileLevel) return false;
    const uint64_t span = 1ull << t.level;
    return t.i < span && t.j < span;
}

uint64_t tile_key(const Tile& t) {
    return ((uint64_t)t.face << 61) | ((uint64_t)t.level << 56) | ((uint64_t)t.i << 28) | (uint64_t)t.j;
}

bool tile_from_key(uint64_t key, Tile& out) {
    Tile t;
    t.face = (int)(key >> 61);
    t.level = (int)((key >> 56) & 31u);
    t.i = (uint32_t)((key >> 28) & 0xFFFFFFFull);
    t.j = (uint32_t)(key & 0xFFFFFFFull);
    if (!tile_valid(t)) return false;
    out = t;
    return true;
}

void face_axes(int face, int n[3], int u[3], int v[3]) {
    for (int k = 0; k < 3; ++k) n[k] = kN[face][k], u[k] = kU[face][k], v[k] = kV[face][k];
}

bool lattice_point(int face, int level, int64_t I, int64_t J, CubeInt& out) {
    const int64_t S = (int64_t)1 << level;
    CubeInt p;
    p.level = level;
    if (!fold(face, S, 2 * I - S, 2 * J - S, p.c)) return false;
    out = p;
    return true;
}

bool on_face(const CubeInt& p, int face) {
    const int ax = normal_axis(face);
    return p.c[ax] == kN[face][ax] * ((int64_t)1 << p.level);
}

int canonical_face(const CubeInt& p) { return face_of_point(p.c, (int64_t)1 << p.level); }

void face_coords(const CubeInt& p, int face, int64_t& I, int64_t& J) {
    const int64_t S = (int64_t)1 << p.level;
    I = (dot_i(p.c, kU[face]) + S) / 2;
    J = (dot_i(p.c, kV[face]) + S) / 2;
}

uint64_t canonical_sample_key(const CubeInt& p) {
    const int f = canonical_face(p);
    int64_t I, J;
    face_coords(p, f, I, J);
    return ((uint64_t)f << 61) | ((uint64_t)p.level << 56) | ((uint64_t)I << 28) | (uint64_t)J;
}

CubeInt to_level(const CubeInt& p, int level) {
    CubeInt o;
    o.level = level;
    for (int k = 0; k < 3; ++k) o.c[k] = p.c[k] * ((int64_t)1 << (level - p.level));
    return o;
}

DVec3 lattice_direction(const CubeInt& p) {
    const int64_t S = (int64_t)1 << p.level;
    return normalize(DVec3{warp(p.c[0], S), warp(p.c[1], S), warp(p.c[2], S)});
}

DVec3 ellipsoid_point(DVec3 dir, double h, DVec3* normal_out) {
    constexpr double ia2 = 1.0 / (wgs84::a * wgs84::a), ib2 = 1.0 / (wgs84::b * wgs84::b);
    const double t = 1.0 / std::sqrt(dir.x * dir.x * ia2 + dir.y * dir.y * ia2 + dir.z * dir.z * ib2);
    const DVec3 p0 = dir * t;
    const DVec3 n = normalize(DVec3{p0.x * ia2, p0.y * ia2, p0.z * ib2});
    if (normal_out) *normal_out = n;
    return p0 + n * h;
}

DVec3 lattice_ecef(const CubeInt& p, double h, DVec3* normal_out) {
    return ellipsoid_point(lattice_direction(p), h, normal_out);
}

// A point belongs to the tile of its foot point on the ellipsoid (dropped along the ellipsoid normal),
// matching how terrain columns are built (ellipsoid_point raises samples along the normal). Using the
// raw geocentric direction would move a point 8 km up by about 26 m sideways.
Tile tile_at(DVec3 ecef, int level) {
    const Geodetic g = ecef_to_geodetic(ecef);
    const DVec3 d = normalize(geodetic_to_ecef({g.lat, g.lon, 0.0}));
    const double ax = std::abs(d.x), ay = std::abs(d.y), az = std::abs(d.z);
    const int k = (ax >= ay && ax >= az) ? 0 : (ay >= az ? 1 : 2);
    const double comp = k == 0 ? d.x : (k == 1 ? d.y : d.z);
    Tile t;
    t.face = 2 * k + (comp < 0.0 ? 1 : 0);
    t.level = level;
    const DVec3 n{(double)kN[t.face][0], (double)kN[t.face][1], (double)kN[t.face][2]};
    const DVec3 u{(double)kU[t.face][0], (double)kU[t.face][1], (double)kU[t.face][2]};
    const DVec3 v{(double)kV[t.face][0], (double)kV[t.face][1], (double)kV[t.face][2]};
    const double dn = dot(d, n);
    const double T = (double)(1ull << level);
    auto index = [&](double s) {
        const double a = std::atan(s) * (4.0 / kPi);  // inverse of the tangent warp
        const double x = std::floor((a + 1.0) * 0.5 * T);
        return (uint32_t)std::clamp(x, 0.0, T - 1.0);
    };
    t.i = index(dot(d, u) / dn);
    t.j = index(dot(d, v) / dn);
    return t;
}

bool tile_neighbor(const Tile& t, int di, int dj, Tile& out) {
    const int64_t T = (int64_t)1 << t.level;
    // tile centres in units where the face spans [-T, T]
    const int64_t cu = 2 * ((int64_t)t.i + di) + 1 - T, cv = 2 * ((int64_t)t.j + dj) + 1 - T;
    if (std::llabs(cu) < T && std::llabs(cv) < T) {
        out = Tile{t.face, t.level, (uint32_t)(t.i + di), (uint32_t)(t.j + dj)};
        return true;
    }
    int64_t c[3];
    if (!fold(t.face, T, cu, cv, c)) return false;
    const int g = face_of_point(c, T);
    if (g < 0) return false;
    out.face = g;
    out.level = t.level;
    out.i = (uint32_t)((dot_i(c, kU[g]) + T - 1) / 2);
    out.j = (uint32_t)((dot_i(c, kV[g]) + T - 1) / 2);
    return tile_valid(out);
}

CubeInt tile_corner(const Tile& t, int ci, int cj, int lattice_level) {
    const int shift = lattice_level - t.level;
    CubeInt p;
    lattice_point(t.face, lattice_level, ((int64_t)t.i + ci) << shift, ((int64_t)t.j + cj) << shift, p);
    return p;
}

DVec3 tile_center_ecef(const Tile& t) {
    CubeInt p;
    lattice_point(t.face, t.level + 1, 2 * (int64_t)t.i + 1, 2 * (int64_t)t.j + 1, p);
    return lattice_ecef(p, 0.0);
}

}  // namespace forge
