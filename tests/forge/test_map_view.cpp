// Atlas checkpoint 3: compass bearings and north-up minimap coordinates in the landing frame.
#include <cmath>
#include <numbers>
#include <random>
#include <utility>

#include "TestHarness.hpp"
#include "core/Math.hpp"
#include "forge/gameplay/MapView.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/geo/Geodesy.hpp"

using namespace forge::play;

namespace {
constexpr double kPiD = std::numbers::pi;
bool near_to(double a, double b, double tol = 1e-9) { return std::abs(a - b) <= tol; }
double turn(double a, double b) { return std::abs(std::remainder(a - b, 360)); }
}  // namespace

FT_TEST(map_cardinal_directions) {
    const struct { double dx, dz, bearing; } cases[] = {{0, -10, 0}, {10, 0, 90}, {0, 10, 180}, {-10, 0, 270},
                                                        {10, -10, 45}, {10, 10, 135}, {-10, 10, 225}, {-10, -10, 315}};
    for (const auto& c : cases) {
        CHECK_MSG(near_to(bearing_to(3, 4, 3 + c.dx, 4 + c.dz), c.bearing), c.bearing);
        const auto m = map_mark(3, 4, 3 + c.dx, 4 + c.dz, 100);
        CHECK(m.visible && m.inside && near_to(m.bearing_deg, c.bearing));
        CHECK(near_to(m.x, c.dx / 100) && near_to(m.y, c.dz / 100));  // north is up: smaller y
        CHECK(near_to(m.distance_m, std::hypot(c.dx, c.dz)));
    }
    CHECK(near_to(bearing_from_yaw(0), 0) && near_to(bearing_from_yaw(-kPiD / 2), 90) && near_to(bearing_from_yaw(kPiD / 2), 270));
    CHECK(near_to(std::abs(bearing_offset(bearing_from_yaw(kPiD), 0)), 180));
    CHECK(bearing_to(1, 1, 1, 1) == 0);
}

FT_TEST(map_bearing_matches_the_character_and_hut_code) {
    // Expedition.cpp places a hut at feet + Quat::yaw(facing).rotate({0, 0, -4.5}).
    for (int i = -720; i <= 720; i += 7) {
        const float yaw = float(i) * bm::kPi / 180.f;
        const bm::Vec3 hut = bm::Quat::yaw(yaw).rotate({0, 0, -4.5f});
        const double b = bearing_from_yaw(yaw);
        CHECK(b >= 0 && b < 360);
        CHECK_MSG(turn(b, bearing_to(0, 0, hut.x, hut.z)) < 1e-3, i);
        CHECK(near_to(bearing_offset(bearing_to(0, 0, hut.x, hut.z), b), 0, 1e-3));
        const auto m = map_mark(0, 0, hut.x, hut.z, 45);
        CHECK(m.inside && near_to(std::hypot(m.x, m.y), 0.1, 1e-6));
    }
}

FT_TEST(map_north_is_true_north_at_the_landing) {
    using namespace forge;
    // A hut stored in ECEF, as Camp v1 stores it, around the pilot pin and the Bernese and southern ones.
    for (const auto& [lat, lon] : {std::pair{54.57750791559553, -3.351243678446849}, {46.5982, 7.9075}, {-43.5, 170.1}, {0.0, -180.0}}) {
        const auto frame = LocalFrame::at_geodetic(lat * kPiD / 180, lon * kPiD / 180, 100);
        for (const auto& [x, z] : {std::pair{0.0, -1000.0}, {1000.0, 0.0}, {0.0, 1000.0}, {-1000.0, 0.0}, {12.5, -7.5}}) {
            const auto g = ecef_to_geodetic(frame.to_ecef({x, 0, z}));
            const double north = (g.lat * 180 / kPiD - lat) * 111'000;
            const double east = std::remainder(g.lon * 180 / kPiD - lon, 360) * 111'000 * std::cos(lat * kPiD / 180);
            const auto m = map_mark(0, 0, x, z, 1050);
            // The spherical scale is within 1 percent of the ellipsoid.
            CHECK_MSG(near_to(-m.y * 1050, north, 12) && near_to(m.x * 1050, east, 12),
                      lat << " " << x << " " << z << " " << north << " " << east);
            CHECK(turn(m.bearing_deg, std::atan2(east, north) * 180 / kPiD) < 0.5);
            // How far true north has turned at the edge of the walk, as the header states.
            const auto edge = ecef_to_geodetic(frame.to_ecef({1050, 0, 0}));
            const double convergence = std::abs(std::remainder(edge.lon * 180 / kPiD - lon, 360) * std::sin(lat * kPiD / 180));
            CHECK_MSG(convergence <= 0.01 * std::abs(std::tan(lat * kPiD / 180)) + 1e-12, convergence);
        }
    }
}

