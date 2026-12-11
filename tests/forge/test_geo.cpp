// Geodesy and local reference frames (contracts A1, A3).
#include <algorithm>
#include <cmath>
#include <random>

#include "TestHarness.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/geo/Geodesy.hpp"

using namespace forge;

namespace {

double dist(DVec3 a, DVec3 b) { return length(a - b); }

DMat3 random_rotation(std::mt19937_64& rng) {
    std::normal_distribution<double> nd(0.0, 1.0);
    double w = nd(rng), x = nd(rng), y = nd(rng), z = nd(rng);
    const double l = std::sqrt(w * w + x * x + y * y + z * z);
    w /= l, x /= l, y /= l, z /= l;
    DMat3 m;
    m.m[0][0] = 1 - 2 * (y * y + z * z), m.m[0][1] = 2 * (x * y - z * w), m.m[0][2] = 2 * (x * z + y * w);
    m.m[1][0] = 2 * (x * y + z * w), m.m[1][1] = 1 - 2 * (x * x + z * z), m.m[1][2] = 2 * (y * z - x * w);
    m.m[2][0] = 2 * (x * z - y * w), m.m[2][1] = 2 * (y * z + x * w), m.m[2][2] = 1 - 2 * (x * x + y * y);
    return m;
}

double mat_diff(const DMat3& a, const DMat3& b) {
    double d = 0;
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) d = std::max(d, std::abs(a.m[i][j] - b.m[i][j]));
    return d;
}

double orthonormal_error(const DMat3& m) {
    return mat_diff(mul(m, transpose(m)), DMat3{});
}

// Points chosen to include the poles, the date line and the equator, plus uniform random points.
std::vector<Geodetic> geodesy_points(int n) {
    std::vector<Geodetic> pts;
    const double special_lat[] = {90.0, -90.0, 89.9999999, -89.9999999, 0.0, 45.0, -45.0, 54.58, 1e-12};
    const double special_lon[] = {180.0, -180.0, 179.9999999999, -179.9999999999, 0.0, 90.0, -90.0, -3.35};
    const double special_h[] = {-500.0, 0.0, 9000.0};
    for (double la : special_lat)
        for (double lo : special_lon)
            for (double h : special_h) pts.push_back({deg2rad(la), deg2rad(lo), h});
    std::mt19937_64 rng(20261211);
    std::uniform_real_distribution<double> u01(0.0, 1.0);
    while ((int)pts.size() < n) {
        // area-uniform latitude
        const double lat = std::asin(2.0 * u01(rng) - 1.0);
        const double lon = (2.0 * u01(rng) - 1.0) * kPi;
        const double h = -500.0 + 9500.0 * u01(rng);
        pts.push_back({lat, lon, h});
    }
    return pts;
}

}  // namespace

FT_TEST(geodesy_known_values) {
    CHECK(dist(geodetic_to_ecef({0, 0, 0}), {wgs84::a, 0, 0}) < 1e-9);
    CHECK(dist(geodetic_to_ecef({0, deg2rad(90.0), 0}), {0, wgs84::a, 0}) < 1e-6);
    CHECK(dist(geodetic_to_ecef({deg2rad(90.0), 0, 0}), {0, 0, wgs84::b}) < 1e-6);
    CHECK(dist(geodetic_to_ecef({deg2rad(-90.0), 0, 100.0}), {0, 0, -wgs84::b - 100.0}) < 1e-6);
    // the date line: +180 and -180 are the same meridian
    CHECK(dist(geodetic_to_ecef({0.3, kPi, 10.0}), geodetic_to_ecef({0.3, -kPi, 10.0})) < 1e-6);
    const Geodetic g = ecef_to_geodetic({wgs84::a + 5.0, 0, 0});
    CHECK(std::abs(g.lat) < 1e-15 && std::abs(g.lon) < 1e-15 && std::abs(g.h - 5.0) < 1e-9);
}

