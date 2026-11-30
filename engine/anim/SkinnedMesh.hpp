// Skinned character mesh (V1.2, ADR-018): SKM1 payload written by WorldBuilder's Publish Character, skinned on
// the CPU each frame and drawn through the normal mesh pipeline (dynamic vertex buffer).
#pragma once
#include "assets/Payloads.hpp"
#include "core/Core.hpp"
#include "core/Math.hpp"

#include <array>
#include <string>
#include <vector>

namespace bm {

struct SkinMaterial {
    float rgba[4] = {0.8f, 0.8f, 0.8f, 1.f};
    float metallic = 0, roughness = 0.6f;
};

struct SkinnedMesh {
    MeshData base;  // rest/bind pose, character space (runtime frame); one LOD
    std::vector<std::array<std::uint16_t, 4>> joints;
    std::vector<std::array<float, 4>> weights;
    std::vector<SkinMaterial> materials;  // per submesh
    std::vector<std::string> joint_names;
};

// Parses and validates an SKM1 payload (limits: 262,144 vertices, 1,572,864 indices, 16 submeshes,
// 256 joints; weights sum to 1 +- 0.01; joints < joint_count). Throws DataError.
SkinnedMesh parse_skm1(ByteSpan payload);

// out[v] = sum_i w_i * (v * skin[j_i]) for position (normal/tangent: rotation part, renormalised).
// skin[j] = inverse(rest_model[j]) * pose_model[j] (row-vector convention). out is resized.
void skin_vertices(const SkinnedMesh& mesh, const std::vector<Mat4>& skin, std::vector<MeshVertex>& out);

}  // namespace bm
