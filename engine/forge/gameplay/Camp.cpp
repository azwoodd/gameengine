#include "forge/gameplay/Field.hpp"
#include "forge/geo/Hash.hpp"

namespace forge::play {
namespace {
constexpr auto tent = CampKind::Tent, cabin = CampKind::Cabin, chest = CampKind::Chest;
double width(CampKind k) { return k == chest ? .51 : k == tent ? 1.35 : 1.62; }
double depth(CampKind k) { return k == chest ? .30 : k == tent ? 1.55 : 1.62; }
DVec3 rotate(DVec3 p, int turn) {
    const double a = turn*kPi/12, c = std::cos(a), s = std::sin(a);
    return {c*p.x+s*p.z, p.y, c*p.z-s*p.x};
}
std::vector<Stack> founding(CampKind k) {
    return k == tent ? std::vector<Stack>{{item::Stick,6},{item::Cord,2}} : std::vector<Stack>{{item::Stick,1}};
}
} // namespace

uint64_t rock_key(Spot p) { return (uint64_t(uint32_t(p.x))<<32) | uint32_t(p.z); }
ItemId mineral(Spot p) {
    const unsigned roll = unsigned(mix64(rock_key(p))%32);
    if (roll < 14) return item::Stone;
    if (roll < 21) return item::Iron;
    return ItemId(item::Iron + (roll-21));
}
bool in_camp(const SitePlan& site, DVec3 p, double margin) {
    const auto d = rotate(p-metres(site.at),-site.turn);
    return std::abs(d.x) < width(site.kind)+margin && std::abs(d.z) < depth(site.kind)+margin;
}
bool sheltered_by(const CampStructure& camp, DVec3 p) {
    const auto& site = camp.plan;
    const double y = p.y-metres(site.at).y;
    return site.kind!=chest && camp.complete() && y>-.4 && y<2.3 && in_camp(site,p,site.kind==tent ? -.24 : -.12);
}

int64_t CampStructure::need_wood() const {
    if (complete() || plan.kind==tent) return 0;
    const int64_t threshold = plan.kind==chest ? 20000 : stage==0 ? 60000 : stage==1 ? 180000 : 300000;
    return std::max<int64_t>(0,threshold-wood_cm3);
}
std::vector<Stack> CampStructure::bill() const {
    if (complete()) return {};
    if (plan.kind==tent) {
        if (stage==1) return {{item::Cloth,1}};
        return {{item::Peg,4},{item::Cord,4}};
    }
    return {{item::Nail,plan.kind==chest ? 6 : 8}};
}

// Derive the exact item transfer from the old state on both live play and replay.
// Neither a replacement chest inventory nor arbitrary amounts of built wood are accepted.
std::string camp_delta(const FieldState& state, const Change& c, std::vector<Stack>& delta) {
    const auto& site = c.site;
    auto spend = [&](const std::vector<Stack>& costs, int sign=-1) {
        for (auto d:costs) delta.push_back({d.item,sign*d.count});
    };
    if (c.what==Do::Quarry) {
        if (site.id || site.kind!=CampKind::None || site.turn || state.quarried.contains(rock_key(site.at))) return "Already quarried";
        if (state.quarried.size()>=kMaxQuarries) return "Quarry limit reached";
        if (!count_of(state.pack,item::Pick)) return "Equip a pickaxe";
        const auto id = mineral(site.at);
        delta.push_back({id,id==item::Stone ? 4 : 2});
        return {};
    }
    if (c.what==Do::Found) {
        if (built_camps(state)>=kMaxCamps || site.id!=state.next_id || site.kind<tent || site.kind>chest || site.turn<0 || site.turn>=24)
            return "Invalid camp plan";
        spend(founding(site.kind));
        return {};
    }
    auto it = state.camps.find(site.id);
    if (it==state.camps.end() || it->second.plan!=site) return "No such camp";
    const CampStructure& camp = it->second;
    if (c.what==Do::PackCamp) {
        if (generated_site(site.id)) return "This building belongs to the settlement";
        if (camp.wood_cm3) return "Timber has already been fitted";
        spend(founding(site.kind),1);
        if (site.kind==tent && camp.stage>=2) delta.push_back({item::Cloth,1});
        if (site.kind==tent && camp.complete()) spend({{item::Peg,4},{item::Cord,4}},1);
    } else if (c.what==Do::Supply) {
        if (!camp.need_wood() || c.logs_gone.size()!=1 || !state.logs.contains(c.logs_gone.front())) return "Select one cut piece";
        const auto& log = state.logs.at(c.logs_gone.front());
        if (log.branches_cm3 || (log.where!=Where::Shoulder && log.where!=Where::Ground) ||
            log.timber.length_mm < (site.kind==chest ? 400 : 950) || log.timber.length_mm>3200)
            return site.kind==chest ? "Cut timber to 0.4 - 3.2 m" : "Cut timber to 0.95 - 3.2 m";
        if (!count_of(state.pack,item::Saw)) return "Bring a saw to fit timber";
        if (lashed_load(state,log.id).size()>1) return "Unlash this timber first";
    } else if (c.what==Do::Raise) {
        if (camp.complete() || camp.need_wood()) return "Fit timber first";
        if (site.kind!=tent && !count_of(state.pack,item::Hammer)) return "Bring the hammer";
        spend(camp.bill());
    } else if (c.what==Do::Door) {
        if (site.kind!=cabin || !camp.complete()) return "Finish the cabin first";
    } else {
        const auto* def = find_item(c.item);
        if (site.kind!=chest || !camp.complete() || !def || def->liquid || c.count<1 || c.count>1000)
            return "Choose dry goods or tools";
        const bool storing = c.what==Do::Store;
        if (storing && load_of(camp.stock,{}).mass_g + int64_t(def->mass_g)*c.count > kChestGrams) return "Chest full (120 kg)";
        if (!storing && count_of(camp.stock,c.item)<c.count) return "Not enough in the chest";
        delta.push_back({c.item,storing ? -c.count : c.count});
    }
    return {};
}

void Field::plan_camp(const Order& o, Plan& p) const {
    auto reject = [&](Deny reason,std::string why) { p.deny=reason; p.text=std::move(why); };
    auto& c = p.change;
    const auto& r = cfg_.rules;
    if (o.what==Do::Quarry) {
        const auto at = metres(o.site.at);
        if (length(at-who_.feet)>4) return reject(Deny::TooFar,"Step closer to the rock");
        const auto rocks = world_.boulders(at.x,at.z,.1);
        auto rock = std::find_if(rocks.begin(),rocks.end(),[&](auto& b){return spot(b.centre)==o.site.at;});
        if (rock==rocks.end()) return reject(Deny::NothingThere,"No solid rock here");
        const DVec3 chestAt = who_.feet+DVec3{0,1,0};
        const auto to = at-chestAt;
        if (!in_reach(chestAt+to*std::max(0.,1.-1.4*rock->radius/std::max(.001,length(to))),r.reach_m,p)) return;
        c.site.at = o.site.at;
    } else if (o.what==Do::Found) {
        c.site=o.site;
        c.site.id=s_.next_id;
        const auto& site=c.site;
        if (site.kind<tent || site.kind>chest || site.turn<0 || site.turn>=24) return reject(Deny::BadOrder,"Unknown plan");
        const auto at=metres(site.at);
        const double distance=flat_length(at-who_.feet);
        if (distance>3.85 || std::abs(at.y-who_.feet.y)>1.2) return reject(Deny::TooFar,"Move closer to the site");
        if (in_camp(site,who_.feet,.35)) return reject(Deny::BadSite,"Step outside the footprint");
        if (!world_.ready(at.x,at.z,4)) return reject(Deny::BadSite,"Waiting for the ground");
        if (world_.blocked(who_.feet+DVec3{0,1,0},at+DVec3{0,.35,0})) return reject(Deny::Blocked,"Clear the approach");
        const auto w=width(site.kind), d=depth(site.kind);
        for (int x=-2;x<=2;++x) for (int z=-2;z<=2;++z) {
            auto q=at+rotate({w*x*.5,0,d*z*.5},site.turn);
            if (world_.habitat(q.x,q.z).water>=kDryLimit || world_.sheltered(q)) return reject(Deny::BadSite,"Choose dry, open ground");
            const double dy=world_.ground(q.x,q.z)-at.y;
            if (std::abs(dy)>(site.kind==chest?.09:.28) || (!x && !z && std::abs(dy)>.001))
                return reject(Deny::BadSite,"Find a flatter patch");
            for (const auto& [id,other]:s_.camps) if (in_camp(other.plan,q,.20)) return reject(Deny::BadSite,"Another structure is in the way");
        }
        for (const auto& [id,other]:s_.camps) if (in_camp(site,metres(other.plan.at),.2)) return reject(Deny::BadSite,"Another structure is in the way");
        for (const auto& t:world_.trunks(at.x,at.z,4)) if (in_camp(site,t.foot,t.radius+.1)) return reject(Deny::BadSite,"A tree is in the way");
        for (const auto& t:world_.stumps(at.x,at.z,4)) if (in_camp(site,t.foot,t.radius)) return reject(Deny::BadSite,"Clear the stump first");
        for (const auto& b:world_.boulders(at.x,at.z,5)) if (in_camp(site,b.centre,b.radius)) return reject(Deny::BadSite,"Mine the boulder first");
        for (const auto& t:s_.planted) if (in_camp(site,metres(t.at),.35)) return reject(Deny::BadSite,"Leave space for the sapling");
        for (const auto& [id,f]:s_.fires) if (in_camp(site,metres(f.at),1.2)) return reject(Deny::BadSite,"Leave the fire clear");
        auto overlaps=[&](const auto& timber) {
            auto a=metres(timber.a), b=metres(timber.b);
            for (int j=0,n=int(length(b-a)*4)+1;j<=n;++j)
                if (in_camp(site,lerp3(a,b,double(j)/n),.1+timber.timber.a_mm*.0005)) return true;
            return false;
        };
        for (const auto& [id,m]:s_.members) if (overlaps(m)) return reject(Deny::BadSite,"Clear the frame");
        for (const auto& [id,l]:s_.logs) if (l.where==Where::Ground && overlaps(l)) return reject(Deny::BadSite,"Move loose timber clear");
        p.ticks=site.kind==tent ? 90 : 30;
        p.made=site.id;
    } else {
        auto it=s_.camps.find(o.site.id);
        if (it==s_.camps.end()) return reject(Deny::NothingThere,"No such camp");
        c.site=it->second.plan;
        const auto at=metres(c.site.at);
        if (length(who_.feet-at)>(c.site.kind==chest?2.2:3.25)) return reject(Deny::TooFar,"Move closer to the site");
        if (o.what==Do::Supply) {
            const auto id=uint32_t(o.target);
            if (!s_.logs.contains(id) || o.target!=id) return reject(Deny::NothingThere,"Bring a cut piece to the site");
            const auto& l=s_.logs.at(id);
            if (shouldered() && l.where!=Where::Shoulder) return reject(Deny::HandsFull,"Use the carried piece first");
            if (l.where==Where::Ground) {
                if (!still(id)) return reject(Deny::Blocked,"Wait for the timber to settle");
                if (covered(l) || supports_timber(l)) return reject(Deny::Blocked,"Take the top piece first");
                double u;
                const auto a=metres(l.a),b=metres(l.b);
                if (point_gap(who_.feet,a,b,u)>r.reach_m) return reject(Deny::TooFar,"Move closer to the timber");
                if (!in_reach(lerp3(a,b,u),r.reach_m+.5,p)) return;
            }
            c.logs_gone={id};
            p.ticks=55;
        } else if (o.what==Do::Store || o.what==Do::Retrieve) {
            c.item=o.item;
            c.count=o.count;
        } else if (o.what==Do::Door) {
            const auto d=rotate(who_.feet-at,-c.site.turn);
            if (std::hypot(d.x,d.z-1.5)>2.) return reject(Deny::TooFar,"Stand by the door");
            if (it->second.open && std::abs(d.x)<.88 && std::abs(d.z-1.5)<.45) return reject(Deny::Blocked,"Step out of the doorway");
        } else p.ticks=90;
        p.made=c.site.id;
    }
    if (auto error=camp_delta(s_,c,c.pack);!error.empty()) return reject(Deny::BadOrder,error);
    std::vector<Stack> need;
    for (auto d:c.pack) if (d.count<0) need.push_back({d.item,-d.count});
    if (afford(need,p)) carry(p);
}
} // namespace forge::play
