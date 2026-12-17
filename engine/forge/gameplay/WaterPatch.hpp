#pragma once
#include "forge/gameplay/FieldState.hpp"
#include <cmath>

namespace forge::play {
inline WaterCell water_cell(double x,double z) {
    return {int32_t(std::floor(x*4)),int32_t(std::floor(z*4))};
}
inline DVec3 water_centre(WaterCell k) {
    return {k.first*.25+.125,0,k.second*.25+.125};
}
inline int surface_ml(const SurfaceWater& water,WaterCell k) {
    const auto it=water.find(k);
    return it==water.end()?0:it->second;
}
inline double water_depth(int ml) { return ml/62500.; }

inline WaterStock source_stock(const FieldWorld& world,const FieldState& s,WaterCell key) {
    if (auto it=s.sources.find(key);it!=s.sources.end()) return it->second;
    const auto p=water_centre(key);
    const double depth=world.initial_water_depth(p.x,p.z);
    if (!std::isfinite(depth) || depth<=0 || depth>12000.) return {};
    const int ml=int(std::lround(depth*62500.));
    return {ml,ml};
}

// Use the same contact footprint in both directions. A shoreline triangle
// can be wet directly under the rim even when the cell centre is on land.
inline auto source_contacts(const FieldWorld& world,DVec3 at) {
    const auto [x,z]=water_cell(at.x,at.z);
    std::vector<std::pair<double,WaterCell>> cells;
    if (!world.open_basin(at.x,at.z)) return cells;
    for (int i=x-1;i<=x+1;++i) for (int j=z-1;j<=z+1;++j) {
        const WaterCell key{i,j};
        const double gap=flat_length(water_centre(key)-at);
        if (gap<=.35) cells.emplace_back(gap,key);
    }
    std::sort(cells.begin(),cells.end());
    return cells;
}

inline bool return_source(const FieldWorld& world,const FieldState& s,DVec3 at,Change& c) {
    for (auto [_,key]:source_contacts(world,at)) {
        const auto stock=source_stock(world,s,key);
        if (!stock.initial || stock.ml>kMaxSourceMl-250) continue;
        c.source_water={{key.first,key.second,stock.ml,stock.ml+250}};
        return true;
    }
    return false;
}

// Sample the submerged footprint, nearest first. A partial final portion stays
// in the waterway. Replaying this transfer never needs to sample the terrain.
inline int draw_source(const FieldWorld& world,const FieldState& s,DVec3 at,int units,
                       std::vector<WaterTransfer>& changes) {
    changes.clear();
    if (units<=0) return 0;
    int taken=0;
    const int limit=250*std::min(units,1000);
    for (auto [_,key]:source_contacts(world,at)) {
        const int ml=source_stock(world,s,key).ml;
        if (!ml) continue;
        const int n=std::min(ml,limit-taken);
        changes.push_back({key.first,key.second,ml,ml-n});
        taken+=n;
        if (taken==limit) break;
    }
    for (int left=taken%250;left;) {
        auto& d=changes.back();
        const int n=std::min(left,d.before-d.after);
        d.after+=n;
        left-=n;
        if (d.after==d.before) changes.pop_back();
    }
    std::sort(changes.begin(),changes.end(),[](const auto& a,const auto& b){
        return WaterCell{a.x,a.z}<WaterCell{b.x,b.z};
    });
    return taken/250;
}

// Edges between adjacent cell centres crossed by built timber. Only continuous
// material from the bed up holds water. A raised deck leaves an open passage.
using WaterEdge=std::pair<WaterCell,WaterCell>;
using WaterWalls=std::map<WaterEdge,std::vector<std::pair<double,double>>>;
inline WaterWalls water_walls(const std::map<uint32_t,Member>& members,DVec3 feet) {
    WaterWalls walls;
    for (const auto& [_,m]:members) {
        const auto a=metres(m.a),b=metres(m.b),d=b-a;
        if (flat_length((a+b)*.5-feet)>19.+flat_length(d)*.5) continue;
        const double r=half_thickness(m.timber);
        if (r<=0) continue;
        auto cross=[&](bool alongX) {
            const double u=alongX?a.x:a.z,du=alongX?d.x:d.z;
            if (std::abs(du)<.001) return;
            const int begin=int(std::ceil(std::min(u,u+du)*4-.5));
            const int end=int(std::floor(std::max(u,u+du)*4-.5));
            for (int i=begin;i<=end;++i) {
                const double t=((i+.5)*.25-u)/du;
                const auto p=a+d*t;
                if (flat_length(p-feet)>18.5) continue;
                const int j=int(std::floor((alongX?p.z:p.x)*4-.5));
                WaterEdge e=alongX?WaterEdge{{i,j},{i,j+1}}:WaterEdge{{j,i},{j+1,i}};
                walls[e].emplace_back(p.y-r,p.y+r);
            }
        };
        cross(true);
        cross(false);
    }
    for (auto& [_,spans]:walls) std::sort(spans.begin(),spans.end());
    return walls;
}
inline double barrier_head(const WaterWalls& walls,WaterCell a,WaterCell b,double bed) {
    if (b<a) std::swap(a,b);
    auto it=walls.find({a,b});
    if (it==walls.end()) return bed;
    for (const auto& [lo,hi]:it->second) {
        if (lo>bed+.004) break;
        bed=std::max(bed,hi);
    }
    return bed;
}

// Mean height of the two triangular halves, integrated over the whole wet cell.
inline double bed_shift(const EarthMap& m,WaterCell k) {
    if (m.empty()) return 0;
    auto [x,z]=k;
    return (.08/6)*(2*earth_steps(m,x,z)+2*earth_steps(m,x+1,z+1)
                   +earth_steps(m,x+1,z)+earth_steps(m,x,z+1));
}
// Local drawdown is a perturbation of the original water profile. Equalise
// differences in displacement, preserving the background grade of a reach.
// Each shared face is visited once. With at most four faces, 1/6 damps the
// disturbance without filling a hole instantly or overshooting on flat water.
inline std::vector<WaterTransfer> level_sources(const FieldWorld& world,const FieldState& s,
                                                 DVec3 feet,const WaterWalls& walls={}) {
    std::map<WaterCell,WaterStock> stock;
    std::map<WaterCell,int> delta;
    auto sample=[&](WaterCell k) {
        auto [it,added]=stock.try_emplace(k);
        if (added) it->second=source_stock(world,s,k);
        return it->second;
    };
    const int west=int(std::floor((feet.x-18.)*4)),east=int(std::floor((feet.x+18.)*4));
    std::map<WaterCell,bool> loaded;
    // Wake the four incident cells even before the first withdrawal from a stream.
    std::map<WaterCell,WaterStock> active;
    for (auto i=s.sources.lower_bound({west,INT32_MIN});i!=s.sources.end() && i->first.first<=east;++i)
        if (i->second.ml!=i->second.initial) active.insert(*i);
    for (auto i=s.earth.lower_bound({west,INT32_MIN});i!=s.earth.end() && i->first.first<=east+1;++i) {
        auto [x,z]=i->first;
        if (!i->second.steps() || std::abs(z*.25-feet.z)>19.) continue;
        for (int a:{x-1,x}) for (int b:{z-1,z}) active.try_emplace({a,b},sample({a,b}));
    }
    for (auto it=active.begin();it!=active.end();++it) {
        const auto& [key,v]=*it;
        const double shift=bed_shift(s.earth,key);
        const auto p=water_centre(key);
        if (flat_length(p-feet)>18.) continue;
        const WaterCell tile{int(std::floor(p.x/4)),int(std::floor(p.z/4))};
        auto [ready,fresh]=loaded.try_emplace(tile);
        if (fresh) ready->second=world.ready(tile.first*4.+2,tile.second*4.+2,3.25);
        if (!ready->second) continue;
        for (auto [dx,dz]:{WaterCell{1,0},{-1,0},{0,1},{0,-1}}) {
            const WaterCell other{key.first+dx,key.second+dz};
            const auto q=water_centre(other);
            if (flat_length(q-feet)>18. || flat_length(q)>kTravel) continue;
            const auto u=sample(other);
            if (other<key && active.contains(other)) continue;
            const double next=bed_shift(s.earth,other);
            int diff=(v.ml-v.initial)-(u.ml-u.initial)+int(std::lround((shift-next)*62500));
            if (!v.initial || !u.initial) {
                // Only a dug bank can extend the natural wet footprint. An infilled
                // trench still drains its existing stock, even at zero displacement.
                if ((!v.initial && !v.ml && shift>=0) || (!u.initial && !u.ml && next>=0)) continue;
                if (!v.ml && !u.ml) continue;
                diff=v.ml-u.ml+int(std::lround((world.ground(p.x,p.z)-world.ground(q.x,q.z))*62500));
                if ((!v.initial && shift>=0 && diff<0) || (!u.initial && next>=0 && diff>0)) continue;
            }
            if (std::abs(diff)<6) continue;
            const auto a=diff>0?key:other,b=diff>0?other:key;
            const auto src=sample(a),dst=sample(b);
            int flux=std::min({std::abs(diff)/6,src.ml+std::min(0,delta[a]),
                               kMaxSourceMl-dst.ml-std::max(0,delta[b])});
            if (!walls.empty()) {
                const auto centre=water_centre(a);
                const double bed=world.ground(centre.x,centre.z);
                const double crest=barrier_head(walls,a,b,bed);
                if (crest>bed) flux=std::min(flux,src.ml-int(std::min(12000.,crest-bed)*62500.));
            }
            if (flux<=0) continue;
            delta[a]-=flux;
            delta[b]+=flux;
        }
        if (delta.size()>=1016) break;
    }
    std::vector<WaterTransfer> changes;
    for (const auto& [k,d]:delta) if (d) {
        const int before=stock.at(k).ml;
        changes.push_back({k.first,k.second,before,before+d});
    }
    return changes;
}

// One conservative relaxation pass. A bed-height difference of 1 m is 62500 ml
// of head on a 25 cm square. Read all heads before applying the signed fluxes.
inline std::vector<WaterDelta> runoff(const FieldWorld& world,const SurfaceWater& water,DVec3 feet,const WaterWalls& walls={}) {
    std::map<WaterCell,int> delta;
    std::map<WaterCell,double> bed;
    auto head=[&](WaterCell k) {
        auto [it,fresh]=bed.try_emplace(k);
        const auto p=water_centre(k);
        if (fresh) it->second=world.ground(p.x,p.z)*62500.;
        return it->second+surface_ml(water,k);
    };
    std::map<WaterCell,bool> loaded;
    for (auto [k,ml]:water) {
        if (ml<=32) continue;
        const auto p=water_centre(k);
        if (flat_length(p-feet)>18.) continue;
        const WaterCell tile{int(std::floor(p.x/4)),int(std::floor(p.z/4))};
        auto [ready,fresh]=loaded.try_emplace(tile);
        if (fresh) ready->second=world.ready(tile.first*4.+2,tile.second*4.+2,3.25);
        if (!ready->second) continue;
        int remaining=ml-32; // shallow film held in surface roughness
        for (auto [dx,dz]:{WaterCell{1,0},{-1,0},{0,1},{0,-1}}) {
            const WaterCell other{k.first+dx,k.second+dz};
            if (flat_length(water_centre(other))>kTravel) continue;
            const double source=head(k),dest=head(other);
            if (source-dest<8 || !remaining) continue;
            double diff=source-dest;
            if (!walls.empty()) {
                const double floor=(bed.at(k)+bed.at(other))/125000.;
                const double crest=barrier_head(walls,k,other,floor);
                if (crest>floor) diff=source-std::max(dest,crest*62500.);
                if (diff<8) continue;
            }
            const int flux=std::min({remaining,(ml+3)/4,int(std::min(diff*.20,62500.)),
                62500-surface_ml(water,other)-std::max(0,delta[other])});
            if (flux<=0) continue;
            delta[k]-=flux;
            delta[other]+=flux;
            remaining-=flux;
        }
        if (delta.size()>1000) break;
    }
    std::vector<WaterDelta> result;
    size_t count=water.size();
    for (auto [k,d]:delta) if (d) {
        if (!water.contains(k)) ++count;
        result.push_back({k.first,k.second,d});
    }
    if (count>8192) result.clear();
    return result;
}

// A scoop has finite reach. Never create a portion out of a thin wet film.
inline std::vector<WaterDelta> scoop_patch(const SurfaceWater& water,DVec3 at,int portions=1) {
    std::vector<WaterDelta> result;
    if (water.empty() || portions<=0) return result;
    int need=250*std::min(portions,1000);
    const auto [x,z]=water_cell(at.x,at.z);
    for (int dx=-1;dx<=1;++dx) for (int dz=-1;dz<=1;++dz) {
        WaterCell k{x+dx,z+dz};
        if (flat_length(water_centre(k)-at)>.35) continue;
        const int ml=std::min(need,surface_ml(water,k)-32);
        if (ml<=0) continue;
        result.push_back({k.first,k.second,-ml});
        need-=ml;
        if (!need) return result;
    }
    // Fill as many complete 250 ml portions as there are, leaving the
    // remainder in the pool rather than rounding it up or throwing it away.
    for (int left=(250-need%250)%250;left>0 && !result.empty();) {
        auto& d=result.back();
        const int back=std::min(-d.ml,left);
        d.ml+=back;
        left-=back;
        if (!d.ml) result.pop_back();
    }
    return result;
}
inline int portions_in(const std::vector<WaterDelta>& delta) {
    int ml=0;
    for (auto d:delta) ml-=d.ml;
    return ml/250;
}
// Storage and infiltration for the top layer of a 25 cm square. These are
// gameplay parameters, not measured soil profiles. Saturated ground rejects
// more water until a loss makes room in that same cell.
inline int soil_capacity(Habitat h) { return h.rock>.7?75:h.beach>.45?750:1875; }
inline bool damp_ground(const FieldWorld& world,const FieldState& s,DVec3 p,int threshold) {
    const auto key=water_cell(p.x,p.z);
    if (surface_ml(s.surface_water,key)>=threshold) return true;
    const auto it=s.moisture.find(key);
    if (it==s.moisture.end()) return false;
    const auto centre=water_centre(key);
    const int cap=soil_capacity(world.habitat(centre.x,centre.z));
    return it->second.soil*4>=cap*(threshold>=500?4:3);
}
inline int soak_amount(Habitat h,int soil,int available) {
    if (h.water>=kWaterEdge) return 0;
    const int rate=h.rock>.7?1:h.beach>.45?9:4;
    return std::min({rate,std::max(0,soil_capacity(h)-soil),available});
}

// First closed, vertical water cycle. Weather gates transfers but cannot
// introduce unaccounted rainfall. Only condensed local vapour can fall.
inline std::vector<MoistureDelta> moisture_cycle(const FieldWorld& world,const FieldState& s,
                                                DVec3 feet,Weather sky,int64_t tick) {
    std::vector<MoistureDelta> out;
    std::set<WaterCell> active;
    auto collect=[&](const auto& cells) {
        const int west=int(std::floor((feet.x-18.)*4)),east=int(std::floor((feet.x+18.)*4));
        for (auto it=cells.lower_bound({west,INT32_MIN});it!=cells.end() && it->first.first<=east;++it)
            if (flat_length(water_centre(it->first)-feet)<=18.) active.insert(it->first);
    };
    collect(s.surface_water);
    collect(s.moisture);
    if (active.empty()) return out;
    auto it=active.begin();
    std::advance(it,(tick/600*1024)%active.size());
    auto wet=s.surface_water.size();
    for (size_t n=0;n<std::min<size_t>(active.size(),1024);++n) {
        const auto key=*it;
        if (++it==active.end()) it=active.begin();
        const auto p=water_centre(key);
        const auto h=world.habitat(p.x,p.z);
        const auto m=s.moisture.contains(key)?s.moisture.at(key):Moisture{};
        const int surface=surface_ml(s.surface_water,key);
        const int soak=soak_amount(h,m.soil,surface);
        int vapour=0,condense=0,rain=0;
        const bool warm=sky.temperature>0;
        if (warm && sky.rain_pct==0 && sky.cloud_pct<65 && m.vapour<62500 && (surface>soak || m.soil>0)) {
            if (!world.sheltered(on_ground(world,p.x,p.z))) vapour=sky.temperature>240 && sky.cloud_pct<30?2:1;
            vapour=std::min({vapour,62500-m.vapour,surface-soak+m.soil});
        }
        if (sky.cloud_pct>=65 || sky.rain_pct>0) condense=std::min({m.vapour,62500-m.cloud,4});
        if (warm && sky.rain_pct>0 && m.cloud && (surface || wet<8192) &&
            !world.sheltered(on_ground(world,p.x,p.z))) {
            rain=std::min({m.cloud,62500-surface,1+sky.rain_pct/10});
            if (rain && !surface) ++wet;
        }
        const int soilLoss=std::max(0,vapour-(surface-soak));
        MoistureDelta d{key.first,key.second,soak-soilLoss,vapour-condense,condense-rain};
        if (d.soil || d.vapour || d.cloud) out.push_back(d);
    }
    std::sort(out.begin(),out.end(),[](auto a,auto b){return WaterCell{a.x,a.z}<WaterCell{b.x,b.z};});
    return out;
}
}
