// Third-person follow camera with collision, vehicle chase profile and a free development camera.
// The camera only reads physics (sphere casts); it never changes simulation state (AC-03).
#pragma once
#include "gameplay/Input.hpp"
#include "physics/Physics.hpp"
#include "render/Renderer.hpp"

namespace bm {

enum class CameraMode { Follow, Vehicle, Free };

struct CameraProfile {
    float distance = 4.2f, height = 1.55f, shoulder = 0.35f;
    float min_pitch = -1.2f, max_pitch = 0.9f;
    float follow_rate = 14.f, recover_rate = 3.f, probe_radius = 0.22f;
};

class CameraRig {
public:
    CameraRig();
    // target: focus point (character chest / vehicle centre), target_yaw: facing used for vehicle chase.
    // floor_y (V1.3 defect E03): a water surface under the pivot; the camera slides along it, kFloorClearance
    // above, aiming at the pivot (V1.2 let it sink ~1.3 m into the water when looking up while swimming, so
    // mouse-look moved the view back and forth through the water plane).
    static constexpr double kNoFloor = -1e300;
    static constexpr float kFloorClearance = 0.3f;
    void update(float dt, const InputState& in, const DVec3& target, float target_yaw, const PhysicsWorld* physics,
                std::uint32_t ignore_body, double floor_y = kNoFloor);
    bool floor_limited() const { return floor_limited_; }
    void set_mode(CameraMode m);
    CameraMode mode() const { return mode_; }
    float yaw() const { return yaw_; }
    float pitch() const { return pitch_; }
    void set_yaw(float y) { yaw_ = y; }
    void set_pitch(float p) { pitch_ = p; }  // V1.5 Studio commands; clamped to the profile on the next update
    void fill(Camera& cam) const;
    float current_distance() const { return distance_; }
    float desired_distance() const { return profile().distance; }
    bool collision_enabled = true;
    bool obstructed() const { return obstructed_; }
    DVec3 position() const { return position_; }
    void set_free_position(const DVec3& p) { position_ = p; }

private:
    const CameraProfile& profile() const { return mode_ == CameraMode::Vehicle ? vehicle_ : follow_; }
    CameraMode mode_ = CameraMode::Follow;
    CameraProfile follow_, vehicle_;
    float yaw_ = 0, pitch_ = -0.2f;
    float distance_ = 4.2f;
    DVec3 position_, smoothed_target_;
    Vec3 forward_{0, 0, -1};
    bool initialised_ = false, obstructed_ = false, floor_limited_ = false;
    float idle_time_ = 0;
};

}  // namespace bm
