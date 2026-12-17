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
    // An ordinary adult on firm level ground (sources: research/worldforge/MOVEMENT_REALISM_2026-12-15.md): a
    // comfortable walk, an easy jog (the run key), and a flat-out run (run key pressed twice and held) that lasts
    // about as long as a person can keep one up.
    // Aaron, 15 December evening: walking and running felt far too slow at 1.4 / 3.1 m/s. A brisk walk (the top of the
    // natural range, just under the walk-run change) and an easy run; the sprint is unchanged (PERF_AND_FEEL notes).
    // Second playtest that evening: the walk is right; the run wants a little more, so 4.0 m/s.
    float walk_speed = 2.0f, run_speed = 4.0f, sprint_speed = 6.0f;
    float gait_change = 2.1f;                       // people break from a walk into a run at about 2 m/s
    float sprint_seconds = 18.f, wind_back_s = 40.f;  // breath for a sprint, and the time to get it back at a walk
    // Feet on the ground: a push that fades towards top speed (a = accel (1 - v / accel_top)), a firm stop, an easier
    // slowing from one gait to the next, and the sideways force a turn at speed may ask of the feet.
    float accel = 5.5f, accel_top = 7.f, brake = 6.f, ease = 3.f, grip = 7.f;
    float ride_walk = 3.85f, ride_run = 9.6f, ride_accel = 3.f, ride_top = 12.f;  // on horseback: a trot and a gallop
    // Speeds the procedural walk and run cycles were drawn for. The animator plays them at speed / these, so the
    // feet keep pace with the ground at any gait. They are not how fast anyone moves.
    float anim_walk_ref = 1.8f, anim_run_ref = 5.4f;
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
    float wind() const { return wind_; }             // 1 rested; 0 too blown to sprint
    float grade() const { return grade_; }           // rise over run along the way it is going, smoothed
    float pace_on_grade() const;                     // the share of the level-ground speed this grade leaves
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
    float wind_ = 1, grade_ = 0;
    bool blown_ = false;
    int stance_=0;
};

}  // namespace bm
