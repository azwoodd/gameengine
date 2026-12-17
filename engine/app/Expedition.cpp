#include "app/Expedition.hpp"
#include <sstream>
#include "app/FieldAudio.hpp"
#include "gameplay/Game.hpp"
#include "forge/gameplay/MapView.hpp"
#include "forge/gameplay/Snowpack.hpp"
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
    acceleratedHeadless=!r;
    boundary=home?800:1050;
    fauna=play::Wildlife(1e6);
    fauna.range_pack=fs::exists("D:/WorldForge/assets/range-v1/index.json");
    const double lat=doc.at("pin")[0], lon=doc.at("pin")[1];
    latitude=lat;
    fauna.natives=play::natives_of(lat,lon);
    northAmerica=lon>=-168 && lon<=-52 && lat>=25 && lat<=64;
    region=home?"HOLME WOOD":format("%.4f   %.4f",lat,lon);
    biome=climateZone(lat,lon,int(groundY(0,0)));
    nature.polar=biome=="Ice";
    nature.subarctic=biome=="Tundra" || std::abs(lat)>62;
    if (!home) drainage(dir,r);
    play::FieldConfig config;
    config.world_seed=seed;
    weatherSeed=config.weather_seed=forge::mix64(seed ^ forge::mix64(uint64_t(std::llround((lat+90)*1e7))) ^
                                                   uint64_t(std::llround((lon+180)*1e7)));
    config.rules.forage.plenty=1.85; // Adds sites without changing any existing key or its yield.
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
    config.rules.pack.external_tools=true;
    config.rules.loan_rope=true;
    config.rules.loan_cord=20;
    config.rules.freight=true;
    config.rules.hand.carry_kg=155;
    config.rules.hand.lift_kg=105;
    config.landing=frame;
    config.survival.start_hour=0;
    config.climate.elevation_m=std::clamp(int(groundY(0,0)),-500,9000);
    config.climate.southern=doc.at("pin")[0].get<double>()<0;
    sessionClimate=config.climate;
    config.habitat=[this](auto p) {
        auto q=local(p);
        return forageHabitat(q.x,q.z);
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
    wardrobe.load(dir/"saves");
    openVisit(dir/"saves",doc.dump());
    placesFile=dir/"saves"/"arrangement.json";
    recallPlaces();
    if (r) { art(*r,dir); prepareHud(*r); soundscape(true); }
    std::vector<Hut> loaded;
    loaded.swap(huts);
    for (auto hut : loaded) construct(hut);
    syncCamp();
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
        traceTimber(change);
        growTrees();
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
    nature.coastTick=session->tick();
    view=session->view();
    status=view.body;
    refreshPack();
    session->set_commit([this](const play::Change& change) {
        // Unpaced simulations can outstrip the journal writer. Drain before
        // its hard cap without stalling interactive frames or retrying orders.
        if (acceleratedHeadless && store.backlogged() && !store.flush()) return false;
        if (!store.enqueue({{"field",TripJson::binary(play::encode_change(change,frame))}})) return false;
        traceTimber(change);
        if (autoRefill && change.what!=play::Do::Drop && change.what!=play::Do::Store && change.what!=play::Do::ReturnTool)
            for (const auto& d:change.pack) if (d.count<0) refillDue=true;
        return true;
    });
    visitOpen=true;
}

