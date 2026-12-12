#pragma once

#include "render/Renderer.hpp"
#include "world/Revision.hpp"

namespace bm {

// Derived display data only. No placement is an authoritative object or a save operation.
struct NatureSite {
    Vec3 local, up;
    float scale, yaw;
    std::uint32_t species;
};

struct NatureTile {
    std::vector<NatureSite> plants;
    std::vector<NatureSite> understory;
};

class WorldForgeNature {
public:
    WorldForgeNature(Renderer* renderer, const fs::path& world, const std::string& pin, const std::string& pack,
                     double latitude, double longitude);
    void scatter(NatureTile& tile, MeshData& ground, DVec3 offset, std::uint64_t key) const;
    void draw(const NatureTile& tile, Renderer& r, const Camera& cam, DVec3 offset) const;
    void lake(Renderer& r, const Camera& cam) const;

    std::shared_ptr<GpuMaterial> terrain;
private:
    struct Model {
        std::shared_ptr<GpuMesh> mesh;
        std::vector<const GpuMaterial*> slots;
    };
    std::vector<Model> models_;
    std::vector<std::shared_ptr<GpuMaterial>> materials_;
    std::shared_ptr<GpuMaterial> water_;
    std::shared_ptr<GpuMesh> lake_;
    Bytes habitat_;
};

}  // namespace bm
