#include "forge/gameplay/Field.hpp"

#include <algorithm>
#include <stdexcept>

#include "forge/geo/Hash.hpp"

namespace forge::play {

namespace {

constexpr uint64_t kIds = 0x4649'454C'4449'4431ull;  // "FIELDID1"

std::string listed(const std::vector<Stack>& v) {
    std::string t;
    for (const Stack& s : v)
        if (const ItemDef* d = find_item(s.item)) t += (t.empty() ? "" : ", ") + std::string(d->name) + " x" + std::to_string(s.count);
    return t;
}
bool heavy(Do d) {
    return d == Do::Halve || d == Do::Limb || d == Do::Saw || d == Do::Split || d == Do::Mill || d == Do::Pull || d == Do::Place || d == Do::Remove ||
           d == Do::BuildFire || d == Do::Shoulder || d == Do::Till || d == Do::Weed || d == Do::Tread || d == Do::Flush;
}
ItemId first_owned(const Stock& s, std::initializer_list<ItemId> any) {
    for (ItemId i : any)
        if (count_of(s, i) > 0) return i;
    return kEmptyHands;
}
double section_cm2(const Timber& t, int32_t at_mm = 0) {
    if (t.shape==Shape::Sawn) return t.a_mm*t.b_mm/100.;
    const double d = t.a_mm - double(t.a_mm - t.b_mm) * at_mm / std::max(1, t.length_mm);
    return kPi/400*d*d/(t.shape==Shape::Round?1:t.shape==Shape::HalfRound?2:4);
}
// How far a piece reaches below its axis, at the butt and at the tip.
std::pair<double, double> end_radii(const Timber& t) {
    if (t.shape == Shape::Round) return {t.a_mm * .0005, t.b_mm * .0005};
    if (t.shape == Shape::HalfRound || t.shape == Shape::QuarterRound) return {t.a_mm * .00025, t.b_mm * .00025};
    return {t.b_mm * .0005, t.b_mm * .0005};
}
// A loose piece lying on the terrain, its near end at `at`.
void lay(const FieldWorld& w, Log& l, const DVec3& at, const DVec3& dir) {
    const auto [butt, tip] = end_radii(l.timber);
    const double len = l.timber.length_mm * .001;
    const FallPose p = lay_down(w, {len, butt, 0, 0, 0, tip}, on_ground(w, at.x, at.z), flat_length(dir) > 1e-6 ? dir : DVec3{1, 0, 0});
    l.where = Where::Ground, l.holder = 0, l.held_mm = 0;
    l.a = spot(p.butt), l.b = spot(p.butt + p.axis * len);
}
void hang(Log& l, const Fall& f) {
    const bool up = f.end == FallEnd::Lodged;
    l.where = up ? Where::Hung : Where::Ground;
    l.holder = up ? f.holder : 0;
    l.held_mm = up ? std::max(1, (int32_t)std::lround(f.held_at * 1000)) : 0;
    l.a = spot(f.rest.butt), l.b = spot(f.rest.butt + f.rest.axis * (l.timber.length_mm * .001));
}
Fall hanging(const Log& l) {
    Fall f;
    f.end = FallEnd::Lodged, f.holder = l.holder, f.held_at = l.held_mm * .001;
    f.rest.butt = metres(l.a), f.rest.axis = normalize(metres(l.b) - metres(l.a));
    return f;
}

}  // namespace

bool whole_stem(const eco::TreeDimensions& d, const TimberRules& r, uint64_t tree, eco::Species species, const Uuid& id, Timber& out) {
    const StemCut live = cut_stem(d, r);
    int32_t length = 0;
    for (const Piece& p : live.pieces) length += p.length_mm;
    if (length < r.min_piece_mm) return false;
    StemCut one = buck_stem(d, r, {length});
    if (one.pieces.empty()) return false;
    one.pieces[0].id = id;
    out = log_from(one.pieces[0], tree, species);
    return true;
}

Field::Field(const FieldConfig& config, const FieldWorld& world, const HeightSource& heights, IdSource& ids)
    : cfg_(config), world_(world), heights_(heights), ids_(ids), body_(config.survival, config.climate, config.weather_seed, config.rules.food) {
    forage_ = {cfg_.world_seed, 1, cfg_.habitat, cfg_.rules.forage};
    std::string err;
    if (!check_recipes(recipes(), err)) throw std::invalid_argument(err);
    for (auto [id,n]:config.starting_pack)
        if (n<=0 || !add_to(s_.pack,{{id,n}})) throw std::invalid_argument("Invalid initial supplies");
    if (fits(s_.pack,config.rules.pack)!=Fit::Yes) throw std::invalid_argument("Initial supplies exceed pack limits");
    s_.body = body_.state();
    look_up_weather();
}

// ---- small queries ----

void Field::look_up_weather() {
    weather_ = sky_ ? *sky_ : weather_at(cfg_.climate, cfg_.weather_seed, clock_at(cfg_.survival, body_.state().elapsed).absolute);
    weather_.rain_pct = std::clamp(weather_.rain_pct, 0, 100);
}

bool Field::set_hour(double hour) {
    if (!std::isfinite(hour)) return false;
    constexpr int64_t kDay = 86'400 * 60;  // in the sixtieths of a game second that `elapsed` counts
    const double h = std::fmod(hour, 24.0);
    Survival::State s = body_.state();
    const int64_t now = (cfg_.survival.start_hour * 3600LL * 60 + s.elapsed) % kDay;
    const int64_t ahead = ((std::llround((h < 0 ? h + 24 : h) * 3600 * 60) - now) % kDay + kDay) % kDay;
    if (!ahead) return true;
    s.elapsed += ahead;
    std::string err;
    if (!body_.restore(s, err)) return false;
    dirty_ = true;
    look_up_weather();
    return true;
}

bool Field::lookup(uint64_t tile, NodeKind kind, uint32_t index, Node& out) const {
    Tile t;
    return tile_from_key(tile, t) && make_node(t, kind, index, forage_, heights_, out);
}

const Field::TilePlaces& Field::places(const Tile& t) const {
    const uint64_t key = tile_key(t);
    if (auto it = tiles_.find(key); it != tiles_.end()) return it->second;
    if (tiles_.size() > 24) tiles_.clear();
    TilePlaces p{tile_nodes(t, forage_, heights_), {}};
    for (const Node& n : p.nodes) p.at.push_back(cfg_.landing.to_local(n.root));
    return tiles_[key] = std::move(p);
}

std::vector<Tile> Field::tiles_near(double r) const {
    std::map<uint64_t, Tile> t;
    for (double x : {-r, r})
        for (double z : {-r, r}) {
            const Tile k = tile_at(cfg_.landing.to_ecef(who_.feet + DVec3{x, 0, z}), kChunkLevel);
            t.emplace(tile_key(k), k);
        }
    std::vector<Tile> out;
    for (auto& [k, v] : t) out.push_back(v);
    return out;
}

const Node* Field::find_place(uint64_t key, DVec3& at) const {
    for (const Tile& t : tiles_near(4)) {
        const TilePlaces& p = places(t);
        for (size_t i = 0; i < p.nodes.size(); ++i)
            if (p.nodes[i].key == key) return at = p.at[i], &p.nodes[i];
    }
    return nullptr;
}

const Log* Field::shouldered() const {
    for (const auto& [id, l] : s_.logs)
        if (l.where == Where::Shoulder) return &l;
    return nullptr;
}

double Field::energy() const { return (double)body_.state().level[kEnergy] / ((double)cfg_.survival.max_points * kPoint); }

int32_t Field::felt() const {
    const ColdRules& c = cfg_.rules.cold;
    const bool roof = world_.sheltered(who_.feet);
    int32_t fire = 0;
    for (const auto& [id, f] : s_.fires) fire = std::max(fire, warmth_at(f, cfg_.rules.fire, length(metres(f.at) - who_.feet)));
    const Exertion e = effort();
    return weather_.temperature + fire + (roof ? c.shelter : -c.rain * weather_.rain_pct / 100) +
           (e == Exertion::Walk ? c.walk : e > Exertion::Walk ? c.work : 0);
}

Exertion Field::effort() const {
    if (job_) return job_->order.what == Do::Rest ? Exertion::Rest : heavy(job_->order.what) ? Exertion::Work : job_->meal ? who_.exertion : Exertion::Still;
    if (tied_ && who_.brace && pace_<.95) return Exertion::Work;
    const bool walking = who_.exertion >= Exertion::Walk;
    if (const Log* l = shouldered()) {  // an easy load costs little more than walking, a heavy one tires even at rest
        const double load = handle(*l).effort;
        if (load > .35 && walking) return std::max(Exertion::Work, who_.exertion);
        return load > .6 ? std::max(Exertion::Walk, who_.exertion) : who_.exertion;
    }
    if (walking && pace_ < .95) return std::max(Exertion::Work, who_.exertion);
    return who_.exertion;
}

Handling Field::handle(const Log& l, int end) const {
    const bool up = l.where == Where::Shoulder;  // once it is up it stays up, however tired the arms get
    return handling(l.timber, log_g(l, cfg_.rules) * .001, cfg_.rules.hand, up ? 1 : energy(), end);
}

Stem Field::stem_of(const Log& l) const {
    const Timber& t = l.timber;
    Stem s;
    s.length = t.length_mm * .001 * (t.a_mm > t.b_mm ? (double)t.a_mm / (t.a_mm - t.b_mm) : 1);  // the cone's tip
    s.length = std::min(s.length, t.length_mm * .0015);
    s.butt_radius = t.a_mm * .0005;
    s.crown_radius = l.crown_mm * .001;
    s.crown_from = s.length * .35;
    s.mass_kg = log_g(l, cfg_.rules) * .001;
    return s;
}

LogBody Field::body_of(const Log& l) const {
    LogBody b;
    b.a = metres(l.a), b.b = metres(l.b);
    std::tie(b.ra, b.rb) = end_radii(l.timber);
    b.mass_kg = log_g(l, cfg_.rules) * .001;
    if (l.timber.shape==Shape::Sawn || l.timber.shape==Shape::HalfRound) b.half_width=l.timber.a_mm*.0005;
    b.limbed = l.branches_cm3 == 0;
    return b;
}

std::vector<LogBody> Field::neighbours(const std::vector<uint32_t>& load, const LogBody& b) const {
    std::vector<LogBody> out;
    const auto mid=lerp3(b.a,b.b,.5);
    const double reach=b.length()*.5+1;
    auto add=[&](const LogBody& other) {
        if (length(lerp3(other.a,other.b,.5)-mid)<reach+other.length()*.5) out.push_back(other);
    };
    // A lashing has one physical pose. Never collide with its own boards
    // or the last journal positions of other moving loads.
    std::set<uint32_t> active(load.begin(),load.end());
    for (const auto& [lead,l]:loose_) {
        active.insert(lead);
        active.insert(l.boards.begin(),l.boards.end());
        if (std::find(load.begin(),load.end(),lead)==load.end()) add(l.body);
    }
    for (const auto& [key,l]:s_.logs)
        if (l.where==Where::Ground && !active.contains(key)) add(body_of(l));
    return out;
}

LogBody Field::body_now(uint32_t id) const {
    auto it = loose_.find(id);
    return it == loose_.end() ? body_of(s_.logs.at(id)) : it->second.body;
}

bool Field::still(uint32_t id) const {
    for (auto& [lead,l]:loose_) if ((lead==id && (l.rope.tied || !l.boards.empty())) ||
        std::find(l.boards.begin(),l.boards.end(),id)!=l.boards.end()) return false;
    auto it = loose_.find(id);
    return it == loose_.end() || it->second.body.still_s >= cfg_.rules.haul.rest_s;
}

bool Field::in_reach(const DVec3& p, double reach, Plan& plan) const {
    const DVec3 chest = who_.feet + DVec3{0, 1, 0};
    if (length(p - chest) > reach) plan.deny = Deny::TooFar, plan.text = "Too far away";
    else if (world_.blocked(chest, p)) plan.deny = Deny::Blocked, plan.text = "Something is in the way";
    return plan.deny == Deny::None;
}

bool Field::afford(const std::vector<Stack>& need, Plan& p) const {
    for (const Stack& n : need)
        if (const int64_t lack = n.count - count_of(s_.pack, n.item); lack > 0) p.missing.push_back({n.item, lack});
    if (p.missing.empty()) return true;
    p.deny = Deny::Missing, p.text = "Needs " + listed(p.missing);
    return false;
}

bool Field::carry(Plan& p, const Load& timber) const {  // would the pack hold the result
    Stock after = s_.pack;
    if (!add_to(after, p.change.pack)) return p.deny = Deny::Missing, p.text = "You do not have that", false;
    Load extra = timber_load(s_, cfg_.rules);
    extra.mass_g += timber.mass_g, extra.bulk_cm3 += timber.bulk_cm3;
    switch (fits(after, cfg_.rules.pack, extra)) {
        case Fit::Yes: return true;
        case Fit::NoVessel: p.deny = Deny::NoVessel, p.text = "You need something to hold the water"; break;
        case Fit::TooHeavy: p.deny = Deny::PackFull, p.text = "Your pack would be too heavy"; break;
        case Fit::NoRoom: p.deny = Deny::PackFull, p.text = "There is no room in your pack"; break;
    }
    return false;
}

// Joins a pile close by, or starts one.
void Field::add_pile(Change& c, const DVec3& at, const std::vector<Stack>& items, uint32_t& next_id) const {
    if (items.empty()) return;
    for (const auto& [id, p] : s_.piles)
        if (flat_length(metres(p.at) - at) <= cfg_.rules.pile_m) {
            Pile q = p;
            if (add_to(q.stock, items)) c.piles.push_back(std::move(q));
            return;
        }
    Pile q{next_id++, spot(on_ground(world_, at.x, at.z)), {}};
    if (add_to(q.stock, items)) c.piles.push_back(std::move(q));
}

// ---- planning: one function answers the preview and does the work ----

Field::Plan Field::plan(const Order& o) const {
    Plan p;
    Change& c = p.change;
    c.what = o.what, c.request = o.request;
    const FieldRules& r = cfg_.rules;
    auto no = [&](Deny d, std::string t) -> Plan& { return p.deny = d, p.text = std::move(t), p; };
    const bool down = body_.state().level[kHealth] == 0;
    if (o.what == Do::ComeRound) {
        if (!down) return no(Deny::NotNeeded, "You are on your feet");
        p.ticks = 600;
        return p;
    }
    if (down) return no(Deny::Collapsed, "You have collapsed");
    if (shouldered() && o.what != Do::PutDown && o.what != Do::Place && o.what != Do::Untie) return no(Deny::HandsFull, "Put the log down first");
    if (o.count < 0 || o.count > 1000 || !std::isfinite(length(o.at) + length(o.dir))) return no(Deny::BadOrder, "That is not possible");
    if (tied_ && loose_.at(tied_).rope.hand && o.what != Do::Untie) return no(Deny::HandsFull, "Let go of the timber first");
    if (tied_ && cfg_.rules.freight && o.what!=Do::Untie && o.what!=Do::Tie && o.what!=Do::Lash && o.what!=Do::Unlash)
        return no(Deny::HandsFull,"Untie the rope first");
    if (tied_ && ((o.what==Do::Drop || o.what==Do::ReturnTool) && o.item==item::Rope))
        return no(Deny::HandsFull,"Untie the rope first");
    const int32_t want = std::max(1, o.count);

    switch (o.what) {
        case Do::Pick: {
            DVec3 at;
            const Node* n = find_place(o.target, at);
            if (!n) return no(Deny::NothingThere, "There is nothing there");
            if (!in_reach(at, r.reach_m, p)) return p;
            const NodeRule& rule = r.forage.of(n->kind);
            auto it = s_.picked.find(n->key);
            const Picked* was = it == s_.picked.end() ? nullptr : &it->second;
            const int32_t there = available(*n, rule, was, tick());
            if (!there) return no(Deny::NothingThere, rule.regrow_ticks ? "Nothing has grown back yet" : "Nothing is left here");
            const int32_t units = std::min(want, there);
            c.picked = {after_pick(*n, rule, was, tick(), units)};
            c.pack = {{rule.item, units}};
            p.ticks = units * rule.pick_ticks;
            carry(p);
            return p;
        }
        case Do::Drink:
        case Do::Fill:
        case Do::Use: {
            const ItemId item = o.what == Do::Use ? o.item : (ItemId)item::RawWater;
            if (o.what != Do::Use) {
                if (world_.habitat(o.at.x, o.at.z).water < kWaterEdge) return no(Deny::NothingThere, "There is no water here");
                if (!in_reach(on_ground(world_, o.at.x, o.at.z), r.reach_m, p)) return p;
            }
            if (o.what == Do::Fill) {
                const Load l = load_of(s_.pack, r.pack);
                if (!l.water_room) return no(Deny::NoVessel, "You need something to hold the water");
                if (l.water >= l.water_room) return no(Deny::NotNeeded, "Your vessels are full");
                const int32_t units = (int32_t)std::min<int64_t>(want, l.water_room - l.water);
                c.pack = {{item, units}};
                p.ticks = 30 + 30 * units;
                carry(p);
                return p;
            }
            const auto food = std::find_if(r.food.begin(), r.food.end(), [&](const Consumable& f) { return f.item == item; });
            if (food == r.food.end()) return no(Deny::BadOrder, "That cannot be used");
            if (o.what == Do::Use) {
                if (!afford({{item, 1}}, p)) return p;
                c.item = item;
                c.pack = {{item, -1}};
            }
            bool wanted = false;
            for (int i = 0; i < kStats; ++i) wanted |= food->effect[(size_t)i] > 0 && body_.state().level[(size_t)i] < cfg_.survival.max_points * kPoint;
            if (!wanted) return no(Deny::NotNeeded, "You do not need that now");
            p.ticks = food->ticks;
            return p;
        }
        case Do::Craft: {
            const Recipe* recipe = find_recipe(o.recipe);
            if (!recipe || recipe->station != Station::Hands || o.count < 1) return no(Deny::BadOrder, "There is no such recipe");
            c.recipe = o.recipe, c.count = want;
            c.pack = recipe_delta(*recipe, want);
            p.ticks = recipe->ticks * want;
            std::vector<Stack> need = recipe->in;
            for (Stack& s : need) s.count *= want;
            if (!afford(need, p)) return p;
            if (!has_tool(*recipe, s_.pack)) return no(Deny::NeedsTool, "Needs something with an edge, such as a sharp flake");
            carry(p);
            return p;
        }
        case Do::Drop: {
            const ItemDef* d = find_item(o.item);
            if (!d || d->liquid) return no(Deny::BadOrder, "That cannot be put down");
            if (!afford({{o.item, want}}, p)) return p;
            c.pack = {{o.item, -want}};
            uint32_t id = s_.next_id;
            add_pile(c, who_.feet, {{o.item, want}}, id);
            if (c.piles.empty() || ((int)s_.piles.size() >= r.max_piles && c.piles[0].id == s_.next_id)) return no(Deny::BadSite, "There is no room for more here");
            p.ticks = 20;
            if (o.item == item::Vessel) carry(p);  // water cannot stay without its vessel
            return p;
        }
        case Do::Take: {
            auto it = s_.piles.find((uint32_t)o.target);
            if (it == s_.piles.end() || o.target > UINT32_MAX) return no(Deny::NothingThere, "There is nothing there");
            if (!in_reach(metres(it->second.at), r.reach_m, p)) return p;
            Pile left = it->second;
            for (const auto& [i, n] : it->second.stock) {  // as much of each as the pack will hold
                if (o.item != kEmptyHands && i != o.item) continue;
                int64_t lo = 0, hi = o.item != kEmptyHands ? std::min<int64_t>(n, want) : n;
                while (lo < hi) {
                    const int64_t mid = (lo + hi + 1) / 2;
                    Plan t = p;
                    t.change.pack.push_back({i, mid});
                    if (carry(t)) lo = mid;
                    else hi = mid - 1;
                }
                if (lo) c.pack.push_back({i, lo}), add_to(left.stock, {{i, -lo}});
            }
            if (c.pack.empty()) return o.item != kEmptyHands && !count_of(it->second.stock, o.item) ? no(Deny::NothingThere, "There is none of that here")
                                                                                                    : no(Deny::PackFull, "There is no room in your pack");
            c.piles = {left};
            p.ticks = 20;
            return p;
        }
        case Do::Till:
        case Do::Weed:
        case Do::Tread: {
            const bool till = o.what == Do::Till, tread = o.what == Do::Tread;
            const bool knife = o.what == Do::Weed && (o.item == item::Knife || !count_of(s_.pack, item::Rake));
            if (!count_of(s_.pack, till ? item::Hoe : knife ? item::Knife : item::Rake)) return no(Deny::NeedsTool, till ? "Needs a hoe" : "Needs a rake");
            if (flat_length(o.at - who_.feet) > r.reach_m) return no(Deny::TooFar, "Move closer");
            const DVec3 at = on_ground(world_, o.at.x, o.at.z);
            if (!in_reach(at, r.reach_m, p)) return p;
            const Habitat h = world_.habitat(at.x, at.z);
            if (h.water >= kWaterEdge || (till && h.water > kDryLimit)) return no(Deny::BadSite, "Find dry ground");
            if (till && h.rock > .6) return no(Deny::BadSite, "Too stony to dig");
            if (till && h.beach > .6) return no(Deny::BadSite, "Nothing would grow in this sand");
            if (ground_normal(world_, at.x, at.z).y < .8) return no(Deny::BadSite, "Too steep to work");
            const auto trunks = world_.trunks(at.x, at.z, 2);
            const auto stumps = world_.stumps(at.x, at.z, 2);
            const auto rocks = world_.boulders(at.x, at.z, 3);
            const auto open = [&](double x, double z) {
                const DVec3 q{x, 0, z};
                const auto over = [&](const DVec3& p, double radius) { return flat_length(p - q) < radius; };
                const auto under = [&](const auto& piece, double radius) {
                    double u;
                    return point_gap(q, flattened(metres(piece.a)), flattened(metres(piece.b)), u) < radius;
                };
                for (const Trunk& t : trunks) if (over(t.foot, t.radius + .05)) return false;
                for (const Stump& k : stumps) if (over(k.foot, k.radius + .05)) return false;
                for (const Boulder& k : rocks) if (over(k.centre, k.radius + .05)) return false;
                for (const auto& [id, f] : s_.fires) if (over(metres(f.at), .75)) return false;
                if (o.what != Do::Weed) for (const Sapling& t : s_.planted) if (over(metres(t.at), .3)) return false;
                for (const auto& [id, l] : s_.logs) if (l.where == Where::Ground && under(l, l.timber.a_mm * .0005)) return false;
                for (const auto& [id, m] : s_.members) if (std::min(m.a.y, m.b.y) * .001 < at.y + .5 && under(m, .1)) return false;
                return world_.habitat(x, z).water < kWaterEdge;
            };
            const GroundRules& g = r.ground;
            const Blade& b = till ? g.hoe : tread ? g.tread : knife ? g.knife : g.rake;
            const GroundAt mid = ground_at(at.x, at.z);
            const DVec3 way = flat_length(o.dir) > .1 ? o.dir : flat_length(at - who_.feet) > .1 ? at - who_.feet : DVec3{0, 0, 1};
            bool blocked = false;
            c.ground_at = ground_centre(mid, at.y);
            c.ground = ground_stroke(s_.ground, till ? Ground::Till : tread ? Ground::Tread : Ground::Weed, b, mid, at, way, open, blocked);
            if (c.ground.empty())
                return blocked ? no(Deny::Blocked, "Something is in the way") :
                       no(Deny::NotNeeded, till ? "The soil is already turned here" : tread ? "The path is already firm here" : "This is already clear");
            if (s_.ground.size() + c.ground.size() > kMaxGround) return no(Deny::BadSite, "No more ground can be worked at this camp");
            p.ticks = b.ticks, p.tire = b.energy;
            p.at = at;
            p.tool = till ? item::Hoe : knife ? item::Knife : item::Rake;
            return p;
        }
        case Do::Flush: {
            if (!count_of(s_.pack, item::Chisel)) return no(Deny::NeedsTool, "Needs a chisel");
            if (s_.flushed.contains(o.target)) return no(Deny::NotNeeded, "That stump is gone");
            const auto all = world_.stumps(who_.feet.x, who_.feet.z, r.reach_m + 1);
            const auto it = std::find_if(all.begin(), all.end(), [&](const Stump& k) { return k.key == o.target; });
            if (it == all.end()) return no(Deny::NothingThere, "There is no stump here");
            p.at = it->foot + DVec3{0, it->height, 0};
            if (!in_reach(p.at, r.reach_m + it->radius, p)) return p;
            c.stump = o.target;
            p.ticks = r.ground.flush_ticks, p.tire = r.ground.flush_energy;
            p.tool = item::Chisel;
            return p;
        }
        case Do::Plant: {
            if (!count_of(s_.pack,item::Hoe)) return no(Deny::NeedsTool,"Needs a hoe");
            if (!afford({{item::Stick,1}},p)) return p;
            if (s_.planted.size()>=kMaxSaplings) return no(Deny::BadSite,"This camp has reached its planting limit");
            if (flat_length(o.at-who_.feet)>r.reach_m) return no(Deny::TooFar,"Move closer");
            const auto at=on_ground(world_,o.at.x,o.at.z);
            if (!in_reach(at,r.reach_m,p)) return p;
            c.plant_at=spot(at);
            auto h=world_.habitat(at.x,at.z);
            if (!world_.ready(at.x,at.z,kTreeSpacing) || h.water>kDryLimit || h.rock>.45 || h.beach>.6 ||
                ground_normal(world_,at.x,at.z).y<.85 || world_.sheltered(at))
                return no(Deny::BadSite,"Find dry, level soil in the open");
            if (!world_.trunks(at.x,at.z,kTreeSpacing).empty()) return no(Deny::BadSite,"Leave 3 m between trees");
            for (auto& tree:s_.planted)
                if (flat_length(metres(c.plant_at)-metres(tree.at))<kTreeSpacing)
                    return no(Deny::BadSite,"Leave 3 m between trees");
            for (const auto& rock:world_.boulders(at.x,at.z,3))
                if (flat_length(at-rock.centre)<rock.radius+.5) return no(Deny::BadSite,"Too close to a rock");
            for (auto& [id,f]:s_.fires)
                if (flat_length(at-metres(f.at))<2) return no(Deny::BadSite,"Too close to a fire ring");
            auto occupied=[&](const auto& piece) {
                double u;
                return point_gap(flattened(at),flattened(metres(piece.a)),flattened(metres(piece.b)),u)<.6;
            };
            for (const auto& [id,m]:s_.members) if (occupied(m)) return no(Deny::BadSite,"Too close to the frame");
            for (const auto& [id,l]:s_.logs)
                if (l.where==Where::Ground && occupied(l)) return no(Deny::BadSite,"Move the wood first");
            c.pack={{item::Stick,-1}};
            p.ticks=180;
            return p;
        }
        case Do::ReturnTool:
            if (o.item==item::Cord) return no(Deny::BadOrder,"The cord is yours to use up");
            if (!s_.issued.count(o.item) || !count_of(s_.pack,o.item)) return no(Deny::NothingThere,"That tool is not in your pack");
            c.item=o.item;
            c.pack={{o.item,-1}};
            return p;
        case Do::Collect:
            if ((o.item < item::Axe || o.item > item::Chisel) && !(r.loan_rope && o.item==item::Rope) && !(r.loan_cord > 0 && o.item==item::Cord)) return no(Deny::BadOrder, "That is not on the rack");
            if (s_.issued.count(o.item)) return no(Deny::NothingThere, "You already took that");
            c.item = o.item;
            c.pack = {{o.item, o.item == item::Cord ? r.loan_cord : 1}};
            carry(p);
            return p;
        case Do::Rest:
            if (o.count < 1 || o.count > r.rest_hours_max) return no(Deny::BadOrder, "You cannot rest that long");
            p.ticks = (int32_t)(o.count * 3600LL * kSurvivalHz / cfg_.survival.game_seconds_per_second);
            return p;
        case Do::Tie: {
            auto it = s_.logs.find((uint32_t)o.target);
            if (it == s_.logs.end() || it->second.where != Where::Ground) return no(Deny::NothingThere, "There is no log to tie it to");
            if (!afford({{item::Rope, 1}}, p)) return p;
            if (tied_) return no(Deny::NotNeeded, "Your rope is already tied");
            if (!still(it->first)) return no(Deny::Blocked,"Wait for the timber to stop moving");
            const Log& l = it->second;
            if (o.along[0] > l.timber.length_mm) return no(Deny::BadOrder, "That is past the end of it");
            if (o.count>1) {
                if (lashed(l.id)) return no(Deny::Blocked, "Untie it from the other piece first");
                auto boards=boards_for(o);
                if (boards.empty()) return no(Deny::NothingThere,"Lay matching planks side by side first");
                p.ticks=r.lash_ticks*int(boards.size()+1);
                boards.push_back(it->first);
                for (auto id:boards) if (supports_timber(s_.logs.at(id),boards))
                    return no(Deny::Blocked,"Move the timber resting on the stack first");
            } else if (covered(l) || supports_timber(l, lashed_to(l.id))) return no(Deny::Blocked,"Take the top piece or lash the stack");
            if (r.freight) p.ticks+=r.knot_ticks;
            in_reach(lerp3(metres(l.a), metres(l.b), o.along[0] >= 0 ? (double)o.along[0] / l.timber.length_mm : o.tip ? 1 : 0), r.reach_m + .3, p);
            return p;
        }
        case Do::Drag: {
            auto it = s_.logs.find((uint32_t)o.target);
            if (it == s_.logs.end() || o.target > UINT32_MAX || it->second.where != Where::Ground) return no(Deny::NothingThere, "There is no wood to take hold of");
            const Log& l = it->second;
            if (tied_) return no(Deny::HandsFull, "Untie the rope first");
            if (!in_reach(metres(o.tip ? l.b : l.a), r.reach_m, p)) return p;
            if (l.branches_cm3) return no(Deny::NotLimbed, "Cut the branches off first");
            if (lashed(l.id)) return no(Deny::Blocked, "Untie it from the other piece first, or haul them with the rope");
            if (!still(l.id)) return no(Deny::Blocked, "Wait until it lies still");
            if (covered(l) || supports_timber(l)) return no(Deny::Blocked, "Move the timber resting on it first");
            const Handling h = handle(l, o.tip), other = handle(l, !o.tip);
            if (h.grip == Grip::Rope)
                return no(Deny::TooHeavy, other.grip != Grip::Rope ? (o.tip ? "Too heavy at this end. Take the butt" : "Too heavy at this end. Take the thin end")
                                                                   : std::to_string(std::lround(h.mass_kg)) + " kg is too heavy to drag by hand. Use a rope or cut it smaller");
            p.ticks = 25 + (int32_t)(40 * h.effort);
            p.tire = (int32_t)(400 * h.effort);
            return p;
        }
        case Do::Lash: {
            auto ia = s_.logs.find((uint32_t)o.target), ib = s_.logs.find(o.other);
            if (o.target > UINT32_MAX || ia == s_.logs.end() || ib == s_.logs.end() || ia->second.where != Where::Ground || ib->second.where != Where::Ground)
                return no(Deny::NothingThere, "There is nothing to lash there");
            const Log &a = ia->second, &b = ib->second;
            if (a.id == b.id) return no(Deny::BadOrder, "Choose a second piece");
            if (o.along[0] < 0 || o.along[0] > a.timber.length_mm || o.along[1] < 0 || o.along[1] > b.timber.length_mm) return no(Deny::BadOrder, "That is past the end of it");
            if (a.branches_cm3 || b.branches_cm3) return no(Deny::NotLimbed, "Cut the branches off first");
            for (const auto& [lead, l] : loose_)
                for (uint32_t id : {a.id, b.id})
                    if (!l.boards.empty() && (lead == id || std::find(l.boards.begin(), l.boards.end(), id) != l.boards.end()))
                        return no(Deny::Blocked, "Untie the stack first");
            int32_t between = 0;
            for (const auto& [id, l] : s_.lashings) {
                const bool same = l.a == a.id && l.b == b.id;
                if (!same && !(l.a == b.id && l.b == a.id)) continue;
                ++between;
                if (std::abs((same ? l.at_a : l.at_b) - o.along[0]) < r.lash_apart_mm && std::abs((same ? l.at_b : l.at_a) - o.along[1]) < r.lash_apart_mm)
                    return no(Deny::NotNeeded, "They are lashed there already");
            }
            if (between >= r.lash_pair || s_.lashings.size() >= kMaxLashings) return no(Deny::NotNeeded, "More rope will not hold them better");
            if (const auto load = lashed_to(a.id); std::find(load.begin(), load.end(), b.id) == load.end() && (int)(load.size() + lashed_to(b.id).size()) > r.lash_pieces)
                return no(Deny::Blocked, std::to_string(r.lash_pieces) + " pieces are as much as one load takes");
            const LogBody pa = body_now(a.id), pb = body_now(b.id);
            const double ua = (double)o.along[0] / a.timber.length_mm, ub = (double)o.along[1] / b.timber.length_mm;
            const DVec3 at = lerp3(pa.a, pa.b, ua), to = lerp3(pb.a, pb.b, ub), line = to - at;
            const double apart = length(line);
            auto thick = [&](const LogBody& x, double u) {  // from the axis to the bark, towards the other piece
                if (x.half_width <= 0 || apart < 1e-6) return x.radius(u);
                const double up = std::abs(line.y) / apart;
                return x.radius(u) * up + x.half_width * std::sqrt(1 - up * up);
            };
            const double touch = thick(pa, ua) + thick(pb, ub), gap = std::max(0., apart - touch);
            if (gap > r.lash_span_m) return no(Deny::TooFar, "Bring the two pieces closer together");
            if (!in_reach(to, r.reach_m + .3, p) || !in_reach(at, r.reach_m + 1.2, p)) return p;
            if (std::max({length(pa.va), length(pa.vb), length(pb.va), length(pb.vb)}) > .6) return no(Deny::Blocked, "Wait until they lie still");
            const int32_t cord = 2 + (int32_t)std::ceil(gap);
            c.lashing = {s_.next_id, a.id, b.id, o.along[0], o.along[1], std::max(1, (int32_t)std::lround((gap <= r.lash_draw_m ? touch + r.lash_play_m : apart) * 1000)), cord};
            c.pack = {{item::Cord, -cord}};
            p.ticks = 75, p.made = c.lashing.id, p.wake = {a.id};
            afford({{item::Cord, cord}}, p);
            return p;
        }
        case Do::Unlash: {
            auto it = s_.lashings.find((uint32_t)o.target);
            if (it == s_.lashings.end() || o.target > UINT32_MAX) return no(Deny::NothingThere, "There is no lashing there");
            const Lashing& l = it->second;
            const LogBody pa = body_now(l.a), pb = body_now(l.b);
            const DVec3 at = lerp3(lerp3(pa.a, pa.b, (double)l.at_a / s_.logs.at(l.a).timber.length_mm), lerp3(pb.a, pb.b, (double)l.at_b / s_.logs.at(l.b).timber.length_mm), .5);
            if (!in_reach(at, r.reach_m + .6, p)) return p;
            c.lashing = l;
            c.pack = {{item::Cord, l.cord}};
            if (!carry(p)) {
                p.deny = Deny::None, p.text.clear(), c.pack.clear();
                uint32_t next = s_.next_id;
                add_pile(c, at, {{item::Cord, l.cord}}, next);
            }
            p.ticks = 30, p.wake = {l.a, l.b};
            return p;
        }
        case Do::Untie:
            if (!tied_) return no(Deny::NotNeeded, "No rope is tied");
            return p;
        case Do::BuildFire:
        case Do::FeedFire:
        case Do::Light:
        case Do::Cook:
        case Do::TakeFood:
        case Do::Dismantle: plan_fire(o, p); return p;
        case Do::Limb:
        case Do::Halve:
        case Do::Saw:
        case Do::Split:
        case Do::Mill:
        case Do::PackLog:
        case Do::Shoulder:
        case Do::PutDown:
        case Do::Pull: plan_wood(o, p); return p;
        case Do::Place:
        case Do::Remove: plan_frame(o, p); return p;
        default: return no(Deny::BadOrder, "That is not possible");
    }
}

void Field::plan_fire(const Order& o, Plan& p) const {
    const FieldRules& r = cfg_.rules;
    Change& c = p.change;
    auto no = [&](Deny d, const char* t) { p.deny = d, p.text = t; };
    const int32_t want = std::max(1, o.count);
    if (o.what == Do::BuildFire) {
        const DVec3 at = on_ground(world_, o.at.x, o.at.z);
        if (!in_reach(at, r.reach_m + .6, p)) return;
        for (auto& tree:s_.planted)
            if (flat_length(at-metres(tree.at))<2) return no(Deny::BadSite,"Too close to a planted tree");
        std::vector<Fire> others;
        for (const auto& [id, f] : s_.fires) others.push_back(f);
        switch (check_fire_site(world_, r.fire, at, others)) {
            case FireSite::Ok: break;
            case FireSite::Wet: return no(Deny::BadSite, "The ground is too wet here");
            case FireSite::Steep: return no(Deny::BadSite, "The ground is too steep here");
            case FireSite::TreeTooClose: return no(Deny::BadSite, "Too close to a tree");
            case FireSite::FireTooClose: return no(Deny::BadSite, "Too close to another fire");
            case FireSite::RockInTheWay: return no(Deny::BadSite, "A rock is in the way");
        }
        if ((int)s_.fires.size() >= r.max_fires) return no(Deny::BadSite, "Clear an old fire ring first");
        Fire f;
        f.id = s_.next_id, f.at = spot(at), f.stones = r.fire.ring_stones;
        f.fuel_mg = (int64_t)r.fire.kindling * fuel_g(item::Stick) * 1000;
        c.fires = {f};
        c.pack = {{item::Stone, -r.fire.ring_stones}, {item::Stick, -r.fire.kindling}};
        p.ticks = r.fire.build_ticks;
        p.made = f.id;
        afford({{item::Stone, r.fire.ring_stones}, {item::Stick, r.fire.kindling}}, p);
        return;
    }
    auto it = s_.fires.find((uint32_t)o.target);
    if (it == s_.fires.end() || o.target > UINT32_MAX) return no(Deny::NothingThere, "There is no fire here");
    Fire f = it->second;
    if (!in_reach(metres(f.at), r.reach_m, p)) return;
    switch (o.what) {
        case Do::FeedFire: {
            const int64_t unit = fuel_g(o.item) * 1000LL, room = r.fire.max_fuel_g * 1000LL - f.fuel_mg;
            if (!unit) return no(Deny::BadOrder, "That does not burn");
            if (room < unit) return no(Deny::NotNeeded, "The fire can hold no more");
            if (!afford({{o.item, 1}}, p)) return;
            c.item = o.item;
            c.count = (int32_t)std::min({(int64_t)want, room / unit, count_of(s_.pack, o.item)});
            c.pack = {{o.item, -c.count}};
            f.fuel_mg += c.count * unit;
            if (!f.lit && f.embers > 0 && f.wet < r.fire.too_wet) f.lit = true, f.heat = std::max(f.heat, 120);
            p.ticks = std::min(90, 15 * c.count + 15);
            break;
        }
        case Do::Light:
            if (f.lit) return no(Deny::NotNeeded, "It is already burning");
            if (!f.fuel_mg) return no(Deny::Missing, "It needs fuel first");
            if (f.wet >= r.fire.too_wet) return no(Deny::TooWet, "The wood is too wet to light");
            p.ticks = r.fire.light_ticks;
            if (f.embers > 0) {
                p.ticks = 60;  // blown back to life
            } else {
                if (!afford({{item::Tinder, r.fire.tinder}}, p)) return;
                if (!count_of(s_.pack, item::FireDrill)) return no(Deny::NeedsTool, "Needs a fire drill");
                c.pack = {{item::Tinder, -r.fire.tinder}};
            }
            f.lit = true, f.heat = std::max(f.heat, 60);
            break;
        case Do::Cook: {
            const Recipe* recipe = find_recipe(o.recipe);
            if (!recipe || recipe->station != Station::Fire) return no(Deny::BadOrder, "That cannot be cooked");
            auto free = std::find_if(f.cooking.begin(), f.cooking.end(), [](const CookPlace& q) { return !q.recipe; });
            if (free == f.cooking.end()) return no(Deny::BadSite, "The fire has no free place");
            c.recipe = o.recipe;
            c.pack = {{recipe->in[0].item, -1}};
            if (!afford(recipe->in, p)) return;
            if (!f.lit) return no(Deny::NotLit, "Light the fire first");
            *free = {o.recipe, 0};
            p.ticks = 30;
            break;
        }
        case Do::TakeFood: {
            if (o.count >= kCookPlaces || !f.cooking[(size_t)o.count].recipe) return no(Deny::NothingThere, "Nothing is on that place");
            CookPlace& q = f.cooking[(size_t)o.count];
            const Recipe* recipe = find_recipe(q.recipe);
            c.recipe = q.recipe;
            c.pack = {{(cooked(q) ? recipe->out : recipe->in)[0].item, 1}};
            q = {};
            p.ticks = 20;
            if (!carry(p)) return;
            break;
        }
        default: {  // Dismantle
            if (f.lit) return no(Deny::StillBurning, "Let it burn out first");
            for (const CookPlace& q : f.cooking)
                if (q.recipe) return no(Deny::StillBurning, "Take the food off first");
            c.fires_gone = {f.id};
            c.pack = {{item::Stone, f.stones}};
            p.ticks = 120;
            if (!carry(p)) {
                p.deny = Deny::None, p.text.clear(), c.pack.clear();
                uint32_t id = s_.next_id;
                add_pile(c, metres(f.at), {{item::Stone, f.stones}}, id);
            }
            return;
        }
    }
    c.fires = {f};
}

void Field::plan_wood(const Order& o, Plan& p) const {
    const FieldRules& r = cfg_.rules;
    Change& c = p.change;
    auto no = [&](Deny d, std::string t) { p.deny = d, p.text = std::move(t); };
    auto it = s_.logs.find((uint32_t)o.target);
    if (it == s_.logs.end() || o.target > UINT32_MAX) return no(Deny::NothingThere, "There is no wood there");
    Log l = it->second;
    const bool carried = l.where == Where::Shoulder || l.where == Where::Pack;
    if (carried != (o.what == Do::PutDown)) return carried ? no(Deny::HandsFull, "Put it down first") : no(Deny::NotNeeded, "It is already down");
    if (lashed(l.id)) return no(Deny::Blocked, "Untie it from the other piece first");
    const DVec3 a = metres(l.a), b = metres(l.b), mid = lerp3(a, b, .5);
    if (!carried) {
        double u;
        point_gap(who_.feet + DVec3{0, .5, 0}, a, b, u);
        if (l.where == Where::Hung) u = 0;  // only the butt can be reached
        if (!in_reach(lerp3(a, b, u), r.reach_m + l.timber.a_mm * .0005, p)) return;
        if (!still(l.id)) return no(Deny::Blocked, "Wait until it lies still");
        if (covered(l)) return no(Deny::Blocked,"Take the board on top first");
    }
    if (o.what == Do::Saw) return plan_cut(o, l, p);
    if (l.where == Where::Hung && o.what != Do::Pull) return no(Deny::Blocked, "Get it down first");
    if (l.branches_cm3 && o.what != Do::Limb && o.what != Do::Pull) return no(Deny::NotLimbed, "Cut the branches off first");
    uint32_t id = s_.next_id;
    const ItemId axe = first_owned(s_.pack, {item::Axe, item::StoneAxe});
    switch (o.what) {
        case Do::Limb: {
            if (!l.branches_cm3) return no(Deny::NotNeeded, "It has no branches left");
            if (!axe) return no(Deny::NeedsTool, "Needs an axe");
            const int32_t n = (int32_t)std::min<int64_t>(r.sticks_per_stem, l.branches_cm3 / r.stick_cm3);
            c.wood_waste = l.branches_cm3 - (int64_t)n * r.stick_cm3;
            l.branches_cm3 = 0, l.crown_mm = 0;
            c.logs = {l};
            if (n) add_pile(c, mid, {{item::Stick, n}}, id);
            in_strokes(p, l, Do::Limb, 0, strokes_for(Work::Limb, l.timber, 0, n, axe == item::StoneAxe), axe);
            p.wake = {l.id};
            return;
        }
        case Do::Halve: {
            if (!axe) return no(Deny::NeedsTool,"Needs an axe");
            if (l.timber.shape!=Shape::Round && l.timber.shape!=Shape::HalfRound) return no(Deny::BadOrder,"Choose a round or half log");
            if ((int)s_.logs.size()>=r.max_logs) return no(Deny::BadSite,"Clear some loose timber first");
            const auto dir=normalize(flattened(b-a));
            DVec3 side{-dir.z,0,dir.x};
            int32_t turn=std::clamp(o.mm[1],-90,90);  // how far the split leans over from upright
            if (const Mark* begun=mark_on(s_,l.id,Do::Halve,turn,180)) turn=begun->at;
            for (double sign:{-1.,1.}) {
                Log half=l;
                half.id=id++;
                half.timber.id=new_id(o.request,half.id);
                half.timber.shape=l.timber.shape==Shape::Round?Shape::HalfRound:Shape::QuarterRound;
                half.timber.volume_cm3/=2;
                // Quarter centres sit inside the width previously occupied by
                // each half. Splitting both sides must not put two at centre.
                double offset=l.timber.a_mm*.0005+.045;
                if (half.timber.shape==Shape::QuarterRound) offset*=.5;
                // Split upright, the halves open to both sides. Split flat, the lower
                // one stays and the upper one comes to lie next to it.
                lay(world_,half,a+side*((sign+std::sin(deg2rad(turn)))*offset),dir);
                c.logs.push_back(half);
            }
            c.logs_gone={l.id};
            c.wood_waste=l.timber.volume_cm3%2;
            p.made=c.logs[0].id;
            in_strokes(p,l,Do::Halve,turn,strokes_for(Work::Cleave,l.timber,section_cm2(l.timber),2,axe==item::StoneAxe),axe);
            return;
        }
        case Do::Split: {
            if (l.timber.length_mm > r.pack.max_length_mm) return no(Deny::TooLong, "Cut it into shorter lengths first");
            if (!axe) return no(Deny::NeedsTool, "Needs an axe");
            const int64_t n = l.timber.volume_cm3 / r.billet_cm3;
            if (n < 1) return no(Deny::TooSmall, "It is too thin to split");
            c.logs_gone = {l.id};
            c.wood_waste = l.timber.volume_cm3 - n * r.billet_cm3;
            add_pile(c, mid, {{item::Firewood, n}}, id);
            in_strokes(p, l, Do::Split, 0, strokes_for(Work::Firewood, l.timber, section_cm2(l.timber), n, axe == item::StoneAxe), axe);
            return;
        }
        case Do::Mill: {
            if (!count_of(s_.pack, item::Saw)) return no(Deny::NeedsTool, "Needs a saw");
            if (l.timber.shape == Shape::Sawn) return no(Deny::BadOrder,"It is already sawn to size");
            std::vector<Cut> all;
            if (!o.mm[0] && !o.mm[1] && !o.mm[2]) {
                // Rip from the flat face outwards. Each course must fit inside the
                // debarked small end including the saw kerf between boards.
                const auto& t=l.timber;
                const int radius=t.b_mm/2-r.saw.bark_mm, kerf=r.saw.kerf_mm;
                if (t.length_mm<r.saw.min_log_mm) return no(Deny::TooSmall,"Choose a longer section");
                const int thickness=std::max(1,r.plank_mm);
                for (int y=thickness+(t.shape==Shape::Round?(kerf+1)/2:0);y<radius && all.size()<64;y+=thickness+kerf) {
                    const int span=int(std::sqrt(double(radius)*radius-double(y)*y))*(t.shape==Shape::QuarterRound?1:2);
                    int n=(span+kerf)/std::max(1,r.plank_width_mm+kerf)+1;
                    if (span<=r.plank_width_mm) n=1;
                    int width=(span-(n-1)*kerf)/n;
                    if (width<thickness) break;
                    Cut q;
                    q.length_mm=t.length_mm; q.width_mm=width; q.thickness_mm=thickness;
                    q.volume_cm3=int64_t(t.length_mm)*width*thickness/1000;
                    all.insert(all.end(),n*(t.shape==Shape::Round?2:1),q);
                }
                if (all.empty()) return no(Deny::TooSmall,"Crosscut the thin end first");
                if (all.size()>64) return no(Deny::BadOrder,"Split lengthwise first");
            } else {
                if (l.timber.shape!=Shape::Round) return no(Deny::BadOrder,"Use the plank cut on split timber");
                Part part;
                part.count = std::max(1, o.count), part.length_mm = o.mm[0], part.width_mm = o.mm[1], part.thickness_mm = o.mm[2];
                std::string err;
                if (part.count > 64 || !check_bill({part}, r.saw, err)) return no(Deny::BadOrder, "That size cannot be sawn");
                const CutPlan cut = plan_cuts({part}, r.saw, {l.timber});
                if (!cut.complete || cut.parts.empty()) return no(Deny::TooSmall, "This log is too small for that");
                all = cut.parts;
                all.insert(all.end(), cut.offcuts.begin(), cut.offcuts.end());
            }
            c.logs_gone = {l.id};
            if (s_.logs.size() + all.size() > (size_t)r.max_logs) return no(Deny::BadSite, "There is too much loose wood about");
            int64_t kept = 0;
            for (const Cut& q : all) kept += q.volume_cm3;
            c.wood_waste = l.timber.volume_cm3 - kept;
            if (!lay_boards(l, all, p)) return no(Deny::BadSite, "There is no clear ground here to lay the boards. Move the log first");
            in_strokes(p, l, Do::Mill, o.mm[1], strokes_for(Work::Boards, l.timber, section_cm2(l.timber), (int64_t)all.size(), false), item::Saw);
            p.made = c.logs[0].id;
            return;
        }
        case Do::PackLog:
            if (l.timber.length_mm > r.pack.max_length_mm) return no(Deny::TooLong, "Too long for the pack. Cut it shorter, carry it or drag it");
            if (r.freight && l.timber.shape!=Shape::QuarterRound) return no(Deny::TooHeavy,"Only short quarter logs fit in the pack");
            l.where = Where::Pack;
            c.logs = {l};
            p.ticks = 45;
            carry(p, {timber_g(l.timber, r), l.timber.volume_cm3, 0, 0});
            return;
        case Do::Shoulder: {
            const Handling h = handle(l);
            if (h.grip != Grip::Carry)
                return no(Deny::TooHeavy, std::to_string(std::lround(h.mass_kg)) + " kg is too much to carry. " +
                                              (h.grip == Grip::Drag ? "Drag it by one end, or cut it smaller" : "Use a rope or cut it smaller"));
            l.where = Where::Shoulder;
            c.logs = {l};
            p.ticks = 25 + (int32_t)(45 * h.effort);
            p.tire = (int32_t)(500 * h.effort);
            return;
        }
        case Do::PutDown: {
            if (o.other) {
                auto base = s_.logs.find(o.other);
                if (base == s_.logs.end() || base->second.where != Where::Ground) return no(Deny::NothingThere, "There is no wood there");
                if (base->second.branches_cm3) return no(Deny::NotLimbed, "Cut the branches off that one first");
                if (!still(o.other)) return no(Deny::Blocked, "Wait until it lies still");
                if (!stack_on(base->second, o.at, l)) return no(Deny::BadSite, "There is no room for it there");
                double u;
                point_gap(who_.feet + DVec3{0, .5, 0}, metres(l.a), metres(l.b), u);
                if (!in_reach(lerp3(metres(l.a), metres(l.b), u), r.reach_m + .6, p)) return;
                c.logs = {l};
                p.ticks = 40;
                // A piece lowered by hand onto firm level ground is already
                // at rest. Run the solver for slopes, hollows and upper tiers.
                auto planted = [&](Spot end, double radius) {
                    const auto q = metres(end);
                    return std::abs(q.y - radius - world_.ground(q.x, q.z)) < .001 &&
                           ground_normal(world_, q.x, q.z).y > .999;
                };
                const auto [butt, tip] = end_radii(l.timber);
                if (!planted(l.a, butt) || !planted(l.b, tip)) p.wake = {l.id};
                return;
            }
            if (!in_reach(on_ground(world_, o.at.x, o.at.z), r.reach_m + .6, p)) return;
            if (world_.habitat(o.at.x, o.at.z).water >= kWaterEdge) return no(Deny::BadSite, "Not into the water");
            const DVec3 dir = flat_length(o.dir) > 1e-6 ? normalize(flattened(o.dir)) : DVec3{1, 0, 0};
            lay(world_, l, o.at - dir * (l.timber.length_mm * .0005), dir);
            c.logs = {l};
            p.ticks = 30;
            p.wake = {l.id};
            return;
        }
        default: {  // Pull
            if (l.where != Where::Hung) return no(Deny::NotNeeded, "It is already down");
            if (!afford({{item::Rope, 1}}, p)) return;
            const Stem s = stem_of(l);
            const Fall hung = hanging(l);
            if (pull_force(s, r.fall, hung) > strength(r.haul, energy()) * r.pull_brace)
                return no(Deny::TooHeavy, "It will not move. Cut a length off the butt, or fell the tree that holds it");
            const Fall f = pull_butt(world_, s, r.fall, hung, r.pull_mm * .001);
            hang(l, f);
            c.logs = {l};
            p.ticks = 150;
            if (f.end == FallEnd::Ground) p.fall = f;
            return;
        }
    }
}

void Field::plan_cut(const Order& o, const Log& l, Plan& p) const {
    const FieldRules& r = cfg_.rules;
    Change& c = p.change;
    auto no = [&](Deny d, const char* t) { p.deny = d, p.text = t; };
    // Across the grain is the saw's work. An axe splits along it.
    if (!count_of(s_.pack, item::Saw) || (o.item != kEmptyHands && o.item != item::Saw)) return no(Deny::NeedsTool, "Cut across the grain with a saw");
    const int32_t kerf = r.saw_kerf_mm, len = l.timber.length_mm;
    const Mark* begun = mark_on(s_, l.id, Do::Saw, o.mm[0], r.mark_mm);
    const int32_t x = begun ? begun->at : o.mm[0];
    if (x < r.min_cut_mm || len - x - kerf < r.min_cut_mm) return no(Deny::TooSmall, "Cut further from the end");
    if ((int)s_.logs.size() >= r.max_logs) return no(Deny::BadSite, "There is too much loose wood about");
    const Timber& t = l.timber;
    const bool round = t.shape != Shape::Sawn;
    // The diameter at a cut, rounded down so that the pieces never hold more wood than the log did.
    auto wide = [&](int32_t at) { return round ? t.a_mm - (int32_t)(((int64_t)(t.a_mm - t.b_mm) * at + len - 1) / len) : t.a_mm; };
    Log low = l, high = l;
    low.id = s_.next_id, high.id = s_.next_id + 1;
    auto shape = [&](Log& q, int32_t from, int32_t to) {
        Timber& n = q.timber;
        n.id = new_id(o.request, q.id);
        n.length_mm = to - from;
        if (round) {
            if (t.shape==Shape::Round) n.log = n.id;
            n.a_mm = wide(from), n.b_mm = wide(to);
            n.volume_cm3 = frustum_cm3(n.length_mm, n.a_mm, n.b_mm)/(t.shape==Shape::HalfRound?2:t.shape==Shape::QuarterRound?4:1);
        } else {
            n.volume_cm3 = (int64_t)n.length_mm * n.a_mm * n.b_mm / 1000;
        }
    };
    shape(low, 0, x);
    shape(high, x + kerf, len);
    // Branches sit on the upper 65 percent and stay with the piece they grow on.
    const int64_t crown_from = len * 35LL / 100;
    low.branches_cm3 = x <= crown_from ? 0 : l.branches_cm3 * (x - crown_from) / (len - crown_from);
    high.branches_cm3 = l.branches_cm3 - low.branches_cm3;
    if (!low.branches_cm3) low.crown_mm = 0;
    const DVec3 a = metres(l.a), b = metres(l.b);
    if (l.where == Where::Hung) {
        Stem s = stem_of(l);
        const Fall f = cut_butt(world_, s, r.fall, hanging(l), (x + kerf) * .001);
        hang(high, f);
        lay(world_, low, a, b - a);
        if (f.end == FallEnd::Ground) p.fall = f;
    } else {
        low.b = spot(lerp3(a, b, (double)x / len));
        high.a = spot(lerp3(a, b, (double)(x + kerf) / len));
        p.wake = {low.id, high.id};
    }
    c.logs_gone = {l.id};
    c.logs = {low, high};
    c.wood_waste = t.volume_cm3 - low.timber.volume_cm3 - high.timber.volume_cm3;
    in_strokes(p, l, Do::Saw, x, strokes_for(Work::Crosscut, t, section_cm2(t, x), 0, false), item::Saw);
    p.at = lerp3(a, b, (double)x / len) + DVec3{0, wide(x) * .0005, 0};
    p.made = low.id;
}

void Field::in_strokes(Plan& p, const Log& l, Do cut, int32_t at, int32_t strokes, ItemId tool) const {
    const StrokeRules& r = cfg_.rules.stroke;
    const Mark* begun = mark_on(s_, l.id, cut, at);
    p.strokes = strokes;
    p.mark = begun ? *begun : Mark{l.id, cut, at, 0};
    p.tool = tool;
    p.ticks = tool == item::Saw ? r.saw_ticks : r.axe_ticks;
    p.tire = tool == item::Saw ? r.saw_energy : r.axe_energy;
    p.at = lerp3(metres(l.a), metres(l.b), .5);
}

// Reserve a padded rectangle for a whole batch from the mill. For a single
// carried piece use its actual tapered footprint, including at the narrow tip.
bool Field::clear_strip(const DVec3& a, const DVec3& b, double half, uint32_t but, const std::vector<Log>& also) const {
    const DVec3 mid = lerp3(a, b, .5);
    const double len = length(flattened(b - a)), reach = len / 2 + half + 1;
    if (!world_.ready(mid.x, mid.z, reach)) return false;
    double u;
    auto near = [&](const DVec3& p, double gap) { return point_gap(flattened(p), flattened(a), flattened(b), u) < half + gap; };
    for (int i = 0, n = std::max(2, (int)std::ceil(len / .5)); i <= n; ++i) {
        const DVec3 p = lerp3(a, b, double(i) / n);
        if (world_.habitat(p.x, p.z).water >= kWaterEdge) return false;
    }
    for (const Trunk& t : world_.trunks(mid.x, mid.z, reach + 1)) if (near(t.foot, t.radius + .05)) return false;
    for (const Boulder& k : world_.boulders(mid.x, mid.z, reach + 2)) if (near(k.centre, k.radius + .05)) return false;
    for (const Stump& k : world_.stumps(mid.x, mid.z, reach + 1)) if (near(k.foot, k.radius + .05)) return false;
    for (const auto& [id, f] : s_.fires) if (near(metres(f.at), .7)) return false;
    for (const auto& [id, p] : s_.piles) if (near(metres(p.at), .25)) return false;
    for (const Sapling& t : s_.planted) if (near(metres(t.at), .4)) return false;
    if (near(who_.feet, .25)) return false;
    const Log& strip_source = s_.logs.at(but);
    LogBody strip = body_of(strip_source);
    if (strip_source.where == Where::Ground) {
        strip.ra = strip.rb = .1;
        strip.half_width = half + .02;
    }
    strip.a = a, strip.b = b;
    auto taken = [&](const Log& l) { return l.where == Where::Ground && timber_lift(strip, body_of(l)) > -1.5; };  // over or under it
    for (const auto& [id, l] : s_.logs) if (id != but && taken(l)) return false;
    for (const Log& l : also) if (taken(l)) return false;
    for (const auto& [id, m] : s_.members) {
        double v;
        if (std::min(m.a.y, m.b.y) * .001 < mid.y + 1.5 &&
            segment_gap(flattened(metres(m.a)), flattened(metres(m.b)), flattened(a), flattened(b), u, v) < half + m.timber.a_mm * .0005 + .05) return false;
    }
    return true;
}

// Boards of one size go on one stack, in line with the log they came from: side by side, then on top of each
// other with the widest at the bottom. The log leaves its own place free, so that is tried first, then the
// ground beside it. Every board keeps its own pose, and the top one of each column is free to take.
bool Field::lay_boards(const Log& from, const std::vector<Cut>& cuts, Plan& p) const {
    const FieldRules& r = cfg_.rules;
    const DVec3 a = metres(from.a), dir = normalize(flattened(metres(from.b) - a)), across{-dir.z, 0, dir.x};
    std::map<std::pair<int32_t, int32_t>, std::vector<size_t>> stacks;  // by thickness and length, heavy pieces first
    for (size_t i = 0; i < cuts.size(); ++i) stacks[{-cuts[i].thickness_mm, -cuts[i].length_mm}].push_back(i);
    std::vector<Log> laid(cuts.size()), done;
    for (auto& [size, list] : stacks) {
        std::stable_sort(list.begin(), list.end(), [&](size_t x, size_t y) { return cuts[x].width_mm > cuts[y].width_mm; });
        const double lane = cuts[list[0]].width_mm * .001 + .03, len = cuts[list[0]].length_mm * .001;
        const int n = (int)list.size();
        // Stack even small batches of boards in two courses. Keep structural
        // stock side by side where possible so each post can be lifted directly.
        const int columns = cuts[list[0]].thickness_mm == r.plank_mm ? n / 2 : n;
        const int lanes = std::max({1, std::min(columns, int(r.stack_width_m / lane)), (n + r.stack_layers - 1) / r.stack_layers});
        const double half = lanes * lane / 2;
        double best = 1e9;
        DVec3 site;
        for (int i = 0; i <= (int)(r.stack_away_m / .2); ++i)
            for (double sign : {1., -1.})
                for (double shift : {0., .6, -.6, 1.2, -1.2}) {
                    const double side = i * .2 * sign;
                    const DVec3 near = a + across * side + dir * shift, far = near + dir * len;
                    const double cost = std::abs(side) + .5 * std::abs(shift);
                    if (cost >= best || (i == 0 && sign < 0)) continue;
                    const DVec3 g = on_ground(world_, near.x, near.z), h = on_ground(world_, far.x, far.z);
                    double rough = 0;  // hollows and humps under it, and a slope it could slide on
                    for (int k = 0, m = std::max(2, (int)std::ceil(len / .5)); k <= m; ++k) {
                        const DVec3 q = lerp3(g, h, (double)k / m);
                        rough = std::max(rough, std::abs(world_.ground(q.x, q.z) - q.y) * 4);
                        rough = std::max(rough, (.95 - ground_normal(world_, q.x, q.z).y) * 20);
                    }
                    if (cost + rough >= best || !clear_strip(g, h, half, from.id, done)) continue;
                    best = cost + rough;
                    site = near;
                }
        if (best > 1e8) return false;
        std::vector<Log> foot((size_t)lanes);
        std::vector<int32_t> high((size_t)lanes, 0);
        for (int k = 0; k < n; ++k) {
            const Cut& q = cuts[list[(size_t)k]];
            const size_t col = (size_t)(k % lanes);
            Log& l = laid[list[(size_t)k]];
            l.timber = {{}, Shape::Sawn, from.timber.tree, from.timber.log, from.timber.species, q.length_mm, q.width_mm, q.thickness_mm, q.volume_cm3};
            if (k < lanes) {
                lay(world_, l, site + across * ((k + .5) * lane - half), dir);
                foot[col] = l;
            } else {
                l.a = foot[col].a, l.b = foot[col].b;
                l.a.y += high[col], l.b.y += high[col];
            }
            high[col] += q.thickness_mm;
            done.push_back(l);
        }
    }
    uint32_t id = s_.next_id;
    for (Log& l : laid) l.id = id++, l.timber.id = new_id(p.change.request, l.id);
    p.change.logs = std::move(laid);
    return true;
}

// Where a carried piece goes when it is put with other timber that lies the same way: in the hollow between two
// round pieces, flat on top of a sawn or split one, or beside one on the ground. The free place nearest to `at`.
bool Field::stack_on(const Log& base, const DVec3& at, Log& l) const {
    const DVec3 a0 = metres(base.a), b0 = metres(base.b);
    if (length(flattened(b0 - a0)) < .05) return false;
    const DVec3 along = normalize(flattened(b0 - a0)), across{-along.z, 0, along.x};
    const double half = l.timber.length_mm * .0005, high = cfg_.rules.stack_high_m;
    // Short rounds can be laid alongside the end in reach of the player.
    const double slide = std::max(0., flat_length(b0 - a0) * .5 - half);
    const auto centre = lerp3(a0, b0, .5);
    const auto mid = centre + along * std::clamp(dot(at - centre, along), -slide, slide);
    const LogBody piece = body_of(l);
    auto wide = [](const LogBody& b, double u) { return b.half_width > 0 ? b.half_width : b.radius(u); };
    // Every piece in line with it, in section at both ends of the new one.
    struct Section { double side, y, tall, wide; };
    struct Near { Section end[2]; bool flat, under; };
    std::vector<Near> row;
    for (const auto& [id, x] : s_.logs) {
        if (id == l.id || x.where != Where::Ground || x.branches_cm3 || !still(id)) continue;
        LogBody b = body_now(id);
        if (dot(b.b - b.a, along) < 0) std::swap(b.a, b.b), std::swap(b.ra, b.rb);
        const DVec3 way = b.b - b.a;
        const double len = length(way);
        if (len < .05 || dot(way, along) < .985 * len || std::abs(dot(lerp3(b.a, b.b, .5) - mid, across)) > 2) continue;
        const double from = dot(b.a - mid, along), to = dot(b.b - mid, along);
        if (to < -half + .02 || from > half - .02) continue;
        Near n{{}, b.half_width > 0, from < -.3 * half && to > .3 * half};  // long enough to carry it
        for (int e = 0; e < 2; ++e) {
            const double u = ((e ? half : -half) - from) / (to - from), held = std::clamp(u, 0., 1.);
            const DVec3 p = b.a + way * u;
            n.end[e] = {dot(p - mid, across), p.y, b.radius(held), wide(b, held)};
        }
        row.push_back(n);
    }
    double best = 1e9;
    Log found;
    auto offer = [&](const DVec3& a, const DVec3& b, bool ground) {
        double u;
        const double cost = point_gap(at, a, b, u);
        if (cost >= best || cost > 1.0) return;
        Log x = l;
        if (ground) {
            lay(world_, x, a, b - a);
            if (!clear_strip(metres(x.a), metres(x.b), std::max(wide(piece, 0), wide(piece, 1)), l.id, {})) return;
        } else {
            x.where = Where::Ground, x.holder = 0, x.held_mm = 0;
            const DVec3 c = lerp3(a, b, .5);
            // Sections were sampled horizontally. Keep the true length on a
            // sloping stack, or a returned board overhangs and ceases to cover
            // the one below it.
            const auto extent = normalize(b - a) * half;
            x.a = spot(c - extent), x.b = spot(c + extent);
            if (!world_.ready(c.x, c.z, half + 1)) return;
            const auto laid = body_of(x);
            for (const auto& [id, other] : s_.logs) {
                if (other.where != Where::Ground || id == l.id) continue;
                const auto obstacle = body_now(id);
                if (timber_lift(laid, obstacle) > .004 && timber_lift(obstacle, laid) > .004) return;
            }
            for (const auto& stump : world_.stumps(c.x, c.z, half + 1))
                if (point_gap(flattened(stump.foot), flattened(a), flattened(b), u) < stump.radius + wide(piece, u)) return;
            for (const auto& rock : world_.boulders(c.x, c.z, half + 2))
                if (point_gap(rock.centre, a, b, u) < rock.radius + wide(piece, u)) return;
            for (const Trunk& t : world_.trunks(c.x, c.z, half + 1))
                if (point_gap(flattened(t.foot), flattened(a), flattened(b), u) < t.radius + wide(piece, u) + .02) return;
            for (const auto& [id, m] : s_.members) {
                double v;
                if (segment_gap(a, b, metres(m.a), metres(m.b), u, v) < piece.radius(u) + m.timber.a_mm * .0005) return;
            }
        }
        best = cost, found = x;
    };
    auto point = [&](int e, double side, double y) { return flattened(mid + along * (e ? half : -half) + across * side) + DVec3{0, y, 0}; };
    auto raised = [&](const double side[2], const double y[2], const Near* i, const Near* j) {
        for (int e = 0; e < 2; ++e) {
            const double tall = piece.radius(e), broad = wide(piece, e);
            const DVec3 p = point(e, side[e], y[e]);
            const double floor = world_.ground(p.x, p.z);
            if (y[e] + tall > floor + high || y[e] - tall < floor - .02) return;
            for (const Near& k : row) {
                if (&k == i || &k == j) continue;
                const double ds = std::abs(side[e] - k.end[e].side), dy = std::abs(y[e] - k.end[e].y);
                if (k.flat || piece.half_width > 0 ? ds < broad + k.end[e].wide - .003 && dy < tall + k.end[e].tall - .003 : std::hypot(ds, dy) < tall + k.end[e].tall - .004) return;
            }
        }
        offer(point(0, side[0], y[0]), point(1, side[1], y[1]), false);
    };
    for (size_t i = 0; i < row.size(); ++i) {
        const Near& n = row[i];
        for (double sign : {-1., 1.}) {
            // Follow the taper without fanning the row out. Keep the thick
            // end clear and leave extra air at the tip on strongly tapered poles.
            const double clearance = piece.half_width > 0 || n.flat ? .03 : .008;
            const double span[] = {n.end[0].wide + wide(piece, 0), n.end[1].wide + wide(piece, 1)};
            const double minimum = std::max(span[0], span[1]) - 2 * half * .04;
            auto foot = [&](int e) {
                return point(e, n.end[e].side + sign * (std::max(minimum, span[e]) + clearance), 0);
            };
            const DVec3 a = foot(0), b = foot(1);
            offer(on_ground(world_, a.x, a.z) + DVec3{0, piece.ra, 0}, on_ground(world_, b.x, b.z) + DVec3{0, piece.rb, 0}, true);
        }
        if (n.flat && n.under && piece.half_width > 0 && piece.half_width < 1.6 * n.end[0].wide) {
            const double side[2]{n.end[0].side, n.end[1].side}, y[2]{n.end[0].y + n.end[0].tall + piece.ra, n.end[1].y + n.end[1].tall + piece.rb};
            raised(side, y, &n, nullptr);
        }
        if (n.flat || piece.half_width > 0) continue;
        for (size_t j = i + 1; j < row.size(); ++j) {
            const Near& m = row[j];
            if (m.flat || !n.under || !m.under) continue;
            double side[2], y[2];
            bool held = true;
            for (int e = 0; e < 2 && held; ++e) {
                const double ds = m.end[e].side - n.end[e].side, dy = m.end[e].y - n.end[e].y, d = std::hypot(ds, dy);
                const double p = n.end[e].tall + piece.radius(e), q = m.end[e].tall + piece.radius(e);
                held = d > 1e-6 && d < p + q && d > std::abs(p - q);
                if (!held) break;
                const double f = (d * d + p * p - q * q) / (2 * d), h = std::sqrt(std::max(0., p * p - f * f)), s = ds < 0 ? -1 : 1;
                side[e] = n.end[e].side + (ds * f - s * dy * h) / d, y[e] = n.end[e].y + (dy * f + s * ds * h) / d;
                const double left = side[e] - n.end[e].side, right = m.end[e].side - side[e];  // one on either side, and neither too low
                held = left * right > 0 && std::min(std::abs(left) / p, std::abs(right) / q) > .12 && std::min((y[e] - n.end[e].y) / p, (y[e] - m.end[e].y) / q) > .25;
            }
            if (held) raised(side, y, &n, &m);
        }
    }
    if (best > 1e8) return false;
    l = found;
    return true;
}

std::vector<Member> Field::frame() const {
    std::vector<Member> m;
    for (const auto& [id, x] : s_.members) m.push_back(x);
    return m;
}

void Field::drop_members(const std::vector<uint32_t>& ids, Change& c) const {
    for (uint32_t id : ids) {
        const Member& m = s_.members.at(id);
        const DVec3 a = metres(m.a), b = metres(m.b);
        Log l;
        l.id = id, l.timber = m.timber;
        lay(world_, l, a, b - a);
        c.members_gone.push_back(id);
        c.logs.push_back(l);
    }
}

void Field::plan_frame(const Order& o, Plan& p) const {
    const FieldRules& r = cfg_.rules;
    Change& c = p.change;
    auto no = [&](Deny d, std::string t) { p.deny = d, p.text = std::move(t); };
    auto reach_piece = [&](const Spot& a, const Spot& b) {
        double u;
        point_gap(who_.feet + DVec3{0, 1, 0}, metres(a), metres(b), u);
        return in_reach(lerp3(metres(a), metres(b), u), r.frame.reach_m, p);
    };
    if (o.what == Do::Place) {
        auto it = s_.logs.find((uint32_t)o.target);
        if (it == s_.logs.end() || o.target > UINT32_MAX) return no(Deny::NothingThere, "Choose a piece of wood");
        const Log& l = it->second;
        if (l.where == Where::Hung) return no(Deny::Blocked, "Get it down first");
        if (l.branches_cm3) return no(Deny::NotLimbed, "Cut the branches off first");
        if (shouldered() && l.where != Where::Shoulder) return no(Deny::HandsFull, "Put the log down first");
        if (lashed(l.id)) return no(Deny::Blocked, "Untie it from the other piece first");
        if (r.freight && l.where==Where::Ground) return no(Deny::HandsFull,"Lift the piece first");
        if (l.where == Where::Ground && (!reach_piece(l.a, l.b) || !still(l.id))) {
            if (p.deny == Deny::None) no(Deny::Blocked, "Wait until it lies still");
            return;
        }
        const Placement place = propose(world_, r.frame, frame(), l.timber, o.at, o.dir);
        if (!place.fits) return no(Deny::NoFit, place.why);
        if (!reach_piece(place.a, place.b)) return;
        c.members = {{l.id, l.timber, place.a, place.b, place.cord}};
        c.logs_gone = {l.id};
        if (place.cord) c.pack = {{item::Cord, -place.cord}};
        // Only lashed joints take time. A beam on rough ground touches it in many places.
        p.ticks = std::min(300, 120 + 30 * place.cord);
        p.made = l.id;
        afford({{item::Cord, place.cord}}, p);
        return;
    }
    auto it = s_.members.find((uint32_t)o.target);
    if (it == s_.members.end() || o.target > UINT32_MAX) return no(Deny::NothingThere, "There is nothing to take down");
    if (!reach_piece(it->second.a, it->second.b)) return;
    std::vector<uint32_t> ids = would_fall(world_, r.frame, frame(), it->first);
    if (!ids.empty() && !o.force)
        return no(Deny::HoldsOthers, ids.size() == 1 ? "Another piece rests on it" : std::to_string(ids.size()) + " other pieces rest on it");
    ids.insert(ids.begin(), it->first);
    drop_members(ids, c);
    int64_t cord = 0;
    for (uint32_t id : ids) cord += s_.members.at(id).cord;
    if (cord) {
        c.pack = {{item::Cord, cord}};
        if (!carry(p)) {
            p.deny = Deny::None, p.text.clear(), c.pack.clear();
            uint32_t next = s_.next_id;
            add_pile(c, metres(it->second.a), {{item::Cord, cord}}, next);
        }
    }
    p.ticks = 90;
    p.wake = ids;
}

Uuid Field::new_id(uint64_t request, uint32_t entity) const { return ids_.make(hash_combine(hash_combine(kIds, request), entity), tick()); }

// ---- committing ----

// Lower newly laid pieces onto any timber under them before the first
// physics step. A full penetration on spawn would act like an impulse.
void Field::bed(Change& c) const {
    if (c.what==Do::PutDown || c.what==Do::Remove || c.what==Do::Collapse ||
        c.what==Do::Mill || c.what==Do::Halve) {
        // From the ground up, whatever order they are listed in: a new stack is already in place.
        std::vector<Log*> laid;
        for (auto& piece:c.logs) laid.push_back(&piece);
        std::stable_sort(laid.begin(),laid.end(),[](const Log* x,const Log* y) { return x->a.y+x->b.y<y->a.y+y->b.y; });
        for (Log* each:laid) {
            Log& piece=*each;
            auto body=body_of(piece);
            double lift=0;
            for (const auto& [id,other]:s_.logs) {
                if (id==piece.id || other.where!=Where::Ground ||
                    std::find(c.logs_gone.begin(),c.logs_gone.end(),id)!=c.logs_gone.end()) continue;
                lift=std::max(lift,timber_lift(body,body_of(other)));
            }
            for (const Log* other:laid) {
                if (other==each) break;
                lift=std::max(lift,timber_lift(body,body_of(*other)));
            }
            const auto mm=int32_t(std::ceil(lift*1000-1e-3));
            piece.a.y+=mm;
            piece.b.y+=mm;
        }
    }
}

Deny Field::commit(Change& c) {
    bed(c);
    c.tick = tick();
    c.body = body_.state();
    c.warmth = warmth_;
    for (const auto& [id, f] : s_.fires)
        if (std::none_of(c.fires.begin(), c.fires.end(), [&](const Fire& x) { return x.id == id; }) &&
            std::find(c.fires_gone.begin(), c.fires_gone.end(), id) == c.fires_gone.end())
            c.fires.push_back(f);
    std::sort(c.fires.begin(), c.fires.end(), [](const Fire& a, const Fire& b) { return a.id < b.id; });
    const NodeLookup nodes = [this](uint64_t t, NodeKind k, uint32_t i, Node& n) { return lookup(t, k, i, n); };
    if (!check_change(cfg_.rules, nodes, s_, c, fault_)) return Deny::BadOrder;
    if (commit_ && !commit_(c)) return Deny::NotSaved;
    // When a crossing support leaves, let the upper piece fall on the next
    // step. Aligned stacks still have to be unstacked from the top.
    std::vector<uint32_t> unsupported;
    auto release=[&](uint32_t id) {
        auto it=s_.logs.find(id);
        if (it==s_.logs.end() || it->second.where!=Where::Ground) return;
        const auto base=body_of(it->second);
        for (const auto& [key,other]:s_.logs)
            if (key!=id && other.where==Where::Ground && std::abs(timber_lift(body_of(other),base))<.003)
                unsupported.push_back(key);
    };
    for (auto id:c.logs_gone) release(id);
    for (const auto& piece:c.logs) if (piece.where==Where::Shoulder || piece.where==Where::Pack) release(piece.id);
    enact(nodes, s_, c);
    for (auto id:unsupported) wake(id);
    dirty_ = false;
    save_failed_ = false;
    for (auto it = loose_.begin(); it != loose_.end();) {
        auto l = s_.logs.find(it->first);
        const bool here = l != s_.logs.end() && l->second.where == Where::Ground;
        if (!here && tied_ == it->first) tied_ = 0;
        it = here ? std::next(it) : loose_.erase(it);
    }
    return Deny::None;
}

bool Field::replay(const Change& c, std::string& err) {
    const NodeLookup nodes = [this](uint64_t t, NodeKind k, uint32_t i, Node& n) { return lookup(t, k, i, n); };
    if (!check_change(cfg_.rules, nodes, s_, c, err) || !body_.restore(c.body, err)) return false;
    enact(nodes, s_, c);
    warmth_ = c.warmth;
    seen_ = std::max({seen_, s_.last_request, c.body.last_request});
    look_up_weather();
    return true;
}

void Field::wake(uint32_t id) {  // with everything it is lashed to
    auto it = s_.logs.find(id);
    if (it == s_.logs.end() || it->second.where != Where::Ground) return;
    const auto load = lashed_to(id);
    if (load.size() == 1 && loose_.size() >= 8) return;
    for (uint32_t piece : load)
        if (!loose_.count(piece)) loose_[piece].body = body_of(s_.logs.at(piece));
}

Report Field::carry_out(Plan& p) {
    Report r{p.change.request, p.change.what, Phase::Refused, p.deny, p.text, {}, 0};
    if (p.deny != Deny::None) return r;
    r.deny = commit(p.change);
    if (r.deny != Deny::None) {
        r.text = r.deny == Deny::NotSaved ? "That could not be saved, so it did not happen" : fault_;
        return r;
    }
    r.phase = Phase::Done;
    r.items = p.change.pack;
    r.made = p.made ? p.made : !p.change.piles.empty() && !p.change.piles[0].stock.empty() ? p.change.piles[0].id : 0;
    if (p.fall) fall_ = p.fall;
    if (p.change.what == Do::Lash) let_go();  // the rope in hand became the lashing
    if (p.change.what == Do::Unlash) taut_.erase(p.change.lashing.id);
    for (uint32_t id : p.wake) wake(id);
    for (uint32_t id : p.wake)
        if (auto it = loose_.find(id); it != loose_.end()) it->second.body.still_s = 0, it->second.ticks = 0;
    return r;
}

// ---- orders and time ----

void Field::stop(const std::string& why, std::vector<UseCommand>* meals, std::vector<Report>& out) {
    if (!job_) return;
    if (job_->meal && meals) meals->push_back({UseKind::Cancel, job_->order.request, kEmptyHands});
    out.push_back({job_->order.request, job_->order.what, Phase::Cancelled, Deny::None, why, {}, 0});
    job_.reset();
}

void Field::tie(const Order& o) {
    // Of a lashed stack the lowest board carries the rest, so that they keep their places.
    uint32_t lead=(uint32_t)o.target;
    auto boards=boards_for(o);
    const Log& held=s_.logs.at(lead);
    for (auto id:boards) {
        const Log& other=s_.logs.at(id);
        if (other.a.y<s_.logs.at(lead).a.y && flat_length(metres(other.a)-metres(held.a))<.003) lead=id;
    }
    if (lead!=o.target) {
        std::replace(boards.begin(),boards.end(),lead,(uint32_t)o.target);
        std::stable_sort(boards.begin(),boards.end(),[&](uint32_t x,uint32_t y) {return s_.logs.at(x).a.y<s_.logs.at(y).a.y;});
    }
    Loose& l = loose_[lead];
    l.body = body_of(s_.logs.at(lead));
    l.boards=std::move(boards);
    for (auto id:l.boards) {
        loose_.erase(id);
        auto q=body_of(s_.logs.at(id));
        l.body.mass_kg+=q.mass_kg;
        l.body.ra+=q.ra;
        l.body.rb+=q.rb;
        l.body.half_width=std::max(l.body.half_width,q.half_width);
        l.body.a.y+=q.ra;
        l.body.b.y+=q.rb;
    }
    l.body.still_s = cfg_.rules.haul.rest_s;
    l.rope = {};
    l.rope.tied = true, l.rope.at = o.along[0] >= 0 ? std::clamp((double)o.along[0] / held.timber.length_mm, 0., 1.) : o.tip ? 1 : 0;
    if (lead != o.target && dot(l.body.b - l.body.a, metres(held.b) - metres(held.a)) < 0) l.rope.at = 1 - l.rope.at;
    if (o.what == Do::Drag) {
        l.rope.hand = true, l.rope.lift_n = l.body.mass_kg * cfg_.rules.haul.gravity * .75;  // enough for half of it, with some to spare
        pace_ = handle(s_.logs.at((uint32_t)o.target), o.tip).pace;
    }
    l.rope.length = std::clamp(o.mm[0] ? o.mm[0] * .001 : 3.0, 1.0, 9.0);
    tied_ = lead;
    wake(lead);  // and what is lashed to it
}

void Field::let_go() {
    if (!tied_) return;
    Loose& l = loose_.at(tied_);
    if (l.rope.hand) l.body.still_s = 0;  // the raised end has yet to come down
    l.rope = {};
    tied_ = 0, pace_ = 1;
}

void Field::begin(const Order& o, std::vector<UseCommand>& meals, std::vector<Report>& out) {
    auto refuse = [&](Deny d, std::string t) { out.push_back({o.request, o.what, Phase::Refused, d, std::move(t), {}, 0}); };
    if (o.what == Do::Cancel) {
        if (job_ && (!o.target || o.target == job_->order.request)) stop("Stopped", &meals, out);
        else refuse(Deny::NotNeeded, "There is nothing to stop");
        return;
    }
    if (o.request <= std::max(seen_, s_.last_request)) return refuse(Deny::Duplicate, "That was already done");
    if (o.what == Do::Adopt || o.what >= Do::Moved) return refuse(Deny::BadOrder, "That is not possible");
    if (job_ && o.what != Do::Untie) return refuse(Deny::Busy, "Finish what you are doing first");
    Plan p = plan(o);
    if (p.deny != Deny::None) return refuse(p.deny, p.text);
    seen_ = o.request;
    if (o.what == Do::Tie && !p.ticks) {
        tie(o);
    } else if (o.what == Do::Untie) {
        let_go();
    } else if (p.ticks > 0) {
        const bool meal = o.what == Do::Use || o.what == Do::Drink;
        job_ = Job{o, 0, p.ticks, who_.feet, meal, p.strokes, p.strokes ? p.left() : 0, p.tool};
        if (meal) meals.push_back({UseKind::Begin, o.request, o.what == Do::Use ? o.item : (ItemId)item::RawWater});
        out.push_back({o.request, o.what, Phase::Started, Deny::None, do_name(o.what), {}, 0});
        return;
    } else {
        out.push_back(carry_out(p));
        return;
    }
    out.push_back({o.request, o.what, Phase::Done, Deny::None, "", {}, (uint32_t)o.target});
}

void Field::finish(std::vector<Report>& out) {
    Plan p = plan(job_->order);  // again, from what is there now
    if ((job_->order.what==Do::Tie || job_->order.what==Do::Drag) && p.deny==Deny::None) {
        // The line is transient. Only the settled timber poses enter the journal.
        auto& o=job_->order;
        body_.tire(p.tire);
        tie(o);
        out.push_back({o.request,o.what,Phase::Done,Deny::None,"",{},tied_});
        job_.reset();
        return;
    }
    const Survival::State before = body_.state();
    const int32_t warm = warmth_;
    std::string err;
    if (p.deny == Deny::None && p.change.what == Do::ComeRound) {
        Survival::State s = before;
        for (int i : {kHealth, kHunger, kThirst, kEnergy}) s.level[(size_t)i] = std::max(s.level[(size_t)i], 30 * kPoint);
        body_.restore(s, err);
        warmth_ = std::max(warmth_, kFullWarmth / 2);
    }
    if (p.deny == Deny::None && p.tire) body_.tire(p.tire);
    if (p.deny == Deny::None && p.strokes && p.mark.done + p.step() < 1000) {  // not through yet
        Change c;
        c.what = Do::Strike, c.request = p.change.request;
        c.mark = p.mark, c.mark.done += p.step();
        Report r{c.request, job_->order.what, Phase::Struck, commit(c), "", {}, c.mark.log, p.left() - 1, p.at};
        if (r.deny != Deny::None) r.phase = Phase::Refused, r.text = r.deny == Deny::NotSaved ? "That could not be saved, so it did not happen" : fault_;
        out.push_back(std::move(r));
    } else {
        out.push_back(carry_out(p));
        out.back().at = p.at;
    }
    if (out.back().phase == Phase::Refused) body_.restore(before, err), warmth_ = warm;
    else if (p.strokes) ++strikes_;
    job_.reset();
}

void Field::live_body(const std::vector<UseCommand>& meals, std::vector<Report>& out) {
    const Survival::State before = body_.state();
    const bool drinking = job_ && job_->order.what == Do::Drink;
    const Exertion e = effort();
    std::vector<UseEvent> events;
    uint64_t spent = 0;
    bool allow = true;
    const Supplies from{[&](ItemId i) { return drinking ? 1 : count_of(s_.pack, i); }, [&](ItemId, uint64_t request) { return allow && (spent = request, true); }};
    body_.step(e, meals, from, events);
    if (spent) {  // the store decides before the meal counts
        Plan p;
        p.change.what = job_->order.what, p.change.request = spent;
        if (!drinking) p.change.item = job_->order.item, p.change.pack = {{job_->order.item, -1}};
        Report r = carry_out(p);
        if (r.phase != Phase::Done) {
            std::string err;
            body_.restore(before, err);
            events.clear();
            allow = false;
            body_.step(e, meals, from, events);
        }
        out.push_back(r);
        job_.reset();
        return;
    }
    for (const UseEvent& v : events)
        if (job_ && job_->meal && v.request == job_->order.request && v.result == UseResult::Refused) {
            out.push_back({v.request, job_->order.what, Phase::Refused, Deny::Missing, "There is none left", {}, 0});
            job_.reset();
        }
}

void Field::burn_fires(std::vector<Report>& out) {
    auto note = [&](const char* t, uint32_t id) { out.push_back({0, Do::None, Phase::Note, Deny::None, t, {}, id}); };
    for (auto& [id, f] : s_.fires) {
        const FireChange c = burn(f, cfg_.rules.fire, weather_.rain_pct, world_.sheltered(metres(f.at)));
        if (c.went_out) note(c.drowned ? "The rain put the fire out" : "The fire has burned down to embers", id);
        if (c.cooked) note("Something on the fire is ready", id);
    }
}

void Field::feel_cold() {
    const ColdRules& c = cfg_.rules.cold;
    if (!c.on) return;
    const int32_t over = felt() - c.comfort;
    warmth_ = std::clamp(warmth_ + over * (over < 0 ? c.fall_pct : c.rise_pct) / 100, 0, kFullWarmth);
    if (!warmth_ && tick() % 60 == 0) body_.harm((int32_t)(c.harm_per_hour * 60LL / kGameHour));
}

bool Field::supports_timber(const Log& l, const std::vector<uint32_t>& load) const {
    if (l.where!=Where::Ground) return false;
    const auto base=body_of(l);
    for (const auto& [id,other]:s_.logs) {
        if (id==l.id || other.where!=Where::Ground || std::find(load.begin(),load.end(),id)!=load.end()) continue;
        if (std::abs(timber_lift(body_of(other),base))<.003) return true;
    }
    return false;
}

uint32_t Field::top_board(const Log& l) const {
    if (l.timber.shape!=Shape::Sawn || l.where!=Where::Ground) return l.id;
    const Log* top=&l;
    for (auto& [id,other]:s_.logs) {
        if (id==l.id || other.where!=Where::Ground || other.timber.shape!=Shape::Sawn) continue;
        auto da=metres(other.a)-metres(l.a),db=metres(other.b)-metres(l.b);
        if (da.y>.001 && db.y>.001 && flat_length(da)<.003 && flat_length(db)<.003 &&
            metres(other.a).y>metres(top->a).y) top=&other;
    }
    return top->id;
}

// Lash only matching lengths within reach of the lead plank. One rigid
// body carries their combined mass. Each plank keeps its own identity.
std::vector<uint32_t> Field::boards_for(const Order& o) const {
    std::vector<uint32_t> v;
    const auto& lead=s_.logs.at((uint32_t)o.target);
    const auto& r=cfg_.rules;
    if (o.count<2 || lead.timber.shape!=Shape::Sawn) return v;
    auto a=metres(lead.a),b=metres(lead.b);
    struct Near { double away, high; uint32_t id; };
    std::vector<Near> near;
    for (auto& [id,l]:s_.logs) {
        if (id==lead.id || l.where!=Where::Ground || l.timber.shape!=Shape::Sawn ||
            l.timber.length_mm!=lead.timber.length_mm || !still(id) || lashed(id)) continue;
        auto p=metres(l.a),q=metres(l.b);
        if (dot(b-a,q-p)<0) std::swap(p,q);
        if (std::max(length(a-p),length(b-q))<=r.bundle_radius_m &&
            !world_.blocked(a+DVec3{0,.2,0},p+DVec3{0,.2,0}) &&
            !world_.blocked(b+DVec3{0,.2,0},q+DVec3{0,.2,0})) near.push_back({flat_length(a-p)<.003?0.:flat_length(a-p),p.y,id});
    }
    // The lead's own stack from the top down, then the stacks beside it. A board that holds up others stays.
    std::sort(near.begin(),near.end(),[](const Near& x,const Near& y) {
        return std::abs(x.away-y.away)>.003?x.away<y.away:x.high!=y.high?x.high>y.high:x.id<y.id;
    });
    std::vector<uint32_t> taken{lead.id};
    for (const Near& n:near) {
        if (int(taken.size())>=std::min(o.count,r.bundle_limit)) break;
        if (supports_timber(s_.logs.at(n.id),taken)) continue;
        taken.push_back(n.id);
        v.push_back(n.id);
    }
    std::stable_sort(v.begin(),v.end(),[&](uint32_t x,uint32_t y) {return s_.logs.at(x).a.y<s_.logs.at(y).a.y;});
    return v;
}

std::vector<std::pair<uint32_t,LogBody>> Field::unpack(uint32_t lead,const LogBody& b) const {
    auto& boards=loose_.at(lead).boards;
    if (boards.empty()) return {{lead,b}};
    std::vector<std::pair<uint32_t,LogBody>> result;
    double y=-b.ra;
    auto append=[&](uint32_t id) {
        auto q=body_of(s_.logs.at(id));
        DVec3 delta{0,y+q.ra,0};
        q.a=b.a+delta;
        q.b=b.b+delta;
        q.va=b.va;
        q.vb=b.vb;
        y+=2*q.ra;
        result.emplace_back(id,q);
    };
    append(lead);
    for (auto id:boards) append(id);
    return result;
}

// One tick of a load. All of its pieces are loose: wake() takes them together.
HaulTick Field::haul_loose(const std::vector<uint32_t>& load, const HaulRules& r, const DVec3& hand, double energy, bool wet) {
    std::vector<HaulPart> parts;
    size_t lead = 0;
    for (uint32_t id : load) {
        Loose& l = loose_.at(id);
        if (id == tied_) lead = parts.size();
        parts.push_back({&l.body, s_.logs.at(id).timber.shape == Shape::Round ? r.roll : r.slide, neighbours(load, l.body)});  // a beam does not roll
    }
    std::vector<Knot> knots;
    std::vector<uint32_t> ids;
    auto index = [&](uint32_t id) { return size_t(std::find(load.begin(), load.end(), id) - load.begin()); };
    if (load.size() > 1)
        for (const auto& [id, l] : s_.lashings) {
            const size_t a = index(l.a), b = index(l.b);
            if (a >= load.size()) continue;
            Knot k{a, b, (double)l.at_a / s_.logs.at(l.a).timber.length_mm, (double)l.at_b / s_.logs.at(l.b).timber.length_mm};
            const double apart = length(lerp3(parts[a].body->a, parts[a].body->b, k.ua) - lerp3(parts[b].body->a, parts[b].body->b, k.ub));
            auto [it, fresh] = taut_.try_emplace(id);
            // A new lashing is drawn tight bit by bit.
            if (fresh) it->second.length = apart;
            it->second.length = std::max(l.length_mm * .001, std::min(it->second.length, apart + .02) - .4 / 60);
            k.length = it->second.length;
            knots.push_back(k), ids.push_back(id);
        }
    Rope none;
    const HaulTick t = haul_load(world_, r, parts, knots, tied_ && load[lead] == tied_ ? loose_.at(tied_).rope : none, lead, hand, energy, wet);
    for (size_t i = 0; i < knots.size(); ++i) taut_[ids[i]].slack = knots[i].slack_m, taut_[ids[i]].tension = knots[i].tension_n;
    return t;
}

bool Field::settle(const std::vector<uint32_t>& load) {
    Change c;
    c.what=Do::Moved;
    for (uint32_t id:load) for (auto& [piece,pose]:unpack(id,loose_.at(id).body)) {
        Log l=s_.logs.at(piece);
        l.a=spot(pose.a);
        l.b=spot(pose.b);
        if (!(l==s_.logs.at(piece))) c.logs.push_back(l);
    }
    return c.logs.empty() || commit(c)==Deny::None;
}

void Field::move_logs(std::vector<Report>& out) {
    pace_ = 1, caught_ = false;
    std::vector<std::vector<uint32_t>> rested;
    std::set<uint32_t> seen;
    for (auto& [id, any] : loose_) {
        if (seen.count(id)) continue;
        const auto load = lashed_to(id);
        seen.insert(load.begin(), load.end());
        const bool tied = std::find(load.begin(), load.end(), tied_) != load.end();
        Loose& l = loose_.at(tied ? tied_ : id);
        HaulRules r = cfg_.rules.haul;
        if (who_.brace && l.rope.tied) r.strength_n*=cfg_.rules.haul_brace;
        bool was_still = true;
        double mass = 0;
        int32_t ticks = 0;
        for (uint32_t piece : load) {
            Loose& x = loose_.at(piece);
            was_still &= x.body.still_s >= r.rest_s;
            mass += x.body.mass_kg;
            ticks = std::max(ticks, ++x.ticks);
        }
        DVec3 hold = who_.hand;
        if (l.rope.hand) {  // at knee height, just clear of the feet, on the side the timber lies
            DVec3 out_to = flattened(lerp3(l.body.a, l.body.b, l.rope.at) - who_.feet);
            if (const double d = length(out_to); d > .45) out_to = out_to * (.45 / d);
            hold = who_.feet + out_to + DVec3{0, .55, 0};
        }
        const HaulTick t = haul_loose(load, r, hold, energy(), weather_.rain_pct > 20);
        if (l.rope.hand) {
            const double behind = length(flattened(lerp3(l.body.a, l.body.b, l.rope.at) - hold));
            pace_ = handle(s_.logs.at(tied_), l.rope.at > .5).pace * std::clamp(1.2 - behind / .5, 0., 1.);
            caught_ = t.caught;
            continue;  // it is not at rest while an end is in the air
        }
        if (l.rope.tied) {
            pace_ = t.pace;
            if (l.rope.tension_n>1) pace_*=std::min(1.,cfg_.rules.haul_pace_kg/std::max(1.,mass))*(who_.brace?cfg_.rules.braced_pace:1.);
            caught_ = t.caught;
        }
        const bool rest = t.at_rest || (!l.rope.tied && ticks > 60 * 30);
        if (rest && (!was_still || !l.rope.tied)) rested.push_back(load);
    }
    if (tied_) {
        const Loose& l = loose_.at(tied_);
        const DVec3 knot = lerp3(l.body.a, l.body.b, l.rope.at);
        const bool hand = l.rope.hand;
        if (hand ? length(flattened(knot - who_.feet)) > 1.8 : length(knot - who_.hand) > l.rope.length + 3) {
            let_go();
            out.push_back({0, Do::None, Phase::Note, Deny::None, hand ? "It slipped out of your hands" : "The rope slipped out of your hands", {}, 0});
        }
    }
    const double pull = tied_ ? std::min(1., loose_.at(tied_).rope.tension_n / strength(cfg_.rules.haul, energy())) : 0;
    effort_ = tied_ ? effort_ + (pull - effort_) * .08 : 0;  // steady enough to pose a body by
    for (const auto& load : rested)
        if (settle(load) && std::find(load.begin(), load.end(), tied_) == load.end()) {
            for (uint32_t id : load) loose_.erase(id);
            std::erase_if(taut_, [&](const auto& k) { return !s_.lashings.count(k.first) || std::find(load.begin(), load.end(), s_.lashings.at(k.first).a) != load.end(); });
        }
}

// What lost its support comes down: a stem whose holder is gone, then members nothing holds up.
void Field::check_supports(std::vector<Report>& out) {
    if (supports_waiting_ && tick() % 60 == 0) supports_changed_ = true;
    if (!supports_changed_) return;
    bool later = false;  // something stands where the world is still loading: look again in a second
    for (const auto& [id, was] : std::map<uint32_t, Log>(s_.logs)) {
        if (was.where != Where::Hung) continue;
        const DVec3 at = metres(was.a);
        const double reach = was.timber.length_mm * .001 + 2;
        if (!world_.ready(at.x, at.z, reach)) {
            later = true;
            continue;
        }
        const auto near = world_.trunks(at.x, at.z, reach);
        if (std::any_of(near.begin(), near.end(), [&](const Trunk& t) { return t.key == was.holder; })) continue;
        const Fall f = holder_gone(world_, stem_of(was), cfg_.rules.fall, hanging(was));
        Change c;
        c.what = Do::Freed;
        Log l = was;
        hang(l, f);
        c.logs = {l};
        if (commit(c) != Deny::None) return;  // again on the next tick
        fall_ = f;
        out.push_back({0, Do::Freed, Phase::Note, Deny::None, l.where == Where::Hung ? "The hanging tree slipped and caught again" : "The hanging tree came down", {}, id});
    }
    std::vector<uint32_t> ids;
    const std::vector<Standing> all = analyse(world_, cfg_.rules.frame, frame());
    std::set<uint32_t> waiting;  // cannot be judged yet, nor can whatever they carry
    for (const Standing& s : all) {
        if (s.stands) continue;
        const Member& m = s_.members.at(s.id);
        const DVec3 mid = lerp3(metres(m.a), metres(m.b), .5);
        if (!world_.ready(mid.x, mid.z, m.timber.length_mm * .0005 + 2)) waiting.insert(s.id);
    }
    for (bool more = !waiting.empty(); more;) {
        more = false;
        for (const Standing& s : all)
            if (!s.stands && !waiting.count(s.id) && std::any_of(s.contacts.begin(), s.contacts.end(), [&](const Contact& c) {
                    return c.on == Holds::Member && waiting.count((uint32_t)c.with);
                }))
                waiting.insert(s.id), more = true;
    }
    for (const Standing& s : all)
        if (!s.stands && !waiting.count(s.id)) ids.push_back(s.id);
    later |= !waiting.empty();
    if (!ids.empty()) {
        Change c;
        c.what = Do::Collapse;
        drop_members(ids, c);
        int64_t cord = 0;
        for (uint32_t id : ids) cord += s_.members.at(id).cord;
        uint32_t next = s_.next_id;
        if (cord) add_pile(c, metres(s_.members.at(ids[0]).a), {{item::Cord, cord}}, next);
        if (commit(c) != Deny::None) return;
        for (uint32_t id : ids) wake(id);
        out.push_back({0, Do::Collapse, Phase::Note, Deny::None, ids.size() == 1 ? "A piece of the frame came down" : std::to_string(ids.size()) + " pieces of the frame came down", {}, ids[0]});
    }
    supports_changed_ = false, supports_waiting_ = later;
}

void Field::step(const Walker& who, const std::vector<Order>& orders, std::vector<Report>& out) {
    who_ = who;
    std::vector<UseCommand> meals;
    const uint64_t eating = body_.state().active_request;
    if (eating && !(job_ && job_->meal)) meals.push_back({UseKind::Cancel, eating, kEmptyHands});  // left over from a saved game
    check_supports(out);
    for (const Order& o : orders) begin(o, meals, out);
    if (job_ && (!job_->meal || job_->order.what == Do::Drink) && length(who_.feet - job_->feet) > (job_->order.what == Do::Till || job_->order.what == Do::Weed || job_->order.what == Do::Tread ? cfg_.rules.ground.step_m : .6)) stop("You walked away", &meals, out);

    const Survival::State was = body_.state();
    const int32_t warm = warmth_;
    dirty_ = true;
    live_body(meals, out);
    look_up_weather();
    burn_fires(out);
    feel_cold();
    move_logs(out);

    if (job_) {
        const Survival::State& now = body_.state();
        if (now.level[kHealth] == 0 && job_->order.what != Do::ComeRound) {
            stop("You collapsed", nullptr, out);
        } else if (job_->order.what == Do::Rest) {
            auto fell = [&](int i) { return was.level[(size_t)i] >= 12 * kPoint && now.level[(size_t)i] < 12 * kPoint; };
            if (warm >= cfg_.rules.cold.wake_at && warmth_ < cfg_.rules.cold.wake_at) stop("You woke up cold", nullptr, out);
            else if (fell(kThirst)) stop("You woke up thirsty", nullptr, out);
            else if (fell(kHunger)) stop("You woke up hungry", nullptr, out);
        }
    }
    if (job_) {
        const bool spent = body_.state().level[kEnergy] == 0 && heavy(job_->order.what) && tick() % 2;  // half speed when exhausted
        if (!spent) ++job_->done;
        if (!job_->meal && job_->done >= job_->ticks) finish(out);
    }
    if (tick() - s_.tick >= cfg_.rules.autosave_ticks && tick() % 60 == 0) {
        Change c;
        c.what = Do::Save;
        if (commit(c) != Deny::None && !save_failed_) {
            save_failed_ = true;
            out.push_back({0, Do::Save, Phase::Note, Deny::NotSaved, "Your progress is not being saved", {}, 0});
        }
    }
}

int64_t Field::fast_forward(const Walker& who, int64_t most, std::vector<Report>& out) {
    const int64_t from = tick();
    while (job_ && tick() - from < most) step(who, {}, out);
    return tick() - from;
}

Report Field::adopt(const StemFact& stem) {
    Plan p;
    p.change.what = Do::Adopt;
    std::string err;
    if (s_.trees.count(stem.timber.tree)) p.deny = Deny::Duplicate, p.text = "That tree was already taken over";
    else if (!stem.timber.tree || stem.timber.shape != Shape::Round || !check_timber(stem.timber, err) || stem.branches_cm3 < 0 || (stem.holder && stem.held_at <= 0))
        p.deny = Deny::BadOrder, p.text = "That is not a usable stem";
    else if ((int)s_.logs.size() >= cfg_.rules.max_logs) p.deny = Deny::BadSite, p.text = "There is too much loose wood about";
    if (p.deny != Deny::None) return carry_out(p);
    Log l;
    l.id = p.made = s_.next_id;
    l.timber = stem.timber;
    l.branches_cm3 = stem.branches_cm3, l.crown_mm = stem.branches_cm3 ? stem.crown_mm : 0;
    l.a = spot(stem.butt), l.b = spot(stem.tip);
    if (stem.holder) l.where = Where::Hung, l.holder = stem.holder, l.held_mm = std::max(1, (int32_t)std::lround(stem.held_at * 1000));
    p.change.logs = {l};
    p.change.wood_in = l.timber.volume_cm3 + l.branches_cm3;
    const Report r = carry_out(p);
    if (r.phase == Phase::Done) supports_changed_ = true;
    return r;
}

bool Field::save() {
    let_go();
    while (!loose_.empty()) {
        const auto load = lashed_to(loose_.begin()->first);
        for (int i=0;i<900;++i)
            if (haul_loose(load,cfg_.rules.haul,{},1,false).at_rest) break;
        if (!settle(load)) return false;
        for (uint32_t id:load) loose_.erase(id);
    }
    taut_.clear();
    if (!dirty_) return true;
    Change c;
    c.what = Do::Save;
    return commit(c) == Deny::None;
}

// ---- views ----

Preview Field::preview(const Order& o) const {
    Plan p = plan(o);
    return {p.deny, p.text, p.ticks, p.change.pack, p.missing, p.strokes, p.strokes ? p.left() : 0};
}

Placement Field::preview_place(uint32_t log, const DVec3& at, const DVec3& dir) const {
    auto it = s_.logs.find(log);
    Placement none;
    none.why = "Choose a piece of wood";
    return it == s_.logs.end() ? none : propose(world_, cfg_.rules.frame, frame(), it->second.timber, at, dir);
}

bool Field::preview_down(const Order& o, Log& lies) const {
    if (o.what != Do::PutDown) return false;
    Plan p = plan(o);
    if (p.deny != Deny::None || p.change.logs.empty()) return false;
    bed(p.change);
    lies = p.change.logs[0];
    return true;
}

std::vector<RecipeView> Field::crafting() const {
    std::vector<RecipeView> v;
    const Fire* best = nullptr;  // food is made at the nearest fire
    for (const auto& [id, f] : s_.fires)
        if (!best || length(metres(f.at) - who_.feet) < length(metres(best->at) - who_.feet)) best = &f;
    for (const Recipe& r : recipes()) {
        Order o;
        o.recipe = r.id;
        o.what = r.station == Station::Hands ? Do::Craft : Do::Cook;
        if (r.station == Station::Fire) o.target = best ? best->id : 0;
        v.push_back({&r, preview(o)});
    }
    return v;
}

std::vector<Target> Field::nearby(double radius, size_t most) const {
    std::vector<Target> v;
    auto add = [&](TargetKind k, uint64_t id, const DVec3& at, std::string name, int32_t count, Order o) {
        const double d = flat_length(at - who_.feet);
        if (d > radius) return;
        if (o.target == 0) o.target = id;
        v.push_back({k, id, at, d, std::move(name), kEmptyHands, count, o, {}});
    };
    auto order = [](Do what, ItemId item = kEmptyHands, int32_t count = 1) {
        Order o;
        o.what = what, o.item = item, o.count = count;
        return o;
    };
    for (const Tile& t : tiles_near(std::max(radius, 1.0))) {
        const TilePlaces& p = places(t);
        for (size_t i = 0; i < p.nodes.size(); ++i) {
            if (flat_length(p.at[i] - who_.feet) > radius) continue;
            const Node& n = p.nodes[i];
            auto it = s_.picked.find(n.key);
            const NodeRule& rule = cfg_.rules.forage.of(n.kind);
            if (const int32_t left = available(n, rule, it == s_.picked.end() ? nullptr : &it->second, tick()))
                add(TargetKind::Place, n.key, p.at[i], rule.name, left, order(Do::Pick)), v.back().item = rule.item;
        }
    }
    for (double d = .6; d <= std::min(radius, 6.0); d += .6) {  // the nearest open water
        bool found = false;
        for (int k = 0; k < 16 && !found; ++k) {
            const DVec3 at = on_ground(world_, who_.feet.x + d * std::sin(k * kPi / 8), who_.feet.z + d * std::cos(k * kPi / 8));
            if (world_.habitat(at.x, at.z).water < kWaterEdge) continue;
            Order o = order(Do::Drink);
            o.at = at;
            add(TargetKind::Water, 0, at, "Water", 0, o);
            found = true;
        }
        if (found) break;
    }
    for (const auto& [id, f] : s_.fires) {
        Order o = order(f.lit ? Do::FeedFire : f.fuel_mg ? Do::Light : Do::FeedFire);
        if (o.what == Do::FeedFire) o.item = first_owned(s_.pack, {item::Firewood, item::Stick, item::Bark});
        if (o.what == Do::FeedFire && !o.item) o.item = item::Stick;
        for (int i = 0; i < kCookPlaces; ++i)
            if (cooked(f.cooking[(size_t)i])) o = order(Do::TakeFood, kEmptyHands, i);
        add(TargetKind::Fire, id, metres(f.at), f.lit ? "Campfire" : f.embers > 0 ? "Embers" : "Cold fire ring", (int32_t)(f.fuel_mg / 1000), o);
    }
    for (const auto& [id, l] : s_.logs) {
        if (l.where != Where::Ground && l.where != Where::Hung) continue;
        double u;
        const bool hung = l.where == Where::Hung, small = l.timber.length_mm <= cfg_.rules.pack.max_length_mm && (!cfg_.rules.freight || l.timber.shape==Shape::QuarterRound);
        point_gap(flattened(who_.feet), flattened(metres(l.a)), flattened(metres(l.b)), u);
        const Grip grip = handle(l).grip;
        Order o = order(hung ? Do::Pull : lashed(id) ? Do::Tie : l.branches_cm3 ? Do::Limb : small ? Do::PackLog : grip == Grip::Carry ? Do::Shoulder : grip == Grip::Drag ? Do::Drag : Do::Saw);
        o.tip = o.what == Do::Drag && u > .5;
        o.mm[0] = std::min(cfg_.rules.pack.max_length_mm, l.timber.length_mm / 2);
        const DVec3 at = lerp3(metres(l.a), metres(l.b), hung ? 0 : u);
        auto moving = loose_.find(id);
        if (flat_length(at-who_.feet)<=radius && covered(l)) continue;
        add(TargetKind::Log, id, moving == loose_.end() ? at : lerp3(moving->second.body.a, moving->second.body.b, u),
            hung ? "Hanging tree" : l.branches_cm3 ? "Felled tree" : l.timber.shape == Shape::Round ? "Log" : l.timber.shape==Shape::HalfRound ? "Half log" : l.timber.shape==Shape::QuarterRound ? "Quarter log" : "Plank", (int32_t)(log_g(l, cfg_.rules) / 1000), o);
    }
    for (const auto& [id, p] : s_.piles) {
        int64_t n = 0;
        for (const auto& [i, k] : p.stock) n += k;
        add(TargetKind::Pile, id, metres(p.at), p.stock.size() == 1 ? find_item(p.stock.begin()->first)->name : "Pile", (int32_t)n, order(Do::Take));
    }
    for (const auto& [id, m] : s_.members) {
        double u;
        point_gap(flattened(who_.feet), flattened(metres(m.a)), flattened(metres(m.b)), u);
        add(TargetKind::Member, id, lerp3(metres(m.a), metres(m.b), u), "Built timber", 0, order(Do::Remove));
    }
    std::stable_sort(v.begin(), v.end(), [](const Target& a, const Target& b) { return a.distance < b.distance; });
    if (v.size() > most) v.resize(most);
    for (Target& t : v) t.preview = preview(t.order);
    return v;
}

FieldView Field::view() const {
    FieldView v;
    v.body = body_.snapshot();
    v.body.weather = weather_;
    v.rain_pct = weather_.rain_pct;
    v.felt = felt();
    v.warmth = (double)warmth_ / kFullWarmth;
    if (job_) {
        v.job = {job_->order.what, job_->order.request, std::min(1.0, (double)job_->done / job_->ticks), std::max(0, job_->ticks - job_->done), job_->strokes, job_->left, job_->tool};
    }
    v.pack = load_of(s_.pack, cfg_.rules.pack);
    const Load extra = timber_load(s_, cfg_.rules);
    v.pack.mass_g += extra.mass_g, v.pack.bulk_cm3 += extra.bulk_cm3;
    v.pace = pace_;
    v.strikes = strikes_;
    const GroundLook under = ground_look(s_.ground, who_.feet.x, who_.feet.z);
    v.footing = 1 + under.path * cfg_.rules.ground.path_pace + under.soil * cfg_.rules.ground.soil_pace;
    if (const Log* l = shouldered()) {
        const Handling h = handle(*l);
        v.shoulder = l->id, v.pace *= h.pace, v.run = h.run, v.strain = h.effort;
    }
    if (tied_) {
        const Loose& l = loose_.at(tied_);
        v.rope.tied = true, v.rope.log = tied_, v.rope.load = {tied_};
        v.rope.hand = l.rope.hand, v.rope.at = l.rope.at;
        if (!l.rope.hand) v.rope.path = rope_path(l.rope, who_.hand, l.body);
        if (v.rope.path.size() > 1) v.rope.pull = normalize(v.rope.path[1] - v.rope.path[0]);
        v.rope.braced = who_.brace && !l.rope.hand;
        v.rope.effort = effort_;
        v.rope.slack_m = l.rope.slack_m, v.rope.tension_n = l.rope.tension_n, v.rope.mass_kg = l.body.mass_kg, v.rope.caught = caught_;
        if (l.rope.hand) {
            const Handling h = handle(s_.logs.at(tied_), l.rope.at > .5);
            v.rope.lift_kg = h.lift_kg[h.end], v.run = false, v.strain = h.effort;
        } else {
            v.strain = l.rope.tension_n / cfg_.rules.haul.strength_n;
        }
        v.rope.load.insert(v.rope.load.end(),l.boards.begin(),l.boards.end());
        v.rope.stack = 1 + l.boards.size();
        for (uint32_t id : lashed_to(tied_))
            if (id != tied_) v.rope.load.push_back(id), v.rope.mass_kg += loose_.at(id).body.mass_kg;
    }
    return v;
}

std::vector<LashView> Field::lashings() const {
    std::vector<LashView> v;
    for (const auto& [id, l] : s_.lashings) {
        const LogBody a = body_now(l.a), b = body_now(l.b);
        LashView k{id, l.a, l.b, lerp3(a.a, a.b, (double)l.at_a / s_.logs.at(l.a).timber.length_mm), lerp3(b.a, b.b, (double)l.at_b / s_.logs.at(l.b).timber.length_mm), l.length_mm * .001};
        if (auto it = taut_.find(id); it != taut_.end()) k.length = it->second.length, k.slack_m = it->second.slack, k.tension_n = it->second.tension;
        else k.slack_m = std::max(0., k.length - length(k.a - k.b));
        v.push_back(k);
    }
    return v;
}

std::vector<std::pair<uint32_t, LogBody>> Field::moving() const {
    std::vector<std::pair<uint32_t, LogBody>> v;
    for (const auto& [id, l] : loose_) for (auto q:unpack(id,l.body)) v.push_back(q);
    return v;
}

}  // namespace forge::play
