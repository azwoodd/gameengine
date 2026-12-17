// Bows and arrows without a window: how a draw goes, how hard it shoots, how arrows fly and where they stop.
#include <cmath>

#include "forge/gameplay/Archery.hpp"
#include "forge/geo/Hash.hpp"
#include "FieldCamp.hpp"
#include "TestHarness.hpp"
#include "forge/gameplay/Wildlife.hpp"

using namespace fieldfx;

namespace {
const BowDef& bow() { return bows().front(); }
const ArrowDef& arrow() { return arrows().front(); }
// Until it is nocked, then `pull` ticks with the string held, then let go.
BowTurn shot(BowState& s, int pull, BowInput in = {true}, double speed = 0, int* cost = nullptr) {
    BowTurn t;
    for (int i = 0; i < 200 && s.phase != BowPhase::Ready; ++i) t = step_bow(s, bow(), arrow().id, 5, in, speed);
    int paid = 0;
    for (int i = 0; i < pull; ++i) in.pull = true, t = step_bow(s, bow(), arrow().id, 5, in, speed), paid += t.cost;
    in.pull = false;
    t = step_bow(s, bow(), arrow().id, 5, in, speed);
    if (cost) *cost = paid;
    return t;
}
ArrowWorld flat(double ground, Struck what = Struck::Soil) {
    return {[=](const DVec3& a, const DVec3& b) {
        ArrowHit h;
        if (b.y > ground || a.y <= ground) return h;
        h.part = (a.y - ground) / (a.y - b.y), h.at = a + (b - a) * h.part, h.what = what;
        return h;
    }};
}
}  // namespace

FT_TEST(archery_every_bow_and_arrow_is_an_item_that_exists) {
    for (const BowDef& b : bows()) {
        CHECK(find_item(b.id) && find_item(b.id)->tool);
        CHECK(!b.arrows.empty() && b.draw_m > b.brace_m && b.least > 0 && b.least < 1 && b.life > 0);
        for (ItemId a : b.arrows) CHECK(find_arrow(a) && find_item(a));
    }
    CHECK(find_bow(item::Axe) == nullptr);
}

FT_TEST(archery_a_longer_draw_shoots_harder) {
    double last = -1;
    for (double d = 0; d <= 1.001; d += .1) {
        const double v = arrow_speed(bow(), arrow(), d);
        CHECK(v > last);
        last = v;
    }
    CHECK(last > 40 && last < 56);  // what a hunting longbow does
    CHECK(arrow_speed(bow(), arrow(), 1, 1) < last);
}

FT_TEST(archery_it_is_nocked_drawn_and_let_go) {
    BowState s;
    int cost = 0;
    const BowTurn t = shot(s, 140, {true}, 0, &cost);
    CHECK(t.loose && t.draw == 1);
    CHECK(std::abs(t.spread_deg - bow().steady_deg) < 1e-9);
    CHECK(cost >= bow().draw_cost && cost <= bow().draw_cost + 2 * bow().hold_cost);
    CHECK(s.phase == BowPhase::Loose && !s.nocked());
    // The next arrow comes by itself.
    for (int i = 0; i < 100; ++i) step_bow(s, bow(), arrow().id, 4, {true}, 0);
    CHECK(s.phase == BowPhase::Ready);
}

FT_TEST(archery_a_short_pull_or_easing_down_shoots_nothing) {
    BowState s;
    CHECK(!shot(s, 4).loose);
    CHECK(s.phase == BowPhase::Lower);
    s = {};
    shot(s, 0);
    BowInput in{true, true};
    for (int i = 0; i < 90; ++i) step_bow(s, bow(), arrow().id, 5, in, 0);
    CHECK(s.draw == 1);
    in.ease = true;
    bool eased = false;
    for (int i = 0; i < 80; ++i) {
        const BowTurn t = step_bow(s, bow(), arrow().id, 5, in, 0);
        CHECK(!t.loose);
        eased |= t.eased;
    }
    CHECK(eased && s.draw == 0 && s.nocked());
}

FT_TEST(archery_without_arrows_there_is_nothing_to_draw) {
    BowState s;
    bool said = false;
    for (int i = 0; i < 300; ++i) {
        const BowTurn t = step_bow(s, bow(), arrow().id, 0, {true, true}, 0);
        said |= t.empty;
        CHECK(!t.loose && s.draw == 0);
    }
    CHECK(said);
}

FT_TEST(archery_putting_the_bow_away_lets_the_string_down) {
    BowState s;
    shot(s, 0);
    for (int i = 0; i < 60; ++i) step_bow(s, bow(), arrow().id, 5, {true, true}, 0);
    CHECK(s.draw > .5);
    CHECK(!step_bow(s, bow(), arrow().id, 5, {false}, 0).loose);
    CHECK(s.phase == BowPhase::Idle && s.draw == 0);
}

