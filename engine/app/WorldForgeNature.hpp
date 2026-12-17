#pragma once
#include <unordered_map>
#include "app/TimberTracks.hpp"
#include "app/SurveyGrid.hpp"
#include "app/CoastalShelf.hpp"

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

// Surface of the near trunk mesh at a given height and azimuth relative to its foot.
Vec3 trunkFace(const forge::eco::TreeSite& site,float height,float azimuth);

// Derived display data only. No placement is an authoritative object or a save operation.
struct NatureSite {
    Vec3 local, up;
    float scale, yaw;
    std::uint32_t species;
    std::uint64_t key = 0;
    float girth = 1;
    bool fallen = false;
    bool burnt = false;  // a felled tree that had burned: its crown keeps the charred bark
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
    SurveyGrid* surveys=nullptr;
    bool polar=false, subarctic=false;
    const forge::play::TreeSim* sim = nullptr;
    const std::set<std::uint64_t>* charred = nullptr;  // burned trees: black bark and a scorched crown
    float windTime=0, windStrength=0;
    // Worked ground within 60 m of `centre`, for the terrain and the plants. Fire rings and cuttings keep a
    // place clear as well.
    void show_ground(Renderer& r, const forge::play::FieldState& field, const forge::play::FieldWorld& world, DVec3 centre,
                     const std::unordered_map<int,float>& streamDistance);
    TimberTracks tracks;
    int64_t gardenTime=0;
    bool campRocks=false;
    std::map<uint64_t,forge::play::Spot> quarried;
    std::shared_ptr<GpuTexture> timber;
    void scatter(NatureTile& tile, MeshData& ground, DVec3 offset, std::uint64_t key) const;
    void draw(const NatureTile& tile, Renderer& r, const Camera& cam, DVec3 offset) const;
    // Estimated still water over the immutable source DEM. Zero depth outside the shoreline.
    struct Basin { double surface=0, depth=0; };
    Basin basin(double x,double z) const;
    double coastDistance(double x,double z) const;
    CoastalShelf shelf;
    int64_t coastTick=0;
    // Diagnostic time lapse changes only the tide, preserving wave speed.
    int64_t tidePreview=0;
    Basin coastalBasin(double x,double z,int64_t tick) const;
    void lake(Renderer& r, const Camera& cam);
    std::map<std::pair<int,int>,std::shared_ptr<GpuMesh>> reaches;

    std::shared_ptr<GpuMaterial> terrain;
private:
    struct Model {
        std::shared_ptr<GpuMesh> mesh;
        std::vector<const GpuMaterial*> slots;
        std::shared_ptr<GpuMesh> cut;
    };
    std::vector<Model> models_;
    std::vector<std::vector<const GpuMaterial*>> charredSlots_;  // per tree species
    std::vector<std::shared_ptr<GpuMaterial>> materials_;
    std::shared_ptr<GpuMaterial> water_;
    std::shared_ptr<GpuMesh> lake_;
    std::shared_ptr<GpuMesh> sea_,nearSea_;
    int seaX_=100000,seaZ_=100000;
    int lakeStep_=1;
    float shoreSample(int index) const;
    Bytes habitat_;
    std::vector<int32_t> elevations_;
    std::vector<int16_t> coast_;
    Bytes ground_;
};

}  // namespace bm
