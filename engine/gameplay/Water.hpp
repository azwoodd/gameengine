// Water is represented three ways: render surface (triangulated polygon), volume (polygon prism
// between bottom and surface) and gameplay information (swim exits).
#pragma once
#include "render/Renderer.hpp"
#include <functional>
#include "world/Revision.hpp"

namespace bm {

struct WaterSample {
    const WaterBody* body = nullptr;
    double surface_y = 0, bottom_y = 0;
    Vec3 current{};
    explicit operator bool() const { return body != nullptr || surface_y>bottom_y; }
};

class WaterSystem {
public:
    void set_revision(const Revision* rev, Renderer* renderer);
    std::function<WaterSample(double,double)> landscape;
    WaterSample query(double x, double z) const;
    // Depth of the point below the surface (positive = submerged); 0 when not in water.
    double submersion(const DVec3& p) const;
    const DVec3* nearest_exit(const DVec3& p, double max_dist) const;
    void render(Renderer& r, const Camera& cam) const;
    std::size_t count() const { return rev_ ? rev_->water.size() : 0; }

private:
    const Revision* rev_ = nullptr;
    std::vector<std::shared_ptr<GpuMesh>> meshes_;
    std::shared_ptr<GpuMaterial> material_;
};

// Ear-clipping triangulation of a simple polygon (x, z); returns index triples. Exposed for tests.
std::vector<std::uint32_t> triangulate_polygon(const std::vector<std::array<double, 2>>& poly);

}  // namespace bm
