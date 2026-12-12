// Atlas checkpoint 3: health, hunger, thirst, energy, clock and simulated weather. All consumables and
// stock here are fixtures. The library defines none.
#include <algorithm>
#include <cmath>
#include <map>
#include <random>
#include <set>
#include <stdexcept>
#include <tuple>

#include "TestHarness.hpp"
#include "forge/gameplay/Survival.hpp"

using namespace forge::play;

namespace {

constexpr ItemId kBread = 11, kWater = 12, kLinen = 13;
constexpr uint64_t kSeed = 0x1212;

std::vector<Consumable> fixture_items() {
    return {{kBread, {0, 25'000, -1'000, 0}, 120}, {kWater, {0, 0, 30'000, 0}, 60}, {kLinen, {20'000, 0, 0, 0}, 180}};
}

struct Pantry {  // a limited fixture stock that remembers every request it served
    std::map<ItemId, int64_t> stock{{kBread, 3}, {kWater, 3}, {kLinen, 2}};
    std::set<uint64_t> served;
    int twice = 0;
    bool broken = false;  // the store refuses, as a full save queue would
    Supplies supplies{[this](ItemId i) { return stock.count(i) ? stock[i] : 0; },
                      [this](ItemId i, uint64_t request) {
                          if (broken || stock[i] <= 0) return false;
                          twice += !served.insert(request).second;
                          --stock[i];
                          return true;
                      }};
    Pantry() = default;
    Pantry(const Pantry&) = delete;
    int64_t total() const {
        int64_t n = 0;
        for (const auto& [_, c] : stock) n += c;
        return n;
    }
};

struct Rig {
    Pantry pantry;
    Survival sim;
    std::vector<UseEvent> events;
    explicit Rig(const SurvivalRules& r = {}, const Climate& c = {}) : sim(r, c, kSeed, fixture_items()) {}
    void run(int64_t ticks, Exertion e = Exertion::Still) {
        for (int64_t i = 0; i < ticks; ++i) sim.step(e, {}, pantry.supplies, events);
    }
    UseEvent send(const std::vector<UseCommand>& commands, Exertion e = Exertion::Still) {
        const size_t n = events.size();
        sim.step(e, commands, pantry.supplies, events);
        return events.size() > n ? events[n] : UseEvent{UseResult::Refused, UseReason::None, 0, 0};
    }
    void set(Stat stat, double points) {
        auto s = sim.state();
        s.level[(size_t)stat] = (int64_t)(points * double(kPoint));
        std::string err;
        CHECK_MSG(sim.restore(s, err), err);
    }
    UseEvent last() const { return events.empty() ? UseEvent{} : events.back(); }
    double points(Stat stat) const { return double(sim.state().level[(size_t)stat]) / double(kPoint); }
};

const int64_t kHourTicks = 3600 / SurvivalRules{}.game_seconds_per_second * kSurvivalHz;  // one game hour

bool leap(int64_t y) { return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; }

}  // namespace

