#include "forge/gameplay/Campfire.hpp"

#include <algorithm>

#include "forge/gameplay/Forage.hpp"

namespace forge::play {

bool cooked(const CookPlace& c) {
    const Recipe* r = c.recipe ? find_recipe(c.recipe) : nullptr;
    return r && c.done >= r->ticks;
}

int64_t burn_mg_per_tick(const Fire& f, const FireRules& r) {
    const int64_t load = std::clamp<int64_t>(f.fuel_mg / 1000, 0, r.burn_full_g);
    const int64_t per_hour = r.burn_low_g_h + (int64_t)(r.burn_high_g_h - r.burn_low_g_h) * load / r.burn_full_g;
    return std::max<int64_t>(1, per_hour * 1000 / kGameHour);
}

FireChange burn(Fire& f, const FireRules& r, int32_t rain_pct, bool sheltered) {
    FireChange out;
    const int32_t rain = sheltered ? 0 : std::clamp(rain_pct, 0, 100);
    // Heavy rain soaks an unlit fire in about a game hour. It dries in six, and beside its own flame in two.
    f.wet = std::clamp(f.wet + rain * 140 / 100 - (f.lit ? 70 : rain ? 0 : 23), 0, 1'000'000);
    if (f.lit) {
        const int64_t burnt = std::min(f.fuel_mg, burn_mg_per_tick(f, r));
        f.fuel_mg -= burnt;
        const int64_t supply = std::min<int64_t>(1400, f.fuel_mg / r.full_heat_g);
        const int32_t target = (int32_t)std::clamp<int64_t>(supply - rain * 4 - f.wet / 5000, 0, 1000);
        f.heat += target > f.heat ? 1 : target < f.heat ? -1 : 0;
        if (!f.fuel_mg || (f.heat == 0 && target == 0)) {
            out.went_out = true;
            out.drowned = supply > 0;  // water put it out, not the lack of fuel
            if (!out.drowned) f.fuel_mg = 0;  // the last few grams glow away
            f.lit = false;
            f.embers = out.drowned ? 0 : (int32_t)((int64_t)r.ember_ticks * std::max(f.heat, 250) / 1000);
        }
    } else {
        if (f.embers > 0) f.embers = std::max(0, f.embers - 1 - rain / 5);
        const int32_t floor = f.embers > 0 ? 180 : 0;
        if (f.heat > floor) --f.heat;
        else if (f.heat < floor && f.embers > 0) ++f.heat;
    }
    if (f.heat >= r.cook_heat)
        for (int i = 0; i < kCookPlaces; ++i) {
            CookPlace& c = f.cooking[(size_t)i];
            if (!c.recipe || cooked(c)) continue;
            ++c.done;
            if (cooked(c)) out.cooked |= 1u << i;
        }
    return out;
}

double hours_left(const Fire& f, const FireRules& r) {
    if (!f.lit) return 0;
    Fire g = f;
    int64_t ticks = 0;  // a minute at a time: the rate changes slowly
    while (g.fuel_mg > 0 && ticks < 200 * kGameHour) g.fuel_mg -= 120 * burn_mg_per_tick(g, r), ticks += 120;
    return (double)ticks / kGameHour;
}

int32_t warmth_at(const Fire& f, const FireRules& r, double d) {
    return d >= r.warm_radius_m ? 0 : (int32_t)(f.heat * 0.28 * (1 - d / r.warm_radius_m));
}

int32_t fuel_g(ItemId i) {
    switch (i) {
        case item::Stick:
        case item::Firewood:
        case item::Bark:
        case item::Tinder: return find_item(i)->mass_g;
        default: return 0;
    }
}

FireSite check_fire_site(const FieldWorld& w, const FireRules& r, const DVec3& at, const std::vector<Fire>& others) {
    if (w.habitat(at.x, at.z).water >= kDryLimit) return FireSite::Wet;
    const DVec3 n = ground_normal(w, at.x, at.z);
    if (std::hypot(n.x, n.z) > r.max_slope * n.y) return FireSite::Steep;
    for (const Trunk& t : w.trunks(at.x, at.z, r.trunk_gap_m + 2))
        if (flat_length(t.foot - at) < r.trunk_gap_m + t.radius) return FireSite::TreeTooClose;
    for (const Boulder& b : w.boulders(at.x, at.z, 4))
        if (length(b.centre - at) < b.radius + .5) return FireSite::RockInTheWay;
    for (const Fire& f : others)
        if (f.stones > 0 && flat_length(metres(f.at) - at) < r.fire_gap_m) return FireSite::FireTooClose;
    return FireSite::Ok;
}

}  // namespace forge::play
