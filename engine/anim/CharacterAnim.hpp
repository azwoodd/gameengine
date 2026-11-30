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

private:
    struct Impl;
    std::unique_ptr<Impl> d_;
    std::vector<Mat4> models_;
    std::vector<BodyPart> parts_;
    float phase_ = 0;
};

}  // namespace bm
