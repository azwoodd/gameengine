#include "SkinnedMesh.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>

namespace bm {

namespace {
constexpr std::size_t kHeader = 32, kName = 32, kSubmesh = 32, kVertex = 72;
std::uint16_t le16(ByteSpan d, std::size_t o) { return std::uint16_t(d[o] | (d[o + 1] << 8)); }
}  // namespace

SkinnedMesh parse_skm1(ByteSpan d) {
    require(d.size() >= kHeader && std::memcmp(d.data(), "SKM1", 4) == 0, "SKM1: bad magic");
    require(le32(d, 4) == 1, "SKM1: unsupported version");
    const std::uint32_t nv = le32(d, 8), ni = le32(d, 12), ns = le32(d, 16), nj = le32(d, 20);
    require(le32(d, 24) == 0 && le32(d, 28) == 0, "SKM1: reserved fields must be 0");
    require(nv >= 3 && nv <= 262144 && ni >= 3 && ni <= 1572864 && ni % 3 == 0, "SKM1: vertex/index count");
    require(ns >= 1 && ns <= 16 && nj >= 1 && nj <= 256, "SKM1: submesh/joint count");
    const std::size_t need = kHeader + std::size_t(nj) * kName + std::size_t(ns) * kSubmesh + std::size_t(nv) * kVertex + std::size_t(ni) * 4;
    require(d.size() == need, "SKM1: payload size mismatch");
    SkinnedMesh m;
    std::size_t o = kHeader;
    for (std::uint32_t j = 0; j < nj; ++j, o += kName) {
        const char* p = reinterpret_cast<const char*>(d.data() + o);
        std::size_t len = strnlen(p, kName);
        require(len > 0 && len < kName, "SKM1: joint name");
        m.joint_names.emplace_back(p, len);
    }
    MeshLod lod;
    for (std::uint32_t s = 0; s < ns; ++s, o += kSubmesh) {
        IndexRange r{le32(d, o), le32(d, o + 4)};
        require(std::uint64_t(r.first) + r.count <= ni && r.count % 3 == 0 && r.count > 0, "SKM1: submesh range");
        lod.submeshes.push_back(r);
        SkinMaterial mat;
        for (int k = 0; k < 4; ++k) mat.rgba[k] = std::clamp(lef32(d, o + 8 + 4 * k), 0.f, 1.f);
        mat.metallic = std::clamp(lef32(d, o + 24), 0.f, 1.f);
        mat.roughness = std::clamp(lef32(d, o + 28), 0.02f, 1.f);
        m.materials.push_back(mat);
        m.base.material_slots.push_back(s);
    }
    m.base.lods.push_back(lod);
    m.base.vertices.resize(nv);
    m.joints.resize(nv);
    m.weights.resize(nv);
    for (std::uint32_t v = 0; v < nv; ++v, o += kVertex) {
        float f[12];
        for (int k = 0; k < 12; ++k) {
            f[k] = lef32(d, o + 4 * k);
            require(std::isfinite(f[k]), "SKM1: non-finite vertex");
        }
        auto& mv = m.base.vertices[v];
        mv = {f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7], f[8], f[9], f[10], f[11]};
        m.base.bounds.add({f[0], f[1], f[2]});
        float sum = 0;
        for (int k = 0; k < 4; ++k) {
            m.joints[v][size_t(k)] = le16(d, o + 48 + 2 * k);
            m.weights[v][size_t(k)] = lef32(d, o + 56 + 4 * k);
            require(m.weights[v][size_t(k)] >= 0 && m.weights[v][size_t(k)] <= 1.0001f, "SKM1: weight range");
            require(m.weights[v][size_t(k)] == 0 || m.joints[v][size_t(k)] < nj, "SKM1: joint index");
            sum += m.weights[v][size_t(k)];
        }
        require(std::fabs(sum - 1.f) < 0.01f, "SKM1: weights must sum to 1");
    }
    m.base.indices.resize(ni);
    for (std::uint32_t i = 0; i < ni; ++i, o += 4) {
        m.base.indices[i] = le32(d, o);
        require(m.base.indices[i] < nv, "SKM1: index out of range");
    }
    Vec3 c = m.base.bounds.center();
    m.base.radius = length(m.base.bounds.max - c) + 0.5f;  // margin: posed limbs leave the bind-pose box
    return m;
}

void skin_vertices(const SkinnedMesh& mesh, const std::vector<Mat4>& skin, std::vector<MeshVertex>& out) {
    const auto& in = mesh.base.vertices;
    out.resize(in.size());
    for (std::size_t v = 0; v < in.size(); ++v) {
        const MeshVertex& s = in[v];
        Vec3 p{}, n{}, t{};
        for (int k = 0; k < 4; ++k) {
            float w = mesh.weights[v][size_t(k)];
            if (w <= 0) continue;
            std::size_t j = mesh.joints[v][size_t(k)];
            if (j >= skin.size()) continue;
            const Mat4& M = skin[j];
            p += M.transform_point({s.px, s.py, s.pz}) * w;
            n += M.transform_dir({s.nx, s.ny, s.nz}) * w;
            t += M.transform_dir({s.tx, s.ty, s.tz}) * w;
        }
        float nl = length(n), tl = length(t);
        n = nl > 1e-8f ? n / nl : Vec3{0, 1, 0};
        t = tl > 1e-8f ? t / tl : Vec3{1, 0, 0};
        out[v] = {p.x, p.y, p.z, n.x, n.y, n.z, t.x, t.y, t.z, s.tw, s.u, s.v};
    }
}

}  // namespace bm
