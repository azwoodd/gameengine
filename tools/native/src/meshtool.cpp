// bobbin_meshtool: vertex cache/fetch optimisation and LOD generation for MSH2 using meshoptimizer.
//
//   bobbin_meshtool INPUT.bmi OUTPUT.bmo      process one mesh; prints a JSON report on stdout
//   bobbin_meshtool --version
//
// Input "BMI1" (little-endian, written by tools/assetc/mesh2.py):
//   char[4] "BMI1"; u32 version = 1; u32 vertex_count; u32 submesh_count; u32 lod_target_count (0..7);
//   f32 max_error (relative to the mesh extent); u32 flags = 0; u32 reserved = 0
//   f32 ratios[lod_target_count]                (target index fraction of LOD0 for LOD1..)
//   vertex_count x 12 f32 (position3, normal3, tangent4, uv2)
//   per submesh: u32 index_count; u32 indices[index_count]
//
// Output "BMO1":
//   char[4] "BMO1"; u32 version = 1; u32 vertex_count; u32 submesh_count; u32 lod_count; u32 index_count;
//   u32 reserved[2] = 0
//   lod_count x { f32 error_m; f32 error_relative; submesh_count x (u32 first_index, u32 index_count) }
//   vertex_count x 48 bytes (same layout as the input); index_count x u32
//
// Exit codes: 0 ok, 2 invalid input, 6 IO failure.
#include "common.hpp"

#include <meshoptimizer.h>

#include <algorithm>
#include <cstdio>
#include <string>
#include <vector>

using namespace bobbin;

