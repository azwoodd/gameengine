// Trees at the same natural candidates, seen from two neighbouring landings. Headless, for measurement only.
// Uses the live expedition height source, tree stand and frames. The density rule and the habitat lookup
// repeat Expedition.cpp and WorldForgeNature.cpp; check_landing.py fails if those lines change.
//
//   landing_probe OUT DIR_A DIR_B     each DIR holds world.json, ground.i32 and habitat.rgba
//   landing_probe --ground OUT WORLD DIR     the baked WORLD's terrain against the landing in DIR
//
// OUT receives one Record per tree accepted from either landing, plus every 64th candidate. With --ground it
// receives a Record per 8th terrain sample within 750 m of the WORLD's anchor. Saves are never opened.
#include "app/Expedition.hpp"
#include "forge/ecology/TreeStand.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/geo/Geodesy.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <map>
#include <string_view>
#include <unordered_map>

using namespace bm;
namespace eco = forge::eco;

namespace {
constexpr double Walk = 1050;  // Expedition::boundary for a landing on the 8 m grid

double flat(const forge::DVec3& p) { return std::hypot(p.x,p.z); }

struct Landing {
    WorldTerrain terrain;
    forge::LocalFrame frame;
    Bytes habitat_;

    explicit Landing(const fs::path& given) {
        const auto dir = fs::canonical(given);
        const auto doc = TripJson::parse(read_text(dir/"world.json",1<<16));
        terrain = expedition_terrain(doc,dir);
        frame = forge::LocalFrame::at_geodetic(forge::deg2rad(doc.at("pin")[0].get<double>()),
                                               forge::deg2rad(doc.at("pin")[1].get<double>()),0);
        habitat_ = read_file(dir/"habitat.rgba",4*1025*1025);
        require(habitat_.size()==4*1025*1025,"habitat size");
    }
    const std::uint8_t* field(double x, double z) const {
        int i = std::clamp(int(std::round(x/4))+512,0,1024), j = std::clamp(int(std::round(z/4))+512,0,1024);
        return &habitat_[4*(i+1025*j)];
    }
    eco::StandConfig config(bool clearing) const {
        eco::StandConfig cfg;
        cfg.world_seed = terrain.seed;
        cfg.density = [this,clearing](const forge::DVec3& foot) {
            const auto p = frame.to_local(foot);
            const auto* h = field(p.x,p.z);
            if (h[3]>25 || h[1]>116) return 0.;
            if (clearing && flat(p)<5.0) return 0.;
            const double wood = h[0]/255.;
            return (.012+.16*wood*wood)*(1-h[2]/255.);
        };
        return cfg;
    }
    double root(const eco::Candidate& c) const {
        return forge::ecef_to_geodetic(eco::root_point(c,*terrain.base)).h;
    }
};

struct Record {
    std::uint64_t key;
    double foot[3], h[2], lattice[3];
    std::int32_t mm[2];
    std::uint32_t flags, pad;
};
static_assert(sizeof(Record)==88);

int run(const fs::path& out, const Landing& a, const Landing& b) {
    auto common = [&](const forge::DVec3& foot) {
        return flat(a.frame.to_local(foot))<Walk && flat(b.frame.to_local(foot))<Walk;
    };
    std::map<std::uint64_t,forge::Tile> owners;
    for (double z=-Walk-40;z<=Walk+40;z+=20)
        for (double x=-Walk-40;x<=Walk+40;x+=20) {
            const auto t = forge::tile_at(a.frame.to_ecef({x,0,z}),forge::kChunkLevel);
            owners.emplace(forge::tile_key(t),t);
        }
    const eco::StandConfig rules[4] = {a.config(true),b.config(true),a.config(false),b.config(false)};
    std::unordered_map<std::uint64_t,std::uint32_t> accepted;
    std::uint64_t candidates = 0;
    std::ofstream file(out,std::ios::binary|std::ios::trunc);
    // The stand is the same whether tiles are asked for one at a time, as the game does, or together.
    for (const auto& [_,tile] : owners) {
        accepted.clear();
        for (int i=0;i<4;++i)
            for (const auto& c : eco::accept_owned({tile},rules[i])) accepted[c.key] |= 1u<<i;
        for (const auto& c : eco::tile_candidates(tile,rules[0])) {
            if (!common(c.foot)) continue;
            ++candidates;
            const auto it = accepted.find(c.key);
            const std::uint32_t flags = (it==accepted.end() ? 0 : it->second)|(c.tuple.site_index%64==0 ? 16 : 0);
            if (!flags) continue;
            forge::CubeInt p;
            require(forge::lattice_point(tile.face,forge::kSampleLevel,
                                         std::int64_t(tile.i)*forge::kChunkIntervals+c.s_q/eco::kSubUnits,
                                         std::int64_t(tile.j)*forge::kChunkIntervals+c.t_q/eco::kSubUnits,p),"lattice point");
            const auto at = forge::lattice_ecef(p,0);
            const Record r{c.key,{c.foot.x,c.foot.y,c.foot.z},{a.root(c),b.root(c)},{at.x,at.y,at.z},
                           {a.terrain.base->height_mm(p),b.terrain.base->height_mm(p)},flags,0};
            file.write(reinterpret_cast<const char*>(&r),sizeof r);
        }
    }
    file.close();
    require(bool(file),"write failed");
    std::printf("{\"candidates\": %llu, \"tiles\": %zu}\n",(unsigned long long)candidates,owners.size());
    return 0;
}

int ground(const fs::path& out, const fs::path& world, const Landing& b) {
    const auto dir = fs::canonical(world);
    const auto doc = TripJson::parse(read_text(dir/"world.json",1<<20));
    const auto baked = open_world_terrain(doc,dir);
    const auto& pin = doc.at("anchor");
    const auto frame = forge::LocalFrame::at_geodetic(forge::deg2rad(pin.at("lat_deg").get<double>()),
                                                      forge::deg2rad(pin.at("lon_deg").get<double>()),0);
    const auto centre = forge::tile_at(frame.origin,forge::kChunkLevel);
    std::ofstream file(out,std::ios::binary|std::ios::trunc);
    std::uint64_t points = 0;
    for (int dj=-6;dj<=6;++dj)
        for (int di=-6;di<=6;++di)
            for (int j=0;j<forge::kChunkIntervals;j+=8)
                for (int i=0;i<forge::kChunkIntervals;i+=8) {
                    forge::CubeInt p;
                    require(forge::lattice_point(centre.face,forge::kSampleLevel,
                                                 (std::int64_t(centre.i)+di)*forge::kChunkIntervals+i,
                                                 (std::int64_t(centre.j)+dj)*forge::kChunkIntervals+j,p),"lattice point");
                    const auto at = forge::lattice_ecef(p,0);
                    if (flat(frame.to_local(at))>750) continue;
                    const std::int32_t mm[2] = {baked.base->height_mm(p),b.terrain.base->height_mm(p)};
                    const Record r{forge::canonical_sample_key(p),{at.x,at.y,at.z},{mm[0]*.001,mm[1]*.001},
                                   {at.x,at.y,at.z},{mm[0],mm[1]},0,0};
                    file.write(reinterpret_cast<const char*>(&r),sizeof r);
                    ++points;
                }
    file.close();
    require(bool(file),"write failed");
    std::printf("{\"points\": %llu, \"pack_tiles\": %zu}\n",(unsigned long long)points,baked.pack_tiles);
    return 0;
}
}  // namespace

int main(int argc, char** argv) {
    const bool compare = argc==5 && std::string_view(argv[1])=="--ground";
    if (argc!=4 && !compare) return 2;
    try {
        if (compare) return ground(argv[2],argv[3],Landing(argv[4]));
        return run(argv[1],Landing(argv[2]),Landing(argv[3]));
    } catch (const std::exception& e) {
        std::fprintf(stderr,"landing_probe: %s\n",e.what());
        return 1;
    }
}
