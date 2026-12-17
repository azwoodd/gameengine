// Humanoid animation on ozz-animation. The skeleton and clips are original procedural content built
// with ozz's offline builders at start-up (no third-party character files are required). Sampling,
// blending and local-to-model conversion use ozz runtime jobs.
#pragma once
#include "core/Math.hpp"
#include "gameplay/Character.hpp"

#include <memory>
#include <string>
#include <vector>

namespace bm {

struct BodyPart {
    int joint;
    Vec3 offset;       // centre of the box in joint space
    Vec3 half_extents;
    int material;      // 0 skin, 1 shirt, 2 trousers, 3 shoes, 4 hair
};

class CharacterAnimator {
public:
    // Pelvis height above the character origin in the seated clip. A seated character's origin is the
    // seat hip point minus this, so the pelvis sits exactly on the seat.
    static constexpr float kSeatedPelvisHeight = 0.98f - 0.42f;
    CharacterAnimator();
    ~CharacterAnimator();
    void update(float dt, MoveState state, float horizontal_speed, float vertical_speed, float walk_speed, float run_speed);
    // Joint model matrices in character space (origin at the feet, facing -Z, Y up).
    const std::vector<Mat4>& model_matrices() const { return models_; }
    int joint_count() const;
    const std::vector<BodyPart>& parts() const { return parts_; }
    std::string debug_weights() const;
    float phase() const { return phase_; }
    // Authored character (V1.2, docs/v1.2/HUMANOID_STANDARD.md): <dir>/character.json (standard skeleton in
    // the runtime frame) and its clips, exported by WorldBuilder. Replaces the procedural skeleton and clips;
    // states without a clip fall back to idle (seated without a clip hides the driver). On failure the
    // animator is unchanged and `error` says why.
    bool load_package(const std::string& dir, std::string& error);
    // Opt-in expedition locomotion. Never replaces the 17-joint game skeleton.
    void use_expedition_gaits();
    bool load_locomotion(const std::string& dir, std::string& error);
    bool authored() const { return authored_; }
    bool has_clip(MoveState state) const;
    // Pelvis height above the origin in the seated pose (procedural: kSeatedPelvisHeight).
    float seated_pelvis_height() const { return seated_pelvis_; }
    int joint_index(const std::string& name) const;
    // Foot IK (V1.2): ground height under each foot relative to the character origin (+ up), e.g. from ray
    // casts. Lowers the pelvis for the lower foot and bends each leg (two-bone IK, bone lengths and knee
    // direction kept) so the feet reach the ground; offsets are smoothed over `dt` (0 = apply at once).
    // Call after update(); returns the pelvis offset applied. Feet positions: foot_position().
    // normal_left/right: ground normals under the feet in character space (V1.2: feet tilt to slopes, at most
    // 30 degrees, smoothed); the defaults (up) leave the foot orientation as animated.
    float apply_foot_ik(float ground_left, float ground_right, float dt, Vec3 normal_left = {0, 1, 0},
                        Vec3 normal_right = {0, 1, 0});
    Vec3 foot_position(bool left) const;  // model space, current pose
    // Samples one clip at `time_s` (no blending) into model_matrices(); for golden tests and tools.
    bool sample_clip(MoveState state, float time_s);
    const std::string& package_name() const { return package_; }
    // Bind (rest) pose model matrices, same joint order as model_matrices() (authored characters).
    const std::vector<Mat4>& rest_models() const { return rest_models_; }

private:
    bool read_package(const std::string& dir, std::string& error, bool gait_only);
    struct Impl;
    std::unique_ptr<Impl> d_;
    std::vector<Mat4> models_;
    std::vector<BodyPart> parts_;
    float phase_ = 0;
    bool authored_ = false;
    float seated_pelvis_ = kSeatedPelvisHeight;
    std::string package_;
    std::vector<Mat4> rest_models_;
    float ik_left_ = 0, ik_right_ = 0, ik_pelvis_ = 0;  // smoothed foot IK offsets
    Vec3 ik_normal_[2] = {{0, 1, 0}, {0, 1, 0}};         // smoothed ground normals under the feet
};

}  // namespace bm
