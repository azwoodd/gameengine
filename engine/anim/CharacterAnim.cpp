#include "CharacterAnim.hpp"

#include <ozz/animation/offline/animation_builder.h>
#include <ozz/animation/offline/raw_animation.h>
#include <ozz/animation/offline/raw_skeleton.h>
#include <ozz/animation/offline/skeleton_builder.h>
#include <ozz/animation/runtime/animation.h>
#include <ozz/animation/runtime/blending_job.h>
#include <ozz/animation/runtime/local_to_model_job.h>
#include <ozz/animation/runtime/sampling_job.h>
#include <ozz/animation/runtime/skeleton.h>
#include <ozz/base/maths/simd_math.h>
#include <ozz/base/maths/soa_transform.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <functional>
#include <map>

#include <nlohmann/json.hpp>

namespace bm {

namespace {

namespace oa = ozz::animation;
namespace om = ozz::math;

struct JointSpec {
    const char* name;
    int parent;
    Vec3 rest;
};
// Original 16-joint humanoid; character space: feet at origin, facing -Z, Y up, ~1.8 m tall.
const JointSpec kJoints[] = {
    {"pelvis", -1, {0, 0.98f, 0}},   {"spine", 0, {0, 0.12f, 0}},       {"chest", 1, {0, 0.24f, 0}},
    {"neck", 2, {0, 0.22f, 0}},      {"head", 3, {0, 0.08f, 0}},        {"l_shoulder", 2, {-0.2f, 0.17f, 0}},
    {"l_elbow", 5, {0, -0.29f, 0}},  {"l_hand", 6, {0, -0.26f, 0}},     {"r_shoulder", 2, {0.2f, 0.17f, 0}},
    {"r_elbow", 8, {0, -0.29f, 0}},  {"r_hand", 9, {0, -0.26f, 0}},     {"l_hip", 0, {-0.1f, -0.06f, 0}},
    {"l_knee", 11, {0, -0.44f, 0}},  {"l_foot", 12, {0, -0.42f, 0}},    {"r_hip", 0, {0.1f, -0.06f, 0}},
    {"r_knee", 14, {0, -0.44f, 0}},
};
constexpr int kJointCount = int(sizeof(kJoints) / sizeof(kJoints[0]));
// r_foot is appended separately to keep the table readable.
const JointSpec kRightFoot = {"r_foot", 15, {0, -0.42f, 0}};

enum Clip { Idle, Walk, Run, Jump, Fall, Land, Swim, Seated, ClipCount, MotionIdle=ClipCount, MotionWalk, MotionRun, SlotCount };
const char* kClipNames[] = {"idle", "walk", "run", "jump", "fall", "land", "swim", "seated", "motion_idle", "motion_walk", "motion_run"};
const float kDurations[] = {2.4f, .94f, .62f, .6f, .8f, .35f, 1.36f, 1.0f};

struct Pose {
    // Euler angles (radians) per joint, applied as Z * Y * X, plus a pelvis offset.
    std::array<Vec3, 17> rot{};
    Vec3 pelvis_offset{};
};
using PoseFn = std::function<Pose(float t)>;  // t in [0, 1)

constexpr float D = kPi / 180.f;
enum J { Pelvis, Spine, Chest, Neck, Head, LSh, LEl, LHand, RSh, REl, RHand, LHip, LKnee, LFoot, RHip, RKnee, RFoot };

Pose idle(float t) {
    Pose p;
    float b = std::sin(t * 2 * kPi);
    p.rot[Chest].x = 2 * D * b;
    p.rot[Head].x = -1.5f * D * b;
    p.rot[LSh].z = -6 * D;
    p.rot[RSh].z = 6 * D;
    p.rot[LEl].x = 8 * D;
    p.rot[REl].x = 8 * D;
    p.pelvis_offset.y = 0.005f * b;
    return p;
}
Pose gait(float t, float hip, float knee, float arm, float lean, float bob) {
    Pose p;
    float s = std::sin(t * 2 * kPi), c = std::cos(t * 2 * kPi);
    p.rot[LHip].x = hip * D * s;
    p.rot[RHip].x = -hip * D * s;
    // Fold the trailing leg on recovery, extend before touchdown.
    const float run = clampf((hip-24)/18,0,1);
    for (int side : {-1,1}) {
        float lift = std::max(0.f, -side*(.94f*c-.34f*s));
        float drive = side*s;
        p.rot[side<0?LKnee:RKnee].x = -(5 + knee*lift*lift)*D;
        p.rot[side<0?LFoot:RFoot].x = (.32f*hip*drive + 12*lift)*D;
        p.rot[side<0?LSh:RSh] = {(arm*drive - 22*run)*D,0,side*(6+3*run)*D};
        p.rot[side<0?LEl:REl].x = (20+run*53+(6+run*9)*drive)*D;
    }
    p.rot[Spine].x = -lean*D;
    p.rot[Pelvis].y = 5*D*s;
    p.rot[Chest].y = -(11+5*run)*D*s;
    p.rot[Chest].z = (2+run)*D*c;
    p.rot[Neck] = {.7f*lean*D, (5+4*run)*D*s, -2*D*c};
    p.pelvis_offset = {.022f*s, bob*(s*s-1),0};
    return p;
}
Pose jump(float) {
    Pose p;
    p.rot[LHip].x = 35 * D; p.rot[RHip].x = 15 * D;
    p.rot[LKnee].x = -70 * D; p.rot[RKnee].x = -40 * D;
    p.rot[LSh].x = -30 * D; p.rot[RSh].x = -30 * D;
    p.rot[LSh].z = -35 * D; p.rot[RSh].z = 35 * D;
    p.rot[LEl].x = 30 * D; p.rot[REl].x = 30 * D;
    return p;
}
Pose fall(float t) {
    Pose p;
    float s = std::sin(t * 2 * kPi);
    p.rot[LHip].x = (20 + 8 * s) * D; p.rot[RHip].x = (10 - 8 * s) * D;
    p.rot[LKnee].x = -35 * D; p.rot[RKnee].x = -25 * D;
    p.rot[LSh].z = (-70 + 10 * s) * D; p.rot[RSh].z = (70 - 10 * s) * D;
    p.rot[LEl].x = 20 * D; p.rot[REl].x = 20 * D;
    return p;
}
Pose land(float t) {
    Pose p;
    float k = std::sin(std::min(t, 1.f) * kPi);
    p.rot[LHip].x = 40 * D * k; p.rot[RHip].x = 40 * D * k;
    p.rot[LKnee].x = -75 * D * k; p.rot[RKnee].x = -75 * D * k;
    p.rot[LFoot].x = 35 * D * k; p.rot[RFoot].x = 35 * D * k;
    p.rot[Spine].x = 12 * D * k;
    p.pelvis_offset.y = -0.22f * k;
    p.rot[LSh].z = -20 * D * k; p.rot[RSh].z = 20 * D * k;
    return p;
}
Pose swim(float t) {
    Pose p;
    const float a=t*2*kPi;
    p.rot[Pelvis].x=-76*D;
    p.rot[Chest].y=17*D*std::sin(a);
    p.rot[Neck]={44*D,-12*D*std::sin(a),0};
    p.rot[Head].x=18*D;
    // Alternate reach and pull with a six-beat flutter kick.
    for (int side : {-1,1}) {
        const float reach=side*std::cos(a), pull=side*std::sin(a);
        const float recover=std::max(0.f,-pull);
        p.rot[side<0?LSh:RSh]={(95+76*reach+44*recover)*D,
            side*(10+35*recover)*D,-side*(10+54*recover)*D};
        p.rot[side<0?LEl:REl].x=(7+34*std::max(0.f,pull)+47*recover)*D;
        p.rot[side<0?LHip:RHip].x=side*12*D*std::sin(3*a);
        p.rot[side<0?LKnee:RKnee].x=-(13+11*side*std::cos(3*a))*D;
        p.rot[side<0?LFoot:RFoot].x=-28*D;
    }
    p.pelvis_offset = {0,-.35f+.019f*std::cos(2*a),0};
    return p;
}
Pose seated(float) {
    // Driving posture: thighs forward, shins angled forward to the pedals, slight recline, hands forward
    // at wheel height. The pelvis drops to CharacterAnimator::kSeatedPelvisHeight above the origin.
    Pose p;
    p.rot[Spine].x = 8 * D;  // recline (positive X tilts the torso back, +Z)
    p.rot[LHip].x = 95 * D; p.rot[RHip].x = 95 * D;   // thighs rising slightly towards the knees
    p.rot[LKnee].x = -35 * D; p.rot[RKnee].x = -35 * D; // shins 60 deg forward of vertical (to the pedals)
    p.rot[LFoot].x = -10 * D; p.rot[RFoot].x = -10 * D;
    p.rot[LSh].x = 55 * D; p.rot[RSh].x = 55 * D;
    p.rot[LSh].z = -8 * D; p.rot[RSh].z = 8 * D;
    p.rot[LEl].x = 35 * D; p.rot[REl].x = 35 * D;
    p.pelvis_offset.y = -0.42f;
    return p;
}

om::Quaternion euler(const Vec3& e) {
    auto qx = om::Quaternion::FromAxisAngle(om::Float3(1, 0, 0), e.x);
    auto qy = om::Quaternion::FromAxisAngle(om::Float3(0, 1, 0), e.y);
    auto qz = om::Quaternion::FromAxisAngle(om::Float3(0, 0, 1), e.z);
    return qz * qy * qx;
}

ozz::unique_ptr<oa::Animation> procedural_clip(int c,const PoseFn& sample,
        const std::vector<JointSpec>& joints,const std::vector<int>& remap) {
    const int n=int(joints.size());
    oa::offline::RawAnimation anim;
    anim.duration = kDurations[c];
    anim.name = kClipNames[c];
    anim.tracks.resize(remap.size());
    const int keys = 25;
    for (int k = 0; k <= keys; ++k) {
        float t = float(k) / keys;
        Pose p = sample(c == Land || c == Jump ? t : std::fmod(t, 1.f));
        for (int i = 0; i < n; ++i) {
            int oz = remap[size_t(i)];
            auto& track = anim.tracks[size_t(oz)];
            track.rotations.push_back({t * anim.duration, euler(p.rot[size_t(i)])});
            Vec3 tr = joints[i].rest;
            if (i == Pelvis) tr += p.pelvis_offset;
            if (k == 0 || i == Pelvis) track.translations.push_back({t * anim.duration, om::Float3(tr.x, tr.y, tr.z)});
        }
    }
    for (auto& track : anim.tracks) track.scales.push_back({0.f, om::Float3::one()});
    require(anim.Validate(), "animation: invalid raw clip");
    auto built = oa::offline::AnimationBuilder()(anim);
    require(built != nullptr, "animation: clip build failed");
    return built;
}

// Shorten the split at toe-off and bring the heel under the hips on
// recovery. The supporting leg stays soft, the airborne knee rises.
Pose field_run(float t) {
    // More drive than the first cut (Aaron, 15 December: "a little more power in his legs"): a longer hip swing, a
    // higher heel on recovery, a stronger arm and a little more lean.
    Pose p=gait(t,44,104,46,15,.056f);
    const float s=std::sin(2*kPi*t), c=std::cos(2*kPi*t);
    for (int side : {-1,1}) {
        float forward=-side*s;
        float swing=std::max(0.f,-side*c);
        float trailing=std::max(0.f,-forward);
        int h=side<0 ? LHip : RHip;
        p.rot[h].x+=(swing*18.f+trailing*7.f)*D;
        p.rot[h+1].x-=(6.f+9.f*forward*forward)*D;
        p.rot[h+2].x+=(9.f-19.f*trailing)*D;
        p.rot[side<0?LEl:REl].x+=(9.f+5.f*side*s)*D;
    }
    p.pelvis_offset.y=-.04f-.028f*s*s;
    return p;
}
}  // namespace

struct CharacterAnimator::Impl {
    ozz::unique_ptr<oa::Skeleton> skeleton;
    std::vector<ozz::unique_ptr<oa::Animation>> clips;
    std::vector<std::unique_ptr<oa::SamplingJob::Context>> contexts;
    std::vector<std::vector<om::SoaTransform>> locals;
    std::vector<om::SoaTransform> blended;
    std::vector<om::Float4x4> models;
    std::vector<int> remap;  // our joint index -> ozz joint index
    float weights[SlotCount] = {1, 0, 0, 0, 0, 0, 0, 0};
    float targets[SlotCount] = {1, 0, 0, 0, 0, 0, 0, 0};
    float clip_time[SlotCount] = {};
    float land_time = 0, jump_time = 0;
    bool expedition = false;
    float stridePhase = 0;
    float duration[SlotCount] = {};
    float clip_speed[SlotCount] = {};   // authored walk/run: root speed of the clip (gait sync)
    bool present[ClipCount] = {true, true, true, true, true, true, true, true};
    std::vector<std::string> joint_names;
};

CharacterAnimator::CharacterAnimator() : d_(std::make_unique<Impl>()) {
    std::vector<JointSpec> joints(std::begin(kJoints), std::end(kJoints));
    joints.push_back(kRightFoot);
    const int n = int(joints.size());
    // Raw skeleton (hierarchy) from the table.
    oa::offline::RawSkeleton raw;
    std::vector<oa::offline::RawSkeleton::Joint*> nodes(n, nullptr);
    std::function<void(oa::offline::RawSkeleton::Joint::Children&, int)> build = [&](oa::offline::RawSkeleton::Joint::Children& out, int parent) {
        int count = 0;
        for (int i = 0; i < n; ++i) count += joints[i].parent == parent;
        out.resize(size_t(count));
        int k = 0;
        for (int i = 0; i < n; ++i) {
            if (joints[i].parent != parent) continue;
            auto& j = out[size_t(k++)];
            j.name = joints[i].name;
            j.transform.translation = om::Float3(joints[i].rest.x, joints[i].rest.y, joints[i].rest.z);
            j.transform.rotation = om::Quaternion::identity();
            j.transform.scale = om::Float3::one();
            build(j.children, i);
        }
    };
    build(raw.roots, -1);
    require(raw.Validate(), "animation: invalid raw skeleton");
    d_->skeleton = oa::offline::SkeletonBuilder()(raw);
    require(d_->skeleton != nullptr, "animation: skeleton build failed");
    const int nj = d_->skeleton->num_joints();
    d_->remap.assign(size_t(n), -1);
    auto names = d_->skeleton->joint_names();
    for (int i = 0; i < n; ++i)
        for (int k = 0; k < nj; ++k)
            if (std::string(names[size_t(k)]) == joints[i].name) d_->remap[size_t(i)] = k;

    std::copy_n(kDurations,ClipCount,d_->duration);
    PoseFn fns[ClipCount] = {idle,
                             [](float t) { return gait(t, 24, 35, 18, 2, 0.03f); },
                             [](float t) { return gait(t, 44, 89, 43, 15, .066f); },
                             jump, fall, land, swim, seated};
    for (int c = 0; c < ClipCount; ++c) {
        d_->clips.push_back(procedural_clip(c,fns[c],joints,d_->remap));
        d_->contexts.push_back(std::make_unique<oa::SamplingJob::Context>(nj));
        d_->locals.emplace_back(size_t(d_->skeleton->num_soa_joints()));
    }
    d_->blended.resize(size_t(d_->skeleton->num_soa_joints()));
    d_->models.resize(size_t(nj));
    models_.resize(size_t(n));

    // Box body parts (centre offsets in joint space; limbs hang along -Y of their joint).
    parts_ = {
        {Pelvis, {0, 0.02f, 0}, {0.17f, 0.1f, 0.11f}, 2},  {Spine, {0, 0.12f, 0}, {0.16f, 0.12f, 0.1f}, 1},
        {Chest, {0, 0.1f, 0}, {0.2f, 0.14f, 0.12f}, 1},    {Neck, {0, 0.04f, 0}, {0.05f, 0.05f, 0.05f}, 0},
        {Head, {0, 0.12f, -0.01f}, {0.1f, 0.12f, 0.11f}, 0}, {Head, {0, 0.21f, 0.02f}, {0.105f, 0.04f, 0.11f}, 4},
        {LSh, {0, -0.14f, 0}, {0.06f, 0.15f, 0.06f}, 1},  {LEl, {0, -0.13f, 0}, {0.05f, 0.13f, 0.05f}, 0},
        {LHand, {0, -0.05f, 0}, {0.04f, 0.06f, 0.03f}, 0}, {RSh, {0, -0.14f, 0}, {0.06f, 0.15f, 0.06f}, 1},
        {REl, {0, -0.13f, 0}, {0.05f, 0.13f, 0.05f}, 0},  {RHand, {0, -0.05f, 0}, {0.04f, 0.06f, 0.03f}, 0},
        {LHip, {0, -0.22f, 0}, {0.075f, 0.22f, 0.08f}, 2}, {LKnee, {0, -0.21f, 0}, {0.06f, 0.21f, 0.065f}, 2},
        {LFoot, {0, -0.03f, -0.06f}, {0.05f, 0.04f, 0.12f}, 3}, {RHip, {0, -0.22f, 0}, {0.075f, 0.22f, 0.08f}, 2},
        {RKnee, {0, -0.21f, 0}, {0.06f, 0.21f, 0.065f}, 2}, {RFoot, {0, -0.03f, -0.06f}, {0.05f, 0.04f, 0.12f}, 3},
    };
    update(0, MoveState::Idle, 0, 0, 1.8f, 5.4f);
}

CharacterAnimator::~CharacterAnimator() = default;
void CharacterAnimator::use_expedition_gaits() {
    if (authored_ || d_->expedition) return;
    std::vector<JointSpec> joints(std::begin(kJoints),std::end(kJoints));
    joints.push_back(kRightFoot);
    d_->clips[Run]=procedural_clip(Run,field_run,joints,d_->remap);
    d_->contexts[Run]=std::make_unique<oa::SamplingJob::Context>(int(joints.size()));
    d_->expedition=true;
}
int CharacterAnimator::joint_count() const { return int(models_.size()); }

void CharacterAnimator::update(float dt, MoveState state, float speed, float vspeed, float walk_speed, float run_speed) {
    auto& d = *d_;
    std::fill(std::begin(d.targets), std::end(d.targets), 0.f);
    float run_blend = clampf((speed - walk_speed) / std::max(0.1f, run_speed - walk_speed), 0, 1);
    float move_blend = clampf(speed / std::max(0.1f, walk_speed * 0.6f), 0, 1);
    const bool field=d.expedition && !authored_ &&
        (state==MoveState::Idle || state==MoveState::Walk || state==MoveState::Run);
    // Only the pose is interpolated here. The controller owns speed and momentum.
    const float jog=clampf((speed-1.4f)/1.7f,0,1);
    const float sprint=clampf((speed-3.1f)/2.9f,0,1);
    // The walk keeps the touch of run it had at 2 m/s. Above it the body goes over to the run pose fully by 3.4 m/s,
    // so the jog is no longer a third walk pose.
    if (field) run_blend=std::max(.59f*jog+.41f*sprint,clampf((speed-2.f)/1.4f,0,1));
    switch (state) {
        case MoveState::Idle: case MoveState::Walk: case MoveState::Run: case MoveState::Wade:
            d.targets[Idle] = 1 - move_blend;
            d.targets[Walk] = move_blend * (1 - run_blend);
            d.targets[Run] = move_blend * run_blend;
            break;
        case MoveState::Jump: case MoveState::ClimbOut: d.targets[Jump] = 1; break;
        case MoveState::Fall: d.targets[Fall] = 1; break;
        case MoveState::Land: d.targets[Land] = 1; break;
        case MoveState::Swim: d.targets[Swim] = 1; break;
        case MoveState::Seated: d.targets[Seated] = 1; break;
    }
    const int slots=int(d.clips.size());
    const bool motion=slots==SlotCount;
    const bool ground=motion && (state==MoveState::Idle || state==MoveState::Walk || state==MoveState::Run);
    if (ground && field) {
        // Package 181 contains a slow, turning run. Fade to procedural before
        // jogging, including when Shift is pressed mid-step.
        d.targets[MotionIdle]=d.targets[Idle];
        d.targets[Idle]=0;
        d.targets[MotionWalk]=d.targets[Walk]*(1-clampf((speed-1.45f)/.95f,0,1));
        d.targets[Walk]-=d.targets[MotionWalk];
    } else if (ground) {
        for (int c : {Idle,Walk,Run}) {
            d.targets[c+ClipCount]=d.targets[c];
            d.targets[c]=0;
        }
    }
    // States without an authored clip use idle.
    for (int c = 0; c < ClipCount; ++c)
        if (!d.present[c] && d.targets[c] > 0) {
            d.targets[Idle] += d.targets[c];
            d.targets[c] = 0;
        }
    float fade = dt > 0 ? std::min(1.f, dt / 0.15f) : 1.f;
    for (int c = 0; c < slots; ++c) d.weights[c] += (d.targets[c] - d.weights[c]) * fade;

    // Phase-synchronised locomotion: walk and run share one normalised gait phase.
    int walk=ground ? MotionWalk : Walk, run=ground ? MotionRun : Run;
    float cycle = d.duration[walk] + (d.duration[run] - d.duration[walk]) * run_blend;
    float rate = state == MoveState::Wade ? 0.6f : 1.f;
    // Gait sync: an authored clip records its own root speed, so playback = character speed / clip speed and
    // the feet do not slide; procedural clips use the configured walk/run speeds.
    float clip_v = d.clip_speed[walk] + (d.clip_speed[run] - d.clip_speed[walk]) * run_blend;
    float ref_v = clip_v > 0.1f ? clip_v : walk_speed + (run_speed - walk_speed) * run_blend;
    if (field) {
        // A cycle contains two steps. Use distance at low speed, then let
        // stride length increase as the walker breaks into a jog and sprint.
        float cadence=112.f*clampf(speed/1.4f,0,1)+48.f*jog+36.f*sprint;
        if (motion) {
            // The longer ACCAD walk in 181 has two full strides. A one-stride
            // package has one. Align left foot forward with phase .25 below.
            float strides=d.duration[MotionWalk]>1.85f ? 2.f : 1.f;
            float recorded=120.f*strides*speed/(d.duration[MotionWalk]*d.clip_speed[MotionWalk]);
            cadence+=(recorded-cadence)*clampf((2.4f-speed)/.95f,0,1);
            d.stridePhase=std::fmod(d.stridePhase+dt*cadence/120.f,strides);
            d.clip_time[MotionWalk]=std::fmod(d.stridePhase+strides-.25f,strides)/strides;
            phase_=std::fmod(d.stridePhase,1.f);
        } else phase_=std::fmod(phase_+dt*cadence/120.f,1.f);
    } else {
        phase_ = std::fmod(phase_ + dt * rate * std::max(0.35f, speed / std::max(0.1f, ref_v)) / cycle, 1.f);
    }
    if (motion) d.clip_time[MotionIdle]=std::fmod(d.clip_time[MotionIdle]+dt/d.duration[MotionIdle],1.f);
    for (int c : {Idle, Fall, Swim, Seated}) d.clip_time[c] = std::fmod(d.clip_time[c] + dt / d.duration[c], 1.f);
    d.land_time = state == MoveState::Land ? std::min(1.f, d.land_time + dt / d.duration[Land]) : 0.f;
    d.jump_time = state == MoveState::Jump ? std::min(1.f, d.jump_time + dt / d.duration[Jump]) : 0.f;
    (void)vspeed;

    std::vector<oa::BlendingJob::Layer> layers;
    for (int c = 0; c < slots; ++c) {
        if (d.weights[c] < 0.01f) continue;
        oa::SamplingJob job;
        job.animation = d.clips[size_t(c)].get();
        job.context = d.contexts[size_t(c)].get();
        job.ratio = c == Walk || c == Run || c==MotionWalk || c==MotionRun ? phase_ : c == Land ? d.land_time : c == Jump ? d.jump_time : d.clip_time[c];
        if (c==MotionWalk && d.expedition) job.ratio=d.clip_time[MotionWalk];
        job.output = ozz::make_span(d.locals[size_t(c)]);
        if (!job.Run()) continue;
        oa::BlendingJob::Layer layer;
        layer.weight = d.weights[c];
        layer.transform = ozz::make_span(d.locals[size_t(c)]);
        layers.push_back(layer);
    }
    oa::BlendingJob blend;
    blend.layers = ozz::make_span(layers);
    blend.rest_pose = d.skeleton->joint_rest_poses();
    blend.output = ozz::make_span(d.blended);
    blend.Run();
    oa::LocalToModelJob ltm;
    ltm.skeleton = d.skeleton.get();
    ltm.input = ozz::make_span(d.blended);
    ltm.output = ozz::make_span(d.models);
    ltm.Run();
    for (size_t i = 0; i < models_.size(); ++i) {
        const auto& m = d.models[size_t(d.remap[i])];
        for (int c = 0; c < 4; ++c) om::StorePtrU(m.cols[c], models_[i].m[c]);
    }
}

// ---- authored characters (docs/v1.2/HUMANOID_STANDARD.md) ---------------------------------------------------
namespace {
std::string read_limited(const std::filesystem::path& p, std::size_t limit) {
    std::error_code ec;
    auto size = std::filesystem::file_size(p, ec);
    require(!ec, "character: cannot read " + p.string());
    require(size <= limit, "character: " + p.filename().string() + " is too large");
    return read_text(p, limit);
}
Vec3 vec3(const nlohmann::json& a, std::size_t at = 0) {
    require(a.is_array() && a.size() >= at + 3, "character: expected 3 numbers");
    Vec3 v{a[at].get<float>(), a[at + 1].get<float>(), a[at + 2].get<float>()};
    require(std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z), "character: non-finite value");
    return v;
}
om::Quaternion quat(const nlohmann::json& a, std::size_t at = 0) {
    require(a.is_array() && a.size() >= at + 4, "character: expected a quaternion");
    om::Quaternion q(a[at].get<float>(), a[at + 1].get<float>(), a[at + 2].get<float>(), a[at + 3].get<float>());
    float n = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
    require(std::isfinite(n) && n > 0.5f && n < 1.5f, "character: invalid rotation");
    return om::Quaternion(q.x / n, q.y / n, q.z / n, q.w / n);
}
// Thickness of the generated box segment for a standard bone (procedural stand-in until skinned meshes).
float bone_thickness(const std::string& n) {
    if (n.rfind("spine", 0) == 0 || n == "pelvis") return 0.15f;
    if (n.rfind("thigh", 0) == 0) return 0.075f;
    if (n.rfind("calf", 0) == 0) return 0.06f;
    if (n.rfind("upperarm", 0) == 0) return 0.055f;
    if (n.rfind("lowerarm", 0) == 0) return 0.045f;
    if (n.rfind("neck", 0) == 0) return 0.05f;
    if (n.rfind("foot", 0) == 0) return 0.05f;
    return 0.035f;
}
int bone_material(const std::string& n) {
    if (n == "head" || n.rfind("hand", 0) == 0 || n.rfind("neck", 0) == 0 || n.rfind("lowerarm", 0) == 0) return 0;
    if (n.rfind("spine", 0) == 0 || n.rfind("upperarm", 0) == 0 || n.rfind("clavicle", 0) == 0) return 1;
    if (n.rfind("foot", 0) == 0 || n.rfind("ball", 0) == 0) return 3;
    return 2;
}
}  // namespace

