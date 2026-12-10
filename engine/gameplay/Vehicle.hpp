// Data-driven four-wheel car on Jolt's WheeledVehicleController. Vehicle frame: +Y up, -Z forward.
#pragma once
#include "physics/Physics.hpp"

#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace bm {

struct WheelDef {
    Vec3 position;  // vehicle frame, at the suspension attachment
    bool steer = false, drive = false, handbrake = false;
};

struct VehicleDef {
    std::string name = "vehicle";
    float mass_kg = 1250;
    Vec3 body_half_extents{0.85f, 0.5f, 2.05f};
    Vec3 body_offset{0, 0.65f, 0};
    Vec3 com_offset{0, -0.3f, 0};
    float max_torque_nm = 260, min_rpm = 900, max_rpm = 6500;
    std::vector<float> gear_ratios{3.3f, 2.1f, 1.45f, 1.1f, 0.9f};
    float reverse_ratio = -3.2f, differential_ratio = 3.6f;
    float brake_torque_nm = 1800, handbrake_torque_nm = 3500;
    float max_steer_deg = 32;
    // Controller (V1.2): "car" (Jolt WheeledVehicleController; wheels in left/right pairs) or "motorcycle"
    // (Jolt MotorcycleController: exactly two in-line wheels, front steers with caster, the rear drives; the
    // controller leans the bike into turns and keeps it upright; no reverse gear: brake input only brakes).
    std::string controller = "car";
    float caster_deg = 30, max_lean_deg = 45;
    float lean_spring = 5000, lean_damping = 1000;  // Jolt defaults (tuned for ~240 kg); lighter bikes need less
    // Jolt's pitch/roll limit constraint. V1.1 used 60 deg: a tipped car was then held at exactly 60 deg
    // (on its side, or hanging over a canal edge) instead of falling or settling. 180 = off (default);
    // an overturned car is put back with recover().
    float max_pitch_roll_deg = 180;
    float susp_min = 0.25f, susp_max = 0.45f, susp_frequency = 1.6f, susp_damping = 0.55f;
    float wheel_radius = 0.32f, wheel_width = 0.2f;
    float longitudinal_friction = 1.2f, lateral_friction = 1.1f;
    // Anti-roll bar stiffness (N/m of left/right suspension compression difference, Jolt
    // VehicleAntiRollBar) per axle pair (wheels 0/1, 2/3, ...). 0 disables. Jolt applies it as an
    // explicit impulse: above ~6000 N/m it overshoots on uneven ground and can flip the car at spawn
    // (measured, runtime_tests "vehicle slope spawn"), so the parser caps it at 5000.
    float anti_roll_stiffness = 2500;
    // Water: the engine stalls when the water surface reaches this height in the vehicle frame
    // (air intake); the body floats on a simple box-volume buoyancy model while it is submerged.
    float wading_depth = 0.45f;
    float buoyancy_fraction = 0.6f;   // buoyant force at full body submersion / weight (< 1 sinks slowly)
    std::vector<WheelDef> wheels;
    Vec3 seat{0.38f, 0.75f, -0.1f};   // driver seat hip (H-)point, right-hand drive; the seated pelvis goes here
    std::vector<Vec3> exits;          // candidate exit points (feet), vehicle frame, in preference order
    float paint[3] = {0.55f, 0.06f, 0.05f};
    // Optional authored visuals (V1.2, ADR-015): asset UUIDs in the world revision. The body mesh is in the
    // vehicle frame; each wheel mesh is centred on its wheel with the axle along X (wheel model space).
    // Empty: the placeholder body/wheels generated from the dimensions are drawn.
    std::string visual_body;
    std::vector<std::string> visual_wheels;  // one per wheel (same order as `wheels`)
    bool hide_driver = false;                // e.g. a body without an interior
};

// Parses and validates a vehicle definition (AC-07/AC-08). Throws DataError on invalid input.
VehicleDef parse_vehicle(const std::string& json_text);

// Wheel centre height (vehicle frame) at static ride height: the spring is compressed by the
// vehicle's weight (g / (2 pi f)^2 for a Jolt spring of frequency f), clamped to the travel.
float static_wheel_center_y(const VehicleDef& def, const WheelDef& wheel);

