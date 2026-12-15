// Third-person character movement on Jolt CharacterVirtual, fixed-tick.
#pragma once
#include "gameplay/Input.hpp"
#include "gameplay/Water.hpp"
#include "physics/Physics.hpp"

#include <memory>

namespace JPH {
class CharacterVirtual;
}

namespace bm {

enum class MoveState : std::uint8_t { Idle, Walk, Run, Jump, Fall, Land, Wade, Swim, ClimbOut, Seated };
const char* move_state_name(MoveState s);

struct CharacterConfig {
    float height = 1.8f, radius = 0.3f;
    float walk_speed = 1.8f, run_speed = 5.4f;
    float ground_accel = 12.f, air_accel = 2.5f;
    float jump_speed = 4.9f;
    float max_slope_deg = 48.f, step_up = 0.42f, stick_down = 0.5f;
    float swim_speed = 1.3f, swim_fast = 2.3f;
    float wade_depth = 0.6f, swim_depth = 1.25f;  // feet-to-surface depths that switch modes
    float climb_max = 1.35f;                       // max bank height above the water surface to climb out
};

class Character {
public:
    Character(PhysicsWorld& physics, CharacterConfig cfg = {});
    ~Character();
    void spawn(const DVec3& feet, float yaw);
    // One fixed tick. `camera_yaw` orients movement input. `ground_ready` false freezes horizontal
    // motion (collision for the next area has not streamed in yet).
    void tick(float dt, const InputState& in, float camera_yaw, const WaterSystem& water, bool ground_ready);
    void set_enabled(bool enabled);  // false while seated in a vehicle (no collision presence)
    bool enabled() const { return enabled_; }
    void teleport(const DVec3& feet);
    // Moves the (disabled) character with its vehicle seat without changing movement state.
    void place(const DVec3& feet, float yaw);

    DVec3 position() const { return pos_; }          // feet
    DVec3 previous_position() const { return prev_pos_; }
    Vec3 velocity() const { return vel_; }
    float yaw() const { return yaw_; }               // facing (0 = north, CCW positive)
    float previous_yaw() const { return prev_yaw_; }
    MoveState state() const { return state_; }
    float state_time() const { return state_time_; }
    float posture() const { return posture_; } // 0 standing, 1 crouched, 2 prone
    float eye_height() const { return (mounted_?2.36f:1.634f)-.49f*posture_-.25f*std::max(0.f,posture_-1.f); }
    bool grounded() const { return grounded_; }
    float horizontal_speed() const { return std::sqrt(vel_.x * vel_.x + vel_.z * vel_.z); }
    const CharacterConfig& config() const { return cfg_; }
    std::uint64_t ground_user_data() const { return ground_user_; }
    std::uint32_t landings() const { return landings_; }
    std::uint32_t frozen_ticks() const { return frozen_ticks_; }

private:
    void set_state(MoveState s);
    bool try_climb_out(const WaterSystem& water, const DVec3& surface_point, double surface_y);
    PhysicsWorld& physics_;
    CharacterConfig cfg_;
    JPH::CharacterVirtual* character_ = nullptr;  // owned (JPH::Ref inside impl)
    struct Impl;
    std::unique_ptr<Impl> d_;
    DVec3 pos_, prev_pos_;
    Vec3 vel_{};
    float yaw_ = 0, prev_yaw_ = 0;
    MoveState state_ = MoveState::Idle;
    float state_time_ = 0;
    bool mounted_=false;
    bool grounded_ = false, enabled_ = true;
    std::uint64_t ground_user_ = 0;
    std::uint32_t landings_ = 0, frozen_ticks_ = 0;
    DVec3 climb_from_, climb_to_;
    float air_time_ = 0, posture_=0, breach_=0;
    int stance_=0;
};

}  // namespace bm
