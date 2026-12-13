#include "forge/gameplay/Survival.hpp"

#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <stdexcept>
#include <utility>

#include "forge/geo/Hash.hpp"

namespace forge::play {

namespace {

constexpr int64_t kDaySeconds = 86400;
constexpr int64_t kLongest = 60 * kDaySeconds * 366 * 10000;  // ten thousand years of game time

constexpr int64_t floor_div(int64_t a, int64_t b) { return a / b - (a % b != 0 && (a < 0) != (b < 0)); }
constexpr int64_t floor_mod(int64_t a, int64_t b) { return a - floor_div(a, b) * b; }

std::chrono::year_month_day start_date(const SurvivalRules& r) {
    return {std::chrono::year{r.start_year}, std::chrono::month{(unsigned)r.start_month}, std::chrono::day{(unsigned)r.start_day}};
}

// 0..1024, flat at both ends
int64_t ease(int64_t part, int64_t whole) {
    const int64_t f = part * 1024 / whole;
    return f * f * (3 * 1024 - 2 * f) / (1024 * 1024);
}

// Smooth 0..1000 noise that depends on the seed, the channel and the moment only.
int64_t noise(uint64_t seed, uint64_t channel, int64_t second, int64_t period) {
    const int64_t block = floor_div(second, period);
    const uint64_t h = hash_combine(mix64(seed), channel);
    const int64_t a = (int64_t)(mix64(hash_combine(h, (uint64_t)block)) % 1001);
    const int64_t b = (int64_t)(mix64(hash_combine(h, (uint64_t)(block + 1))) % 1001);
    return a + (b - a) * ease(second - block * period, period) / 1024;
}

bool check_climate(const Climate& c) {
    for (int32_t m : c.month_mean)
        if (std::abs(m) > 600) return false;
    return c.front_hours >= 1 && c.front_hours <= 240 && c.day_swing >= 0 && c.day_swing <= 400 && c.drift >= 0 &&
           c.drift <= 300 && c.elevation_m >= -500 && c.elevation_m <= 9000;
}

}  // namespace

bool check_rules(const SurvivalRules& r, std::string& err) {
    constexpr int32_t kFastest = 10'000'000;  // milli-points per game hour
    auto bad = [&](const char* why) { err = why; return false; };
    if (r.max_points < 1 || r.max_points > 1'000'000) return bad("max_points must be 1 to 1000000");
    if (r.game_seconds_per_second < 1 || r.game_seconds_per_second > kDaySeconds) return bad("game_seconds_per_second must be 1 to 86400");
    for (const NeedRates& n : r.rates) {
        if (n.hunger > 0 || n.thirst > 0) return bad("only food and drink restore hunger and thirst");
        if (n.hunger < -kFastest || n.thirst < -kFastest || std::abs((int64_t)n.energy) > kFastest) return bad("a need changes too fast");
    }
    for (int32_t v : {r.starving, r.parched})
        if (v > 0 || v < -kFastest) return bad("starving and parched must take health");
    for (int32_t v : {r.recovery, r.recovery_rest})
        if (v < 0 || v > kFastest) return bad("recovery must add health");
    if (r.recovery_needs < 0 || r.recovery_needs > r.max_points) return bad("recovery_needs is outside the meters");
    if (r.start_year < 1 || r.start_year > 9999 || r.start_month < 1 || r.start_day < 1 || !start_date(r).ok()) return bad("start date does not exist");
    if (r.start_hour < 0 || r.start_hour > 23) return bad("start_hour must be 0 to 23");
    return true;
}

GameClock clock_at(const SurvivalRules& r, int64_t elapsed) {
    using namespace std::chrono;
    const int64_t first_day = sys_days{start_date(r)}.time_since_epoch().count();
    GameClock c;
    c.absolute = first_day * kDaySeconds + r.start_hour * 3600LL + floor_div(elapsed, 60);
    const int64_t today = floor_div(c.absolute, kDaySeconds);
    const year_month_day date{sys_days{days{(int)today}}};
    c.year = (int)date.year();
    c.month = (int32_t)(unsigned)date.month();
    c.day_of_month = (int32_t)(unsigned)date.day();
    c.second_of_day = (int32_t)floor_mod(c.absolute, kDaySeconds);
    c.hour = c.second_of_day / 3600;
    c.minute = c.second_of_day / 60 % 60;
    c.second = c.second_of_day % 60;
    c.day = today - first_day + 1;
    return c;
}

Weather weather_at(const Climate& c, uint64_t seed, int64_t t) {
    Weather w;
    const int64_t front = c.front_hours * 3600LL, clock = floor_mod(t, kDaySeconds);
    const int64_t cloud = noise(seed, 1, t, front), damp = noise(seed, 2, t, front * 2);
    w.cloud_pct = (int32_t)(cloud / 10);
    if (cloud > 600 && damp > 450) w.rain_pct = (int32_t)std::min<int64_t>(100, (cloud - 600) * (damp - 450) / 1200);
    const bool dawn = clock >= 12600 && clock < 34200;  // 03:30 to 09:30
    w.sky = w.rain_pct > 0 ? Sky::Rain : dawn && cloud < 450 && damp > 550 ? Sky::Fog : cloud >= 400 ? Sky::Cloud : Sky::Clear;

    // Season: monthly means joined at mid-month, over twelve equal months of a mean Gregorian year.
    constexpr int64_t kMonth = 2'629'746;
    const int64_t season = floor_mod(t - kMonth / 2, 12 * kMonth);
    const size_t m = (size_t)(season / kMonth) + (c.southern ? 6 : 0);
    const int64_t from = c.month_mean[m % 12], to = c.month_mean[(m + 1) % 12];
    int64_t temperature = from + (to - from) * (season % kMonth) / kMonth;
    // Time of day: coldest at 05:00, warmest at 15:00, flattened by cloud.
    const int64_t since5 = floor_mod(clock - 18000, kDaySeconds);
    const int64_t shape = since5 < 36000 ? -1024 + 2 * ease(since5, 36000) : 1024 - 2 * ease(since5 - 36000, 50400);
    temperature += c.day_swing * shape * (1000 - cloud * 6 / 10) / (2 * 1024 * 1000);
    temperature += (noise(seed, 3, t, 4 * kDaySeconds) - 500) * c.drift / 500;
    temperature -= w.rain_pct / 5;
    temperature -= c.elevation_m * 65LL / 1000;
    w.temperature = (int32_t)temperature;
    return w;
}

Survival::Survival(const SurvivalRules& rules, const Climate& climate, uint64_t seed, std::vector<Consumable> consumables)
    : rules_(rules), climate_(climate), seed_(seed), consumables_(std::move(consumables)) {
    std::string err;
    if (!check_rules(rules_, err)) throw std::invalid_argument(err);
    if (!check_climate(climate_)) throw std::invalid_argument("climate outside its limits");
    for (size_t i = 0; i < consumables_.size(); ++i) {
        const Consumable& c = consumables_[i];
        const bool helps = std::any_of(c.effect.begin(), c.effect.end(), [](int32_t e) { return e > 0; });
        const bool sane = std::all_of(c.effect.begin(), c.effect.end(), [](int32_t e) { return std::abs((int64_t)e) <= 1'000'000'000; });
        if (c.item == kEmptyHands || !helps || !sane || c.ticks < 1 || c.ticks > 1'000'000 || find(c.item) != &c)
            throw std::invalid_argument("consumable outside its limits");
    }
    s_.level.fill(rules_.max_points * kPoint);
}

const Consumable* Survival::find(ItemId item) const {
    for (const Consumable& c : consumables_)
        if (c.item == item) return &c;
    return nullptr;
}

void Survival::add(int stat, int64_t units) {
    int64_t& v = s_.level[(size_t)stat];
    v = std::clamp<int64_t>(v + units, 0, rules_.max_points * kPoint);
}

void Survival::step(Exertion exertion, const std::vector<UseCommand>& commands, const Supplies& supplies,
                    std::vector<UseEvent>& events) {
    ++s_.tick;
    s_.elapsed += rules_.game_seconds_per_second;

    for (const UseCommand& c : commands) {
        UseEvent e{UseResult::Refused, UseReason::None, c.request, c.item};
        if (c.kind == UseKind::Cancel) {
            if (!s_.active_request || c.request != s_.active_request) {
                e.reason = UseReason::NotActive;
            } else {
                e.result = UseResult::Cancelled;
                e.item = s_.active_item;
                s_.active_request = 0;
                s_.active_item = kEmptyHands;
                s_.active_since = 0;
            }
        } else {
            const Consumable* use = find(c.item);
            auto wanted = [&] {
                for (int i = 0; i < kStats; ++i)
                    if (use->effect[(size_t)i] > 0 && s_.level[(size_t)i] < rules_.max_points * kPoint) return true;
                return false;
            };
            e.reason = c.request <= s_.last_request ? UseReason::Duplicate
                       : !use                       ? UseReason::UnknownItem
                       : s_.active_request          ? UseReason::Busy
                       : !wanted()                  ? UseReason::NotNeeded
                       : supplies.count(c.item) <= 0 ? UseReason::NoStock
                                                     : UseReason::None;
            if (e.reason == UseReason::None) {
                e.result = UseResult::Started;
                s_.last_request = s_.active_request = c.request;
                s_.active_item = c.item;
                s_.active_since = s_.tick;
            }
        }
        events.push_back(e);
    }

    if (s_.active_request) {
        const Consumable& use = *find(s_.active_item);
        if (s_.tick - s_.active_since >= use.ticks) {
            UseEvent e{UseResult::Refused, UseReason::NoStock, s_.active_request, s_.active_item};
            s_.active_request = 0;  // closed first: whatever the store answers, this number is finished
            s_.active_item = kEmptyHands;
            s_.active_since = 0;
            if (supplies.spend(e.item, e.request)) {
                e.result = UseResult::Finished;
                e.reason = UseReason::None;
                for (int i = 0; i < kStats; ++i) add(i, use.effect[(size_t)i] * (kPoint / 1000));
            }
            events.push_back(e);
        }
    }

    const int64_t pace = rules_.game_seconds_per_second;
    const NeedRates& rate = rules_.rates[std::min<size_t>((size_t)exertion, kExertions - 1)];
    add(kHunger, rate.hunger * pace);
    add(kThirst, rate.thirst * pace);
    const bool hungry = s_.level[kHunger] == 0, dry = s_.level[kThirst] == 0;
    if (rate.energy < 0 || (!hungry && !dry)) add(kEnergy, rate.energy * pace);

    if (hungry || dry) {
        add(kHealth, ((hungry ? rules_.starving : 0LL) + (dry ? rules_.parched : 0LL)) * pace);
    } else if (s_.level[kHealth] > 0 && std::min(s_.level[kHunger], s_.level[kThirst]) >= rules_.recovery_needs * kPoint) {
        add(kHealth, (exertion == Exertion::Rest ? rules_.recovery_rest : rules_.recovery) * pace);
    }
}

bool Survival::harm(int32_t milli_points) {
    if (milli_points < 0) return false;
    add(kHealth, -milli_points * (kPoint / 1000));
    return true;
}

bool Survival::tire(int32_t milli_points) {
    if (milli_points < 0) return false;
    add(kEnergy, -milli_points * (kPoint / 1000));
    return true;
}

Snapshot Survival::snapshot() const {
    Snapshot out;
    out.tick = s_.tick;
    auto meter = [&](int i) { return Meter{(int32_t)(s_.level[(size_t)i] / (kPoint / 1000)), rules_.max_points * 1000}; };
    out.health = meter(kHealth);
    out.hunger = meter(kHunger);
    out.thirst = meter(kThirst);
    out.energy = meter(kEnergy);
    out.clock = clock_at(rules_, s_.elapsed);
    out.weather = weather_at(climate_, seed_, out.clock.absolute);
    out.collapsed = s_.level[kHealth] == 0;
    out.starving = s_.level[kHunger] == 0;
    out.parched = s_.level[kThirst] == 0;
    out.exhausted = s_.level[kEnergy] == 0;
    out.using_request = s_.active_request;
    out.using_item = s_.active_item;
    if (s_.active_request) out.using_progress = double(s_.tick - s_.active_since) / find(s_.active_item)->ticks;
    return out;
}

bool Survival::restore(const State& s, std::string& err) {
    auto bad = [&](const char* why) { err = why; return false; };
    for (int64_t v : s.level)
        if (v < 0 || v > rules_.max_points * kPoint) return bad("a meter is outside its bounds");
    if (s.tick < 0 || s.elapsed < 0 || s.elapsed > kLongest) return bad("the clock is outside its bounds");
    if (s.active_request) {
        const Consumable* use = find(s.active_item);
        if (!use || s.active_request != s.last_request) return bad("the item in use does not match its request");
        if (s.active_since < 0 || s.active_since > s.tick || s.tick - s.active_since >= use->ticks) return bad("the item in use has an impossible start");
    } else if (s.active_item != kEmptyHands || s.active_since != 0) {
        return bad("an item is in use without a request");
    }
    s_ = s;
    return true;
}

uint64_t Survival::hash() const {
    uint64_t h = mix64(seed_);
    for (uint64_t v : {(uint64_t)s_.tick, (uint64_t)s_.elapsed, s_.last_request, s_.active_request, s_.active_item, (uint64_t)s_.active_since})
        h = hash_combine(h, v);
    for (int64_t v : s_.level) h = hash_combine(h, (uint64_t)v);
    return h;
}

}  // namespace forge::play
