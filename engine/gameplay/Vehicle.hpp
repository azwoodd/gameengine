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
    float susp_min = 0.25f, susp_max = 0.45f, susp_frequency = 1.6f, susp_damping = 0.55f;
    float wheel_radius = 0.32f, wheel_width = 0.2f;
    float longitudinal_friction = 1.2f, lateral_friction = 1.1f;
    std::vector<WheelDef> wheels;
    Vec3 seat{0.38f, 0.75f, -0.1f};   // driver seat (right-hand drive)
    std::vector<Vec3> exits;          // candidate exit points (feet), vehicle frame, in preference order
    float paint[3] = {0.55f, 0.06f, 0.05f};
};

// Parses and validates a vehicle definition (AC-07/AC-08). Throws DataError on invalid input.
VehicleDef parse_vehicle(const std::string& json_text);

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
    void wheel_transform(std::size_t i, DVec3& pos, Quat& rot) const;
    std::size_t wheel_count() const { return def_.wheels.size(); }
    DVec3 seat_position() const;
    DVec3 to_world(const Vec3& local) const;
    float forward_speed() const;  // m/s along the vehicle's forward axis
    float rpm() const;
    int gear() const;
    std::uint32_t body() const { return body_; }
    const VehicleDef& def() const { return def_; }
    // First unobstructed exit point (feet position), or false if all exits are blocked.
    // `unsafe` rejects otherwise free points (e.g. over water).
    bool find_exit(float capsule_half_height, float capsule_radius, DVec3& out,
                   const std::function<bool(const DVec3&)>& unsafe = {}) const;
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
};

}  // namespace bm
