// Fire on things: a tree, a log, a built piece, a camp, a patch of ground. A lit torch sets one going; it grows,
// spreads to what is near and dry, goes out in hard rain, and burns away what it was on. Whoever stands in it is
// burned, as they are standing in a campfire. Every step is one Change in the journal, as fixtures are, so a
// fire comes back the same after a reload and a replay. Timing is in ticks (60 a second).
#include "forge/gameplay/Field.hpp"
#include "forge/gameplay/WaterPatch.hpp"
#include "forge/gameplay/LandingCabin.hpp"

#include <algorithm>
#include <cmath>

namespace forge::play {

namespace {
constexpr int kSecond = 60;
constexpr double kChest = 1.35;

uint64_t mix(uint64_t a, uint64_t b, uint64_t c) {
    uint64_t x = a * 0x9e3779b97f4a7c15ull ^ (b + 0x632be59bd9b4e019ull) * 0xbf58476d1ce4e5b9ull ^ c * 0x94d049bb133111ebull;
    x ^= x >> 31; x *= 0xbf58476d1ce4e5b9ull; x ^= x >> 27; x *= 0x94d049bb133111ebull;
    return x ^ (x >> 31);
}
bool exposed_to_rain(const FieldWorld& world,const FieldState& state,BurnOn on,DVec3 at) {
    if (on==BurnOn::Tree || on==BurnOn::Camp) return true;
    if (world.sheltered(at)) return false;
    at.y+=.08;
    return std::none_of(state.camps.begin(),state.camps.end(),[&](const auto& v){return sheltered_by(v.second,at);});
}
double flat_gap(const DVec3& a, const DVec3& b) { return length(flattened(a - b)); }
}  // namespace

bool Field::burns(BurnOn on, uint64_t what) const {
    return on != BurnOn::Ground && std::any_of(s_.blazes.begin(), s_.blazes.end(), [&](const auto& e) {
        return e.second.on == on && e.second.what == what;
    });
}

double Field::blaze_heat(const Blaze& b) const {
    const double age = double(tick() - b.lit), life = b.life;
    if (age < 0 || age >= life || life <= 0) return 0;
    const double rise = std::min(life * .25, 15. * kSecond);
    return std::clamp(std::min(age / rise, (life - age) / (life * .2)), 0., 1.);
}

std::optional<DVec3> Field::blaze_point(const Blaze& b) const {
    switch (b.on) {
        case BurnOn::Ground: return metres(b.at);
        case BurnOn::Tree: {
            const DVec3 foot = metres(b.at);
            for (const Trunk& t : world_.trunks(foot.x, foot.z, 1.5))
                if (t.key == b.what) return t.foot + DVec3{0, t.height * .55, 0};
            return foot + DVec3{0, 6, 0};  // not streamed in: where it was
        }
        case BurnOn::Log: {
            const auto it = s_.logs.find(uint32_t(b.what));
            if (it == s_.logs.end() || it->second.where != Where::Ground) return {};
            const LogBody body = body_now(it->first);
            return lerp3(body.a, body.b, .5);
        }
        case BurnOn::Member: {
            const auto it = s_.members.find(uint32_t(b.what));
            if (it == s_.members.end()) return {};
            return lerp3(metres(it->second.a), metres(it->second.b), .5);
        }
        case BurnOn::Camp: {
            const auto it = s_.camps.find(uint32_t(b.what));
            if (it == s_.camps.end()) return {};
            return metres(it->second.plan.at) + DVec3{0, 1, 0};
        }
    }
    return {};
}

// How long it burns, from how much of it there is: a tree from its girth, wood from its volume, a tent quickly.
int32_t Field::blaze_life(BurnOn on, uint64_t what, const DVec3& at) const {
    double seconds = 0;
    auto wood = [](int64_t cm3) { return std::clamp(25. + cm3 * 1e-6 * 400., 25., 240.); };
    switch (on) {
        case BurnOn::Ground: seconds = 25; break;
        case BurnOn::Tree:
            for (const Trunk& t : world_.trunks(at.x, at.z, 2.))
                if (t.key == what) seconds = std::clamp(90. + 200. * t.radius, 90., 240.);
            break;
        case BurnOn::Log:
            if (const auto it = s_.logs.find(uint32_t(what)); it != s_.logs.end())
                seconds = wood(it->second.timber.volume_cm3 + it->second.branches_cm3);
            break;
        case BurnOn::Member:
            if (const auto it = s_.members.find(uint32_t(what)); it != s_.members.end()) seconds = wood(it->second.timber.volume_cm3);
            break;
        case BurnOn::Camp:
            if (const auto it = s_.camps.find(uint32_t(what)); it != s_.camps.end()) {
                const CampKind k = it->second.plan.kind;
                seconds = k == CampKind::Tarp ? 25 : k == CampKind::Tent ? 40 : k == CampKind::Chest ? 60 : k == CampKind::Bench ? 90 : 240;
            }
            break;
    }
    return int32_t(seconds * kSecond);
}

std::string Field::ignite_problem(BurnOn on, uint64_t what, const DVec3& at) const {
    if (!count_of(s_.pack, item::Torch)) return "You need a lit torch";
    if (length(at - (who_.feet + DVec3{0, kChest, 0})) > cfg_.rules.reach_m + 1.) return "Out of reach";
    if (s_.blazes.size() >= kMaxBlazes) return "Too much is burning already";
    if (on==BurnOn::Ground && damp_ground(world_,s_,at,125)) return "The ground is wet";
    if (on==BurnOn::Ground && world_.habitat(at.x,at.z).water>=kWaterEdge) return "Under water";
    if (weather_.rain_pct >= 60 && exposed_to_rain(world_,s_,on,at)) return "Too wet to catch";
    if (burns(on, what)) return "It is burning already";
    Blaze b;
    b.on = on, b.what = what;
    if (!burnable(s_, b)) return on == BurnOn::Tree ? "It has burned already" : on == BurnOn::Camp ? "That will not burn" : "That will not catch";
    if (!blaze_life(on, what, at)) return "That will not catch";
    return {};
}

uint32_t Field::ignite(BurnOn on, uint64_t what, const DVec3& at) {
    if (job_ || !ignite_problem(on, what, at).empty()) return 0;
    Change c;
    c.what = Do::Ignite;
    c.blaze.id = s_.next_id;
    c.blaze.on = on;
    c.blaze.what = what;
    c.blaze.lit = tick();
    c.blaze.life = blaze_life(on, what, at);
    DVec3 place = at;
    if (on == BurnOn::Tree)
        for (const Trunk& t : world_.trunks(at.x, at.z, 2.)) if (t.key == what) place = t.foot;
    if (on == BurnOn::Camp) place = metres(s_.camps.at(uint32_t(what)).plan.at);
    c.blaze.at = spot(place);
    return commit(c) == Deny::None ? c.blaze.id : 0;
}

void Field::burn_blazes(std::vector<Report>& out) {
    scorched_ = false;
    if (tick() % 30) return;
    auto note = [&](const char* t) { out.push_back({0, Do::None, Phase::Note, Deny::None, t, {}, 0}); };
    // Whoever stands in a fire is burned: in a blaze at full heat about 8 points a second, in a campfire 5.
    const DVec3 feet = who_.feet, chest = feet + DVec3{0, .9, 0};
    int32_t harm = 0;
    for (const auto& [id, f] : s_.fires)
        if (f.lit && f.heat >= 300 && flat_gap(feet, metres(f.at)) < .55 && std::abs(feet.y - metres(f.at).y) < .8) harm = 2500;
    for (const auto& [id, b] : s_.blazes) {
        const double heat = blaze_heat(b);
        const auto p = heat > .25 ? blaze_point(b) : std::nullopt;
        if (!p) continue;
        bool in = false;
        double u = 0;
        switch (b.on) {
            case BurnOn::Ground: in = flat_gap(feet, *p) < 1.1 && std::abs(feet.y - p->y) < 1.; break;
            case BurnOn::Tree: in = flat_gap(feet, metres(b.at)) < 1.2 && feet.y < metres(b.at).y + 3; break;
            case BurnOn::Log: {
                const LogBody body = body_now(uint32_t(b.what));
                in = point_gap(chest, body.a, body.b, u) < body.radius(u) + .75;
                break;
            }
            case BurnOn::Member: {
                const Member& m = s_.members.at(uint32_t(b.what));
                in = point_gap(chest, metres(m.a), metres(m.b), u) < half_thickness(m.timber) + .7;
                break;
            }
            case BurnOn::Camp: {
                const SitePlan& plan = s_.camps.at(uint32_t(b.what)).plan;
                in = in_camp(plan, feet, .3) && feet.y < metres(plan.at).y + 3;
                break;
            }
        }
        if (in) harm = std::max(harm, int32_t(4000 * heat));
    }
    if (harm) {
        scorched_ = true;
        body_.harm(harm);
        if (tick() % kSecond == 0) note("You are burning");
    }
    if (s_.blazes.empty()) return;

    const int32_t rain = weather_.rain_pct;
    const double dry = std::clamp(1.-rain/60.,0.,1.);
    int caught = 0;  // at most two new fires a second, so a forest burns over minutes, not in a moment
    for (const auto& [id, b] : std::map<uint32_t, Blaze>(s_.blazes)) {
        if (!s_.blazes.contains(id)) continue;
        const auto p = blaze_point(b);
        Change c;
        c.blaze = b;
        if (!p) {  // what it was on is gone: carried off, cut up, built in elsewhere
            c.what = Do::Douse;
            commit(c);
            continue;
        }
        if (tick() >= b.lit + b.life) {
            c.what = Do::BurnOut;
            const char* text = "A fire burned out";
            if (b.on == BurnOn::Log) {
                const Log& l = s_.logs.at(uint32_t(b.what));
                c.logs_gone = {l.id};
                c.wood_waste = l.timber.volume_cm3 + l.branches_cm3;
                text = "A log burned away";
            } else if (b.on == BurnOn::Member) {
                c.members_gone = {uint32_t(b.what)};
                c.wood_waste = s_.members.at(uint32_t(b.what)).timber.volume_cm3;
                text = "A built piece burned through";
            } else if (b.on == BurnOn::Camp) {
                text = "The camp burned down";
            } else if (b.on == BurnOn::Tree) {
                text = "A tree burned out";
            }
            if (commit(c) == Deny::None) note(text);
            continue;
        }
        if (b.on==BurnOn::Ground && (world_.habitat(p->x,p->z).water>=kWaterEdge ||
            damp_ground(world_,s_,*p,500))) {
            c.what=Do::Douse;
            if (commit(c)==Deny::None) note("Water put the ground fire out");
            continue;
        }
        // Exterior roofs and tree crowns catch rain even if the centre is sheltered.
        const bool exposed=exposed_to_rain(world_,s_,b.on,*p);
        const int soak=std::max(0,rain-20);
        const int rate=b.on==BurnOn::Ground?8:b.on==BurnOn::Tree?2:4;
        if (exposed && int(mix(b.id,tick(),7)%1000)<soak*soak*rate/80) {
            c.what = Do::Douse;
            if (commit(c) == Deny::None) note("The rain put a fire out");
            continue;
        }
        const double heat = blaze_heat(b);
        if ((exposed && dry<=0) || tick() % kSecond || heat < .6 || caught >= 2 || s_.blazes.size() >= kMaxBlazes) continue;
        // Spread to what is near: a burning crown to the crowns around it, anything else to what it touches.
        auto chance = [&](uint64_t key, double base) { return mix(b.id, key, tick()) % 100000 < uint64_t(100000 * base * heat * (exposed?dry:1.)); };
        auto catch_on = [&](BurnOn on, uint64_t what, const DVec3& at) {
            if (caught >= 2 || burns(on, what)) return;
            if (on==BurnOn::Ground && damp_ground(world_,s_,at,125)) return;
            if (rain>=60 && exposed_to_rain(world_,s_,on,at)) return;
            Blaze n;
            n.on = on, n.what = what;
            if (!burnable(s_, n)) return;
            Change k;
            k.what = Do::Ignite;
            k.blaze = n;
            k.blaze.id = s_.next_id;
            k.blaze.lit = tick();
            k.blaze.life = blaze_life(on, what, at);
            k.blaze.at = spot(at);
            if (k.blaze.life > 0 && commit(k) == Deny::None) ++caught;
        };
        const double reach = b.on == BurnOn::Tree ? 3.5 : b.on == BurnOn::Ground ? 1.3 : b.on == BurnOn::Log ? 1.5 : 2.;
        double crown = 0;
        if (b.on == BurnOn::Tree)
            for (const Trunk& t : world_.trunks(metres(b.at).x, metres(b.at).z, 1.5)) if (t.key == b.what) crown = t.crown;
        for (const Trunk& t : world_.trunks(p->x, p->z, reach + 8)) {
            if (t.key == b.what && b.on == BurnOn::Tree) continue;
            const double gap = b.on == BurnOn::Tree ? flat_gap(metres(b.at), t.foot) - crown - t.crown : flat_gap(*p, t.foot) - t.radius;
            // Green crowns seldom carry fire: a neighbour catches from a burning tree perhaps one time in three or
            // five over its whole burning, more where the crowns interlock. At a tenth a second each, the first
            // in-game test lit one tree and burned 242 in five minutes.
            const double near = std::clamp((1.5 - gap) / 1.5, 0., 2.);
            if (gap < (b.on == BurnOn::Tree ? 1.5 : reach) && chance(t.key, b.on == BurnOn::Tree ? .003 * near : .03)) catch_on(BurnOn::Tree, t.key, t.foot);
        }
        double u = 0;
        for (const auto& [lid, l] : s_.logs) {
            if (l.where != Where::Ground || (b.on == BurnOn::Log && lid == b.what) || flat_gap(metres(l.a), *p) > 30) continue;
            const LogBody body = body_now(lid);
            if (point_gap(*p, body.a, body.b, u) - body.radius(u) < reach * .8 && chance(lid, .2)) catch_on(BurnOn::Log, lid, lerp3(body.a, body.b, u));
        }
        for (const auto& [mid, m] : s_.members) {
            if ((b.on == BurnOn::Member && mid == b.what) || flat_gap(metres(m.a), *p) > 30) continue;
            const DVec3 a = metres(m.a), e = metres(m.b);
            if (point_gap(*p, a, e, u) - half_thickness(m.timber) < reach * .8 && chance(mid, .2)) catch_on(BurnOn::Member, mid, lerp3(a, e, u));
        }
        for (const auto& [cid, camp] : s_.camps) {
            if (cid == kLandingCabin || (b.on == BurnOn::Camp && cid == b.what) || !camp.stage) continue;
            const bool cloth = camp.plan.kind == CampKind::Tent || camp.plan.kind == CampKind::Tarp;
            if (in_camp(camp.plan, *p, reach * .6) && chance(cid, cloth ? .35 : .15))
                catch_on(BurnOn::Camp, cid, metres(camp.plan.at));
        }
    }
}

}  // namespace forge::play
