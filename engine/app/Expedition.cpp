#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
#include "forge/gameplay/MapView.hpp"
#include "forge/geo/Hash.hpp"
#include "gameplay/Character.hpp"
#include <SDL3/SDL.h>
#include <algorithm>
#include <random>

namespace bm {
namespace play = forge::play;
namespace eco = forge::eco;
namespace {
DVec3 asLocal(forge::DVec3 p) { return {p.x,p.y,p.z}; }
play::Rules rules() {
    play::Rules r;
    // The actor holds a provenance ledger. Processed pieces are debited by volume.
    r.inventory_slots = 65536;
    return r;
}
double flat(DVec3 p) { return std::hypot(p.x,p.z); }
Quat alignUp(Vec3 axis) {
    return Quat::axis_angle(cross(Vec3{0,1,0},axis),std::acos(std::clamp(axis.y,-1.f,1.f)));
}
}

play::Uuid Expedition::Ids::make(std::uint64_t, std::int64_t) {
    using namespace std::chrono;
    static thread_local std::random_device gen;
    auto word = [] { return (std::uint64_t(gen())<<32)|gen(); };
    return play::uuid7(duration_cast<milliseconds>(system_clock::now().time_since_epoch()).count(),word(),word());
}

Expedition::Expedition(PhysicsWorld& pw, Renderer* r, WorldForgeNature& n, const forge::HeightSource& g,
                       forge::LocalFrame f, std::uint64_t seed, const fs::path& dir, const TripJson& doc)
    : physics(pw), nature(n), ground(g), frame(f), sim(rules(),{},ids) {
    const bool home = doc.at("terrain").at("generator")=="terrain.baked";
    boundary=home?800:1050;
    const double lat=doc.at("pin")[0], lon=doc.at("pin")[1];
    latitude=lat;
    region=home?"HOLME WOOD":format("%.4f   %.4f",lat,lon);
    biome=climateZone(lat,lon,int(groundY(0,0)));
    if (!home) drainage(dir,r);
    play::FieldConfig config;
    config.world_seed=seed;
    weatherSeed=config.weather_seed=forge::mix64(seed ^ forge::mix64(uint64_t(std::llround((lat+90)*1e7))) ^
                                                   uint64_t(std::llround((lon+180)*1e7)));
    auto& nodes=config.rules.forage.kind;
    for (auto& rule:nodes) {
        if (rule.item==play::item::Berries) rule.least=1,rule.most=2,rule.regrow_ticks=120*play::kGameHour;
        if (rule.item==play::item::Root) rule.least=rule.most=1,rule.regrow_ticks=240*play::kGameHour;
    }
    if (!home) {
        const double a=std::abs(lat),mean=28-.0085*std::pow(a,1.95),swing=.17*a;
        for (int m=0;m<12;++m) config.climate.month_mean[m]=int(std::lround(10*(mean+swing*std::cos((m-6.5)*forge::kPi/6))));
    }
    if (biome=="Ice" || biome=="Desert") {
        namespace item=play::item;
        config.starting_pack={{item::Vessel,2},{item::CleanWater,6},{item::RoastRoot,5},{item::Root,2},
            {item::Fibre,8},{item::Stick,18},{item::Firewood,3},{item::RawWater,2}};

    }
    config.landing=frame;
    config.survival.start_hour=0;
    config.climate.elevation_m=std::clamp(int(groundY(0,0)),-500,9000);
    config.climate.southern=doc.at("pin")[0].get<double>()<0;
    sessionClimate=config.climate;
    config.habitat=[this](auto p) {
        auto q=local(p);
        return terrain.habitat(q.x,q.z);
    };
    session=std::make_unique<play::Field>(config,terrain,ground,ids);
    refreshPack();
    setHour(8);
    coldLanding=std::abs(lat)>=66 || groundY(0,0)>std::max(1450.,4750.-std::abs(lat)*56.);
    selectForecast(Auto);
    temperate=lat>=42 && lat<=60 && lon>=-10 && lon<=25 && groundY(0,0)<1850;
    bench={.82,groundY(.82,-1.8),-1.8};
    for (int z=-int(boundary);z<=boundary;z+=4) for (int x=-int(boundary);x<=boundary;x+=4)
        if (x*x+z*z<(boundary-2)*(boundary-2) && nature.field(x,z)[3]>=91 && biome!="Ice")
            waterSources.push_back({double(x),0,double(z)});
    nearestWater=1e9;
    for (auto p:waterSources) nearestWater=std::min(nearestWater,play::flat_length(p));
    nature.sim = &sim;
    cfg.world_seed = seed;
    cfg.density = [this](auto foot) {
        const auto p = local(foot);
        const auto* h = nature.field(p.x,p.z);
        if (h[3]>25 || h[1]>116 || flat(p)<5.0) return 0.;
        const double wood = h[0]/255.;
        return (.012+.16*wood*wood)*(1-h[2]/255.);
    };
    // Local-space structural members shared by collision and the shelter mesh.
    walls = {{{0,-.10f,0},{1.6f,.10f,1.6f}},{{0,1.1f,-1.5f},{1.56f,1.1f,.075f}},
             {{0,2.11f,1.5f},{.62f,.11f,.09f}},{{0,2.32f,0},{1.5f,.08f,1.5f}}};
    for (float s : {-1.f,1.f}) {
        walls.push_back({{s*1.5f,1.1f,0},{.075f,1.1f,1.5f}});
        walls.push_back({{s*1.06f,1.1f,1.5f},{.48f,1.1f,.075f}});
    }
    openVisit(dir/"saves",doc.dump());
    if (r) { art(*r,dir); prepareHud(*r); soundscape(true); }
    std::vector<Hut> loaded;
    loaded.swap(huts);
    for (auto hut : loaded) construct(hut);
    serial = std::max(sim.actor(1).last_request,sim.actor(1).last_swing);
    for (const auto& [_,rec] : sim.records()) body(rec);
    sim.set_commit([this](const play::TreeOp& op){
        auto& c = sim.site(op.site)->cand.tuple;
        return store.enqueue({{"tree",TripJson::binary(play::encode_op(op))},{"tile",c.tile_key},{"index",c.site_index}});
    });
}

void Expedition::openVisit(const fs::path& saves,const std::string& identity) {
    const auto file=saves/"camp-v2.sqlite", legacy=saves/"camp-v1.sqlite";
    auto load=[&](const TripJson& op) {
        if (!op.contains("field")) { replay(op); return; }
        require(op.size()==1,"Mixed field and camp record");
        auto& data=op.at("field").get_binary();
        play::Change change;
        std::string error;
        require(play::decode_change(data.data(),data.size(),frame,change),"Invalid field record");
        if (!session->replay(change,error)) throw DataError("Cannot replay field history: "+error);
        restoredField=true;
        markGoals(change.what,change.pack,session->view().body.clock.day);
    };
    const auto rules=identity+"/"+biome;
    if (!fs::exists(file) && fs::exists(legacy)) {
        // The legacy connection stays read-only with its snapshot held through publication.
        // The scratch database must close before Windows can rename it.
        const auto temp=saves/("upgrade-"+std::to_string(std::chrono::steady_clock::now().time_since_epoch().count())+".sqlite");
        require(!fs::exists(temp),"Camp upgrade already in progress");
        CampStore source;
        auto summary=[&] {
            TripJson all=TripJson::array();
            for (auto& h:huts) all.push_back({h.p.x,h.p.y,h.p.z,h.turn});
            return TripJson::array({sim.state_hash(),stock(),milled,all,now});
        };
        auto reset=[&] {
            std::string error;
            require(sim.load({},{},error),"Cannot reset upgrade replay");
            huts.clear();
            now=milled=0;
        };
        {
            CampStore copy;
            copy.open(temp,rules,[](const auto&){throw DataError("Upgrade target in use");});
            source.open(legacy,identity,[&](const auto& op) {
                require(!op.contains("field"),"Unexpected legacy record");
                replay(op);
                if (!copy.enqueue(op)) require(copy.flush() && copy.enqueue(op),"Upgrade queue failed");
            },true);
            require(copy.flush(),"Camp upgrade was not written");
        }
        validateReplay();
        const auto before=summary();
        reset();
        {
            CampStore verified;
            verified.open(temp,rules,load,false,true);
            validateReplay();
            require(before==summary(),"Trees, wood or shelters changed during upgrade");
        }
        reset();
        require(!fs::exists(file),"Another visit created this camp");
        fs::rename(temp,file);
    }
    store.open(file,rules,load);
    validateReplay();
    view=session->view();
    status=view.body;
    refreshPack();
    for (auto& [_,fire]:session->state().fires) nature.patches.push_back({asLocal(metres(fire.at)),.88,false});
    session->set_commit([this](const play::Change& change) {
        return store.enqueue({{"field",TripJson::binary(play::encode_change(change,frame))}});
    });
    visitOpen=true;
}

bool Expedition::finishVisit() {
    if (!visitOpen) return true;
    if (store.failed || (session->unsaved() && !session->save() && (!store.flush() || !session->save()))) return false;
    return store.flush();
}

void Expedition::validateReplay() {
    std::vector<Tree> restored;
    std::vector<play::Actor> owners;
    for (const auto& [_,tree] : sim.records()) restored.push_back(tree);
    for (const auto& [_,actor] : sim.actors()) owners.push_back(actor);
    std::string error;
    if (!sim.load(restored,owners,error)) throw DataError("camp restore: "+error);
}

Expedition::~Expedition() {
    for (auto [_,bodyId] : trunks) physics.remove(bodyId);
    for (auto b : hutBodies) physics.remove(b);
    for (auto& [_,cl]:clusters) for (auto& rock:cl.rocks) if (rock.body!=~0u) physics.remove(rock.body);
    for (auto& piece:frameWood) physics.remove(piece.body);
    nature.sim = nullptr;
}

void Expedition::replay(const TripJson& op) {
    if (op.contains("tree")) {
        const auto& bytes = op.at("tree").get_binary();
        play::TreeOp tree;
        forge::Tile tile;
        auto index = op.at("index").get<unsigned>();
        require(play::decode_op(bytes.data(),bytes.size(),tree) && tree.tick>=now && index<eco::kStrataPerTile &&
                forge::tile_from_key(op.at("tile"),tile) && tile.level==forge::kChunkLevel,"camp tree op");
        if (!sim.site(tree.site)) {
            auto site = eco::make_site(eco::make_candidate(tile,index,cfg),ground);
            require(site.key()==tree.site && flat(local(site.anchor.ecef))<boundary+10,"invalid camp tree address");
            sim.include_site(site);
        }
        if (tree.kind==play::OpKind::Fell) {
            require(forge::length(tree.fall.pivot-sim.site(tree.site)->anchor.ecef)<.31 &&
                    std::isfinite(forge::length(tree.fall.direction)),"invalid camp fall");
        }
        if (tree.kind==play::OpKind::Settle) {
            const auto cut = play::cut_stem(sim.site(tree.site)->dims,sim.rules().timber);
            require(cut.total_cm3==tree.total_cm3 && cut.waste_cm3==tree.waste_cm3 &&
                    tree.pieces.size()==cut.pieces.size() && tree.rest.tick==tree.tick &&
                    forge::length(tree.rest.base-sim.site(tree.site)->anchor.ecef)<1. &&
                    std::abs(forge::length(tree.rest.axis)-1)<1e-6,"invalid stem");
            for (size_t i=0;i<cut.pieces.size();++i) {
                auto piece=cut.pieces[i];
                piece.id=tree.pieces[i].id;
                require(piece==tree.pieces[i],"invalid timber dimensions");
            }
        }
        std::string error;
        if (!sim.apply(tree,error)) throw DataError("camp replay: "+error);
        now = tree.tick;
    } else if (op.contains("mill")) {
        auto value = op.at("mill").get<std::int64_t>();
        require(value>0 && stock()/unit*unit==value,"invalid processed volume");
        milled += value;
    } else {
        const auto& pos = op.at("shelter");
        Hut h{local({pos.at(0),pos.at(1),pos.at(2)}),op.at("turn")};
        require(kits()>=cost && flat(h.p)<boundary && std::abs(h.p.y-groundY(h.p.x,h.p.z))<2 &&
                h.turn>=0 && h.turn<8,"invalid shelter");
        huts.push_back(h); // Spawn collision only after the complete save has validated.
    }
}

DVec3 Expedition::local(forge::DVec3 pos) const { return asLocal(frame.to_local(pos)); }
forge::DVec3 Expedition::global(DVec3 pos) const { return frame.to_ecef({pos.x,pos.y,pos.z}); }
double Expedition::groundY(double x, double z) const {
    auto t = forge::tile_at(global({x,0,z}),forge::kSampleLevel);
    auto p = forge::tile_corner(t,0,0,forge::kSampleLevel);
    return local(forge::lattice_ecef(p,ground.height_mm(p)*.001)).y;
}

void Expedition::scatter(NatureTile& tile, DVec3 offset, const forge::Tile& owner) const {
    // Worker thread. This reads only the immutable base and habitat, never the live sim.
    for (const auto& c : eco::accept_owned({owner},cfg)) {
        const auto tree = eco::make_site(c,ground);
        const unsigned model = unsigned(tree.species)-1;
        const float scale = tree.dims.height_mm*.001f/(model==1 ? 14.f : 11.f);
        const float girth = tree.dims.base_diameter_mm*.0005f/(scale*(model==1 ? .17f : .32f));
        tile.plants.push_back({Vec3(local(tree.anchor.ecef)-offset),{0,1,0},scale,
            float(c.key%6283)*.001f,model,c.key,std::clamp(girth,.48f,1.12f)});
        tile.trees.push_back(tree);
    }
}

void Expedition::attach(std::uint64_t key, NatureTile& tile, DVec3 offset) {
    detach(key);
    auto& cl = clusters[key];
    cl.center = offset;
    cl.sites = std::move(tile.trees);
    for (const auto& p : tile.plants)
        if (p.species==4 && p.scale>.52f) {
            auto at=offset+DVec3(p.local);
            if (std::none_of(nature.quarried.begin(),nature.quarried.end(),[&](auto b){return length(at-b)<.02;}))
                cl.rocks.push_back({at,p.up,p.scale,p.yaw});
        }
    if (flat(feet-offset)<180) nearOrigin.x = 1e8;
}
void Expedition::detach(std::uint64_t key) {
    auto it=clusters.find(key);
    if (it==clusters.end()) return;
    for (auto& rock:it->second.rocks) if (rock.body!=~0u) physics.remove(rock.body);
    forage.erase(key);
    clusters.erase(it);
}

void Expedition::nearby() {
    if (flat(feet-nearOrigin)<3) return;
    nearOrigin = feet;
    for (auto& [_,cl]:clusters) for (auto& rock:cl.rocks) {
        const double dist=flat(rock.p-feet);
        if (dist>23 && rock.body!=~0u) { physics.remove(rock.body); rock.body=~0u; }
        if (dist<18 && rock.body==~0u) {
            const float s=rock.scale;
            auto rot=alignUp(rock.up);
            Vec3 dir=rot.conjugate().rotate({std::cos(rock.yaw),0,std::sin(rock.yaw)});
            rock.body=physics.add_static(PhysicsWorld::box_shape(Vec3{.76f,.4f,.54f}*s),
                rock.p+DVec3(rock.up)*(.06*s),rot*Quat::yaw(std::atan2(-dir.z,dir.x)),.8f,0x524full<<48);
        }
    }
    for (auto it=trunks.begin();it!=trunks.end();) {
        if (sim.state_of(it->first)==play::TreeState::Standing &&
                flat(local(sim.site(it->first)->anchor.ecef)-feet)>24) {
            physics.remove(it->second);
            it = trunks.erase(it);
        } else ++it;
    }
    for (const auto& [_,cl] : clusters) {
        if (flat(feet-cl.center)>180) continue;
        for (const auto& tree : cl.sites) {
            auto p = local(tree.anchor.ecef);
            if (flat(p-feet)>18 || trunks.contains(tree.key()) || sim.state_of(tree.key())!=play::TreeState::Standing) continue;
            sim.include_site(tree);
            const float h = tree.dims.bole_mm*.0005f, r = tree.dims.base_diameter_mm*.00045f;
            trunks[tree.key()] = physics.add_static(PhysicsWorld::box_shape({r,h,r}),p+DVec3{0,h,0},{},.7f,treeTag);
        }
    }
}

Expedition::Flight Expedition::predictFall(const Tree& tree,const play::Fall* releasing) const {
    const auto& d=tree.dims;
    const auto& r=sim.rules().timber;
    auto cut=play::cut_stem(d,r);
    play::Stem stem;
    stem.length=(d.height_mm-r.cut_height_mm)*.001;
    stem.butt_radius=d.base_diameter_mm*.0005*stem.length/(d.height_mm*.001);
    stem.crown_radius=d.crown_radius_mm*.001;
    stem.crown_from=std::max(0.,(d.bole_mm-r.cut_height_mm)*.001);
    stem.mass_kg=cut.total_cm3*session->rules().wood_g_per_l*.000001;
    Flight f;
    f.start=releasing?now:tree.fall.start_tick;
    const auto origin=frame.to_local(tree.fall.pivot);
    const auto initial=frame.dir_to_local(tree.fall.direction);
    const auto& rules=session->rules().fall;
    f.fall=releasing?play::holder_gone(terrain,stem,rules,*releasing):
        play::fell_tree(terrain,stem,rules,origin,initial,{tree.site});
    if (f.fall.end==play::FallEnd::Lodged) return f;
    // After a glancing blow or a bend, leave the stem on the closest
    // clear bearing. The physics solver allows thin trees to spring back.
    auto dir=forge::normalize(play::flattened(f.fall.rest.axis));
    const auto near=terrain.trunks(origin.x,origin.z,stem.length+1);
    double best=1e9;
    auto chosen=dir;
    for (int j=0;j<=90;++j) {
        const double a=(j%2?1:-1)*((j+1)/2)*forge::kPi/180;
        forge::DVec3 test{dir.x*std::cos(a)-dir.z*std::sin(a),0,dir.z*std::cos(a)+dir.x*std::sin(a)};
        double score=std::abs(a)*.046;
        for (auto& t:near) {
            auto gap=t.foot-origin;
            double along=forge::dot(test,gap);
            if (along<=0 || along>stem.length || t.key==tree.site) continue;
            const double side=std::abs(test.x*gap.z-test.z*gap.x);
            score+=std::max(0.,t.radius+stem.radius_at(along)+.055-side);
        }
        if (score<best) best=score,chosen=test;
        if (best<=std::abs(a)*.046) break;
    }
    f.finalPose=rest(tree,asLocal(chosen));
    return f;
}

// A crossing log is a support. Unload the top one first so removing its
// support can't leave a saved log floating or credit its timber twice.
bool Expedition::supportsLog(const Tree& tree) const {
    auto base=local(tree.rest.base);
    auto axis=asLocal(frame.dir_to_local(tree.rest.axis));
    for (auto& [other,t]:sim.records()) {
        if (other==tree.site || t.state!=play::TreeState::Downed || t.rest.tick<=tree.rest.tick) continue;
        auto p=local(t.rest.base),u=asLocal(frame.dir_to_local(t.rest.axis));
        double len=t.dims.height_mm*.001-.3;
        if (flat(p-base)>len+tree.dims.height_mm*.001) continue;
        for (double d=0;d<len;d+=.09) {
            auto delta=p+u*d-base;
            const double s=std::clamp(dot(delta,axis),0.,tree.dims.height_mm*.001-.3);
            const auto gap=delta-axis*s;
            double contact=.0005*(tree.dims.base_diameter_mm*(1-.83*s/(tree.dims.height_mm*.001-.3))+
                                      t.dims.base_diameter_mm*(1-.83*d/len));
            if (gap.y>0 && length(gap)<contact+.06) return true;
        }
    }
    return false;
}

play::RestPose Expedition::rest(const Tree& tree,DVec3 dir) const {
    auto base = local(tree.fall.pivot);
    const double len = tree.dims.height_mm*.001-.30, radius = tree.dims.base_diameter_mm*.0005;
    // Sample the contact surface at prediction and again before settlement. Allow
    // the outer crown to compress. The frozen result is shared by rendering,
    // collision, gathering and the camp record, never solved again on a replay.
    dir.y = 0;
    dir = normalize(dir);
    base.y += radius*.33;
    double slope = -.85;
    const bool stacked=std::any_of(sim.records().begin(),sim.records().end(),[&](auto& pair){
        const auto& t=pair.second;
        return t.state==play::TreeState::Downed && flat(local(t.rest.base)-base)<len+t.dims.height_mm*.001+1;
    });
    const int count=std::max(24,int(std::ceil(len/(stacked?.045:.19))));
    for (int i=1;i<=count;++i) {
        const double d = i*len/count;
        const auto p = base+dir*d;
        const auto y = groundY(p.x,p.z);
        RayHit floor;
        const bool supported=physics.raycast({p.x,y+3,p.z},{0,-6,0},floor,false) &&
            ((floor.user>>48)==0x5746 || (floor.user>>48)==0x524f);
        const double top=supported ? floor.point.y : y;
        const double crown=std::clamp((d/len-.53)*3.,0.,1.)*std::min(len*.047,.68);
        const double stem=radius*(1-.83*d/len);
        // Resolve the vertical contact with other tapered stems analytically
        // at this sample. A downward ray can miss a thin, sloping log.
        if (stacked) for (const auto& [other,log]:sim.records()) {
            if (log.state!=play::TreeState::Downed) continue;
            auto q=local(log.rest.base);
            auto u=asLocal(frame.dir_to_local(log.rest.axis));
            const double size=log.dims.height_mm*.001-.3;
            if (flat(p-q)>size+1) continue;
            const double s=std::clamp(((p.x-q.x)*u.x+(p.z-q.z)*u.z)/std::max(.001,1-u.y*u.y),0.,size);
            q+=u*s;
            const double side=flat(p-q);
            const double contact=stem+log.dims.base_diameter_mm*.0005*(1-.83*s/size)+.008;
            if (side>=contact) continue;
            const double tilt=(q.y+std::sqrt((contact*contact-side*side)/std::max(.1,1-u.y*u.y))-base.y)/d;
            if (tilt>slope && d*std::hypot(1.,tilt)<=len+.02) slope=tilt;
        }
        const double required=(top+std::max(stem,crown)-base.y)/d;
        if (required>slope && d*std::hypot(1.,required)<=len+.02) slope=required;
    }
    auto axis = normalize(dir+DVec3{0,std::min(slope,2.5),0});
    return {now,global(base),frame.dir_to_ecef({axis.x,axis.y,axis.z})};
}

void Expedition::body(const Tree& tree) {
    if (tree.state==play::TreeState::Standing) return;
    if (auto it=trunks.find(tree.site);it!=trunks.end()) {
        physics.remove(it->second);
        trunks.erase(it);
    }
    if (tree.state!=play::TreeState::Downed) return;
    auto dir = asLocal(frame.dir_to_local(tree.rest.axis));
    const float h = (tree.dims.height_mm-300)*.0005f, r = tree.dims.base_diameter_mm*.00035f;
    trunks[tree.site] = physics.add_static(PhysicsWorld::box_shape({r,h,r}),local(tree.rest.base)+dir*double(h),
                                           alignUp(Vec3(dir)),.75f,treeTag);
}

std::int64_t Expedition::stock() const {
    std::int64_t value = -milled;
    if (auto it=sim.actors().find(1);it!=sim.actors().end())
        for (const auto& item : it->second.items) value += item.piece.volume_cm3;
    return value;
}

void Expedition::construct(Hut hut) {
    huts.push_back(hut);
    auto q = Quat::yaw(hut.turn*kPi/4);
    for (auto [p,size] : walls)
        hutBodies.push_back(physics.add_static(PhysicsWorld::box_shape(size),hut.p+DVec3(q.rotate(p)),q,.78f,0x4855ull<<48));
}

std::string Expedition::check(Hut& h) const {
    h.p = feet + DVec3(Quat::yaw(facing).rotate({0,0,-4.5f}));
    h.p.x = std::round(h.p.x*2)*.5;
    h.p.z = std::round(h.p.z*2)*.5;
    h.turn = turn;
    if (flat(h.p)>boundary-4 || flat(h.p)<3) return "Keep the landing clear";
    for (const auto& built : huts) if (flat(h.p-built.p)<5.3) return "Too close to another shelter";
    for (const auto& [_,tree] : sim.records()) {
        if (tree.state==play::TreeState::Falling) return "Wait for the tree to settle";
        if (tree.state==play::TreeState::Downed) {
            auto a = local(tree.rest.base), dir = asLocal(frame.dir_to_local(tree.rest.axis));
            if (flat(a+dir*std::clamp(dot(h.p-a,dir),0.,tree.dims.height_mm*.001)-h.p)<2.8)
                return "Gather the fallen timber first";
        }
    }
    for (auto [id,_] : trunks)
        if (flat(local(sim.site(id)->anchor.ecef)-h.p)<2.85) return "Clear the trees first";
    for (const auto& [_,cl] : clusters) if (flat(cl.center-h.p)<180)
        for (auto p : cl.rocks) if (flat(p.p-h.p)<2.4) return "Move away from rocks";
    double lo=1e6, hi=-1e6, entry=0;
    for (int i=-2;i<=2;++i) for (int j=-2;j<=2;++j) {
        auto p = h.p+DVec3(Quat::yaw(turn*kPi/4).rotate({i*.8f,0,j*.8f}));
        if (nature.field(p.x,p.z)[3]>35) return "Choose dry ground";
        RayHit hit;
        if (!physics.raycast(p+DVec3{0,8,0},{0,-16,0},hit,false) || (hit.user>>48)!=0x5746) return "Ground obstructed";
        lo = std::min(lo,hit.point.y);
        hi = std::max(hi,hit.point.y);
        if (i==0 && j==2) entry=hit.point.y;
    }
    h.p.y = hi+.17;
    if (hi-lo>.62) return "Find flatter ground";
    if (hi-entry>.21) return "Rotate the doorway uphill";
    if (kits()<cost) return "Need 16 building bundles";
    return {};
}

void Expedition::notify(std::string s) { message = std::move(s); messageUntil = int(now)+125; }
namespace {
constexpr SDL_Scancode digits[] = { SDL_SCANCODE_1,SDL_SCANCODE_2,SDL_SCANCODE_3,SDL_SCANCODE_4,SDL_SCANCODE_5,
                                   SDL_SCANCODE_6,SDL_SCANCODE_7,SDL_SCANCODE_8,SDL_SCANCODE_9,SDL_SCANCODE_0 };
constexpr std::pair<SDL_Scancode,unsigned> actions[] = {
    {SDL_SCANCODE_B,play::kBuild},{SDL_SCANCODE_E,play::kInteract},{SDL_SCANCODE_R,play::kRotate},
    {SDL_SCANCODE_C,play::kCraft},{SDL_SCANCODE_I,play::kBag},
    {SDL_SCANCODE_Q,512},{SDL_SCANCODE_H,1024},{SDL_SCANCODE_Z,2048},{SDL_SCANCODE_J,4096},
    {SDL_SCANCODE_X,8192},{SDL_SCANCODE_N,16384},{SDL_SCANCODE_U,32768},{SDL_SCANCODE_Y,65536},
    {SDL_SCANCODE_BACKSPACE,131072},{SDL_SCANCODE_L,262144},{SDL_SCANCODE_F,64},{SDL_SCANCODE_V,128},{SDL_SCANCODE_M,256}
};
void readKeys(play::WheelInput& in, auto down) {
    in.escape |= down(SDL_SCANCODE_ESCAPE);
    for (int i=0;i<10;++i) if (down(digits[i])) in.numbers |= 1u<<i;
    for (auto [key,bit] : actions) if (down(key)) in.actions |= bit;
}
}

std::int64_t Expedition::count(play::ItemId id) const {
    if (id==Survey) return 1;
    return play::count_of(session->state().pack,id);
}

Expedition::Hotbar Expedition::hotbar() const {
    Hotbar result{};
    for (int i=0;i<9;++i) result[i]=count(inventory.at(i));
    return result;
}

void Expedition::event(const SDL_Event& e, bool captured) {
    if (e.type==SDL_EVENT_KEY_DOWN && !e.key.repeat) {
        const auto key=e.key.scancode;
        if ((key==SDL_SCANCODE_P && (captured || pauseOpen)) || (pauseOpen && key==SDL_SCANCODE_ESCAPE)) {
            pauseOpen=!pauseOpen;
            resume=!pauseOpen;
            leave.stay();
            taps={};
            toolKey=false;
            return;
        }
        if (pauseOpen) {
            if (key==SDL_SCANCODE_RIGHT || key==SDL_SCANCODE_LEFT)
                setHour(status.clock.hours()+(key==SDL_SCANCODE_RIGHT ? 1 : -1));
            if (key==SDL_SCANCODE_UP || key==SDL_SCANCODE_DOWN)
                selectForecast(forecast+(key==SDL_SCANCODE_UP ? 1 : -1));
            if (key==SDL_SCANCODE_K && std::abs(latitude)>=60) winterLight=!winterLight;
            if (key==SDL_SCANCODE_G) leave.ask();
            return;
        }
    }
    if (pauseOpen) return;
    if (book && cookbook && captured && e.type==SDL_EVENT_MOUSE_MOTION) {
        aimMat(e.motion.xrel,e.motion.yrel);
        return;
    }
    if (book && captured && e.type==SDL_EVENT_KEY_DOWN && !e.key.repeat) {
        menuKey(e.key.scancode);
        resume=!book;
        return;
    }
    if (book && captured && cookbook && e.type==SDL_EVENT_MOUSE_BUTTON_DOWN) {
        menuKey(e.button.button==SDL_BUTTON_LEFT?SDL_SCANCODE_E:SDL_SCANCODE_R);
        resume=!book;
        return;
    }
    if (book && captured && e.type==SDL_EVENT_MOUSE_WHEEL) {
        menuKey(e.wheel.y>0 ? SDL_SCANCODE_UP : SDL_SCANCODE_DOWN);
        return;
    }
    if (e.type==SDL_EVENT_MOUSE_BUTTON_DOWN && e.button.button==SDL_BUTTON_LEFT) {
        newCapture |= !captured;
        taps.actions |= play::kUse;
    }
    if (e.type==SDL_EVENT_WINDOW_FOCUS_LOST) { newCapture=true; toolKey=false; }
    if (e.type==SDL_EVENT_KEY_DOWN && captured && e.key.scancode==SDL_SCANCODE_T && !e.key.repeat) toolKey=true;
    if (e.type==SDL_EVENT_KEY_DOWN && !e.key.repeat)
        readKeys(taps,[&](auto k){return k==e.key.scancode;});
    if (e.type==SDL_EVENT_MOUSE_MOTION && captured) {
        taps.dx+=e.motion.xrel;
        taps.dy+=e.motion.yrel;
    }
}

void Expedition::input(InputState& in, bool captured, bool scripted) {
    if (pauseOpen || resume) {
        if (pauseOpen && session->unsaved() && !store.failed && !store.pending()) session->save();
        // Flush pending wheel edges and consume the key that resumed play.
        in={};
        play::WheelInput idle{};
        if (scripted) idle=route;
        else {
            const auto* physical=SDL_GetKeyboardState(nullptr);
            readKeys(idle,[&](auto k){return physical[k];});
            if (SDL_GetMouseState(nullptr,nullptr)&SDL_BUTTON_LMASK) idle.actions|=play::kUse;
        }
        idle.menu=true;
        selection=wheel.update(idle,[this](auto item){return count(item);});
        wheel.take();
        controlsActive=false;
        held=false;
        taps={};
        resume=false;
        return;
    }
    auto keys = scripted ? route : taps;
    if (!scripted) {
        auto physical=SDL_GetKeyboardState(nullptr);
        toolKey |= physical[SDL_SCANCODE_T];
        readKeys(keys,[&](auto k){return physical[k];});
        if (SDL_GetMouseState(nullptr,nullptr)&SDL_BUTTON_LMASK) keys.actions |= play::kUse;
        keys.active=captured && !newCapture && !(in.toggle_cursor && !in.escape);
    }
    if (!selection.open) toolsPage=toolKey && hasGear && !keys.wheel;
    if (toolsPage) keys.wheel=toolKey;
    if (!scripted) toolKey=false;
    for (int i=0;i<10;++i) wheel.assign(i,toolsPage?tools[i].id:belt[i].id);
    taps={};
    newCapture=false;
    route.dx=route.dy=0;
    route.numbers=0;
    route.actions&=play::kUse;
    route.active=true; // capture transitions withhold the click for one frame
    controlsActive=keys.active;
    bool bag=bool(keys.actions&play::kBag);
    bool closeMap=mapOpen && keys.active && (keys.escape || bag || ((keys.actions&mapKey) && !mapKeyHeld));
    mapKeyHeld=bool(keys.actions&mapKey);
    bool closing=book && keys.active && keys.escape;
    bagDown=bag;
    keys.menu=book || mapOpen;
    if (keys.escape && (mapOpen || book || build || selection.open)) {
        if (!mapOpen && !selection.open && !book && build) toggle=true;
        in.toggle_cursor=in.escape=false;
    } else if (keys.escape) keys.active=false;
    // Blank number keys cannot silently equip a command. 0 always frees the hands.
    if (keys.numbers && !selection.open && !keys.wheel) {
        auto stockNow=hotbar();
        for (int i=0;i<play::kWheelSlots;++i)
            if (!stockNow[i] && i!=9) keys.numbers&=~(1u<<i);
    }
    selection=wheel.update(keys,[this](auto item){return count(item);});
    if (selection.held) for (int i=0;i<9;++i)
        if (inventory.at(i)==selection.held) selection.held_slot=i;
    if (closing) book=false;
    if (closeMap) mapOpen=false;
    if (!selection.look || selection.open || keys.menu || !keys.active) in.look_x=in.look_y=0;
    if (keys.menu || selection.open || !keys.active || status.collapsed || view.job.what==play::Do::Rest) {
        in.move_x=in.move_y=0;
        in.jump=false;
    }
    in.move_x*=float(view.pace);
    in.move_y*=float(view.pace);
    using enum play::Outcome;
    if (selection.outcome==Equipped || selection.outcome==Kept) {
        ++selections;
        if (build && selection.held!=Plan) toggle=true;
    }
    if (selection.outcome==Refused) notify("None in your pack");
    if (selection.outcome==RanOut) notify("Out of stock");
}

// Both --time and the existing route command change the survival clock itself.
void Expedition::setHour(double hour) {
    require(session->set_hour(hour),"Non-finite expedition hour");
    view=session->view();
    status=view.body;
}

void Expedition::needs(Game& game) {
    using E=play::Exertion;
    auto& ch=game.character();
    auto effort=held || craft || place ? E::Work : ch.state()==MoveState::Run ? E::Run :
                ch.horizontal_speed()>.12f ? E::Walk : E::Still;
    auto hand=feet+DVec3(Quat::yaw(facing).rotate({.28f,1.08f,-.42f}));
    play::Walker who{{feet.x,feet.y,feet.z},{hand.x,hand.y,hand.z},effort};
    std::vector<play::Report> reports;
    auto request=session->next_request();
    for (auto& o:orders) o.request=request++;
    session->step(who,orders,reports);
    orders.clear();
    if (fade>0) --fade;
    view=session->view();
    if (view.job.what==play::Do::Rest) {
        fade=std::min(40,fade+3);
        if (fade==40) session->fast_forward(who,3600,reports);
        view=session->view();
    }
    status=view.body;
    downTicks=status.collapsed ? downTicks+1 : 0;
    for (const auto& r:reports) {
        if (r.phase==play::Phase::Done) {
            markGoals(r.what,r.items,status.clock.day);
            refreshPack();
            if (r.what==play::Do::BuildFire) {
                const auto& fires=session->state().fires;
                if (!fires.empty()) nature.patches.push_back({asLocal(metres(fires.rbegin()->second.at)),.88,false});
            }
            if (r.what==play::Do::ComeRound) {
                ch.place({0,terrain.ground(0,0)+.3,0},0);
                notify("Back at the landing  /  Find warmth and water");
            } else if (r.what==play::Do::Rest) notify(format("Awake   /   Day %lld",(long long)status.clock.day));
            else if (!r.items.empty() && r.what!=play::Do::Collect) {
                const auto& it=r.items.back();
                notify(format("%+lld  %s",(long long)it.count,play::find_item(it.item)->name));
            }
        }
        if (r.phase!=play::Phase::Started && !r.text.empty()) notify(r.text);
    }
    if (now%8==0 || !reports.empty()) scan(false);
    if (now%20==0 || !reports.empty() || objective.empty()) guide();
    if (snowing()) snow.cover=std::min(1.f,snow.cover+.00072f*sky().rain_pct/100.f);
    else if (sky().temperature>0) snow.cover=std::max(0.f,snow.cover-.0000015f*sky().temperature);
    if (snow.cover<=0) snow.count=nextMark=0;
    game.set_time_of_day(float(status.clock.hours()));
    bearing=play::bearing_from_yaw(game.camera_rig().yaw());
}

play::Weather Expedition::sky() const {
    auto w=play::weather_at(sessionClimate,weatherSeed,status.clock.absolute);
    using S=play::Sky;
    switch (forecast) {
    case Sunny: return {S::Clear,5,0,w.temperature};
    case Overcast: return {S::Cloud,89,0,w.temperature};
    case Wet: return {S::Rain,99,94,std::max(10,w.temperature)};
    case Mist: return {S::Fog,92,0,w.temperature};
    case Flurries: return {S::Rain,97,72,std::min(-10,w.temperature)};
    default: return w;
    }
}

bool Expedition::snowing() const {
    auto w=sky();
    return w.sky==play::Sky::Rain && w.temperature<=0;
}

void Expedition::selectForecast(int mode) {
    forecast=(mode+ForecastCount)%ForecastCount;
    if (forecast==Auto) session->set_sky({});
    else session->set_sky(sky());
    // Warm weather melts existing coverage. The preview never edits the terrain.
    if (!now && coldLanding) snow.cover=1;
    if (forecast==Flurries) snow.cover=std::max(.38f,snow.cover);
}

void Expedition::markSnow(DVec3 p,float yaw,bool rake) {
    auto forward=Quat::yaw(yaw).rotate({0,0,rake?-2.f:-1.f});
    snow.marks[nextMark]={float(p.x),float(p.z),forward.x,forward.z};
    nextMark=(nextMark+1)%32;
    snow.count=std::min(snow.count+1,32u);
}

void Expedition::atmosphere(Lighting& l) const {
    const auto weather=sky();
    const double day=winterLight?(latitude>0?355:172):status.clock.day+120;
    const float dec=float(.4091*std::sin(2*forge::kPi*(day-81)/365.2425));
    const float lat=float(forge::deg2rad(latitude)),h=float(forge::deg2rad((status.clock.hours()-12)*15));
    const float k=std::cos(dec)*std::cos(h);
    Vec3 sun{-std::cos(dec)*std::sin(h),std::sin(lat)*std::sin(dec)+std::cos(lat)*k,
             std::sin(lat)*k-std::cos(lat)*std::sin(dec)};
    const float light=std::clamp((sun.y+.08f)/.25f,0.f,1.f);
    l.sun_dir=sun.y>.02f?normalize(sun):normalize(Vec3{-sun.x,std::max(.35f,-sun.y),-sun.z});
    l.sun_intensity=sun.y>.02f?2.5f*std::clamp(sun.y/.3f,.25f,1.f):.12f;
    l.sun_color=sun.y>.02f?lerp(Vec3{1,.62f,.35f},Vec3{1,.95f,.88f},std::clamp(sun.y/.35f,0.f,1.f)):Vec3{.6f,.7f,1.f};
    const bool humid=biome=="Tropical forest",dry=biome=="Desert" || biome=="Savanna" || biome=="Grassland";
    l.sky_zenith=lerp(Vec3{.01f,.015f,.04f},Vec3{.22f,.42f,.78f},light);
    l.sky_horizon=lerp(Vec3{.03f,.04f,.08f},humid?Vec3{.58f,.8f,.76f}:dry?Vec3{.91f,.73f,.5f}:Vec3{.66f,.74f,.86f},light);
    l.ground=lerp(Vec3{.02f,.02f,.025f},dry?Vec3{.42f,.24f,.12f}:Vec3{.28f,.26f,.23f},light);
    l.ambient=.3f+.5f*light;
    l.exposure=.85f+(1-light)*1.5f;
    l.lights_on=1-light;
    l.snow=snow;
    l.snow.aurora=std::abs(latitude)>=60 && weather.cloud_pct<31 && light<.1f ? 1.f : 0.f;
    l.snow.tint=humid?1:dry?2:biome=="Boreal forest"?3:0;
    float cloud=weather.cloud_pct*.01f, rain=weather.rain_pct*.01f;
    l.expedition=true;
    for (const auto& [_,f]:session->state().fires) if ((f.lit || f.embers) && l.lights.size()<kMaxPointLights) {
        auto p=asLocal(metres(f.at));
        const float heat=f.lit?.32f+.001f*f.heat:.1f;
        float wave=1.f+.08f*std::sin(float(now)*.26f)+.06f*std::sin(float(now)*.71f);
        l.lights.push_back({p+DVec3{0,.51,0},Vec3{2.74f,1.09f,.28f}*(heat*wave),5.8f});
    }
    nature.windTime=float(now%216000)/60.f;
    nature.windStrength=.5f+.6f*cloud+.8f*rain;
    l.wetness=snowing()?0.f:std::max(l.wetness,rain);
    l.sun_intensity*=1-.48f*cloud-.23f*rain;
    l.sky_zenith=lerp(l.sky_zenith,l.sky_horizon,.55f*cloud);
    l.fog_density=.00112f+.00089f*cloud+.0025f*rain+(weather.sky==play::Sky::Fog ? .013f : snowing() ? .004f : 0.f);
    if (humid) l.fog_density+=.0019f;
    if (status.clock.hour>=5 && status.clock.hour<8 && feet.y<sessionClimate.elevation_m+12) l.fog_density+=.0016f;
    l.volumetric_clouds = weather.cloud_pct>12;
    if (cloud>.75f) {
        l.sky_horizon=lerp(l.sky_horizon,Vec3{.39f,.44f,.49f},(1-l.lights_on)*.59f);
        l.sky_zenith=lerp(l.sky_zenith,l.sky_horizon,.58f);
    }
}

void Expedition::tick(Game& game) {
    auto [down,press]=wheel.take();
    if (!game.spawned() || game.travelling() || game.possession()!=Possession::OnFoot) return;
    auto& ch = game.character();
    ++now;
    if (press&viewKey) firstPerson=!firstPerson;
    if (press&mapKey) {
        mapOpen=true;
        press=down=0;
    }
    if (status.collapsed) {
        book=mapOpen=build=false;
        if ((press&play::kInteract) && downTicks>90 && !view.job.request) orders.push_back({play::Do::ComeRound});
        press=down=0;
    }
    if (press&(play::kBag|Recipes)) {
        book=true;
        cookbook=bool(press&Recipes);
        if (cookbook) openMat();
        row=0;
        press=down=0;
    }
    const bool use=(press&play::kUse) && !book && !build;
    bool striking=!view.job.request && !status.collapsed &&
        (selection.held==Hands || selection.held==Axe || selection.held==play::item::StoneAxe);
    held=!book && !build && striking && (down&play::kUse);
    place |= build && (press&play::kUse);
    rotate |= bool(press&play::kRotate);
    collect |= bool(press&play::kInteract);
    craft |= (press&play::kCraft) || (use && selection.held==Split);
    toggle |= (press&play::kBuild) || (use && selection.held==Plan);
    if (use && usingTool()) lastWork=now;
    if (use && selection.held==Saw) craft=true;
    if (use && selection.held==Compass) wideMap=!wideMap;
    if (use && (selection.held==Timber || selection.held==Bundles)) book=true;
    feet = ch.position();
    if (ch.grounded() && flat(feet-lastStep)>.59) {
        auto side=DVec3(Quat::yaw(ch.yaw()).rotate({leftStep?-.096f:.096f,0,0}));
        lastStep=feet;
        leftStep=!leftStep;
        stepTick=now;
        if (snow.cover>0) markSnow(feet+side,ch.yaw(),false);
    }
    facing = firstPerson || selection.held==Hammer ? game.camera_rig().yaw() : ch.yaw();
    if (!hasGear && flat(feet-bench)<15) bench.y=floorAt(bench,bench.y);
    nearKit=!hasGear && length(feet-bench)<2.6;
    if (nearKit && (press&takeKit)) {
        for (auto id=uint64_t(Axe);id<=Chisel;++id) if (!session->state().issued.contains(id)) {
            play::Order o{play::Do::Collect};
            o.item=id;
            orders.push_back(o);
        }
        notify("Rack tools   /   Hold T to select");
    }
    wildlife(game);
    if (flat(feet)>boundary) {
        const double f = (boundary-2)/flat(feet);
        feet = {feet.x*f,feet.y+.3,feet.z*f};
        ch.teleport(feet);
        notify("Edge of landing  /  Choose another pin to travel");
    }
    nearby();
    survivalKeys(press,use,game);
    needs(game);
    if (toggle) {
        build = !build;
        turn = (int(std::round(facing*4/kPi))+8)%8;
    }
    if (rotate && !build && selection.held==Hammer) horizontal=!horizontal;
    if (selection.held==Hammer && !build) studyFrame();
    if (rotate && build) turn = (turn+1)%8;
    const auto look = Quat::yaw(facing).rotate({0,0,-1});
    const play::Pose pose{global(feet),frame.dir_to_ecef({look.x,0,look.z})};
    auto blocker = [&](auto from,auto to) {
        RayHit hit;
        auto start = local(from), ray = local(to)-start;
        return physics.raycast(start,Vec3(ray),hit,false) && hit.user!=treeTag ? hit.distance : 1e6;
    };
    aim = gatherSite = hungNear = 0;
    double closest=1e6;
    for (auto [id,_] : trunks) {
        if (sim.state_of(id)!=play::TreeState::Standing) continue;
        play::Strike strike;
        if (play::check_strike(sim.rules(),*sim.site(id),pose,blocker,strike)==play::Reject::None &&
            strike.distance<closest) {
            closest = strike.distance;
            aim = id;
        }
    }
    std::vector<play::Command> cmds;
    bool settling=false,underLoad=false;
    closest = sim.rules().gather_reach_m;
    for (const auto& [id,tree] : sim.records()) {
        if (tree.state==play::TreeState::Falling) {
            auto a=local(tree.fall.pivot);
            const auto range=tree.dims.height_mm*.001+2;
            auto it=landing.find(id);
            if (it==landing.end()) {
                if (!terrain.ready(a.x,a.z,range)) continue;
                it=landing.emplace(id,predictFall(tree)).first;
                BM_INFO("tree trajectory %llu deflections %d holder %llu",(unsigned long long)id,
                    int(it->second.fall.brushed.size()),(unsigned long long)it->second.fall.holder);
            }
            auto& path=it->second;
            if (path.fall.end==play::FallEnd::Lodged) {
                if (sim.state_of(path.fall.holder)!=play::TreeState::Standing) {
                    if (terrain.ready(a.x,a.z,range)) path=predictFall(tree,&path.fall);
                } else if (now-path.start>=duration && flat(feet-a)<6) {
                    hungNear=path.fall.holder;
                }
                continue; // No settle, stock, or gathering while the holder bears weight.
            }
            // The supporting tree can hit the floor just one tick before its
            // passenger. Commit in order so the second query sees the first.
            if (now-path.start>=duration && !settling && terrain.ready(a.x,a.z,range)) {
                settling=true;
                auto poseAtRest=rest(tree,asLocal(frame.dir_to_local(path.finalPose.axis)));
                poseAtRest.tick=now;
                cmds.push_back({play::CmdKind::Settle,now,0,0,id,poseAtRest});
            }
        }
        if (tree.state!=play::TreeState::Downed) continue;
        auto a = local(tree.rest.base), d = asLocal(frame.dir_to_local(tree.rest.axis));
        double dist = length(feet-a-d*std::clamp(dot(feet-a,d),0.,(tree.dims.height_mm-300)*.001));
        if (dist<=sim.rules().gather_reach_m) {
            bool bottom=supportsLog(tree);
            if (!gatherSite || (underLoad && !bottom) || (underLoad==bottom && dist<closest))
                gatherSite=id,closest=dist,underLoad=bottom;
        }
    }
    if (use && selection.held==Survey) {
        if (aim) {
            const auto& s=*sim.site(aim);
            notify(format("%s   %.1f m tall   %d mm base",eco::species_name(s.species),s.dims.height_mm*.001,s.dims.base_diameter_mm));
        } else notify("Face a nearby trunk to inspect it");
    }
    if (use && !view.job.request && usingTool() && selection.held!=Axe && selection.held!=Saw && ch.grounded()) fieldWork();
    if (!build && held && ch.grounded() && now-lastSwing>=30) {
        lastSwing = now;
        ++swings;
        cmds.push_back({play::CmdKind::Swing,now,1,++serial});
    }
    if ((build || !ch.grounded() || selection.open || !controlsActive || book || mapOpen || !striking) && sim.pending_swings())
        cmds.push_back({play::CmdKind::Cancel,now,1,serial});
    if (collect && !build && gatherSite) {
        if (underLoad) notify("Supporting another log   /   Gather the upper log first");
        else cmds.push_back({play::CmdKind::Gather,now,1,++serial,gatherSite});
    }
    std::vector<play::Event> events;
    sim.step(now,cmds,[&](auto,auto){return pose;},blocker,events);
    for (const auto& e : events) {
        BM_INFO("camp %s",play::trace_line(e).c_str());
        if (e.kind==play::EvKind::FallStarted || e.kind==play::EvKind::Settled || e.kind==play::EvKind::Gathered)
            body(*sim.record(e.site));
        if (e.kind==play::EvKind::Settled) {
            landing.erase(e.site);
            const auto& t=*sim.record(e.site);
            impactAt=local(t.rest.base+t.rest.axis*(t.dims.height_mm*.00067));
            impactTick=now;
            impactType=Axe;
        }
        if (e.kind==play::EvKind::Contact) {
            play::Strike strike;
            auto& site=*sim.site(e.site);
            if (play::check_strike(sim.rules(),site,pose,blocker,strike)==play::Reject::None) {
                chipTick=now;
                chipPoint=local(strike.contact);
                auto out=feet-local(site.anchor.ecef);
                out.y=0;
                chipOut=normalize(out);
            }
        }
        if (e.kind==play::EvKind::FallStarted) {
            session->support_changed();
            notify("Timber!   Stand clear");
        }
        if (e.kind==play::EvKind::Gathered) notify(format("+%d timber pieces    /    C   Split wood",int(e.value)));
        if (e.kind==play::EvKind::CommitFailed) notify("Save busy  /  Try again");
    }
    if (craft) {
        const auto volume = stock()/unit*unit;
        if (!volume) notify("Gather at least 50 L of timber");
        else if (store.enqueue({{"mill",volume}})) {
            milled += volume;
            notify(format("+%d building bundles    /    B   Plan shelter",int(volume/unit)));
        }
    }
    if (build) {
        why = check(ghost);
        if (place && why.empty() && ch.grounded()) {
            auto p = global(ghost.p);
            if (store.enqueue({{"shelter",{p.x,p.y,p.z}},{"turn",turn}})) {
                construct(ghost);
                build = false;
                notify("Shelter built    /    16 bundles used");
            }
        }
    }
    if (sound) soundscape(false,game.settings?game.settings->volume:.8f);
    toggle = collect = craft = rotate = place = false;
}

// The main thread queues a short mono stream. No callback holds references
// to a visiting player, and a paused expedition drains to silence.
struct Expedition::Ambience {
    SDL_AudioStream* output=nullptr;
    uint32_t seed=60427;
    float gust=0,rustle=0,foot=0,knock=0,pop=0,phase=0,water=0,wind=0;
    ~Ambience() {
        if (output) SDL_DestroyAudioStream(output);
        SDL_QuitSubSystem(SDL_INIT_AUDIO);
    }
    float noise() {
        seed^=seed<<13; seed^=seed>>17; seed^=seed<<5;
        return float(seed>>8)*(2.f/16777216)-1;
    }
};

void Expedition::soundscape(bool start,float volume) {
    if (start) {
        if (!SDL_InitSubSystem(SDL_INIT_AUDIO)) {
            BM_WARN("Expedition audio unavailable: %s",SDL_GetError());
            return;
        }
        sound=std::make_shared<Ambience>();
        SDL_AudioSpec spec{};
        spec.format=SDL_AUDIO_F32;
        spec.channels=1;
        spec.freq=24000;
        sound->output=SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK,&spec,nullptr,nullptr);
        if (!sound->output || !SDL_ResumeAudioStreamDevice(sound->output)) {
            BM_WARN("Cannot open expedition audio: %s",SDL_GetError());
            sound.reset();
        } else BM_INFO("Expedition audio open at 24 kHz");
        return;
    }
    auto& a=*sound;
    if (stepTick==now) a.foot=1;
    if (chipTick==now || impactTick==now) a.knock=1,a.phase=0;
    int queued=SDL_GetAudioStreamQueued(a.output);
    if (queued<0) { sound.reset(); return; }
    float block[1440];
    const int count=1440-queued/4;
    if (count<240) return;
    auto weather=sky();
    float fire=0;
    for (const auto& [_,f]:session->state().fires) if (f.lit) {
        const double d=length(asLocal(metres(f.at))-feet);
        fire=std::max(fire,float(.2+.0008*f.heat)*std::max(0.f,1.f-float(d)*.084f));
    }
    float shore=0;
    for (auto p:waterSources) {
        const double dx=p.x-feet.x,dz=p.z-feet.z;
        shore=std::max(shore,1.f-float(dx*dx+dz*dz)*.006f);
    }
    float rain=snowing()?0:weather.rain_pct*.01f;
    const float strength=(.04f+.0012f*weather.cloud_pct)*(.76f+.24f*std::sin(float(now)*.017f));
    for (int i=0;i<count;++i) {
        float n=a.noise();
        a.gust+=.035f*(n-a.gust);
        a.rustle+=.39f*(n-a.rustle);
        a.wind+=.00035f*(strength-a.wind);
        a.water+=.00027f*(shore-a.water);
        if (a.noise()>.9991f) a.pop=1;
        float mix=a.gust*a.wind+.041f*rain*n+.075f*a.water*a.rustle;
        mix+=fire*(.046f*a.rustle+.145f*n*a.pop);
        mix+=a.foot*(.32f*a.gust+(.035f+.046f*snow.cover)*a.rustle);
        mix+=a.knock*(.15f*std::sin(a.phase)+.15f*a.rustle+.068f*a.knock*n);
        block[i]=std::clamp(mix*volume,-.95f,.95f);
        a.foot*=.99915f;
        a.knock*=.99865f;
        a.pop*=.991f;
        a.phase+=.037f+.029f*a.knock;
    }
    if (!SDL_PutAudioStreamData(a.output,block,count*sizeof(float))) sound.reset();
}