FT_TEST(archery_haste_movement_and_tired_arms_spread_the_shots) {
    BowState s;
    const double steady = shot(s, 140).spread_deg;
    s = {};
    const double hasty = shot(s, 30).spread_deg;
    s = {};
    const double walking = shot(s, 140, {true}, 2).spread_deg;
    s = {};
    const double held = shot(s, 600).spread_deg;
    s = {};
    BowInput tired{true};
    tired.tired = true;
    const BowTurn weak = shot(s, 140, tired);
    CHECK(hasty > steady && walking > steady && held > steady * 3 && weak.spread_deg > steady);
    CHECK(weak.draw < .7);
    for (uint64_t k = 0; k < 300; ++k) {
        const DVec3 d = scatter({0, .2, -1}, 2, k);
        CHECK(std::acos(std::min(1., dot(d, normalize(DVec3{0, .2, -1})))) < 2.01 * 3.14159265 / 180);
    }
}

FT_TEST(archery_an_arrow_falls_slows_and_sticks_in_the_ground) {
    Flight f{1, arrow().id, {0, 1.6, 0}, {0, 1.6, 0}, {0, 0, -arrow_speed(bow(), arrow(), 1)}};
    Landing l;
    int n = 0;
    while (!fly(f, flat(0), {}, 7, l) && ++n < 2000) {}
    CHECK(l.hit.what == Struck::Soil && !l.broke && !l.glanced);
    CHECK(-f.p.z > 20 && -f.p.z < 32);             // level, from the eye: it drops 1.6 m in about .57 s
    CHECK(l.way.y < -.08 && l.way.z < -.9);        // it points the way it came
    CHECK(l.depth > .02 && f.p.y < 0);
    CHECK(l.speed < arrow_speed(bow(), arrow(), 1) && l.speed > 35);
    // Up at 43 degrees it goes far, and no further than a longbow does.
    Flight g{2, arrow().id, {0, 1.6, 0}, {0, 1.6, 0}, {0, 31, -33}};
    n = 0;
    while (!fly(g, flat(0), {}, 7, l) && ++n < 2000) {}
    CHECK(-g.p.z > 110 && -g.p.z < 200);
}

FT_TEST(archery_stone_turns_it_away_or_breaks_it) {
    int broke = 0, lay = 0;
    for (uint64_t k = 0; k < 400; ++k) {
        Flight f{k, arrow().id, {0, 1, 0}, {0, 1, 0}, {0, -20, -38}};
        Landing l;
        int n = 0;
        while (!fly(f, flat(0, Struck::Stone), {}, mix64(k), l) && ++n < 2000) {}
        CHECK(n < 2000);
        if (l.broke) ++broke;
        else {
            ++lay;
            CHECK(l.glanced && std::abs(l.way.y) < 1e-6);  // flat on it
            CHECK(std::abs(f.p.y - arrow().thick_m * .5) < 1e-6);
        }
    }
    CHECK(broke > 40 && lay > 200);
}

FT_TEST(archery_where_and_how_fast_it_hits_is_what_it_does) {
    const double v = arrow_speed(bow(), arrow(), 1);
    CHECK(arrow_damage(arrow(), v, 1.15) > 100);
    CHECK(arrow_damage(arrow(), v, .45) < 60);
    CHECK(arrow_damage(arrow(), v * .5, 1) < arrow_damage(arrow(), v, 1));
    CHECK(arrow_damage(arrow(), 5, 1) == 0);
}

FT_TEST(archery_arrows_shot_and_taken_back_survive_a_reload) {
    Camp c;
    c.goods = {{item::Bow, 1}, {item::Arrow, 3}};
    c.start();
    c.stand({});
    c.tick();
    Field& f = *c.field;
    const auto energy = f.view().body.energy.value;
    CHECK(!f.lodge(item::Arrow, {1, 0, 0}, {0, -1, 0}));  // nothing was shot
    CHECK(f.loose(item::Bow, item::Arrow, 1, 900) && f.loose(item::Bow, item::Arrow, .5, 0) && f.loose(item::Bow, item::Arrow, 1, 0));
    CHECK(!f.loose(item::Bow, item::Arrow, 1, 0) && c.have(item::Arrow) == 0);
    CHECK(f.view().body.energy.value < energy && f.worn(item::Bow) > 0);
    const uint32_t near = f.lodge(item::Arrow, {1.2, .4, 0}, {.6, -.8, 0}), far = f.lodge(item::Arrow, {30, 0, 0}, {0, -1, 0});
    CHECK(near && far && near != far);
    CHECK(f.lose_arrow(item::Arrow) && !f.lose_arrow(item::Arrow));
    std::string err;
    CHECK_MSG(c.reload(err), err);
    Field& g = *c.field;
    CHECK(g.state().shafts.size() == 2 && g.state().aloft.empty() && c.have(item::Arrow) == 0);
    CHECK(g.state().shafts.at(near).dx == 600 && g.state().shafts.at(near).dy == -800);
    c.stand({});
    c.tick();
    CHECK(!g.gather(far) && g.gather(near) && !g.gather(near) && c.have(item::Arrow) == 1);
    CHECK(g.drop_shaft(far, {30, -.5, 0}, {1, 0, 0}) && g.state().shafts.at(far).at.y == -500);
    c.store_works = false;
    CHECK(!g.loose(item::Bow, item::Arrow, 1, 0) && c.have(item::Arrow) == 1);
    c.store_works = true;
    CHECK_MSG(c.reload(err), err);
    CHECK(c.field->state().shafts.size() == 1);
}