namespace {
Quat arc(Vec3 a, Vec3 b);

// Keep model-space rotation deltas through the skipped spine/clavicle joints, then
// recover locals against the game parents. The game binds arms straight down.
oa::offline::RawAnimation adapt_gait(const oa::offline::RawAnimation& src, const std::vector<int>& game,
                                    const std::map<std::string,int>& names, const oa::Skeleton& skeleton,
                                    const std::vector<om::Transform>& rest, const std::vector<int>& remap,
                                    int state, size_t frames) {
    constexpr const char* links[] = {"pelvis","spine_02","spine_03","neck_01","head",
        "upperarm_l","lowerarm_l","hand_l","upperarm_r","lowerarm_r","hand_r",
        "thigh_l","calf_l","foot_l","thigh_r","calf_r","foot_r"};
    require(names.size()==23 && frames>=3, "motion: expected 23 joints and a sampled clip");
    auto vector3=[](om::Float3 v) { return Vec3{v.x,v.y,v.z}; };
    auto rotation=[](om::Quaternion q) { return Quat{q.x,q.y,q.z,q.w}; };
    auto joint=[](int i)->const JointSpec& { return i==RFoot ? kRightFoot : kJoints[i]; };
    const auto parents=skeleton.joint_parents();
    std::array<Quat,23> bind{}, pose{};
    std::array<Vec3,23> offset{}, pos{};
    std::array<int,17> map{};
    std::array<Quat,17> align{};
    for (size_t i=0; i<rest.size(); ++i) {
        int j=remap[i], p=parents[j];
        const Quat parent=p<0 ? Quat{} : bind[p];
        bind[j]=parent*rotation(rest[i].rotation);
        offset[j]=parent.rotate(vector3(rest[i].translation));
    }
    for (int i=Pelvis;i<=RFoot;++i) {
        map[i]=names.at(links[i]);
        require(src.tracks[map[i]].rotations.size()==frames, "motion: missing joint track");
    }
    for (int i : {LSh,LEl,RSh,REl,LHip,LKnee,RHip,RKnee})
        align[i]=arc(joint(i+1).rest,offset[map[i+1]]);
    align[LHand]=align[LEl];
    align[RHand]=align[REl];

    struct Key { Vec3 centre; std::array<Quat,17> local; };
    std::vector<Key> keys(frames);
    Vec3 mean{};
    for (size_t f=0; f<frames; ++f) {
        for (int j=0;j<23;++j) {
            int p=parents[j];
            const auto& track=src.tracks[j];
            const Quat parent=p<0 ? Quat{} : pose[p];
            pose[j]=(parent*rotation(track.rotations.at(track.rotations.size()==1 ? 0 : f).value)).normalized();
            pos[j]=(p<0 ? Vec3{} : pos[p])+parent.rotate(vector3(track.translations.at(track.translations.size()==1 ? 0 : f).value));
        }
        auto& key=keys[f];
        key.centre=pos[map[Pelvis]];
        mean+=key.centre;
        std::array<Quat,17> world{};
        for (int i=Pelvis;i<=RFoot;++i) {
            int j=map[i], p=joint(i).parent;
            world[i]=(pose[j]*bind[j].conjugate()*align[i]).normalized();
            key.local[i]=p<0 ? world[i] : world[p].conjugate()*world[i];
        }
    }
    mean=mean/float(frames);
    // Close a small endpoint discrepancy over the margins, without freezing
    // the stride at the seam. The non-looping stand plays forward and back.
    if (state!=Idle) {
        const Key first=keys.front(), last=keys.back();
        for (size_t f=0;f<frames;++f) {
            float u=float(f)/float(frames-1);
            float w=std::max(0.f,1.f-std::min(u,1-u)*8.f);
            float amount=.5f*w*w*(3-2*w);
            auto& key=keys[f];
            const Key& a=u<.5f ? first : last;
            const Key& b=u<.5f ? last : first;
            key.centre+=(b.centre-a.centre)*amount;
            for (int i=0;i<17;++i)
                key.local[i]=(slerp(Quat{},b.local[i]*a.local[i].conjugate(),amount)*key.local[i]).normalized();
        }
    }

    oa::offline::RawAnimation out;
    out.name=src.name;
    out.duration=src.duration*(state==Idle ? 2.f : 1.f);
    out.tracks.resize(17);
    const size_t end=(frames-1)*(state==Idle ? 2 : 1);
    for (size_t f=0;f<=end;++f) {
        const Key& key=keys[f<frames ? f : end-f];
        Vec3 centre=key.centre-Vec3{mean.x,0,mean.z};
        require(length(centre-joint(Pelvis).rest)<.5f,"motion: expected in-place locomotion");
        std::array<Quat,17> world{};
        std::array<Vec3,17> at{};
        for (int i=0;i<17;++i) {
            int p=joint(i).parent;
            world[i]=p<0 ? key.local[i] : world[p]*key.local[i];
            at[i]=p<0 ? centre : at[p]+world[p].rotate(joint(i).rest);
        }
        // Preserve airborne frames. Only lift a sole penetrating the flat
        // reference floor. Terrain correction still belongs to apply_foot_ik.
        float low=0;
        for (int foot : {LFoot,RFoot})
            for (float z : {-.14f,.04f})
                low=std::min(low,at[foot].y+world[foot].rotate({0,-.06f,z}).y);
        centre.y-=low;
        float time=out.duration*(float(f)/float(end));
        for (int i=0;i<17;++i) {
            auto& track=out.tracks[game[i]];
            const Quat q=key.local[i];
            track.rotations.push_back({time,om::Quaternion(q.x,q.y,q.z,q.w)});
            Vec3 v=i==Pelvis ? centre : joint(i).rest;
            if (!f || i==Pelvis) track.translations.push_back({time,om::Float3(v.x,v.y,v.z)});
            if (!f) track.scales.push_back({0,om::Float3::one()});
        }
    }
    return out;
}
}  // namespace