TripJson Expedition::report() const {
    int down=0, falling=0, cleared=0;
    for (const auto& [_,tree] : sim.records()) {
        down += tree.state==play::TreeState::Downed;
        falling += tree.state==play::TreeState::Falling;
        cleared += tree.state==play::TreeState::Cleared;
    }
    TripJson pack=TripJson::object();
    for (auto [id,n]:session->state().pack) pack[play::find_item(id)->name]=n;
    return {{"audio",bool(sound)},{"restored",restoredField},{"field_hash",std::to_string(session->hash())},{"biome",biome},{"difficulty",difficulty},{"supplies",suppliesFound},{"temperature",sky().temperature},
            {"nearest_water_m",nearestWater},{"streams",streamBeds.size()},{"goals",goals},{"pack",pack},{"day",status.clock.day},{"fires",session->state().fires.size()},
            {"job",play::do_name(view.job.what)},{"hint",hint},{"objective",objective},{"message",message},
            {"warmth",view.warmth},{"fault",session->fault()},{"health",status.health.value},{"forecast",forecast},{"snow",snow.cover},{"tracks",snow.count},{"field",bool(field)},{"first_person",firstPerson},{"kit",hasGear},{"map",mapOpen},
            {"members",frameWood.size()},{"stones",stones},{"stumps_removed",removedStumps.size()},
            {"patches",nature.patches.size()},{"blocked",blocked},
            {"animals",int(fauna[0].spawned)+int(fauna[1].spawned)},{"alarm",fauna[0].alarm+fauna[1].alarm},
            {"tool",usingTool()?tools[selection.held-Axe].name:""},{"selection_count",selections},{"slot",selection.held_slot},{"wheel",selection.open},{"swings",swings},
            {"clock_s",status.clock.second_of_day},{"hunger",status.hunger.value},{"hotbar",hotbar()},
            {"down",down},{"falling",falling},{"near_holder",hungNear},{"cleared",cleared},{"stock_cm3",stock()},{"milled_cm3",milled},
            {"bundles",kits()},{"huts",huts.size()},{"aim",aim},{"live_bodies",trunks.size()},
            {"placement",why},{"save_failed",store.failed.load()},{"pending",store.pending()},
            {"tree_hash",format("%016llx",(unsigned long long)sim.state_hash())}};
}

