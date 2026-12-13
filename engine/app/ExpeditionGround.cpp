#include "app/Expedition.hpp"
#include "forge/gameplay/Snowpack.hpp"
#include "gameplay/Game.hpp"
#include <queue>
#include <cstring>

namespace bm {
namespace play = forge::play;
namespace {
DVec3 localPoint(forge::DVec3 p) { return {p.x,p.y,p.z}; }
forge::DVec3 fieldPoint(DVec3 p) { return {p.x,p.y,p.z}; }
}

double Expedition::snowDepth(double x,double z) const {
    play::Snowpack layer(snow.cover);
    for (unsigned i=0;i<snow.count;++i) {
        const auto& m=snow.marks[i];
        const double dx=x-m.x,dz=z-m.y;
        if (dx*dx+dz*dz>1.8) continue;
        const bool rake=m.z*m.z+m.w*m.w>2;
        const double scale=rake?.5:1.;
        layer.mark((dx*m.w-dz*m.z)*scale,(dx*m.z+dz*m.w)*scale,rake);
    }
    return layer.depth();
}

void Expedition::updateSnow(Game& game) {
    // A bounded, world-aligned patch with shared rendering and Jolt vertices.
    // Cache bare terrain between moves, independent of feet and loose timber.
    constexpr int n=65, half=n/2;
    constexpr float step=.125f;
    if (snow.cover<.02f) {
        if (snowBody!=~0u) physics.remove(snowBody);
        snowBody=~0u;
        snowGround.clear();
        surfaceCover=0;
        return;
    }
    const bool relocate=snowGround.empty() || std::hypot(feet.x-snowOrigin.x,feet.z-snowOrigin.z)>1.25;
    if (!relocate && !snowChanged && std::abs(surfaceCover-snow.cover)<.04f) return;
    if (relocate) {
        const DVec3 centre{std::round(feet.x),feet.y,std::round(feet.z)};
        std::vector<uint32_t> exclude=hutBodies;
        if (snowBody!=~0u) exclude.push_back(snowBody);
        for (auto& [_,id]:trunks) exclude.push_back(id);
        for (auto& [_,piece]:woodBodies) exclude.push_back(piece.body);
        for (auto& [_,cl]:clusters)
            for (auto& rock:cl.rocks) if (rock.body!=~0u) exclude.push_back(rock.body);
        std::vector<float> heights(n*n);
        for (int j=0;j<n;++j) for (int i=0;i<n;++i) {
            RayHit hit;
            auto from=centre+DVec3{(i-half)*step,16,(j-half)*step};
            if (!physics.raycast_static(from,{0,-32,0},hit,exclude)) return;
            heights[j*n+i]=float(hit.point.y-centre.y);
        }
        snowOrigin=centre;
        snowGround.swap(heights);
    }
    auto& mesh=snowData;
    if (mesh.indices.empty()) {
        mesh.vertices.resize(n*n);
        for (unsigned j=1;j<n;++j) for (unsigned i=1;i<n;++i) {
            unsigned k=j*n+i;
            mesh.indices.insert(mesh.indices.end(),{k-n-1,k-1,k,k-n-1,k,k-n});
        }
        mesh.material_slots={0};
        mesh.lods={{0,{{0,unsigned(mesh.indices.size())}}}};
        mesh.bounds.add({-4,-16,-4});
        mesh.bounds.add({4,16,4});
        mesh.radius=18;
    }
    CollisionData surface;
    surface.vertices.resize(n*n);
    surface.indices=mesh.indices;
    for (int j=0;j<n;++j) for (int i=0;i<n;++i) {
        const int k=j*n+i;
        const float x=(i-half)*step,z=(j-half)*step;
        const double wx=snowOrigin.x+x,wz=snowOrigin.z+z;
        const float blend=std::clamp(4.f-std::hypot(x,z),0.f,1.f);
        const float depth=float(snowDepth(wx,wz))*blend;
        // Bury the edge and cleared areas just below the unmodified base.
        const float y=snowGround[k]+(depth<.003f?-.012f:depth);
        surface.vertices[k]={x,y,z};
        mesh.vertices[k]={x,y,z,0,1,0,1,0,0,1,.5f+float(wx)/4096,.5f+float(wz)/4096};
    }
    for (int j=1;j<n-1;++j) for (int i=1;i<n-1;++i) {
        const int k=j*n+i;
        const auto& v=surface.vertices;
        const auto tx=normalize(v[k+1]-v[k-1]);
        const auto normal=normalize(cross(v[k+n]-v[k-n],tx));
        auto& p=mesh.vertices[k];
        p.nx=normal.x; p.ny=normal.y; p.nz=normal.z;
        p.tx=tx.x; p.ty=tx.y;
    }
    auto shape=PhysicsWorld::build_shape(surface);
    if (snowBody!=~0u) physics.remove(snowBody);
    snowBody=physics.add_static(shape,snowOrigin,{},.65f,snowTag);
    surfaceCover=snow.cover;
    snowChanged=false;
    uploadSnow=true;
    RayHit hit;
    if (physics.raycast(feet+DVec3{0,.42,0},{0,-.65f,0},hit,false) && hit.user==snowTag && hit.point.y>feet.y+.025) {
        feet.y=hit.point.y+.01;
        game.character().place(feet,game.character().yaw());
    }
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
    if (trip.physics.raycast({x,y+4,z},{0,-8,0},hit,false)) {
        if (hit.user>>48==0x5746) return hit.point.y;
        if (hit.user==snowTag && trip.physics.raycast_static({x,y+4,z},{0,-8,0},hit,{trip.snowBody})) return hit.point.y;
    }
    return y;
}

play::Habitat Expedition::GroundView::habitat(double x,double z) const {
    const auto* h=trip.nature.field(x,z);
    play::Habitat result{h[0]/255.,h[1]/255.,h[2]/255.,std::max(h[3]/255.,trip.streamMask(x,z))};
    if (trip.biome=="Ice") result.wood=0,result.rock=1,result.water=0;
    if (trip.biome=="Desert") result.wood*=.32,result.beach=std::max(.68,result.beach);
    if (trip.biome=="Tundra") result.wood*=.5;
    if (trip.biome=="Tropical forest") result.wood=std::min(.85,.18+result.wood);
    return result;
}

std::vector<play::Trunk> Expedition::GroundView::trunks(double x,double z,double radius) const {
    std::vector<play::Trunk> out;
    auto add=[&](const Site& site) {
        const auto p=trip.frame.to_local(site.anchor.ecef);
        if (std::abs(p.x-x)>radius || std::hypot(p.x-x,p.z-z)>radius ||
            trip.sim.state_of(site.key())!=play::TreeState::Standing) return;
        const auto& d=site.dims;
        out.push_back({site.key(),p,d.base_diameter_mm*.0005,d.height_mm*.001,d.bole_mm*.001,d.crown_radius_mm*.001});
    };
    for (size_t i=0;i<trip.matureTrees;++i) add(trip.plantings[i]);
    for (const auto& [_,cl]:trip.clusters) {
        if (std::hypot(cl.center.x-x,cl.center.z-z)>radius+190) continue;
        for (const auto& site:cl.sites) add(site);
    }
    return out;
}

std::vector<play::Stump> Expedition::GroundView::stumps(double x,double z,double radius) const {
    std::vector<play::Stump> out;
    const double high=trip.sim.rules().timber.cut_height_mm*.001;
    for (const auto& [id,tree]:trip.sim.records()) {
        if (tree.state==play::TreeState::Standing || trip.removedStumps.contains(id)) continue;
        auto p=trip.frame.to_local(tree.fall.pivot);
        if (std::hypot(p.x-x,p.z-z)>radius) continue;
        p.y-=high;
        out.push_back({id,p,tree.dims.base_diameter_mm*.0005,high});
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
             hit.user!=woodTag && hit.user!=snowTag && hit.user!=stumpTag && hit.distance+.08<length(ray);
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

// Stable streams from the checked landing grid. Only the field samples this
// overlay. The forest and its saved site keys always see the original mask.
void Expedition::drainage(const fs::path& dir,Renderer* renderer) {
    if (biome=="Ice") return;
    constexpr int n=513,total=n*n;
    auto raw=read_file(dir/"ground.i32",4*total);
    require(raw.size()==4*total,"Incomplete drainage grid");
    std::vector<int> mm(total),down(total,-1),area(total,1),order;
    std::memcpy(mm.data(),raw.data(),raw.size());
    std::vector<bool> seen(total);
    using Cell=std::pair<int,int>;
    std::priority_queue<Cell,std::vector<Cell>,std::greater<Cell>> q;
    auto visit=[&](int i,int parent,int height) {
        if (seen[i]) return;
        seen[i]=true;
        down[i]=parent;
        q.emplace(std::max(height,mm[i]),i);
    };
    for (int k=0;k<n;++k) for (int i:{k,total-1-k,k*n,(k+1)*n-1}) visit(i,-1,mm[i]);
    while (!q.empty()) {
        auto [z,i]=q.top();
        q.pop();
        order.push_back(i);
        for (int a=-1;a<=1;++a) for (int b=-1;b<=1;++b) {
            int row=i/n+a,col=i%n+b;
            if (row>=0 && row<n && col>=0 && col<n) visit(row*n+col,i,z);
        }
    }
    for (auto k=order.rbegin();k!=order.rend();++k)
        if (down[*k]>=0) area[down[*k]]+=area[*k];
    auto at=[](int k){return forge::DVec3{(k%513-256)*8.,0,(k/513-256)*8.};};
    auto height=[&](double x,double z) {
        double u=x/8+256,v=z/8+256;
        int col=int(u),row=int(v),k=row*n+col;
        u-=col;v-=row;
        return float(((1-u)*((1-v)*mm[k]+v*mm[k+n])+u*((1-v)*mm[k+1]+v*mm[k+n+1]))*.001
                   -(x*x+z*z)/12742000.+.085);
    };
    MeshData mesh;
    for (int i=0;i<total;++i) {
        if (down[i]<0 || area[i]*64<(biome=="Desert"?2000000:250000)) continue;
        auto a=at(i),b=at(down[i]);
        if (play::flat_length(a)>boundary+240) continue;
        if (play::flat_length(a)<boundary-1) waterSources.push_back(a);
        streamBeds.emplace(i,down[i]);
        if (!renderer) continue;
        auto t=forge::normalize(b-a);
        forge::DVec3 side{-t.z,0,t.x};
        for (int s=0;s<=10;++s) {
            auto mid=play::lerp3(a,b,s*.1)+t*(s==0?-.38:s==10?.38:0);
            for (int j=-1;j<=1;++j) {
                auto p=mid+side*(.9*j);
                Vec3 v{float(p.x),height(p.x,p.z),float(p.z)};
                mesh.vertices.push_back({v.x,v.y,v.z,0,1,0,1,0,0,1,j?.16f:.74f,0});
                mesh.bounds.add(v);
                mesh.radius=std::max(mesh.radius,length(v));
                if (s && j>-1) {
                    auto k=uint32_t(mesh.vertices.size()-1);
                    mesh.indices.insert(mesh.indices.end(),{k-4,k-3,k,k-4,k,k-1});
                }
            }
        }
    }
    if (!mesh.indices.empty()) {
        mesh.material_slots={0};
        mesh.lods.push_back({0,{{0,unsigned(mesh.indices.size())}}});
        streams=renderer->create_mesh(mesh,"Headwater channels");
        const float rgba[4]={.018f,.081f,.101f,.94f};
        liquid=renderer->create_water_material(rgba);
    }
}

double Expedition::streamMask(double x,double z) const {
    if (streamBeds.empty()) return 0;
    const int i=int(std::round(x/8))+256,j=int(std::round(z/8))+256;
    double wet=0;
    for (int a=j-1;a<=j+1;++a) for (int b=i-1;b<=i+1;++b) {
        auto it=streamBeds.find(a*513+b);
        if (it==streamBeds.end()) continue;
        int k=it->second;
        double u;
        auto d=play::point_gap({x,0,z},{(b-256)*8.,0,(a-256)*8.},{(k%513-256)*8.,0,(k/513-256)*8.},u);
        if (d<=.9) return 1;
        if (d<2.9) wet=.13;
    }
    return wet;
}
} // namespace bm
