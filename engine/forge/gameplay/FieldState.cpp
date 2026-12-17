#include "forge/gameplay/FieldState.hpp"

#include <algorithm>
#include <bit>
#include <cstring>
#include <type_traits>

#include "forge/geo/Hash.hpp"
#include "forge/gameplay/Archery.hpp"
#include "forge/gameplay/Species.hpp"
#include "forge/gameplay/LandingCabin.hpp"

namespace forge::play {

bool mountable(ItemId item) { return item == item::Block || item == item::Torch; }

bool fixture_host(const FieldState& s, const HitchKnot& k) {
    const auto piece = [&](const Timber& t) { return k.along_mm >= 0 && k.along_mm <= t.length_mm; };
    if ((k.id >> 32 && k.on != HitchOn::Tree) || flat_length(metres(k.at)) > kTravel) return false;
    switch (k.on) {
        case HitchOn::Tree: return k.id && k.along_mm >= 0 && k.along_mm <= 30000;
        case HitchOn::Member: {
            const auto it = s.members.find(uint32_t(k.id));
            return it != s.members.end() && piece(it->second.timber);
        }
        case HitchOn::Log: {
            const auto it = s.logs.find(uint32_t(k.id));
            return it != s.logs.end() && it->second.where == Where::Ground && piece(it->second.timber);
        }
        case HitchOn::Camp: {  // a cabin with its walls up, at a point on them
            const auto it = s.camps.find(uint32_t(k.id));
            if (it == s.camps.end() || k.along_mm || it->second.plan.kind != CampKind::Cabin || it->second.stage < 2) return false;
            const DVec3 p = metres(k.at), base = metres(it->second.plan.at);
            // Lowest course centre is 130 mm sill + 125 mm. Compare in journal millimetres.
            return in_camp(it->second.plan, p, .3) && !in_camp(it->second.plan, p, -.45) &&
                   int64_t(k.at.y) - it->second.plan.at.y >= 255 && p.y < base.y + 2.4;
        }
        default: return false;
    }
}

int lent(const FieldRules& r, ItemId item) {
    if (item >= item::Axe && item <= item::Shovel) return 1;
    if (item == item::Rope) return r.loan_rope;
    if (item == item::Cord) return r.loan_cord;
    if (!r.freight) return 0;
    return item == item::Nail ? kNailBox : item == item::Bow ? 1 : item == item::Arrow ? kSheaf : 0;
}

const char* do_name(Do d) {
    switch (d) {
        case Do::Kill: return "Fallen animal";
        case Do::Dress: return "Gather meat";
        case Do::Scavenge: return "Scavenge";
        case Do::Graze: return "Graze";
        case Do::Discover: return "Discover farm";
        case Do::Harvest: return "Harvest root";
        case Do::Browse: return "Browse crop";
        case Do::TameHorse: return "Tame horse";
        case Do::Tame: return "Tame";
        case Do::Loose: return "Shoot";
        case Do::Lodge: return "Arrow at rest";
        case Do::Gather: return "Take arrow";
        case Do::Refill: return "Refill pack";
        case Do::SupplyTimber: return "Supply timber";
        case Do::Stay: return "Stay";
        case Do::Follow: return "Follow";
        case Do::Hitch: return "Hitch";
        case Do::Mount: return "Fix in place";
        case Do::Unmount: return "Take down";
        case Do::Belay: return "Tie off";
        case Do::Unbelay: return "Take the line";
        case Do::Unfix: return "Came down";
        case Do::Ignite: return "Caught fire";
        case Do::Douse: return "Went out";
        case Do::BurnOut: return "Burned";
        case Do::LiftBucket: return "Lift bucket";
        case Do::SetBucket: return "Set down bucket";
        case Do::DipBucket: return "Collect water";
        case Do::PourBucket: return "Pour water";
        case Do::DragBucket: return "Drag bucket";
        case Do::Decant: return "Pour into bucket";
        case Do::DepositWater: return "Pour onto ground";
        case Do::RecoverWater: return "Scoop from pool";
        case Do::Runoff: return "Water flow";
        case Do::DrinkPool: return "Drink from pool";
        case Do::FillPool: return "Fill from pool";
        case Do::Infiltrate: return "Water soaking in";
        case Do::DipSource: return "Draw into bucket";
        case Do::ReturnSource: return "Pour into water";
        case Do::DrinkSource: return "Drink from waterway";
        case Do::FillSource: return "Draw into vessel";
        case Do::SourceFlow: return "Water levelling";
        case Do::Excavate: return "Excavate";
        case Do::DepositEarth: return "Deposit spoil";
        case Do::MoistureCycle: return "Soil and air water exchange";
        case Do::Fertilise: return "Fertilise";
        case Do::Nail: return "Drive nail";
        case Do::DrawNail: return "Pull nail";
        case Do::Swing: return "Timber turned";
        case Do::Torn: return "Joint pulled apart";
        case Do::LostWolf: return "Companion lost";
        case Do::Befriend: return "Befriend wolf";
        case Do::Found: return "Set out camp";
        case Do::Supply: return "Fit timber";
        case Do::Raise: return "Fasten structure";
        case Do::Store: return "Store";
        case Do::Retrieve: return "Retrieve";
        case Do::Door: return "Move door";
        case Do::Quarry: return "Mine";
        case Do::PackCamp: return "Pack up";
        case Do::Pick: return "Pick up";
        case Do::Drink: return "Drink";
        case Do::Fill: return "Fill the vessel";
        case Do::Use: return "Use";
        case Do::Craft: return "Make";
        case Do::Drop: return "Put down";
        case Do::Take: return "Take";
        case Do::Collect: return "Take the tool";
        case Do::ReturnTool: return "Return to rack";
        case Do::Halve: return "Split lengthwise";
        case Do::BuildFire: return "Build a fire ring";
        case Do::FeedFire: return "Add fuel";
        case Do::Light: return "Light the fire";
        case Do::Cook: return "Put on the fire";
        case Do::TakeFood: return "Take off the fire";
        case Do::Dismantle: return "Clear the fire ring";
        case Do::Adopt: return "Fell";
        case Do::Limb: return "Cut the branches off";
        case Do::Saw: return "Cut through";
        case Do::Split: return "Split for firewood";
        case Do::Mill: return "Saw to size";
        case Do::PackLog: return "Put in the pack";
        case Do::Shoulder: return "Lift";
        case Do::PutDown: return "Put the wood down";
        case Do::Pull: return "Pull the butt back";
        case Do::Position: return "Position timber";
        case Do::Drive: return "Drive nail";
        case Do::PullNail: return "Pull nail";
        case Do::Secure: return "Secure timber";
        case Do::Place: return "Build in";
        case Do::Remove: return "Take down";
        case Do::Plant: return "Plant a birch cutting";
        case Do::Strike: return "Cut";
        case Do::Sever: case Do::Hew: return "Cut through";
        case Do::Lash: return "Lash together";
        case Do::Unlash: return "Undo the lashing";
        case Do::Till: return "Turn the soil";
        case Do::Weed: return "Clear the weeds";
        case Do::Tread: return "Make a path";
        case Do::Flush: return "Cut the stump flush";
        case Do::Rest: return "Rest";
        case Do::ComeRound: return "Come round";
        case Do::Tie: return "Tie the rope on";
        case Do::Untie: return "Untie the rope";
        case Do::Drag: return "Raise one end";
        case Do::Cancel: return "Stop";
        default: return "";
    }
}

std::vector<Consumable> FieldRules::default_food() {
    // Milli-points of health, hunger, thirst, energy. Untreated water quenches and costs a little health.
    return {{item::Berries, {0, 6'000, 3'000, 0}, 60},
            {item::RoastRoot, {1'000, 16'000, 0, 4'000}, 150},
            {item::RoastMeat, {1'500, 26'000, 0, 6'000}, 160},
            {item::RawWater, {-1'500, 0, 14'000, 0}, 90},
            {item::CleanWater, {0, 0, 14'000, 0}, 90},
            {item::Bandage, {20'000, 0, 0, 0}, 240}};
}

int64_t timber_g(const Timber& t, const FieldRules& r) { return t.volume_cm3 * r.wood_g_per_l / 1000; }
int64_t log_g(const Log& l, const FieldRules& r) { return (l.timber.volume_cm3 + l.branches_cm3) * r.wood_g_per_l / 1000; }

const Mark* mark_on(const FieldState& s, uint32_t log, Do cut, int32_t at, int32_t near_by) {
    const Mark* best = nullptr;
    for (const Mark& m : s.marks)
        if (m.log == log && m.cut == cut && std::abs(m.at - at) <= near_by && (!best || std::abs(m.at - at) < std::abs(best->at - at))) best = &m;
    return best;
}

int64_t standing_wood(const FieldState& s) {
    int64_t v = 0;
    for (const auto& [id, l] : s.logs) v += l.timber.volume_cm3 + l.branches_cm3;
    for (const auto& [id, camp] : s.camps) v += camp.wood_cm3;
    for (const auto& [id, m] : s.members) v += m.timber.volume_cm3;
    return v;
}

Load timber_load(const FieldState& s, const FieldRules& r) {
    Load l=s.spoil?spoil_load(s.spoil):Load{};
    for (const auto& [id, x] : s.logs)
        if (x.where == Where::Pack) l.mass_g += timber_g(x.timber, r), l.bulk_cm3 += x.timber.volume_cm3;
    return l;
}

std::vector<uint32_t> lashed_load(const FieldState& s, uint32_t id) {
    std::vector<uint32_t> v{id};
    if (s.lashings.empty()) return v;
    for (size_t i = 0; i < v.size(); ++i)
        for (const auto& [key, l] : s.lashings)
            if (l.a == v[i] || l.b == v[i])
                if (const uint32_t other = l.a == v[i] ? l.b : l.a; std::find(v.begin(), v.end(), other) == v.end()) v.push_back(other);
    return v;
}

// ---- checking ----

namespace {

enum Part : unsigned { kPack = 1, kPicked = 2, kPiles = 4, kLogs = 8, kLogsGone = 16, kMembers = 32, kMembersGone = 64, kFiresGone = 128 };

// Which lists a kind of change may use. -1 for kinds that are never saved.
int allowed(Do d) {
    switch (d) {
        case Do::Graze: return kPicked;
        case Do::Dress:
        case Do::TameHorse:
        case Do::Befriend:
        case Do::Tame:
        case Do::Harvest: return kPack;
        case Do::Loose:
        case Do::Refill:
        case Do::Gather: return kPack;
        case Do::Lodge:
        case Do::Discover:
        case Do::Kill:
        case Do::Scavenge:
        case Do::Stay: case Do::Follow: case Do::LostWolf: case Do::Hitch:
        case Do::Browse: return 0;
        case Do::Mount:
        case Do::Unmount: return kPack;
        case Do::Belay:
        case Do::Unbelay: return kPack | kLogs;
        case Do::Unfix: return kLogs | kPiles;
        case Do::Ignite: return 0;
        case Do::Douse: return 0;
        case Do::LiftBucket: case Do::SetBucket: case Do::DipBucket: case Do::PourBucket: case Do::DragBucket:
        case Do::Decant: case Do::DepositWater: case Do::RecoverWater: case Do::Runoff:
        case Do::DrinkPool: case Do::Infiltrate: return 0;
        case Do::Excavate: case Do::DepositEarth:
        case Do::MoistureCycle: case Do::DipSource: case Do::ReturnSource: case Do::DrinkSource: case Do::SourceFlow: return 0;
        case Do::FillSource: case Do::FillPool: return kPack;
        case Do::BurnOut: return kLogsGone | kMembersGone;
        case Do::Fertilise: return kPack | kPicked;
        case Do::Supply: return kLogsGone;
        case Do::Found:
        case Do::Raise:
        case Do::Door:
        case Do::Store:
        case Do::Retrieve:
        case Do::Quarry:
        case Do::PackCamp: return kPack;
        case Do::Pick: return kPack | kPicked;
        case Do::Plant:
        case Do::Fill:
        case Do::Use:
        case Do::Craft:
        case Do::Collect:
        case Do::ReturnTool:
        case Do::BuildFire:
        case Do::FeedFire:
        case Do::Light:
        case Do::Cook:
        case Do::TakeFood: return kPack;
        case Do::Drop:
        case Do::Take: return kPack | kPiles;
        case Do::Dismantle: return kPack | kPiles | kFiresGone;
        case Do::SupplyTimber:
        case Do::Adopt:
        case Do::PackLog:
        case Do::Shoulder:
        case Do::PutDown:
        case Do::Pull:
        case Do::Moved:
        case Do::Freed: return kLogs;
        case Do::Limb: return kLogs | kPiles;
        case Do::Saw:
        case Do::Halve:
        case Do::Mill: return kLogs | kLogsGone;
        case Do::Split: return kLogsGone | kPiles;
        case Do::Swing: return 0;
        case Do::Torn: return kPiles;
        case Do::Nail:
        case Do::DrawNail:
        case Do::Drive:
        case Do::PullNail:
        case Do::Secure: return kPack;
        case Do::Position:
        case Do::Place: return kPack | kLogsGone | kMembers;
        case Do::Sever: return kMembers | kMembersGone;
        case Do::Remove:
        case Do::Collapse: return kPack | kPiles | kLogs | kMembersGone;
        case Do::Lash: return kPack;
        case Do::Unlash: return kPack | kPiles;
        case Do::Strike:
        case Do::Till:
        case Do::Weed:
        case Do::Tread:
        case Do::Flush:
        case Do::Drink:
        case Do::Rest:
        case Do::ComeRound:
        case Do::Save: return 0;
        default: return -1;
    }
}
bool on_ground_kind(Do d, Ground& kind) {
    kind = d == Do::Till ? Ground::Till : d == Do::Tread ? Ground::Tread : Ground::Weed;
    return d == Do::Till || d == Do::Tread || d == Do::Weed;
}
// Changes with no request number. A tree is taken over once by its key, and may land while a job is running.
bool unordered(Do d) {
    if (d==Do::MoistureCycle) return true;
    return d == Do::SourceFlow || d == Do::Infiltrate || d == Do::Runoff || d == Do::Adopt || d == Do::Moved || d == Do::Collapse || d == Do::Freed || d == Do::Save ||
           d == Do::Kill || d == Do::Scavenge || d == Do::Graze || d == Do::Browse || d == Do::Discover || d == Do::Befriend || (d>=Do::TameHorse && d<=Do::Hitch) ||
           d == Do::Swing || d == Do::Torn || d == Do::Tame || (d >= Do::Loose && d <= Do::SupplyTimber) || (d >= Do::Mount && d <= Do::Unfix) ||
           (d >= Do::Ignite && d <= Do::BurnOut);
}
bool fixing(Do d) { return d >= Do::Mount && d <= Do::Unfix; }
bool burning(Do d) { return (d >= Do::Ignite && d <= Do::BurnOut) || d==Do::PourBucket; }
bool bucket_change(const Change& c) {
    return (c.what==Do::Craft && bucket_recipe(c.recipe)) || (c.what>=Do::LiftBucket && c.what<=Do::RecoverWater)
        || c.what==Do::DipSource || c.what==Do::ReturnSource;
}

template <class T>
bool unique_ids(std::vector<T> v) {
    std::sort(v.begin(), v.end());
    return std::adjacent_find(v.begin(), v.end()) == v.end();
}

bool same_place(const Log& a, const Log& b) {
    Log x = a;
    x.where = b.where, x.a = b.a, x.b = b.b, x.holder = b.holder, x.held_mm = b.held_mm;
    return x == b;
}

}  // namespace

// Something that can catch: a tree not yet burned, a log lying on the ground, a built piece, a camp other than the
// cabin at the landing, or a patch of ground.
bool burnable(const FieldState& s, const Blaze& b) {
    switch (b.on) {
        case BurnOn::Ground: return !b.what;
        case BurnOn::Tree: return b.what && !s.charred.contains(b.what);
        case BurnOn::Log: { const auto it = s.logs.find(uint32_t(b.what)); return b.what <= 0xffffffffu && it != s.logs.end() && it->second.where == Where::Ground; }
        case BurnOn::Member: return b.what <= 0xffffffffu && s.members.contains(uint32_t(b.what));
        case BurnOn::Camp: return b.what <= 0xffffffffu && b.what != kLandingCabin && s.camps.contains(uint32_t(b.what));
    }
    return false;
}

// Journal tag 88 is a delivery of finished stock, independent of standing trees.
const std::vector<Cut>& testing_timber() {
    static const auto batch = [] {
        std::vector<Cut> cuts;
        auto size = [&](int n, int length, int width, int thickness) {
            Cut q;
            q.length_mm=length; q.width_mm=width; q.thickness_mm=thickness;
            q.volume_cm3=int64_t(length)*width*thickness/1000;
            cuts.insert(cuts.end(),n,q);
        };
        size(4,2400,100,100);  // posts
        size(4,3000,100,50);   // rails
        size(8,2400,140,22);   // planks
        size(4,1200,140,22);   // short boards
        return cuts;
    }();
    return batch;
}

// This list and its order are part of journal tag 87. Version future presets separately.
std::vector<Stack> refill_delta(const Stock& pack, const PackRules& rules) {
    if (rules.vessel_units < 1) return {};
    const int64_t water = std::max<int64_t>(16,count_of(pack,item::RawWater)) +
                          std::max<int64_t>(32,count_of(pack,item::CleanWater));
    const int64_t vessels = (water + rules.vessel_units - 1) / rules.vessel_units + 2;
    const Stack targets[] = {
        {item::Nail,1000},{item::Peg,200},{item::Cord,500},{item::Rope,40},{item::Cloth,100},
        {item::Stone,200},{item::Stick,200},{item::Fibre,300},{item::Bark,100},{item::Flake,100},{item::Firewood,80},{item::Tinder,80},
        {item::Iron,80},{item::Copper,80},{item::Coal,80},{item::Clay,80},{item::Lead,80},{item::Limestone,80},
        {item::Quartz,80},{item::Salt,80},{item::Sulphur,80},{item::Tin,80},{item::Zinc,80},
        {item::Vessel,vessels},{item::RawWater,16},{item::CleanWater,32},{item::Bandage,40},
        {item::Berries,40},{item::Root,40},{item::RoastRoot,40},{item::Meat,40},{item::RoastMeat,40},
        {item::FireDrill,1},{item::StoneKnife,1},{item::StoneAxe,1},{item::Axe,1},{item::Saw,1},{item::Hammer,1},
        {item::Pick,1},{item::Knife,1},{item::Hoe,1},{item::Rake,1},{item::Chisel,1},{item::Bow,1},{item::Arrow,80}
    };
    std::vector<Stack> delta;
    for (const Stack& target : targets)
        if (auto need = target.count - count_of(pack,target.item); need > 0)
            delta.push_back({target.item,need});
    return delta;
}

std::vector<Stack> restock_delta(const Stock& pack) {
    // Append only: this list and its order are part of the Refill change with count 2.
    const Stack targets[] = {
        {item::Torch,10},{item::Block,4},{item::Fertiliser,40},
        {item::RedCloth,10},{item::OchreCloth,10},{item::CharcoalCloth,10},{item::BarkCloth,10},{item::GreenCloth,10}
    };
    std::vector<Stack> delta;
    for (const Stack& target : targets)
        if (auto need = target.count - count_of(pack,target.item); need > 0)
            delta.push_back({target.item,need});
    return delta;
}

int FieldState::released_nails(const std::vector<uint32_t>& gone) const {
    int count=0;
    for (const auto& [key,pair]:nails)
        if (std::find(gone.begin(),gone.end(),uint32_t(key))!=gone.end() ||
            std::find(gone.begin(),gone.end(),uint32_t(key>>32))!=gone.end()) count+=pair.used();
    for (const auto& [key,driven]:spikes)
        if (std::find(gone.begin(),gone.end(),uint32_t(key))!=gone.end() ||
            std::find(gone.begin(),gone.end(),uint32_t(key>>32))!=gone.end()) count+=int(driven.size());
    return count;
}

bool check_change(const FieldRules& r, const NodeLookup& nodes, const FieldState& s, const Change& c, std::string& err) {
    auto bad = [&](const char* why) { err = std::string(do_name(c.what)) + (*do_name(c.what) ? ": " : "") + why; return false; };
    const int may = allowed(c.what);
    if (may < 0) return bad("not a kind of change that is saved");
    const unsigned used = (c.pack.empty() ? 0u : kPack) | (c.picked.empty() ? 0u : kPicked) | (c.piles.empty() ? 0u : kPiles) |
                          (c.logs.empty() ? 0u : kLogs) | (c.logs_gone.empty() ? 0u : kLogsGone) | (c.members.empty() ? 0u : kMembers) |
                          (c.members_gone.empty() ? 0u : kMembersGone) | (c.fires_gone.empty() ? 0u : kFiresGone);
    if (used & ~(unsigned)may) return bad("it changes something it has no business with");
    if ((c.what<Do::Found || c.what>Do::PackCamp) && c.site!=SitePlan{}) return bad("unexpected camp");
    if (c.what!=Do::Plant && c.plant_at!=Spot{}) return bad("unexpected planting");
    if (c.what != Do::Strike && c.mark != Mark{}) return bad("unexpected stroke");
    if (c.what != Do::Lash && c.what != Do::Unlash && c.lashing != Lashing{}) return bad("unexpected lashing");
    Ground kind;
    if (!on_ground_kind(c.what, kind) && (c.ground_at != Spot{} || !c.ground.empty())) return bad("unexpected groundwork");
    if (c.what != Do::Flush && c.stump) return bad("unexpected stump");
    if (c.what != Do::Kill && c.what != Do::Tame && (c.species != AnimalKind::Deer || (c.what!=Do::Stay && c.what!=Do::LostWolf && c.what!=Do::Hitch && c.fallen != Spot{}))) return bad("unexpected carcass");
    if (c.what != Do::Hitch && c.knot != HitchKnot{}) return bad("unexpected knot");
    if (!fixing(c.what) && c.fixture != Fixture{}) return bad("unexpected fixture");
    if ((c.what==Do::Decant)!=(c.receiver!=0)) return bad("invalid receiving bucket");
    if (c.what==Do::MoistureCycle) {
        if (c.moisture.empty() || c.moisture.size()>1024) return bad("invalid moisture footprint");
        std::optional<WaterCell> last;
        auto size=s.surface_water.size();
        for (const auto& d:c.moisture) {
            const WaterCell k{d.x,d.z};
            if ((last && k<=*last) || std::hypot(double(d.x),double(d.z))>4*kTravel+2)
                return bad("invalid moisture cell");
            const auto m=s.moisture.contains(k)?s.moisture.at(k):Moisture{};
            auto valid=[](int old,int change){return int64_t(old)+change>=0 && int64_t(old)+change<=62500;};
            if (!valid(m.soil,d.soil) || !valid(m.vapour,d.vapour) || !valid(m.cloud,d.cloud))
                return bad("moisture out of range");
            const int old=s.surface_water.contains(k)?s.surface_water.at(k):0;
            const auto after=old-d.from_surface();
            if (after<0 || after>62500) return bad("moisture exceeds surface stock");
            if (!old && after) ++size;
            if (old && !after) --size;
            last=k;
        }
        if (size>8192) return bad("too many wet cells");
    } else if (!c.moisture.empty()) return bad("unexpected moisture");
    if (c.what>=Do::DipSource && c.what<=Do::SourceFlow) {
        const bool flow=c.what==Do::SourceFlow;
        if (c.source_water.empty() || c.source_water.size()>(flow?1024:9)) return bad("invalid source footprint");
        int64_t change=0;
        std::optional<WaterCell> last;
        for (const auto& d:c.source_water) {
            const WaterCell key{d.x,d.z};
            if ((last && key<=*last) || std::hypot(double(d.x),double(d.z))>4*kTravel+2 ||
                d.before<0 || d.after<0 || d.before>kMaxSourceMl || d.after>kMaxSourceMl ||
                (flow ? d.after==d.before : c.what==Do::ReturnSource ? d.after<=d.before : d.after>=d.before))
                return bad("invalid source transfer");
            auto it=s.sources.find(key);
            if (it==s.sources.end() ? (!d.before && !(flow && !s.earth.empty())) : it->second.ml!=d.before) return bad("stale source balance");
            change+=d.after-d.before;
            last=key;
        }
        int64_t expected=flow?0:c.what==Do::ReturnSource?250:-250;
        if (c.what==Do::FillSource) {
            if (c.pack.size()!=1 || c.pack[0].item!=item::RawWater || c.pack[0].count<=0) return bad("invalid draw");
            expected=-250LL*c.pack[0].count;
        }
        if (change!=expected) return bad("unbalanced source");
    } else if (!c.source_water.empty()) return bad("unexpected source transfer");
    if (c.what>=Do::DepositWater && c.what<=Do::Infiltrate) {
        if (c.water.empty() || c.water.size()>4096) return bad("invalid water patch");
        int64_t total=0;
        size_t cells=s.surface_water.size();
        std::optional<WaterCell> last;
        for (auto d:c.water) {
            WaterCell key{d.x,d.z};
            if (!d.ml || (last && key<=*last) || std::hypot(double(d.x),double(d.z))>4*kTravel+2)
                return bad("invalid water cell");
            auto it=s.surface_water.find(key);
            const int64_t after=(it==s.surface_water.end()?0:it->second)+int64_t(d.ml);
            if (after<0 || after>62500) return bad("water depth out of bounds");
            if (it==s.surface_water.end()) ++cells;
            if (!after) --cells;
            if ((c.what==Do::Infiltrate || c.what==Do::DrinkPool || c.what==Do::FillPool || c.what==Do::RecoverWater) && d.ml>=0)
                return bad("water must come out of the pool");
            total+=d.ml;
            last=key;
        }
        int64_t expected=0;
        if (c.what==Do::DepositWater) expected=250;
        if (c.what==Do::RecoverWater || c.what==Do::DrinkPool) expected=-250;
        if (c.what==Do::FillPool) {
            if (c.pack.size()!=1 || c.pack[0].item!=item::RawWater || c.pack[0].count<=0) return bad("invalid vessel fill");
            expected=-250LL*c.pack[0].count;
        }
        if (c.what==Do::Infiltrate) expected=total;
        if (cells>8192 || total!=expected) return bad("unbalanced water");
    } else if (!c.water.empty()) return bad("unexpected water patch");
    if (!bucket_change(c) && c.bucket!=WaterBucket{}) return bad("unexpected bucket");
    if (!burning(c.what) && c.blaze != Blaze{}) return bad("unexpected fire");
    if (c.what != Do::Nail && c.spike != Spike{}) return bad("unexpected nail");
    if (c.what != Do::Swing && (c.swung[0] != Spot{} || c.swung[1] != Spot{})) return bad("unexpected turn");
    if (c.what != Do::Discover && !c.settlement.empty()) return bad("unexpected settlement");
    if (c.what != Do::Loose && c.what != Do::Lodge && c.shaft != Shaft{}) return bad("unexpected arrow");
    if (c.what != Do::Kill && c.what != Do::Dress && c.what != Do::Scavenge &&
        c.what != Do::Harvest && c.what != Do::Browse && c.what != Do::Befriend && c.what!=Do::Secure && c.what!=Do::Drive && c.what!=Do::PullNail && c.what<Do::TameHorse && c.resource) return bad("unexpected resource");
    // Timber is cut through by order, or breaks at a begun cut by itself.
    if (c.what == Do::Sever ? c.request && c.request <= s.last_request : unordered(c.what) ? c.request != 0 : c.request <= s.last_request) return bad("the request number was used before");
    if (c.tick < s.tick || c.body.tick != c.tick || c.body.elapsed < s.body.elapsed) return bad("time runs backwards");
    if (c.warmth < 0 || c.warmth > kFullWarmth || c.wood_waste < 0 || c.wood_in < 0) return bad("an amount is outside its bounds");
    if (c.wood_in && c.what != Do::Adopt && c.what != Do::SupplyTimber) return bad("wood appears from nowhere");
    const int64_t elapsed = c.tick - s.tick;

    uint32_t next_id = s.next_id;
    auto fresh = [&](uint32_t id) { return id == next_id && ++next_id; };
    std::map<ItemId, int64_t> net, expect;  // of everything in the pack and in piles
    Stock pack = s.pack;
    if (!add_to(pack, c.pack)) return bad("the pack does not hold that");
    bool gained = c.what == Do::PackLog;
    for (const Stack& d : c.pack) net[d.item] += d.count, gained |= d.count > 0;

    // Fires burn between changes, so each one carries them all. Fuel may only fall, unless it was fed.
    int built = 0, fed = 0, lit = 0, put_on = 0, taken = 0;
    bool from_embers = false, could_be_done = false, could_be_raw = false;
    bool feed_after_burn = false;
    size_t known = 0;
    std::vector<uint32_t> fire_ids = c.fires_gone;
    for (const Fire& f : c.fires) {
        fire_ids.push_back(f.id);
        if (f.heat < 0 || f.heat > 1000 || f.wet < 0 || f.wet > 1'000'000 || f.embers < 0 || f.embers > r.fire.ember_ticks || f.fuel_mg < 0 ||
            f.fuel_mg > r.fire.max_fuel_g * 1000LL || (f.lit && !f.fuel_mg))
            return bad("a fire is outside its bounds");
        auto it = s.fires.find(f.id);
        if (it == s.fires.end()) {
            Fire blank;
            blank.id = f.id, blank.at = f.at, blank.stones = r.fire.ring_stones;
            blank.fuel_mg = (int64_t)r.fire.kindling * fuel_g(item::Stick) * 1000;
            if (c.what != Do::BuildFire || !fresh(f.id) || !(f == blank)) return bad("a fire appears from nowhere");
            ++built;
            continue;
        }
        ++known;
        const Fire& o = it->second;
        if (!(f.at == o.at) || f.stones != o.stones) return bad("a fire ring was moved");
        const int64_t added = c.what == Do::FeedFire ? (int64_t)c.count * fuel_g(c.item) * 1000 : 0;
        if (f.fuel_mg > o.fuel_mg) {
            if (f.fuel_mg > o.fuel_mg + added) return bad("fuel appears from nowhere");
            ++fed;
        } else if (o.lit && added > 0 && f.fuel_mg >= added) {
            // Replay sees the last journalled fire. It may have burnt more than
            // the player just added. Consumption slows as the fuel runs down.
            const auto burnt = o.fuel_mg - (f.fuel_mg - added);
            const auto rate = burn_mg_per_tick(o, r.fire);
            if ((burnt + rate - 1) / rate <= elapsed) feed_after_burn = true;
        }
        if (f.lit && !o.lit) {
            if (c.what != Do::Light && !(c.what == Do::FeedFire && o.embers > 0)) return bad("a fire lit itself");
            ++lit;
            from_embers = o.embers > 0;
        }
        for (int i = 0; i < kCookPlaces; ++i) {
            const CookPlace &was = o.cooking[(size_t)i], &now = f.cooking[(size_t)i];
            if (was.recipe == now.recipe) {
                if (now.done < was.done || now.done - was.done > elapsed) return bad("food cooked too quickly");
            } else if (!was.recipe && c.what == Do::Cook && now.recipe == c.recipe && now.done == 0) {
                ++put_on;
            } else if (!now.recipe && c.what == Do::TakeFood && was.recipe == c.recipe && now.done == 0) {
                ++taken;
                const Recipe* recipe = find_recipe(c.recipe);
                could_be_done = recipe && was.done + elapsed >= recipe->ticks;
                could_be_raw = recipe && was.done < recipe->ticks;
            } else {
                return bad("food appears or disappears");
            }
        }
    }
    if (!unique_ids(fire_ids) || known + c.fires_gone.size() != s.fires.size()) return bad("a fire is missing from the record");
    for (uint32_t id : c.fires_gone) {
        auto it = s.fires.find(id);
        if (it == s.fires.end()) return bad("no such fire");
        for (const CookPlace& p : it->second.cooking)
            if (p.recipe) return bad("there is food on it");
        expect[item::Stone] += it->second.stones;
    }

    // Wood: every piece keeps its identity and size, or is cut into new ones with the loss written down.
    std::vector<uint32_t> ids = c.logs_gone;
    int64_t before = 0, after = 0, split = 0;
    const Log* source = nullptr;  // the piece that was cut up
    for (uint32_t id : c.logs_gone) {
        auto it = s.logs.find(id);
        if (it == s.logs.end()) return bad("no such piece of wood");
        if (it->second.where == Where::Slung) return bad("it hangs on a rope");
        source = &it->second;
        before += source->timber.volume_cm3 + source->branches_cm3;
    }
    for (uint32_t id : c.members_gone) {
        auto it = s.members.find(id);
        if (it == s.members.end()) return bad("no such member");
        before += it->second.timber.volume_cm3;
        if (c.what == Do::BurnOut) continue;  // its lashings burn with it
        expect[item::Cord] += it->second.cord;
        auto loose = std::find_if(c.logs.begin(), c.logs.end(), [&](const Log& l) { return l.id == id; });
        if (c.what != Do::Sever) if (loose == c.logs.end() || !(loose->timber == it->second.timber) || loose->branches_cm3 || loose->where != Where::Ground)
            return bad("a member did not come down whole");
    }
    int altered = 0, created = 0, on_shoulder = 0;
    Load timber = timber_load(s, r);
    for (const auto& [id, l] : s.logs) on_shoulder += l.where == Where::Shoulder;
    auto weigh = [&](const Log& l, int sign) {
        if (l.where == Where::Pack) timber.mass_g += sign * timber_g(l.timber, r), timber.bulk_cm3 += sign * l.timber.volume_cm3;
        on_shoulder += l.where == Where::Shoulder ? sign : 0;
    };
    if (source) weigh(*source, -1);
    std::set<Uuid> minted;
    for (const Log& l : c.logs) {
        ids.push_back(l.id);
        after += l.timber.volume_cm3 + l.branches_cm3;
        weigh(l, 1);
        if (l.branches_cm3 < 0 || l.crown_mm < 0 || l.where < Where::Ground || l.where > Where::Slung ||
            (l.where == Where::Hung ? !l.holder || l.held_mm <= 0
             : l.where == Where::Slung ? c.what != Do::Belay || !c.fixture.id || l.holder != c.fixture.id || l.held_mm
                                       : l.holder || l.held_mm))
            return bad("a piece of wood is in an impossible place");
        if (auto it = s.logs.find(l.id); it != s.logs.end()) {
            const Log& o = it->second;
            ++altered;
            before += o.timber.volume_cm3 + o.branches_cm3;
            weigh(o, -1);
            Log bare = o;
            bare.branches_cm3 = 0, bare.crown_mm = 0;
            if (!same_place(c.what == Do::Limb ? bare : o, l)) return bad("a piece of wood changed on its own");
            const bool moves = c.what == Do::PackLog    ? o.where == Where::Ground && l.where == Where::Pack && !l.branches_cm3 && l.timber.length_mm <= r.pack.max_length_mm && (!r.freight || l.timber.shape==Shape::QuarterRound)
                               : c.what == Do::Shoulder ? o.where == Where::Ground && l.where == Where::Shoulder && !l.branches_cm3
                               : c.what == Do::PutDown  ? (o.where == Where::Shoulder || o.where == Where::Pack) && l.where == Where::Ground
                               : c.what == Do::Pull || c.what == Do::Freed ? o.where == Where::Hung && (l.where == Where::Hung || l.where == Where::Ground)
                               : c.what == Do::Belay ? o.where == Where::Ground && l.where == Where::Slung
                               : c.what == Do::Unbelay || c.what == Do::Unfix ? o.where == Where::Slung && l.where == Where::Ground
                                                        : (c.what == Do::Moved || c.what == Do::Limb) && o.where == Where::Ground && l.where == Where::Ground;
            if (!moves) return bad("a piece of wood cannot go there");
        } else if (std::find(c.members_gone.begin(), c.members_gone.end(), l.id) == c.members_gone.end()) {
            ++created;
            if (!fresh(l.id) || !(c.what == Do::Adopt || c.what == Do::SupplyTimber || c.what == Do::Saw || c.what == Do::Halve || c.what == Do::Mill)) return bad("a piece of wood appears from nowhere");
            if (!check_timber(l.timber, err)) return bad(err.c_str());
            if (source && (l.timber.tree != source->timber.tree || l.timber.species != source->timber.species || l.timber.length_mm > source->timber.length_mm))
                return bad("a piece does not come from that log");
            if (l.where != Where::Ground && l.where != Where::Hung) return bad("a piece of wood cannot start there");
            minted.insert(l.timber.id);
        }
    }
    if (minted.size() != (size_t)created) return bad("two pieces share an identity");
    if (!minted.empty()) {
        for (const auto& [id, l] : s.logs)
            if (minted.count(l.timber.id)) return bad("that identity is in use");
        for (const auto& [id, m] : s.members)
            if (minted.count(m.timber.id)) return bad("that identity is in use");
    }
    if (c.what == Do::Sever) {
        if (c.members_gone.size() != 1 || c.members.size() != 2 || !s.members.contains(c.members_gone[0])) return bad("one piece becomes two");
        const Member &was = s.members.at(c.members_gone[0]), &low = c.members[0], &high = c.members[1];
        const Timber &t = was.timber, &x = low.timber, &y = high.timber;
        for (const Member* m : {&low, &high}) {
            if (!fresh(m->id) || m->cord < 0 || !m->cuts.empty() || !check_timber(m->timber, err)) return bad("a half is not a usable piece");
            if (m->timber.tree != t.tree || m->timber.species != t.species || m->timber.shape != t.shape || m->timber.length_mm < r.min_cut_mm) return bad("a half does not come from that piece");
            for (const auto& [id, l] : s.logs) if (l.timber.id == m->timber.id) return bad("that identity is in use");
            for (const auto& [id, o] : s.members) if (o.timber.id == m->timber.id) return bad("that identity is in use");
            after += m->timber.volume_cm3;
            expect[item::Cord] -= m->cord;
        }
        const DVec3 a = metres(was.a), b = metres(was.b);
        const double len = std::max(1, t.length_mm);
        if (x.id == y.id || c.count < 1 || c.count > 100 || x.length_mm + c.count + y.length_mm != t.length_mm || low.cord + high.cord != was.cord ||
            low.a != was.a || high.b != was.b || length(metres(low.b) - lerp3(a, b, x.length_mm / len)) > .004 ||
            length(metres(high.a) - lerp3(a, b, (x.length_mm + c.count) / len)) > .004)
            return bad("the halves do not lie where the piece was");
    }
    if (c.what != Do::Sever) for (const Member& m : c.members) {
        auto it = s.logs.find(m.id);
        if (it == s.logs.end() || std::find(c.logs_gone.begin(), c.logs_gone.end(), m.id) == c.logs_gone.end() || !(it->second.timber == m.timber) ||
            it->second.branches_cm3 || it->second.where == Where::Hung || m.cord < 0)
            return bad("a member must come from a loose, limbed piece");
        after += m.timber.volume_cm3;
        expect[item::Cord] -= m.cord;
    }
    if (!unique_ids(ids) || !unique_ids(c.members_gone)) return bad("a piece is listed twice");
    for (const auto& [id, l] : s.lashings)
        for (uint32_t piece : {l.a, l.b}) {
            if (c.what==Do::Saw && c.logs_gone.size()==1 && piece==c.logs_gone.front() && c.logs.size()==2) {
                const auto& low=c.logs.front();
                const auto& high=c.logs.back();
                const int64_t cut=low.timber.length_mm, at=l.a==piece?l.at_a:l.at_b;
                if (low.where!=Where::Ground || high.where!=Where::Ground ||
                    cut+r.saw_kerf_mm+high.timber.length_mm!=s.logs.at(piece).timber.length_mm ||
                    (at>=cut-100 && at<=cut+r.saw_kerf_mm+100)) return bad("cut crosses a lashing");
                continue;
            }
            auto moved = std::find_if(c.logs.begin(), c.logs.end(), [&](const Log& x) { return x.id == piece; });
            if (std::find(c.logs_gone.begin(), c.logs_gone.end(), piece) != c.logs_gone.end() ||
                (moved != c.logs.end() && moved->where != Where::Ground && !(c.what == Do::Belay && moved->where == Where::Slung)))
                return bad("it is still lashed to another piece");
        }

    std::vector<uint32_t> pile_ids;
    for (const Pile& p : c.piles) {
        pile_ids.push_back(p.id);
        for (const auto& [i, n] : p.stock)
            if (const ItemDef* d = find_item(i); !d || d->liquid || n < 1 || n > 1'000'000) return bad("a pile holds something impossible");
        auto it = s.piles.find(p.id);
        if (it == s.piles.end() ? p.stock.empty() || !fresh(p.id) : !(p.at == it->second.at)) return bad("a pile appears or moves");
        for (const auto& [i, n] : p.stock) net[i] += n;
        if (it != s.piles.end())
            for (const auto& [i, n] : it->second.stock) net[i] -= n;
    }
    if (!unique_ids(pile_ids)) return bad("a pile is listed twice");

    // What this kind of change may do to the totals.
    auto got = [&](ItemId i) { auto it = net.find(i); return it == net.end() ? 0 : it->second; };
    const Recipe* recipe = c.recipe ? find_recipe(c.recipe) : nullptr;
    switch (c.what) {
        case Do::Excavate: case Do::DepositEarth: {
            const bool dig=c.what==Do::Excavate;
            if ((c.count<1 || c.count>4) || (dig?s.spoil!=0:s.spoil!=c.count) ||
                c.item!=(c.count==2?item::Pick:item::Shovel) || !count_of(s.pack,c.item) ||
                std::hypot(double(c.earth_x),double(c.earth_z))>4*kTravel) return bad("invalid spoil");
            auto it=s.earth.find({c.earth_x,c.earth_z});
            if (it==s.earth.end() && s.earth.size()>=4096) return bad("earth budget");
            if (it!=s.earth.end()) {
                const auto& col=it->second;
                if (dig && !col.fill.empty() && col.fill.back()!=c.count) return bad("wrong layer");
                if (dig?col.steps()<=-8:col.steps()>=6) return bad("earth limit");
            }
            if (dig) {
                auto load=spoil_load(c.count);
                timber.mass_g+=load.mass_g;
                timber.bulk_cm3+=load.bulk_cm3;
                if (fits(pack,r.pack,timber,&s.granted)!=Fit::Yes) return bad("spoil too heavy");
            }
            break;
        }
        case Do::Discover:
            if (!valid_settlement(s,c.settlement)) return bad("invalid settlement");
            break;
        case Do::Stay: case Do::Follow: case Do::LostWolf:
            if (!s.companions.contains(c.resource) || flat_length(metres(c.fallen))>kTravel ||
                (c.what==Do::LostWolf ? s.horses.contains(c.resource) || s.dead.size()>=8192 :
                 s.waiting.contains(c.resource)!=(c.what==Do::Follow))) return bad("invalid companion order");
            break;
        case Do::Hitch: {
            const auto& k=c.knot;
            const auto piece=[&](const Timber& t) { return k.along_mm>=0 && k.along_mm<=t.length_mm; };
            const bool held=k.on==HitchOn::Tree?k.id && k.along_mm>=0 && k.along_mm<=4000:
                k.on==HitchOn::Member?s.members.contains(uint32_t(k.id)) && piece(s.members.at(uint32_t(k.id)).timber):
                k.on==HitchOn::Log && s.logs.contains(uint32_t(k.id)) && s.logs.at(uint32_t(k.id)).where==Where::Ground &&
                    piece(s.logs.at(uint32_t(k.id)).timber);
            if (!s.horses.contains(c.resource) || s.waiting.contains(c.resource) || !held || k.id>>32&&k.on!=HitchOn::Tree ||
                length(metres(k.at)-metres(c.fallen))>kLeadLength) return bad("invalid hitch");
            break;
        }
        case Do::Ignite:
        case Do::Douse:
        case Do::BurnOut: {
            const Blaze& b = c.blaze;
            if (c.item || c.count || c.recipe || !c.logs.empty()) return bad("unexpected detail");
            if (c.what == Do::Ignite) {
                if (!fresh(b.id) || b.lit != c.tick || b.life <= 0 || b.life > 216000 || s.blazes.size() >= kMaxBlazes || !burnable(s, b))
                    return bad("that cannot catch fire");
                if (b.on != BurnOn::Ground)
                    for (const auto& [id, o] : s.blazes)
                        if (o.on == b.on && o.what == b.what) return bad("it is on fire already");
                if (!c.logs_gone.empty() || !c.members_gone.empty() || c.wood_waste) return bad("nothing burns at once");
                break;
            }
            const auto it = s.blazes.find(b.id);
            if (it == s.blazes.end() || !(it->second == b)) return bad("no such fire");
            const std::vector<uint32_t> one{uint32_t(b.what)}, none;
            const bool log = c.what == Do::BurnOut && b.on == BurnOn::Log, member = c.what == Do::BurnOut && b.on == BurnOn::Member;
            if (c.logs_gone != (log ? one : none) || c.members_gone != (member ? one : none)) return bad("something else burned");
            if (c.what == Do::BurnOut && b.on == BurnOn::Camp && (b.what == kLandingCabin || !s.camps.contains(uint32_t(b.what))))
                return bad("no such camp");
            if (c.what == Do::BurnOut && b.lit + b.life > c.tick) return bad("it is still burning");
            break;
        }
        case Do::Mount:
        case Do::Unmount:
        case Do::Belay:
        case Do::Unbelay:
        case Do::Unfix: {
            const Fixture& f = c.fixture;
            if (c.item || c.count || c.recipe) return bad("unexpected detail");
            if (c.what == Do::Mount) {
                if (!mountable(f.item) || !fresh(f.id) || f.line || f.knot_mm || f.line_mm || (f.lit && f.item != item::Torch) ||
                    s.fixtures.size() >= kMaxFixtures || !fixture_host(s, f.on)) return bad("that cannot be fixed there");
                expect[f.item] = -1;
                break;
            }
            const auto it = s.fixtures.find(f.id);
            if (it == s.fixtures.end()) return bad("no such fixture");
            const Fixture& was = it->second;
            Fixture bare = f, bare_was = was;
            bare.line = 0, bare.knot_mm = 0, bare.line_mm = 0;
            bare_was.line = 0, bare_was.knot_mm = 0, bare_was.line_mm = 0;
            const bool as_recorded = c.what == Do::Belay     ? was.item == item::Block && !was.line && bare == was
                                     : c.what == Do::Unbelay ? was.line && f == bare_was
                                                             : f == was && !(c.what == Do::Unmount && f.line);
            if (!as_recorded) return bad("the fixture is not as recorded");
            // Every piece on its rope comes and goes together, and nothing else does.
            std::vector<uint32_t> load, listed;
            if (c.what == Do::Belay) {
                const auto lead = s.logs.find(f.line);
                if (lead == s.logs.end() || f.knot_mm < 0 || f.knot_mm > lead->second.timber.length_mm || f.line_mm < 100 || f.line_mm > 10000)
                    return bad("the rope is not tied to the load");
                load = lashed_load(s, f.line);
                int64_t grams = 0;
                for (uint32_t id : load) {
                    grams += log_g(s.logs.at(id), r);
                    if (f.on.on == HitchOn::Log && f.on.id == id) return bad("a block cannot lift what it is fixed to");
                }
                if (grams > int64_t(kHoistLimitKg * 1000)) return bad("too heavy for one block");
                expect[item::Rope] = -1;
            } else {
                for (const auto& [id, l] : s.logs)
                    if (l.where == Where::Slung && l.holder == f.id) load.push_back(id);
                if (c.what == Do::Unbelay || (was.line && c.what == Do::Unfix)) expect[item::Rope] = 1;
                if (c.what != Do::Unbelay) expect[f.item] += 1;
            }
            for (const Log& l : c.logs) listed.push_back(l.id);
            std::sort(load.begin(), load.end());
            std::sort(listed.begin(), listed.end());
            if (load != listed) return bad("part of the load is left behind");
            break;
        }
        case Do::Loose: {
            const BowDef* bow=find_bow(c.item);
            if (!bow || !count_of(s.pack,c.item) || c.count<1 || c.count>1000 || c.shaft.id || c.shaft.lost ||
                std::find(bow->arrows.begin(),bow->arrows.end(),c.shaft.item)==bow->arrows.end()) return bad("no such shot");
            expect[c.shaft.item]=-1;
            const auto worn=s.wear.find(c.item);
            if ((worn==s.wear.end()?0:worn->second)+c.count>=bow->life*1000LL) expect[c.item]-=1;  // that was its last
            break;
        }
        case Do::Lodge: {
            const Shaft& k=c.shaft;
            const auto known_one=s.shafts.find(k.id);
            const auto up=s.aloft.find(k.item);
            const int64_t norm=int64_t(k.dx)*k.dx+int64_t(k.dy)*k.dy+int64_t(k.dz)*k.dz;
            if (!find_arrow(k.item)) return bad("not an arrow");
            if (k.id && known_one!=s.shafts.end()) {  // what held it is gone, so it fell
                if (known_one->second.item!=k.item) return bad("another arrow");
            } else if (up==s.aloft.end() || up->second<1 || s.shafts.size()>=2048) return bad("nothing was shot");
            if (k.lost) {
                if (k.lost!=1 || k.at!=Spot{} || k.dx || k.dy || k.dz || (k.id && known_one==s.shafts.end())) return bad("invalid loss");
                break;
            }
            if ((known_one==s.shafts.end() && !fresh(k.id)) || norm<980000 || norm>1020000 || flat_length(metres(k.at))>kTravel) return bad("an arrow out of place");
            break;
        }
        case Do::Refill: { // Counts 0 and 2 are frozen. Count 3 also issues the shovel.
            auto expected=c.count ? restock_delta(s.pack) : refill_delta(s.pack,r.pack);
            if (c.count==3 && !count_of(s.pack,item::Shovel)) expected.push_back({item::Shovel,1});
            if (c.pack.empty() || (c.count != 0 && c.count != 2 && c.count != 3) || c.pack != expected ||
                c.item || c.recipe || c.resource || c.wood_waste)
                return bad("invalid pack refill");
            for (const Stack& d : c.pack) expect[d.item] = d.count;
            break;
        }
        case Do::Gather: {
            const auto it=s.shafts.find(uint32_t(c.resource));
            if (c.resource>>32 || it==s.shafts.end()) return bad("no such arrow");
            expect[it->second.item]=1;
            break;
        }
        case Do::TameHorse:
        case Do::Befriend:
            if (!c.resource || s.dead.contains(c.resource) || s.companions.contains(c.resource) ||
                s.companions.size()>=2) return bad("invalid companion");
            expect[c.what==Do::TameHorse?item::Root:item::Meat]=-1;
            break;
        case Do::Tame:
            if (!play::known(c.species) || !tameable(species(c.species)) || c.species==AnimalKind::Horse || c.fallen!=Spot{} ||
                !c.resource || s.dead.contains(c.resource) || s.companions.contains(c.resource) || s.companions.size()>=2)
                return bad("invalid companion");
            expect[item::Meat]=-1;
            break;
        case Do::Kill:
            if (s.companions.contains(c.resource)) return bad("companion");
            if (!c.resource || !play::known(c.species) || species(c.species).nature==Nature::Horse || s.dead.contains(c.resource) ||
                s.dead.size() >= 8192 || flat_length(metres(c.fallen)) > kTravel) return bad("invalid or duplicate kill");
            break;
        case Do::Scavenge:
        case Do::Dress: {
            auto it=s.dead.find(c.resource);
            if (it==s.dead.end() || it->second.taken) return bad("no meat remains");
            if (c.what==Do::Dress) {
                if (!count_of(s.pack,item::Knife) && !count_of(s.pack,item::StoneKnife)) return bad("missing knife");
                expect[item::Meat]=std::clamp<int64_t>(got(item::Meat),1,species(it->second.kind).meat);  // once it was always one
            }
            break;
        }
        case Do::Browse:
        case Do::Harvest:
            if (!s.crops.contains(c.resource)) return bad("empty plot");
            if (c.what==Do::Harvest) expect[item::Root]=1;
            break;
        case Do::Found:
        case Do::Supply:
        case Do::Raise:
        case Do::Door:
        case Do::Store:
        case Do::Retrieve:
        case Do::Quarry:
        case Do::PackCamp: {
            std::vector<Stack> delta;
            if (auto why=camp_delta(s,c,delta); !why.empty()) return bad(why.c_str());
            if (delta!=c.pack || c.wood_waste) return bad("incorrect camp transfer");
            for (auto d:delta) expect[d.item]+=d.count;
            if (c.what==Do::Supply) after+=source->timber.volume_cm3;
            if (c.what==Do::Store && c.item==item::Vessel && fits(pack,r.pack,timber)==Fit::NoVessel)
                return bad("empty the vessel first");
            break;
        }
        case Do::Plant:
            if (!count_of(s.pack,item::Hoe) || s.planted.size()>=kMaxSaplings) return bad("cannot plant here");
            for (const auto& sapling:s.planted)
                if (flat_length(metres(sapling.at)-metres(c.plant_at))<kTreeSpacing) return bad("trees too close");
            expect[item::Stick]=-1;
            break;
        case Do::Till:
        case Do::Weed:
        case Do::Tread: {
            if (c.what == Do::Till ? !count_of(s.pack, item::Hoe) : !count_of(s.pack, item::Rake) && (c.what == Do::Tread || !count_of(s.pack, item::Knife)))
                return bad("there is no tool for it");
            const GroundAt mid = ground_at(c.ground_at.x * .001, c.ground_at.z * .001);
            if (ground_centre(mid, c.ground_at.y * .001) != c.ground_at) return bad("it is not on the grid");
            if (c.ground.empty()) return bad("it changes nothing");
            size_t fresh_cells = 0;
            for (size_t i = 0; i < c.ground.size(); ++i) {
                const GroundMark& g = c.ground[i];
                if (std::abs(g.dx) > kStrokeCells || std::abs(g.dz) > kStrokeCells) return bad("it reaches too far");
                if (i && std::pair(c.ground[i - 1].dz, c.ground[i - 1].dx) >= std::pair(g.dz, g.dx)) return bad("its cells are out of order");
                const auto it = s.ground.find({mid.x + g.dx, mid.z + g.dz});
                fresh_cells += it == s.ground.end();
                if (!ground_follows(kind, it == s.ground.end() ? GroundCell{} : it->second, g.now)) return bad("the ground cannot become that");
            }
            if (s.ground.size() + fresh_cells > kMaxGround) return bad("too much ground is worked");
            break;
        }
        case Do::Flush:
            if (!c.stump || !count_of(s.pack, item::Chisel) || s.flushed.contains(c.stump)) return bad("there is no such stump");
            break;
        case Do::Strike: {
            const Mark& m = c.mark;
            auto it = s.logs.find(m.log);
            if (auto built = s.members.find(m.log); built != s.members.end()) {
                if ((m.cut != Do::Sever && m.cut != Do::Hew) || m.at <= 0 || m.at >= built->second.timber.length_mm) return bad("that is not a cut across built timber");
            } else {
                if (it == s.logs.end() || (it->second.where != Where::Ground && it->second.where != Where::Hung)) return bad("there is no such piece of wood");
                if (m.cut != Do::Limb && m.cut != Do::Saw && m.cut != Do::Halve && m.cut != Do::Split && m.cut != Do::Mill) return bad("that is not a cut");
                if (m.cut == Do::Saw ? m.at <= 0 || m.at >= it->second.timber.length_mm : std::abs((int64_t)m.at) > 100'000) return bad("the cut is not on that piece");
            }
            const Mark* was = mark_on(s, m.log, m.cut, m.at);
            if (m.done <= (was ? was->done : 0) || m.done >= 1000) return bad("a stroke must get further");
            if (!was && std::count_if(s.marks.begin(), s.marks.end(), [&](const Mark& x) { return x.log == m.log; }) >= (std::ptrdiff_t)kMaxMarks)
                return bad("too many cuts were begun on one piece");
            break;
        }
        case Do::Lash: {
            const Lashing& l = c.lashing;
            auto a = s.logs.find(l.a), b = s.logs.find(l.b);
            if (!fresh(l.id) || l.a == l.b || a == s.logs.end() || b == s.logs.end() || a->second.where != Where::Ground || b->second.where != Where::Ground ||
                a->second.branches_cm3 || b->second.branches_cm3)
                return bad("there are no two loose pieces");
            if (l.at_a < 0 || l.at_a > a->second.timber.length_mm || l.at_b < 0 || l.at_b > b->second.timber.length_mm || l.length_mm < 1 ||
                l.length_mm > 10'000 || l.cord < 1 || l.cord > 16)
                return bad("the rope is not on the pieces");
            if (s.lashings.size() >= kMaxLashings) return bad("too many lashings");
            if (auto load = lashed_load(s, l.a); std::find(load.begin(), load.end(), l.b) == load.end() && load.size() + lashed_load(s, l.b).size() > (size_t)r.lash_pieces)
                return bad("too many pieces in one load");
            expect[item::Cord] -= l.cord;
            break;
        }
        case Do::Unlash: {
            auto it = s.lashings.find(c.lashing.id);
            if (it == s.lashings.end() || !(it->second == c.lashing)) return bad("there is no such lashing");
            expect[item::Cord] += c.lashing.cord;
            break;
        }
        case Do::Fertilise: {
            if (!count_of(s.pack, item::Fertiliser)) return bad("there is no fertiliser");
            expect[item::Fertiliser] = -1;
            if (c.picked.empty()) {
                if (c.count < 0 || size_t(c.count) >= s.planted.size() || s.planted[size_t(c.count)].growth(c.tick) >= 1)
                    return bad("no sapling growing there");
                break;
            }
            Node n;
            const Picked& p = c.picked[0];
            if (c.picked.size() != 1 || !nodes(p.tile, p.kind, p.index, n) || p.taken || p.tick != c.tick) return bad("nothing grows there");
            const auto old = s.picked.find(n.key);
            if (!r.forage.of(n.kind).regrow_ticks) return bad("it does not grow");
            if (old == s.picked.end() || available(n, r.forage.of(n.kind), &old->second, c.tick) >= n.full) return bad("it has grown back already");
            break;
        }
        case Do::Graze:
        case Do::Pick: {
            Node n;
            const Picked& p = c.picked.empty() ? Picked{} : c.picked[0];
            if (c.picked.size() != 1 || !nodes(p.tile, p.kind, p.index, n)) return bad("nothing grows there");
            const NodeRule& rule = r.forage.of(n.kind);
            auto old = s.picked.find(n.key);
            const Picked* was = old == s.picked.end() ? nullptr : &old->second;
            const bool wild=c.what==Do::Graze;
            if (wild && rule.item!=item::Root && rule.item!=item::Berries) return bad("inedible forage");
            const int64_t units = wild ? 1 : got(rule.item);
            if (units < 1 || units > available(n, rule, was, c.tick) || !(after_pick(n, rule, was, c.tick, (int32_t)units) == p))
                return bad("that place does not hold so much");
            if (!wild) expect[rule.item] = units;
            break;
        }
        case Do::FillSource: case Do::FillPool:
        case Do::Fill:
            expect[item::RawWater] = got(item::RawWater);
            if (got(item::RawWater) < 1) return bad("nothing was filled");
            break;
        case Do::Use:
            if (std::none_of(r.food.begin(), r.food.end(), [&](const Consumable& f) { return f.item == c.item; })) return bad("that cannot be used");
            expect[c.item] = -1;
            break;
        case Do::MoistureCycle: case Do::SourceFlow: case Do::DrinkSource: case Do::DrinkPool: case Do::Infiltrate: case Do::Runoff:
            if (c.recipe || c.item || c.count) return bad("unexpected flow data");
            break;
        case Do::DipSource: case Do::ReturnSource:
        case Do::Decant: case Do::DepositWater: case Do::RecoverWater:
        case Do::LiftBucket: case Do::SetBucket: case Do::DipBucket: case Do::PourBucket: case Do::DragBucket: {
            auto it=s.buckets.find(c.bucket.id);
            if (it==s.buckets.end() || c.item || c.recipe || c.count) return bad("unknown bucket");
            auto next=it->second;
            if (c.what==Do::DragBucket) {
                if (next.held || c.bucket.held || c.bucket.units>next.units) return bad("bucket not dragged");
                next.at=c.bucket.at,next.units=c.bucket.units;
            } else if (c.what==Do::LiftBucket) {
                for (auto& [_,p]:s.buckets) if (p.held) return bad("hands full");
                next.held=1;
            } else if (!next.held) return bad("bucket not held");
            else if (c.what==Do::SetBucket) next.held=0,next.at=c.bucket.at;
            else if (c.what==Do::DipBucket || c.what==Do::RecoverWater || c.what==Do::DipSource) next.units+=1;
            else if (c.what==Do::Decant) {
                auto dest=s.buckets.find(c.receiver);
                if (dest==s.buckets.end() || dest->second.held || dest->second.units>=s.bucket_units(c.receiver))
                    return bad("invalid bucket transfer");
                --next.units;
            }
            else {
                if (c.blaze!=Blaze{}) {
                    auto fire=s.blazes.find(c.blaze.id);
                    if (fire==s.blazes.end() || fire->second!=c.blaze) return bad("missing blaze");
                    next.units-=douse_units(c.blaze.on);
                } else next.units-=1;
            }
            if (next!=c.bucket || next.units<0 || next.units>s.bucket_units(c.bucket.id) || flat_length(metres(next.at))>kTravel)
                return bad("invalid bucket change");
            break;
        }
        case Do::Craft:
            if (bucket_recipe(c.recipe) && (c.count!=1 || !fresh(c.bucket.id) || c.bucket.held || c.bucket.units ||
                flat_length(metres(c.bucket.at))>kTravel)) return bad("invalid crafted bucket");
            if (!recipe || recipe->station != Station::Hands || c.count < 1 || c.count > 1000) return bad("no such recipe");
            for (const Stack& d : recipe_delta(*recipe, c.count)) expect[d.item] += d.count;
            break;
        case Do::Collect:
            if (lent(r, c.item) < 1 || s.issued.count(c.item)) return bad("that tool was already taken");
            expect[c.item] = lent(r, c.item);
            break;
        case Do::ReturnTool:
            if (!s.issued.count(c.item) || lent(r, c.item) != 1) return bad("that rack slot was not issued");
            expect[c.item] = -1;
            break;
        case Do::BuildFire:
            if (built != 1) return bad("one ring at a time");
            expect[item::Stone] = -r.fire.ring_stones, expect[item::Stick] = -r.fire.kindling;
            break;
        case Do::FeedFire:
            if ((fed != 1 && !(fed == 0 && feed_after_burn)) || c.count < 1 || fuel_g(c.item) < 1) return bad("no fuel was added");
            expect[c.item] = -c.count;
            break;
        case Do::Light:
            if (lit != 1) return bad("nothing was lit");
            if (!from_embers || got(item::Tinder)) expect[item::Tinder] = -r.fire.tinder;
            break;
        case Do::Cook:
            if (put_on != 1 || !recipe || recipe->station != Station::Fire) return bad("nothing was put on");
            expect[recipe->in[0].item] = -1;
            break;
        case Do::TakeFood: {
            if (taken != 1 || !recipe) return bad("nothing was taken off");
            const ItemId raw = recipe->in[0].item, done = recipe->out[0].item;
            if (got(done) == 1 ? !could_be_done : !could_be_raw) return bad("the food is not in that state");
            expect[got(done) == 1 ? done : raw] = 1;
            break;
        }
        case Do::SupplyTimber: {
            const auto& cuts = testing_timber();
            if (c.logs.size()!=cuts.size() || altered || s.logs.size()+cuts.size()>size_t(r.max_logs) ||
                c.wood_in!=after || c.wood_waste || c.item || c.count || c.recipe || c.resource)
                return bad("invalid timber delivery");
            for (size_t i=0; i<cuts.size(); ++i) {
                const auto& l=c.logs[i];
                const auto& t=l.timber;
                const auto& q=cuts[i];
                if (l.where!=Where::Ground || l.branches_cm3 || l.crown_mm || t.shape!=Shape::Sawn ||
                    t.tree!=(0xAD4D000000000000ULL | s.next_id) || t.log!=c.logs.front().timber.log ||
                    t.species!=eco::Species::Oak || t.length_mm!=q.length_mm || t.a_mm!=q.width_mm ||
                    t.b_mm!=q.thickness_mm || t.volume_cm3!=q.volume_cm3 ||
                    flat_length(metres(l.a))>kTravel || flat_length(metres(l.b))>kTravel)
                    return bad("invalid delivered board");
            }
            break;
        }
        case Do::Adopt:
            if (created != 1 || altered || c.wood_in != after || !c.logs[0].timber.tree || c.logs[0].timber.shape != Shape::Round || s.trees.count(c.logs[0].timber.tree))
                return bad("that tree was already taken over");
            break;
        case Do::Limb: {
            const int64_t n = got(item::Stick);
            if (altered != 1 || n < 0 || n > r.sticks_per_stem) return bad("one stem at a time");
            expect[item::Stick] = n;
            split = n * r.stick_cm3;
            break;
        }
        case Do::Halve:
            if (c.logs_gone.size()!=1 || created!=2 || altered || source->branches_cm3 ||
                (source->timber.shape!=Shape::Round && source->timber.shape!=Shape::HalfRound) || source->where!=Where::Ground) return bad("only a clear round log splits");
            for (const auto& l:c.logs) if (l.timber.shape!=(source->timber.shape==Shape::Round?Shape::HalfRound:Shape::QuarterRound) || l.timber.length_mm!=source->timber.length_mm ||
                l.timber.a_mm!=source->timber.a_mm || l.timber.b_mm!=source->timber.b_mm || l.timber.log!=source->timber.log ||
                l.where!=Where::Ground || l.branches_cm3) return bad("invalid lengthwise split");
            break;
        case Do::Saw:
            if (c.logs_gone.size() != 1 || created != 2 || altered) return bad("a cut makes two pieces of one");
            break;
        case Do::Split: {
            const int64_t n = got(item::Firewood);
            if (c.logs_gone.size() != 1 || n < 1 || source->branches_cm3 || source->timber.length_mm > r.pack.max_length_mm) return bad("one short log at a time");
            expect[item::Firewood] = n;
            split = n * r.billet_cm3;
            break;
        }
        case Do::Mill:
            if (c.logs_gone.size() != 1 || created < 1 || altered || source->branches_cm3 ||
                std::any_of(c.logs.begin(), c.logs.end(), [](const Log& l) { return l.timber.shape != Shape::Sawn; }))
                return bad("one log is sawn at a time");
            break;
        case Do::PackLog:
        case Do::Shoulder:
        case Do::PutDown:
        case Do::Pull:
            if (altered != 1) return bad("one piece at a time");
            break;
        case Do::Nail:
        case Do::DrawNail:
        case Do::Torn: {
            const auto id=uint32_t(c.resource), support=uint32_t(c.resource>>32);
            if (!support || support==id || !s.members.contains(id) || !s.members.contains(support)) return bad("no such joint");
            const auto found=s.spikes.find(c.resource);
            const int driven=found==s.spikes.end()?0:int(found->second.size());
            const auto links=s.fastened.find(id);
            // Cord, a quick fix or an assisted joint already holds here. It is not counted nail by nail.
            if (!driven && links!=s.fastened.end() && (links->second.empty() || links->second.contains(support))) return bad("already fixed");
            if (c.temporary<0 || c.temporary>1) return bad("invalid brace");
            if (c.what==Do::Torn) {
                if (!driven) return bad("nothing to tear");
                expect[item::Nail]=driven;
                break;
            }
            if (c.item!=item::Nail || !count_of(s.pack,item::Hammer)) return bad("invalid fastening");
            if (c.what==Do::DrawNail) {
                if (c.count<0 || c.count>=driven) return bad("no nail to pull");
                expect[item::Nail]=1;
                break;
            }
            const Spike& k=c.spike;
            if (k.back<0 || k.back>1) return bad("invalid nail");
            const auto& t=s.members.at(head_piece(c.resource,k)).timber;
            const int64_t norm=int64_t(k.dx)*k.dx+int64_t(k.dy)*k.dy+int64_t(k.dz)*k.dz;
            if (c.count<0 || c.count>driven || c.count>=kNailsPerJoint || std::abs(k.x)>t.a_mm || std::abs(k.z)>t.a_mm ||
                k.y<0 || k.y>t.length_mm || norm<990000 || norm>1010000 || k.length<30 || k.length>kNailMost ||
                k.through<0 || k.through+kNailBite>kNailMost || k.thick<kNailBite || k.thick>2000 || k.depth<1 || k.depth>k.length)
                return bad("invalid nail");
            if (c.count==driven) {
                if (k.depth>kNailBlow) return bad("invalid nail stroke");
                expect[item::Nail]=-1;
            } else {
                Spike before=found->second[size_t(c.count)];
                if (k.depth<=before.depth || k.depth>before.depth+kNailBlow) return bad("invalid nail stroke");
                before.depth=k.depth;
                if (before!=k) return bad("that nail is somewhere else");
            }
            break;
        }
        case Do::Swing: {
            const auto id=uint32_t(c.resource);
            if (c.resource>UINT32_MAX || !s.members.contains(id) || c.twist<0 || c.twist>=360) return bad("no such piece");
            const double size=length(metres(c.swung[1])-metres(c.swung[0]));
            if (std::abs(size-s.members.at(id).timber.length_mm*.001)>.004) return bad("a piece changed its length");
            break;
        }
        case Do::Drive:
        case Do::PullNail:
        case Do::Secure: {
            if (s.spikes.contains(c.resource)) return bad("joint already started");
            // Legacy records have a zero upper word. A staged joint names the support there.
            const auto id=uint32_t(c.resource), support=uint32_t(c.resource>>32);
            const auto old=s.fastened.find(id);
            const bool additional=support && old!=s.fastened.end() && !old->second.empty() && !old->second.contains(support);
            const bool unseat=c.what==Do::PullNail && old!=s.fastened.end() && old->second.contains(support);
            if ((!additional && !unseat && !s.unsecured.contains(id)) || (support && (support==id || !s.members.contains(support))) ||
                !s.members.contains(id) || (c.item!=item::Nail && c.item!=item::Cord) ||
                (c.item==item::Nail && !count_of(s.pack,item::Hammer))) return bad("invalid fastening");
            const auto it=s.nails.find(c.resource);
            const NailPair pair=it==s.nails.end()?NailPair{}:it->second;
            if (c.what==Do::Secure) {
                if (pair.hits || c.count!=2) return bad("joint already started");
                expect[c.item]=-2;
            } else {
                if (!support || c.item!=item::Nail || (pair.hits==6)!=unseat) return bad("invalid nail target");
                if (c.what==Do::PullNail) {
                    if (!pair.hits || c.count!=(pair.used()-1)*3) return bad("no nail to pull");
                    expect[c.item]=1;
                } else {
                    if (c.count!=pair.hits+1 || c.nail_mm<0 || c.nail_mm>s.members.at(id).timber.length_mm ||
                        (pair.hits%3 && pair.at[pair.hits/3]!=c.nail_mm) ||
                        (pair.hits==3 && std::abs(pair.at[0]-c.nail_mm)<15)) return bad("invalid nail stroke");
                    if (!(pair.hits%3)) expect[c.item]=-1;
                }
            }
            break;
        }
        case Do::Position:
            if (c.twist<0 || c.twist>=360 || c.temporary<0 || c.temporary>1 ||
                (c.temporary && (!c.pack.empty() || c.item || c.count))) return bad("invalid timber position");
            [[fallthrough]];
        case Do::Place:
            if (c.members.size() != 1 || c.logs_gone.size() != 1) return bad("one piece at a time");
            if (c.item==item::Nail) {
                if (c.count<=0 || c.count%2 || c.members.front().cord || !count_of(s.pack,item::Hammer))
                    return bad("invalid nailed joint");
                expect[item::Nail]=-c.count;
            }
            break;
        case Do::Remove:
        case Do::Collapse:
            expect[item::Nail]+=s.released_nails(c.members_gone);
            if (c.members_gone.empty() || c.logs.size() != c.members_gone.size()) return bad("nothing came down");
            break;
        case Do::Dismantle:
            if (c.fires_gone.size() != 1) return bad("one ring at a time");
            break;
        default: break;
    }
    for (const auto& [i, n] : net)
        if (n != expect[i]) return bad("items do not balance");
    for (const auto& [i, n] : expect)
        if (n != got(i)) return bad("items do not balance");
    if (before + c.wood_in != after + split + c.wood_waste) return bad("wood does not balance");
    if (on_shoulder > 1) return bad("only one log fits on the shoulder");
    // A refill adds only exempt stock. The actual liquid total must still fit.
    if (c.what == Do::Refill) {
        if (fits(pack,r.pack,timber) == Fit::NoVessel) return bad("missing water vessels");
    } else if (gained && fits(pack, r.pack, timber, &s.granted) != Fit::Yes) return bad("the pack cannot hold that");
    return true;
}

// A built piece becomes two where it stood. Every joint, mark and knot stays at the spot where it was, on
// whichever half that now is. What no longer holds is found by the analysis afterwards, like anywhere else.
static void sever(FieldState& s, const Change& c) {
    const uint32_t id = c.members_gone[0];
    const Member was = s.members.at(id);
    const uint32_t low = c.members[0].id, high = c.members[1].id;
    const int32_t cut = c.members[0].timber.length_mm, from = cut + c.count, middle = cut + c.count / 2;
    const DVec3 a = metres(was.a), b = metres(was.b), axis = normalize(b - a);
    auto half = [&](int32_t mm) { return mm < middle ? low : high; };
    auto slide = [&](int32_t mm) { return mm < middle ? std::min(mm, cut) : std::max(0, mm - from); };
    auto crossing = [&](uint32_t other) {
        double u = 0, v = 0;
        if (auto it = s.members.find(other); it != s.members.end()) segment_gap(a, b, metres(it->second.a), metres(it->second.b), u, v);
        return int32_t(std::lround(u * was.timber.length_mm));
    };
    auto other_of = [&](uint64_t key) { return uint32_t(key) == id ? uint32_t(key >> 32) : uint32_t(key); };
    auto renamed = [&](uint64_t key, uint32_t h) { return uint32_t(key) == id ? (key >> 32 << 32) | h : uint64_t(h) << 32 | uint32_t(key); };
    auto mine = [&](uint64_t key) { return uint32_t(key) == id || uint32_t(key >> 32) == id; };
    std::map<uint64_t, std::set<uint32_t>> holds;  // by the old joint, the halves that its nails hold

    Spikes spikes;
    for (auto& [key, driven] : s.spikes) {
        if (!mine(key)) continue;
        auto& held = holds[key];
        for (Spike k : driven) {
            int32_t mm = k.y;
            if (head_piece(key, k) != id) {
                const uint32_t o = other_of(key);
                mm = crossing(o);
                if (auto it = s.members.find(o); it != s.members.end()) {
                    const auto turn = s.twists.find(o);
                    const Solid solid = solid_of(it->second.timber, metres(it->second.a), metres(it->second.b), turn == s.twists.end() ? 0 : turn->second);
                    mm = int32_t(std::lround(dot(solid.world({k.x * .001, k.y * .001, k.z * .001}) - a, axis) * 1000));
                }
            } else k.y = slide(mm);
            spikes[renamed(key, half(mm))].push_back(k);
            if (nail_hold_kg(k) > 0) held.insert(half(mm));
        }
    }
    std::erase_if(s.spikes, [&](const auto& e) { return mine(e.first); });
    s.spikes.merge(spikes);

    std::map<uint64_t, NailPair> pairs;
    for (const auto& [key, n] : s.nails) {
        if (!mine(key)) continue;
        NailPair q = n;
        const bool own = uint32_t(key) == id;
        const uint32_t h = half(own ? q.at[0] : crossing(other_of(key)));
        if (own) for (int i = 0; i < q.used(); ++i) q.at[i] = h == low ? std::min(q.at[i], cut) : std::max(0, q.at[i] - from);
        holds[key].insert(h);
        pairs[renamed(key, h)] = q;
    }
    std::erase_if(s.nails, [&](const auto& e) { return mine(e.first); });
    s.nails.merge(pairs);

    auto where = [&](uint64_t key) {
        auto it = holds.find(key);
        return it != holds.end() ? it->second : std::set<uint32_t>{half(crossing(other_of(key)))};
    };
    Fastenings fixed;
    if (auto it = s.fastened.find(id); it != s.fastened.end()) {
        if (it->second.empty()) fixed[low], fixed[high];  // held by whatever it touches
        for (uint32_t support : it->second) for (uint32_t h : where(uint64_t(support) << 32 | id)) fixed[h].insert(support);
    }
    for (auto it = s.fastened.begin(); it != s.fastened.end();) {
        if (it->first != id && it->second.contains(id)) {
            const auto halves = where(uint64_t(id) << 32 | it->first);
            it->second.erase(id);
            it->second.insert(halves.begin(), halves.end());
            if (it->second.empty()) { it = s.fastened.erase(it); continue; }
        }
        ++it;
    }
    s.fastened.merge(fixed);
    for (uint32_t h : {low, high}) {
        if (auto it = s.twists.find(id); it != s.twists.end()) s.twists[h] = it->second;
        if (auto it = s.unsecured.find(id); it != s.unsecured.end()) s.unsecured[h] = it->second;
    }
    std::erase_if(s.marks, [&](const Mark& m) { return m.log == id && m.at >= cut - 1 && m.at <= from; });
    for (Mark& m : s.marks) if (m.log == id) m.log = half(m.at), m.at = slide(m.at);
    for (auto& [horse, knot] : s.hitched)
        if (knot.on == HitchOn::Member && knot.id == id) knot.id = half(knot.along_mm), knot.along_mm = slide(knot.along_mm);
    for (auto& [fid, f] : s.fixtures)
        if (f.on.on == HitchOn::Member && f.on.id == id) f.on.id = half(f.on.along_mm), f.on.along_mm = slide(f.on.along_mm);
}

void enact(const NodeLookup& nodes, FieldState& s, const Change& c) {
    const int64_t wood = standing_wood(s);
    add_to(s.pack, c.pack);
    if (c.what == Do::Refill) {
        add_to(s.granted, c.pack);
    } else if (!s.granted.empty()) {
        // Spend the exempt units first. Picking items back up never restores an exemption.
        for (const Stack& d : c.pack) {
            auto it = s.granted.find(d.item);
            if (it == s.granted.end()) continue;
            if (d.count < 0 && (it->second += d.count) <= 0) s.granted.erase(it);
        }
    }
    if (c.what==Do::Befriend || c.what==Do::TameHorse || c.what==Do::Tame) s.companions.insert(c.resource);
    if (c.what==Do::Tame && c.species!=AnimalKind::Wolf) s.breeds[c.resource]=c.species;
    if (c.what==Do::TameHorse) s.horses.insert(c.resource);
    if (c.what==Do::Stay) s.waiting[c.resource]=c.fallen;
    if (c.what==Do::Follow || c.what==Do::LostWolf) s.waiting.erase(c.resource),s.hitched.erase(c.resource);
    if (c.what==Do::Hitch) s.waiting[c.resource]=c.fallen,s.hitched[c.resource]=c.knot;
    if (c.what==Do::Unmount || c.what==Do::Unfix) s.fixtures.erase(c.fixture.id);
    else if (fixing(c.what)) s.fixtures[c.fixture.id]=c.fixture,s.next_id=std::max(s.next_id,c.fixture.id+1);
    if (c.what==Do::Excavate || c.what==Do::DepositEarth) {
        auto& col=s.earth[{c.earth_x,c.earth_z}];
        if (c.what==Do::Excavate) {
            s.spoil=c.count;
            if (col.fill.empty()) ++col.cut;
            else col.fill.pop_back();
        } else {
            col.fill.push_back(s.spoil);
            s.spoil=0;
        }
        ++s.earth_revision;
        ++s.source_revision;
    }
    if (!c.source_water.empty()) ++s.source_revision;
    for (auto d:c.moisture) {
        const WaterCell k{d.x,d.z};
        auto& m=s.moisture[k];
        m.soil+=d.soil;
        m.vapour+=d.vapour;
        m.cloud+=d.cloud;
        if (m==Moisture{}) s.moisture.erase(k);
        s.absorbed_ml+=d.from_surface();
        if (d.from_surface() && !(s.surface_water[k]-=int(d.from_surface()))) s.surface_water.erase(k);
    }
    for (const auto& d:c.source_water) {
        auto it=s.sources.try_emplace(WaterCell{d.x,d.z},WaterStock{d.before,d.before}).first;
        it->second.ml=d.after;
    }
    for (auto d:c.water) {
        WaterCell key{d.x,d.z};
        if (c.what==Do::Infiltrate) s.absorbed_ml-=d.ml;
        if (!(s.surface_water[key]+=d.ml)) s.surface_water.erase(key);
    }
    if (bucket_change(c)) {
        if (c.what==Do::Decant) ++s.buckets.at(c.receiver).units;
        s.buckets[c.bucket.id]=c.bucket;
        if (c.what==Do::Craft && c.recipe==30) s.large_buckets.insert(c.bucket.id);
        s.next_id=std::max(s.next_id,c.bucket.id+1);
        if (c.what==Do::PourBucket && c.blaze.id) s.blazes.erase(c.blaze.id);
    }
    if (c.what==Do::Ignite) s.blazes[c.blaze.id]=c.blaze,s.next_id=std::max(s.next_id,c.blaze.id+1);
    if (c.what==Do::Douse || c.what==Do::BurnOut) s.blazes.erase(c.blaze.id);
    if (c.what==Do::BurnOut) {
        const auto what=c.blaze.what;
        if (c.blaze.on==BurnOn::Tree) s.charred.insert(what);
        if (c.blaze.on==BurnOn::Camp) s.camps.erase(uint32_t(what));
        if (c.blaze.on==BurnOn::Log || c.blaze.on==BurnOn::Member)
            std::erase_if(s.lashings,[&](const auto& e){return e.second.a==what || e.second.b==what;});
    }
    if (c.what==Do::LostWolf) {
        s.dead.emplace(c.resource,Carcass{s.companion(c.resource),c.fallen,c.tick,true});
        s.companions.erase(c.resource);
        s.breeds.erase(c.resource);
    }
    if (c.what==Do::Discover) settle(s,c.settlement);
    if (c.what==Do::Loose) {
        ++s.aloft[c.shaft.item];
        int64_t& worn=s.wear[c.item];
        worn+=c.count;
        if (const BowDef* bow=find_bow(c.item);bow && worn>=bow->life*1000LL) s.wear.erase(c.item);  // the next one is new
    }
    if (c.what==Do::Lodge) {
        if (c.shaft.id && s.shafts.contains(c.shaft.id)) s.shafts.erase(c.shaft.id);
        else if (auto up=s.aloft.find(c.shaft.item);--up->second<=0) s.aloft.erase(up);
        if (!c.shaft.lost) s.shafts[c.shaft.id]=c.shaft,s.next_id=std::max(s.next_id,c.shaft.id+1);
    }
    if (c.what==Do::Gather) s.shafts.erase(uint32_t(c.resource));
    if (c.what==Do::Kill) s.dead.emplace(c.resource,Carcass{c.species,c.fallen,c.tick});
    if (c.what==Do::Dress || c.what==Do::Scavenge) s.dead.at(c.resource).taken=true;
    if (c.what==Do::Harvest || c.what==Do::Browse) s.crops.erase(c.resource);
    if (c.what==Do::Quarry) s.quarried[rock_key(c.site.at)]=c.site.at;
    if (c.what==Do::Found) {
        CampStructure& camp=s.camps[c.site.id];
        camp.plan=c.site;
        camp.stage=c.site.kind==CampKind::Tent || c.site.kind==CampKind::Tarp ? 1 : 0;
        if (c.site.kind==CampKind::Tarp) camp.cloth=c.item==kEmptyHands ? item::Cloth : c.item;
        ++s.next_id;
    }
    if (c.what==Do::PackCamp) s.camps.erase(c.site.id);
    if (c.what==Do::Supply) s.camps.at(c.site.id).wood_cm3+=s.logs.at(c.logs_gone.front()).timber.volume_cm3;
    if (c.what==Do::Raise) {
        auto& camp=s.camps.at(c.site.id);
        if (camp.plan.kind==CampKind::Tent && camp.stage==1) camp.cloth=c.item==kEmptyHands ? item::Cloth : c.item;
        ++camp.stage;
    }
    if (c.what==Do::Door) {
        auto& door=s.camps.at(c.site.id).open;
        door=!door;
    }
    if (c.what==Do::Store || c.what==Do::Retrieve) add_to(s.camps.at(c.site.id).stock,{{c.item,-c.pack.front().count}});
    if (c.what==Do::Plant) s.planted.push_back({c.plant_at,c.tick});
    if (c.what==Do::Fertilise && c.picked.empty()) {  // three days on, never past grown
        auto& sapling=s.planted[size_t(c.count)];
        sapling.planted=std::max(sapling.planted-3*24*kGameHour,c.tick-Sapling::mature);
    }
    for (const Picked& p : c.picked)
        if (Node n; nodes(p.tile, p.kind, p.index, n)) s.picked[n.key] = p;
    for (uint32_t id : c.fires_gone) s.fires.erase(id);
    for (const Fire& f : c.fires) s.fires[f.id] = f, s.next_id = std::max(s.next_id, f.id + 1);
    const int cutFrom=c.what==Do::Saw?s.logs.at(c.logs_gone.front()).timber.length_mm-c.logs.back().timber.length_mm:0;
    for (uint32_t id : c.logs_gone) s.logs.erase(id);
    if (c.what == Do::Sever) sever(s, c);
    const bool builds = c.what == Do::Place || c.what == Do::Position;
    std::erase_if(s.marks, [&](const Mark& m) {  // the piece is gone, or that cut is finished
        if (builds && (m.cut == Do::Sever || m.cut == Do::Hew)) return false;  // damage goes back up with the timber
        return std::find(c.logs_gone.begin(), c.logs_gone.end(), m.log) != c.logs_gone.end() || (c.what == Do::Limb && m.cut == Do::Limb && c.logs[0].id == m.log) ||
               (c.what == Do::Strike && m.log == c.mark.log && m.cut == c.mark.cut && m.at == c.mark.at);
    });
    if (c.what == Do::Strike) s.marks.push_back(c.mark);
    if (c.what==Do::Saw) {
        // The two children are encoded butt first. Carry each knot to the child under it.
        const auto source=c.logs_gone.front();
        const int cut=c.logs.front().timber.length_mm;
        for (auto& [_,k]:s.lashings) {
            auto rebind=[&](uint32_t& id,int32_t& at) {
                if (id!=source) return;
                if (at<cut) id=c.logs.front().id;
                else id=c.logs.back().id,at-=cutFrom;
            };
            rebind(k.a,k.at_a);
            rebind(k.b,k.at_b);
        }
    }
    if (c.what == Do::Lash) s.lashings[c.lashing.id] = c.lashing, s.next_id = std::max(s.next_id, c.lashing.id + 1);
    if (c.what == Do::Unlash) s.lashings.erase(c.lashing.id);
    if (!c.ground.empty()) {
        const GroundAt mid = ground_at(c.ground_at.x * .001, c.ground_at.z * .001);
        for (const GroundMark& g : c.ground) s.ground[{mid.x + g.dx, mid.z + g.dz}] = g.now;
    }
    if (c.stump) s.flushed.insert(c.stump);
    for (uint32_t id : c.members_gone) {
        std::erase_if(s.nails,[id](const auto& entry){
            return uint32_t(entry.first)==id || uint32_t(entry.first>>32)==id;
        });
        std::erase_if(s.spikes,[&s,id](const auto& entry){
            const auto piece=uint32_t(entry.first),support=uint32_t(entry.first>>32);
            if (support==id) if (auto it=s.fastened.find(piece);it!=s.fastened.end()) {
                // The same timber may be built in here again, without its nails.
                it->second.erase(support);
                if (it->second.empty()) s.fastened.erase(it);
            }
            return piece==id || support==id;
        });
        s.members.erase(id);
        s.twists.erase(id);
        s.fastened.erase(id);
        s.unsecured.erase(id);
    }
    if (c.what==Do::Position) {
        const auto id=c.members.front().id;
        if (c.twist) s.twists[id]=c.twist;
        if (c.temporary) s.unsecured[id]=c.tick+3600;
        else s.fastened.try_emplace(id);
    }
    if (c.what==Do::Nail || c.what==Do::DrawNail || c.what==Do::Torn) {
        const auto id=uint32_t(c.resource), support=uint32_t(c.resource>>32);
        auto& driven=s.spikes[c.resource];
        if (c.what==Do::Torn) driven.clear();
        else if (c.what==Do::DrawNail) driven.erase(driven.begin()+c.count);
        else if (size_t(c.count)==driven.size()) driven.push_back(c.spike);
        else driven[size_t(c.count)]=c.spike;
        const bool holds=std::any_of(driven.begin(),driven.end(),[](const Spike& k){return nail_hold_kg(k)>0;});
        if (driven.empty()) s.spikes.erase(c.resource);
        if (holds) s.fastened[id].insert(support);
        else if (auto it=s.fastened.find(id);it!=s.fastened.end() && it->second.erase(support) && it->second.empty()) {
            // An empty set would mean that every contact is fixed.
            s.fastened.erase(it);
            if (c.what==Do::DrawNail) s.unsecured[id]=c.tick+3600;
        }
        if (c.what==Do::Nail && holds && !c.temporary) s.unsecured.erase(id);
    }
    if (c.what==Do::Swing) {
        const auto id=uint32_t(c.resource);
        auto& m=s.members.at(id);
        m.a=c.swung[0], m.b=c.swung[1];
        if (c.twist) s.twists[id]=c.twist;
        else s.twists.erase(id);
        s.unsecured.erase(id);
    }
    if (c.what==Do::Drive) {
        auto& pair=s.nails[c.resource];
        pair.at[pair.hits/3]=c.nail_mm;
        pair.hits=c.count;
    } else if (c.what==Do::PullNail) {
        if (s.nails.at(c.resource).hits==6) {
            const auto id=uint32_t(c.resource);
            auto& joints=s.fastened.at(id);
            joints.erase(uint32_t(c.resource>>32));
            // Empty fastenings mean aggregate support, so remove the entry entirely.
            if (joints.empty()) {
                s.fastened.erase(id);
                s.unsecured[id]=c.tick+3600;
            }
        }
        if (!c.count) s.nails.erase(c.resource);
        else {
            auto& pair=s.nails.at(c.resource);
            pair.hits=c.count;
            pair.at[1]=0;
        }
    }
    if (c.what==Do::Secure || (c.what==Do::Drive && c.count==6)) {
        const auto id=uint32_t(c.resource);
        s.unsecured.erase(id);
        auto& joints=s.fastened[id];
        if (c.resource>>32) joints.insert(uint32_t(c.resource>>32));
        if (c.item==item::Cord) s.members.at(id).cord+=c.count;
    }
    for (const Log& l : c.logs) s.logs[l.id] = l, s.next_id = std::max(s.next_id, l.id + 1);
    for (const Member& m : c.members) s.members[m.id] = m, s.next_id = std::max(s.next_id, m.id + 1);
    for (const Pile& p : c.piles) {
        s.next_id = std::max(s.next_id, p.id + 1);
        if (p.stock.empty()) s.piles.erase(p.id);
        else s.piles[p.id] = p;
    }
    if (c.what == Do::Adopt) s.trees.insert(c.logs[0].timber.tree);
    if (c.what == Do::Collect) s.issued.insert(c.item);
    if (c.what == Do::ReturnTool) s.issued.erase(c.item);
    s.wood_in += c.wood_in;
    s.wood_waste += c.wood_waste;
    s.wood_split += wood + c.wood_in - c.wood_waste - standing_wood(s);
    s.body = c.body;
    s.warmth = c.warmth;
    if (c.request) s.last_request = c.request;
    s.tick = c.tick;
    ++s.changes;
}

// ---- bytes ----
// One description of each record serves writing, reading and hashing. Little-endian, no padding.

namespace {

struct Out {
    std::vector<uint8_t> b;
    const LocalFrame* frame = nullptr;  // null: positions stay local, for hashing
    bool ok = true;
    void bytes(void* p, size_t n) { b.insert(b.end(), (const uint8_t*)p, (const uint8_t*)p + n); }
    size_t count(size_t n, size_t most) {
        uint32_t v = (uint32_t)n;
        ok &= n <= most;
        bytes(&v, 4);
        return n;
    }
    void place(Spot& s) {
        if (!frame) return bytes(&s, sizeof s);
        DVec3 p = frame->to_ecef(metres(s));
        bytes(&p, sizeof p);
    }
};
struct In {
    const uint8_t* p;
    size_t left;
    const LocalFrame* frame;
    bool ok = true;
    void bytes(void* to, size_t n) {
        if (!ok || left < n) {
            ok = false;
            std::memset(to, 0, n);
            return;
        }
        std::memcpy(to, p, n);
        p += n, left -= n;
    }
    size_t count(size_t, size_t most) {
        uint32_t v;
        bytes(&v, 4);
        if (v > most || v > left) ok = false;  // every entry takes at least a byte
        return ok ? v : 0;
    }
    void place(Spot& s) {
        DVec3 ecef;
        bytes(&ecef, sizeof ecef);
        const DVec3 l = frame->to_local(ecef);
        if (!ok || !(std::abs(l.x) < 2e6 && std::abs(l.y) < 2e6 && std::abs(l.z) < 2e6)) {
            ok = false;
            return;
        }
        s = spot(l);
        ok = length(l - metres(s)) < 1e-5;  // it was written from whole millimetres
    }
};
static_assert(std::endian::native == std::endian::little && sizeof(Spot) == 12 && sizeof(DVec3) == 24 && sizeof(Uuid) == 16);

template <class A, class T>
    requires(std::is_integral_v<T> || std::is_enum_v<T>)
void put(A& a, T& v) {
    if constexpr (std::is_same_v<T, bool>) {
        uint8_t b = v;
        a.bytes(&b, 1);
        a.ok &= b <= 1;
        v = b != 0;
    } else {
        a.bytes(&v, sizeof v);
    }
}
template <class A> void put(A& a, Spot& v) { a.place(v); }
template <class A> void put(A& a, Uuid& v) { a.bytes(v.b.data(), v.b.size()); }
template <class A, class... T> void all(A& a, T&... v);
template <class A> void put(A& a, Stack& v) { all(a, v.item, v.count); }
template <class A> void put(A& a, Picked& v) { all(a, v.kind, v.tile, v.index, v.taken, v.tick); }
template <class A> void put(A& a, CookPlace& v) { all(a, v.recipe, v.done); }
template <class A> void put(A& a, Fire& v) {
    all(a, v.id, v.at, v.stones, v.fuel_mg, v.wet, v.heat, v.embers, v.lit, v.cooking[0], v.cooking[1], v.cooking[2]);
}
template <class A> void put(A& a, Timber& v) { all(a, v.id, v.shape, v.tree, v.log, v.species, v.length_mm, v.a_mm, v.b_mm, v.volume_cm3); }
template <class A> void put(A& a, Log& v) { all(a, v.id, v.timber, v.where, v.a, v.b, v.branches_cm3, v.crown_mm, v.holder, v.held_mm); }
template <class A> void put(A& a, Mark& v) { all(a, v.log, v.cut, v.at, v.done); }
template <class A> void put(A& a, Lashing& v) { all(a, v.id, v.a, v.b, v.at_a, v.at_b, v.length_mm, v.cord); }
template <class A> void put(A& a, WaterDelta& v) { all(a,v.x,v.z,v.ml); }
template <class A> void put(A& a, WaterTransfer& v) { all(a,v.x,v.z,v.before,v.after); }
template <class A> void put(A& a, MoistureDelta& v) { all(a,v.x,v.z,v.soil,v.vapour,v.cloud); }
template <class A> void put(A& a, GroundCell& v) { all(a, v.soil, v.path, v.clear); }
template <class A> void put(A& a, GroundMark& v) { all(a, v.dx, v.dz, v.now); }
template <class A> void put(A& a, Member& v) { all(a, v.id, v.timber, v.a, v.b, v.cord); }
template <class A> void put(A& a, Pile& v) {
    all(a, v.id, v.at);
    std::vector<Stack> list;
    for (const auto& [i, n] : v.stock) list.push_back({i, n});
    put(a, list);
    Stock back;
    for (const Stack& s : list) a.ok &= (back.empty() || back.rbegin()->first < s.item), back[s.item] = s.count;
    v.stock = std::move(back);
}
template <class A> void put(A& a, Survival::State& v) {
    all(a, v.tick, v.elapsed, v.level[0], v.level[1], v.level[2], v.level[3], v.last_request, v.active_request, v.active_item, v.active_since);
}
template <class A> void put(A& a, SitePlan& s) { all(a,s.id,s.kind,s.at,s.turn); }
template <class A, class T> void put(A& a, std::vector<T>& v) {
    v.resize(a.count(v.size(), 4096));
    for (T& x : v) put(a, x);
}
template <class A, class... T> void all(A& a, T&... v) { (put(a, v), ...); }

template <class A> void put(A& a, Change& c) {
    all(a, c.what, c.request, c.tick, c.item, c.recipe, c.count, c.pack, c.picked, c.fires, c.fires_gone, c.logs, c.logs_gone, c.piles, c.members,
        c.members_gone, c.wood_in, c.wood_waste, c.body, c.warmth);
    // Preserve the byte layout of all existing v2 actions.
    if (c.what==Do::Position) all(a,c.twist,c.temporary);
    if (c.what==Do::Secure || c.what==Do::PullNail) put(a,c.resource);
    if (c.what==Do::Drive) all(a,c.resource,c.nail_mm);
    if (c.what==Do::Nail) all(a,c.resource,c.temporary,c.spike.x,c.spike.y,c.spike.z,c.spike.dx,c.spike.dy,c.spike.dz,
        c.spike.length,c.spike.through,c.spike.thick,c.spike.depth,c.spike.back);
    if (c.what==Do::DrawNail || c.what==Do::Torn) put(a,c.resource);
    if (c.what==Do::Swing) all(a,c.resource,c.twist,c.swung[0],c.swung[1]);
    if (c.what==Do::Plant) put(a,c.plant_at);
    if (c.what==Do::Strike) put(a,c.mark);
    if (c.what==Do::Lash || c.what==Do::Unlash) put(a,c.lashing);
    if (c.what==Do::Till || c.what==Do::Weed || c.what==Do::Tread) all(a,c.ground_at,c.ground);
    if (c.what==Do::Flush) put(a,c.stump);
    if (c.what>=Do::Found && c.what<=Do::PackCamp) put(a,c.site);
    if (c.what==Do::Kill) all(a,c.resource,c.species,c.fallen);
    if (c.what==Do::Tame) all(a,c.resource,c.species);
    if (c.what==Do::Stay || c.what==Do::LostWolf) all(a,c.resource,c.fallen);
    if (c.what==Do::TameHorse || c.what==Do::Follow) put(a,c.resource);
    if (c.what==Do::Hitch) all(a,c.resource,c.fallen,c.knot.on,c.knot.id,c.knot.along_mm,c.knot.at);
    if (fixing(c.what)) {
        auto& f=c.fixture;
        all(a,f.id,f.item,f.on.on,f.on.id,f.on.along_mm,f.on.at,f.line,f.knot_mm,f.line_mm,f.lit);
    }
    if (c.what==Do::Decant) all(a,c.receiver);
    if (c.what>=Do::DepositWater && c.what<=Do::Infiltrate) all(a,c.water);
    if (c.what>=Do::DipSource && c.what<=Do::SourceFlow) all(a,c.source_water);
    if (c.what==Do::Excavate || c.what==Do::DepositEarth) all(a,c.earth_x,c.earth_z);
    if (c.what==Do::MoistureCycle) all(a,c.moisture);
    if (bucket_change(c)) all(a,c.bucket.id,c.bucket.at,c.bucket.units,c.bucket.held);
    if (burning(c.what)) {
        auto& b=c.blaze;
        all(a,b.id,b.on,b.what,b.at,b.lit,b.life);
    }
    if (c.what==Do::Dress || c.what==Do::Scavenge || c.what==Do::Harvest || c.what==Do::Browse || c.what==Do::Befriend) put(a,c.resource);
    if (c.what==Do::Discover) put(a,c.settlement);
    if (c.what==Do::Loose) put(a,c.shaft.item);
    if (c.what==Do::Lodge) all(a,c.shaft.id,c.shaft.item,c.shaft.at,c.shaft.dx,c.shaft.dy,c.shaft.dz,c.shaft.lost);
    if (c.what==Do::Gather) put(a,c.resource);
}

}  // namespace

AnimalKind FieldState::companion(uint64_t key) const {
    const auto it=breeds.find(key);
    return horses.contains(key)?AnimalKind::Horse:it==breeds.end()?AnimalKind::Wolf:it->second;
}

std::vector<uint8_t> encode_change(const Change& c, const LocalFrame& landing) {
    Out o;
    o.frame = &landing;
    o.b.push_back(kChangeFormat);
    Change copy = c;
    put(o, copy);
    return o.ok ? o.b : std::vector<uint8_t>{};
}

bool decode_change(const uint8_t* data, size_t size, const LocalFrame& landing, Change& out) {
    if (!data || size < 1 || data[0] != kChangeFormat) return false;
    In in{data + 1, size - 1, &landing};
    Change c;
    put(in, c);
    if (!in.ok || in.left) return false;
    out = std::move(c);
    return true;
}

uint64_t state_hash(const FieldState& s) {
    Out o;
    auto add = [&](auto value) { put(o, value); };
    if (s.earth_revision) {
        add(s.earth_revision); add(s.spoil);
        for (auto& [k,col]:s.earth) {
            add(k.first); add(k.second); add(col.cut); add(int(col.fill.size()));
            for (int layer:col.fill) add(layer);
        }
    }
    for (const auto& [i, n] : s.pack) add(Stack{i, n});
    for (const auto& [k, p] : s.picked) add(k), add(p);
    for (const auto& [id, camp] : s.camps) {
        add(camp.plan); add(camp.stage); add(camp.wood_cm3); add(camp.open);
        if (camp.cloth!=kEmptyHands && camp.cloth!=item::Cloth) add(camp.cloth);  // nothing for plain cloth, so older hashes stand
        add(Pile{id,camp.plan.at,camp.stock});
    }
    for (const auto& [k,p]:s.quarried) add(p);
    for (auto& [id,joints]:s.fastened) { add(id); for (auto other:joints) add(other); }
    for (auto& [key,pair]:s.nails) { add(key); add(pair.hits); add(pair.at[0]); add(pair.at[1]); }
    for (auto& [key,driven]:s.spikes) {
        add(key);
        for (const auto& k:driven) for (int v:{k.x,k.y,k.z,k.dx,k.dy,k.dz,k.length,k.through,k.thick,k.depth,k.back}) add(v);
    }
    for (auto [id,twist]:s.twists) add(id),add(twist);
    for (auto [id,until]:s.unsecured) add(id),add(until);
    for (auto key:s.companions) add(key);
    for (auto key:s.horses) add(key);
    for (auto [key,kind]:s.breeds) { add(key); add(kind); }
    for (auto [key,p]:s.waiting) { add(key); add(p.x); add(p.y); add(p.z); }
    for (auto& [key,k]:s.hitched) { add(key); add(k.on); add(k.id); add(k.along_mm); add(k.at); }
    for (auto& [key,f]:s.fixtures) {  // nothing for older records, so their hashes stand
        add(f.id); add(f.item); add(f.on.on); add(f.on.id); add(f.on.along_mm); add(f.on.at); add(f.line); add(f.knot_mm); add(f.line_mm); add(f.lit);
    }
    for (auto& [key,b]:s.blazes) { add(b.id); add(b.on); add(b.what); add(b.at); add(b.lit); add(b.life); }
    if (s.absorbed_ml) add(s.absorbed_ml);
    for (const auto& [cell,m]:s.moisture) {add(cell.first);add(cell.second);add(m.soil);add(m.vapour);add(m.cloud);}
    for (const auto& [cell,stock]:s.sources) { add(cell.first); add(cell.second); add(stock.initial); add(stock.ml); }
    for (auto& [cell,ml]:s.surface_water) { add(cell.first); add(cell.second); add(ml); }
    for (auto& [id,p]:s.buckets) { add(id); add(p.at); add(p.units); add(p.held); }
    for (auto id:s.large_buckets) add(id);  // none in older records, so their hashes stand
    for (auto key:s.charred) add(key);
    for (const auto& [k,v]:s.dead) { add(k); add(v.kind); add(v.at); add(v.tick); add(v.taken); }
    for (const auto& [k,p]:s.crops) { add(k); add(p); }
    for (const auto& [k,v]:s.shafts) { add(k); add(v.item); add(v.at); add(v.dx); add(v.dy); add(v.dz); }
    for (auto [i,n]:s.aloft) add(i),add(n);
    for (auto [i,n]:s.wear) add(i),add(n);
    for (const auto& [k, f] : s.fires) add(f);
    for (const auto& [k, l] : s.logs) add(l);
    for (const auto& [k, p] : s.piles) add(p);
    for (const auto& [k, m] : s.members) add(m);
    for (const auto& p:s.planted) add(p.at),add(p.planted);
    for (const Mark& m : s.marks) add(m);
    for (const auto& [k, l] : s.lashings) add(l);
    for (const auto& [k, g] : s.ground) add(k.x), add(k.z), add(g);
    for (uint64_t t : s.flushed) add(t);
    for (uint64_t t : s.trees) add(t);
    for (ItemId i : s.issued) add(i);
    if (!s.granted.empty()) {
        add(Do::Refill);
        for (const auto& [i,n] : s.granted) add(Stack{i,n});
    }
    for (int64_t v : {s.wood_in, s.wood_waste, s.wood_split, s.tick, s.changes, (int64_t)s.warmth, (int64_t)s.next_id, (int64_t)s.last_request}) add(v);
    add(s.body);
    uint64_t h = hash_bytes(o.b.data(), o.b.size(), 0x4649'454C'4453'3031ull);  // "FIELDS01"
    for (size_t n : {s.pack.size(), s.picked.size(), s.fires.size(), s.logs.size(), s.piles.size(), s.members.size(), s.trees.size()}) h = hash_combine(h, n);
    return h;
}

}  // namespace forge::play