FT_TEST(geodesy_round_trip_10000_points) {
    const auto pts = geodesy_points(10000);
    double max_pos = 0.0, max_h = 0.0, max_horiz = 0.0;
    for (const Geodetic& g : pts) {
        const DVec3 p = geodetic_to_ecef(g);
        const Geodetic g2 = ecef_to_geodetic(p);
        const DVec3 p2 = geodetic_to_ecef(g2);
        max_pos = std::max(max_pos, dist(p, p2));
        max_h = std::max(max_h, std::abs(g2.h - g.h));
        if (std::abs(g.lat) < deg2rad(89.9)) {
            const double dlat = std::abs(g2.lat - g.lat);
            double dlon = std::abs(g2.lon - g.lon);
            dlon = std::min(dlon, 2.0 * kPi - dlon);
            max_horiz = std::max(max_horiz, wgs84::a * std::max(dlat, dlon * std::cos(g.lat)));
        }
        CHECK_MSG(g2.lon > -kPi - 1e-15 && g2.lon <= kPi + 1e-15, "lon out of range " << g2.lon);
    }
    ft::measure("geodesy.roundtrip.max_position_error", max_pos, "m");
    ft::measure("geodesy.roundtrip.max_height_error", max_h, "m");
    ft::measure("geodesy.roundtrip.max_horizontal_error", max_horiz, "m");
    CHECK_MSG(pts.size() >= 10000, pts.size());
    CHECK_MSG(max_pos <= 1e-3, "position error " << max_pos);
    CHECK_MSG(max_h <= 1e-3, "height error " << max_h);
    CHECK_MSG(max_horiz <= 1e-3, "horizontal error " << max_horiz);
}

FT_TEST(enu_basis_orthonormal_and_right_handed) {
    const auto pts = geodesy_points(2000);
    double worst = 0.0;
    for (const Geodetic& g : pts) {
        const EnuBasis e = enu_basis(g.lat, g.lon);
        worst = std::max({worst, std::abs(length(e.east) - 1), std::abs(length(e.north) - 1), std::abs(length(e.up) - 1),
                          std::abs(dot(e.east, e.north)), std::abs(dot(e.east, e.up)), std::abs(dot(e.north, e.up)),
                          length(cross(e.east, e.north) - e.up)});
        // up is the ellipsoid normal: a small step along up changes height only
        const DVec3 p = geodetic_to_ecef(g);
        const Geodetic g2 = ecef_to_geodetic(p + e.up * 10.0);
        CHECK(std::abs(g2.h - g.h - 10.0) < 1e-6);
    }
    ft::measure("enu.max_orthonormality_error", worst, "");
    CHECK_MSG(worst < 1e-12, worst);
}

FT_TEST(local_frame_axes_follow_engine_convention) {
    const Geodetic g{deg2rad(54.58), deg2rad(-3.35), 120.0};
    const LocalFrame f = LocalFrame::at_geodetic(g.lat, g.lon, g.h);
    const EnuBasis e = enu_basis(g.lat, g.lon);
    const DVec3 o = geodetic_to_ecef(g);
    CHECK(dist(f.origin, o) < 1e-9);
    CHECK(dist(f.to_local(o + e.east), {1, 0, 0}) < 1e-9);    // +X east
    CHECK(dist(f.to_local(o + e.up), {0, 1, 0}) < 1e-9);      // +Y up
    CHECK(dist(f.to_local(o + e.north), {0, 0, -1}) < 1e-9);  // -Z north
    CHECK(orthonormal_error(f.rot) < 1e-14);
    // at_ecef: up axis is the ellipsoid normal under the point
    const LocalFrame f2 = LocalFrame::at_ecef(o);
    CHECK(dist(f2.origin, o) < 1e-12);
    CHECK(mat_diff(f2.rot, f.rot) < 1e-12);
}

FT_TEST(local_frame_round_trip_10km) {
    std::mt19937_64 rng(7);
    std::uniform_real_distribution<double> u(-10000.0, 10000.0);
    double worst = 0.0;
    for (const Geodetic& g : geodesy_points(200)) {
        const LocalFrame f = LocalFrame::at_geodetic(g.lat, g.lon, g.h);
        for (int k = 0; k < 20; ++k) {
            const DVec3 l{u(rng), u(rng) * 0.1, u(rng)};
            worst = std::max(worst, dist(f.to_local(f.to_ecef(l)), l));
        }
    }
    ft::measure("frame.roundtrip_10km.max_error", worst, "m");
    CHECK_MSG(worst < 1e-6, worst);
}

