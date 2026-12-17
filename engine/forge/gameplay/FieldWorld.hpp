#pragma once
// What the field systems (foraging, fires, hauling, framing, wildlife) may ask about the ground around
// them. The caller implements it over its own terrain and physics. Read only: nothing here owns state.
//
// Coordinates are metres in the landing frame, the space of the live character: +X east, +Y up, -Z north.
// Stored positions are whole millimetres in that frame (Spot). Saved operations hold ECEF instead, so a
// record never depends on a render tile or a region frame (contract A3).
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

#include "forge/geo/Frames.hpp"
#include "forge/geo/Vec.hpp"

namespace forge::play {

struct Habitat {  // 0..1, the four channels of the nature field
    double wood = 0, rock = 0, beach = 0, water = 0;
};
constexpr double kWaterEdge = 91 / 255.0;  // the drawn shoreline
constexpr double kDamp = 28 / 255.0;       // bank vegetation starts here
constexpr double kDryLimit = 35 / 255.0;   // the live limit for building

struct Trunk {  // a standing tree
    uint64_t key = 0;
    DVec3 foot;
    double radius = 0, height = 0;  // at the foot
    double bole = 0, crown = 0;     // clear trunk height, crown radius
    double radius_at(double h) const { return radius * (1 - 0.8 * std::clamp(h / height, 0.0, 1.0)); }
};
struct Stump {  // what is left of a felled tree: upright, with a flat top
    uint64_t key = 0;
    DVec3 foot;
    double radius = 0, height = 0;
};
struct Boulder {  // a solid rock, as a sphere
    uint64_t key = 0;
    DVec3 centre;
    double radius = 0;
};

struct FieldWorld {
    virtual ~FieldWorld() = default;
    // False while trees or rocks within `radius` are still being loaded. A support that is only missing
    // because its tile is not there yet must not bring anything down, so nothing is judged until then.
    virtual bool ready(double, double, double) const { return true; }
    virtual double ground(double x, double z) const = 0;
    virtual Habitat habitat(double x, double z) const = 0;
    // Undisturbed water column in metres. Unknown terrain supplies no liquid.
    virtual double initial_water_depth(double, double) const { return 0.; }
    virtual bool open_basin(double x,double z) const { return initial_water_depth(x,z)>0; }
    // Everything whose centre lies within `radius` metres of (x, z) in plan. Any order.
    virtual std::vector<Trunk> trunks(double, double, double) const { return {}; }
    virtual std::vector<Boulder> boulders(double, double, double) const { return {}; }
    virtual std::vector<Stump> stumps(double, double, double) const { return {}; }
    // Something solid between two points: terrain, a rock, a wall.
    virtual bool blocked(const DVec3&, const DVec3&) const { return false; }
    // How far a short thick line has to move to leave whatever is solid there, the ground apart. False when it is
    // clear. This one knows the trees, stumps and rocks above; a caller with real physics answers for everything.
    virtual bool push_out(const DVec3& a, const DVec3& b, double radius, DVec3& out) const;
    // A roof overhead keeps rain off.
    virtual bool sheltered(const DVec3&) const { return false; }
};

inline DVec3 ground_normal(const FieldWorld& w, double x, double z, double step = 0.4) {
    return normalize(DVec3{w.ground(x - step, z) - w.ground(x + step, z), 2 * step, w.ground(x, z - step) - w.ground(x, z + step)});
}
inline DVec3 on_ground(const FieldWorld& w, double x, double z) { return {x, w.ground(x, z), z}; }
inline double flat_length(const DVec3& v) { return std::hypot(v.x, v.z); }
inline DVec3 flattened(const DVec3& v) { return {v.x, 0, v.z}; }
inline DVec3 lerp3(const DVec3& a, const DVec3& b, double u) { return a + (b - a) * u; }

struct Spot {  // millimetres in the landing frame
    int32_t x = 0, y = 0, z = 0;
    bool operator==(const Spot&) const = default;
};
inline Spot spot(const DVec3& p) {
    return {(int32_t)std::llround(p.x * 1000), (int32_t)std::llround(p.y * 1000), (int32_t)std::llround(p.z * 1000)};
}
inline DVec3 metres(const Spot& s) { return {s.x * .001, s.y * .001, s.z * .001}; }

// Closest points of the segments ab and cd, as fractions along each. Returns their distance.
double segment_gap(const DVec3& a, const DVec3& b, const DVec3& c, const DVec3& d, double& u, double& v);
double point_gap(const DVec3& p, const DVec3& a, const DVec3& b, double& u);

}  // namespace forge::play