FT_TEST(map_wraparound) {
    CHECK(near_to(bearing_offset(10, 350), 20) && near_to(bearing_offset(350, 10), -20));
    CHECK(near_to(bearing_offset(0, 360), 0) && near_to(bearing_offset(725, 5), 0));
    CHECK(near_to(bearing_offset(180, 0), -180) && near_to(bearing_offset(0, 180), -180));
    CHECK(turn(bearing_from_yaw(-2 * kPiD), 0) < 1e-9 && bearing_from_yaw(1e-18) >= 0 && bearing_from_yaw(1e-18) < 360);
    std::mt19937_64 rng(3);
    std::uniform_real_distribution<double> u(-2000, 2000);
    for (int i = 0; i < 20000; ++i) {
        const double a = u(rng), b = u(rng), d = bearing_offset(a, b);
        CHECK(d >= -180 && d < 180 && turn(b + d, a) < 1e-9);
        const double dx = u(rng), dz = u(rng), k = bearing_to(0, 0, dx, dz);
        CHECK(k >= 0 && k < 360);
        CHECK(near_to(std::sin(k * kPiD / 180) * std::hypot(dx, dz), dx, 1e-8));
        CHECK(near_to(-std::cos(k * kPiD / 180) * std::hypot(dx, dz), dz, 1e-8));
    }
    // The tape across north. Facing 350 degrees with a 60 degree half span.
    auto t = tape_mark(20, 350, 60);
    CHECK(t.visible && near_to(t.x, 0.5));
    t = tape_mark(320, 350, 60);
    CHECK(t.visible && near_to(t.x, -0.5));
    t = tape_mark(50, 350, 60);
    CHECK(t.visible && near_to(t.x, 1));
    t = tape_mark(51, 350, 60);
    CHECK(!t.visible && t.x == 1);
    t = tape_mark(180, 350, 60);
    CHECK(!t.visible && t.x == -1);
    for (double bad : {0.0, -5.0, 181.0, (double)NAN}) CHECK(!tape_mark(0, 0, bad).visible);
    CHECK(!tape_mark(NAN, 0, 60).visible && !tape_mark(0, INFINITY, 60).visible);
}

FT_TEST(map_clipping) {
    auto m = map_mark(0, 0, 100, 0, 100);
    CHECK(m.inside && near_to(m.x, 1) && near_to(m.y, 0));
    m = map_mark(0, 0, 100.001, 0, 100);
    CHECK(!m.inside && m.visible && near_to(m.x, 1) && near_to(m.distance_m, 100.001));
    m = map_mark(10, 10, 10 + 3000, 10 - 4000, 50);
    CHECK(!m.inside && near_to(m.x, 0.6) && near_to(m.y, -0.8) && near_to(m.distance_m, 5000));
    CHECK(near_to(m.bearing_deg, std::atan2(3.0, 4.0) * 180 / kPiD));
    for (int i = 0; i < 3600; ++i) {
        const double a = i * kPiD / 1800;
        for (double r : {1.0, 49.9, 50.1, 1e6}) {
            m = map_mark(-7, 4, -7 + std::sin(a) * r, 4 - std::cos(a) * r, 50);
            CHECK(std::hypot(m.x, m.y) <= 1 + 1e-12 && m.inside == (r < 50));
            CHECK(turn(m.bearing_deg, i * 0.1) < 1e-6);
        }
    }
    for (double bad : {0.0, -1.0, (double)NAN, (double)INFINITY}) CHECK(!map_mark(0, 0, 1, 1, bad).visible);
    CHECK(!map_mark(NAN, 0, 1, 1, 50).visible && !map_mark(0, 0, 1, INFINITY, 50).visible);
}

FT_TEST(map_known_hut_offset) {
    // Player at the recorded hut-e position, hut 6 m east and 8 m north of it.
    const double px = -7.0, pz = -4.609841;
    const auto m = map_mark(px, pz, px + 6, pz - 8, 40);
    CHECK(m.inside && near_to(m.x, 0.15) && near_to(m.y, -0.2) && near_to(m.distance_m, 10));
    CHECK(near_to(m.bearing_deg, 36.86989764584402));
    // Facing north-east the hut is 8.13 degrees to the left of the tape's centre.
    const double heading = bearing_from_yaw(-kPiD / 4);
    CHECK(near_to(heading, 45) && near_to(tape_mark(m.bearing_deg, heading, 90).x, -8.13010235415598 / 90));
}