// Test routes use the same tick commands as the keyboard. Move only the test
// actor, without synthesizing events, bypassing stock checks or spawning trees.
bool Expedition::action(Game& game, const std::string& cmd, double t, TripJson& results, bool& failed) {
    if (cmd.starts_with("time ")) {
        setHour(std::stod(cmd.substr(5)));
        return true;
    }
    if (!cmd.starts_with("camp ")) return false;
    auto op = cmd.substr(5);
    bool ok = true;
    if (op.starts_with("ingredient ")) {
        const auto id=std::stoull(op.substr(11));
        auto tray=ingredients();
        ok=book && cookbook && std::find(tray.begin(),tray.end(),id)!=tray.end();
        if (ok) {
            for (int i=0;i<12 && (row>=int(tray.size()) || tray[row]!=id);++i) menuKey(SDL_SCANCODE_DOWN);
            menuKey(SDL_SCANCODE_E);
        }
    } else if (op.starts_with("key ")) {
        auto name=op.substr(4);
        const auto key=name=="enter"?SDL_SCANCODE_RETURN:name=="down"?SDL_SCANCODE_DOWN:name=="up"?SDL_SCANCODE_UP:
                       name.size()==1 && name[0]>='a' && name[0]<='z'?SDL_Scancode(SDL_SCANCODE_A+name[0]-'a'):SDL_SCANCODE_UNKNOWN;
        ok=key!=SDL_SCANCODE_UNKNOWN;
        if (book) menuKey(key);
        else readKeys(route,[&](auto k){return k==key;});
    } else if (op.starts_with("seek ") || op.starts_with("look ")) {
        // Move the test actor only. Picking and crafting still require normal keys, stock and time.
        auto item=std::stoull(op.substr(5));
        auto at=item?findSource(item,{feet.x,feet.y,feet.z}):std::optional<forge::DVec3>({0,0,0});
        ok=at.has_value();
        if (at) {
            at->y=terrain.ground(at->x,at->z);
            for (int k=0;k<16;++k) {
                const double a=k*forge::kPi/8;
                const double range=op.starts_with("look ")?1.05:item>=100 && item<120?.32:.86;
                auto p=play::on_ground(terrain,at->x+range*std::sin(a),at->z+range*std::cos(a));
                if (terrain.blocked(p+forge::DVec3{0,1,0},*at) || !terrain.trunks(p.x,p.z,.62).empty()) continue;
                game.character().place(asLocal(p)+DVec3{0,.18,0},float(a));
                game.camera_rig().set_yaw(float(a));
                if (item==1 || item==103) game.camera_rig().set_pitch(-.98f);
                targetId=0;
                break;
            }
        }
    } else if (op=="survey") {
        auto data=survey();
        ok=data.at("complete").get<bool>();
        BM_INFO("Holme census %s",data.dump().c_str());
    } else if (op=="check crossings") {
        const Tree *lower=nullptr,*upper=nullptr;
        for (const auto& [_,tree]:sim.records()) if (tree.state==play::TreeState::Downed) {
            upper=lower;
            lower=&tree;
        }
        ok=upper && lower;
        if (ok) {
            if (upper->rest.tick<lower->rest.tick) std::swap(lower,upper);
            auto a=local(lower->rest.base),b=local(upper->rest.base);
            auto u=asLocal(frame.dir_to_local(lower->rest.axis)),v=asLocal(frame.dir_to_local(upper->rest.axis));
            const double la=lower->dims.height_mm*.001-.30,lb=upper->dims.height_mm*.001-.30;
            double clearance=1e9;
            for (double i=0;i<lb;i+=.0125) {
                auto delta=b+v*i-a;
                const auto j=std::clamp(dot(delta,u),0.,la);
                const auto radius=.0005*(lower->dims.base_diameter_mm*(1-.83*j/la)+upper->dims.base_diameter_mm*(1-.83*i/lb));
                clearance=std::min(clearance,length(delta-u*j)-radius);
            }
            BM_INFO("contact test stem clearance %.4f m",clearance);
            ok=clearance>=-.005;
        }
    } else if (op=="line up trees" || op=="line up holder") {
        // A real stand and a real strike, with only the walk to the cut scripted.
        ok=false;
        for (auto [id,_]:trunks) {
            if (sim.state_of(id)!=play::TreeState::Standing || (op=="line up holder" && id!=hungNear)) continue;
            auto& s=*sim.site(id);
            const auto root=frame.to_local(s.anchor.ecef);
            if (!terrain.ready(root.x,root.z,s.dims.height_mm*.001+2)) continue;
            auto neighbours=terrain.trunks(root.x,root.z,s.dims.height_mm*.001);
            if (op=="line up holder") {
                neighbours.clear();
                play::Trunk marker;
                marker.foot=root+forge::DVec3{0,0,3};
                neighbours.push_back(marker);
            }
            for (auto& t:neighbours) {
                if (t.key==id || play::flat_length(t.foot-root)<1.6) continue;
                auto dir=forge::normalize(play::flattened(t.foot-root));
                if (op=="line up trees") {
                    Tree trial{};
                    trial.site=id;
                    trial.dims=s.dims;
                    trial.fall.pivot=s.anchor.ecef+s.anchor.up()*sim.rules().cut_height_m;
                    trial.fall.direction=frame.dir_to_ecef(dir);
                    if (predictFall(trial).fall.end!=play::FallEnd::Lodged) continue;
                } else dir=dir*-1.;
                auto p=root-dir*(.55+s.dims.base_diameter_mm*.0005);
                if (!terrain.trunks(p.x,p.z,.48).empty()) continue;
                p.y=terrain.ground(p.x,p.z)+.18;
                float yaw=float(std::atan2(-dir.x,-dir.z));
                game.character().place(asLocal(p),yaw);
                game.camera_rig().set_yaw(yaw);
                ok=true;
                break;
            }
            if (ok) break;
        }
    } else if (op=="approach") {
        const Site* pick = nullptr;
        double best=1e6;
        for (auto [id,_] : trunks) {
            const auto& s = *sim.site(id);
            if (sim.state_of(id)!=play::TreeState::Standing || s.species!=eco::Species::Oak) continue;
            auto p = local(s.anchor.ecef);
            double score = flat(p-feet)-s.dims.base_diameter_mm*.04;
            if (score<best) { best=score; pick=&s; }
        }
        if ((ok=pick!=nullptr)) {
            auto p = local(pick->anchor.ecef);
            float yaw = std::atan2(float(-p.x),float(-p.z));
            p -= DVec3(Quat::yaw(yaw).rotate({0,0,-(.55f+pick->dims.base_diameter_mm*.0005f)}));
            p.y = groundY(p.x,p.z)+.45;
            game.character().place(p,yaw);
            game.camera_rig().set_yaw(yaw);
        }
    } else if (op=="hold") route.actions|=play::kUse;
    else if (op=="snow") selectForecast(Flurries);
    else if (op=="rain") selectForecast(Wet);
    else if (op=="auto") selectForecast(Auto);
    else if (op=="kit") route.actions|=takeKit;
    else if (op=="view") route.actions|=viewKey;
    else if (op=="map") route.actions|=mapKey;
    else if (op=="tools") toolKey=true;
    else if (op=="stow") toolKey=false;
    else if (op=="release") route.actions&=~play::kUse;
    else if (op=="capture hold") { route.active=false; route.actions|=play::kUse; }
    else if (op=="wheel hold") { route.actions|=play::kUse; route.wheel=true; }
    else if (op=="wheel hands") { route.dx=-70; route.dy=-100; }
    else if (op=="wheel close") route.wheel=false;
    else if (op.size()==6 && op.starts_with("slot ") && op[5]>='0' && op[5]<='9')
        route.numbers=1u<<play::slot_for_digit(op[5]-'0');
    else if (op=="gather") collect=true;
    else if (op=="craft") craft=true;
    else if (op=="build") toggle=true;
    else if (op=="place") place=true;
    else if (op=="inventory") book=!book;
    else if (op=="rotate") rotate=true;
    else if (op=="inside") {
        ok = !huts.empty() && flat(game.character().position()-huts.front().p)<1.35;
    }
    else if (op=="clearing") {
        ok=false;
        const auto old = feet;
        facing = 0;
        turn = 0;
        for (int z=0;z<=10 && !ok;++z) for (int x=-7;x<=7 && !ok;++x) {
            feet={double(x),groundY(x,z)+.25,double(z)};
            Hut h;
            if (check(h).empty()) {
                game.character().place(feet,0);
                game.camera_rig().set_yaw(0);
                ok=true;
            }
        }
        feet=old;
    } else if (op=="falling") ok=report()["falling"]==1;
    else if (op=="down") ok=report()["down"]==1;
    else if (op=="built") ok=huts.size()==1 && !store.failed && !store.pending();
    else if (op=="collected") ok=stock()>0 && report()["down"]==0;
    else if (op=="empty") ok=stock()==0 && huts.empty() && kits()==0;
    else if (op=="ready") ok=game.spawned() && game.character().grounded();
    else ok=false;
    results.push_back({{"check",cmd},{"t",t},{"pass",ok},{"detail",report()}});
    failed |= !ok;
    BM_INFO("camp route %s %s %s",cmd.c_str(),ok?"PASS":"FAIL",report().dump().c_str());
    return true;
}
} // namespace bm
