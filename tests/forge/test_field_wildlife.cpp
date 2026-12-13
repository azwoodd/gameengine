// Deer and foxes as decisions and movement only: no model, animation or physics engine.
#include <set>

#include "FieldFixture.hpp"
#include "TestHarness.hpp"
#include "forge/gameplay/Wildlife.hpp"

using namespace fieldfx;

FT_TEST(field_animals_graze_flee_and_come_back) {
    TestWorld w;
    w.cover = [](double x, double) { return Habitat{.2, 0, 0, x > 40 ? 1. : 0.}; };  // a lake to the east
    for (int i = 0; i < 30; ++i) w.tree(100 + i, -30 + 2.7 * (i * 7 % 23), -28 + 2.3 * (i * 5 % 25));
    Wildlife z(300);
    CHECK(z.add(w, 1, AnimalKind::Deer, {20, 0, 0}) && z.add(w, 2, AnimalKind::Deer, {24, 0, 4}) && z.add(w, 3, AnimalKind::Fox, {-10, 0, 10}));
    CHECK(!z.add(w, 4, AnimalKind::Fox, {80, 0, 0}));  // not in the lake
    auto legal = [&] {
        for (const Animal& a : z.animals())
            if (!can_stand(w, animal_rules(a.kind), a.p, 300)) return false;
        return true;
    };
    Disturbance alone;
    alone.person = {200, 0, 200};
    std::set<Mood> seen;
    int64_t t = 0;
    bool ok = true, home = true;
    for (; t < 60 * 60 * 6; ++t) {
        z.step(w, t, alone);
        ok &= legal();
        for (const Animal& a : z.animals()) seen.insert(a.mood), home &= flat_length(a.p - a.home) < animal_rules(a.kind).home_m;
    }
    CHECK(ok && home && seen.count(Mood::Graze) && seen.count(Mood::Walk) && !seen.count(Mood::Flee));

    Disturbance runner;  // a person running beside the herd. Both deer run, and neither enters the lake.
    runner.person = z.animals()[0].p + DVec3{-12, 0, 0};
    runner.speed = 5;
    for (int i = 0; i < 60 * 12; ++i, ++t) z.step(w, t, runner), ok &= legal();
    for (int i = 0; i < 2; ++i) CHECK(flat_length(z.animals()[(size_t)i].p - runner.person) > 35);
    for (int i = 0; i < 60 * 240; ++i, ++t) z.step(w, t, alone), ok &= legal();
    CHECK(ok);
    for (const Animal& a : z.animals()) CHECK_MSG(flat_length(a.p - a.home) < animal_rules(a.kind).home_m, mood_name(a.mood));
}

FT_TEST(field_animals_hear_blows_and_miss_a_slow_stalker) {
    auto closest = [](bool crouched, double speed) {
        TestWorld w;
        Wildlife z(300);
        z.add(w, 1, AnimalKind::Deer, {0, 0, 0});
        Disturbance d;
        d.crouched = crouched, d.speed = speed;
        int64_t t = 0;
        for (double x = 60; x > 0; x -= speed / 60) {
            d.person = z.animals()[0].p + DVec3{x, 0, 0};
            z.step(w, t++, d);
            if (z.animals()[0].mood == Mood::Flee) return x;
        }
        return 0.0;
    };
    const double stalk = closest(true, .7), stroll = closest(false, 1.4), run = closest(false, 5);
    CHECK_MSG(stalk < stroll && stroll < run, stalk << " " << stroll << " " << run);

    TestWorld open;
    Wildlife a(300), b(300);
    Disturbance quiet, blow;
    quiet.person = blow.person = {50, 0, 0};
    blow.blow = true;
    for (Wildlife* q : {&a, &b}) {
        q->add(open, 9, AnimalKind::Deer, {});
        for (int i = 0; i < 2000; ++i) q->step(open, i, i == 900 ? blow : quiet);
    }
    CHECK(length(a.animals()[0].p - b.animals()[0].p) == 0 && a.animals()[0].yaw == b.animals()[0].yaw);  // repeatable
    CHECK(a.animals()[0].alarmed >= 900);
}

FT_TEST(field_cornered_animal_stays_afraid_and_on_dry_land) {
    TestWorld pen;  // a pocket with water on three sides and the person in the mouth of it
    pen.cover = [](double x, double z) { return Habitat{0, 0, 0, std::abs(z) > 4 || x < -4 ? 1. : 0.}; };
    Wildlife z(300);
    CHECK(z.add(pen, 1, AnimalKind::Deer, {-1, 0, 0}));
    Disturbance d;
    d.person = {3, 0, 0};
    for (int i = 0; i < 600; ++i) {
        z.step(pen, i, d);
        CHECK(z.animals()[0].mood == Mood::Flee && pen.habitat(z.animals()[0].p.x, z.animals()[0].p.z).water < kDryLimit);
    }
}

FT_TEST(field_animals_keep_away_from_a_burning_fire) {
    TestWorld open;
    Disturbance camp;
    camp.person = {200, 0, 0};
    camp.fires = {{6, 0, 0}};
    Wildlife c(300);
    CHECK(c.add(open, 12, AnimalKind::Deer, {30, 0, 0}));
    double near = 1e9;
    for (int i = 0; i < 60 * 600; ++i) c.step(open, i, camp), near = std::min(near, flat_length(c.animals()[0].p - camp.fires[0]));
    CHECK_MSG(near > animal_rules(AnimalKind::Deer).fire_m - 1, near);
}
