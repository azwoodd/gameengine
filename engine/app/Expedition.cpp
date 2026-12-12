#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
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
    boundary = home ? 800 : 1050;
    region = home ? "HOLME WOOD" : format("%.4f   %.4f",doc.at("pin")[0].get<double>(),doc.at("pin")[1].get<double>());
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
    store.open(dir/"saves"/"camp-v1.sqlite",doc.dump(),[this](const auto& op){replay(op);});
    std::vector<Tree> restored;
    std::vector<play::Actor> owners;
    for (const auto& [_,tree] : sim.records()) restored.push_back(tree);
    for (const auto& [_,actor] : sim.actors()) owners.push_back(actor);
    std::string error;
    if (!sim.load(restored,owners,error)) throw DataError("camp restore: "+error);
    if (r) art(*r,dir);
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

Expedition::~Expedition() {
    for (auto [_,bodyId] : trunks) physics.remove(bodyId);
    for (auto b : hutBodies) physics.remove(b);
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
    auto& cl = clusters[key];
    cl.center = offset;
    cl.sites = std::move(tile.trees);
    for (const auto& p : tile.plants)
        if (p.species==4 && p.scale>.52f) cl.rocks.push_back(offset+DVec3(p.local));
    if (flat(feet-offset)<180) nearOrigin.x = 1e8;
}
void Expedition::detach(std::uint64_t key) { clusters.erase(key); }

void Expedition::nearby() {
    if (flat(feet-nearOrigin)<3) return;
    nearOrigin = feet;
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

play::RestPose Expedition::rest(const Tree& tree) const {
    auto base = local(tree.fall.pivot);
    auto dir = asLocal(frame.dir_to_local(tree.fall.direction));
    const double len = tree.dims.height_mm*.001-.30, radius = tree.dims.base_diameter_mm*.0005;
    // Hinge at the cut and stop against the highest support angle along the tapered bole.
    base.y += radius*.33;
    double slope = -.85;
    for (int i=1;i<=24;++i) {
        const double d = i*len/24;
        const auto p = base+dir*d;
        slope = std::max(slope,(groundY(p.x,p.z)+radius*(1-d/len)-base.y)/d);
    }
    auto axis = normalize(dir+DVec3{0,std::min(slope,.95),0});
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
        for (auto p : cl.rocks) if (flat(p-h.p)<2.4) return "Move away from rocks";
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
void Expedition::input(bool captured, bool scripted) {
    if (scripted) return;
    const auto keys = SDL_GetKeyboardState(nullptr);
    const bool click = (SDL_GetMouseState(nullptr,nullptr)&SDL_BUTTON_LMASK)!=0;
    unsigned mask = unsigned(click) | (keys[SDL_SCANCODE_B]<<1) | (keys[SDL_SCANCODE_C]<<2) |
                    (keys[SDL_SCANCODE_E]<<3) | (keys[SDL_SCANCODE_R]<<4) | (keys[SDL_SCANCODE_ESCAPE]<<5) |
                    (keys[SDL_SCANCODE_I]<<6);
    unsigned edge = captured ? mask & ~prev : 0;
    prev = mask;
    if (edge&64) book=!book;
    held = captured && click;
    place |= build && (edge&1);
    toggle |= bool(edge&2) || (build && (edge&32));
    craft |= bool(edge&4);
    collect |= bool(edge&8);
    rotate |= bool(edge&16);
}

void Expedition::tick(Game& game) {
    if (!game.spawned() || game.travelling() || game.possession()!=Possession::OnFoot) return;
    auto& ch = game.character();
    ++now;
    feet = ch.position();
    facing = ch.yaw();
    if (flat(feet)>boundary) {
        const double f = (boundary-2)/flat(feet);
        feet = {feet.x*f,feet.y+.3,feet.z*f};
        ch.teleport(feet);
        notify("Edge of landing  /  Choose another pin to travel");
    }
    nearby();
    if (toggle) {
        build = !build;
        turn = (int(std::round(facing*4/kPi))+8)%8;
    }
    if (rotate && build) turn = (turn+1)%8;
    const auto look = Quat::yaw(facing).rotate({0,0,-1});
    const play::Pose pose{global(feet),frame.dir_to_ecef({look.x,0,look.z})};
    auto blocker = [&](auto from,auto to) {
        RayHit hit;
        auto start = local(from), ray = local(to)-start;
        return physics.raycast(start,Vec3(ray),hit,false) && hit.user!=treeTag ? hit.distance : 1e6;
    };
    aim = gatherSite = 0;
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
    closest = sim.rules().gather_reach_m;
    for (const auto& [id,tree] : sim.records()) {
        if (tree.state==play::TreeState::Falling && now-tree.fall.start_tick>=duration)
            cmds.push_back({play::CmdKind::Settle,now,0,0,id,rest(tree)});
        if (tree.state!=play::TreeState::Downed) continue;
        auto a = local(tree.rest.base), d = asLocal(frame.dir_to_local(tree.rest.axis));
        double dist = length(feet-a-d*std::clamp(dot(feet-a,d),0.,(tree.dims.height_mm-300)*.001));
        if (dist<=closest) { gatherSite = id; closest = dist; }
    }
    if (!build && held && ch.grounded() && now-lastSwing>=30) {
        lastSwing = now;
        cmds.push_back({play::CmdKind::Swing,now,1,++serial});
    }
    if ((build || !ch.grounded()) && sim.pending_swings())
        cmds.push_back({play::CmdKind::Cancel,now,1,serial});
    if (collect && !build && gatherSite) cmds.push_back({play::CmdKind::Gather,now,1,++serial,gatherSite});
    std::vector<play::Event> events;
    sim.step(now,cmds,[&](auto,auto){return pose;},blocker,events);
    for (const auto& e : events) {
        BM_INFO("camp %s",play::trace_line(e).c_str());
        if (e.kind==play::EvKind::FallStarted || e.kind==play::EvKind::Settled || e.kind==play::EvKind::Gathered)
            body(*sim.record(e.site));
        if (e.kind==play::EvKind::FallStarted) notify("Timber!   Stand clear");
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
    toggle = collect = craft = rotate = place = false;
}

TripJson Expedition::report() const {
    int down=0, falling=0, cleared=0;
    for (const auto& [_,tree] : sim.records()) {
        down += tree.state==play::TreeState::Downed;
        falling += tree.state==play::TreeState::Falling;
        cleared += tree.state==play::TreeState::Cleared;
    }
    return {{"down",down},{"falling",falling},{"cleared",cleared},{"stock_cm3",stock()},{"milled_cm3",milled},
            {"bundles",kits()},{"huts",huts.size()},{"aim",aim},{"live_bodies",trunks.size()},
            {"placement",why},{"save_failed",store.failed.load()},{"pending",store.pending()},
            {"tree_hash",format("%016llx",(unsigned long long)sim.state_hash())}};
}

// Test routes use the same tick commands as the keyboard. Move only the test
// actor, without synthesizing events, bypassing stock checks or spawning trees.
bool Expedition::action(Game& game, const std::string& cmd, double t, TripJson& results, bool& failed) {
    if (!cmd.starts_with("camp ")) return false;
    auto op = cmd.substr(5);
    bool ok = true;
    if (op=="approach") {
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
    } else if (op=="hold") held=true;
    else if (op=="release") held=false;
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
