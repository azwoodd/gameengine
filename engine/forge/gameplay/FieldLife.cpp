#include "forge/gameplay/Field.hpp"
#include "forge/gameplay/LandingCabin.hpp"
#include "forge/geo/Hash.hpp"
#include "forge/gameplay/Archery.hpp"
#include "forge/gameplay/Species.hpp"

namespace forge::play {

bool Field::command_pet(uint64_t key,DVec3 at) {
    if (!s_.companions.contains(key) || !(length(at-who_.feet)<=3.5)) return false;
    Change c;
    c.what=s_.waiting.contains(key)?Do::Follow:Do::Stay;
    c.resource=key;
    if (c.what==Do::Stay) c.fallen=spot(at);
    return commit(c)==Deny::None;
}

bool Field::hitch(uint64_t key,DVec3 horse,const HitchKnot& knot) {
    if (!s_.horses.contains(key) || s_.waiting.contains(key) || !(length(horse-who_.feet)<=3.5)) return false;
    const auto held=tether(knot);
    if (!held || length(held->p-horse)>kLeadLength) return false;
    Change c;
    c.what=Do::Hitch;
    c.resource=key;
    c.fallen=spot(horse);
    c.knot=knot;
    c.knot.at=spot(held->p);
    return commit(c)==Deny::None;
}

std::optional<Field::Tether> Field::tether(const HitchKnot& knot) const {
    if (knot.on==HitchOn::Tree) {
        const auto p=metres(knot.at);
        for (const auto& t:world_.trunks(p.x,p.z,2.)) if (t.key==knot.id) {
            const double up=knot.along_mm*.001;
            return Tether{t.foot+DVec3{0,up,0},{0,1,0},t.radius_at(up)};
        }
        if (!world_.ready(p.x,p.z,2.)) return Tether{p,{0,1,0},.12};
        return {};
    }
    const auto on=[&](const auto& piece)->Tether {
        const auto a=metres(piece.a),b=metres(piece.b);
        const double len=std::max(.001,length(b-a));
        return {lerp3(a,b,std::clamp(knot.along_mm*.001/len,0.,1.)),(b-a)*(1/len),half_thickness(piece.timber)};
    };
    const auto id=uint32_t(knot.id);
    if (knot.on==HitchOn::Member && s_.members.contains(id)) return on(s_.members.at(id));
    if (knot.on==HitchOn::Log && s_.logs.contains(id) && s_.logs.at(id).where==Where::Ground) return on(s_.logs.at(id));
    if (knot.on==HitchOn::Camp && s_.camps.contains(id)) {  // just inside the wall face, so "out" is off the wall
        const auto at=metres(knot.at);
        return Tether{at-wall_normal(s_.camps.at(id).plan,at)*.05,{0,1,0},.05};
    }
    return {};
}

// A lead holds as long as what it is tied to stays put. Felling the tree, taking the rail down or dragging
// the log past the end of the rope lets the horse go.
void Field::check_hitches(std::vector<Report>& out) {
    if (s_.hitched.empty() || tick()%30) return;
    for (const auto& [key,knot]:std::map<uint64_t,HitchKnot>(s_.hitched)) {
        const auto held=tether(knot);
        if (held && length(held->p-metres(s_.waiting.at(key)))<=kLeadLength+.4) continue;
        Change c;
        c.what=Do::Follow;
        c.resource=key;
        if (commit(c)!=Deny::None) return;
        out.push_back({0,Do::Follow,Phase::Note,Deny::None,"Your horse is loose    /    Its hitch gave way"});
    }
}

bool Field::lose_wolf(uint64_t key,DVec3 at) {
    if (!s_.companions.contains(key) || s_.horses.contains(key) || s_.dead.size()>=8192) return false;
    Change c;
    c.what=Do::LostWolf;
    c.resource=key;
    c.fallen=spot(at);
    return commit(c)==Deny::None;
}

bool Field::befriend(uint64_t key,DVec3 at,AnimalKind kind) {
    if (!known(kind) || !tameable(species(kind))) return false;
    const bool horse=kind==AnimalKind::Horse;
    const auto food=horse?item::Root:item::Meat;
    if (!key || s_.companions.size()>=2 || s_.companions.contains(key) || s_.dead.contains(key)
        || length(at-who_.feet)>3. || !count_of(s_.pack,food)) return false;
    Change c;
    c.what=horse?Do::TameHorse:kind==AnimalKind::Wolf?Do::Befriend:Do::Tame;
    if (c.what==Do::Tame) c.species=kind;
    c.resource=key;
    c.pack={{food,-1}};
    return commit(c)==Deny::None;
}

bool Field::record_kill(uint64_t key, AnimalKind kind, DVec3 at) {
    if (!key || s_.companions.contains(key) || s_.dead.contains(key) || s_.dead.size()>=8192 || !known(kind) || species(kind).nature==Nature::Horse ||
        !std::isfinite(length(at)) || flat_length(at)>kTravel) return false;
    Change c;
    c.what=Do::Kill;
    c.resource=key;
    c.species=kind;
    c.fallen=spot(on_ground(world_,at.x,at.z));
    return commit(c)==Deny::None;
}

namespace {
Shaft resting(uint32_t id,ItemId arrow,DVec3 point,DVec3 way) {
    Shaft k;
    k.id=id; k.item=arrow; k.at=spot(point);
    way=normalize(way);
    k.dx=(int32_t)std::lround(way.x*1000); k.dy=(int32_t)std::lround(way.y*1000); k.dz=(int32_t)std::lround(way.z*1000);
    return k;
}
}  // namespace

double Field::worn(ItemId bow) const {
    const auto it=s_.wear.find(bow);
    const BowDef* b=find_bow(bow);
    return !b || it==s_.wear.end()?0:std::min(1.,it->second/(b->life*1000.));
}

bool Field::loose(ItemId bow,ItemId arrow,double draw,int32_t cost,bool* broke) {
    const BowDef* b=find_bow(bow);
    if (!b || !count_of(s_.pack,bow) || !count_of(s_.pack,arrow)) return false;
    Change c;
    c.what=Do::Loose;
    c.item=bow;
    c.count=std::clamp((int32_t)std::lround(draw*1000),1,1000);
    c.shaft.item=arrow;
    c.pack={{arrow,-1}};
    const auto it=s_.wear.find(bow);
    const bool last=(it==s_.wear.end()?0:it->second)+c.count>=b->life*1000LL;
    if (last) c.pack.push_back({bow,-1});
    const Survival::State before=body_.state();
    if (cost>0) body_.tire(cost);
    if (commit(c)!=Deny::None) {
        std::string err;
        body_.restore(before,err);
        return false;
    }
    if (broke) *broke=last;
    return true;
}

uint32_t Field::lodge(ItemId arrow,DVec3 point,DVec3 way) {
    Change c;
    c.what=Do::Lodge;
    c.shaft=resting(s_.next_id,arrow,point,way);
    return commit(c)==Deny::None?c.shaft.id:0;
}

bool Field::lose_arrow(ItemId arrow) {
    Change c;
    c.what=Do::Lodge;
    c.shaft.item=arrow;
    c.shaft.lost=1;
    return commit(c)==Deny::None;
}

bool Field::drop_shaft(uint32_t id,DVec3 point,DVec3 way) {
    const auto it=s_.shafts.find(id);
    if (it==s_.shafts.end()) return false;
    Change c;
    c.what=Do::Lodge;
    c.shaft=resting(id,it->second.item,point,way);
    return commit(c)==Deny::None;
}

bool Field::gather(uint32_t id) {
    const auto it=s_.shafts.find(id);
    if (it==s_.shafts.end() || length(metres(it->second.at)-(who_.feet+DVec3{0,.9,0}))>cfg_.rules.reach_m+.3) return false;
    Plan p;
    p.change.what=Do::Gather;
    p.change.resource=id;
    p.change.pack={{it->second.item,1}};
    return carry(p) && commit(p.change)==Deny::None;
}

bool Field::scavenge(uint64_t key, DVec3 at) {
    auto it=s_.dead.find(key);
    if (it==s_.dead.end() || it->second.taken || length(metres(it->second.at)-at)>1.6) return false;
    Change c;
    c.what=Do::Scavenge;
    c.resource=key;
    return commit(c)==Deny::None;
}

bool Field::graze(DVec3 at) {
    // Keep the rack and the initial foraging route safe. Never take from a pack.
    if (flat_length(at)<32) return false;
    Change c;
    for (auto [key,pos]:s_.crops) if (length(metres(pos)-at)<1.45) {
        c.what=Do::Browse;
        c.resource=key;
        return commit(c)==Deny::None;
    }
    const auto& tile=places(tile_at(cfg_.landing.to_ecef(at),kChunkLevel));
    for (size_t i=0;i<tile.nodes.size();++i) {
        const auto& n=tile.nodes[i];
        if ((n.kind!=NodeKind::Root && n.kind!=NodeKind::Berries) ||
            flat_length(tile.at[i])<32 || flat_length(tile.at[i]-at)>1.65) continue;
        const auto& rule=cfg_.rules.forage.of(n.kind);
        auto it=s_.picked.find(n.key);
        const Picked* was=it==s_.picked.end()?nullptr:&it->second;
        if (!available(n,rule,was,tick())) continue;
        c.what=Do::Graze;
        c.picked={after_pick(n,rule,was,tick(),1)};
        return commit(c)==Deny::None;
    }
    return false;
}

namespace {
// New expeditions discover ridge tents. Existing cabin plans remain valid on replay.
// Ground cells and loot are derived from the same plans on replay.
using Plans=std::vector<SitePlan>;
WorkedGround garden(const Plans& plans) {
    WorkedGround g;
    const auto p=metres(plans[0].at);
    const auto origin=ground_at(p.x,p.z);
    for (int x=-7;x<(plans.size()==3?28:8);++x) for (int z=-7;z<21;++z) {
        const bool bed=x>=-7 && x<=-3 && z>=9 && z<=18;
        const bool path=(z>=6 && (std::abs(x)<=1 || (plans.size()==3 && std::abs(x-20)<=1))) ||
                        (z>=11 && z<=13 && x>=0 && x<=(plans.size()==3?20:5));
        const bool under=z<=6 && (x<=6 || x>=13);
        if (bed || path || under) g[{origin.x+x,origin.z+z}]={uint8_t(bed?245:0),uint8_t(path?235:0),255};
    }
    return g;
}
}

size_t built_camps(const FieldState& s) {
    return size_t(std::distance(s.camps.begin(),s.camps.lower_bound(0x80000000u)));
}

bool valid_settlement(const FieldState& s, const Plans& plans) {
    if (plans.size()==1) {
        const auto& b=plans.front();
        const auto p=metres(b.at);
        if (b.id!=kLandingCabin || b.kind!=CampKind::Cabin || b.turn!=0 ||
            flat_length(p)<9 || flat_length(p)>38 || std::abs(p.y)>12000 ||
            s.camps.contains(b.id) || s.camps.size()-built_camps(s)>=kMaxSettled) return false;
        for (const auto& [_,existing]:s.camps)
            if (flat_length(metres(existing.plan.at)-p)<6) return false;
        return true;
    }
    if (plans.size()<2 || plans.size()>3 || s.camps.size()-built_camps(s)+plans.size()>kMaxSettled) return false;
    const auto& main=plans.front();
    const auto p=metres(main.at);
    if (main.kind!=CampKind::Tent && main.kind!=CampKind::Cabin) return false;
    if (!generated_site(main.id) || main.id%4 || flat_length(p)<48 || flat_length(p)>kTravel) return false;
    for (size_t i=0;i<plans.size();++i) {
        auto& b=plans[i];
        if (b.id!=main.id+i || b.turn || s.camps.contains(b.id) ||
            b.kind!=(i==1?CampKind::Chest:main.kind)) return false;
        const auto delta=metres(b.at)-p;
        if (std::abs(delta.x-(i==2?5.:i==1?1.25:0.))>.001 ||
            std::abs(delta.z-(i==1?2.35:0.))>.001 || std::abs(delta.y)>1.) return false;
    }
    const auto g=garden(plans);
    if (s.ground.size()+g.size()>kMaxGround) return false;
    for (auto& [k,_]:g) if (s.ground.contains(k)) return false;
    for (auto& [_,b]:s.camps) if (flat_length(metres(b.plan.at)-p)<10) return false;
    return true;
}

void settle(FieldState& s, const Plans& plans) {
    for (const auto& b:plans) {
        auto& c=s.camps[b.id];
        c.plan=b;
        const bool chest=b.kind==CampKind::Chest;
        c.stage=chest?1:3;
        if (chest) c.stock={{item::Nail,6+int(mix64(b.id)%9)}, {item::Cord,3+int(mix64(b.id+1)%5)},
                            {item::Bandage,1},{item::RoastRoot,2}};
    }
    if (plans.size()==1) return;
    s.ground.merge(garden(plans));
    const auto p=metres(plans[0].at);
    for (int x:{-6,-4}) for (int z:{10,12,14,16,18}) {
        auto at=spot(p+DVec3{(x+.5)*.25,0,(z+.5)*.25});
        s.crops.emplace(rock_key(at),at);
    }
}

bool Field::discover(DVec3 p, uint32_t id, bool pair) {
    const bool cabin=id==kLandingCabin;
    if (cabin && (pair || !niagara_landing(cfg_.landing))) return false;
    if (flat_length(p)<(cabin?9:48) || flat_length(p)>kTravel-20 || !world_.ready(p.x,p.z,10)) return false;
    if (!cabin && s_.ground.size()>kMaxGround/2) return false;  // leave the player ground to work
    const DVec3 centre{p.x+(pair?2.5:0.),0,p.z+(cabin?0.:1.5)};
    const double radius=cabin?4.8:pair?5.6:4.1;
    auto near=[&](DVec3 pos,double extra) { return flat_length(pos-centre)<radius+extra; };
    if (near(who_.feet,3)) return false;
    for (auto& t:world_.trunks(centre.x,centre.z,radius+2)) if (near(t.foot,t.radius)) return false;
    for (auto& t:world_.stumps(centre.x,centre.z,radius+2)) if (near(t.foot,t.radius)) return false;
    for (auto& b:world_.boulders(centre.x,centre.z,radius+5)) if (near(b.centre,b.radius)) return false;
    for (auto& t:s_.planted) if (near(metres(t.at),1)) return false;
    for (auto& [_,f]:s_.fires) if (near(metres(f.at),1.5)) return false;
    auto timber=[&](const auto& l) {
        double u;
        return point_gap(centre,flattened(metres(l.a)),flattened(metres(l.b)),u)<radius+1;
    };
    for (auto& [_,m]:s_.members) if (timber(m)) return false;
    for (auto& [_,l]:s_.logs) if ((l.where==Where::Ground || l.where==Where::Hung) && timber(l)) return false;
    for (auto& [_,pile]:s_.piles) if (near(metres(pile.at),1)) return false;
    Change c;
    c.what=Do::Discover;
    auto add=[&](CampKind k,double dx,double dz) {
        auto pos=on_ground(world_,p.x+dx,p.z+dz);
        c.settlement.push_back({id++,k,spot(pos),0});
    };
    if (cabin) add(CampKind::Cabin,0,0);
    else {
        add(CampKind::Tent,0,0);
        add(CampKind::Chest,1.25,2.35);
        if (pair) add(CampKind::Tent,5,0);
    }
    if (!valid_settlement(s_,c.settlement)) return false;
    const double base=metres(c.settlement.front().at).y;
    for (int x=-4;x<=(pair?14:4);++x) for (int z=cabin?-9:-4;z<=11;++z) {
        const auto q=on_ground(world_,p.x+x*.5,p.z+z*.5);
        if (cabin && z<=7 && (std::abs(q.y-base)>.20 || s_.ground.contains(ground_at(q.x,q.z)))) return false;
        if (world_.habitat(q.x,q.z).water>=kDryLimit || std::abs(q.y-base)>.68 || world_.sheltered(q)) return false;
        for (auto& b:c.settlement) if (in_camp(b,q,.2) &&
            std::abs(q.y-metres(b.at).y)>(b.kind==CampKind::Chest?.12:.27)) return false;
    }
    return commit(c)==Deny::None;
}
} // namespace forge::play
