#include "app/SeaState.hpp"
#include "app/Expedition.hpp"
#include "forge/gameplay/Snowpack.hpp"
#include "forge/gameplay/WaterPatch.hpp"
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
        exclude.insert(exclude.end(),campBodies.begin(),campBodies.end());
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
        // Full snow extends over every terrain tile. Only the detailed contact mesh
        // replaces the centre, with the outside two rows tucked under that surface.
        const float blend=std::clamp((4.f-std::max(std::abs(x),std::abs(z)))*4.f,0.f,1.f);
        const float depth=float(snowDepth(wx,wz))*blend;
        // Bury the edge and cleared areas just below the unmodified base.
        const float y=snowGround[k]+(depth<.003f?-.012f:depth);
        surface.vertices[k]={x,y,z};
        auto& v=mesh.vertices[k];
        v={x,y,z,0,1,0,1,0,0,1,.5f+float(wx)/4096,.5f+float(wz)/4096};
        if (std::max(std::abs(snowOrigin.x),std::abs(snowOrigin.z))>1800) {
            auto h=nature.field(wx,wz);
            v.u=h[0]/255.f;v.v=h[1]/255.f;v.tw=1+h[2]/255.f;
        }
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
    const auto lake=trip.initialBasin(x,z);
    const double bed=lake.depth>0?std::min(y,lake.surface-lake.depth):y;
    return bed+(trip.session?play::earth_height(trip.session->state().earth,x,z):0.);
}

double Expedition::GroundView::initial_water_depth(double x,double z) const {
    return trip.biome=="Ice" ? 0. : trip.initialBasin(x,z).depth;
}

bool Expedition::GroundView::open_basin(double x,double z) const {
    const auto b=trip.nature.shelf.available() && trip.nature.coastDistance(x,z)>-80.
        ? trip.basin(x,z) : trip.initialBasin(x,z);
    if (trip.session && !trip.session->state().earth.empty())
        return trip.biome!="Ice" && trip.basin(x,z).depth>0 && trip.basin(x,z).surface>=ground(x,z);
    return trip.biome!="Ice" && b.depth>0 && b.surface>=ground(x,z);
}

