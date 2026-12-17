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
    JPH::RefConst<JPH::Shape> shapes[3];
};

namespace {
Vec3 yaw_forward(float yaw) { return {-std::sin(yaw), 0, -std::cos(yaw)}; }
Vec3 yaw_right(float yaw) { return {std::cos(yaw), 0, -std::sin(yaw)}; }
JPH::RVec3 to_j(const DVec3& v) { return JPH::RVec3(v.x, v.y, v.z); }
// Moves `v` towards `target` over the ground: it turns no faster than `grip` allows at its speed, stops before it
// reverses, takes a sharp turn slower, and gains speed by a push that fades towards `top`.
Vec3 over_ground(Vec3 v, Vec3 target, float dt, float accel, float top, float brake, float ease, float grip) {
    const float vs = length(v), ts = length(target);
    Vec3 vd = vs > 1e-4f ? v * (1 / vs) : Vec3{}, td = ts > 1e-4f ? target * (1 / ts) : vd, nd = td;
    float want = ts;
    if (ts <= 1e-4f) nd = vd;
    else if (vs > .3f) {
        const float c = clampf(dot(vd, td), -1, 1);
        if (c < -.2f) nd = vd, want = 0;  // going back the way it came: plant the feet and stop first
        else {
            // Walking, a person turns within a step. Faster, the turn is held to what the feet can grip.
            const float most = (grip / std::max(vs, 1.f) + 6 * clampf(1 - vs / 2.5f, 0, 1)) * dt, angle = std::acos(c);
            if (angle > most) {
                const Vec3 side = normalize(td - vd * c);
                nd = normalize(vd * std::cos(most) + side * std::sin(most));
            }
            want = ts * (.55f + .45f * c);
        }
    }
    const float rate = want > vs ? accel * std::max(.15f, 1 - vs / top) : (ts <= 1e-4f || want == 0 ? brake : ease);
    const float next = want > vs ? std::min(want, vs + rate * dt) : std::max(want, vs - rate * dt);
    return nd * next;
}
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
    d_->shapes[0]=s->mShape;
    for (int i=1;i<=2;++i) {
        const float h=(i==1?1.27f:.68f)*.5f;
        d_->shapes[i]=JPH::RotatedTranslatedShapeSettings(JPH::Vec3(0,h,0),JPH::Quat::sIdentity(),
            new JPH::CapsuleShape(std::max(.01f,h-cfg_.radius),cfg_.radius)).Create().Get();
    }
    stance_=0;
    posture_=breach_=0;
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

float Character::pace_on_grade() const {
    // Tobler's hiking function, 6 exp(-3.5 |S + 0.05|) km/h, divided by its value on the level: about 0.7 of the level
    // speed up a 10% grade and down a 20% one, a little faster down a gentle one. Running slows on a grade much as
    // walking does (Minetti et al. 2002).
    return clampf(std::exp(-3.5f * (std::abs(grade_ + .05f) - .05f)), .3f, 1.1f);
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

    mounted_=in.mounted;
    if (in.noclip) {
        auto dir=yaw_forward(camera_yaw)*in.move_y+yaw_right(camera_yaw)*in.move_x;
        // Flight can bypass obstacles, but a future landing still needs a loaded tile.
        if (!ground_ready) { dir={}; ++frozen_ticks_; }
        dir.y=float(in.jump)-float(in.crouch);
        vel_=dir*(in.sprint?22.f:7.f);
        pos_=pos_+DVec3(vel_)*dt;
        ch.SetPosition(to_j(pos_));
        ch.SetLinearVelocity(JPH::Vec3::sZero());
        grounded_=false;
        set_state(MoveState::Idle);
        return;
    }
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
        // Running, a person faces the way they are going. Walking, they can turn on the spot to face the input.
        const bool carried = horizontal_speed() > cfg_.gait_change;
        float target = carried ? std::atan2(-vel_.x, -vel_.z) : std::atan2(-dir.x, -dir.z);
        float diff = wrap_angle(target - yaw_);
        yaw_ = wrap_angle(yaw_ + diff * std::min(1.f, dt * 10.f));
    }

    WaterSample ws = water.query(pos_.x, pos_.z);
    double depth = ws ? ws.surface_y - pos_.y : 0.0;
    const JPH::Vec3 gravity(0, -9.81f, 0);
    auto& sys = physics_.system();
    auto bp = sys.GetDefaultBroadPhaseLayerFilter(layers::kMoving);
    auto ol = sys.GetDefaultLayerFilter(layers::kMoving);