FT_TEST(surv_rates_are_exact_per_game_hour) {
    const SurvivalRules rules;
    CHECK(kHourTicks == 7200);  // 2 real minutes
    for (int e = 0; e < kExertions; ++e) {
        Rig r;
        for (Stat s : {kHunger, kThirst, kEnergy}) r.set(s, 50);
        r.run(kHourTicks, (Exertion)e);
        const auto& rate = rules.rates[(size_t)e];
        const int64_t fifty = 50 * kPoint;
        CHECK(r.sim.state().level[kHunger] == fifty + rate.hunger * kPoint / 1000);
        CHECK(r.sim.state().level[kThirst] == fifty + rate.thirst * kPoint / 1000);
        CHECK(r.sim.state().level[kEnergy] == fifty + rate.energy * kPoint / 1000);
        CHECK(r.sim.snapshot().hunger.value == 50'000 + rate.hunger);
    }
    // Configured rates are the ones used.
    SurvivalRules mine;
    mine.rates[(size_t)Exertion::Walk] = {-7, -11, 13};
    mine.game_seconds_per_second = 3600;
    Rig r(mine);
    r.set(kEnergy, 10);
    r.run(kSurvivalHz, Exertion::Walk);  // one real second is one game hour here
    const auto s = r.sim.snapshot();
    CHECK(s.hunger.value == 99'993 && s.thirst.value == 99'989 && s.energy.value == 10'013);
}

FT_TEST(surv_bounds_depletion_and_recovery) {
    Rig r;
    auto s = r.sim.snapshot();
    for (const Meter& m : {s.health, s.hunger, s.thirst, s.energy}) CHECK(m.value == 100'000 && m.max == 100'000 && m.shown() == 100);
    r.run(6 * kHourTicks, Exertion::Run);
    s = r.sim.snapshot();
    CHECK(s.energy.value == 0 && s.exhausted && s.health.value == 100'000);
    CHECK(s.hunger.value == 64'000 && s.thirst.value == 40'000);
    // Rest brings energy back and stops at the maximum.
    r.run(3 * kHourTicks, Exertion::Rest);
    CHECK(r.sim.snapshot().energy.value == 36'000 && !r.sim.snapshot().exhausted);
    r.set(kEnergy, 99.5);
    r.run(kHourTicks / 4, Exertion::Rest);
    CHECK(r.sim.snapshot().energy.value == 100'000);
    // Nothing left to drink: thirst hits zero, then health falls, then everything stays inside its bounds.
    r.set(kThirst, 1);
    r.run(kHourTicks, Exertion::Work);
    s = r.sim.snapshot();
    CHECK(s.thirst.value == 0 && s.parched && !s.starving);
    CHECK(s.health.value < 100'000 && s.health.value >= 95'000);
    const int32_t energy = s.energy.value;
    r.run(kHourTicks, Exertion::Rest);
    CHECK(r.sim.snapshot().energy.value == energy);  // no energy from rest without water
    r.set(kHunger, 0);
    r.set(kHealth, 50);
    r.run(kHourTicks, Exertion::Still);
    CHECK(r.sim.snapshot().health.value == 43'000);  // both penalties, 2 + 5 points
    r.run(60 * kHourTicks, Exertion::Work);
    s = r.sim.snapshot();
    CHECK(s.health.value == 0 && s.hunger.value == 0 && s.thirst.value == 0 && s.energy.value == 0 && s.collapsed);
    // Food and water alone do not revive. That rule belongs to the owner.
    r.set(kHunger, 90);
    r.set(kThirst, 90);
    r.run(2 * kHourTicks, Exertion::Rest);
    CHECK(r.sim.snapshot().collapsed);
}

FT_TEST(surv_health_recovers_only_when_fed) {
    for (double food : {39.0, 90.0})
        for (double drink : {39.0, 90.0})
            for (Exertion e : {Exertion::Rest, Exertion::Still}) {
                Rig r;
                r.set(kHealth, 50);
                r.set(kHunger, food);
                r.set(kThirst, drink);
                r.run(kHourTicks, e);
                const int32_t want = food > 40 && drink > 40 ? (e == Exertion::Rest ? 55'000 : 51'500) : 50'000;
                CHECK_MSG(r.sim.snapshot().health.value == want, food << " " << drink << " " << r.sim.snapshot().health.value);
            }
    Rig r;
    CHECK(r.sim.harm(250'000) && r.sim.snapshot().health.value == 0);
    CHECK(!r.sim.harm(-1) && r.sim.harm(0));
    Rig q;
    CHECK(q.sim.harm(99'999));
    CHECK(q.sim.snapshot().health.value == 1 && q.sim.snapshot().health.shown() == 1);  // alive never shows 0
}

FT_TEST(surv_consuming_spends_one_and_applies_once) {
    Rig r;
    r.set(kHunger, 50);
    r.set(kThirst, 50);
    CHECK(r.send({{UseKind::Begin, 1, kBread}}).result == UseResult::Started);
    CHECK(r.pantry.stock[kBread] == 3);
    r.run(119);
    CHECK(r.events.size() == 1 && r.pantry.stock[kBread] == 3);
    auto s = r.sim.snapshot();
    CHECK(s.using_request == 1 && s.using_item == kBread && std::abs(s.using_progress - 119 / 120.0) < 1e-12);
    const double before = r.points(kHunger);
    r.run(1);
    CHECK(r.last().result == UseResult::Finished && r.last().request == 1);
    CHECK(r.pantry.stock[kBread] == 2 && std::abs(r.points(kHunger) - before - 25) < .001);
    CHECK(r.points(kThirst) < 49.1 && r.points(kThirst) > 48.5);  // the declared side effect
    CHECK(r.sim.snapshot().using_request == 0 && r.sim.snapshot().using_progress == 0);
    // The same request again, now and later.
    for (int i = 0; i < 3; ++i) {
        const auto e = r.send({{UseKind::Begin, 1, kBread}});
        CHECK(e.result == UseResult::Refused && e.reason == UseReason::Duplicate);
        r.run(200);
    }
    CHECK(r.pantry.stock[kBread] == 2);
    // The effect stops at the maximum.
    r.set(kHunger, 90);
    CHECK(r.send({{UseKind::Begin, 2, kBread}}).result == UseResult::Started);
    r.run(121);
    CHECK(r.sim.snapshot().hunger.value <= 100'000 && r.points(kHunger) > 99.9);
}

FT_TEST(surv_cancel_and_duplicates_never_spend) {
    Rig r;
    r.set(kThirst, 20);
    r.set(kHunger, 20);
    r.send({{UseKind::Begin, 5, kWater}});
    r.run(30);
    CHECK(r.send({{UseKind::Begin, 6, kWater}}).reason == UseReason::Busy);
    CHECK(r.send({{UseKind::Begin, 5, kWater}}).reason == UseReason::Duplicate);
    CHECK(r.send({{UseKind::Cancel, 4, 0}}).reason == UseReason::NotActive);
    CHECK(r.send({{UseKind::Cancel, 5, 0}}).result == UseResult::Cancelled);
    r.run(300);
    CHECK(r.pantry.stock[kWater] == 3 && r.points(kThirst) < 20);
    CHECK(r.send({{UseKind::Cancel, 5, 0}}).reason == UseReason::NotActive);
    CHECK(r.send({{UseKind::Begin, 5, kWater}}).reason == UseReason::Duplicate);  // a cancelled number is used up
    CHECK(r.send({{UseKind::Begin, 6, kWater}}).result == UseResult::Started);    // a refused one is not
    // Cancel on the completing tick wins.
    r.run(59);
    CHECK(r.send({{UseKind::Cancel, 6, 0}}).result == UseResult::Cancelled);
    r.run(100);
    CHECK(r.pantry.stock[kWater] == 3);
    // One tick later it has been drunk, and a cancel gives nothing back.
    r.send({{UseKind::Begin, 7, kWater}});
    r.run(60);
    CHECK(r.pantry.stock[kWater] == 2);
    CHECK(r.send({{UseKind::Cancel, 7, 0}}).reason == UseReason::NotActive);
    CHECK(r.pantry.stock[kWater] == 2);
    // Begin, cancel and begin in one tick are handled in order.
    const size_t n = r.events.size();
    r.send({{UseKind::Begin, 8, kWater}, {UseKind::Begin, 8, kWater}, {UseKind::Cancel, 8, 0}, {UseKind::Begin, 9, kBread}});
    CHECK(r.events.size() == n + 4);
    if (r.events.size() != n + 4) return;
    CHECK(r.events[n].result == UseResult::Started && r.events[n + 1].reason == UseReason::Duplicate);
    CHECK(r.events[n + 2].result == UseResult::Cancelled && r.events[n + 3].result == UseResult::Started);
    CHECK(r.pantry.twice == 0);
}

FT_TEST(surv_consuming_refusals) {
    Rig r;
    CHECK(r.send({{UseKind::Begin, 1, kLinen}}).reason == UseReason::NotNeeded);  // unhurt
    CHECK(r.send({{UseKind::Begin, 1, 999}}).reason == UseReason::UnknownItem);
    CHECK(r.send({{UseKind::Begin, 1, kEmptyHands}}).reason == UseReason::UnknownItem);
    r.set(kHunger, 100);
    CHECK(r.send({{UseKind::Begin, 1, kBread}}, Exertion::Still).reason == UseReason::NotNeeded);
    r.set(kHunger, 10);
    CHECK(r.send({{UseKind::Begin, 0, kBread}}).reason == UseReason::Duplicate);
    r.pantry.stock[kBread] = 0;
    CHECK(r.send({{UseKind::Begin, 1, kBread}}).reason == UseReason::NoStock);
    // The last one disappears while it is being eaten: no effect.
    r.pantry.stock[kBread] = 1;
    CHECK(r.send({{UseKind::Begin, 1, kBread}}).result == UseResult::Started);
    r.run(50);
    r.pantry.stock[kBread] = 0;
    const double before = r.points(kHunger);
    r.run(200);
    CHECK(r.last().result == UseResult::Refused && r.last().reason == UseReason::NoStock);
    CHECK(r.points(kHunger) < before && r.pantry.stock[kBread] == 0);
    // The store refuses the spend: no effect and nothing taken.
    r.pantry.stock[kBread] = 2;
    r.pantry.broken = true;
    r.send({{UseKind::Begin, 2, kBread}});
    r.run(200);
    CHECK(r.pantry.stock[kBread] == 2 && r.points(kHunger) < before);
    // A bandage works at zero health, which is the only way back in this fixture.
    r.pantry.broken = false;
    r.sim.harm(100'000);
    CHECK(r.sim.snapshot().collapsed);
    r.send({{UseKind::Begin, 3, kLinen}});
    r.run(181);
    CHECK(!r.sim.snapshot().collapsed && r.sim.snapshot().health.value >= 19'900 && r.pantry.stock[kLinen] == 1);
}

FT_TEST(surv_random_use_conserves_stock) {
    std::mt19937_64 rng(5);
    Rig r;
    r.pantry.stock = {{kBread, 4000}, {kWater, 4000}, {kLinen, 4000}};
    const int64_t start = r.pantry.total();
    uint64_t next = 1;
    for (int i = 0; i < 400000; ++i) {
        std::vector<UseCommand> cmds;
        while (rng() % 40 == 0) {
            const ItemId item = ItemId(kBread + rng() % 4);
            const uint64_t id = rng() % 3 ? next++ : 1 + rng() % next;
            cmds.push_back({rng() % 4 ? UseKind::Begin : UseKind::Cancel, id, item});
            if (rng() % 3 == 0) cmds.push_back(UseCommand(cmds.back()));  // delivered twice
        }
        if (const uint64_t active = r.sim.state().active_request; active && rng() % 300 == 0) cmds.push_back({UseKind::Cancel, active, 0});
        if (rng() % 500 == 0) r.sim.harm(int32_t(rng() % 30'000));
        r.pantry.broken = rng() % 10 == 0;
        r.sim.step(Exertion(rng() % 5), cmds, r.pantry.supplies, r.events);
        for (int s = 0; s < kStats; ++s) {
            const int64_t v = r.sim.state().level[(size_t)s];
            if (v < 0 || v > 100 * kPoint) return ft::fail(__FILE__, __LINE__, "level outside its bounds");
        }
    }
    int64_t finished = 0, started = 0, cancelled = 0;
    std::set<uint64_t> ids;
    for (const auto& e : r.events) {
        finished += e.result == UseResult::Finished;
        started += e.result == UseResult::Started;
        cancelled += e.result == UseResult::Cancelled;
        if (e.result == UseResult::Finished) CHECK(ids.insert(e.request).second);
    }
    CHECK_MSG(finished > 300 && cancelled > 300, finished << " " << cancelled);
    CHECK(started >= finished + cancelled);
    CHECK(start - r.pantry.total() == finished);
    CHECK(r.pantry.twice == 0 && (int64_t)r.pantry.served.size() == finished);
    ft::measure("surv_random_units_consumed", (double)finished, "units");
}

FT_TEST(surv_replay_is_identical_at_every_frame_rate) {
    // One recorded input per tick. A frame runs however many ticks are due, and reads a snapshot.
    std::mt19937_64 rng(60);
    const int64_t ticks = 60 * 60 * 5;
    std::vector<Exertion> effort;
    std::map<int64_t, std::vector<UseCommand>> commands;
    uint64_t id = 1;
    Exertion now = Exertion::Still;
    for (int64_t t = 0; t < ticks; ++t) {
        if (rng() % 90 == 0) now = Exertion(rng() % 5);
        effort.push_back(now);
        if (rng() % 200 == 0) {
            commands[t].push_back({rng() % 5 ? UseKind::Begin : UseKind::Cancel, id, ItemId(kBread + rng() % 3)});
            ++id;
        }
    }
    auto play = [&](double fps) {
        Rig r;
        r.set(kHunger, 60);
        r.set(kThirst, 55);
        r.sim.harm(40'000);
        std::vector<uint64_t> hashes;
        int64_t done = 0, frames = 0;
        while (done < ticks) {
            ++frames;
            const int64_t due = fps > 0 ? std::min(ticks, (int64_t)std::floor(double(frames) * 60 / fps + 1e-9)) : ticks;
            for (; done < due; ++done) {
                const auto it = commands.find(done);
                r.sim.step(effort[(size_t)done], it == commands.end() ? std::vector<UseCommand>{} : it->second, r.pantry.supplies, r.events);
                if ((done + 1) % 60 == 0) hashes.push_back(r.sim.hash());
            }
            (void)r.sim.snapshot();
        }
        return std::tuple{hashes, r.sim.state(), r.pantry.stock, r.events.size()};
    };
    const auto base = play(0);
    CHECK(std::get<0>(base).size() == 300);
    for (double fps : {30.0, 60.0, 144.0, 7.3}) CHECK_MSG(play(fps) == base, fps);
    CHECK(std::get<3>(base) > 20);
    const auto& h = std::get<0>(base);
    CHECK(std::set<uint64_t>(h.begin(), h.end()).size() == h.size());
}

FT_TEST(surv_clock_and_calendar) {
    SurvivalRules r;
    auto c = clock_at(r, 0);
    CHECK(c.year == 1 && c.month == 5 && c.day_of_month == 1 && c.hour == 8 && c.minute == 0 && c.second == 0 && c.day == 1);
    // Midnight exactly, one sixtieth of a second either side.
    const int64_t to_midnight = 16LL * 3600 * 60;
    c = clock_at(r, to_midnight - 1);
    CHECK(c.day == 1 && c.hour == 23 && c.minute == 59 && c.second == 59 && c.day_of_month == 1);
    c = clock_at(r, to_midnight);
    CHECK(c.day == 2 && c.hour == 0 && c.minute == 0 && c.second == 0 && c.day_of_month == 2 && c.hours() == 0);
    // Every day of 420 years against a plain counter.
    r.start_year = 1890;
    r.start_month = 1;
    r.start_hour = 0;
    const int lengths[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    int64_t y = 1890;
    int m = 1, d = 1;
    const int64_t first = clock_at(r, 0).absolute;
    for (int64_t n = 0; n < 420 * 365 + 101; ++n) {
        const auto a = clock_at(r, n * 86400 * 60), b = clock_at(r, (n + 1) * 86400 * 60 - 1);
        if (a.year != y || a.month != m || a.day_of_month != d || a.day != n + 1 || a.second_of_day != 0 || b.day != n + 1 ||
            b.day_of_month != d || b.second_of_day != 86399 || a.absolute != first + n * 86400)
            return ft::fail(__FILE__, __LINE__, "calendar differs from the counter");
        if (++d > lengths[m - 1] + (m == 2 && leap(y))) {
            d = 1;
            if (++m > 12) { m = 1; ++y; }
        }
    }
    CHECK_MSG(y == 2310 && m == 1 && d == 1, y << "-" << m << "-" << d);  // 420 whole years, 101 of them leap
    r.start_year = 1970;
    CHECK(clock_at(r, 0).absolute == 0);
    // The simulation turns the page on the right tick. 16 game hours at 30 game seconds a second.
    Rig rig;
    rig.run(16 * kHourTicks - 1);
    CHECK(rig.sim.snapshot().clock.day == 1 && rig.sim.snapshot().clock.hour == 23);
    rig.run(1);
    const auto s = rig.sim.snapshot();
    CHECK(s.clock.day == 2 && s.clock.second_of_day == 0 && s.clock.day_of_month == 2 && s.tick == 16 * kHourTicks);
    // New Year and a leap day on the way.
    SurvivalRules eve;
    eve.start_year = 2027;
    eve.start_month = 12;
    eve.start_day = 31;
    eve.start_hour = 23;
    Rig late(eve);
    late.run(kHourTicks);
    CHECK(late.sim.snapshot().clock.year == 2028 && late.sim.snapshot().clock.month == 1 && late.sim.snapshot().clock.day == 2);
    late.run(59 * 24 * kHourTicks);
    CHECK(late.sim.snapshot().clock.month == 2 && late.sim.snapshot().clock.day_of_month == 29);
    late.run(24 * kHourTicks);
    CHECK(late.sim.snapshot().clock.month == 3 && late.sim.snapshot().clock.day_of_month == 1);
}

FT_TEST(surv_weather_is_a_pure_function_of_time) {
    const Climate c;
    // A whole year minute by minute, from 1970 and from the default start, which lies long before it.
    for (const int64_t origin : {int64_t(0), clock_at(SurvivalRules{}, 0).absolute}) {
        std::map<Sky, int> seen;
        Weather last = weather_at(c, kSeed, origin);
        int changes = 0, worst_step = 0, low = 999, high = -999;
        for (int64_t minute = 1; minute < 366 * 1440; ++minute) {
            const Weather w = weather_at(c, kSeed, origin + minute * 60);
            worst_step = std::max(worst_step, std::abs(w.temperature - last.temperature));
            changes += w.sky != last.sky;
            low = std::min(low, w.temperature);
            high = std::max(high, w.temperature);
            ++seen[w.sky];
            if (w.cloud_pct < 0 || w.cloud_pct > 100 || w.rain_pct < 0 || w.rain_pct > 100 ||
                (w.rain_pct > 0) != (w.sky == Sky::Rain) || std::abs(w.cloud_pct - last.cloud_pct) > 3)
                return ft::fail(__FILE__, __LINE__, "weather out of bounds or jumping");
            last = w;
        }
        CHECK_MSG(worst_step <= 3, worst_step);  // no jump at midnight, a month end or New Year
        CHECK_MSG(changes > 200 && changes < 366 * 6, changes);
        CHECK_MSG(low > -150 && high < 320, low << " " << high);
        for (Sky s : {Sky::Clear, Sky::Cloud, Sky::Rain, Sky::Fog})
            CHECK_MSG(seen[s] > 366 * 1440 / 100, (int)s << " " << seen[s]);
        const std::string at = origin ? "year1" : "1970";
        ft::measure("surv_weather_changes_per_day_" + at, changes / 366.0, "changes");
        ft::measure("surv_weather_low_" + at, low / 10.0, "C");
        ft::measure("surv_weather_high_" + at, high / 10.0, "C");
    }
    // Two dates have their own weather, not one repeating year.
    int alike = 0;
    const int64_t year1 = clock_at(SurvivalRules{}, 0).absolute;
    for (int64_t h = 0; h < 8000; ++h) alike += weather_at(c, kSeed, h * 3600).cloud_pct == weather_at(c, kSeed, year1 + h * 3600).cloud_pct;
    CHECK_MSG(alike < 400, alike);
    ft::measure("surv_weather_hours_alike_of_8000", alike, "hours");
    // Any order, any seed, before 1970 as well.
    std::mt19937_64 rng(9);
    int differ = 0;
    for (int i = 0; i < 2000; ++i) {
        const int64_t t = (int64_t)(rng() % 200'000'000'000ull) - 100'000'000'000ll;
        const Weather a = weather_at(c, kSeed, t), b = weather_at(c, kSeed + 1, t);
        (void)weather_at(c, kSeed, t + 5000);
        const Weather again = weather_at(c, kSeed, t);
        CHECK(a.sky == again.sky && a.temperature == again.temperature && a.cloud_pct == again.cloud_pct);
        differ += a.cloud_pct != b.cloud_pct;
    }
    CHECK(differ > 1500);
    // Seasons, hemispheres, height and the time of day, averaged over many seeds.
    auto mean = [&](const Climate& k, int64_t t) {
        double sum = 0;
        for (uint64_t s = 0; s < 200; ++s) sum += weather_at(k, s, t).temperature;
        return sum / 200;
    };
    const int64_t jan = (int64_t(14) * 24 + 15) * 3600, jul = (int64_t(195) * 24 + 15) * 3600;
    Climate south = c, high_ground = c;
    south.southern = true;
    high_ground.elevation_m = 1000;
    CHECK(mean(c, jul) > mean(c, jan) + 80);
    CHECK(mean(south, jan) > mean(south, jul) + 80);
    CHECK(std::abs(mean(c, jan) - mean(high_ground, jan) - 65) < 1.5);
    CHECK(mean(c, jul) > mean(c, jul - 10 * 3600) + 30);  // 15:00 against 05:00
}

FT_TEST(surv_snapshot_matches_and_resume_continues) {
    Rig a, b;
    a.set(kHunger, 50);
    a.send({{UseKind::Begin, 1, kBread}});
    a.run(40);
    const auto s = a.sim.snapshot();
    const auto w = weather_at(Climate{}, kSeed, s.clock.absolute);
    CHECK(s.weather.sky == w.sky && s.weather.temperature == w.temperature);
    CHECK(s.clock.absolute == clock_at(SurvivalRules{}, a.sim.state().elapsed).absolute);
    const uint64_t h = a.sim.hash();
    for (int i = 0; i < 100; ++i) (void)a.sim.snapshot();
    CHECK(a.sim.hash() == h);
    // Resume from the state, part way through eating, and finish identically.
    std::string err;
    CHECK(b.sim.restore(a.sim.state(), err));
    b.pantry.stock = a.pantry.stock;
    a.run(5000, Exertion::Walk);
    b.run(5000, Exertion::Walk);
    CHECK(a.sim.state() == b.sim.state() && a.sim.hash() == b.sim.hash());
    CHECK(a.pantry.stock == b.pantry.stock && a.pantry.stock[kBread] == 2);
    // Damaged states are refused and change nothing.
    const auto good = a.sim.state();
    auto refuse = [&](auto change) {
        auto bad = good;
        change(bad);
        err.clear();
        CHECK(!b.sim.restore(bad, err) && !err.empty());
        CHECK(b.sim.state() == good);
    };
    refuse([](auto& x) { x.level[kHealth] = -1; });
    refuse([](auto& x) { x.level[kEnergy] = 100 * kPoint + 1; });
    refuse([](auto& x) { x.tick = -1; });
    refuse([](auto& x) { x.elapsed = -1; });
    refuse([](auto& x) { x.active_request = x.last_request + 1; x.active_item = kBread; });
    refuse([](auto& x) { x.active_request = x.last_request; x.active_item = 999; });
    refuse([](auto& x) { x.active_request = x.last_request; x.active_item = kBread; x.active_since = x.tick + 1; });
    refuse([](auto& x) { x.active_request = x.last_request; x.active_item = kBread; x.active_since = x.tick - 500; });
    refuse([](auto& x) { x.active_item = kBread; });
}

FT_TEST(surv_rejects_impossible_rules) {
    std::string err;
    CHECK(check_rules({}, err));
    auto refuse = [&](auto change) {
        SurvivalRules r;
        change(r);
        err.clear();
        CHECK(!check_rules(r, err) && !err.empty());
        bool threw = false;
        try { Survival s(r, {}, 0, {}); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    };
    refuse([](auto& r) { r.max_points = 0; });
    refuse([](auto& r) { r.max_points = 1'000'001; });
    refuse([](auto& r) { r.game_seconds_per_second = 0; });
    refuse([](auto& r) { r.game_seconds_per_second = 100'000; });
    refuse([](auto& r) { r.rates[2].hunger = 1; });       // walking cannot feed
    refuse([](auto& r) { r.rates[0].energy = 200'000'000; });
    refuse([](auto& r) { r.starving = 1; });
    refuse([](auto& r) { r.recovery = -1; });
    refuse([](auto& r) { r.recovery_needs = 101; });
    refuse([](auto& r) { r.start_month = 13; });
    refuse([](auto& r) { r.start_month = 2; r.start_day = 30; });
    refuse([](auto& r) { r.start_hour = 24; });
    auto bad_items = [](std::vector<Consumable> v) {
        try { Survival s({}, {}, 0, std::move(v)); } catch (const std::invalid_argument&) { return true; }
        return false;
    };
    CHECK(!bad_items(fixture_items()));
    CHECK(bad_items({{kEmptyHands, {1, 0, 0, 0}, 1}}));
    CHECK(bad_items({{kBread, {1, 0, 0, 0}, 0}}));
    CHECK(bad_items({{kBread, {1, 0, 0, 0}, 1}, {kBread, {2, 0, 0, 0}, 1}}));
    CHECK(bad_items({{kBread, {0, -5, 0, 0}, 1}}));  // helps nothing
    Climate c;
    c.front_hours = 0;
    bool threw = false;
    try { Survival s({}, c, 0, {}); } catch (const std::invalid_argument&) { threw = true; }
    CHECK(threw);
}
