#include "Benchmark.hpp"

#include <algorithm>
#include <fstream>
#include <nlohmann/json.hpp>

namespace bm {

void BenchmarkRecorder::add(const FrameSample& s) {
    if (s.t < warmup_) return;
    samples_.push_back(s);
}

static double nearest_rank(std::vector<double> v, double p) {
    if (v.empty()) return 0;
    std::sort(v.begin(), v.end());
    size_t rank = size_t(std::ceil(p / 100.0 * double(v.size())));
    return v[std::min(v.size() - 1, rank == 0 ? 0 : rank - 1)];
}

BenchmarkSummary BenchmarkRecorder::summarize() const {
    BenchmarkSummary s;
    if (samples_.empty()) return s;
    std::vector<double> iv;
    double cpu = 0, gpu = 0;
    for (const auto& f : samples_) {
        iv.push_back(f.interval_ms);
        cpu += f.cpu_ms;
        gpu += f.gpu_ms;
        s.over_33 += f.interval_ms > 33.3;
        s.over_50 += f.interval_ms > 50.0;
        s.over_100 += f.interval_ms > 100.0;
        s.peak_working_set = std::max(s.peak_working_set, f.working_set);
        s.peak_private = std::max(s.peak_private, f.private_bytes);
        s.peak_vram_local = std::max(s.peak_vram_local, f.vram_local);
        s.vram_budget = std::max(s.vram_budget, f.vram_budget);
        s.peak_geometry = std::max(s.peak_geometry, f.geometry_bytes);
        s.peak_texture = std::max(s.peak_texture, f.texture_bytes);
        s.collision_stalls += f.collision_hold;
        s.fallback_max = std::max(s.fallback_max, f.fallback_materials);
    }
    s.frames = std::uint32_t(samples_.size());
    s.duration_s = samples_.back().t - samples_.front().t + samples_.back().interval_ms / 1000.0;
    s.average_fps = s.duration_s > 0 ? double(s.frames) / s.duration_s : 0;
    s.median_ms = nearest_rank(iv, 50);
    s.p95_ms = nearest_rank(iv, 95);
    s.p99_ms = nearest_rank(iv, 99);
    s.cpu_ms = cpu / double(s.frames);
    s.gpu_ms = gpu / double(s.frames);
    s.final_working_set = samples_.back().working_set;
    s.final_private = samples_.back().private_bytes;
    return s;
}

void BenchmarkRecorder::write(const fs::path& stem, const std::string& metadata_json) const {
    auto s = summarize();
    nlohmann::json j = nlohmann::json::parse(metadata_json.empty() ? "{}" : metadata_json);
    j["frames"] = s.frames;
    j["duration_s"] = s.duration_s;
    j["metrics"] = {{"average_fps", s.average_fps},
                    {"median_ms", s.median_ms},
                    {"p95_ms", s.p95_ms},
                    {"p99_ms", s.p99_ms},
                    {"over_33_3_ms", s.over_33},
                    {"over_50_ms", s.over_50},
                    {"over_100_ms", s.over_100},
                    {"cpu_frame_ms", s.cpu_ms},
                    {"gpu_frame_ms", s.gpu_ms},
                    {"working_set_bytes", s.final_working_set},
                    {"peak_working_set_bytes", s.peak_working_set},
                    {"private_commit_bytes", s.final_private},
                    {"peak_private_commit_bytes", s.peak_private},
                    {"gpu_local_bytes", s.peak_vram_local},
                    {"gpu_budget_bytes", s.vram_budget},
                    {"resident_geometry_bytes", s.peak_geometry},
                    {"resident_texture_bytes", s.peak_texture},
                    {"streaming_stalls", s.collision_stalls},
                    {"fallback_count", s.fallback_max}};
    fs::create_directories(stem.parent_path());
    std::ofstream(stem.string() + ".json") << j.dump(2) << "\n";
    std::ofstream csv(stem.string() + ".csv");
    csv << "t,interval_ms,cpu_ms,gpu_ms,working_set,private,vram_local,vram_shared,geometry,texture,visible,draws,pending,bodies,collision_hold,fallback\n";
    for (const auto& f : samples_)
        csv << format("%.4f,%.3f,%.3f,%.3f,%llu,%llu,%llu,%llu,%llu,%llu,%u,%u,%u,%u,%d,%u\n", f.t, f.interval_ms, f.cpu_ms, f.gpu_ms,
                      (unsigned long long)f.working_set, (unsigned long long)f.private_bytes, (unsigned long long)f.vram_local,
                      (unsigned long long)f.vram_shared, (unsigned long long)f.geometry_bytes, (unsigned long long)f.texture_bytes, f.visible,
                      f.draws, f.pending, f.bodies, int(f.collision_hold), f.fallback_materials);
}

}  // namespace bm