play::Habitat Expedition::GroundView::habitat(double x,double z) const {
    const auto* h=trip.nature.field(x,z);
    play::Habitat result{h[0]/255.,h[1]/255.,h[2]/255.,std::max(h[3]/255.,trip.streamMask(x,z))};
    // The 4 m habitat samples are coarser than the drawn shore. Keep a damp
    // bank, but never offer open water on the dry side of its actual contour.
    if (trip.session && !trip.session->state().earth.empty() && trip.basin(x,z).depth>.01)
        result.water=1.;
    if (result.water>=play::kWaterEdge && trip.basin(x,z).depth<=0) result.water=.13;
    if (trip.nature.shelf.available() && trip.nature.coastDistance(x,z)>-80. &&
        trip.basin(x,z).depth>.01) result.water=1.;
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
        if (tree.state==play::TreeState::Standing || trip.stumpGone(id)) continue;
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
        if (std::hypot(rock.p.x-x,rock.p.z-z)>radius+rock.scale*.07) continue;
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

// Trees, rocks, stumps, walls, timber, camps: anything with a body stops a rope, whatever it is.
bool Expedition::GroundView::push_out(const forge::DVec3& a,const forge::DVec3& b,double radius,forge::DVec3& out) const {
    Vec3 way;
    if (!trip.physics.push_out(localPoint(a),localPoint(b),float(radius),way,0x5746ull<<48)) return false;
    out={way.x,way.y,way.z};
    return true;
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
        return forageHabitat(a.x,a.z);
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
    // Round only degree-two nodes. Sources, forks and mouths stay on the routing grid.
    std::map<int,int> incoming;
    for (int i=0;i<total;++i) {
        if (down[i]<0 || area[i]*64<(biome=="Desert"?2000000:250000)) continue;
        if (play::flat_length(at(i))>boundary+240) continue;
        streamBeds.emplace(i,down[i]);
        if (!incoming.emplace(down[i],i).second) incoming[down[i]]=-1;
    }
    // Union the channel capsules before triangulating. Each half-metre square
    // owns two triangles, even at tributaries. One extra halo serves bank queries.
    constexpr int stride=8192;
    std::unordered_map<int,forge::DVec3> flow;
    // Sample in landing coordinates so the two banks erode independently.
    // Reuse each half-metre sample across overlapping sweeps and confluences.
    auto variation=[](double x,double z) {
        const auto ix=int(std::floor(x)),iz=int(std::floor(z));
        auto sample=[](int i,int j) {
            uint32_t h=uint32_t(i)*0x9e3779b9u+uint32_t(j)*0x85ebca6bu+0x6215u;
            h^=h>>16; h*=0x7feb352du; h^=h>>15; h*=0x846ca68bu; h^=h>>16;
            return double(h)/2147483648.-1.;
        };
        auto smooth=[](double t){return t*t*(3-2*t);};
        const double u=smooth(x-ix),v=smooth(z-iz);
        return (1-v)*((1-u)*sample(ix,iz)+u*sample(ix+1,iz))+
               v*((1-u)*sample(ix,iz+1)+u*sample(ix+1,iz+1));
    };
    std::unordered_map<int,float> erosion;
    double width=.9;
    auto sweep=[&](forge::DVec3 a,forge::DVec3 b) {
        for (int z=int(std::floor(2*std::min(a.z,b.z)))-11;z<=2*std::max(a.z,b.z)+11;++z)
            for (int x=int(std::floor(2*std::min(a.x,b.x)))-11;x<=2*std::max(a.x,b.x)+11;++x) {
                double u;
                const double gap=play::point_gap({x*.5,0,z*.5},a,b,u);
                if (gap>width+3.35) continue;
                auto [patch,fresh]=erosion.try_emplace((z+4096)*stride+x+4096,0.f);
                if (fresh) patch->second=float(.66*variation(x/15.,z/15.)+
                    .48*variation((x+z*.36)/5.3,(z-x*.36)/5.3)+.19*variation(x/2.4,z/2.4));
                const double bank=std::clamp(double(patch->second),-.36*width,.82);
                float d=float(gap-width-bank);
                if (d>2.5f) continue;
                auto [it,added]=streamDistance.try_emplace((z+4096)*stride+x+4096,d);
                if (added || d<it->second) {
                    it->second=d;
                    if (renderer && d<0) flow[it->first]=forge::normalize(b-a);
                }
            }
    };
    for (auto [i,j]:streamBeds) {
        auto bend=[&](int node) {
            auto p=at(node);
            if (incoming.contains(node) && incoming.at(node)>=0 && streamBeds.contains(node)) {
                p.x+=1.45*variation(p.x/12.+31.,p.z/12.);
                p.z+=1.45*variation(p.x/12.,p.z/12.-19.);
            }
            return p;
        };
        const auto a=bend(i), b=bend(j), mid=(a+b)*.5;
        const auto slope=std::abs(mm[i]-mm[j])*.001/length(b-a);
        width=std::clamp(1.18+.48*std::log(std::max(1.,area[i]*64./250000.))-.6*slope,.93,2.64);
        if (play::flat_length(mid)<boundary-1) waterSources.push_back(mid);
        if (!incoming.contains(i) || incoming.at(i)<0) sweep(a,mid);
        else {
            auto p=(bend(incoming.at(i))+a)*.5;
            const auto start=p;
            for (int k=1;k<=6;++k) {
                double t=k/6., v=1-t;
                const auto next=start*(v*v)+a*(2*t*v)+mid*(t*t);
                sweep(p,next);
                p=next;
            }
        }
        if (!streamBeds.contains(j) || incoming.at(j)<0) sweep(mid,b);
    }
    if (!renderer) return;
    MeshData mesh;
    std::unordered_map<uint64_t,uint32_t> cache;
    auto vertex=[&](int i,int j) {
        if (j<i) std::swap(i,j);
        auto [it,added]=cache.try_emplace((uint64_t(i)<<32)|uint32_t(j),uint32_t(mesh.vertices.size()));
        if (!added) return it->second;
        const float d=streamDistance.at(i);
        const double t=i==j?0.:d/(d-streamDistance.at(j));
        const float x=float((i%stride-4096+(j%stride-i%stride)*t)*.5);
        const float z=float((i/stride-4096+(j/stride-i/stride)*t)*.5);
        Vec3 v{x,height(x,z),z};
        float shade=i==j?std::clamp(.16f-.64f*d,.16f,.74f):.16f;
        const auto dir=flow.at(d<0?i:j);
        mesh.vertices.push_back({x,v.y,z,0,1,0,float(dir.x),0,float(dir.z),1,shade,0});
        mesh.bounds.add(v);
        mesh.radius=std::max(mesh.radius,length(v));
        return it->second;
    };
    auto clip=[&](int a,int b,int c) {
        uint32_t polygon[4];
        int count=0,prev=c;
        for (int k:{a,b,c}) {
            bool wet=streamDistance.at(k)<0;
            if (wet!=(streamDistance.at(prev)<0)) polygon[count++]=vertex(prev,k);
            if (wet) polygon[count++]=vertex(k,k);
            prev=k;
        }
        for (int j=2;j<count;++j) mesh.indices.insert(mesh.indices.end(),{polygon[0],polygon[j-1],polygon[j]});
    };
    for (auto [i,d]:streamDistance) if (d<1.45f && streamDistance.contains(i+stride) &&
        streamDistance.contains(i+stride+1) && streamDistance.contains(i+1)) {
        clip(i,i+stride,i+stride+1);
        clip(i,i+stride+1,i+1);
    }
    if (!mesh.indices.empty()) {
        mesh.material_slots={0};
        mesh.lods.push_back({0,{{0,unsigned(mesh.indices.size())}}});
        streams=renderer->create_mesh(mesh,"Headwater channels");
        const float rgba[4]={.018f,.081f,.101f,.94f};
        liquid=renderer->create_water_material(rgba);
    }
}

// Legacy journal checks regenerate harvested nodes from the original straight
// links. Keep this input stable even where today's water rounds a bend.
play::Habitat Expedition::forageHabitat(double x,double z) const {
    auto h=terrain.habitat(x,z);
    if (streamBeds.empty()) return h;
    h.water=nature.field(x,z)[3]/255.;
    int i=int(std::round(x/8))+256,j=int(std::round(z/8))+256;
    for (int a=j-1;a<=j+1;++a) for (int b=i-1;b<=i+1;++b) {
        auto it=streamBeds.find(a*513+b);
        if (it==streamBeds.end()) continue;
        int k=it->second;
        double u;
        auto d=play::point_gap({x,0,z},{(b-256)*8.,0,(a-256)*8.},{(k%513-256)*8.,0,(k/513-256)*8.},u);
        if (d<=.9) h.water=1;
        else if (d<2.9) h.water=std::max(h.water,.13);
    }
    return h;
}

double Expedition::streamBank(double x,double z) const {
    if (std::max(std::abs(x),std::abs(z))>=2047) return 2.5;
    const int i=int(std::floor(2*x)), j=int(std::floor(2*z));
    const int key=(j+4096)*8192+i+4096;
    auto sample=[&](int k) {
        auto it=streamDistance.find(k);
        return it==streamDistance.end()?2.5f:it->second;
    };
    const double u=2*x-i,v=2*z-j;
    return (1-std::max(u,v))*sample(key)+std::min(u,v)*sample(key+8193)+
        std::abs(u-v)*sample(key+(u>v?1:8192));
}

Vec3 Expedition::surfaceCurrent(double x,double z) const {
    if (!nature.shelf.available()) return {};
    const double distance=nature.coastDistance(x,z);
    if (distance < -80.) return {};
    // Horizontal orbital motion reverses with the trough. The local shore
    // distance gradient points offshore so the crest carries swimmers inland.
    const double dx=nature.coastDistance(x-2,z)-nature.coastDistance(x+2,z);
    const double dz=nature.coastDistance(x,z-2)-nature.coastDistance(x,z+2);
    const auto c=nature.shelf.sample(x,z,distance);
    const float wave=oceanSwell(float(distance),CoastalShelf::phase(nature.coastTick),float(x),float(z),
        float(nature.shelf.tide(nature.coastTick+nature.tidePreview)-c.bed));
    return Vec3{float(dx),0,float(dz)}*(1.18f*wave/float(std::max(1.,std::hypot(dx,dz))));
}

WorldForgeNature::Basin Expedition::basin(double x,double z) const {
    auto water=initialBasin(x,z);
    if (nature.shelf.available() && nature.coastDistance(x,z)>-80.) {
        const auto sea=nature.coastalBasin(x,z,nature.coastTick);
        if (nature.coastDistance(x,z)>-12. || sea.depth>water.depth) water=sea;
    }
    if (!session) return water;
    const auto& earth=session->state().earth;
    if (!earth.empty()) water.surface+=play::earth_height(earth,x,z);
    const auto& sources=session->state().sources;
    if (auto it=sources.find(play::water_cell(x,z));it!=sources.end()) {
        const auto& stock=it->second;
        if (!stock.initial && water.depth<=0) {
            water.depth=play::water_depth(stock.ml);
            water.surface=terrain.ground(x,z)+water.depth;
            return water;
        }
        const double bed=water.surface-water.depth;
        water.depth=stock.ml?std::max(0.,water.depth+play::water_depth(stock.ml-stock.initial)):0.;
        water.surface=bed+water.depth;
    }
    return water;
}

WorldForgeNature::Basin Expedition::initialBasin(double x,double z) const {
    auto water=nature.basin(x,z);
    if (streamDistance.empty() || water.depth>0) return water;
    const auto inset=-streamBank(x,z);
    if (inset<=0) return water;
    // Grid lake levels and stream vertices sample the same DEM with different render bias.
    water.surface-=.055;
    water.depth=.085+std::min(1.32,inset*(.40+.14*std::min(inset,1.)));
    return water;
}

double Expedition::streamMask(double x,double z) const {
    if (streamDistance.empty()) return 0;
    const auto d=streamBank(x,z);
    return d<=0?1:d<2?.13:0;
}
} // namespace bm
