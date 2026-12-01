// Per-frame measurement recording and summaries (docs/TEST_PLAN.md: nearest-rank percentiles,
// strictly-greater hitch counts, raw samples saved beside the summary).
#pragma once
#include "core/Core.hpp"

#include <string>
#include <vector>

namespace bm {

struct FrameSample {
    double t = 0, interval_ms = 0, cpu_ms = 0, gpu_ms = 0;
    std::uint64_t working_set = 0, private_bytes = 0, vram_local = 0, vram_shared = 0, vram_budget = 0;
    std::uint64_t geometry_bytes = 0, texture_bytes = 0;
    std::uint32_t visible = 0, draws = 0, pending = 0, bodies = 0;
    double gpu_pass_ms[3] = {0, 0, 0};             // V1.3: shadow, scene, transparent + UI
    std::uint32_t triangles = 0, material_changes = 0;
    bool collision_hold = false;
    std::uint32_t fallback_materials = 0;
};

struct BenchmarkSummary {
    double duration_s = 0, average_fps = 0, median_ms = 0, p95_ms = 0, p99_ms = 0, cpu_ms = 0, gpu_ms = 0;
    double cpu_p50 = 0, cpu_p95 = 0, gpu_p50 = 0, gpu_p95 = 0, gpu_pass_avg[3] = {0, 0, 0};  // V1.3
    double draws_avg = 0, triangles_avg = 0, material_changes_avg = 0;
    std::uint32_t over_33 = 0, over_50 = 0, over_100 = 0, frames = 0;
    std::uint64_t peak_working_set = 0, peak_private = 0, final_working_set = 0, final_private = 0;
    std::uint64_t peak_vram_local = 0, vram_budget = 0, peak_geometry = 0, peak_texture = 0;
    std::uint32_t collision_stalls = 0, fallback_max = 0;
};

class BenchmarkRecorder {
public:
    void start(double warmup_s) { warmup_ = warmup_s; samples_.clear(); }
    void add(const FrameSample& s);
    BenchmarkSummary summarize() const;
    // Writes <stem>.json (summary + metadata) and <stem>.csv (raw samples).
    void write(const fs::path& stem, const std::string& metadata_json) const;
    std::size_t count() const { return samples_.size(); }

private:
    double warmup_ = 0;
    std::vector<FrameSample> samples_;
};

}  // namespace bm