namespace {

constexpr uint32_t kVersion = 1;
constexpr uint32_t kMaxVertices = 1u << 20;
constexpr uint32_t kMaxIndices = 8u << 20;
constexpr uint32_t kMaxSubmeshes = 64;
constexpr uint32_t kMaxLodTargets = 7;
constexpr size_t kFloatsPerVertex = 12;
constexpr size_t kVertexBytes = kFloatsPerVertex * 4;
constexpr double kMinReduction = 0.10;  // a LOD must remove at least 10 % of the previous LOD's indices

struct Reader {
    const std::vector<uint8_t>& d;
    size_t at = 0;
    uint32_t u32() { return get<uint32_t>(); }
    float f32() { return get<float>(); }
    template <class T> T get() {
        if (d.size() - at < sizeof(T)) throw ToolError(kExitInvalid, "truncated input");
        T v;
        std::memcpy(&v, d.data() + at, sizeof(T));
        at += sizeof(T);
        return v;
    }
    void bytes(void* out, size_t n) {
        if (d.size() - at < n) throw ToolError(kExitInvalid, "truncated input");
        std::memcpy(out, d.data() + at, n);
        at += n;
    }
};

struct Lod {
    float error_m = 0, error_rel = 0;
    std::vector<std::vector<unsigned int>> sub;  // per submesh indices
    size_t total() const {
        size_t n = 0;
        for (const auto& s : sub) n += s.size();
        return n;
    }
};

template <class T> void put(std::vector<uint8_t>& out, T v) {
    const size_t at = out.size();
    out.resize(at + sizeof(T));
    std::memcpy(out.data() + at, &v, sizeof(T));
}

int run(const std::string& in_path, const std::string& out_path) {
    const std::vector<uint8_t> data = read_file(in_path, size_t(1) << 30);
    Reader r{data};
    char magic[4];
    r.bytes(magic, 4);
    if (std::memcmp(magic, "BMI1", 4) != 0 || r.u32() != kVersion) throw ToolError(kExitInvalid, "not a BMI1 v1 file");
    const uint32_t vertex_count = r.u32(), submesh_count = r.u32(), lod_targets = r.u32();
    const float max_error = r.f32();
    const uint32_t flags = r.u32(), reserved = r.u32();
    if (vertex_count == 0 || vertex_count > kMaxVertices) throw ToolError(kExitInvalid, "vertex count limit");
    if (submesh_count == 0 || submesh_count > kMaxSubmeshes) throw ToolError(kExitInvalid, "submesh count limit");
    if (lod_targets > kMaxLodTargets) throw ToolError(kExitInvalid, "LOD target limit");
    if (!std::isfinite(max_error) || max_error < 0 || max_error > 1) throw ToolError(kExitInvalid, "max_error range");
    if (flags != 0 || reserved != 0) throw ToolError(kExitInvalid, "reserved fields");
    std::vector<float> ratios(lod_targets);
    float prev_ratio = 1.f;
    for (float& v : ratios) {
        v = r.f32();
        if (!std::isfinite(v) || v <= 0 || v >= prev_ratio) throw ToolError(kExitInvalid, "LOD ratios must decrease within (0,1)");
        prev_ratio = v;
    }
    std::vector<float> vertices(size_t(vertex_count) * kFloatsPerVertex);
    r.bytes(vertices.data(), vertices.size() * 4);
    for (float v : vertices)
        if (!std::isfinite(v)) throw ToolError(kExitInvalid, "nonfinite vertex data");
    std::vector<std::vector<unsigned int>> input(submesh_count);
    size_t total = 0;
    for (auto& sub : input) {
        const uint32_t n = r.u32();
        total += n;
        if (n == 0 || n % 3 || total > kMaxIndices) throw ToolError(kExitInvalid, "submesh index count");
        sub.resize(n);
        r.bytes(sub.data(), size_t(n) * 4);
        for (unsigned int i : sub)
            if (i >= vertex_count) throw ToolError(kExitInvalid, "index out of range");
    }
    if (r.at != data.size()) throw ToolError(kExitInvalid, "trailing input bytes");

    // 1. Remove exact duplicate vertices (identical in every attribute).
    std::vector<unsigned int> all;
    all.reserve(total);
    for (const auto& s : input) all.insert(all.end(), s.begin(), s.end());
    std::vector<unsigned int> remap(vertex_count);
    const size_t unique = meshopt_generateVertexRemap(remap.data(), all.data(), all.size(), vertices.data(), vertex_count, kVertexBytes);
    std::vector<float> welded(unique * kFloatsPerVertex);
    meshopt_remapVertexBuffer(welded.data(), vertices.data(), vertex_count, kVertexBytes, remap.data());
    for (auto& s : input) meshopt_remapIndexBuffer(s.data(), s.data(), s.size(), remap.data());

    // 2. LOD0: vertex cache order per submesh.
    std::vector<Lod> lods(1);
    lods[0].sub.resize(submesh_count);
    for (uint32_t s = 0; s < submesh_count; ++s) {
        lods[0].sub[s].resize(input[s].size());
        meshopt_optimizeVertexCache(lods[0].sub[s].data(), input[s].data(), input[s].size(), unique);
    }

    // Separate attribute stream for the simplifier: normal xyz, uv0 xy.
    std::vector<float> attributes(unique * 5);
    for (size_t v = 0; v < unique; ++v) {
        const float* src = &welded[v * kFloatsPerVertex];
        float* dst = &attributes[v * 5];
        dst[0] = src[3]; dst[1] = src[4]; dst[2] = src[5]; dst[3] = src[10]; dst[4] = src[11];
    }
    const float weights[5] = {0.5f, 0.5f, 0.5f, 1.0f, 1.0f};
    const float mesh_scale = meshopt_simplifyScale(welded.data(), unique, kVertexBytes);

    // Per-submesh extent scale (meshopt_SimplifySparse makes errors relative to the subset extents).
    std::vector<float> sub_scale(submesh_count);
    for (uint32_t s = 0; s < submesh_count; ++s) {
        std::vector<float> pts;
        std::vector<unsigned int> sorted = lods[0].sub[s];
        std::sort(sorted.begin(), sorted.end());
        sorted.erase(std::unique(sorted.begin(), sorted.end()), sorted.end());
        for (unsigned int i : sorted) pts.insert(pts.end(), &welded[i * kFloatsPerVertex], &welded[i * kFloatsPerVertex] + 3);
        sub_scale[s] = meshopt_simplifyScale(pts.data(), sorted.size(), 12);
    }

    std::string stopped = "null";
    for (uint32_t k = 0; k < lod_targets; ++k) {
        Lod lod;
        lod.sub.resize(submesh_count);
        float worst_m = 0;
        for (uint32_t s = 0; s < submesh_count; ++s) {
            const auto& base = lods[0].sub[s];
            const size_t target = size_t(double(base.size()) * ratios[k] / 3.0) * 3;
            // max_error is relative to the whole mesh extent; convert it to this submesh's extent.
            const float limit = sub_scale[s] > 0 ? max_error * mesh_scale / sub_scale[s] : 0.f;
            std::vector<unsigned int> out(base.size());
            float err = 0;
            const size_t n = meshopt_simplifyWithAttributes(
                out.data(), base.data(), base.size(), welded.data(), unique, kVertexBytes, attributes.data(), 5 * 4,
                weights, 5, nullptr, target, limit, meshopt_SimplifyLockBorder | meshopt_SimplifySparse, &err);
            out.resize(n);
            meshopt_optimizeVertexCache(out.data(), out.data(), out.size(), unique);
            lod.sub[s] = std::move(out);
            worst_m = std::max(worst_m, err * sub_scale[s]);
        }
        const size_t prev = lods.back().total();
        if (lod.total() == 0) {
            stopped = json_string("LOD" + std::to_string(k + 1) + " simplified to zero triangles; stopped");
            break;
        }
        if (double(lod.total()) > double(prev) * (1.0 - kMinReduction)) {
            stopped = json_string("LOD" + std::to_string(k + 1) + " reduced indices by less than 10% (" +
                                  std::to_string(prev) + " -> " + std::to_string(lod.total()) + "); stopped");
            break;
        }
        // Errors are non-decreasing by construction of the contract.
        lod.error_m = std::max(worst_m, lods.back().error_m);
        lod.error_rel = mesh_scale > 0 ? lod.error_m / mesh_scale : 0.f;
        lods.push_back(std::move(lod));
    }

    // 3. Vertex fetch order from LOD0 across all submeshes; later LODs only reference LOD0 vertices.
    std::vector<unsigned int> lod0;
    for (const auto& s : lods[0].sub) lod0.insert(lod0.end(), s.begin(), s.end());
    std::vector<unsigned int> fetch(unique);
    const size_t final_count = meshopt_optimizeVertexFetchRemap(fetch.data(), lod0.data(), lod0.size(), unique);
    std::vector<float> final_vertices(final_count * kFloatsPerVertex);
    meshopt_remapVertexBuffer(final_vertices.data(), welded.data(), unique, kVertexBytes, fetch.data());
    for (auto& lod : lods)
        for (auto& s : lod.sub)
            for (unsigned int& i : s) {
                if (fetch[i] == ~0u) throw ToolError(kExitIO, "internal: LOD references a vertex outside LOD0");
                i = fetch[i];
            }

    std::vector<uint8_t> out;
    out.insert(out.end(), {'B', 'M', 'O', '1'});
    size_t out_indices = 0;
    for (const auto& lod : lods) out_indices += lod.total();
    if (out_indices > kMaxIndices) throw ToolError(kExitInvalid, "total index count over all LODs exceeds the MSH2 limit");
    put<uint32_t>(out, kVersion);
    put<uint32_t>(out, uint32_t(final_count));
    put<uint32_t>(out, submesh_count);
    put<uint32_t>(out, uint32_t(lods.size()));
    put<uint32_t>(out, uint32_t(out_indices));
    put<uint32_t>(out, 0);
    put<uint32_t>(out, 0);
    uint32_t first = 0;
    for (const auto& lod : lods) {
        put<float>(out, lod.error_m);
        put<float>(out, lod.error_rel);
        for (const auto& s : lod.sub) {
            put<uint32_t>(out, first);
            put<uint32_t>(out, uint32_t(s.size()));
            first += uint32_t(s.size());
        }
    }
    const size_t vat = out.size();
    out.resize(vat + final_vertices.size() * 4);
    std::memcpy(out.data() + vat, final_vertices.data(), final_vertices.size() * 4);
    for (const auto& lod : lods)
        for (const auto& s : lod.sub) {
            const size_t at = out.size();
            out.resize(at + s.size() * 4);
            std::memcpy(out.data() + at, s.data(), s.size() * 4);
        }
    write_file(out_path, out.data(), out.size());

    std::printf("{\"tool\":\"bobbin_meshtool\",\"version\":%u,\"input_vertices\":%u,\"vertices\":%zu,\"submeshes\":%u,"
                "\"scale_m\":%s,\"lods\":[",
                kVersion, vertex_count, final_count, submesh_count, json_number(mesh_scale).c_str());
    for (size_t k = 0; k < lods.size(); ++k) {
        std::printf("%s{\"indices\":%zu,\"error_m\":%s,\"error_relative\":%s,\"target_ratio\":%s,\"submesh_indices\":[",
                    k ? "," : "", lods[k].total(), json_number(lods[k].error_m).c_str(),
                    json_number(lods[k].error_rel).c_str(), json_number(k ? ratios[k - 1] : 1.0).c_str());
        for (size_t s = 0; s < lods[k].sub.size(); ++s) std::printf("%s%zu", s ? "," : "", lods[k].sub[s].size());
        std::printf("]}");
    }
    std::printf("],\"requested_lods\":%u,\"stopped\":%s}\n", lod_targets + 1, stopped.c_str());
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--version") {
            std::printf("{\"tool\":\"bobbin_meshtool\",\"version\":%u,\"meshoptimizer\":%d}\n", kVersion, MESHOPTIMIZER_VERSION);
            return 0;
        }
        if (argc != 3) {
            print_error("bobbin_meshtool", kExitInvalid, "usage: bobbin_meshtool INPUT.bmi OUTPUT.bmo | --version");
            return kExitInvalid;
        }
        return run(argv[1], argv[2]);
    } catch (const ToolError& e) {
        print_error("bobbin_meshtool", e.code, e.what());
        return e.code;
    } catch (const std::exception& e) {
        print_error("bobbin_meshtool", kExitIO, e.what());
        return kExitIO;
    }
}