bool CharacterAnimator::load_package(const std::string& dir, std::string& error) {
    return read_package(dir,error,false);
}

bool CharacterAnimator::load_locomotion(const std::string& dir, std::string& error) {
    return read_package(dir,error,true);
}

bool CharacterAnimator::read_package(const std::string& dir_text, std::string& error, bool gait_only) {
    namespace fs = std::filesystem;
    using nlohmann::json;
    try {
        fs::path dir(dir_text);
        json doc = json::parse(read_limited(dir / "character.json", 4u << 20));
        require(doc.value("version", 0) == 1, "character: version must be 1");
        const json& sk = doc.at("skeleton");
        require(sk.value("skeleton", std::string()) == "bobbin_humanoid_v1", "character: not a bobbin_humanoid_v1 skeleton");
        const json& joints = sk.at("joints");
        require(joints.is_array() && joints.size() >= 2 && joints.size() <= 256, "character: 2..256 joints");
        const int n = int(joints.size());
        require(!gait_only || (!authored_ && n==23), "motion: expected standard source and game rig");
        std::vector<std::string> names(static_cast<std::size_t>(n));
        std::vector<int> parent(static_cast<std::size_t>(n));
        std::vector<ozz::math::Transform> rest(static_cast<std::size_t>(n));
        for (int i = 0; i < n; ++i) {
            const json& j = joints[size_t(i)];
            names[size_t(i)] = j.at("name").get<std::string>();
            parent[size_t(i)] = j.at("parent").get<int>();
            require(parent[size_t(i)] < i && parent[size_t(i)] >= -1, "character: joints must list parents first");
            require(i == 0 || parent[size_t(i)] >= 0, "character: one root joint");
            Vec3 t = vec3(j.at("t")), sc = vec3(j.at("s"));
            rest[size_t(i)].translation = om::Float3(t.x, t.y, t.z);
            rest[size_t(i)].rotation = quat(j.at("r"));
            rest[size_t(i)].scale = om::Float3(sc.x, sc.y, sc.z);
        }
        oa::offline::RawSkeleton raw;
        std::function<void(oa::offline::RawSkeleton::Joint::Children&, int)> build = [&](oa::offline::RawSkeleton::Joint::Children& out, int p) {
            for (int i = 0; i < n; ++i) {
                if (parent[size_t(i)] != p) continue;
                out.emplace_back();
                auto& jj = out.back();
                jj.name = names[size_t(i)];
                jj.transform = rest[size_t(i)];
                build(jj.children, i);
            }
        };
        build(raw.roots, -1);
        require(raw.Validate(), "character: invalid skeleton");
        auto skeleton = oa::offline::SkeletonBuilder()(raw);
        require(skeleton != nullptr, "character: skeleton build failed");
        const int nj = skeleton->num_joints();
        std::map<std::string, int> ozz_index;
        for (int k = 0; k < nj; ++k) ozz_index[skeleton->joint_names()[size_t(k)]] = k;
        std::vector<int> remap(static_cast<std::size_t>(n));
        for (int i = 0; i < n; ++i) remap[size_t(i)] = ozz_index.at(names[size_t(i)]);

        static const std::map<std::string, int> kState = {{"idle", Idle}, {"walk", Walk}, {"run", Run}, {"jump", Jump},
                                                          {"fall", Fall}, {"land", Land}, {"swim", Swim}, {"seated", Seated}};
        std::vector<ozz::unique_ptr<oa::Animation>> clips(ClipCount);
        float duration[ClipCount] = {}, speed[ClipCount] = {};
        bool present[ClipCount] = {};
        for (const auto& c : doc.at("clips")) {
            auto st = kState.find(c.at("state").get<std::string>());
            require(st != kState.end(), "character: unknown clip state");
            if (gait_only && st->second>Run) continue;
            std::string file = c.at("file").get<std::string>();
            require(file.find("..") == std::string::npos && !file.empty() && file[0] != '/', "character: unsafe clip path");
            json clip = json::parse(read_limited(dir / file, 64u << 20));
            require(clip.value("skeleton", std::string()) == "bobbin_humanoid_v1", "character: clip " + file + " skeleton");
            float fps = clip.at("fps").get<float>();
            const json& cj = clip.at("joints");
            const json& samples = clip.at("samples");
            require(fps > 0 && fps <= 240 && samples.is_array() && !samples.empty() && samples.size() <= 2400, "character: clip " + file + " frames");
            oa::offline::RawAnimation anim;
            anim.duration = samples.size() > 1 ? float(samples.size() - 1) / fps : 1.f / fps;
            anim.name = st->first;
            anim.tracks.resize(size_t(nj));
            std::vector<int> track(cj.size(), -1);
            for (std::size_t k = 0; k < cj.size(); ++k) {
                auto it = ozz_index.find(cj[k].get<std::string>());
                if (it != ozz_index.end()) track[k] = it->second;
            }
            for (std::size_t f = 0; f < samples.size(); ++f) {
                float t = std::min(anim.duration, float(f) / fps);
                const json& row = samples[f];
                require(row.size() == cj.size(), "character: clip " + file + " row size");
                for (std::size_t k = 0; k < cj.size(); ++k) {
                    if (track[k] < 0) continue;
                    const json& v = row[k];
                    require(v.size() == 10, "character: sample must be t3 r4 s3");
                    Vec3 tr = vec3(v, 0), sc = vec3(v, 7);
                    auto& tk = anim.tracks[size_t(track[k])];
                    tk.translations.push_back({t, om::Float3(tr.x, tr.y, tr.z)});
                    tk.rotations.push_back({t, quat(v, 3)});
                    tk.scales.push_back({t, om::Float3(sc.x, sc.y, sc.z)});
                }
            }
            for (int k = 0; k < nj; ++k) {  // joints the clip does not animate keep their rest pose
                auto& tk = anim.tracks[size_t(k)];
                if (tk.translations.empty()) {
                    int i = -1;
                    for (int q = 0; q < n; ++q)
                        if (remap[size_t(q)] == k) i = q;
                    tk.translations.push_back({0.f, rest[size_t(i)].translation});
                    tk.rotations.push_back({0.f, rest[size_t(i)].rotation});
                    tk.scales.push_back({0.f, rest[size_t(i)].scale});
                }
            }
            require(anim.Validate(), "character: invalid clip " + file);
            if (gait_only) {
                anim=adapt_gait(anim,d_->remap,ozz_index,*skeleton,rest,remap,st->second,samples.size());
                require(anim.Validate(),"motion: invalid converted clip");
            }
            clips[size_t(st->second)] = oa::offline::AnimationBuilder()(anim);
            require(clips[size_t(st->second)] != nullptr, "character: clip build failed " + file);
            duration[st->second] = anim.duration;
            speed[st->second] = clip.value("root_speed_mps", 0.f);
            present[st->second] = true;
        }
        for (int c : {Idle, Walk, Run}) require(present[c], std::string("character: missing ") + kClipNames[c] + " clip");

        if (gait_only) {
            require(std::isfinite(speed[Walk]) && speed[Walk]>.1f && std::isfinite(speed[Run]) && speed[Run]>.1f,
                    "motion: missing root speeds");
            // Keep procedural locomotion resident for wading and cross-fades.
            CharacterAnimator next;
            auto& rig=*next.d_;
            if (d_->expedition) next.use_expedition_gaits();
            for (int c : {Idle,Walk,Run}) {
                rig.clips.push_back(std::move(clips[c]));
                rig.duration[c+ClipCount]=duration[c];
                rig.clip_speed[c+ClipCount]=speed[c];
                rig.contexts.push_back(std::make_unique<oa::SamplingJob::Context>(17));
                rig.locals.emplace_back(size_t(rig.skeleton->num_soa_joints()));
            }
            next.update(0,MoveState::Idle,0,0,1.8f,5.4f);
            d_.swap(next.d_);
            models_.swap(next.models_);
            phase_=0;
            error.clear();
            return true;
        }
        // Commit (nothing above touched the animator).
        auto& d = *d_;
        d.skeleton = std::move(skeleton);
        d.clips.clear();
        d.contexts.clear();
        d.locals.clear();
        for (int c = 0; c < ClipCount; ++c) {
            d.clips.push_back(present[c] ? std::move(clips[size_t(c)]) : nullptr);
            d.duration[c] = present[c] ? std::max(1e-3f, duration[c]) : 1.f;
            d.clip_speed[c] = speed[c];
            d.present[c] = present[c];
            d.weights[c] = d.targets[c] = c == Idle ? 1.f : 0.f;
            d.clip_time[c] = 0;
            d.contexts.push_back(std::make_unique<oa::SamplingJob::Context>(nj));
            d.locals.emplace_back(size_t(d.skeleton->num_soa_joints()));
        }
        for (int c = 0; c < ClipCount; ++c)
            if (!d.clips[size_t(c)]) d.clips[size_t(c)] = oa::offline::AnimationBuilder()(oa::offline::RawAnimation{});
        d.blended.assign(size_t(d.skeleton->num_soa_joints()), {});
        d.models.assign(size_t(nj), {});
        d.remap = remap;
        d.joint_names = names;
        models_.assign(size_t(n), Mat4{});
        // Generated box segments: each joint to its first child (head and feet get end boxes).
        parts_.clear();
        for (int i = 0; i < n; ++i) {
            int child = -1;
            for (int k = i + 1; k < n && child < 0; ++k)
                if (parent[size_t(k)] == i) child = k;
            const std::string& nm = names[size_t(i)];
            if (nm == "root") continue;
            float th = bone_thickness(nm);
            Vec3 v = child >= 0 ? Vec3{rest[size_t(child)].translation.x, rest[size_t(child)].translation.y, rest[size_t(child)].translation.z}
                                : Vec3{0, nm == "head" ? 0.22f : 0.06f, 0};
            if (nm.rfind("spine", 0) == 0 || nm == "pelvis") v = child >= 0 ? v : Vec3{0, 0.1f, 0};
            Vec3 half{std::fabs(v.x) * 0.5f + th, std::fabs(v.y) * 0.5f + th, std::fabs(v.z) * 0.5f + th};
            if (nm == "head") half = {0.1f, 0.12f, 0.11f};
            parts_.push_back({i, v * 0.5f, half, bone_material(nm)});
        }
        authored_ = true;
        package_ = dir.filename().string();
        {  // bind pose model matrices (skinning: inverse(rest_model) * pose_model)
            std::vector<om::SoaTransform> rest_soa(d.skeleton->joint_rest_poses().begin(), d.skeleton->joint_rest_poses().end());
            oa::LocalToModelJob ltm;
            ltm.skeleton = d.skeleton.get();
            ltm.input = ozz::make_span(rest_soa);
            ltm.output = ozz::make_span(d.models);
            require(ltm.Run(), "character: rest pose");
            rest_models_.assign(size_t(n), Mat4{});
            for (int i = 0; i < n; ++i)
                for (int k = 0; k < 4; ++k) om::StorePtrU(d.models[size_t(remap[size_t(i)])].cols[k], rest_models_[size_t(i)].m[k]);
        }
        // Seated pelvis height from the seated clip (no seated clip: callers hide the driver).
        update(0.f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
        if (present[Seated]) {
            for (int k = 0; k < 30; ++k) update(1.f / 30, MoveState::Seated, 0, 0, 1.8f, 5.4f);
            int pelvis = joint_index("pelvis");
            seated_pelvis_ = pelvis >= 0 ? models_[size_t(pelvis)].m[3][1] : kSeatedPelvisHeight;
            update(1.f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
        }
        error.clear();
        return true;
    } catch (const std::exception& e) {
        error = e.what();
        return false;
    }
}

bool CharacterAnimator::sample_clip(MoveState state, float time_s) {
    auto& d = *d_;
    int c = state == MoveState::Walk ? Walk : state == MoveState::Run ? Run : state == MoveState::Seated ? Seated
          : state == MoveState::Swim ? Swim : state == MoveState::Jump ? Jump : state == MoveState::Fall ? Fall
          : state == MoveState::Land ? Land : Idle;
    if (!d.present[c]) return false;
    if (d.clips.size()==SlotCount && (state==MoveState::Idle || state==MoveState::Walk || state==MoveState::Run))
        c+=ClipCount;
    oa::SamplingJob job;
    job.animation = d.clips[size_t(c)].get();
    job.context = d.contexts[size_t(c)].get();
    job.ratio = clampf(time_s / d.duration[c], 0.f, 1.f);
    job.output = ozz::make_span(d.locals[size_t(c)]);
    if (!job.Run()) return false;
    oa::LocalToModelJob ltm;
    ltm.skeleton = d.skeleton.get();
    ltm.input = ozz::make_span(d.locals[size_t(c)]);
    ltm.output = ozz::make_span(d.models);
    if (!ltm.Run()) return false;
    for (size_t i = 0; i < models_.size(); ++i) {
        const auto& m = d.models[size_t(d.remap[i])];
        for (int k = 0; k < 4; ++k) om::StorePtrU(m.cols[k], models_[i].m[k]);
    }
    return true;
}

namespace {
Vec3 pos_of(const Mat4& m) { return {m.m[3][0], m.m[3][1], m.m[3][2]}; }
// Rotation taking unit direction a to unit direction b (shortest arc).
Quat arc(Vec3 a, Vec3 b) {
    a = normalize(a);
    b = normalize(b);
    float d = clampf(dot(a, b), -1.f, 1.f);
    Vec3 c = cross(a, b);
    float s = length(c);
    if (s < 1e-6f) return d > 0 ? Quat{} : Quat::axis_angle(std::fabs(a.x) < 0.9f ? cross(a, Vec3{1, 0, 0}) : cross(a, Vec3{0, 1, 0}), kPi);
    return Quat::axis_angle(c / s, std::atan2(s, d));
}
// Rotate model matrices of `joints` about `pivot` by q (row-vector convention: M' = M * T(-p) * R * T(p)).
void rotate_about(std::vector<Mat4>& models, const std::vector<int>& joints, Vec3 pivot, Quat q) {
    Mat4 xf = Mat4::translation(pivot * -1.f) * Mat4::trs({0, 0, 0}, q, 1.f) * Mat4::translation(pivot);
    for (int j : joints) models[size_t(j)] = models[size_t(j)] * xf;
}
}  // namespace

Vec3 CharacterAnimator::foot_position(bool left) const {
    int f = joint_index(authored_ ? (left ? "foot_l" : "foot_r") : (left ? "l_foot" : "r_foot"));
    return f >= 0 ? pos_of(models_[size_t(f)]) : Vec3{};
}

float CharacterAnimator::apply_foot_ik(float ground_left, float ground_right, float dt, Vec3 normal_left, Vec3 normal_right) {
    // Bounded: a foot is never pulled more than 0.45 m (beyond that the capsule is on a ledge; leave the pose).
    ground_left = clampf(ground_left, -0.45f, 0.45f);
    ground_right = clampf(ground_right, -0.45f, 0.45f);
    float k = dt > 0 ? std::min(1.f, dt / 0.08f) : 1.f;
    ik_left_ += (ground_left - ik_left_) * k;
    ik_right_ += (ground_right - ik_right_) * k;
    float pelvis = std::min({ik_left_, ik_right_, 0.f});
    ik_pelvis_ = pelvis;
    const char* names[2][3] = {{"thigh_l", "calf_l", "foot_l"}, {"thigh_r", "calf_r", "foot_r"}};
    const char* proc[2][3] = {{"l_hip", "l_knee", "l_foot"}, {"r_hip", "r_knee", "r_foot"}};
    const int n = int(models_.size());
    // Parent lookup from the joint order (parents precede children): derive descendants by model-space
    // ancestry using the joint table of the active skeleton.
    std::vector<int> parent(size_t(n), -1);
    {
        auto& d = *d_;
        auto parents = d.skeleton->joint_parents();
        for (int i = 0; i < n; ++i) {
            int oz = d.remap[size_t(i)];
            int po = parents[size_t(oz)];
            for (int j = 0; j < n && po >= 0; ++j)
                if (d.remap[size_t(j)] == po) parent[size_t(i)] = j;
        }
    }
    auto descendants = [&](int root) {
        std::vector<int> out{root};
        for (int i = 0; i < n; ++i)
            for (int p = parent[size_t(i)]; p >= 0; p = parent[size_t(p)])
                if (p == root) {
                    out.push_back(i);
                    break;
                }
        return out;
    };
    // Lower the whole body by the pelvis offset.
    if (pelvis < 0)
        for (auto& m : models_) m.m[3][1] += pelvis;
    for (int side = 0; side < 2; ++side) {
        int h = joint_index(authored_ ? names[side][0] : proc[side][0]);
        int kn = joint_index(authored_ ? names[side][1] : proc[side][1]);
        int f = joint_index(authored_ ? names[side][2] : proc[side][2]);
        if (h < 0 || kn < 0 || f < 0) continue;
        float want = side == 0 ? ik_left_ : ik_right_;
        Vec3 H = pos_of(models_[size_t(h)]), K = pos_of(models_[size_t(kn)]), A = pos_of(models_[size_t(f)]);
        Vec3 T = A + Vec3{0, want - pelvis, 0};  // the foot's animated position, moved by its ground offset
        float a = length(K - H), b = length(A - K);
        Vec3 ht = T - H;
        // V1.3 defect E01 (Windows runtime_tests foot IK): a leg with no offset keeps its animated pose exactly.
        // V1.2 always re-solved it and clamped the reach to a + b - 0.1 mm, so the straight procedural idle leg
        // moved 9.998e-5 m - a hair under the test's 1e-4 limit on clang, over it with MSVC's rounding.
        bool moved = std::fabs(want - pelvis) > 1e-6f;
        // Never shorten a leg below its own animated extension (an already straight leg stays straight).
        float reach = std::max(a + b - 1e-4f, std::min(length(A - H), a + b));
        float d = clampf(length(ht), std::fabs(a - b) + 1e-4f, reach);
        Vec3 dir = normalize(ht);
        Vec3 bend = (K - H) - dir * dot(K - H, dir);  // keep the knee on its current side (forward)
        if (length(bend) < 1e-5f) bend = Vec3{0, 0, -1} - dir * dot(Vec3{0, 0, -1}, dir);
        bend = normalize(bend);
        // Law of cosines in double: a*a - x*x cancels catastrophically in float for a nearly straight leg.
        double ad = a, bd = b, dd = d;
        double xd = (ad * ad - bd * bd + dd * dd) / (2 * dd);
        float x = float(xd), y = float(std::sqrt(std::max(0.0, ad * ad - xd * xd)));
        Vec3 K2 = H + dir * x + bend * y;
        Vec3 T2 = H + dir * d;
        if (moved) {
            rotate_about(models_, descendants(h), H, arc(K - H, K2 - H));
            Vec3 A1 = pos_of(models_[size_t(f)]);
            rotate_about(models_, descendants(kn), K2, arc(A1 - K2, T2 - K2));
        }
        // Tilt the foot to the ground slope about the ankle (bounded to 30 degrees, smoothed).
        Vec3 n = normalize(side == 0 ? normal_left : normal_right);
        if (length(n) < 0.5f || n.y < 0.2f) n = {0, 1, 0};
        Vec3& sn = ik_normal_[side];
        sn = normalize(sn + (n - sn) * k);
        Quat tilt = arc({0, 1, 0}, sn);
        float angle = std::acos(clampf(sn.y, -1.f, 1.f));
        const float limit = 30.f * kPi / 180.f;
        if (angle > limit) tilt = slerp(Quat{}, tilt, limit / angle);
        if (angle > 1e-4f) rotate_about(models_, descendants(f), pos_of(models_[size_t(f)]), tilt);
    }
    return pelvis;
}

bool CharacterAnimator::has_clip(MoveState s) const {
    int c = 0;
    switch (s) {
        case MoveState::Idle: case MoveState::Walk: case MoveState::Run: case MoveState::Wade: return true;
        case MoveState::Jump: case MoveState::ClimbOut: c = Jump; break;
        case MoveState::Fall: c = Fall; break;
        case MoveState::Land: c = Land; break;
        case MoveState::Swim: c = Swim; break;
        case MoveState::Seated: c = Seated; break;
    }
    return d_->present[c];
}

int CharacterAnimator::joint_index(const std::string& name) const {
    if (d_->joint_names.empty()) {
        for (int i = 0; i < kJointCount; ++i)
            if (name == kJoints[i].name) return i;
        return name == kRightFoot.name ? kJointCount : -1;
    }
    for (std::size_t i = 0; i < d_->joint_names.size(); ++i)
        if (d_->joint_names[i] == name) return int(i);
    return -1;
}

std::string CharacterAnimator::debug_weights() const {
    std::string s;
    for (int c = 0; c < int(d_->clips.size()); ++c)
        if (d_->weights[c] > 0.01f) s += format("%s %.2f  ", kClipNames[c], d_->weights[c]);
    return s;
}

}  // namespace bm
