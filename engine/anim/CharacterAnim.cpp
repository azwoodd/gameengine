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

#include <array>
#include <functional>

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

enum Clip { Idle, Walk, Run, Jump, Fall, Land, Swim, Seated, ClipCount };
const char* kClipNames[] = {"idle", "walk", "run", "jump", "fall", "land", "swim", "seated"};
const float kDurations[] = {2.4f, 1.0f, 0.68f, 0.6f, 0.8f, 0.35f, 1.6f, 1.0f};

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
    // Knee bends while the leg swings forward (positive X bends the shin backwards = negative here).
    p.rot[LKnee].x = -knee * D * std::max(0.f, -c * 0.6f + s * 0.8f);
    p.rot[RKnee].x = -knee * D * std::max(0.f, c * 0.6f - s * 0.8f);
    p.rot[LFoot].x = -0.3f * hip * D * s;
    p.rot[RFoot].x = 0.3f * hip * D * s;
    p.rot[LSh].x = -arm * D * s;
    p.rot[RSh].x = arm * D * s;
    p.rot[LSh].z = -5 * D;
    p.rot[RSh].z = 5 * D;
    p.rot[LEl].x = (15 + 0.6f * arm) * D;
    p.rot[REl].x = (15 + 0.6f * arm) * D;
    p.rot[Spine].x = lean * D;
    p.rot[Pelvis].y = 4 * D * s;
    p.rot[Chest].y = -6 * D * s;
    p.pelvis_offset.y = bob * std::fabs(std::cos(t * 2 * kPi)) - bob;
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
    // V1.2 defect C01 ("swimming appears backwards"). Character space faces -Z; positive X rotation tilts
    // the torso toward +Z (backwards) and swings a hanging limb toward -Z (forwards). V1.1 used
    // pelvis +70 deg, so the swimmer lay on its back and travelled feet-first. Now: pelvis -70 deg (prone,
    // head leading), neck/head extended to look ahead, shoulders in flexion (arms reach forward past the
    // head and pull down under the chest), elbows and knees flexing in their anatomical directions.
    Pose p;
    float a = t * 2 * kPi;
    p.rot[Pelvis].x = -70 * D;
    p.rot[Neck].x = 40 * D;
    p.rot[Head].x = 15 * D;
    p.rot[LSh].x = (120 - 60 * std::sin(a)) * D;   // 60 (pulled under the chest) .. 180 (reaching ahead)
    p.rot[RSh].x = (120 - 60 * std::sin(a)) * D;
    p.rot[LSh].z = (-30 - 40 * std::cos(a)) * D;
    p.rot[RSh].z = (30 + 40 * std::cos(a)) * D;
    p.rot[LEl].x = (20 + 30 * std::max(0.f, std::cos(a))) * D;
    p.rot[REl].x = (20 + 30 * std::max(0.f, std::cos(a))) * D;
    p.rot[LHip].x = 12 * D * std::sin(a * 2);
    p.rot[RHip].x = -12 * D * std::sin(a * 2);
    p.rot[LKnee].x = -15 * D;
    p.rot[RKnee].x = -15 * D;
    p.pelvis_offset = {0, -0.35f, 0.f};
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

}  // namespace

struct CharacterAnimator::Impl {
    ozz::unique_ptr<oa::Skeleton> skeleton;
    std::vector<ozz::unique_ptr<oa::Animation>> clips;
    std::vector<std::unique_ptr<oa::SamplingJob::Context>> contexts;
    std::vector<std::vector<om::SoaTransform>> locals;
    std::vector<om::SoaTransform> blended;
    std::vector<om::Float4x4> models;
    std::vector<int> remap;  // our joint index -> ozz joint index
    float weights[ClipCount] = {1, 0, 0, 0, 0, 0, 0, 0};
    float targets[ClipCount] = {1, 0, 0, 0, 0, 0, 0, 0};
    float clip_time[ClipCount] = {};
    float land_time = 0, jump_time = 0;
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

    PoseFn fns[ClipCount] = {idle,
                             [](float t) { return gait(t, 24, 35, 18, 2, 0.03f); },
                             [](float t) { return gait(t, 42, 85, 38, 9, 0.07f); },
                             jump, fall, land, swim, seated};
    for (int c = 0; c < ClipCount; ++c) {
        oa::offline::RawAnimation anim;
        anim.duration = kDurations[c];
        anim.name = kClipNames[c];
        anim.tracks.resize(size_t(nj));
        const int keys = 25;
        for (int k = 0; k <= keys; ++k) {
            float t = float(k) / keys;
            Pose p = fns[c](c == Land || c == Jump ? t : std::fmod(t, 1.f));
            for (int i = 0; i < n; ++i) {
                int oz = d_->remap[size_t(i)];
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
        d_->clips.push_back(std::move(built));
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
int CharacterAnimator::joint_count() const { return int(models_.size()); }

void CharacterAnimator::update(float dt, MoveState state, float speed, float vspeed, float walk_speed, float run_speed) {
    auto& d = *d_;
    std::fill(std::begin(d.targets), std::end(d.targets), 0.f);
    float run_blend = clampf((speed - walk_speed) / std::max(0.1f, run_speed - walk_speed), 0, 1);
    float move_blend = clampf(speed / std::max(0.1f, walk_speed * 0.6f), 0, 1);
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
    float fade = dt > 0 ? std::min(1.f, dt / 0.15f) : 1.f;
    for (int c = 0; c < ClipCount; ++c) d.weights[c] += (d.targets[c] - d.weights[c]) * fade;

    // Phase-synchronised locomotion: walk and run share one normalised gait phase.
    float cycle = kDurations[Walk] + (kDurations[Run] - kDurations[Walk]) * run_blend;
    float rate = state == MoveState::Wade ? 0.6f : 1.f;
    phase_ = std::fmod(phase_ + dt * rate * std::max(0.35f, speed / std::max(0.1f, walk_speed + (run_speed - walk_speed) * run_blend)) / cycle, 1.f);
    for (int c : {Idle, Fall, Swim, Seated}) d.clip_time[c] = std::fmod(d.clip_time[c] + dt / kDurations[c], 1.f);
    d.land_time = state == MoveState::Land ? std::min(1.f, d.land_time + dt / kDurations[Land]) : 0.f;
    d.jump_time = state == MoveState::Jump ? std::min(1.f, d.jump_time + dt / kDurations[Jump]) : 0.f;
    (void)vspeed;

    std::vector<oa::BlendingJob::Layer> layers;
    for (int c = 0; c < ClipCount; ++c) {
        if (d.weights[c] < 0.01f) continue;
        oa::SamplingJob job;
        job.animation = d.clips[size_t(c)].get();
        job.context = d.contexts[size_t(c)].get();
        job.ratio = c == Walk || c == Run ? phase_ : c == Land ? d.land_time : c == Jump ? d.jump_time : d.clip_time[c];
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

std::string CharacterAnimator::debug_weights() const {
    std::string s;
    for (int c = 0; c < ClipCount; ++c)
        if (d_->weights[c] > 0.01f) s += format("%s %.2f  ", kClipNames[c], d_->weights[c]);
    return s;
}

}  // namespace bm
