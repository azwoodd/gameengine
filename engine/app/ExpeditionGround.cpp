#include "app/Expedition.hpp"
#include "forge/geo/Hash.hpp"

namespace bm {
namespace play = forge::play;
namespace {
DVec3 localPoint(forge::DVec3 p) { return {p.x,p.y,p.z}; }
forge::DVec3 fieldPoint(DVec3 p) { return {p.x,p.y,p.z}; }
}

bool Expedition::GroundView::ready(double x,double z,double radius) const {
    // Flood across each edge the disk reaches. Sampling the centre and rim alone
    // misses slivers at corners, especially across cube faces.
    const forge::DVec3 centre{x,0,z};
    std::vector<forge::Tile> todo{forge::tile_at(trip.frame.to_ecef(centre),forge::kChunkLevel)};
    std::set<uint64_t> visited;
    constexpr int corners[][2]={{0,0},{1,0},{1,1},{0,1}};
    constexpr int step[][2]={{0,-1},{1,0},{0,1},{-1,0}};
    while (!todo.empty()) {
        auto t=todo.back();
        todo.pop_back();
        const auto key=forge::tile_key(t);
        if (!visited.insert(key).second) continue;
        if (!trip.clusters.contains(key)) return false;
        forge::DVec3 p[4];
        for (int i=0;i<4;++i) {
            auto c=forge::tile_corner(t,corners[i][0],corners[i][1],forge::kChunkLevel);
            p[i]=play::flattened(trip.frame.to_local(forge::lattice_ecef(c,0)));
        }
        for (int i=0;i<4;++i) {
            double u;
            forge::Tile next;
            // Conservative margin for elevation and edge curvature in the local projection.
            if (play::point_gap(centre,p[i],p[(i+1)%4],u)<=radius+2 &&
                forge::tile_neighbor(t,step[i][0],step[i][1],next)) todo.push_back(next);
        }
    }
    return true;
}

double Expedition::GroundView::ground(double x,double z) const {
    const double y=trip.groundY(x,z);
    RayHit hit;
    if (trip.physics.raycast({x,y+4,z},{0,-8,0},hit,false) && hit.user>>48==0x5746) return hit.point.y;
    return y;
}

play::Habitat Expedition::GroundView::habitat(double x,double z) const {
    const auto* h=trip.nature.field(x,z);
    return {h[0]/255.,h[1]/255.,h[2]/255.,h[3]/255.};
}

std::vector<play::Trunk> Expedition::GroundView::trunks(double x,double z,double radius) const {
    std::vector<play::Trunk> out;
    for (const auto& [_,cl]:trip.clusters) {
        if (std::hypot(cl.center.x-x,cl.center.z-z)>radius+190) continue;
        for (const auto& site:cl.sites) {
            const auto p=trip.frame.to_local(site.anchor.ecef);
            if (std::abs(p.x-x)>radius || std::hypot(p.x-x,p.z-z)>radius ||
                trip.sim.state_of(site.key())!=play::TreeState::Standing) continue;
            const auto& d=site.dims;
            out.push_back({site.key(),p,d.base_diameter_mm*.0005,d.height_mm*.001,d.bole_mm*.001,d.crown_radius_mm*.001});
        }
    }
    return out;
}

std::vector<play::Boulder> Expedition::GroundView::boulders(double x,double z,double radius) const {
    std::vector<play::Boulder> out;
    for (const auto& [key,cl]:trip.clusters) for (const auto& rock:cl.rocks) {
        if (rock.strikes>=4 || std::hypot(rock.p.x-x,rock.p.z-z)>radius) continue;
        const auto at=fieldPoint(rock.p+DVec3(rock.up)*(.06*rock.scale));
        auto s=play::spot(at);
        out.push_back({key ^ (uint64_t(uint32_t(s.x))<<32) ^ uint32_t(s.z),at,.60*rock.scale});
    }
    return out;
}

bool Expedition::GroundView::blocked(const forge::DVec3& a,const forge::DVec3& b) const {
    RayHit hit;
    const auto ray=localPoint(b-a);
    return length(ray)>.08 && trip.physics.raycast(localPoint(a),Vec3(ray),hit,false) &&
           hit.distance+.08<length(ray);
}

bool Expedition::GroundView::sheltered(const forge::DVec3& p) const {
    for (const auto& hut:trip.huts) {
        auto v=Quat::yaw(-hut.turn*kPi/4).rotate(Vec3(localPoint(p)-hut.p));
        if (std::abs(v.x)<1.48 && std::abs(v.z)<1.48 && v.y>-.35 && v.y<2.3) return true;
    }
    return false;
}

// Census of full, pinned nodes. Enumerate actual owner tiles, including the
// interior of the disk, independently of the short-range interaction query.
TripJson Expedition::survey() const {
    play::ForageConfig config{cfg.world_seed,1,[&](auto p) {
        auto a=local(p);
        return terrain.habitat(a.x,a.z);
    },session->rules().forage};
    TripJson result;
    for (const auto& [key,_]:clusters) {
        forge::Tile tile;
        if (!forge::tile_from_key(key,tile)) continue;
        auto center=local(forge::tile_center_ecef(tile));
        if (std::hypot(center.x,center.z)>290) continue;
        for (const auto& node:play::tile_nodes(tile,config,ground)) {
            auto p=local(node.root);
            const double distance=std::hypot(p.x,p.z);
            for (int r:{25,50,100}) if (distance<=r) {
                auto& stats=result[std::to_string(r)][config.rules.of(node.kind).name];
                if (stats.is_null()) stats=TripJson::object();
                stats["sites"]=stats.value("sites",0)+1;
                stats["units"]=stats.value("units",0)+node.full;
                stats["nearest_m"]=std::min(stats.value("nearest_m",1e6),distance);
            }
        }
    }
    result["complete"]=terrain.ready(0,0,100);
    return result;
}
} // namespace bm
