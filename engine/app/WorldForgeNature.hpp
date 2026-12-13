#pragma once

#include "render/Renderer.hpp"
#include "world/Revision.hpp"
#include "forge/gameplay/FieldState.hpp"
#include "forge/gameplay/TreeInteraction.hpp"

namespace bm {

// UV scale of the stem models, before instance scaling. The forks, fallen
// crown and loose wood use one longitudinal origin at the stump.
struct BarkScale {
    float height, radius, repeats;
    float tile() const { return 4*kPi*radius/repeats; }
};
inline BarkScale stemScale(bool birch) {
    return birch ? BarkScale{14.f,.17f,2.f} : BarkScale{11.f,.32f,3.f};
}

// Derived display data only. No placement is an authoritative object or a save operation.
struct NatureSite {
    Vec3 local, up;
    float scale, yaw;
    std::uint32_t species;
    std::uint64_t key = 0;
    float girth = 1;
    bool fallen = false;
};

struct NatureTile {
    std::vector<NatureSite> plants;
    std::vector<NatureSite> understory;
    std::vector<forge::eco::TreeSite> trees;
};

class WorldForgeNature {
public:
    WorldForgeNature(Renderer* renderer, const fs::path& world, const std::string& pin, const std::string& pack,
                     double latitude, double longitude, const forge::HeightSource* grid = nullptr);
    const std::uint8_t* field(double x, double z) const;
    const forge::play::TreeSim* sim = nullptr;
    float windTime=0, windStrength=0;
    // Worked ground within 60 m of `centre`, for the terrain and the plants. Fire rings and cuttings keep a
    // place clear as well.
    void show_ground(Renderer& r, const forge::play::FieldState& field, const forge::play::FieldWorld& world, DVec3 centre);
    std::vector<DVec3> quarried;
    std::shared_ptr<GpuTexture> timber;
    void scatter(NatureTile& tile, MeshData& ground, DVec3 offset, std::uint64_t key) const;
    void draw(const NatureTile& tile, Renderer& r, const Camera& cam, DVec3 offset) const;
    void lake(Renderer& r, const Camera& cam) const;

    std::shared_ptr<GpuMaterial> terrain;
private:
    struct Model {
        std::shared_ptr<GpuMesh> mesh;
        std::vector<const GpuMaterial*> slots;
        std::shared_ptr<GpuMesh> cut;
    };
    std::vector<Model> models_;
    std::vector<std::shared_ptr<GpuMaterial>> materials_;
    std::shared_ptr<GpuMaterial> water_;
    std::shared_ptr<GpuMesh> lake_;
    Bytes habitat_;
    Bytes ground_;
};

}  // namespace bm