// Tolerances: double epsilon (2.2e-16) times the ECEF magnitude (6.4e6 m) is 1.4e-9 m per operation; a
// rebase is a handful of operations, so 1e-6 m (1 micrometre) leaves three orders of magnitude of margin.
FT_TEST(frame_rebase_preserves_position_velocity_orientation) {
    std::mt19937_64 rng(11);
    std::uniform_real_distribution<double> u(-1.0, 1.0);
    const auto origins = geodesy_points(64);
    double wp = 0, wv = 0, wo = 0, wn = 0;
    for (size_t k = 0; k + 1 < origins.size(); ++k) {
        const LocalFrame A = LocalFrame::at_geodetic(origins[k].lat, origins[k].lon, origins[k].h);
        // B: either a nearby frame (a few km away) or a frame on the other side of the planet
        LocalFrame B;
        if (k % 2 == 0) B = LocalFrame::at_ecef(A.to_ecef({u(rng) * 5000.0, u(rng) * 50.0, u(rng) * 5000.0}));
        else B = LocalFrame::at_geodetic(origins[k + 1].lat, origins[k + 1].lon, origins[k + 1].h);
        BodyState s{{u(rng) * 2000.0, u(rng) * 200.0, u(rng) * 2000.0}, {u(rng) * 50.0, u(rng) * 5.0, u(rng) * 50.0},
                    random_rotation(rng)};
        const BodyState g0 = to_ecef(s, A);
        const BodyState inB = to_frame(s, A, B);
        // the transformation is not trivial: B's coordinates differ from A's
        CHECK(length(inB.pos - s.pos) > 1.0);
        CHECK(length(g0.pos) > 6.3e6);
        const BodyState g1 = to_ecef(inB, B);
        const BodyState back = to_frame(inB, B, A);
        wp = std::max({wp, dist(g0.pos, g1.pos), dist(back.pos, s.pos)});
        wv = std::max({wv, dist(g0.vel, g1.vel), dist(back.vel, s.vel)});
        wo = std::max({wo, mat_diff(g0.orient, g1.orient), mat_diff(back.orient, s.orient)});
        wn = std::max(wn, orthonormal_error(inB.orient));
        // from_ecef inverts to_ecef
        const BodyState again = from_ecef(g0, A);
        wp = std::max(wp, dist(again.pos, s.pos));
    }
    ft::measure("frame.rebase.max_position_error", wp, "m");
    ft::measure("frame.rebase.max_velocity_error", wv, "m/s");
    ft::measure("frame.rebase.max_orientation_error", wo, "");
    CHECK_MSG(wp < 1e-6, wp);
    CHECK_MSG(wv < 1e-9, wv);
    CHECK_MSG(wo < 1e-12, wo);
    CHECK_MSG(wn < 1e-12, wn);
}

FT_TEST(frame_rebase_chain_does_not_drift) {
    // A body handed through 1,000 successive frames (a long journey of re-anchors) returns to the same
    // global state.
    std::mt19937_64 rng(13);
    std::uniform_real_distribution<double> u(-1.0, 1.0);
    LocalFrame cur = LocalFrame::at_geodetic(deg2rad(54.58), deg2rad(-3.35), 0.0);
    BodyState s{{10.0, 2.0, -30.0}, {3.0, 0.0, -4.0}, random_rotation(rng)};
    const BodyState start = to_ecef(s, cur);
    for (int k = 0; k < 1000; ++k) {
        const LocalFrame next = LocalFrame::at_ecef(cur.to_ecef({u(rng) * 3000.0, 0.0, u(rng) * 3000.0}));
        s = to_frame(s, cur, next);
        cur = next;
    }
    const BodyState end = to_ecef(s, cur);
    ft::measure("frame.chain1000.position_drift", dist(start.pos, end.pos), "m");
    CHECK(dist(start.pos, end.pos) < 1e-6);
    CHECK(dist(start.vel, end.vel) < 1e-9);
    CHECK(mat_diff(start.orient, end.orient) < 1e-11);
}

// Why local frames: float32 ECEF cannot hold centimetres; float32 local coordinates within 4 km can hold
// better than half a millimetre.
FT_TEST(float_precision_at_planetary_distance) {
    const LocalFrame f = LocalFrame::at_geodetic(deg2rad(54.58), deg2rad(-3.35), 100.0);
    std::mt19937_64 rng(17);
    std::uniform_real_distribution<double> u(-4000.0, 4000.0);
    double local_err = 0.0, ecef_err = 0.0;
    for (int k = 0; k < 10000; ++k) {
        const DVec3 l{u(rng), u(rng) * 0.05, u(rng)};
        const DVec3 lf{(double)(float)l.x, (double)(float)l.y, (double)(float)l.z};
        local_err = std::max(local_err, dist(f.to_ecef(lf), f.to_ecef(l)));
        const DVec3 p = f.to_ecef(l);
        const DVec3 pf{(double)(float)p.x, (double)(float)p.y, (double)(float)p.z};
        ecef_err = std::max(ecef_err, dist(pf, p));
    }
    ft::measure("precision.float32_local_4km.max_error", local_err, "m");
    ft::measure("precision.float32_ecef.max_error", ecef_err, "m");
    CHECK_MSG(local_err <= 5e-4, local_err);
    CHECK_MSG(ecef_err >= 0.05, ecef_err);
}