// Placeholder body made of boxes, derived from the definition: it stays inside the collision box and
// leaves wheel arches around every axle at static ride height (V1.2 defect V04: V1.1 drew the body
// floating above the wheels and the driver through the roof). Slots: 0 paint, 1 glass, 2 trim, 3 headlight,
// 4 tail light (V1.2; both emissive, lit at night).
struct BodyBox {
    Vec3 center, half;
    std::uint32_t slot;
};
std::vector<BodyBox> placeholder_body_boxes(const VehicleDef& def);

class Vehicle {
public:
    Vehicle(PhysicsWorld& physics);
    ~Vehicle();
    void create(const VehicleDef& def, const DVec3& pos, float yaw);
    void destroy();
    bool valid() const;
    // Driver input: throttle/brake 0..1, steer -1..1 (right positive).
    void drive(float throttle, float brake, float steer, bool handbrake);
    void transform(DVec3& pos, Quat& rot) const;
    // Render transform interpolated between the previous and current physics tick (alpha 0..1).
    void interpolated(float alpha, DVec3& pos, Quat& rot) const;
    void wheel_transform(std::size_t i, DVec3& pos, Quat& rot) const;
    // Wheel transform in the vehicle frame (steer, suspension, spin). Render wheels as
    // interpolated body * local so they can never separate from the body (V1.2 defect V01).
    void wheel_local_transform(std::size_t i, Vec3& pos, Quat& rot) const;
    std::size_t wheel_count() const { return def_.wheels.size(); }
    DVec3 seat_position() const;
    DVec3 to_world(const Vec3& local) const;
    float forward_speed() const;  // m/s along the vehicle's forward axis
    float rpm() const;
    int gear() const;
    // Vehicle up axis . world up (1 upright, 0 on its side, -1 upside down).
    float uprightness() const;
    // Lowest point of the wheels at full suspension extension, vehicle frame (spawn clearance).
    float lowest_wheel_point() const;
    // Puts the vehicle back on its wheels at its current position and heading (no velocity).
    // `ground_y` is the ground height below it. V1.2 defect V03 (no recovery after rolling over).
    void recover(double ground_y);
    // Moves the vehicle to `pos` (vehicle frame origin) with heading `yaw`, at rest (test setup, respawn).
    void place(const DVec3& pos, float yaw);
    // Stops simulating the vehicle where it is (its ground is not loaded) until thaw(), drive() or place().
    void freeze();
    void thaw();
    // Water interaction, called once per fixed tick before the physics step. Returns the depth of the
    // water surface above the vehicle frame origin (<= 0: dry). V1.2 defect V05 (drove through water).
    float apply_water(double surface_y, bool in_water, float dt);
    bool engine_flooded() const { return flooded_; }
    void clear_flood() { flooded_ = false; }
    std::uint32_t body() const { return body_; }
    const VehicleDef& def() const { return def_; }
    // First unobstructed exit point (feet position), or false if all exits are blocked.
    // `unsafe` rejects otherwise free points (e.g. over water).
    bool find_exit(float capsule_half_height, float capsule_radius, DVec3& out,
                   const std::function<bool(const DVec3&)>& unsafe = {}) const;
    // Exit into water (V1.2 defect V06: the player was trapped in a car in a canal because every dry
    // exit lies over water). For each exit marker, then the point above the roof, the swimmer's feet
    // are placed at `swim_feet_below_surface` under the water surface. `water_at` returns false when
    // the point is not over water. Only free (non-overlapping) capsules are accepted.
    bool find_water_exit(float capsule_half_height, float capsule_radius, double swim_feet_below_surface,
                         const std::function<bool(const DVec3&, double& surface_y)>& water_at, DVec3& out) const;
    // Previous-tick transform for render interpolation.
    DVec3 prev_pos;
    Quat prev_rot;
    void store_previous();

private:
    struct Impl;
    std::unique_ptr<Impl> d_;
    PhysicsWorld& physics_;
    VehicleDef def_;
    std::uint32_t body_ = 0xffffffffu;
    float previous_forward_ = 1.f;
    bool flooded_ = false;
};

}  // namespace bm
