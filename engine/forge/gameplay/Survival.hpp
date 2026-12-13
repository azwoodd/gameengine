#pragma once
// Survival prototype: health, hunger, thirst and energy, the game clock and simulated weather, as one
// fixed 60 Hz simulation with a read-only snapshot for the HUD. No renderer, input, inventory or save.
//
// Units. All four meters run from 0 to max_points and full is best, hunger and thirst included. Rates and
// effects are milli-points, rates per game hour. Levels are exact integers (kPoint units to a point), so a
// replay gives the same state however ticks are grouped into frames. Temperature is tenths of a degree C.
//
// Every number in SurvivalRules and Climate is a provisional test value for playtesting. Weather is
// invented from a seed. It is not a forecast or the climate of the landing.
#include <array>
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

#include "forge/gameplay/ItemWheel.hpp"

namespace forge::play {

constexpr int kSurvivalHz = 60;
// One point. A rate of r milli-points per game hour at s game seconds per second adds exactly r * s a tick.
constexpr int64_t kPoint = 1000LL * 3600 * kSurvivalHz;

enum Stat : int { kHealth = 0, kHunger, kThirst, kEnergy, kStats };
enum class Exertion : uint8_t { Rest = 0, Still, Walk, Run, Work };
constexpr int kExertions = 5;

struct NeedRates { int32_t hunger = 0, thirst = 0, energy = 0; };  // milli-points per game hour

struct SurvivalRules {
    int32_t max_points = 100;
    int32_t game_seconds_per_second = 30;  // the live Game::clock_rate, a 48 minute day
    std::array<NeedRates, kExertions> rates{{
        {-1500, -2500, 12000},    // Rest: sitting by the fire or asleep
        {-2000, -3500, 4000},     // Still
        {-3000, -5000, -1500},    // Walk
        {-6000, -10000, -20000},  // Run
        {-6000, -9000, -12000},   // Work: chopping, building
    }};
    int32_t starving = -2000, parched = -5000;  // health per game hour at zero hunger, at zero thirst
    int32_t recovery = 1500, recovery_rest = 5000;
    int32_t recovery_needs = 40;                // points of hunger and of thirst needed to recover health
    int32_t start_year = 1, start_month = 5, start_day = 1, start_hour = 8;
};
bool check_rules(const SurvivalRules& r, std::string& err);

// --- clock ------------------------------------------------------------------------------------------

struct GameClock {
    int32_t year = 1, month = 1, day_of_month = 1;  // Gregorian rules, including leap years
    int32_t hour = 0, minute = 0, second = 0;
    int32_t second_of_day = 0;
    int64_t day = 1;       // "Day 4": the landing day is 1, and it changes at midnight
    int64_t absolute = 0;  // game seconds since 1970-01-01 00:00 in the same calendar. Weather input.
    double hours() const { return second_of_day / 3600.0; }  // for Game::set_time_of_day
};
// `elapsed` is game time since the landing in sixtieths of a game second.
GameClock clock_at(const SurvivalRules& r, int64_t elapsed);

// --- weather ----------------------------------------------------------------------------------------

enum class Sky : uint8_t { Clear = 0, Cloud, Rain, Fog };

struct Climate {
    std::array<int32_t, 12> month_mean{30, 35, 55, 80, 115, 145, 165, 160, 135, 100, 60, 40};
    int32_t day_swing = 90;   // coldest to warmest hour under a clear sky
    int32_t drift = 35;       // slow warm and cold spells, either way
    int32_t elevation_m = 0;  // 6.5 degrees C colder per 1000 m
    bool southern = false;    // seasons half a year apart
    int32_t front_hours = 6;  // how quickly the sky changes
};

struct Weather {
    Sky sky = Sky::Clear;
    int32_t cloud_pct = 0, rain_pct = 0;
    int32_t temperature = 0;
};
// A function of its arguments only, so any moment can be asked for, in any order.
Weather weather_at(const Climate& c, uint64_t seed, int64_t absolute_second);

// --- eating, drinking, bandaging --------------------------------------------------------------------

struct Consumable {  // supplied by the caller. This library defines no items.
    ItemId item = kEmptyHands;
    std::array<int32_t, kStats> effect{};  // milli-points added on completion
    int32_t ticks = 60;                    // time to use one
};

struct Supplies {
    StockFn count;                                             // available now
    std::function<bool(ItemId item, uint64_t request)> spend;  // take exactly one, or change nothing
};

enum class UseKind : uint8_t { Begin, Cancel };
struct UseCommand {
    UseKind kind = UseKind::Begin;
    uint64_t request = 0;       // increasing. An accepted number is never accepted again.
    ItemId item = kEmptyHands;  // Begin
};

enum class UseResult : uint8_t { Started, Finished, Cancelled, Refused };
enum class UseReason : uint8_t { None, UnknownItem, Duplicate, Busy, NotNeeded, NoStock, NotActive };
struct UseEvent {
    UseResult result = UseResult::Refused;
    UseReason reason = UseReason::None;
    uint64_t request = 0;
    ItemId item = kEmptyHands;
};

// --- simulation -------------------------------------------------------------------------------------

struct Meter {
    int32_t value = 0, max = 0;                             // milli-points, rounded down
    int32_t shown() const { return (value + 999) / 1000; }  // whole points. 0 only when really empty.
};

struct Snapshot {  // a copy. Reading it cannot change the simulation.
    int64_t tick = 0;
    Meter health, hunger, thirst, energy;
    GameClock clock;
    Weather weather;
    bool starving = false, parched = false, exhausted = false;
    bool collapsed = false;  // health is 0. What happens next is the owner's decision.
    uint64_t using_request = 0;
    ItemId using_item = kEmptyHands;
    double using_progress = 0;  // 0..1
};

class Survival {
public:
    struct State {  // everything a save would need
        int64_t tick = 0;
        int64_t elapsed = 0;  // sixtieths of a game second
        std::array<int64_t, kStats> level{};
        uint64_t last_request = 0;
        uint64_t active_request = 0;  // 0 when nothing is being used
        ItemId active_item = kEmptyHands;
        int64_t active_since = 0;
        bool operator==(const State&) const = default;
    };

    // Throws std::invalid_argument for rules, a climate or consumables outside their limits.
    Survival(const SurvivalRules& rules, const Climate& climate, uint64_t seed, std::vector<Consumable> consumables);

    // One tick, in this order: clock, commands as given, completion, needs, health. A cancel that arrives
    // on the completing tick wins. One unit is spent at completion, with its effect, or not at all.
    void step(Exertion exertion, const std::vector<UseCommand>& commands, const Supplies& supplies,
              std::vector<UseEvent>& events);
    bool harm(int32_t milli_points);  // false for a negative amount
    bool tire(int32_t milli_points);  // takes energy at once, for a stroke or a lift

    Snapshot snapshot() const;
    const State& state() const { return s_; }
    bool restore(const State& s, std::string& err);  // false leaves the simulation unchanged
    uint64_t hash() const;

private:
    const Consumable* find(ItemId item) const;
    void add(int stat, int64_t units);

    SurvivalRules rules_;
    Climate climate_;
    uint64_t seed_;
    std::vector<Consumable> consumables_;
    State s_;
};

}  // namespace forge::play
