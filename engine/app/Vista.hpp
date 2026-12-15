// The land beyond the loaded ground: real elevations out to sixteen kilometres, so that hills stand where hills are.
//
// Three rings, each twice as coarse as the one inside it. A page is 128 x 128 posts, written once by the survey
// worker and kept with the world. It is cut into sixteen still meshes, and only those in view and in their own ring
// are drawn: the whole horizon is some 170 thousand triangles and about 15 MiB. Nothing here is solid or can be
// changed. The loaded tiles always lie over it, and where they do the far land sinks away underneath them.
#pragma once
#include "core/Math.hpp"
#include "forge/geo/Vec.hpp"
#include "render/Renderer.hpp"

#include <array>
#include <chrono>
#include <filesystem>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <tuple>
#include <vector>

namespace bm {
class Vista {
public:
    Vista(Renderer* renderer,const std::filesystem::path& world,double lat,double lon);
    void update(const DVec3& focus);
    void draw(Renderer& r,const Camera& cam,const std::vector<const GpuMaterial*>& material) const;
    // The far ring is in, so the haze may open up.
    bool ready() const { return ready_; }
    static constexpr float kReach=16000;
    size_t pages() const { return pages_.size(); }

private:
    struct Ring { double step,inner,outer; };
    static constexpr Ring rings[3]={{32,545,2600},{64,2480,6200},{128,6000,kReach}};
    static constexpr int kPosts=128,kParts=4,kQuads=kPosts/kParts,kRow=kPosts+3;  // one post over each edge, for slopes
    using Key=std::tuple<int,int,int>;
    struct Part { std::shared_ptr<GpuMesh> mesh; DVec3 at; double x0,z0,x1,z1; };
    struct Page { std::vector<Part> parts; };
    Renderer* renderer_;
    std::filesystem::path pages_dir_,request_;
    double lat_,lon_;
    std::map<Key,Page> pages_;
    std::set<Key> bad_;
    std::string asked_;
    std::chrono::steady_clock::time_point next_{};
    bool ready_=false;
    static double gap(const DVec3& p,double x0,double z0,double x1,double z1);
    bool load(const Key& key);
};
}  // namespace bm
