// WorldForge M1b: terrain collision, mesh versus heightfield (measurement only; the physics system is not
// changed). For a chunk tile, compares the production path (tile mesh -> PhysicsWorld::build_shape, a Jolt
// MeshShape) with the best Jolt HeightFieldShape that can stand in for it: a regular square grid in the
// tile's local frame at about the lattice spacing, heights taken from the exact terrain surface.
// Reports build time, shape memory, vertical ray cost and the height error at the canonical samples (the
// points render geometry passes through). Usage: worldforge_collision_bench [report.json]
#include "physics/Physics.hpp"

#include <Jolt/Jolt.h>

#include <Jolt/Physics/Collision/CastResult.h>
#include <Jolt/Physics/Collision/RayCast.h>
#include <Jolt/Physics/Collision/Shape/HeightFieldShape.h>
#include <Jolt/Physics/Collision/Shape/MeshShape.h>

#include "forge/geo/CubeTile.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/geo/Geodesy.hpp"
#include "forge/terrain/HeightSource.hpp"
#include "forge/terrain/TileMesh.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <random>
#include <string>
#include <vector>

namespace {

using Clock = std::chrono::steady_clock;
double ms_since(Clock::time_point t) { return std::chrono::duration<double, std::milli>(Clock::now() - t).count(); }

double median(std::vector<double> v) {
    std::sort(v.begin(), v.end());
    return v.empty() ? 0 : v[v.size() / 2];
}

// Vertical ray against a shape in its local frame; returns the surface height or NaN.
double surface_y(const JPH::Shape* s, double x, double z, double top = 3000, double len = 6000) {
    JPH::RayCast ray{JPH::Vec3(float(x), float(top), float(z)), JPH::Vec3(0, float(-len), 0)};
    JPH::RayCastResult hit;
    if (!s->CastRay(ray, JPH::SubShapeIDCreator(), hit)) return std::nan("");
    return top - len * hit.mFraction;
}

struct Result {
    std::string name;
    double build_ms = 0;
    double size_bytes = 0;
    double ray_ns = 0;
    double max_err = 0, rms_err = 0;
    int misses = 0;
};

void print(const Result& r) {
    std::printf("MEASURE collision.%s.build_ms %.4f ms\n", r.name.c_str(), r.build_ms);
    std::printf("MEASURE collision.%s.shape_bytes %.0f B\n", r.name.c_str(), r.size_bytes);
    std::printf("MEASURE collision.%s.vertical_ray %.1f ns\n", r.name.c_str(), r.ray_ns);
    std::printf("MEASURE collision.%s.max_error_at_samples %.5f m\n", r.name.c_str(), r.max_err);
    std::printf("MEASURE collision.%s.rms_error_at_samples %.5f m\n", r.name.c_str(), r.rms_err);
    std::printf("MEASURE collision.%s.misses %d rays\n", r.name.c_str(), r.misses);
}

}  // namespace

