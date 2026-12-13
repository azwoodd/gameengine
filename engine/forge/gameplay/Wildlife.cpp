#include "forge/gameplay/Wildlife.hpp"

#include <algorithm>

#include "forge/geo/Hash.hpp"

namespace forge::play {

namespace {
constexpr double kDt = 1 / 60.0;
double draw(const Animal& a, uint64_t n) { return hash01(hash_combine(hash_combine(a.key, a.choices), n)); }
double wrap(double a) { return std::remainder(a, 2 * kPi); }
double yaw_to(const DVec3& d) { return std::atan2(-d.x, -d.z); }
DVec3 heading(double yaw) { return {-std::sin(yaw), 0, -std::cos(yaw)}; }
}  // namespace

const char* mood_name(Mood m) {
    static const char* n[] = {"idle", "graze", "walk", "drink", "alert", "flee", "return"};
    return (size_t)m < std::size(n) ? n[(size_t)m] : "?";
}

const AnimalRules& animal_rules(AnimalKind k) {
    static const AnimalRules rules[] = {
        {.8, 7.5, 3.2, 32, 60, 8, 35, 55, 14, .45, .9, 900},    // red deer
        {.6, 5.5, 4.5, 20, 40, 5, 45, 35, 8, .22, .9, 600},     // red fox
    };
    return rules[(size_t)k % 2];
}

bool can_stand(const FieldWorld& w, const AnimalRules& r, const DVec3& p, double boundary) {
    if (flat_length(p) > boundary || w.habitat(p.x, p.z).water >= kDryLimit) return false;
    const DVec3 n = ground_normal(w, p.x, p.z, .5);
    if (std::hypot(n.x, n.z) > r.step_up * n.y) return false;
    for (const Trunk& t : w.trunks(p.x, p.z, r.radius + 1.5))
        if (flat_length(t.foot - p) < t.radius + r.radius) return false;
    for (const Boulder& b : w.boulders(p.x, p.z, r.radius + 4))
        if (b.centre.y + b.radius > w.ground(p.x, p.z) + .25 && flat_length(b.centre - p) < b.radius + r.radius) return false;
    return true;
}

bool Wildlife::add(const FieldWorld& w, uint64_t key, AnimalKind kind, const DVec3& at) {
    remove(key);
    Animal a;
    a.key = key;
    a.kind = kind;
    for (int i = 0; i < 40; ++i) {
        const double turn = 2 * kPi * hash01(hash_combine(key, 100 + (uint64_t)i)), out = i * .4;
        const DVec3 p = on_ground(w, at.x + out * std::cos(turn), at.z + out * std::sin(turn));
        if (!can_stand(w, animal_rules(kind), p, boundary_)) continue;
        a.p = a.home = a.goal = p;
        a.yaw = wrap(2 * kPi * hash01(hash_combine(key, 7)));
        all_.push_back(a);
        return true;
    }
    return false;
}

void Wildlife::remove(uint64_t key) {
    std::erase_if(all_, [&](const Animal& a) { return a.key == key; });
}

void Wildlife::decide(const FieldWorld& w, Animal& a, int64_t tick) {
    const AnimalRules& r = animal_rules(a.kind);
    ++a.choices;
    const double pick = draw(a, 0), hold = draw(a, 1);
    if (flat_length(a.home - a.p) > r.home_m * .6) {
        a.mood = Mood::Return;
        a.goal = a.home;
        a.until = tick + 60 * 60;
        return;
    }
    if (pick < .45) {
        a.mood = a.kind == AnimalKind::Deer ? Mood::Graze : Mood::Idle;
        a.until = tick + 240 + (int64_t)(600 * hold);
    } else if (pick < .6) {
        a.mood = Mood::Idle;
        a.until = tick + 120 + (int64_t)(300 * hold);
    } else {
        a.mood = Mood::Walk;
        a.until = tick + 60 * 25;
        for (uint64_t i = 0; i < 8; ++i) {
            const double turn = 2 * kPi * draw(a, 10 + i), out = r.home_m * (.15 + .4 * draw(a, 30 + i));
            a.goal = on_ground(w, a.home.x + out * std::cos(turn), a.home.z + out * std::sin(turn));
            if (can_stand(w, r, a.goal, boundary_)) return;
        }
        a.mood = Mood::Idle;
        a.until = tick + 120;
    }
}

void Wildlife::move(const FieldWorld& w, Animal& a, int64_t, const Disturbance& d) {
    const AnimalRules& r = animal_rules(a.kind);
    const bool fleeing = a.mood == Mood::Flee, going = fleeing || a.mood == Mood::Walk || a.mood == Mood::Return;
    double want = 0, best = a.yaw;
    if (going) {
        want = fleeing ? r.run : r.walk;
        // Look along a fan of headings and take the clearest one that still goes the right way.
        const DVec3 to = fleeing ? a.p - a.threat : a.goal - a.p;
        const double ideal = length(flattened(to)) > 1e-6 ? yaw_to(to) : a.yaw;
        const double look = fleeing ? 4.0 : 1.6;
        double score = -1e9;
        for (int i = -8; i <= 8; ++i) {
            const double yaw = ideal + i * kPi / 8;
            double clear = 0;
            for (double s : {.35, .7, 1.0}) {
                const DVec3 at = on_ground(w, a.p.x + heading(yaw).x * look * s, a.p.z + heading(yaw).z * look * s);
                if (!can_stand(w, r, at, boundary_)) break;
                bool hot = false;
                for (const DVec3& f : d.fires) hot |= flat_length(f - at) < r.fire_m && flat_length(f - at) < flat_length(f - a.p);
                if (hot) break;
                clear = s;
            }
            const double value = 3 * clear - std::abs(i) * .22 - .12 * std::abs(wrap(yaw - a.yaw));
            if (clear > 0 && value > score) score = value, best = yaw;
        }
        if (score < -1e8) want = 0;
    } else if (a.mood == Mood::Alert) {
        best = yaw_to(a.threat - a.p);
    }
    const double turn = wrap(best - a.yaw);
    a.yaw = wrap(a.yaw + std::clamp(turn, -r.turn * kDt, r.turn * kDt));
    if (std::abs(turn) > .9) want *= .25;
    a.speed += std::clamp(want - a.speed, -8 * kDt, 5 * kDt);
    if (a.speed < .01) return;
    const DVec3 next = on_ground(w, a.p.x + heading(a.yaw).x * a.speed * kDt, a.p.z + heading(a.yaw).z * a.speed * kDt);
    if (can_stand(w, r, next, boundary_)) a.p = next;
    else a.speed = 0;  // keep the mood: a cornered animal stays afraid and tries another way
}

void Wildlife::step(const FieldWorld& w, int64_t tick, const Disturbance& d) {
    std::vector<size_t> scared;
    for (size_t i = 0; i < all_.size(); ++i) {
        Animal& a = all_[i];
        const AnimalRules& r = animal_rules(a.kind);
        const double away = flat_length(a.p - d.person);
        const double seen = r.sight * (d.crouched ? .35 : d.speed > .2 ? 1 : .55);
        const double heard = d.blow ? r.hearing : d.speed > 3.5 ? r.hearing * .6 : 0;
        const bool hidden = w.blocked(a.p + DVec3{0, 1, 0}, d.person + DVec3{0, 1.4, 0});
        const bool noticed = away < r.near_m * .5 || away < heard || (away < seen && !hidden);
        const bool bolt = away < r.near_m * (d.crouched ? .5 : 1) || away < heard || (noticed && away < seen * .5 && d.speed > .2);
        if (bolt) {
            if (a.mood != Mood::Flee) scared.push_back(i);
            a.mood = Mood::Flee;
            a.threat = d.person;
            a.alarmed = tick;
        } else if (a.mood == Mood::Flee) {
            if (away >= r.safe_m) a.mood = Mood::Alert, a.until = tick + 180;
            else if (noticed || away < seen) a.threat = d.person;
        } else if (noticed && tick - a.alarmed > r.calm_ticks) {
            a.mood = Mood::Alert;
            a.threat = d.person;
            a.alarmed = tick;
            a.until = tick + 240;
        } else if (tick >= a.until || ((a.mood == Mood::Walk || a.mood == Mood::Return) && flat_length(a.goal - a.p) < 1)) {
            if (a.mood == Mood::Alert && tick - a.alarmed < r.calm_ticks && away < r.safe_m) a.until = tick + 120;
            else decide(w, a, tick);
        }
    }
    // One bolting deer sets off the others near it.
    for (size_t i : scared)
        for (Animal& b : all_)
            if (b.kind == all_[i].kind && b.mood != Mood::Flee && flat_length(b.p - all_[i].p) < 20)
                b.mood = Mood::Flee, b.threat = d.person, b.alarmed = tick;
    for (Animal& a : all_) move(w, a, tick, d);
}

}  // namespace forge::play