bool Expedition::finishVisit() {
    keepPlaces();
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
    if (snowBody!=~0u) physics.remove(snowBody);
    for (auto [_,bodyId] : trunks) physics.remove(bodyId);
    for (auto b : hutBodies) physics.remove(b);
    for (auto b : campBodies) physics.remove(b);
    nature.campRocks=false;
    nature.quarried.clear();
    for (auto& [_,cl]:clusters) for (auto& rock:cl.rocks) if (rock.body!=~0u) physics.remove(rock.body);
    for (auto& [_,piece]:woodBodies) physics.remove(piece.body);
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
            require(site.key()==tree.site && flat(local(site.anchor.ecef))<1e6 && nature.surveys->ready(local(site.anchor.ecef).x,local(site.anchor.ecef).z,0),"invalid camp tree address");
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
                    forge::length(tree.rest.base-sim.site(tree.site)->anchor.ecef)<6. &&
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
        require(kits()>=cost && nature.surveys->ready(h.p.x,h.p.z,0) && std::abs(h.p.y-groundY(h.p.x,h.p.z))<2 &&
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
    if (!streamDistance.empty()) std::erase_if(tile.understory,[&](const auto& plant) {
        return streamBank(offset.x+plant.local.x,offset.z+plant.local.z)<.32;
    });
    for (const auto& c : eco::accept_owned({owner},cfg)) {
        const auto tree = eco::make_site(c,ground);
        const auto trunk=local(tree.anchor.ecef);
        if (nature.shelf.available()) {
            const auto shore=nature.shelf.sample(trunk.x,trunk.z,nature.coastDistance(trunk.x,trunk.z));
            if (shore.marine && shore.sill<3.55f) continue;
        }
        if (!streamDistance.empty() && streamBank(trunk.x,trunk.z)<.35) continue;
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
            Rock rock{at,p.up,p.scale,p.yaw};
            if (!session->state().quarried.contains(play::rock_key(rock.centre()))) cl.rocks.push_back(rock);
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

void Expedition::growTrees() {
    const auto& state=session->state();
    while (plantings.size()<state.planted.size()) {
        const auto index=uint32_t(plantings.size());
        const auto pos=metres(state.planted[index].at);
        require(nature.surveys->ready(pos.x,pos.z,0) && std::abs(pos.y-groundY(pos.x,pos.z))<3,"Invalid planted tree root");
        Site s;
        s.anchor.ecef=s.cand.foot=frame.to_ecef(pos);
        s.cand.tile=forge::tile_at(s.anchor.ecef,forge::kChunkLevel);
        s.anchor.tile_key=forge::tile_key(s.cand.tile);
        // A separate layer prevents collisions with the generated forest at this tile/index.
        constexpr uint32_t plantedLayer=101;
        s.cand.tuple={cfg.world_seed,plantedLayer,eco::kGroupWoody,1,s.anchor.tile_key,index};
        s.cand.key=eco::natural_site_key(s.cand.tuple);
        forge::DVec3 east,north,up;
        eco::ellipsoid_enu(s.anchor.ecef,east,north,up);
        s.anchor.orient=forge::transpose(forge::DMat3::from_rows(east,up,-north));
        s.species=eco::Species::Birch;
        s.dims=eco::site_dimensions(s.key(),s.species);
        plantings.push_back(s);
        groundStale=true;
    }
    // Promote on a committed tick so a replay knows the site before its first strike.
    while (matureTrees<plantings.size() && state.planted[matureTrees].growth(state.tick)>=1.) {
        sim.include_site(plantings[matureTrees++]);
        nearOrigin.x=1e8;
    }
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
    auto attachTrunk=[&](const Site& tree) {
        auto p = local(tree.anchor.ecef);
        if (flat(p-feet)>18 || trunks.contains(tree.key()) || sim.state_of(tree.key())!=play::TreeState::Standing) return;
        sim.include_site(tree);
        // Solid exactly where the bark is drawn, with its lean and taper.
        CollisionData bark;
        bark.kind=CollisionKind::Convex;
        for (float h:{-.2f,tree.dims.bole_mm*.001f}) for (int i=0;i<10;++i)
            bark.vertices.push_back(trunkFace(tree,h,i*kPi/5-float(tree.key()%6283)*.001f));
        trunks[tree.key()] = physics.add_static(PhysicsWorld::build_shape(bark),p,{},.7f,treeTag);
    };
    for (const auto& [_,cl] : clusters)
        if (flat(feet-cl.center)<=180) for (const auto& tree:cl.sites) attachTrunk(tree);
    for (size_t i=0;i<matureTrees;++i) attachTrunk(plantings[i]);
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

// Where a felled stem comes to rest: ahead of its stump, across the ground, rocks, other stumps and loose
// timber on either side of its balance point. A crossing log is a support. Unload the top one first so
// removing its support can't leave a saved log floating or credit its timber twice.
// Sampled at prediction and again before settlement. The frozen result is shared by rendering, collision,
// gathering and the camp record, never solved again on a replay.
play::RestPose Expedition::rest(const Tree& tree,DVec3 dir) const {
    const double len=tree.dims.height_mm*.001-.30,radius=tree.dims.base_diameter_mm*.0005;
    play::Stem shape;
    shape.length=len;
    shape.butt_radius=radius;
    const auto pivot=frame.to_local(tree.fall.pivot);
    const auto stumps=terrain.stumps(pivot.x,pivot.z,len+2);
    // Only actual loose timber can support a new fall. The old tree journal
    // keeps its original rest pose even after the trunk has been hauled away.
    const auto& logs=session->state().logs;
    const auto need=[&](double d,const forge::DVec3& p) {
        // The outer crown gives under the weight.
        const double stem=radius*(1-.83*d/len),crown=std::clamp((d/len-.53)*3.,0.,1.)*std::min(len*.047,.68);
        const double ground=groundY(p.x,p.z);
        RayHit floor;
        const bool supported=physics.raycast({p.x,ground+3,p.z},{0,-6,0},floor,false) &&
            ((floor.user>>48)==0x5746 || (floor.user>>48)==0x524f);
        double high=(supported?floor.point.y:ground)+std::max(stem,crown);
        for (const auto& k:stumps) {
            if (k.key==tree.site) continue;
            const double side=std::hypot(p.x-k.foot.x,p.z-k.foot.z)-k.radius;
            if (side<stem) high=std::max(high,k.foot.y+k.height+std::sqrt(stem*stem-std::pow(std::max(0.,side),2)));
        }
        // Resolve the vertical contact with other tapered stems analytically
        // at this sample. A downward ray can miss a thin, sloping log.
        for (const auto& [other,log]:logs) {
            if (log.where!=play::Where::Ground) continue;
            auto q=metres(log.a);
            const auto delta=metres(log.b)-q;
            const double size=length(delta);
            if (size<.001 || std::hypot(p.x-q.x,p.z-q.z)>size+1) continue;
            const auto u=delta*(1/size);
            const double s=std::clamp(((p.x-q.x)*u.x+(p.z-q.z)*u.z)/std::max(.001,1-u.y*u.y),0.,size);
            q=q+u*s;
            const double side=std::hypot(p.x-q.x,p.z-q.z);
            const double contact=stem+(log.timber.shape==play::Shape::Round? .0005*(log.timber.a_mm+(log.timber.b_mm-log.timber.a_mm)*s/size):play::half_thickness(log.timber))+.008;
            if (side<contact) high=std::max(high,q.y+std::sqrt((contact*contact-side*side)/std::max(.1,1-u.y*u.y)));
        }
        return high;
    };
    const auto pose=play::come_to_rest(shape,pivot,radius,{dir.x,0,dir.z},need);
    return {now,frame.to_ecef(pose.butt),frame.dir_to_ecef(pose.axis)};
}

std::pair<DVec3,DVec3> Expedition::flightPose(const Tree& tree,const Flight& path,float alpha) const {
    const auto& fall=path.fall;
    const double t=std::clamp((now-path.start+double(alpha))/duration,0.,1.);
    const double u=std::min(t/.88,1.),sample=u*fall.rest.seconds;
    auto hi=std::lower_bound(fall.track.begin(),fall.track.end(),sample,
        [](const auto& pose,double time){return pose.seconds<time;});
    auto axis=hi==fall.track.end()?fall.rest.axis:hi->axis;
    if (hi!=fall.track.end() && hi!=fall.track.begin()) {
        auto lo=std::prev(hi);
        axis=play::lerp3(lo->axis,axis,(sample-lo->seconds)/std::max(.000001,hi->seconds-lo->seconds));
    }
    auto base=local(tree.fall.pivot);
    if (fall.end!=play::FallEnd::Lodged) {
        const double blend=std::clamp((u-.56)/.44,0.,1.);
        axis=play::lerp3(axis,frame.dir_to_local(path.finalPose.axis),blend*blend*(3-2*blend));
        const auto off=local(path.finalPose.base)-base;
        const double ahead=blend*(2-blend);
        base=base+DVec3{off.x*ahead,off.y*blend*blend*blend,off.z*ahead};
    }
    const double bounce=std::max(0.,(t-.88)/.12);
    axis.y+=.043*std::abs(std::sin(bounce*2*kPi))*(1-bounce);
    return {base,asLocal(forge::normalize(axis))};
}

void Expedition::body(const Tree& tree) {
    if (tree.state==play::TreeState::Standing) return;
    if (auto it=trunks.find(tree.site);it!=trunks.end()) {
        physics.remove(it->second);
        trunks.erase(it);
    }
    if (!stumpBodies.contains(tree.site) && !stumpGone(tree.site)) {
        const float r=tree.dims.base_diameter_mm*.00045f;
        stumpBodies[tree.site]=physics.add_static(PhysicsWorld::box_shape({r,.15f,r}),local(tree.fall.pivot)-DVec3{0,.15,0},{},.7f,stumpTag);
    }
    if (tree.state!=play::TreeState::Downed || session->state().trees.contains(tree.site)) return;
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

void Expedition::adoptDown(const Tree& t) {
    if (t.state!=play::TreeState::Downed || session->state().trees.contains(t.site)) return;
    play::StemFact f;
    if (!play::whole_stem(t.dims,sim.rules().timber,t.site,t.species,t.stem,f.timber)) return;
    f.butt=frame.to_local(t.rest.base);
    f.tip=f.butt+frame.dir_to_local(t.rest.axis)*(f.timber.length_mm*.001);
    // An explicit handover retains the holder, even on a retry after a failed write.
    if (auto it=landing.find(t.site);it!=landing.end() && it->second.fall.end==play::FallEnd::Lodged) {
        f.holder=it->second.fall.holder;
        f.held_at=it->second.fall.held_at;
    } else if (frame.dir_to_local(t.rest.axis).y>.15) {
        auto predicted=predictFall(t);
        if (predicted.fall.end==play::FallEnd::Lodged && length(predicted.fall.rest.axis-frame.dir_to_local(t.rest.axis))<.001)
            f.holder=predicted.fall.holder,f.held_at=predicted.fall.held_at;
    }
    f.branches_cm3=f.timber.volume_cm3/4;
    f.crown_mm=t.dims.crown_radius_mm;
    auto report=session->adopt(f);
    if (report.phase==play::Phase::Done) body(t);
    else if (!report.text.empty()) notify(report.text);
}

void Expedition::traceTimber(const play::Change& c) {
    nature.tracks.update(c);
    if (c.what==play::Do::Secure && (c.resource>>32)) jointMaterials[c.resource]=c.item==play::item::Nail;
    if (c.what==play::Do::Moved) groundStale=true;
    // A member retains its loose log id when built in or taken down.
    if (c.what==play::Do::Place || c.what==play::Do::Position) return;
    GrainOrigin source;
    if (c.what==play::Do::Sever) {   // both halves keep the grain they had
        const auto it=grainOrigins.find(c.members_gone.front());
        if (it==grainOrigins.end()) return;
        source=it->second;
        grainOrigins.erase(it);
        const int whole=c.members.front().timber.length_mm+c.count+c.members.back().timber.length_mm;
        for (const auto& half:c.members) {
            auto origin=source;
            origin.lengthMM=half.timber.length_mm;
            if (half.id!=c.members.front().id) origin.fromMM+=whole-origin.lengthMM;
            grainOrigins.try_emplace(half.id,origin);
        }
        return;
    }
    for (auto id:c.logs_gone) {
        auto it=grainOrigins.find(id);
        if (it==grainOrigins.end()) continue;
        source=it->second;
        grainOrigins.erase(it);
    }
    for (const auto& piece:c.logs) {
        auto origin=source;
        origin.lengthMM=piece.timber.length_mm;
        if (piece.id!=c.logs.front().id) {
            // The tip child ends at its parent's tip. Subtraction includes
            // the actual kerf without assuming the current saw settings.
            if (c.what==play::Do::Saw) origin.fromMM+=std::max(0,source.lengthMM-origin.lengthMM);
            if (c.what==play::Do::Halve) origin.quadrant+=piece.timber.shape==play::Shape::HalfRound?2:1;
        }
        grainOrigins.try_emplace(piece.id,origin);
    }
}

void Expedition::syncWood() {
    const auto& state=session->state();
    auto moving=session->moving();
    if (woodVersion==state.changes && moving.empty() && !woodMoving) return;
    woodVersion=state.changes;
    woodMoving=!moving.empty();
    std::set<uint32_t> live;
    auto add=[&](auto& l) {
        live.insert(l.id);
        auto old=woodBodies.find(l.id);
        if (old!=woodBodies.end()) {
            if (old->second.a==l.a && old->second.b==l.b) return;
            physics.remove(old->second.body);
        }
        auto a=asLocal(metres(l.a)), b=asLocal(metres(l.b));
        float x=l.timber.a_mm*.0005f,z=float(play::half_thickness(l.timber));
        if (l.timber.shape==play::Shape::QuarterRound) x*=.5f;
        auto axis=Vec3(normalize(b-a));
        auto rot=std::abs(axis.y)>.99999f?Quat{}:alignUp(axis);
        if (l.timber.shape==play::Shape::Sawn && state.members.contains(l.id)) {
            rot=Quat::yaw(std::atan2(axis.x,axis.z))*Quat::axis_angle({1,0,0},std::acos(std::clamp(axis.y,-1.f,1.f)));
            if (auto it=state.twists.find(l.id);it!=state.twists.end()) rot=rot*Quat::yaw(it->second*kPi/180);
        }
        auto id=physics.add_static(PhysicsWorld::box_shape({x,float(length(b-a)*.5),z}),(a+b)*.5,rot,.7f,woodTag);
        woodBodies[l.id]={l.a,l.b,id};
        groundStale=true;
    };
    // A stem hung up in another tree is as solid as one on the ground (Aaron, 15 December: it was a ghost).
    for (auto& [id,l]:state.logs) if ((l.where==play::Where::Ground || l.where==play::Where::Hung) &&
        std::none_of(moving.begin(),moving.end(),[&](auto& p){return p.first==id;})) add(l);
    for (auto& [_,m]:state.members) add(m);
    std::erase_if(woodBodies,[&](auto& p){
        if (live.contains(p.first)) return false;
        groundStale=true;
        physics.remove(p.second.body);
        return true;
    });
}

void Expedition::notify(std::string s) { message = std::move(s); messageUntil = int(now)+125; }
namespace {
constexpr SDL_Scancode digits[] = { SDL_SCANCODE_1,SDL_SCANCODE_2,SDL_SCANCODE_3,SDL_SCANCODE_4,SDL_SCANCODE_5,
                                   SDL_SCANCODE_6,SDL_SCANCODE_7,SDL_SCANCODE_8,SDL_SCANCODE_9,SDL_SCANCODE_0 };
constexpr std::pair<SDL_Scancode,unsigned> actions[] = {
    {SDL_SCANCODE_PAGEUP,1u<<25},{SDL_SCANCODE_PAGEDOWN,1u<<26},
    {SDL_SCANCODE_K,1u<<20},{SDL_SCANCODE_LEFT,1u<<21},{SDL_SCANCODE_RIGHT,1u<<22},
    {SDL_SCANCODE_UP,1u<<23},{SDL_SCANCODE_DOWN,1u<<24},
    {SDL_SCANCODE_O,oneEndKey},{SDL_SCANCODE_B,play::kBuild},{SDL_SCANCODE_E,play::kInteract},{SDL_SCANCODE_R,play::kRotate},
    {SDL_SCANCODE_C,play::kCraft},{SDL_SCANCODE_I,play::kBag},
    {SDL_SCANCODE_Q,512},{SDL_SCANCODE_H,1024},{SDL_SCANCODE_Z,2048},{SDL_SCANCODE_J,4096},
    {SDL_SCANCODE_X,8192},{SDL_SCANCODE_N,16384},{SDL_SCANCODE_U,32768},{SDL_SCANCODE_Y,65536},
    {SDL_SCANCODE_BACKSPACE,131072},{SDL_SCANCODE_G,524288},{SDL_SCANCODE_L,262144},{SDL_SCANCODE_F,64},{SDL_SCANCODE_V,128},{SDL_SCANCODE_M,256}
};
void readKeys(play::WheelInput& in, auto down) {
    in.escape |= down(SDL_SCANCODE_ESCAPE) || down(SDL_SCANCODE_TAB);
    for (int i=0;i<10;++i) if (down(digits[i])) in.numbers |= 1u<<i;
    for (auto [key,bit] : actions) if (down(key)) in.actions |= bit;
}
}

std::int64_t Expedition::count(play::ItemId id) const {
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
        bool back=key==SDL_SCANCODE_ESCAPE || key==SDL_SCANCODE_TAB;
        if (pauseOpen && wardrobe.open) {
            auto& w=wardrobe;
            if (back || key==SDL_SCANCODE_P || key==SDL_SCANCODE_W) { w.value=w.prior; w.open=false; }
            else if(key==SDL_SCANCODE_RETURN) w.apply();
            else if(key==SDL_SCANCODE_UP) w.row=(w.row+Wardrobe::Count-1)%Wardrobe::Count;
            else if(key==SDL_SCANCODE_DOWN) w.row=(w.row+1)%Wardrobe::Count;
            else if(key==SDL_SCANCODE_LEFT || key==SDL_SCANCODE_RIGHT) w.edit(key==SDL_SCANCODE_LEFT?-1:1);
            else if(key==SDL_SCANCODE_A || key==SDL_SCANCODE_D) w.turn+=key==SDL_SCANCODE_A?-.45f:.45f;
            else if(key==SDL_SCANCODE_Z) w.closeup=!w.closeup;
            return;
        }
        if (key==SDL_SCANCODE_P || (back && (pauseOpen || (!book && !mapOpen && !build && !campMode && !freeLay && !selection.open)))) {
            pauseOpen=!pauseOpen;
            if (pauseOpen) adminMessage.clear();
            progressOpen=false;
            resume=!pauseOpen;
            leave.stay();
            taps={};
            toolKey=false;
            return;
        }
        if (pauseOpen) {
            if (key==SDL_SCANCODE_J) progressOpen=!progressOpen;
            if (progressOpen) return;
            if(key==SDL_SCANCODE_W && wardrobe.available && !status.collapsed) {
                wardrobe.prior=wardrobe.value;
                wardrobe.open=true;
                wardrobe.error=false;
                return;
            }
            if (key==SDL_SCANCODE_F || key==SDL_SCANCODE_U) {
                if (key==SDL_SCANCODE_U && autoRefill) {
                    autoRefill=refillDue=false;
                    adminMessage="Auto-refill off";
                } else if (!store.failed && session->refill()) {
                    if (key==SDL_SCANCODE_U) autoRefill=true;
                    refreshPack();
                    view=session->view();
                    adminMessage=key==SDL_SCANCODE_U?"Auto-refill on for this session":"Pack stocked";
                } else adminMessage="Refill failed";
            }
            if (key==SDL_SCANCODE_C) {  // creative: the pack kept stocked, every meter kept full, nothing harms
                creative=!creative;
                autoRefill=creative;
                refillDue=false;
                if (creative && !store.failed && session->refill()) refreshPack();
                if (creative) session->fill_body();
                view=session->view();
                status=view.body;
                keepPlaces();
                adminMessage=creative?"Creative mode   /   pack always stocked, no hunger, thirst or harm":"Survival mode";
            }
            if (key==SDL_SCANCODE_T) {
                const auto dir=Quat::yaw(facing).rotate({0,0,-1});
                if (!store.failed && session->supply_timber({feet.x,feet.y,feet.z},{dir.x,0,dir.z})) {
                    syncWood();
                    view=session->view();
                    adminMessage="20 pieces of timber stacked nearby";
                } else adminMessage="No delivery. Check space and save status.";
            }
            if (key==SDL_SCANCODE_H && session->heal()) { view=session->view(); status=view.body; }
            if (key==SDL_SCANCODE_N && !fauna.mounted && !view.job.request && !view.shoulder && !view.rope.tied) {
                noclip=!noclip;
                landAdmin=!noclip;
            }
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
    if (book && !cookbook && captured && e.type==SDL_EVENT_MOUSE_MOTION) {
        stockPointer(e.motion.xrel,e.motion.yrel,0);
        return;
    }
    if (book && !cookbook && captured && e.type==SDL_EVENT_MOUSE_BUTTON_DOWN) {
        stockPointer(0,0,e.button.button,(SDL_GetModState()&SDL_KMOD_SHIFT)!=0);
        resume=!book;
        return;
    }
    if (book && !cookbook && captured && e.type==SDL_EVENT_MOUSE_BUTTON_UP) {
        stockRelease();
        resume=!book;
        return;
    }
    if (book && cookbook && captured && e.type==SDL_EVENT_MOUSE_MOTION) {
        aimMat(e.motion.xrel,e.motion.yrel);
        return;
    }
    if (book && captured && e.type==SDL_EVENT_KEY_DOWN && !e.key.repeat) {
        menuKey(e.key.scancode==SDL_SCANCODE_TAB?SDL_SCANCODE_ESCAPE:e.key.scancode);
        resume=!book;
        return;
    }
    if (book && captured && cookbook && e.type==SDL_EVENT_MOUSE_BUTTON_DOWN) {
        menuKey(e.button.button==SDL_BUTTON_LEFT?SDL_SCANCODE_E:SDL_SCANCODE_R);
        resume=!book;
        return;
    }
    if (book && captured && e.type==SDL_EVENT_MOUSE_WHEEL) {
        if (!cookbook) stockWheel(e.wheel.y>0?1:-1);
        else menuKey(e.wheel.y>0 ? SDL_SCANCODE_UP : SDL_SCANCODE_DOWN);
        return;
    }
    if (e.type==SDL_EVENT_MOUSE_WHEEL && captured && mapOpen)
        mapZoom=std::clamp(mapZoom+(e.wheel.y>0?1:-1),0,3);
    if (e.type==SDL_EVENT_MOUSE_WHEEL && captured && !mapOpen && !selection.open)
        scroll+=e.wheel.y>0?1:-1;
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
        if (pauseOpen && session->unsaved() && !store.failed && !store.pending()) {
            session->save();
            view=session->view();
            syncWood();
        }
        // Flush pending wheel edges and consume the key that resumed play.
        in={};
        play::WheelInput idle{};
        if (scripted) idle=route;
        else {
            const auto* physical=SDL_GetKeyboardState(nullptr);
            readKeys(idle,[&](auto k){return physical[k];});
            const auto mouse=SDL_GetMouseState(nullptr,nullptr);
            if (mouse&SDL_BUTTON_LMASK) idle.actions|=play::kUse;
            if (mouse&SDL_BUTTON_RMASK) idle.actions|=easeKey;
        }
        idle.menu=true;
        selection=wheel.update(idle,[this](auto item){return count(item);});
        wheel.take();
        controlsActive=false;
        approach={};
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
        const auto mouse=SDL_GetMouseState(nullptr,nullptr);
        if (mouse&SDL_BUTTON_LMASK) keys.actions|=play::kUse;
        if (mouse&SDL_BUTTON_RMASK) keys.actions|=easeKey;
        keys.active=captured && !newCapture && !(in.toggle_cursor && !keys.escape);
    }
    if (!selection.open) toolsPage=toolKey && hasGear && !keys.wheel;
    if (toolsPage) keys.wheel=toolKey;
    if (!scripted) toolKey=false;
    for (int i=0;i<10;++i) {
        if (toolsPage) wheel.assign_tool_sector(i,tools[i].id);
        else wheel.assign(i,belt[i].id);
    }
    taps={};
    newCapture=false;
    route.dx=route.dy=0;
    route.numbers=0;
    route.escape=false;
    route.actions&=play::kUse|easeKey;
    route.active=true; // capture transitions withhold the click for one frame
    controlsActive=keys.active;
    bool bag=bool(keys.actions&play::kBag);
    bool closeMap=mapOpen && keys.active && (keys.escape || bag || ((keys.actions&mapKey) && !mapKeyHeld));
    mapKeyHeld=bool(keys.actions&mapKey);
    bool closing=book && keys.active && keys.escape;
    bagDown=bag;
    keys.menu=book || mapOpen;
    if (keys.escape && freeLay && !mapOpen && !book && !build && !campMode && !selection.open) {
        freeLay=false;
        stackGhost.id=layGhost.id=0;
        in.toggle_cursor=in.escape=false;
        keys.escape=false;
    }
    if (keys.escape && (mapOpen || book || build || campMode || selection.open)) {
        if (!mapOpen && !selection.open && !book) build=campMode=false;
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
    if (closing) book=false,chestId=0;
    if (closeMap) mapOpen=false;
    if (!selection.look || selection.open || keys.menu || !keys.active) in.look_x=in.look_y=0;
    if (keys.menu || selection.open || !keys.active || status.collapsed || view.job.what==play::Do::Rest) {
        in.move_x=in.move_y=0;
        in.jump=in.crouch=in.prone=false;
    }
    if (restDue && now>=restDue) {
        play::Order rest{play::Do::Rest};
        rest.count=sleepHours();
        orders.push_back(rest);
        restDue=0;
    }
    if (bedSite && (view.job.what==play::Do::Rest || now-bedSince<20)) in.prone=true;  // asleep in the bedroll
    else bedSite=0;
    if (archer.now.phase==play::BowPhase::Draw || archer.now.phase==play::BowPhase::Hold) {
        const float pace=float(play::find_bow(archer.now.bow)->pace);  // nobody runs with the string drawn
        in.move_x*=pace;
        in.move_y*=pace;
        in.sprint=false;
    }
    approach.manual=std::hypot(in.move_x,in.move_y)>.04f || in.jump || in.prone || in.crouch ||
        std::abs(in.look_x)+std::abs(in.look_y)>.035f;
    if (approach.until) {
        if (approach.manual || !keys.active || keys.menu || keys.escape || selection.open ||
            !(keys.actions&play::kUse) || selection.held!=strokeTool || status.collapsed ||
            view.job.request || view.shoulder || view.rope.tied || build || campMode || swimming) {
            approach.until=0;
        } else if (now<approach.until) {
            // Feed the normal controller so Jolt resolves trees, logs and steps.
            auto delta=approach.goal-feet;
            delta.y=0;
            double distance=length(delta);
            if (distance>.048) {
                auto toward=delta*(1./distance);
                auto probe=feet+toward*std::min(.42,distance);
                if (std::abs(groundY(probe.x,probe.z)-feet.y)>.44 || basin(probe.x,probe.z).depth>.55) {
                    approach.until=now;
                } else {
                    const auto localMove=Quat::yaw(float(bearing*forge::kPi/180)).rotate(Vec3(toward));
                    const float amount=std::min(.91f,float(distance)*4.f);
                    in.move_x=localMove.x*amount;
                    in.move_y=-localMove.z*amount;
                    in.sprint=false;
                }
            }
        }
    }
    if (view.rope.path.size()>1 && !pulley) {
        auto lead=asLocal(view.rope.path[1]-view.rope.path[0]);
        auto localLine=Quat::yaw(float(bearing*forge::kPi/180)).rotate(Vec3(lead));
        float len=std::max(.001f,std::hypot(localLine.x,localLine.z));
        float x=localLine.x/len,y=-localLine.z/len;
        // Only resist the component stretching the rope. Stepping back to
        // slacken it and circling a snag must remain possible at full tension.
        float resist=std::min(0.f,in.move_x*x+in.move_y*y)*float(1-view.pace);
        in.move_x-=resist*x;
        in.move_y-=resist*y;
        // It gives back what was drawn out too far. A little over is left alone: whoever leans into a rope at its
        // end stands still there, and does not step to and fro.
        const float back=std::clamp(float(view.rope.over_m-.12)*4,0.f,.6f);
        in.move_x+=back*x;
        in.move_y+=back*y;
        in.sprint=false;
    } else if (fauna.led && !fauna.mounted && leadLine.length()>0) {  // the lead is as long as it is
        const auto path=leadLine.path();
        const auto line=asLocal(path[path.size()-2]-path.back());
        const auto turned=Quat::yaw(float(bearing*forge::kPi/180)).rotate(Vec3(line));
        const float len=std::max(.001f,std::hypot(turned.x,turned.z)),x=turned.x/len,y=-turned.z/len;
        const float taut=std::clamp(float((leadOver+.15)/.25),0.f,1.f);
        const float away=std::min(0.f,in.move_x*x+in.move_y*y)*taut,back=std::clamp(float(leadOver-.4)*3,0.f,.6f);
        in.move_x+=(back-away)*x;
        in.move_y+=(back-away)*y;
        if (taut>0) in.sprint=false;
    } else {
        in.move_x*=float(view.pace*view.footing);
        in.move_y*=float(view.pace*view.footing);
    }
    {
        // A loaded pack shortens the stride: self-chosen speed falls as the load grows (about 5% at 15 kg and 12% at
        // 30 kg here; MOVEMENT_REALISM). Past 20 kg nobody sprints with it, past 32 kg nobody runs. A sprint also needs
        // energy. Exhaustion used to stop the jog and slow the walk as well; Aaron plays with energy at zero for long
        // stretches, so Shift did nothing and he walked at 85%. A spent person can still jog.
        const double packKg=view.pack.mass_g*.001;
        const float laden=float(1-.0042*std::clamp(packKg-2,0.,30.));
        in.move_x*=laden;
        in.move_y*=laden;
        if (in.dash && packKg<=20 && status.energy.value<status.energy.max/12 && now-tiredHint>300 && !scripted) {
            notify("Too tired to sprint    /    Eat and rest");
            tiredHint=now;
        }
        if (packKg>20 || status.energy.value<status.energy.max/12) in.dash=false;
        if (packKg>32) in.sprint=false;
    }
    in.noclip=noclip;
    if (noclip && !scripted && keys.active && !keys.menu) in.jump=SDL_GetKeyboardState(nullptr)[SDL_SCANCODE_SPACE];
    in.mounted=fauna.mounted!=0;
    if (in.mounted) in.jump=in.crouch=in.prone=false;
    tiltWheel=in.sprint;
    if (!view.run) in.sprint=false;
    if (view.shoulder || view.job.request || build || campMode) in.crouch=in.prone=false;
    if (!noclip && !in.mounted && !swimming) {
        for (const auto& [_,c]:session->state().camps) {
            const bool tarp=c.plan.kind==play::CampKind::Tarp;  // the lean-to is low but at its open front
            if ((c.plan.kind!=play::CampKind::Tent && !tarp) || c.stage<(tarp?1:2)) continue;
            const auto at=metres(c.plan.at);
            const auto d=feet-DVec3{at.x,at.y,at.z};
            if (std::abs(d.y)>.8 || std::abs(d.x)>2.4 || std::abs(d.z)>2.4) continue;
            const auto localFeet=Quat::yaw(-c.plan.turn*kPi/12).rotate(Vec3(d));
            if (tarp?std::abs(localFeet.x)<1.45f && localFeet.z>-1.05f && localFeet.z<1.35f:std::abs(localFeet.x)<.94f && std::abs(localFeet.z)<1.85f) {
                in.crouch=true;
                in.jump=false;
                break;
            }
        }
    }
    if (snowBody!=~0u) {
        float pace=float(play::Snowpack(snowDepth(feet.x,feet.z)/play::Snowpack::full).pace());
        in.move_x*=pace;
        in.move_y*=pace;
    }
    if (view.rope.hand) in.jump=in.prone=in.crouch=in.sprint=in.dash=false;
    if (ladder.direction) {
        in.move_x=in.move_y=0;
        in.jump=in.prone=in.crouch=in.sprint=in.dash=false;
    }
    using enum play::Outcome;
    if (selection.outcome==Equipped || selection.outcome==Kept) {
        ++selections;
        build=false;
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
    auto effort=held || haulBrace || ladder.direction || ch.state()==MoveState::Swim || ch.state()==MoveState::ClimbOut ? E::Work : ch.state()==MoveState::Run ? E::Run :
                ch.horizontal_speed()>.12f ? E::Walk : E::Still;
    auto hand=feet+DVec3(Quat::yaw(facing).rotate({.28f,1.08f,-.42f}));
    play::Walker who{{feet.x,feet.y,feet.z},{hand.x,hand.y,hand.z},effort,haulBrace};
    if (pulley && view.rope.tied) {
        who.hoist=blockAt;
        who.wind=windHoist;
    } else if (blockLine && view.rope.tied) {
        who.block=blockLine;
        who.wind=windHoist;
    }
    std::vector<play::Report> reports;
    const bool danger=view.job.what==play::Do::Rest && wolfNearby();
    if (danger) orders.push_back({play::Do::Cancel});
    auto request=session->next_request();
    for (auto& o:orders) o.request=request++;
    Stopwatch fieldClock;
    session->step(who,orders,reports);
    nature.coastTick=session->tick()+coastTestOffset;
    if (previewTideStart>=0) nature.tidePreview=(session->tick()-previewTideStart)*599;
    for (const auto& o:orders) if (o.what==play::Do::PourBucket || o.what==play::Do::Decant) {
        for (const auto& result:reports) if (result.request==o.request && result.phase==play::Phase::Done) {
            if (bucketPour<=now) bucketStart=now;
            bucketPour=now+15;
            bucketDip=0;
            bucketImpact={o.at.x,o.at.y,o.at.z};
            if (o.what==play::Do::Decant) {
                const auto& s=session->state();
                const auto p=play::metres(s.buckets.at(o.other).at);
                bucketImpact={p.x,p.y+(s.large_buckets.contains(o.other)?.417:.305),p.z};
            } else {
                const auto water=basin(o.at.x,o.at.z);
                if (water.depth>0) bucketImpact.y=std::max(bucketImpact.y,water.surface);
            }
        }
    }
    fieldMs+=fieldClock.ms();
    // After the ordinary action has paid its full cost, append a separate grant.
    if (refillDue) {
        refillDue=false;
        if (!store.failed && session->refill()) refreshPack();
        else { autoRefill=false; notify("Auto-refill stopped. Check camp save."); }
    }
    growTrees();
    orders.clear();
    if (fade>0) --fade;
    view=session->view();
    if (now%600==0) keepPlaces();
    if (creative && now%15==0 && session->fill_body()) view=session->view();
    if (view.job.what==play::Do::Rest) {
        fade=std::min(40,fade+3);
        if (fade==40) session->fast_forward(who,3600,reports);
        view=session->view();
    }
    status=view.body;
    downTicks=status.collapsed ? downTicks+1 : 0;
    for (const auto& r:reports) {
        using play::Do;
        if (r.what==Do::Sever && r.phase==play::Phase::Note) {   // it broke by itself
            jointTick=now, jointNailed=false;
            chipTick=now, sawdust=false, bareImpact=false;
            chipPoint=asLocal(r.at), chipOut={0,.6f,0};
            cutId=0;
        } else if (r.what==Do::Saw || r.what==Do::Limb || r.what==Do::Halve || r.what==Do::Mill || r.what==Do::Split || r.what==Do::Sever) {
            const auto id=uint32_t(stroke.target);
            const auto& state=session->state();
            const bool built=state.members.contains(id);
            if (r.phase==play::Phase::Started && (built || state.logs.contains(id))) {
                const auto& t=built?state.members.at(id).timber:state.logs.at(id).timber;
                const auto a=metres(built?state.members.at(id).a:state.logs.at(id).a),b=metres(built?state.members.at(id).b:state.logs.at(id).b);
                double u;
                play::point_gap({feet.x,feet.y+1,feet.z},a,b,u);
                if (r.what==Do::Saw || r.what==Do::Sever) u=double(stroke.mm[0])/t.length_mm;
                else u=std::clamp(u,.009,.991);
                workAxis=normalize(Vec3(asLocal(b-a)));
                const float rad=float(t.a_mm+(t.b_mm-t.a_mm)*u)*.0005f;
                const float h=t.shape==play::Shape::Sawn?t.b_mm*.0005f:t.shape==play::Shape::Round?rad:rad*.5f;
                auto normal=normalize(Vec3{0,1,0}-workAxis*workAxis.y);
                if (std::abs(workAxis.y)>.8f) {   // a post is struck from where one stands
                    const auto mid=asLocal(a+(b-a)*u);
                    Vec3 to(feet-mid);
                    to.y=0;
                    to=to-workAxis*dot(to,workAxis);
                    normal=length(to)>.01f?normalize(to):Vec3{0,0,1};
                }
                if (r.what==Do::Halve) normal=Quat::axis_angle(workAxis,-stroke.mm[1]*kPi/180).rotate(normal);
                workAt=asLocal(a+(b-a)*u)+DVec3(normal*h);
                if (now-landedTick>2) strokeStart=now;
            }
            if (r.phase==play::Phase::Struck || r.phase==play::Phase::Done) {  // steel meets wood on this tick
                landedTick=chipTick=now;
                sawdust=r.what==Do::Saw || r.what==Do::Mill || (r.what==Do::Sever && strokeTool==Saw);
                bareImpact=false;
                chipPoint=length(workAxis)>.5f?workAt:asLocal(r.at);
                auto out=feet-chipPoint;
                out.y=.4;
                chipOut=normalize(out);
                cutChecked=-60;
            }
            if (r.what==Do::Sever && r.phase==play::Phase::Done) notify("Cut through"),cutId=0;
            if (r.phase==play::Phase::Struck) cutting=true;
            else if (r.phase!=play::Phase::Started) cutting=strikeNext=false;
        }
        if (r.what==Do::Till || r.what==Do::Weed || r.what==Do::Tread || r.what==Do::Flush) {
            if (r.phase==play::Phase::Done) {
                impactAt=asLocal(r.at); impactTick=now;
                impactType=r.what==Do::Till?Hoe:r.what==Do::Flush?Axe:selection.held==Knife?Knife:Rake;
                groundStale=true;
                if (r.what==Do::Flush) {
                    for (auto it=stumpBodies.begin();it!=stumpBodies.end();) {
                        if (!stumpGone(it->first)) { ++it; continue; }
                        physics.remove(it->second);
                        it=stumpBodies.erase(it);
                    }
                    notify("Stump cut flush");
                }
            }
        }
        if (r.phase==play::Phase::Done) {
            if (r.what>=Do::Found && r.what<=Do::PackCamp) {
                if (r.what!=Do::Store && r.what!=Do::Retrieve && r.what!=Do::Supply) syncCamp();
                if (r.what==Do::Quarry) session->support_changed();
                if (r.what==Do::Found) campMode=false;
                if (r.what==Do::Supply) lastWork=now;
            }
            if (r.what==Do::Position || r.what==Do::Place || r.what==Do::Remove) targetId=r.made;
            if (r.what==Do::Position) notify(session->state().unsecured.contains(r.made)?
                "60 s brace    /    F with hammer or rope at a joint":"Timber secured");
            if (r.what==Do::PullNail) notify("Nail recovered");
            if (r.what==Do::Secure || ((r.what==Do::Drive || r.what==Do::Nail) && r.made)) notify("Timber secured");
            if (r.what==Do::DrawNail) notify("Nail recovered");
            if (r.what==Do::Nail) jointNailed=true,jointTick=now;
            if (r.what==Do::Unlash) notify("Lashing undone    /    Cord recovered");
            if (r.what==play::Do::Place) notify("Timber set    /    Axe or chisel to recover");
            if (r.what==play::Do::Remove) notify("Timber released    /    E   Carry");
            if (r.what==play::Do::Mill && session->state().logs.contains(r.made)) {
                targetId=r.made;
                notify(session->state().logs.at(r.made).timber.b_mm==100 ?
                    "Beam cut    /    E   Carry    B   Build":"Boards stacked    /    E   Take one    9   Rope the stack");
            }
            if (r.what==play::Do::Drag) notify("Walk to drag it    /    E   Let go");
            if (r.what==play::Do::Halve || r.what==play::Do::Saw) targetId=r.made;
            if (r.what==Do::Door) doorTick=now;
            if (r.what==Do::Lash || r.what==Do::Drive || r.what==Do::Secure || r.what==Do::Place || r.what==Do::Position) {
                jointNailed=selection.held==Hammer;
                if (!session->state().unsecured.contains(r.made)) jointTick=now;
            }
            markGoals((r.what==Do::Drive || r.what==Do::Nail) && r.made?Do::Secure:r.what,r.items,status.clock.day);
            refreshPack();
            if (r.what==play::Do::BuildFire || r.what==play::Do::Dismantle) groundStale=true;
            if (r.what==play::Do::ComeRound) {
                ch.place({0,terrain.ground(0,0)+.3,0},0);
                notify("Back at the landing  /  Find warmth and water");
            } else if (r.what==play::Do::Plant) notify("Birch planted    /    Grows over 10 days");
            else if (r.what==play::Do::Lash) {
                const auto& all=session->state().lashings;
                const auto made=all.find(r.made);
                int between=0;
                if (made!=all.end()) for (const auto& [_,l]:all)
                    between+=std::minmax(l.a,l.b)==std::minmax(made->second.a,made->second.b);
                notify(between>1?"Lashed firmly    /    Tie the rope to either piece to haul both":
                    "Lashed, but it can swing    /    Lash the other end to hold it straight");
            }
            else if (r.what==play::Do::Rest) notify(format("Awake   /   Day %lld",(long long)status.clock.day));
            else if (r.what==play::Do::Fertilise) notify("Fed with ash   /   it grows on");
            else if (!r.items.empty() && r.what!=play::Do::Collect) {
                const auto& it=r.items.back();
                notify(format("%+lld  %s",(long long)it.count,play::find_item(it.item)->name));
            }
        }
        if (r.phase!=play::Phase::Started && !r.text.empty()) notify(r.text);
    }
    if (danger) notify("Wolf nearby   /   Rest interrupted");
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
    snowChanged=true;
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
    l.sun_intensity=sun.y>.02f?3.16f*std::clamp(sun.y/.3f,.25f,1.f):.12f;
    l.sun_color=sun.y>.02f?lerp(Vec3{1,.62f,.35f},Vec3{1,.95f,.88f},std::clamp(sun.y/.35f,0.f,1.f)):Vec3{.6f,.7f,1.f};
    const bool humid=biome=="Tropical forest",dry=biome=="Desert" || biome=="Savanna" || biome=="Grassland";
    l.sky_zenith=lerp(Vec3{.01f,.015f,.04f},Vec3{.042f,.265f,.94f},light);
    l.sky_horizon=lerp(Vec3{.03f,.04f,.08f},humid?Vec3{.58f,.8f,.76f}:dry?Vec3{.91f,.73f,.5f}:Vec3{.34f,.64f,.94f},light);
    l.ground=lerp(Vec3{.02f,.02f,.025f},dry?Vec3{.42f,.24f,.12f}:Vec3{.28f,.26f,.23f},light);
    // Daylight scattering lifts overcast shade without bleaching sunlit openings.
    l.ambient=.30f+light*(.44f+.12f*weather.cloud_pct*.01f);
    l.ground=lerp(l.ground,Vec3{.18f,.24f,.17f},light*(humid?.54f:dry?0.f:.23f));
    l.exposure=.93f+(1-light)*1.5f;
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
    if (torchLit>=0 && now-torchDrawn<=12 && l.lights.size()<kMaxPointLights) {  // drawn within the last fifth of a second, at any frame rate
        // At the heart of the flame, leaning with it, and as bright as the flame is tall.
        const float flick=torchFlicker(double(now%36000)/60.);
        l.lights.push_back({torchHead+DVec3{0,.10,0}+DVec3(torchDrift*.05f),Vec3{2.74f,1.15f,.30f}*(.24f+.12f*flick),4.8f});
    }
    // Things on fire light up round them, a burning tree most, the nearest first.
    std::vector<std::pair<double,size_t>> burning;
    std::vector<std::tuple<DVec3,float,float>> glow;
    for (const auto& [id,b]:session->state().blazes) {
        const float heat=float(session->blaze_heat(b));
        const auto p=session->blaze_point(b);
        if (heat<=.05f || !p || length(asLocal(*p)-feet)>90) continue;
        burning.push_back({length(asLocal(*p)-feet),glow.size()});
        const bool tree=b.on==play::BurnOn::Tree;
        glow.push_back({asLocal(*p)+DVec3{0,tree?0.:.5,0},heat*(tree?2.4f:b.on==play::BurnOn::Ground?.7f:1.3f),tree?16.f:8.f});
    }
    std::sort(burning.begin(),burning.end());
    for (size_t k=0;k<burning.size() && k<6 && l.lights.size()<kMaxPointLights;++k) {
        const auto& [p,power,reach]=glow[burning[k].second];
        const float wave=1.f+.12f*std::sin(float(now)*.31f+k*2.1f)+.08f*std::sin(float(now)*.83f+k);
        l.lights.push_back({p,Vec3{2.74f,1.09f,.28f}*(power*wave),reach});
    }
    // Torches fixed up alight burn on there without end, the nearest each with its own light.
    std::vector<std::pair<double,DVec3>> flames;
    for (const auto& [id,f]:session->state().fixtures) if (f.item==play::item::Torch && f.lit)
        if (const auto t=fixedTorch(f); t && length(t->head-feet)<70) flames.push_back({length(t->head-feet),t->head});
    std::sort(flames.begin(),flames.end(),[](const auto& a,const auto& b){return a.first<b.first;});
    for (const auto& [gap,head]:flames) {
        if (l.lights.size()>=kMaxPointLights) break;
        const float flick=torchFlicker(double((now+int64_t(std::abs(head.x)*37))%36000)/60.);
        l.lights.push_back({head+DVec3{0,.10,0},Vec3{2.74f,1.15f,.30f}*(.24f+.12f*flick),4.8f});
    }
    nature.windTime=float(now%216000)/60.f;
    nature.windStrength=.5f+.6f*cloud+.8f*rain;
    l.wetness=snowing()?0.f:std::max(l.wetness,rain);
    l.sun_intensity*=1-.48f*cloud-.23f*rain;
    l.sky_zenith=lerp(l.sky_zenith,l.sky_horizon,.16f*cloud);
    l.fog_density=.00092f+.00077f*cloud+.0025f*rain+(weather.sky==play::Sky::Fog ? .0035f : snowing() ? .004f : 0.f);
    if (humid) l.fog_density+=.0019f;
    if (status.clock.hour>=5 && status.clock.hour<8 && feet.y<sessionClimate.elevation_m+12) l.fog_density+=.0006f;
    l.volumetric_clouds = weather.cloud_pct>12;
    if (cloud>.75f) {
        l.sky_horizon=lerp(l.sky_horizon,Vec3{.39f,.44f,.49f},(1-l.lights_on)*.59f);
        l.sky_zenith=lerp(l.sky_zenith,l.sky_horizon,.32f);
    }
}

namespace {
const char* const kTickPartName[Expedition::kTickParts]={"start","wildlife","nearby","scan","keys","needs","snow",
    "wood","trees","work","fell"};
}

std::string Expedition::slowestParts() const {
    int order[kTickParts];
    for (int i=0;i<kTickParts;++i) order[i]=i;
    std::sort(order,order+kTickParts,[&](int a,int b){ return tickMs[a]>tickMs[b]; });
    std::string s;
    for (int k=0;k<3;++k) {
        char part[48];
        std::snprintf(part,sizeof part,"%s%s %.0f",k?", ":"",kTickPartName[order[k]],tickMs[order[k]]);
        s+=part;
    }
    return s;
}

void Expedition::collectKit() {
    for (auto& tool:tools) if (tool.id && !session->state().issued.contains(tool.id)) {
        play::Order o{play::Do::Collect};
        o.item=tool.id;
        orders.push_back(o);
    }
    for (auto supply:{play::item::Cord,play::item::Nail,play::item::Bow,play::item::Arrow})
        if (lent(session->rules(),supply) && !session->state().issued.contains(supply)) {
            play::Order o{play::Do::Collect};
            o.item=supply;
            orders.push_back(o);
        }
    notify("1  Axe    2  Saw    3  Hammer    7  Bow    9  Rope    Tool wheel  Shovel    K  Camp    G  Return tools");
}

void Expedition::tick(Game& game) {
    Stopwatch partClock;
    auto lap=[&](int part) { tickMs[part]+=partClock.ms(); partClock.reset(); };
    auto [down,press]=wheel.take();
    if (!game.spawned() || game.travelling() || game.possession()!=Possession::OnFoot) return;
    auto& ch = game.character();
    if (pendingGround && nature.surveys->ready(pendingGround->x,pendingGround->z,8)) {
        auto p=*pendingGround;
        pendingGround.reset();
        p.y=groundY(p.x,p.z)+.18;
        ch.place(p,0);
    }
    ++now;
    if (now%180==0 && field) {
        const auto memory=query_process_memory();
        // Only when the machine itself is nearly full: over 89% of its memory in use. A fixed size would warn all
        // the time on a small machine that is doing well. Said once, and again only after it has recovered.
        const double left=memory.system_total?double(memory.system_available)/double(memory.system_total):1.;
        if (left>.15) memoryTold=false;
        if (memory.system_available && left<.11) {
            if (!memoryTold) notify("Low system memory    /    Pause and close unused apps");
            memoryTold=true;
            if (now%900==0) BM_INFO("Expedition memory pressure: available %llu MiB, private %llu MiB",
                (unsigned long long)(memory.system_available>>20),(unsigned long long)(memory.private_bytes>>20));
        }
    }
    stepLadder(game);
    if (ladder.direction) press=down=0;
    if (!view.rope.tied) pulley=0;
    windHoist=0;
    posture=ch.posture();
    swimming=ch.state()==MoveState::Swim;
    if ((press&viewKey) && !fauna.mounted) firstPerson=!firstPerson;
    if (press&mapKey) {
        mapOpen=true;
        press=down=0;
    }
    if (status.collapsed) {
        book=mapOpen=build=campMode=false;
        chestId=0;
        if ((press&play::kInteract) && downTicks>90 && !view.job.request) orders.push_back({play::Do::ComeRound});
        press=down=0;
    }
    if ((press&Rack) && !nearKit) notify("G   Use the tool rack at the landing");
    if (press&(play::kBag|Recipes) || ((press&Rack) && nearKit)) {
        chestId=0;
        rackPage=bool(press&Rack);
        book=true;
        cookbook=rackPage || bool(press&Recipes);
        if (cookbook) openMat();
        else openStock();
        row=0;
        press=down=0;
    }
    feet = ch.position();
    if ((now==1 || now%30==0) && nature.surveys->ready(feet.x,feet.z,8)) {
        // Use surveyed ground, never flight altitude. Correct for curvature away from the pin.
        const auto groundPos=forge::ecef_to_geodetic(global({feet.x,groundY(feet.x,feet.z),feet.z}));
        latitude=groundPos.lat*180/forge::kPi;
        sessionClimate.elevation_m=std::clamp(int(std::lround(groundPos.h)),-500,9000);
        if (region!="HOLME WOOD") {
            const double a=std::abs(latitude),mean=28-.0085*std::pow(a,1.95),swing=.17*a;
            sessionClimate.southern=latitude<0;
            for(int m=0;m<12;++m) sessionClimate.month_mean[m]=int(std::lround(10*(mean+swing*std::cos((m-6.5)*forge::kPi/6))));
        }
        session->set_local_climate(sessionClimate);
        if (forecast!=Auto) session->set_sky(sky());
    }
    if (!ch.grounded() || flat(feet-lastStep)>3) lastStep=feet;
    // One step is about .74 m at a walk, 1.15 m at a jog and 1.8 m flat out.
    if (ch.grounded() && flat(feet-lastStep)>std::clamp(.42+.23*ch.horizontal_speed(),.6,2.)) {
        auto side=DVec3(Quat::yaw(ch.yaw()).rotate({leftStep?-.096f:.096f,0,0}));
        lastStep=feet;
        leftStep=!leftStep;
        stepTick=now;
        if (snow.cover>0) markSnow(feet+side,ch.yaw(),false);
    }
    facing = firstPerson || selection.held==Hammer || selection.held==Pick || archer.raised>0 ? game.camera_rig().yaw() : ch.yaw();
    {
        // The body turns to the camera's facing only while it is actually nailing, easing over a fifth of a second;
        // otherwise a held hammer leaves the body turning with its own movement (Aaron: it forced the facing).
        const auto job=view.job.what;
        const bool nailing=selection.held==Hammer && (job==play::Do::Raise || job==play::Do::Drive || job==play::Do::Nail);
        hammerFace+=std::clamp((nailing?1.f:0.f)-hammerFace,-1.f/12,1.f/12);
    }
    // A torch goes out when it is put away or rained on, and burns down to its handle in about twenty minutes.
    if (torchLit>=0) {
        constexpr int64_t kTorchBurn=60*60*20;
        if (selection.held!=play::item::Torch || !count(play::item::Torch)) torchLit=-1;
        else if (sky().rain_pct>=65) torchLit=-1,notify("The rain has put the torch out");
        else if (now-torchLit>=kTorchBurn) {
            torchLit=-1;
            play::Order burnt{play::Do::Use};
            burnt.item=play::item::Torch;
            orders.push_back(burnt);
            notify("The torch has burnt down");
        }
    }
    if (flat(feet-bench)<15) bench.y=floorAt(bench,bench.y);
    nearKit=length(feet-bench)<2.6;
    lap(0);
    wildlife(game);
    lap(1);
    if (!nature.surveys->ready(feet.x,feet.z,240) && now%120==0)
        notify("Surveying ahead  /  Waiting for terrain data");
    if (landAdmin && nature.surveys->ready(feet.x,feet.z,8) && terrain.ready(feet.x,feet.z,3)) {
        feet.y=groundY(feet.x,feet.z)+.12;
        ch.teleport(feet);
        landAdmin=false;
    }
    nearby();
    lap(2);
    const bool workHung=hungNear && (press&takeKit) && !book && !build && !campMode &&
        !view.job.request && !view.shoulder && !view.rope.tied && !status.collapsed &&
        (selection.held==play::item::Rope || selection.held==Axe || selection.held==Saw);
    if (workHung) press&=~takeKit;
    if ((press&Cycle) && !build) scan(true);
    else if (press || now%8==0) scan(false);
    lap(3);
    wildHint.clear();
    jointRail=jointPost=nailOn=0;
    bool timber=noclip || landAdmin || (fauna.mounted && wildKeys(press,down,game)) ||
        bucketKeys(press,down) || campKeys(press,game) || wildKeys(press,down,game) || timberKeys(press,down,game);
    // A rack in reach must not take the same F as a foreground interaction.
    // Keep the original shortcut on an unobstructed approach to the landing.
    if (nearKit && (press&takeKit) && !timber && !book && !mapOpen && !selection.open &&
        !fauna.mounted && !build && !campMode && !view.shoulder && !view.rope.tied &&
        !view.job.request && campHint.empty() && wildHint.empty() && timberHint.empty()) {
        press&=~takeKit;
        collectKit();
    }
    if (archery(press,down,game)) timber=true;
    if (noclip || fauna.mounted || landAdmin) press=0;
    scroll=0;
    bool use=!timber && !book && !build && (press&play::kUse);
    if (use && selection.held!=Pick && usingTool()) lastWork=now;
    bool striking=!timber && !view.job.request && !status.collapsed &&
        (selection.held==Hands || selection.held==Axe || selection.held==play::item::StoneAxe);
    held=!book && !build && striking && (down&play::kUse);
    lap(4);
    survivalKeys(press,use,game);
    needs(game);
    lap(5);
    updateSnow(game);
    lap(6);
    syncWood();
    lap(7);
    const auto look = Quat::yaw(facing).rotate({0,0,-1});
    const play::Pose pose{global(feet),frame.dir_to_ecef({look.x,0,look.z})};
    auto blocker = [&](auto from,auto to) {
        RayHit hit;
        auto start = local(from), ray = local(to)-start;
        return physics.raycast(start,Vec3(ray),hit,false) && hit.user!=treeTag && hit.user!=stumpTag ? hit.distance : 1e6;
    };
    aim = hungNear = 0;
    DVec3 target{};
    double closest=1e6;
    for (auto [id,_] : trunks) {
        if (sim.state_of(id)!=play::TreeState::Standing) continue;
        play::Strike strike;
        if (play::check_strike(sim.rules(),*sim.site(id),pose,blocker,strike)==play::Reject::None &&
            strike.distance<closest) {
            closest = strike.distance;
            aim = id;
            const auto& site=*sim.site(id);
            const auto root=local(site.anchor.ecef);
            const auto out=feet-root;
            target=root+DVec3(trunkFace(site,float(local(strike.contact).y-root.y),float(std::atan2(out.z,out.x))));
        }
    }
    std::vector<play::Command> cmds;
    bool settling=false;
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
            if (!path.struck && !status.collapsed && now>path.start && now-path.start<=duration && flat(feet-a)<range) {
                const auto [base,axis]=flightPose(tree,path,0);
                const auto [oldBase,oldAxis]=flightPose(tree,path,-1);
                double u,v;
                const auto point=[](DVec3 p){return forge::DVec3{p.x,p.y,p.z};};
                const double len=range-2.30;
                const auto gap=play::segment_gap(point(base),point(base+axis*len),point(feet),
                    point(feet+DVec3{0,ch.eye_height(),0}),u,v);
                const double speed=length((base-oldBase)+(axis-oldAxis)*(u*len))*60;
                if (speed>1.0 && gap<.33+tree.dims.base_diameter_mm*.0005*(1-u*.85)) {
                    path.struck=true;
                    session->injure(int(std::clamp(speed*5500.,12000.,85000.)));
                    injury="Falling tree";
                    hurtTick=now;
                    hurtFrom={a.x,a.y,a.z};
                    notify("Hit by a falling tree");
                }
            }
            if (path.fall.end==play::FallEnd::Lodged) {
                if (sim.state_of(path.fall.holder)!=play::TreeState::Standing) {
                    if (terrain.ready(a.x,a.z,range)) path=predictFall(tree,&path.fall);
                } else if (now-path.start>=duration) {
                    if (flat(feet-a)<6) hungNear=path.fall.holder;
                    // Once it has stopped, the hung tree becomes a stem in the camp's keeping, solid and roped like any
                    // other, without first walking to its butt (Aaron, 15 December). The key at the butt still does it.
                    if ((workHung || flat(feet-a)<40) && !settling && (!workHung || flat(feet-a)<2.6) && terrain.ready(a.x,a.z,range)) {
                        const auto& heldPose=path.fall.rest;
                        play::RestPose poseAtRest{now,frame.to_ecef(heldPose.butt),frame.dir_to_ecef(heldPose.axis)};
                        cmds.push_back({play::CmdKind::Settle,now,0,0,id,poseAtRest});
                        settling=true;
                    } else if (workHung && flat(feet-a)>=2.6 && flat(feet-a)<6) notify("Move closer to the lodged butt");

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
        if (now%60==0 && tree.state==play::TreeState::Downed && !session->state().trees.contains(id)
            && flat(local(tree.rest.base)-feet)<40) adoptDown(tree);
    }
    lap(8);
    if (ch.grounded()) workGround(press,use,!timber && !book && !build && !selection.open && (down&play::kUse));
    if ((selection.held==Shovel || (selection.held==Pick && !facingRock())) && ch.grounded() &&
        !timber && !book && !build && !mapOpen && !selection.open && controlsActive && !fauna.mounted && !noclip) {
        const auto& state=session->state();
        play::Order o{state.spoil?play::Do::DepositEarth:play::Do::Excavate};
        o.item=selection.held;
        auto at=groundSpot();
        bool hit=!firstPerson;
        if (firstPerson) {
            RayHit ray;
            hit=physics.raycast(eye,Vec3(gaze)*3.f,ray,false) && (ray.user>>48)==0x5746;
            if (hit) at=ray.point;
        }
        o.at={at.x,terrain.ground(at.x,at.z),at.z};
        hit=hit && !view.shoulder && !view.rope.tied && !swimming;
        auto preview=session->preview(o);
        groundHint=hit?(preview.ok()?"LMB   "+preview.text:preview.text):"Aim down at nearby ground";
        if (state.spoil) groundHint+=format("    Carrying 5 L %s  %d kg",play::spoil_name(state.spoil),int(play::spoil_load(state.spoil).mass_g/1000));
        if (hit && use && !view.job.request && !status.collapsed) {
            if (preview.ok()) { orders.push_back(o); lastWork=now; }
            else notify(preview.text);
        }
    } else if (selection.held==Pick && !view.job.request && ch.grounded() && !status.collapsed &&
        !timber && !book && !build && !mapOpen && !selection.open && controlsActive &&
        (use || (down&play::kUse)) && now-lastPick>=39) fieldWork();
    if (approach.until && approach.tree && (!held || aim!=approach.tree || now>=approach.until)) {
        if (held) notify("Step closer to the trunk");
        approach.until=0;
    }
    if (!build && held && ch.grounded() && now-lastSwing>=30 && aim && closest>.72 &&
        (selection.held==Axe || selection.held==play::item::StoneAxe)) {
        if (!approach.manual && !approach.until && (press&play::kUse)) {
            auto toward=target-feet;
            toward.y=0;
            approach.goal=feet+normalize(toward)*(closest-.60);
            approach.tree=aim;
            approach.until=now+48;
            strokeTool=selection.held;
        }
        held=false;
    }
    if (!build && held && ch.grounded() && now-lastSwing>=30) {
        if (approach.tree) approach.until=0;
        lastSwing = now;
        atTree=aim!=0;
        swingAt=target;
        ++swings;
        cmds.push_back({play::CmdKind::Swing,now,1,++serial});
        cmds.back().bare_hands=selection.held==Hands;
    }
    if ((build || !ch.grounded() || selection.open || !controlsActive || book || mapOpen || !striking) && sim.pending_swings())
        cmds.push_back({play::CmdKind::Cancel,now,1,serial});
    lap(9);
    std::vector<play::Event> events;
    sim.step(now,cmds,[&](auto,auto){return pose;},blocker,events);
    for (const auto& e : events) {
        BM_INFO("camp %s",play::trace_line(e).c_str());
        if (e.kind==play::EvKind::FallStarted || e.kind==play::EvKind::Settled || e.kind==play::EvKind::Gathered)
            body(*sim.record(e.site));
        if (e.kind==play::EvKind::Settled) {
            const auto& t=*sim.record(e.site);
            const bool lodged=landing.contains(e.site) && landing.at(e.site).fall.end==play::FallEnd::Lodged;
            adoptDown(t);
            landing.erase(e.site);
            if (lodged) { notify("Lodged   /   Rope to pull or saw the butt"); continue; }
            impactAt=local(t.rest.base+t.rest.axis*(t.dims.height_mm*.00067));
            impactTick=now;
            impactType=Axe;
        }
        if (e.kind==play::EvKind::Contact) {
            play::Strike strike;
            auto& site=*sim.site(e.site);
            if (play::check_strike(sim.rules(),site,pose,blocker,strike)==play::Reject::None) {
                const auto root=local(site.anchor.ecef);
                auto out=feet-root;
                out.y=0;
                chipOut=normalize(out);
                const float angle=float(std::atan2(out.z,out.x)),h=float(local(strike.contact).y-root.y);
                chipPoint=swingAt=root+DVec3(trunkFace(site,h,angle));
                chipTick=now;
                sawdust=false;
                bareImpact=selection.held==Hands;
                if (!bareImpact) notches[e.site]={h,angle};
            }
        }
        if (e.kind==play::EvKind::FallStarted) {
            notches.erase(e.site);
            session->support_changed();
            notify("Timber!   Stand clear");
        }
        if (e.kind==play::EvKind::CommitFailed) notify("Save busy  /  Try again");
    }
    if (selection.held==Hammer && view.job.what==play::Do::Raise && view.job.ticks_left%30==12) {
        jointTick=now;
        jointNailed=true;
    }
    if (sound) soundscape(false,game.settings?game.settings->volume:.8f);
    lap(10);
}

// The sound device's own thread makes the samples, so a slow frame, a hitch after building or a window in the
// background (15 frames a second) can no longer leave it without sound: that was the stutter and the "stuck" note.
// The game hands over levels and what has just happened once a tick, under the stream's lock, which the device
// thread also holds while it asks for more. Nothing here refers to the visitor; a paused expedition fades out.
struct Expedition::Ambience {
    FieldAudio clips;
    float rasp=0,swash=0,twang=0,tone=0;
    unsigned footIndex=0,strokeIndex=0;
    SDL_AudioStream* output=nullptr;
    uint32_t seed=60427;
    float gust=0,rustle=0,foot=0,knock=0,pop=0,phase=0,water=0,wind=0;
    float volume=.8f,strength=0,rain=0,fire=0,shore=0,fade=0;  // from the game, each tick
    int quiet=0;              // samples made since the game last spoke
    bool film=false;          // a film is recording it: the game makes the samples itself and the device is silent
    ~Ambience() {
        if (output) SDL_DestroyAudioStream(output);
        SDL_QuitSubSystem(SDL_INIT_AUDIO);
    }
    float noise() {
        seed^=seed<<13; seed^=seed>>17; seed^=seed<<5;
        return float(seed>>8)*(2.f/16777216)-1;
    }
    void make(float* block,int count) {
        quiet+=count;
        const float live=quiet<12000?1.f:0.f;  // half a second without the game: paused, or leaving
        for (int i=0;i<count;++i) {
            fade+=.0004f*(live-fade);
            float n=noise();
            gust+=.035f*(n-gust);
            rustle+=.39f*(n-rustle);
            wind+=.00035f*(strength-wind);
            water+=.00027f*(shore-water);
            if (noise()>.9991f) pop=1;
            float mix=gust*wind+.041f*rain*n+.075f*water*rustle;
            mix+=fire*(.046f*rustle+.145f*n*pop);
            mix*=1.24f;
            mix+=clips.sample()+foot*(.052f*gust+.039f*rustle);
            const float grain=n-rustle;
            mix+=knock*(.12f*rustle+.11f*knock*grain+.06f*gust);
            mix+=rasp*(1.f-rasp)*(.24f*grain+.09f*rustle)*(.76f+.24f*std::sin(phase));
            mix+=swash*(1.f-swash)*(.42f*rustle+.25f*gust);
            // A string let go: the note falls a little as it dies, with the limbs' thud under it.
            mix+=twang*twang*(.16f*std::sin(tone)+.07f*std::sin(tone*2.01f)+.12f*gust+.05f*grain);
            tone+=.021f+.011f*twang;
            if (tone>6283.1853f) tone-=6283.1853f;
            twang*=.99957f;
            rasp*=.99962f;
            swash*=.99964f;
            block[i]=std::clamp(mix*volume*fade,-.95f,.95f);
            foot*=.99915f;
            knock*=.99934f;
            pop*=.991f;
            phase+=.037f+.029f*knock;
        }
    }
};

void Expedition::soundscape(bool start,float volume) {
    if (start) {
        if (!SDL_InitSubSystem(SDL_INIT_AUDIO)) {
            BM_WARN("Expedition audio unavailable: %s",SDL_GetError());
            return;
        }
        sound=std::make_shared<Ambience>();
        const auto count=sound->clips.load("D:/WorldForge/assets/sfx-v1");
        BM_INFO("Expedition loaded %d Ogg effects",int(count));
        SDL_AudioSpec spec{};
        spec.format=SDL_AUDIO_F32;
        spec.channels=1;
        spec.freq=24000;
        // Called on the device thread with the stream locked, whenever the device wants more.
        const SDL_AudioStreamCallback feed=[](void* user,SDL_AudioStream* stream,int additional,int) {
            auto& a=*static_cast<Ambience*>(user);
            float block[960];
            for (int want=additional/int(sizeof(float));want>0;) {
                const int n=std::min(want,960);
                if (a.film) std::fill(block,block+n,0.f);
                else a.make(block,n);
                SDL_PutAudioStreamData(stream,block,n*int(sizeof(float)));
                want-=n;
            }
        };
        sound->output=SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK,&spec,feed,sound.get());
        if (!sound->output || !SDL_ResumeAudioStreamDevice(sound->output)) {
            BM_WARN("Cannot open expedition audio: %s",SDL_GetError());
            sound.reset();
        } else BM_INFO("Expedition audio open at 24 kHz, made on the device thread");
        return;
    }
    auto& a=*sound;
    // Everything the samples depend on is worked out before the lock is taken, so the device never waits long.
    const auto weather=sky();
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
    std::string ground;
    bool wet=false;
    if (stepTick==now) {
        auto h=terrain.habitat(feet.x,feet.z);
        wet=h.water>=forge::play::kWaterEdge;
        ground=h.rock>.52?"stone":"grass";
    }
    struct Hold {
        SDL_AudioStream* s;
        explicit Hold(SDL_AudioStream* s):s(s) { if (s) SDL_LockAudioStream(s); }
        ~Hold() { if (s) SDL_UnlockAudioStream(s); }
    } hold(a.output);
    a.quiet=0;
    a.film=bool(filmAudio);
    a.volume=volume;
    a.fire=fire;
    a.shore=shore;
    a.rain=snowing()?0:weather.rain_pct*.01f;
    a.strength=(.04f+.0012f*weather.cloud_pct)*(.76f+.24f*std::sin(float(now)*.017f));
    if (stepTick==now) {
        const auto suffix=(leftStep?"-L":"-R")+std::to_string(1+(a.footIndex++/2)%3);
        const float gain=posture>.5f?.026f:.072f;
        if (wet && !a.clips.play("wade"+suffix,gain)) a.swash=1;
        if (!wet && !(snow.cover>.3f && a.clips.play("snow"+suffix,gain)) &&
            !a.clips.play(ground+suffix,gain)) a.foot=1;
    }
    auto effect=[&](std::string name) {
        return a.clips.play(name+"-"+std::to_string(1+a.strokeIndex++%3),.17f);
    };
    if (chipTick==now && !bareImpact) {
        a.phase=0;
        if (sawdust) { if (!effect("saw")) a.rasp=1; }
        else if (!effect("chop")) a.knock=1;
    } else if (impactTick==now && !effect(impactType==Pick?"rock":"fell")) a.knock=1;
    if (swimming && now%52==0 && !effect("swim")) a.swash=1;
    if (hurtTick==now && (injury=="Predator bite" || injury.ends_with("attack")) && !effect("bite")) a.knock=.85f;
    if (hitTick==now && !effect("chop")) a.knock=.7f;
    if (archer.loosed==now) a.twang=float(.35+.65*archer.looseDraw);
    if (archer.struckTick==now) {
        const float near=1/(1+.055f*float(length(asLocal(archer.struckAt)-feet)));
        const auto hit=[&](const char* name,float gain) { return a.clips.play(std::string(name)+"-"+std::to_string(1+a.strokeIndex++%3),gain*near); };
        using play::Struck;
        switch (archer.struck) {
            case Struck::Wood: if (!hit("chop",.13f)) a.knock=.7f*near; break;
            case Struck::Stone: case Struck::Metal: if (!hit("rock",.12f)) a.knock=.8f*near; break;
            case Struck::Water: a.swash=.7f*near; break;
            case Struck::Flesh: a.foot=near; a.knock=.5f*near; break;
            default: a.foot=.9f*near; a.knock=.22f*near; break;
        }
    }
    if (doorTick==now && !effect("door")) a.knock=.72f;
    if (jointTick==now && !effect(jointNailed?"hammer":"lash")) a.knock=.57f;
    if (filmAudio) {  // a film takes a fixed share each tick, made here so the recording is the same every time
        float block[400];
        a.make(block,400);
        filmAudio->write(reinterpret_cast<const char*>(block),400*sizeof(float));
    }
}

TripJson Expedition::report() const {
    int down=0, falling=0, cleared=0;
    for (const auto& [_,tree] : sim.records()) {
        down += tree.state==play::TreeState::Downed;
        falling += tree.state==play::TreeState::Falling;
        cleared += tree.state==play::TreeState::Cleared;
    }
    TripJson pieces=TripJson::array(), poses=TripJson::array();
    // Compare both ends, dimensions and ownership on a return visit, including
    // the heights of upper tiers. Keep the live x/z observations for haul tests.
    auto poseOf=[&](const auto& piece,int where) {
        const auto& t=piece.timber;
        poses.push_back({piece.id,where,t.tree,int(t.shape),t.length_mm,t.a_mm,t.b_mm,t.volume_cm3,
                         piece.a.x,piece.a.y,piece.a.z,piece.b.x,piece.b.y,piece.b.z});
    };
    auto moving=session->moving();
    for (auto& [id,l]:session->state().logs) {
        auto p=metres(l.a);
        for (auto& [i,body]:moving) if (i==id) p=body.a;
        pieces.push_back({id,int(l.timber.shape),l.timber.length_mm,p.x,p.z});
        poseOf(l,int(l.where));
    }
    for (const auto& [id,m]:session->state().members) poseOf(m,-1);
    TripJson bindings=TripJson::array();
    for (const auto& [id,l]:session->state().lashings)
        bindings.push_back({id,l.a,l.at_a,l.b,l.at_b,l.length_mm,l.cord});
    const auto under=groundSpot();
    const auto here=play::ground_look(session->state().ground,under.x,under.z);
    double bed=0,path=0,clear=0;  // square metres
    for (const auto& [_,c]:session->state().ground) bed+=c.soil/4080.,path+=c.path/4080.,clear+=c.clear/4080.;
    const TripJson worked={{"cells",session->state().ground.size()},{"soil_m2",bed},{"path_m2",path},{"clear_m2",clear},
        {"aim",{here.soil,here.path,here.clear}},{"at",{under.x,under.z}}};
    double inStump=0;  // how deep any round log lies in a stump
    for (auto& [id,l]:session->state().logs) if (l.where==play::Where::Ground && l.timber.shape==play::Shape::Round) {
        const auto a=metres(l.a),b=metres(l.b);
        for (const auto& k:terrain.stumps((a.x+b.x)*.5,(a.z+b.z)*.5,l.timber.length_mm*.0005+1)) {
            double u;
            const double gap=play::point_gap(play::flattened(k.foot),play::flattened(a),play::flattened(b),u);
            const double r=.0005*(l.timber.a_mm+(l.timber.b_mm-l.timber.a_mm)*u);
            const auto axis=forge::normalize(play::flattened(b-a)),off=play::flattened(a+(b-a)*u-k.foot);
            const double side=k.radius+(gap>1e-6?r*length(cross(off*(1/gap),axis)):r)-gap;
            inStump=std::max(inStump,std::min(side,k.foot.y+k.height+r-(a.y+(b.y-a.y)*u)));
        }
    }
    TripJson earth=TripJson::array();
    for (auto& [key,col]:session->state().earth) {
        if (earth.size()>=32) break;
        double x=key.first*.25,z=key.second*.25;
        auto tile=forge::tile_at(global({x,0,z}),forge::kChunkLevel);
        earth.push_back({x,z,col.steps(),terrain.ground(x,z),std::to_string(forge::tile_key(tile)),col.cut,col.fill});
    }
    TripJson ties=TripJson::array();
    for (auto& l:session->lashings()) ties.push_back({l.id,l.piece_a,l.piece_b,length(l.a-l.b),l.length});
    TripJson pack=TripJson::object();
    TripJson roots=TripJson::array();
    for (auto& s:plantings) roots.push_back({std::to_string(s.key()),s.anchor.ecef.x,s.anchor.ecef.y,s.anchor.ecef.z});
    for (auto [id,n]:session->state().pack) pack[play::find_item(id)->name]=n;
    TripJson camps=TripJson::array();
    TripJson animals=TripJson::array(), fallen=TripJson::array(), natives=TripJson::array();
    for (auto k:fauna.natives) natives.push_back(play::species(k).id);
    int alarm=0;
    for (const auto& a:fauna.animals()) if (a.health) {
        animals.push_back({a.key,int(a.kind),a.group,a.p.x,a.p.z,play::mood_name(a.mood),a.health,a.hunger,play::species(a.kind).id});
        alarm+=a.mood==play::Mood::Flee || a.mood==play::Mood::Pursue;
    }
    for (const auto& [k,c]:session->state().dead) fallen.push_back({k,int(c.kind),c.at.x,c.at.z,c.taken});
    for (auto& [id,c]:session->state().camps)
        camps.push_back({id,int(c.plan.kind),c.plan.at.x,c.plan.at.y,c.plan.at.z,c.plan.turn,c.stage,c.wood_cm3,c.open,c.stock,c.cloth});
    auto cells=[](const play::Slots& s) {
        auto out=TripJson::array();
        for (auto& c:s.cells()) out.push_back({c.item>=PackedLog?0:c.item,c.count});
        return out;
    };
    return {{"places",{{"pack",cells(bag)},{"chest",cells(slotsOf(1))},{"belt",inventory.slots()}}},{"camps",camps},{"camp_mode",campMode},{"camp_help",campHelp},{"camp_hint",campHint},{"camp_block",campBlock},{"chest_id",chestId},{"book_open",book},{"stock_row",row},{"chest_side",chestSide},
            {"quarried",session->state().quarried.size()},{"audio",bool(sound)},{"restored",restoredField},{"field_hash",std::to_string(session->hash())},{"biome",biome},{"difficulty",difficulty},{"supplies",suppliesFound},{"temperature",sky().temperature},{"climate_height_m",sessionClimate.elevation_m},{"latitude",latitude},
            {"nearest_water_m",nearestWater},{"streams",streamBeds.size()},{"goals",goals},{"pack",pack},{"auto_refill",autoRefill},{"creative",creative},{"saplings",[&]{auto v=TripJson::array();for (const auto& t:session->state().planted) v.push_back(t.growth(session->tick()));return v;}()},{"admin_message",adminMessage},{"day",status.clock.day},{"fires",session->state().fires.size()},
            {"job",play::do_name(view.job.what)},{"hint",hint},{"objective",objective},{"message",message},
            {"warmth",view.warmth},{"posture",posture},{"swimming",swimming},{"fault",session->fault()},{"health",status.health.value},{"forecast",forecast},{"snow",snow.cover},{"tracks",snow.count},{"field",bool(field)},{"first_person",firstPerson},{"kit",hasGear},{"map",mapOpen},
            {"wood",pieces},{"poses_mm",poses},{"bindings",bindings},{"joint_target",{jointRail,jointPost}},{"nail_work",[&]{
                auto result=TripJson::array();
                for (auto& [k,n]:session->state().nails) result.push_back({uint32_t(k),uint32_t(k>>32),n.hits,n.at[0],n.at[1]});
                return result;
            }()},{"spikes",[&]{
                auto result=TripJson::array();
                for (auto& [k,driven]:session->state().spikes) for (auto& n:driven)
                    result.push_back({uint32_t(k),uint32_t(k>>32),n.x,n.y,n.z,n.depth,n.length,n.through,n.back});
                return result;
            }()},{"face",{{"from",faceFrom.id},{"lay",bool(faceLay)},{"pinned",facePinned},{"turn",faceTurn},{"slide",faceSlide},{"twist",faceTwist},{"nail",nailOn},{"ready",nailReady}}},
            {"swung",session->swings().size()},{"secured",session->state().fastened},{"members",session->state().members.size()},{"pieces",session->state().logs.size()},{"timber",timberHint},
            {"outfit_count",wardrobe.limit(Wardrobe::Outfit)},{"outfit_slot",int(wardrobe.value[Wardrobe::Outfit])},
            {"archer",archerReport()},{"ropes",ropeReport()},{"rope",view.rope.load},{"load_kg",view.rope.mass_kg},{"hand",view.rope.hand},{"pace",view.pace},{"strain",view.strain},{"energy",status.energy.value},
            {"strikes",view.strikes},{"lashings",ties},{"effort",view.rope.effort},{"rope_at",view.rope.at},{"knot",{knotId,knotMm,joinId,joinMm}},{"marks",session->state().marks.size()},
            {"cuts",[&]{auto v=TripJson::array();for (auto& m:session->state().marks) v.push_back({m.log,int(m.cut),m.at,m.done});return v;}()},{"cut_mm",cutMm},{"tension",view.rope.tension_n},{"shoulder",view.shoulder},{"stones",stones},{"stumps_removed",session->state().flushed.size()},{"in_stump_m",inStump},
            {"crushed_cells",nature.tracks.size()},{"ground",worked},{"footing",view.footing},{"earth",earth},{"earth_revision",session->state().earth_revision},{"spoil",session->state().spoil},{"ground_hint",groundHint},{"rake_path",rakePath},{"blocked",blocked},{"planted",roots},{"mature",matureTrees},
            {"snow_depth_m",snowDepth(feet.x,feet.z)},{"snow_surface",snowBody!=~0u},
            {"snow_at_tool_m",snowDepth(impactAt.x,impactAt.z)},{"feet_m",feet.y},
            {"noclip",noclip},{"natives",natives},{"mounted",fauna.mounted},{"led",fauna.led},{"lead",{fauna.led?leadLine.length():0.,leadLine.turned()}},{"companions",session->state().companions.size()},{"waiting",session->state().waiting.size()},{"badges",badges},{"animals",animals.size()},{"wildlife",animals},{"fallen",fallen},{"wild_hint",wildHint},{"crops",session->state().crops.size()},{"alarm",alarm},
            {"tool",usingTool()?tools[selection.held==Shovel?9:selection.held-Axe].name:""},{"selection_count",selections},{"slot",selection.held_slot},{"wheel",selection.open},{"stepping",bool(approach.until)},{"swings",swings},
            {"clock_s",status.clock.second_of_day},{"hunger",status.hunger.value},{"hotbar",hotbar()},
            {"down",down},{"falling",falling},{"near_holder",hungNear},{"cleared",cleared},{"stock_cm3",stock()},{"milled_cm3",milled},
            {"bundles",kits()},{"huts",huts.size()},{"rain_under_cover",rainUnderCover},{"aim",aim},{"live_bodies",trunks.size()},
            {"surface_ml",[&]{int total=0;for (auto [_,ml]:session->state().surface_water) total+=ml;return total;}()},
            {"absorbed_ml",session->state().absorbed_ml},
            {"wet_cells",session->state().surface_water.size()},
            {"water_column",[&]{
                const auto b=basin(feet.x,feet.z);
                return TripJson::array({b.surface,b.depth,b.surface-b.depth,nature.coastDistance(feet.x,feet.z)});
            }()},
            {"source_draw_ml",[&]{int64_t net=0;for (auto& [_,v]:session->state().sources) net+=v.initial-v.ml;return net;}()},
            {"source_revision",session->state().source_revision},
            {"source_profile",[&]{
                auto profile=TripJson::array();
                for (const auto& [k,v]:session->state().sources) {
                    const double x=(k.first+.5)*.25,z=(k.second+.5)*.25;
                    if (std::hypot(feet.x-x,feet.z-z)>2.) continue;
                    const auto b=basin(x,z);
                    profile.push_back({k.first,k.second,v.initial,v.ml,b.surface,b.depth});
                    if (profile.size()==128) break;
                }
                return profile;
            }()},
            {"buckets",[&]{auto list=TripJson::array();for (auto& [id,b]:session->state().buckets) list.push_back({id,b.units,int(b.held),b.at.x,b.at.y,b.at.z,int(session->state().large_buckets.contains(id))});return list;}()},
            {"ladder",ladder.wound},{"climbing",ladder.direction},{"feet_y",feet.y},{"pulley",pulley},{"block_line",blockLine},{"mount_aim",[&]{auto v=TripJson::array();const auto k=mountAim();v.push_back(eye.x);v.push_back(eye.y);v.push_back(eye.z);v.push_back(gaze.x);v.push_back(gaze.y);v.push_back(gaze.z);if (k) {const auto t=session->tether(*k);v.push_back(int(k->on));v.push_back(double(k->along_mm));v.push_back(t?t->p.y:-1.);v.push_back(session->mount_problem(play::item::Block,*k));}return v;}()},{"fixtures",[&]{auto v=TripJson::array();for (auto& [i,f]:session->state().fixtures) v.push_back({i,int(f.item),f.lit,f.line,int(f.on.on)});return v;}()},{"blazes",[&]{auto v=TripJson::array();for (auto& [i,b]:session->state().blazes) v.push_back({i,int(b.on),b.what,session->blaze_heat(b),b.lit,b.life});return v;}()},{"charred",[&]{auto v=TripJson::array();for (auto k:session->state().charred) v.push_back(k);return v;}()},{"torch_lit",torchLit>=0},{"free_lay",freeLay},{"lay_blocked",layBlocked},{"lay_mm",{layGhost.id,layGhost.a.x,layGhost.a.y,layGhost.a.z,layGhost.b.x,layGhost.b.y,layGhost.b.z}},
            {"frame_mm",{ghostWood.a.x,ghostWood.a.y,ghostWood.a.z,ghostWood.b.x,ghostWood.b.y,ghostWood.b.z}},
            {"rail",{railStart,railEnd,railSlide}},{"pinned",fixedFrame},{"snap",frameSnap},{"builder_xz",{feet.x,feet.z}},{"preview",build},{"stack_preview",stackGhost.id},{"horizontal",horizontal},{"turn",turn},{"placement",blocked},{"save_failed",store.failed.load()},{"pending",store.pending()},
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
    if (op=="wardrobe test" || op=="wardrobe preview" || op=="wardrobe portrait") {
        SDL_Event e{};
        e.type=SDL_EVENT_KEY_DOWN;
        auto press=[&](SDL_Scancode key) { e.key.scancode=key; event(e,true); };
        press(SDL_SCANCODE_P);
        press(SDL_SCANCODE_W);
        ok=wardrobe.open;
        if(ok && op=="wardrobe test") {
            auto before=wardrobe.value;
            wardrobe.row=Wardrobe::Body;
            press(SDL_SCANCODE_RIGHT);
            press(SDL_SCANCODE_ESCAPE);
            ok=wardrobe.value==before;
            press(SDL_SCANCODE_W);
            if(!wardrobe.value[Wardrobe::Body]) press(SDL_SCANCODE_RIGHT);
            wardrobe.row=Wardrobe::Outfit;
            press(SDL_SCANCODE_RIGHT);
            press(SDL_SCANCODE_RETURN);
            ok=ok && !wardrobe.open && !wardrobe.error;
            press(SDL_SCANCODE_P);
        } else if(ok) {
            if(op=="wardrobe portrait") press(SDL_SCANCODE_Z);
            pauseOpen=false; // Let the scripted clock reach the capture frame.
        }
    } else if (op=="flight on" || op=="flight off" || op=="admin heal" ||
               op=="admin refill" || op=="admin auto" || op=="admin timber" || op=="admin creative") {
        SDL_Event e{};
        e.type=SDL_EVENT_KEY_DOWN;
        const auto action=op=="admin heal"?SDL_SCANCODE_H:op=="admin refill"?SDL_SCANCODE_F:
                          op=="admin auto"?SDL_SCANCODE_U:op=="admin timber"?SDL_SCANCODE_T:op=="admin creative"?SDL_SCANCODE_C:SDL_SCANCODE_N;
        const auto before=session->state().logs.size();
        const bool wasAuto=autoRefill,wasCreative=creative;
        for (auto key:{SDL_SCANCODE_P,action,SDL_SCANCODE_P}) {
            e.key.scancode=key;
            event(e,true);
        }
        ok=!pauseOpen && (op=="admin heal"?status.health.value==100000:
            op=="admin refill"?adminMessage=="Pack stocked":op=="admin auto"?autoRefill!=wasAuto:
            op=="admin timber"?session->state().logs.size()>before:op=="admin creative"?creative!=wasCreative:noclip==(op=="flight on"));
    } else if (op.starts_with("pointer ")) {
        std::istringstream args(op.substr(8));
        // Press and let go there. With another place and a number of wheel clicks, carry it over first.
        float x,y,u,v;
        int button,clicks=0;
        ok=book && !cookbook && bool(args>>x>>y>>button);
        const bool carry=ok && bool(args>>u>>v);
        if (carry) args>>clicks;
        if (ok) {
            SDL_Event e{};
            e.type=SDL_EVENT_MOUSE_MOTION;
            e.motion.xrel=x-packX;
            e.motion.yrel=y-packY;
            event(e,true);
            if (button) {
                e.type=SDL_EVENT_MOUSE_BUTTON_DOWN;
                e.button.button=uint8_t(button);
                event(e,true);
                if (carry) {
                    SDL_Event m{};
                    m.type=SDL_EVENT_MOUSE_MOTION;
                    m.motion.xrel=u-packX;
                    m.motion.yrel=v-packY;
                    event(m,true);
                    m={};
                    m.type=SDL_EVENT_MOUSE_WHEEL;
                    m.wheel.y=clicks<0?-1.f:1.f;
                    for (int i=std::abs(clicks);i--;) event(m,true);
                }
                if (book) e.type=SDL_EVENT_MOUSE_BUTTON_UP,event(e,true);
            }
        }
    } else if (op.starts_with("ingredient ")) {
        const auto id=std::stoull(op.substr(11));
        auto tray=ingredients();
        ok=book && cookbook && std::find(tray.begin(),tray.end(),id)!=tray.end();
        if (ok) {
            for (int i=0;i<12 && (row>=int(tray.size()) || tray[row]!=id);++i) menuKey(SDL_SCANCODE_DOWN);
            menuKey(SDL_SCANCODE_E);
        }
    } else if (op=="key escape") {
        SDL_Event e{};
        e.type=SDL_EVENT_KEY_DOWN;
        e.key.scancode=SDL_SCANCODE_ESCAPE;
        event(e,true);
        ok=!pauseOpen;
        route.escape=true;
    } else if (op.starts_with("key ")) {
        auto name=op.substr(4);
        const auto key=name=="pgup"?SDL_SCANCODE_PAGEUP:name=="pgdn"?SDL_SCANCODE_PAGEDOWN:
                       name=="backspace"?SDL_SCANCODE_BACKSPACE:name=="enter"?SDL_SCANCODE_RETURN:name=="down"?SDL_SCANCODE_DOWN:name=="up"?SDL_SCANCODE_UP:
                       name=="right"?SDL_SCANCODE_RIGHT:name=="left"?SDL_SCANCODE_LEFT:
                       name.size()==1 && name[0]>='a' && name[0]<='z'?SDL_Scancode(SDL_SCANCODE_A+name[0]-'a'):SDL_SCANCODE_UNKNOWN;
        ok=key!=SDL_SCANCODE_UNKNOWN;
        if (book) menuKey(key);
        else readKeys(route,[&](auto k){return k==key;});
    } else if (op.starts_with("seek ") || op.starts_with("look ")) {
        // Move the test actor only. Picking and crafting still require normal keys, stock and time.
        auto item=std::stoull(op.substr(5));
        auto at=item?findSource(item,{feet.x,feet.y,feet.z}):std::optional<forge::DVec3>({0,0,0});
        ok=at.has_value();
        if (item==play::item::Iron && at) {
            const auto a=asLocal(*at);
            float radius=.65f;
            for (auto& [_,cl]:clusters) for (auto& b:cl.rocks) if (b.centre()==play::spot(*at)) radius=b.scale;
            game.character().place({a.x,groundY(a.x,a.z+radius+.68)+.16,a.z+radius+.68},0);
            game.camera_rig().set_yaw(0);
            game.camera_rig().set_pitch(-.58f);
            targetId=0;
        } else if (at) {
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
    } else if (op=="horse" || op=="bear" || op=="petwolf") {
        const auto look=Quat::yaw(game.camera_rig().yaw()).rotate({0,0,-1});
        const auto kind=op=="horse"?play::AnimalKind::Horse:op=="bear"?play::AnimalKind::Bear:play::AnimalKind::Wolf;
        ok=fauna.add(terrain,99000+int(kind),kind,{feet.x+look.x*1.92,feet.y,feet.z+look.z*1.92});
    } else if (op.starts_with("animal ")) {
        // Any species by name, so many metres ahead and to the right.
        std::istringstream args(op.substr(7));
        std::string id;
        double ahead=4,right=0;
        args>>id>>ahead>>right;
        const auto look=Quat::yaw(game.camera_rig().yaw()).rotate({0,0,-1});
        ok=false;
        for (const auto& s:play::all_species()) if (id==s.id)
            ok=fauna.add(terrain,98000+int(s.kind),s.kind,{feet.x+look.x*ahead-look.z*right,feet.y,feet.z+look.z*ahead+look.x*right});
    } else if (op=="stream") {
        double best=boundary-30;
        ok=false;
        for (auto [i,j]:streamBeds) {
            const auto x=(i%513-256)*8.,z=(i/513-256)*8.;
            if (!streamBeds.contains(j) || std::hypot(x,z)>=best || nature.field(x,z)[3]>25) continue;
            best=std::hypot(x,z);
            const auto yaw=float(std::atan2(i%513-j%513,i/513-j/513));
            const auto eye=DVec3{x,0,z}+DVec3(Quat::yaw(yaw).rotate({2,0,3}));
            game.character().place({eye.x,groundY(eye.x,eye.z)+.25,eye.z},yaw);
            game.camera_rig().set_yaw(yaw+.32f);
            game.camera_rig().set_pitch(-.46f);
            ok=true;
        }
    } else if (op=="coast lapse") {
        previewTideStart=session->tick();
        ok=nature.shelf.available();
    } else if (op.starts_with("coast clock ")) {
        // Test route only. Keep the physical clock and save journal untouched.
        coastTestOffset=std::stoll(op.substr(12))-session->tick();
        nature.coastTick=session->tick()+coastTestOffset;
        ok=nature.shelf.available();
    } else if (op.starts_with("coast profile ")) {
        std::istringstream input(op.substr(14));
        double x,z;
        ok=bool(input>>x>>z) && nature.shelf.available();
        if (ok) {
            auto detail=report();
            auto& profile=detail["coast"]=TripJson::array();
            for (int k=-180;k<=160;++k) {
                const double u=x+k*.25;
                const auto c=nature.shelf.sample(u,z,nature.coastDistance(u,z));
                auto w=nature.coastalBasin(u,z,nature.coastTick);
                profile.push_back({u,c.mean+c.bed,w.depth,w.surface,c.sill});
            }
            results.push_back({{"check",cmd},{"t",t},{"pass",true},{"detail",detail}});
            return true;
        }
    } else if (op.starts_with("earth probe ")) {
        std::istringstream args(op.substr(12));
        double x=0,z=0;
        if ((ok=bool(args>>x>>z))) {
            for (int i=-256;i<=256;++i) {
                double u=x+.25*i;
                auto tile=forge::tile_at(global({u,0,z}),forge::kChunkLevel);
                auto b=initialBasin(u,z);
                BM_INFO("EARTH_PROBE %.2f %.2f %.5f %.5f %llu",u,z,terrain.ground(u,z),b.depth,
                    static_cast<unsigned long long>(forge::tile_key(tile)));
            }
        }
    } else if (op.starts_with("ground ")) {
        // Stand 1.3 m south of a place and look at it: "ground 6.5 -4".
        size_t used=0;
        const auto rest=op.substr(7);
        const double x=std::stod(rest,&used),z=std::stod(rest.substr(used));
        // Direct only the survey worker to a cold destination. Keep the current
        // collision surface under the actor until the measured height is available.
        pendingGround.reset();
        if (nature.surveys->ready(x,z+1.3,8))
            game.character().place({x,groundY(x,z+1.3)+.18,z+1.3},0);
        else pendingGround=DVec3{x,0,z+1.3};
        game.camera_rig().set_yaw(0);
        game.camera_rig().set_pitch(-.88f);
        targetId=0;
    } else if (op=="stump") {
        // Beside the nearest stump, looking at it.
        double best=1e9;
        play::Stump at;
        for (const auto& k:terrain.stumps(feet.x,feet.z,60))
            if (const double gap=std::hypot(k.foot.x-feet.x,k.foot.z-feet.z);gap<best) best=gap,at=k;
        ok=false;
        for (int k=0;k<16 && at.key && !ok;++k) {
            const double way=k*forge::kPi/8,range=at.radius+.75;
            auto p=play::on_ground(terrain,at.foot.x+range*std::sin(way),at.foot.z+range*std::cos(way));
            if (terrain.blocked(p+forge::DVec3{0,1,0},at.foot+forge::DVec3{0,.4,0}) || !terrain.trunks(p.x,p.z,.45).empty()) continue;
            game.character().place(asLocal(p)+DVec3{0,.18,0},float(way));
            game.camera_rig().set_yaw(float(way));
            game.camera_rig().set_pitch(-float(std::atan2(1.3,range)));
            targetId=0;
            ok=true;
        }
    } else if (op.starts_with("wood ")) {
        // Stand beside the loose piece nearest this length and look at it: "wood 1000" or "wood 1000 end".
        size_t used=0;
        const int want=std::stoi(op.substr(5),&used);
        const bool end=op.ends_with(" end"),tip=op.ends_with(" tip"),face=op.ends_with(" face");
        const play::Log* pick=nullptr;
        double best=1e9;
        for (auto& [id,l]:session->state().logs) if (l.where==play::Where::Ground) {
            const double score=std::abs(l.timber.length_mm-want)+.01*length(asLocal(metres(l.a))-feet);
            if (score<best) best=score,pick=&l;
        }
        ok=false;
        if (pick) {
            const auto a=metres(pick->a),b=metres(pick->b);
            const auto at=face?a:end?a+(b-a)*.04:tip?a+(b-a)*.96:(a+b)*.5;
            const auto along=std::atan2(b.x-a.x,b.z-a.z);
            for (int k=0;k<16 && !ok;++k) {
                const double way=along+forge::kPi*(face?1.+(k%2?1:-1)*(.13+(k/2)*.08):.5+(k%2?1:0)+(k/2)*.125*(k%4<2?1:-1));
                const double range=face?1.42:.62+pick->timber.a_mm*.0005;
                auto p=play::on_ground(terrain,at.x+range*std::sin(way),at.z+range*std::cos(way));
                if (terrain.blocked(p+forge::DVec3{0,1,0},at+forge::DVec3{0,.3,0}) || !terrain.trunks(p.x,p.z,.45).empty()) continue;
                game.character().place(asLocal(p)+DVec3{0,.18,0},float(way));
                game.camera_rig().set_yaw(float(way));
                game.camera_rig().set_pitch(-float(std::atan2(face?p.y+1.63-at.y:1.6,range)));
                targetId=lookedAt=0;
                ok=true;
            }
        }
    } else if (op.starts_with("sight ")) {
        // Test input only. Turn the camera at a world point without changing the target.
        std::istringstream input(op.substr(6));
        double x,y,z;
        ok=bool(input>>x>>y>>z);
        if (ok) {
            x-=feet.x; z-=feet.z;
            game.camera_rig().set_yaw(float(std::atan2(-x,-z)));
            game.camera_rig().set_pitch(float(std::atan2(y-feet.y-game.character().eye_height(),std::hypot(x,z))));
        }
    } else if (op.starts_with("archer aside ")) {
        archer.aside=std::stof(op.substr(13));  // test pictures only: the figure seen from outside while drawn
        archer.keepView=true;
    } else if (op.starts_with("bow ")) {
        // Test input only: turn the view to where an arrow would go at a tree, a point or an animal.
        const auto what=op.substr(4);
        const forge::DVec3 at{feet.x,feet.y,feet.z};
        std::optional<forge::DVec3> mark;
        if (what.starts_with("tree")) {
            double best=1e9;
            for (const auto& t:terrain.trunks(feet.x,feet.z,45)) {
                const double d=play::flat_length(t.foot-at);
                const auto chest=t.foot+forge::DVec3{0,1.4,0};
                if (d<(what=="tree far"?24:7) || d>best || terrain.blocked(at+forge::DVec3{0,1.5,0},chest)) continue;
                best=d; mark=chest;
            }
        } else if (what=="animal") {
            // Leading it as an archer does: where it will be when the arrow gets there.
            double best=1e9;
            for (const auto& a:fauna.animals()) if (a.health && !session->state().companions.contains(a.key))
                if (const double d=length(a.p-at);d<best) {
                    const auto body=living.find(a.key);
                    best=d;
                    const auto& kin=play::species(a.kind);
                    const double high=std::max(.1,kin.leg_m>0?kin.leg_m*1.15:kin.rules.radius*1.6);  // as arrowMeets has it unposed
                    mark=body==living.end()?a.p+forge::DVec3{0,high,0}:forge::DVec3{body->second.centre.x,body->second.centre.y,body->second.centre.z};
                    const auto pace=(a.p-a.previous)*10.;  // the animals move every sixth tick
                    *mark=*mark+forge::DVec3{pace.x,0,pace.z}*(d/40+.12);
                }
        } else {
            std::istringstream input(what);
            forge::DVec3 p;
            if (input>>p.x>>p.y>>p.z) mark=p;
        }
        ok=mark && sightBow(game,*mark);
    } else if (op=="ease") route.actions|=easeKey;
    else if (op=="ease off") route.actions&=~easeKey;
    else if (op.starts_with("aim ")) {
        // Turn to the loose piece nearest this length that is not on the rope, where it comes closest.
        size_t used=0;
        const int want=std::stoi(op.substr(4),&used);
        const double u=op.ends_with(" end")?.04:op.ends_with(" tip")?.96:-1;
        const play::Log* pick=nullptr;
        double best=1e9;
        for (auto& [id,l]:session->state().logs) if (l.where==play::Where::Ground && id!=view.rope.log) {
            const double score=std::abs(l.timber.length_mm-want)+.01*length(asLocal(metres(l.a))-feet);
            if (score<best) best=score,pick=&l;
        }
        ok=pick;
        if (pick) {
            const auto a=metres(pick->a),b=metres(pick->b);
            double v=u;
            if (u<0) play::point_gap({feet.x,feet.y,feet.z},a,b,v);
            const auto at=a+(b-a)*v;
            const double x=at.x-feet.x,z=at.z-feet.z;
            game.camera_rig().set_yaw(float(std::atan2(-x,-z)));
            game.camera_rig().set_pitch(float(std::atan2(at.y-feet.y-1.6,std::max(.1,std::hypot(x,z)))));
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
    } else if (op=="approach" || op=="approach far") {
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
            p -= DVec3(Quat::yaw(yaw).rotate({0,0,-((op=="approach far"?.87f:.55f)+pick->dims.base_diameter_mm*.0005f)}));
            p.y = groundY(p.x,p.z)+.45;
            game.character().place(p,yaw);
            game.camera_rig().set_yaw(yaw);
        }
    } else if (op=="strike view") game.camera_rig().set_pitch(-.52f);
    else if (op=="hold") route.actions|=play::kUse;
    else if (op.starts_with("cut ")) cutRoute=std::stoi(op.substr(4));
    else if (op.starts_with("scroll ")) scroll+=std::stoi(op.substr(7));
    else if (op=="fog") selectForecast(Mist);
    else if (op=="snow") selectForecast(Flurries);
    else if (op=="rain") selectForecast(Wet);
    else if (op=="sunny") selectForecast(Sunny);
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
    else if (op=="slot rake") {  // the bow has its place on the belt
        inventory.put(6,play::item::Rake);
        refreshPack();
        route.numbers=1u<<6;
    }
    else if (op=="make bucket" || op=="make large bucket") {
        play::Order o{play::Do::Craft};
        o.recipe=op=="make bucket"?29:30;
        orders.push_back(o);
    }
    else if (op=="make torch") {  // from an admin-stocked pack: stick, bark and cord (recipe 18)
        play::Order o{play::Do::Craft};
        o.recipe=18;
        orders.push_back(o);
    } else if (op=="make block") {  // recipe 19: two sticks, a peg and cord
        play::Order o{play::Do::Craft};
        o.recipe=19;
        orders.push_back(o);
    } else if (op=="slot block") {
        inventory.put(8,play::item::Block);
        refreshPack();
        route.numbers=1u<<8;
        ok=count(play::item::Block)>0;
    } else if (op=="make fertiliser") {  // recipe 23: coal and two bundles of fibre make four handfuls
        play::Order o{play::Do::Craft};
        o.recipe=23;
        orders.push_back(o);
    } else if (op.starts_with("craft ")) {  // any recipe by number, as the recipe book would order it
        play::Order o{play::Do::Craft};
        o.recipe=uint32_t(std::stoul(op.substr(6)));
        orders.push_back(o);
    } else if (op.starts_with("slot item ")) {  // any carried item by number into slot 6, selected
        const auto item=play::ItemId(std::stoul(op.substr(10)));
        inventory.put(6,item);
        refreshPack();
        route.numbers=1u<<6;
        ok=count(item)>0;
    } else if (op=="slot fertiliser" || op=="slot hoe") {
        const auto item=op=="slot hoe"?play::item::Hoe:play::item::Fertiliser;
        inventory.put(6,item);
        refreshPack();
        route.numbers=1u<<6;
        ok=count(item)>0;
    } else if (op=="plant") route.actions|=play::kCraft;
    else if (op=="slot torch") {
        inventory.put(7,play::item::Torch);
        refreshPack();
        route.numbers=1u<<7;
        ok=count(play::item::Torch)>0;
    } else if (op=="light torch") {  // as if held to a fire: the flame and light are what is checked
        torchLit=now;
        ok=selection.held==play::item::Torch;
    }
    else if (op=="gather") route.actions|=play::kInteract;
    else if (op=="craft") route.actions|=play::kCraft;
    else if (op=="build") route.actions|=play::kBuild;
    else if (op=="place") route.actions|=play::kUse;
    else if (op=="inventory") book=!book;
    else if (op=="rotate") route.actions|=play::kRotate;
    else if (op=="falling") ok=report()["falling"]==1;
    else if (op=="down") ok=report()["down"]==1;
    else if (op=="built") ok=!session->state().members.empty();
    else if (op=="empty") ok=stock()==0 && huts.empty() && kits()==0;
    else if (op=="ready") ok=game.spawned() && !pendingGround && !landAdmin && game.character().grounded();
    else ok=false;
    results.push_back({{"check",cmd},{"t",t},{"pass",ok},{"detail",report()}});
    failed |= !ok;
    BM_INFO("camp route %s %s %s",cmd.c_str(),ok?"PASS":"FAIL",report().dump().c_str());
    return true;
}
} // namespace bm