int main(int argc, char** argv) {
    const forge::SyntheticHeight heights(0x57414c4b53454544ull);  // the M1b world's seed
    struct Case {
        const char* name;
        double lat, lon;
    };
    // The M1b anchor tile (face 0) and the tile across the face edge (face 2).
    const Case cases[] = {{"anchor_face0", 20.0, 44.995}, {"across_edge_face2", 20.0, 45.0006}};
    std::string json = "{\"cases\": [";
    bool first_case = true;
    for (const Case& c : cases) {
        const forge::Tile t = forge::tile_at(forge::geodetic_to_ecef({forge::deg2rad(c.lat), forge::deg2rad(c.lon), 0.0}), forge::kChunkLevel);
        const forge::TileMesh m = forge::build_tile_mesh(t, heights);

        // Production path: the tile mesh as the M1b adapter builds it.
        bm::CollisionData cd;
        cd.kind = bm::CollisionKind::Mesh;
        cd.surface = bm::Surface::Grass;
        for (size_t i = 0; i < m.positions.size(); i += 3) cd.vertices.push_back({m.positions[i], m.positions[i + 1], m.positions[i + 2]});
        cd.indices = m.indices;
        std::vector<double> times;
        bm::ShapeRef mesh;
        for (int k = 0; k < 15; ++k) {
            const auto t0 = Clock::now();
            mesh = bm::PhysicsWorld::build_shape(cd);
            times.push_back(ms_since(t0));
        }
        Result rm{"mesh"};
        rm.build_ms = median(times);
        rm.size_bytes = double(mesh.get()->GetStats().mSizeBytes);

        // Reference surface for heights outside the tile: the 3 x 3 tiles around it, in this tile's frame.
        JPH::VertexList rv;
        JPH::IndexedTriangleList rt;
        double minx = 1e300, maxx = -1e300, minz = 1e300, maxz = -1e300;
        for (size_t i = 0; i < m.positions.size(); i += 3) {
            minx = std::min(minx, double(m.positions[i]));
            maxx = std::max(maxx, double(m.positions[i]));
            minz = std::min(minz, double(m.positions[i + 2]));
            maxz = std::max(maxz, double(m.positions[i + 2]));
        }
        for (int di = -1; di <= 1; ++di)
            for (int dj = -1; dj <= 1; ++dj) {
                forge::Tile n;
                if (!forge::tile_neighbor(t, di, dj, n)) continue;
                const forge::TileMesh nm = forge::build_tile_mesh(n, heights);
                const uint32_t base = uint32_t(rv.size());
                for (const forge::DVec3& e : nm.ecef) {
                    const forge::DVec3 l = m.frame.to_local(e);
                    rv.push_back(JPH::Float3(float(l.x), float(l.y), float(l.z)));
                }
                for (size_t i = 0; i < nm.indices.size(); i += 3)
                    rt.push_back(JPH::IndexedTriangle(base + nm.indices[i], base + nm.indices[i + 1], base + nm.indices[i + 2], 0));
            }
        auto ref = JPH::MeshShapeSettings(std::move(rv), std::move(rt)).Create();
        if (ref.HasError()) {
            std::fprintf(stderr, "reference mesh: %s\n", ref.GetError().c_str());
            return 1;
        }
        const JPH::Shape* refs = ref.Get().GetPtr();

        // Heightfield over the tile's bounding square at about the lattice spacing.
        const uint32_t n = 128;  // multiple of the block size; spacing ~1.1-1.2 m
        const double side = std::max(maxx - minx, maxz - minz);
        const double step = side / (n - 1);
        std::vector<float> samples(size_t(n) * n);
        int ref_miss = 0;
        for (uint32_t y = 0; y < n; ++y)
            for (uint32_t x = 0; x < n; ++x) {
                const double h = surface_y(refs, minx + x * step, minz + y * step);
                if (std::isnan(h)) ++ref_miss;
                samples[size_t(y) * n + x] = std::isnan(h) ? JPH::HeightFieldShapeConstants::cNoCollisionValue : float(h);
            }
        double tile_area = 0;  // xz area of the tile's triangles
        for (size_t i = 0; i < m.indices.size(); i += 3) {
            const float* a = &m.positions[3 * m.indices[i]];
            const float* b = &m.positions[3 * m.indices[i + 1]];
            const float* d = &m.positions[3 * m.indices[i + 2]];
            tile_area += 0.5 * std::abs((b[0] - a[0]) * (d[2] - a[2]) - (d[0] - a[0]) * (b[2] - a[2]));
        }
        std::vector<Result> results{rm};
        std::vector<JPH::Ref<JPH::Shape>> heightfields;  // kept alive for the queries below
        std::vector<const JPH::Shape*> shapes{mesh.get()};
        for (int variant = 0; variant < 2; ++variant) {
            JPH::HeightFieldShapeSettings hs(samples.data(), JPH::Vec3(float(minx), 0, float(minz)), JPH::Vec3(float(step), 1, float(step)), n);
            std::string name = "heightfield_8bit";
            if (variant == 1) {
                hs.mBitsPerSample = hs.CalculateBitsPerSampleForError(0.005f);
                name = "heightfield_" + std::to_string(hs.mBitsPerSample) + "bit_5mm";
            }
            times.clear();
            JPH::ShapeSettings::ShapeResult hr;
            for (int k = 0; k < 15; ++k) {
                hs.ClearCachedResult();
                const auto t0 = Clock::now();
                hr = hs.Create();
                times.push_back(ms_since(t0));
            }
            if (hr.HasError()) {
                std::fprintf(stderr, "heightfield: %s\n", hr.GetError().c_str());
                return 1;
            }
            Result r{name};
            r.build_ms = median(times);
            r.size_bytes = double(hr.Get()->GetStats().mSizeBytes);
            results.push_back(r);
            heightfields.push_back(hr.Get());
            shapes.push_back(heightfields.back().GetPtr());
        }
        // Errors at the canonical samples and ray cost, for every shape.
        std::mt19937_64 rng(7);
        std::uniform_int_distribution<size_t> pick(0, m.positions.size() / 3 - 1);
        std::vector<std::pair<double, double>> probes;
        for (int k = 0; k < 200000; ++k) {  // random points inside the tile (vertex, nudged inwards)
            const size_t v = pick(rng);
            probes.push_back({m.positions[3 * v] * 0.999, m.positions[3 * v + 2] * 0.999});
        }
        for (size_t s = 0; s < shapes.size(); ++s) {
            Result& r = results[s];
            double sum2 = 0;
            int count = 0;
            for (size_t i = 0; i < m.positions.size(); i += 3) {
                const double h = surface_y(shapes[s], m.positions[i], m.positions[i + 2]);
                if (std::isnan(h)) {
                    ++r.misses;
                    continue;
                }
                const double e = std::abs(h - m.positions[i + 1]);
                r.max_err = std::max(r.max_err, e);
                sum2 += e * e;
                ++count;
            }
            r.rms_err = std::sqrt(sum2 / std::max(count, 1));
            volatile double sink = 0;
            const auto t0 = Clock::now();
            for (auto& [x, z] : probes) sink = sink + surface_y(shapes[s], x, z, 1500, 3000);
            r.ray_ns = ms_since(t0) * 1e6 / probes.size();
        }
        std::printf("case %s: face %d, tile %.1f x %.1f m (xz bounds), heightfield square %.1f m at %.3f m spacing; "
                    "heightfield covers %.1f %% more area than the tile; reference misses %d\n",
                    c.name, t.face, maxx - minx, maxz - minz, side, step, 100.0 * (side * side - tile_area) / tile_area, ref_miss);
        json += std::string(first_case ? "" : ",") + "{\"case\": \"" + c.name + "\", \"face\": " + std::to_string(t.face) +
                ", \"square_m\": " + std::to_string(side) + ", \"spacing_m\": " + std::to_string(step) +
                ", \"extra_area_pct\": " + std::to_string(100.0 * (side * side - tile_area) / tile_area) + ", \"shapes\": [";
        first_case = false;
        for (size_t s = 0; s < results.size(); ++s) {
            print(results[s]);
            const Result& r = results[s];
            json += std::string(s ? "," : "") + "{\"name\": \"" + r.name + "\", \"build_ms\": " + std::to_string(r.build_ms) +
                    ", \"shape_bytes\": " + std::to_string(r.size_bytes) + ", \"vertical_ray_ns\": " + std::to_string(r.ray_ns) +
                    ", \"max_error_m\": " + std::to_string(r.max_err) + ", \"rms_error_m\": " + std::to_string(r.rms_err) +
                    ", \"misses\": " + std::to_string(r.misses) + "}";
        }
        json += "]}";
    }
    json += "]}\n";
    if (argc > 1) std::ofstream(argv[1]) << json;
    return 0;
}
