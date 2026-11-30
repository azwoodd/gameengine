// Ambient traffic (V1.2): a lane graph built from the revision's road features, and a simple driver
// (pure-pursuit steering, speed from the road class, curvature and the vehicle ahead). Runtime axes:
// +X east, +Y up, -Z north. Pure functions here are unit-tested in runtime_tests; Game owns the cars.
#pragma once
#include "core/Math.hpp"

#include <cstdint>
#include <string>
#include <vector>

namespace bm {

struct RoadRecord;

struct Lane {
    std::vector<DVec3> pts;   // lane centre line in the direction of travel
    std::vector<double> s;    // cumulative plan length at each point
    float speed = 11.f;       // speed limit, m/s
    int road = -1;            // index of the road feature it came from
    int reverse = -1;         // the opposite-direction lane of the same road piece (U-turn), or -1
    int start_node = -1, end_node = -1;
    std::vector<int> next;    // lanes that continue from this lane's end node
    bool connector = false;   // a curve across a junction from one lane to the next (V1.2)
    bool give_way = false;    // enters its end node from a minor road: yields to major-road traffic (V1.2)
    double length() const { return s.empty() ? 0.0 : s.back(); }
};

struct LaneGraph {
    std::vector<Lane> lanes;
    std::vector<DVec3> nodes;  // junction / end nodes (road centre line)

    // Driveable roads: not footways/paths, lanes != 0, at least 5 m wide (3 m one-way). Roads are split where
    // they cross or where one ends on another (T-junction); every piece gets a
    // lane per direction (one for one-way roads) offset to the driving side; lanes meeting at a node are
    // connected unless the turn is sharper than `max_turn_deg`. A dead end connects to its U-turn lane.
    void build(const std::vector<RoadRecord>& roads, bool drive_left = true, double max_turn_deg = 150.0);
    DVec3 point_at(int lane, double s) const;      // clamped to the lane
    static DVec3 point_at_on(const Lane& lane, double s);
    DVec3 direction_at(int lane, double s) const;  // unit plan direction (y = 0)
    // Nearest arc length on the lane to p (plan distance), searched within [hint - window, hint + window]
    // when window > 0.
    double project(int lane, const DVec3& p, double hint = 0.0, double window = 0.0) const;
    // Smallest turn radius on the lane between s0 and s1 (plan, metres; large for straight lanes).
    double min_radius(int lane, double s0, double s1) const;
    bool empty() const { return lanes.empty(); }
};

// Path helpers shared by traffic lanes and pedestrian walk lines: resample to ~1 m and smooth (ends fixed);
// offset sideways (positive = left of the direction of travel, plan).
std::vector<DVec3> smooth_path(const std::vector<DVec3>& pts, int passes = 12);
std::vector<DVec3> offset_line(const std::vector<DVec3>& pts, double off);

// Speed limit for a road class (OSM highway values), m/s.
float road_speed_limit(const std::string& kind);

struct DriveCommand {
    float throttle = 0, brake = 0, steer = 0;
    bool handbrake = false;
};

// Pure-pursuit driver toward `target` with speed control toward `target_speed` (never reverses: brake only
// while moving forward, handbrake to hold). fwd: unit plan forward of
// the car (y ignored); speed: current forward speed (m/s); wheelbase and max steer angle of the car.
DriveCommand drive_toward(const DVec3& pos, const Vec3& fwd, float speed, const DVec3& target, float target_speed,
                          float wheelbase, float max_steer_deg);

// Deterministic generator for traffic decisions (xorshift64*; same seed, same traffic).
struct TrafficRng {
    std::uint64_t state = 0x9E3779B97F4A7C15ull;
    std::uint64_t next() {
        state ^= state >> 12;
        state ^= state << 25;
        state ^= state >> 27;
        return state * 2685821657736338717ull;
    }
    double uniform() { return double(next() >> 11) * (1.0 / 9007199254740992.0); }
    int below(int n) { return n > 0 ? int(next() % std::uint64_t(n)) : 0; }
};

}  // namespace bm
