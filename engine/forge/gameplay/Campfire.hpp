#pragma once
// A stone-ringed campfire in whole numbers: laying, lighting, burning, rain, embers and cooking places.
// Pure: one call per 60 Hz tick, no clock, weather source or inventory of its own.
//
// Fuel is milligrams and only ever goes down by burning. `heat` runs from 0 to 1000 and is what cooking,
// warmth and the picture of the flame should read. Rain soaks an uncovered fire: a small one goes out and
// a well-fed one lives. Embers stay after the flames and take new fuel without a fire drill.
#include <array>

#include "forge/gameplay/FieldWorld.hpp"
#include "forge/gameplay/Items.hpp"

namespace forge::play {

constexpr int kCookPlaces = 3;

struct FireRules {
    int32_t ring_stones = 8;
    int32_t tinder = 1, kindling = 3;       // spent when the fire is lit, and sticks when it is laid
    int32_t build_ticks = 300, light_ticks = 360;
    int32_t max_fuel_g = 12'000;
    int32_t burn_low_g_h = 350, burn_high_g_h = 2400;  // per game hour: banked, and with a full load
    int32_t burn_full_g = 9000;             // the load that burns at the high rate
    int32_t full_heat_g = 1500;             // this much dry fuel gives full heat
    int32_t ember_ticks = 3 * 7200;         // after a full-heat fire
    int32_t cook_heat = 350;
    int32_t too_wet = 600'000;              // wetness at which tinder will not catch
    double max_slope = 0.27;                // about 15 degrees
    double trunk_gap_m = 1.2, fire_gap_m = 3.0;
    double warm_radius_m = 5.0;
};

struct CookPlace {
    uint32_t recipe = 0;   // 0: empty
    int32_t done = 0;      // ticks of heat so far
    bool operator==(const CookPlace&) const = default;
};

struct Fire {
    uint32_t id = 0;
    Spot at;
    int32_t stones = 0;
    int64_t fuel_mg = 0;
    int32_t wet = 0;       // 0..1,000,000
    int32_t heat = 0;      // 0..1000
    int32_t embers = 0;    // ticks left
    bool lit = false;
    std::array<CookPlace, kCookPlaces> cooking{};
    bool operator==(const Fire&) const = default;
};

struct FireChange {  // what one tick did, for prompts and for deciding when to save
    bool went_out = false, drowned = false;
    uint32_t cooked = 0;   // bit per place that became ready on this tick
};
FireChange burn(Fire& f, const FireRules& r, int32_t rain_pct, bool sheltered);

bool cooked(const CookPlace& c);
int64_t burn_mg_per_tick(const Fire& f, const FireRules& r);
// Game hours this fire lasts with no more fuel, in dry weather.
double hours_left(const Fire& f, const FireRules& r);
// Tenths of a degree C felt at a distance.
int32_t warmth_at(const Fire& f, const FireRules& r, double distance_m);
// Burnable mass of one unit in grams, 0 for anything that does not burn.
int32_t fuel_g(ItemId item);

enum class FireSite : uint8_t { Ok = 0, Wet, Steep, TreeTooClose, FireTooClose, RockInTheWay };
FireSite check_fire_site(const FieldWorld& w, const FireRules& r, const DVec3& at, const std::vector<Fire>& others);

}  // namespace forge::play
