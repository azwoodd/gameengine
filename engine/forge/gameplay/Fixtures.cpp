// Things fixed by hand to a tree, a built piece or a log: a pulley block, a torch. A load hoisted through a
// block can be tied off there, so it stays in the air when you leave and when the game is saved, and taken
// back in hand later. Everything here is one Change at a time, in the journal like the rest of the field.
#include "forge/gameplay/Field.hpp"

#include <algorithm>
#include <cmath>

namespace forge::play {

namespace {
constexpr double kChest = 1.35;   // hands work from about here above the feet
constexpr double kHang = .12;     // a block hangs this far below a beam, or stands this far off a trunk
constexpr double kBend = 10e6;    // Pa: green timber in bending, with a margin
}

std::string Field::mount_problem(ItemId item, const HitchKnot& on) const {
    if (!mountable(item)) return "That cannot be fixed up";
    if (!count_of(s_.pack, item)) return "You have none to fix up";
    if (s_.fixtures.size() >= kMaxFixtures) return "Too many things are fixed up already";
    const auto t = fixture_host(s_, on) ? tether(on) : std::nullopt;
    if (!t) return "There is nothing there to fix it to";
    if (length(t->p - (who_.feet + DVec3{0, kChest, 0})) > cfg_.rules.reach_m + t->radius + .3) return "Out of reach";
    if (on.on == HitchOn::Camp && by_opening(s_.camps.at(uint32_t(on.id)).plan, metres(on.at)))
        return "No room there: it would cross a window or the door";
    if (item == item::Block) {
        if (on.on != HitchOn::Tree && std::abs(t->axis.y) > .45) return "A block needs a level beam, or a tree";
        if (on.on == HitchOn::Member && s_.unsecured.contains(uint32_t(on.id))) return "Fix the beam in place first";
        if (on.on == HitchOn::Log && loose_.contains(uint32_t(on.id))) return "Wait until it lies still";
    }
    return {};
}

uint32_t Field::mount(ItemId item, const HitchKnot& on, bool lit) {
    if (job_ || !mount_problem(item, on).empty() || (lit && item != item::Torch)) return 0;
    Change c;
    c.what = Do::Mount;
    c.fixture.id = s_.next_id;
    c.fixture.item = item;
    c.fixture.on = on;
    c.fixture.lit = lit;
    c.pack = {{item, -1}};
    return commit(c) == Deny::None ? c.fixture.id : 0;
}

bool Field::unmount(uint32_t id) {
    const auto it = s_.fixtures.find(id);
    if (job_ || it == s_.fixtures.end() || it->second.line) return false;
    if (const auto at = fixture_point(it->second); at && length(*at - (who_.feet + DVec3{0, kChest, 0})) > cfg_.rules.reach_m + .6) return false;
    Change c;
    c.what = Do::Unmount;
    c.fixture = it->second;
    c.pack = {{it->second.item, 1}};
    return commit(c) == Deny::None;
}

std::optional<DVec3> Field::fixture_point(const Fixture& f) const {
    if (f.on.on == HitchOn::Log) {  // it rides on the log, also while the log is dragged
        const auto id = uint32_t(f.on.id);
        const auto it = s_.logs.find(id);
        if (it == s_.logs.end() || it->second.where != Where::Ground) return {};
        const LogBody b = body_now(id);
        const double len = std::max(.001, b.length()), u = std::clamp(f.on.along_mm * .001 / len, 0., 1.);
        return lerp3(b.a, b.b, u) - DVec3{0, b.radius(u) + kHang, 0};
    }
    const auto t = tether(f.on);
    if (!t) return {};
    if (f.on.on == HitchOn::Camp) return metres(f.on.at);  // on the wall, where it was put
    if (f.on.on == HitchOn::Tree) {  // on the side of the trunk it was fixed to
        DVec3 out = flattened(metres(f.on.at) - t->p);
        const double d = length(out);
        out = d > 1e-6 ? out * (1 / d) : DVec3{1, 0, 0};
        // New mounts save the bark hit. Older centre-line mounts and
        // synthetic knots retain the old radius when no face is available.
        const double face=d>=t->radius*.5 && d<=t->radius+.30?d:t->radius;
        return t->p + out * (face + kHang);
    }
    return t->p - DVec3{0, t->radius + kHang, 0};
}

double Field::hoist_limit_kg(const Fixture& f) const {
    const double g = cfg_.rules.haul.gravity;
    if (f.on.on == HitchOn::Tree) {  // the trunk takes the pull a little off its axis
        const auto t = tether(f.on);
        if (!t) return 0;
        const double r = std::max(.01, t->radius);
        return std::min(kHoistLimitKg, kBend * kPi * r * r * r / 4 / (g * (r + kHang)));
    }
    const Timber* t = nullptr;
    if (f.on.on == HitchOn::Member) {
        const auto it = s_.members.find(uint32_t(f.on.id));
        if (it == s_.members.end() || s_.unsecured.contains(it->first)) return 0;
        t = &it->second.timber;
    } else if (f.on.on == HitchOn::Log) {
        const auto it = s_.logs.find(uint32_t(f.on.id));
        if (it == s_.logs.end() || it->second.where != Where::Ground) return 0;
        t = &it->second.timber;
    }
    if (!t || t->length_mm <= 0) return 0;
    // As a beam carried at both ends with the load where the block is.
    const double len = t->length_mm * .001, x = std::clamp(f.on.along_mm * .001, 0., len);
    const double lever = std::max(.02, x * (len - x) / len);
    double modulus;
    if (t->shape == Shape::Round) {
        const double d = (t->a_mm + (t->b_mm - t->a_mm) * x / len) * .001;
        modulus = kPi * d * d * d / 32;
    } else {  // laid flat, the weaker way
        const double w = std::max(t->a_mm, t->b_mm) * .001, h = std::min(t->a_mm, t->b_mm) * .001;
        modulus = w * h * h / 6;
    }
    return std::min(kHoistLimitKg, kBend * modulus / (g * lever));
}

bool Field::line_clear(const DVec3& from, const DVec3& to, uint32_t except) const {
    const DVec3 mid = lerp3(from, to, .5);
    const double half = length(to - from) * .5;
    for (const auto& [id, m] : s_.members) {
        if (id == except) continue;
        const DVec3 a = metres(m.a), b = metres(m.b);
        if (length(lerp3(a, b, .5) - mid) > half + length(b - a) * .5 + .5) continue;
        const double clear = half_thickness(m.timber) + .03;
        for (int i = 0; i <= 24; ++i) {
            double u;
            if (point_gap(lerp3(from, to, i / 24.), a, b, u) < clear) return false;
        }
    }
    return true;
}

bool Field::load_hangs() const {
    if (!tied_ || !hoist_ || !loose_.contains(tied_)) return false;
    double kg = 0;
    for (uint32_t id : lashed_to(tied_))
        if (auto it = loose_.find(id); it != loose_.end()) kg += it->second.body.mass_kg;
    return loose_.at(tied_).rope.tension_n > .3 * kg * cfg_.rules.haul.gravity;
}

bool Field::belay() {
    if (!tied_ || !hoist_ || !who_.block || !loose_.contains(tied_)) return false;
    const auto it = s_.fixtures.find(who_.block);
    if (it == s_.fixtures.end() || it->second.item != item::Block || it->second.line) return false;
    const Loose& lead = loose_.at(tied_);
    if (!lead.boards.empty() || lead.rope.hand) return false;  // a bundle of boards has no lashings to hold it together
    const Log& tied = s_.logs.at(tied_);
    const auto sheave = fixture_point(it->second);
    if (!sheave) return false;
    const DVec3 knot = lerp3(lead.body.a, lead.body.b, lead.rope.at);
    Change c;
    c.what = Do::Belay;
    c.fixture = it->second;
    c.fixture.line = tied_;
    c.fixture.knot_mm = std::clamp((int32_t)std::lround(lead.rope.at * tied.timber.length_mm), 0, tied.timber.length_mm);
    c.fixture.line_mm = std::clamp((int32_t)std::lround(length(*sheave - knot) * 1000), 100, 10000);
    c.pack = {{item::Rope, -1}};
    const auto load = lashed_to(tied_);
    for (uint32_t id : load) {
        const auto moving = loose_.find(id);
        if (moving == loose_.end()) return false;
        for (const auto& [piece, pose] : unpack(id, moving->second.body)) {
            Log l = s_.logs.at(piece);
            l.where = Where::Slung, l.holder = c.fixture.id, l.held_mm = 0;
            l.a = spot(pose.a), l.b = spot(pose.b);
            c.logs.push_back(l);
        }
    }
    if (commit(c) != Deny::None) return false;
    hoist_.reset();
    tied_ = 0, pace_ = 1;
    for (uint32_t id : load) loose_.erase(id);
    std::erase_if(taut_, [&](const auto& k) {
        return !s_.lashings.count(k.first) || std::find(load.begin(), load.end(), s_.lashings.at(k.first).a) != load.end();
    });
    return true;
}

bool Field::take_line(uint32_t id) {
    const auto it = s_.fixtures.find(id);
    if (tied_ || job_ || it == s_.fixtures.end() || !it->second.line) return false;
    const Fixture f = it->second;
    const auto sheave = fixture_point(f);
    if (!sheave || flat_length(*sheave - who_.feet) > 5.5) return false;
    Change c;
    c.what = Do::Unbelay;
    c.fixture = f;
    c.fixture.line = 0, c.fixture.knot_mm = 0, c.fixture.line_mm = 0;
    for (const auto& [key, l] : s_.logs)
        if (l.where == Where::Slung && l.holder == f.id) {
            Log down = l;
            down.where = Where::Ground, down.holder = 0, down.held_mm = 0;
            c.logs.push_back(down);
        }
    c.pack = {{item::Rope, 1}};
    if (commit(c) != Deny::None) return false;
    Order o;
    o.what = Do::Tie;
    o.target = f.line;
    o.along[0] = f.knot_mm;
    tie(o);
    loose_.at(tied_).rope.length = f.line_mm * .001;  // exactly as it was tied off: nothing drops
    hoist_ = *sheave;
    return true;
}

// A fixture comes down when what held it goes: the tree is felled, the beam taken down or cut away, the log
// carried off. What hung from a block falls with it.
void Field::check_fixtures(std::vector<Report>& out) {
    if (s_.fixtures.empty() || tick() % 30) return;
    for (const auto& [id, f] : std::map<uint32_t, Fixture>(s_.fixtures)) {
        if (fixture_point(f)) continue;
        Change c;
        c.what = Do::Unfix;
        c.fixture = f;
        for (const auto& [key, l] : s_.logs)
            if (l.where == Where::Slung && l.holder == id) {
                Log down = l;
                down.where = Where::Ground, down.holder = 0, down.held_mm = 0;
                c.logs.push_back(down);
            }
        std::vector<Stack> items{{f.item, 1}};
        if (f.line) items.push_back({item::Rope, 1});
        uint32_t next = s_.next_id;
        add_pile(c, metres(f.on.at), items, next);
        if (commit(c) != Deny::None) return;
        for (const Log& l : c.logs) wake(l.id);
        out.push_back({0, Do::Unfix, Phase::Note, Deny::None,
                       f.line ? "The block came down, and the load with it" : f.item == item::Torch ? "A torch fell" : "A block fell", {}, 0});
    }
}

}  // namespace forge::play
