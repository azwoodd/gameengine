#include "Character.hpp"

#include <Jolt/Jolt.h>

#include <Jolt/Physics/Character/CharacterVirtual.h>
#include <Jolt/Physics/Collision/Shape/CapsuleShape.h>
#include <Jolt/Physics/Collision/Shape/RotatedTranslatedShape.h>
#include <Jolt/Physics/PhysicsSystem.h>

namespace bm {

const char* move_state_name(MoveState s) {
    static const char* n[] = {"idle", "walk", "run", "jump", "fall", "land", "wade", "swim", "climb_out", "seated"};
    return n[int(s)];
}

struct Character::Impl {
    JPH::Ref<JPH::CharacterVirtual> ch;
};

namespace {
Vec3 yaw_forward(float yaw) { return {-std::sin(yaw), 0, -std::cos(yaw)}; }
Vec3 yaw_right(float yaw) { return {std::cos(yaw), 0, -std::sin(yaw)}; }
JPH::RVec3 to_j(const DVec3& v) { return JPH::RVec3(v.x, v.y, v.z); }
DVec3 from_j(JPH::RVec3Arg v) { return {double(v.GetX()), double(v.GetY()), double(v.GetZ())}; }
}  // namespace

Character::Character(PhysicsWorld& physics, CharacterConfig cfg) : physics_(physics), cfg_(cfg), d_(std::make_unique<Impl>()) {}
Character::~Character() = default;

void Character::spawn(const DVec3& feet, float yaw) {
    JPH::Ref<JPH::CharacterVirtualSettings> s = new JPH::CharacterVirtualSettings();
    float half = 0.5f * (cfg_.height - 2 * cfg_.radius);
    s->mShape = JPH::RotatedTranslatedShapeSettings(JPH::Vec3(0, half + cfg_.radius, 0), JPH::Quat::sIdentity(),
                                                    new JPH::CapsuleShape(half, cfg_.radius))
                    .Create()
                    .Get();
    s->mMaxSlopeAngle = JPH::DegreesToRadians(cfg_.max_slope_deg);
    s->mSupportingVolume = JPH::Plane(JPH::Vec3::sAxisY(), -cfg_.radius);
    s->mCharacterPadding = 0.02f;
    s->mPenetrationRecoverySpeed = 1.0f;
    s->mPredictiveContactDistance = 0.1f;
    s->mBackFaceMode = JPH::EBackFaceMode::CollideWithBackFaces;
    s->mMass = 75.f;
    s->mMaxStrength = 150.f;
    s->mEnhancedInternalEdgeRemoval = true;
    d_->ch = new JPH::CharacterVirtual(s, to_j(feet), JPH::Quat::sIdentity(), 0, &physics_.system());
    pos_ = prev_pos_ = feet;
    yaw_ = prev_yaw_ = yaw;
    vel_ = {};
    set_state(MoveState::Idle);
}

void Character::teleport(const DVec3& feet) {
    if (d_->ch) {
        d_->ch->SetPosition(to_j(feet));
        d_->ch->SetLinearVelocity(JPH::Vec3::sZero());
    }
    pos_ = prev_pos_ = feet;
    vel_ = {};
    set_state(MoveState::Idle);
}

void Character::place(const DVec3& feet, float yaw) {
    prev_pos_ = pos_;
    prev_yaw_ = yaw_;
    pos_ = feet;
    yaw_ = yaw;
    vel_ = {};
    if (d_->ch) d_->ch->SetPosition(to_j(feet));
}

void Character::set_enabled(bool e) {
    enabled_ = e;
    if (!e) set_state(MoveState::Seated);
    else if (state_ == MoveState::Seated) set_state(MoveState::Idle);
}

void Character::set_state(MoveState s) {
    if (s == state_) return;
    if (s == MoveState::Land) ++landings_;
    state_ = s;
    state_time_ = 0;
}

bool Character::try_climb_out(const WaterSystem& water, const DVec3& surface_point, double surface_y) {
    Vec3 fwd = yaw_forward(yaw_);
    DVec3 target;
    bool found = false;
    if (const DVec3* exit = water.nearest_exit(surface_point, 3.0)) {
        target = *exit;
        found = true;
    } else {
        // Probe ahead for a solid bank or wall top at a climbable height. Water outlines are approximate,
        // so a solid hit above the surface counts even when it lies inside the outline.
        for (float reach : {0.6f, 1.0f, 1.5f, 2.2f, 3.0f}) {
            DVec3 probe = surface_point + DVec3(fwd * reach);
            RayHit hit;
            DVec3 from{probe.x, surface_y + cfg_.climb_max + 0.3, probe.z};
            if (!physics_.raycast(from, {0, -(cfg_.climb_max + 0.8f), 0}, hit, false)) continue;
            if (hit.normal.y < 0.7f || hit.point.y < surface_y - 0.1 || hit.point.y > surface_y + cfg_.climb_max) continue;
            target = hit.point + DVec3(fwd * 0.25f);
            found = true;
            break;
        }
    }
    if (!found) return false;
    float half = 0.5f * (cfg_.height - 2 * cfg_.radius);
    if (physics_.overlaps_capsule(target + DVec3{0, half + cfg_.radius + 0.05, 0}, half, cfg_.radius - 0.03f)) return false;
    climb_from_ = pos_;
    climb_to_ = target;
    set_state(MoveState::ClimbOut);
    return true;
}

void Character::tick(float dt, const InputState& in, float camera_yaw, const WaterSystem& water, bool ground_ready) {
    prev_pos_ = pos_;
    prev_yaw_ = yaw_;
    state_time_ += dt;
    if (!enabled_ || !d_->ch) return;
    auto& ch = *d_->ch;

    if (state_ == MoveState::ClimbOut) {
        float t = clampf(state_time_ / 0.8f, 0, 1);
        float up = clampf(t / 0.6f, 0, 1), across = clampf((t - 0.4f) / 0.6f, 0, 1);
        DVec3 p{climb_from_.x + (climb_to_.x - climb_from_.x) * across, climb_from_.y + (climb_to_.y - climb_from_.y) * up,
                climb_from_.z + (climb_to_.z - climb_from_.z) * across};
        ch.SetPosition(to_j(p));
        pos_ = p;
        vel_ = {};
        if (t >= 1.f) {
            ch.SetLinearVelocity(JPH::Vec3::sZero());
            set_state(MoveState::Idle);
        }
        return;
    }

    // Desired horizontal motion relative to the camera.
    Vec3 dir = yaw_forward(camera_yaw) * in.move_y + yaw_right(camera_yaw) * in.move_x;
    float amount = std::min(1.f, length(dir));
    if (amount > 1e-3f) dir = normalize(dir);
    if (!ground_ready) {
        amount = 0;
        ++frozen_ticks_;
    }
    if (amount > 0.05f) {
        float target = std::atan2(-dir.x, -dir.z);
        float diff = wrap_angle(target - yaw_);
        yaw_ = wrap_angle(yaw_ + diff * std::min(1.f, dt * 10.f));
    }

    WaterSample ws = water.query(pos_.x, pos_.z);
    double depth = ws ? ws.surface_y - pos_.y : 0.0;
    const JPH::Vec3 gravity(0, -9.81f, 0);
    auto& sys = physics_.system();
    auto bp = sys.GetDefaultBroadPhaseLayerFilter(layers::kMoving);
    auto ol = sys.GetDefaultLayerFilter(layers::kMoving);

    if (ws && depth > cfg_.swim_depth) {
        // Surface swimming: buoyancy holds the head above the surface, no gravity.
        float speed = in.sprint ? cfg_.swim_fast : cfg_.swim_speed;
        Vec3 h = dir * (speed * amount);
        float target_y = float(ws.surface_y) - (cfg_.height - 0.35f);
        float vy = clampf((target_y - float(pos_.y)) * 2.5f, -1.5f, 1.5f);
        Vec3 v = Vec3{vel_.x, 0, vel_.z};
        v = lerp(v, h, std::min(1.f, dt * 3.f));
        v.y = vy;
        if (state_ != MoveState::Swim) set_state(MoveState::Swim);
        if (amount > 0.3f && state_time_ > 0.3f && (in.jump || in.move_y > 0.5f)) {
            DVec3 surface_point{pos_.x, ws.surface_y, pos_.z};
            if (try_climb_out(water, surface_point, ws.surface_y)) return;
        }
        ch.SetLinearVelocity(JPH::Vec3(v.x, v.y, v.z));
        ch.Update(dt, JPH::Vec3::sZero(), bp, ol, {}, {}, physics_.temp_allocator());
        pos_ = from_j(ch.GetPosition());
        vel_ = v;
        grounded_ = false;
        air_time_ = 0;
        return;
    }

    ch.UpdateGroundVelocity();
    bool was_grounded = grounded_;
    grounded_ = ch.GetGroundState() == JPH::CharacterBase::EGroundState::OnGround;
    JPH::Vec3 cur = ch.GetLinearVelocity();
    float speed = (in.sprint ? cfg_.run_speed : cfg_.walk_speed) * amount;
    bool wading = ws && depth > cfg_.wade_depth;
    if (wading) speed *= 0.55f;
    Vec3 target = dir * speed;
    Vec3 h{cur.GetX(), 0, cur.GetZ()};
    float accel = (grounded_ ? cfg_.ground_accel : cfg_.air_accel) * std::max(1.f, speed);
    Vec3 delta = target - h;
    float dl = length(delta), step = accel * dt;
    h = dl > step ? h + delta * (step / dl) : target;
    float vy = cur.GetY();
    bool jumped = false;
    if (grounded_) {
        vy = ch.GetGroundVelocity().GetY();
        if (in.jump && !wading && ground_ready) {
            vy = cfg_.jump_speed;
            jumped = true;
        }
    } else if (ground_ready) {
        vy += gravity.GetY() * dt;
    } else {
        vy = std::max(vy, 0.f);  // never fall into an area whose collision has not streamed in
    }
    ch.SetLinearVelocity(JPH::Vec3(h.x, vy, h.z));
    JPH::CharacterVirtual::ExtendedUpdateSettings ups;
    ups.mStickToFloorStepDown = JPH::Vec3(0, -cfg_.stick_down, 0);
    ups.mWalkStairsStepUp = JPH::Vec3(0, cfg_.step_up, 0);
    ch.ExtendedUpdate(dt, ground_ready ? gravity : JPH::Vec3::sZero(), ups, bp, ol, {}, {}, physics_.temp_allocator());
    pos_ = from_j(ch.GetPosition());
    JPH::Vec3 nv = ch.GetLinearVelocity();
    vel_ = {nv.GetX(), nv.GetY(), nv.GetZ()};
    grounded_ = ch.GetGroundState() == JPH::CharacterBase::EGroundState::OnGround && !jumped;
    if (grounded_) {
        JPH::BodyID gb = ch.GetGroundBodyID();
        ground_user_ = gb.IsInvalid() ? 0 : sys.GetBodyInterface().GetUserData(gb);
    }

    // State machine.
    if (jumped) {
        set_state(MoveState::Jump);
        air_time_ = 0;
    } else if (!grounded_) {
        air_time_ += dt;
        if (state_ != MoveState::Jump || vel_.y < 0) {
            if (air_time_ > 0.12f && vel_.y < -0.5f) set_state(MoveState::Fall);
        }
    } else {
        bool landed = !was_grounded && air_time_ > 0.3f;
        air_time_ = 0;
        float hs = horizontal_speed();
        if (landed) set_state(MoveState::Land);
        else if (state_ == MoveState::Land && state_time_ < 0.22f) {}
        else if (wading) set_state(MoveState::Wade);
        else if (hs < 0.15f) set_state(MoveState::Idle);
        else if (hs < (cfg_.walk_speed + cfg_.run_speed) * 0.5f) set_state(MoveState::Walk);
        else set_state(MoveState::Run);
    }
}

}  // namespace bm