    breach_=std::max(0.f,breach_-dt);
    if (water.landscape) {
        int desired=depth>.28 || in.jump ? 0 : in.prone?2:in.crouch?1:0;
        if (desired!=stance_) {
            // Grow only when the ceiling clears the new capsule.
            if (ch.SetShape(d_->shapes[desired],.035f,bp,ol,{},{},physics_.temp_allocator())) stance_=desired;
            else if (!desired && stance_==2 && ch.SetShape(d_->shapes[1],.035f,bp,ol,{},{},physics_.temp_allocator())) stance_=1;
        }
        posture_+=std::clamp(float(stance_)-posture_,-dt*5,dt*5);
    }
    const bool floating=water.landscape && state_==MoveState::Swim &&
        ws.surface_y-ws.bottom_y>cfg_.swim_depth && depth>cfg_.swim_depth-.26f;
    if (ws && (depth > cfg_.swim_depth || floating) && breach_<=0) {
        // Hold crouch to dive in expedition water. Release for buoyant ascent.
        float speed = in.sprint ? cfg_.swim_fast : cfg_.swim_speed;
        Vec3 h = dir * (speed * amount);
        h+=ws.current*float(std::exp(-.32*std::max(0.,depth-1.45)));
        float target_y = float(ws.surface_y) - (cfg_.height - 0.35f);
        // Space has a continuous channel (also used by the handbrake when
        // driving) and a separate jump edge. Holding ascent cannot jump again.
        const bool ascend=water.landscape && in.handbrake;
        const bool dive=water.landscape && in.crouch && !in.jump && !ascend;
        if (dive) target_y=float(ws.bottom_y)+.15f;
        float vy = clampf((target_y - float(pos_.y)) * 2.5f, -1.5f, ascend?2.65f:1.5f);
        if (water.landscape && (dive || depth>cfg_.height))
            vy=vel_.y+clampf(vy-vel_.y,-dt*5.f,dt*(ascend?8.f:5.f));
        Vec3 v = Vec3{vel_.x, 0, vel_.z};
        v = lerp(v, h, std::min(1.f, dt * 3.f));
        v.y = vy;
        if (state_ != MoveState::Swim) set_state(MoveState::Swim);
        if (ground_ready && (water.landscape ? in.jump && depth<cfg_.height : amount > 0.3f && state_time_ > 0.3f && (in.jump || in.move_y > 0.5f))) {
            DVec3 surface_point{pos_.x, ws.surface_y, pos_.z};
            if (try_climb_out(water, surface_point, ws.surface_y)) return;
            if (water.landscape && !stance_) {
                v.y=3.3f;
                breach_=.43f;
                set_state(MoveState::Jump);
            }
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
    if (grounded_) {
        // The grade along the way it means to go, smoothed over the bumps of the ground.
        const JPH::Vec3 n = ch.GetGroundNormal();
        Vec3 way = amount > .05f ? dir : Vec3{vel_.x, 0, vel_.z};
        if (length(way) > 1e-3f && n.GetY() > .2f) {
            way = normalize(way);
            const float rise = -(n.GetX() * way.x + n.GetZ() * way.z) / n.GetY();
            grade_ += (clampf(rise, -1, 1) - grade_) * std::min(1.f, dt * 4);
        }
    }
    // A sprint needs breath. Spent, the runner drops to a jog until enough is back to try again.
    const bool dash = in.sprint && in.dash && !mounted_ && !blown_;
    const float sprint = cfg_.run_speed + (cfg_.sprint_speed - cfg_.run_speed) * clampf(wind_ / .25f, 0, 1);
    float speed = (mounted_ ? (in.sprint ? cfg_.ride_run : cfg_.ride_walk)
                            : (dash ? sprint : in.sprint ? cfg_.run_speed : cfg_.walk_speed)) * amount;
    if (stance_) speed=amount*(stance_==1?1.05f:.46f);
    speed *= pace_on_grade();
    bool wading = ws && depth > (water.landscape?.28f:cfg_.wade_depth);
    if (wading) speed *= 0.55f;
    Vec3 target = dir * speed;
    if (wading && grounded_ && !mounted_ && ground_ready)
        target+=ws.current*(.33f*clampf(float(depth-.28),0.f,1.f));
    Vec3 h{cur.GetX(), 0, cur.GetZ()};
    if (grounded_) {
        h = mounted_ ? over_ground(h, target, dt, cfg_.ride_accel, cfg_.ride_top, cfg_.ride_accel * 1.4f, cfg_.ride_accel, cfg_.grip * .6f)
                     : over_ground(h, target, dt, cfg_.accel, cfg_.accel_top, cfg_.brake, cfg_.ease, cfg_.grip);
    } else {
        float accel = cfg_.air_accel * std::max(1.f, speed);
        Vec3 delta = target - h;
        float dl = length(delta), step = accel * dt;
        h = dl > step ? h + delta * (step / dl) : target;
    }
    float vy = cur.GetY();
    bool jumped = false;
    if (grounded_) {
        vy = ch.GetGroundVelocity().GetY();
        if (in.jump && (!wading || water.landscape) && ground_ready && !stance_) {
            // Mantle a nearby ledge only when the lip, landing and overhead path clear.
            if (water.landscape && in.move_y>.4f) {
                const DVec3 forward(yaw_forward(camera_yaw));
                RayHit lip;
                auto probe=pos_+forward*.96;
                if (physics_.raycast(probe+DVec3{0,1.57,0},{0,-.98f,0},lip,false) &&
                    lip.normal.y>.74f && lip.point.y-pos_.y<=cfg_.climb_max) {
                    bool clear=true;
                    for (int i=0;i<=4;++i) {
                        auto foot=lerp(pos_,lip.point,i*.25);
                        foot.y=lip.point.y;
                        if (physics_.overlaps_capsule(foot+DVec3{0,.96,0},.60f,.29f)) clear=false;
                    }
                    if (clear) {
                        climb_from_=pos_;
                        climb_to_=lip.point;
                        grounded_=false;
                        set_state(MoveState::ClimbOut);
                        return;
                    }
                }
            }
            vy = wading?3.9f:cfg_.jump_speed;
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

    {
        const float hs = horizontal_speed();
        // A held sprint spends breath even as it fades toward a jog, so it runs out rather than settling just
        // above the jog for ever; so does going faster than a jog any other way (downhill, a shove).
        if (!mounted_ && ((dash && hs > cfg_.gait_change) || hs > cfg_.run_speed + .3f)) wind_ -= dt / cfg_.sprint_seconds;
        else wind_ += dt / (hs > cfg_.gait_change ? cfg_.wind_back_s * 3 : cfg_.wind_back_s);  // a jog gets it back slowly
        wind_ = clampf(wind_, 0, 1);
        if (wind_ <= 0) blown_ = true;
        else if (wind_ > .4f) blown_ = false;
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
        else if (hs < cfg_.gait_change) set_state(MoveState::Walk);
        else set_state(MoveState::Run);
    }
}

}  // namespace bm