FT_TEST(archery_a_bow_wears_out) {
    Camp c;
    c.goods = {{item::Bow, 2}, {item::Arrow, 40}};
    c.start();
    c.stand({});
    c.tick();
    bool broke = false;
    int shots = 0;
    Stock stock;
    while (!broke && shots < 2000) {
        uint32_t id = 0;
        if (!c.field->loose(item::Bow, item::Arrow, 1, 0, &broke)) break;
        ++shots;
        id = c.field->lodge(item::Arrow, {.5, 0, 0}, {0, -1, 0});
        if (!id || !c.field->gather(id)) break;
    }
    CHECK_MSG(broke && shots == bow().life, std::to_string(shots));
    CHECK(c.have(item::Bow) == 1 && c.field->worn(item::Bow) == 0);
    std::string err;
    CHECK_MSG(c.reload(err), err);
    CHECK(c.have(item::Bow) == 1);
}

FT_TEST(archery_a_shot_wounds_kills_and_alarms_but_spares_companions) {
    Camp c;
    c.world.cover = [](double, double) { return Habitat{.45, .05, 0, 0}; };
    c.goods = {{item::Root, 1}};
    c.start();
    c.stand({50, 0, 0});
    c.tick();
    Wildlife w(300);
    CHECK(w.add(c.world, 41, AnimalKind::Horse, {51, 0, 0}) && w.add(c.world, 42, AnimalKind::Deer, {75, 0, 0}) && w.add(c.world, 43, AnimalKind::Bear, {60, 0, 40}));
    CHECK(w.feed(*c.field, 41, {50, 0, 0}));
    CHECK(!w.shot(*c.field, 41, 200, 6, {50, 0, 0}));
    const int hit = arrow_damage(arrow(), arrow_speed(bow(), arrow(), 1), 1.15);
    CHECK(w.shot(*c.field, 43, hit, 6, {50, 0, 0}) && !c.field->state().dead.contains(43));  // a bear is not stopped by one
    CHECK(w.shot(*c.field, 42, hit, 6, {50, 0, 0}) && c.field->state().dead.contains(42));
    CHECK(w.add(c.world, 44, AnimalKind::Deer, {90, 0, 0}));
    Disturbance d;
    d.person = {50, 0, 0};
    d.strikes = {{93, 0, 1}};
    w.advance(c.world, *c.field, 12, d, false);
    d.strikes.clear();
    for (int t = 18; t < 200; t += 6) w.advance(c.world, *c.field, t, d, false);
    for (const Animal& a : w.animals()) if (a.key == 44) CHECK_MSG(a.mood == Mood::Flee && length(a.p - DVec3{93, 0, 1}) > 9, mood_name(a.mood));
}

FT_TEST(archery_the_rack_lends_a_bow_and_a_sheaf_once) {
    FieldRules r;
    CHECK(!lent(r, item::Bow) && !lent(r, item::Arrow) && lent(r, item::Axe) == 1);
    r.freight = true;
    CHECK(lent(r, item::Bow) == 1 && lent(r, item::Arrow) == kSheaf && lent(r, item::Nail) == kNailBox && !lent(r, item::Stone));
}

FT_TEST(archery_the_limbs_bend_and_the_string_keeps_its_length) {
    const BowDef& b = bow();
    const BowShape rest = bow_shape(b, b.brace_m);
    CHECK_MSG(std::abs(rest.tip_z - b.brace_m) < .002 && std::abs(rest.tip_y * 2 - b.length_m) < .06, std::to_string(rest.tip_y));
    double bend = rest.bend - 1e-9, tip = rest.tip_y + 1e-9;
    for (int i = 0; i <= 10; ++i) {
        const double back = string_back(b, i * .1);
        const BowShape s = bow_shape(b, back);
        CHECK_MSG(std::abs(std::hypot(s.tip_y, back - s.tip_z) - rest.string_half) < .001, std::to_string(i));
        CHECK_MSG(s.bend >= bend && s.tip_y <= tip && s.bend < 1.5, std::to_string(s.bend));
        bend = s.bend, tip = s.tip_y;
        double y = 0, z = 0, size = 0;
        for (int k = 1; k <= 40; ++k) {
            const LimbPoint p = limb_point(b, s.bend, k / 40.);
            size += std::hypot(p.y - y, p.z - z), y = p.y, z = p.z;
        }
        CHECK_MSG(std::abs(size - b.length_m * .506) < .004, std::to_string(size));  // and the limbs theirs
    }
    CHECK(tip < rest.tip_y - .04);
}
