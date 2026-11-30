#include "CameraRig.hpp"

namespace bm {

CameraRig::CameraRig() {
    vehicle_.distance = 6.8f;
    vehicle_.height = 2.0f;
    vehicle_.shoulder = 0.f;
    vehicle_.follow_rate = 9.f;
    vehicle_.min_pitch = -0.9f;
    vehicle_.max_pitch = 0.5f;
}

void CameraRig::set_mode(CameraMode m) {
    if (m == mode_) return;
    mode_ = m;
    if (m == CameraMode::Vehicle) pitch_ = -0.18f;
}

void CameraRig::update(float dt, const InputState& in, const DVec3& target, float target_yaw, const PhysicsWorld* physics,
                       std::uint32_t ignore_body, double floor_y) {
    yaw_ = wrap_angle(yaw_ - in.look_x);
    pitch_ = clampf(pitch_ - in.look_y, profile().min_pitch, profile().max_pitch);
    if (mode_ == CameraMode::Free) {
        Vec3 f{-std::sin(yaw_) * std::cos(pitch_), std::sin(pitch_), -std::cos(yaw_) * std::cos(pitch_)};
        Vec3 r{std::cos(yaw_), 0, -std::sin(yaw_)};
        float speed = in.sprint ? 60.f : 12.f;
        position_ += DVec3(f * (in.move_y * speed * dt) + r * (in.move_x * speed * dt));
        if (in.jump) position_.y += speed * dt;
        forward_ = f;
        return;
    }
    // Vehicle chase: drift behind the car's heading when the player is not steering the camera.
    if (mode_ == CameraMode::Vehicle) {
        if (std::fabs(in.look_x) + std::fabs(in.look_y) > 1e-4f) idle_time_ = 0;
        else idle_time_ += dt;
        if (idle_time_ > 1.2f) yaw_ = wrap_angle(yaw_ + wrap_angle(target_yaw - yaw_) * std::min(1.f, dt * 2.f));
    }
    const auto& p = profile();
    if (!initialised_) {
        smoothed_target_ = target;
        initialised_ = true;
    }
    // Smooth the focus point (removes physics jitter) but never lag more than 1.5 m behind.
    double a = 1.0 - std::exp(-p.follow_rate * dt);
    smoothed_target_ = smoothed_target_ + (target - smoothed_target_) * a;
    if (length(target - smoothed_target_) > 1.5) smoothed_target_ = target + normalize(smoothed_target_ - target) * 1.5;

    Vec3 f{-std::sin(yaw_) * std::cos(pitch_), std::sin(pitch_), -std::cos(yaw_) * std::cos(pitch_)};
    Vec3 right{std::cos(yaw_), 0, -std::sin(yaw_)};
    DVec3 pivot = smoothed_target_ + DVec3{0, p.height, 0} + DVec3(right * p.shoulder);
    float want = p.distance;
    float allowed = want;
    obstructed_ = false;
    if (collision_enabled && physics) {
        // Sphere-cast from the pivot towards the desired camera position; stop short of obstacles.
        Vec3 delta = -f * want;
        float frac = physics->sphere_cast(pivot, delta, p.probe_radius, ignore_body);
        if (frac < 1.f) {
            allowed = std::max(0.35f, want * frac - 0.05f);
            obstructed_ = true;
        }
    }
    // Pull in immediately when obstructed; recover smoothly to the configured distance.
    if (allowed < distance_) distance_ = allowed;
    else distance_ = smooth_approach(distance_, allowed, p.recover_rate, dt);
    position_ = pivot - DVec3(f * distance_);
    forward_ = f;
    // Water floor: the camera slides along the surface (kept kFloorClearance above it) and keeps aiming at the
    // pivot. Continuous in the pitch, so mouse-look never moves the view through the water plane.
    floor_limited_ = false;
    if (floor_y > kNoFloor && position_.y < floor_y + kFloorClearance) {
        position_.y = floor_y + kFloorClearance;
        Vec3 aim = Vec3(pivot - position_);
        if (length(aim) > 0.2f) forward_ = normalize(aim);
        floor_limited_ = true;
    }
}

void CameraRig::fill(Camera& cam) const {
    cam.position = position_;
    cam.forward = forward_;
    cam.up = {0, 1, 0};
}

}  // namespace bm
