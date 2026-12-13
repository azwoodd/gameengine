// Carried timber put with other timber: beside it, in the hollow between two round pieces, or flat on a board.
// A pile holds still, is saved as it lies, and comes apart from the top.
#include <algorithm>
#include <chrono>
#include <cmath>

#include "FieldCamp.hpp"

using namespace fieldfx;

namespace {

FieldRules camp_rules() {
    FieldRules r;
    r.freight = true;
    return r;
}
// Limbed poles of one size, light enough to carry, along x and well apart.
std::vector<uint32_t> poles(Camp& c, int n, const DVec3& from = {0, 0, 0}, double apart = 1.2) {
    std::vector<uint32_t> ids;
    for (int i = 0; i < n; ++i) {
        StemFact s = c.stem(3000 + i, {0, 0, 0}, 120, 3400);
        const double len = s.timber.length_mm * .001, z = from.z + i * apart;
        s.branches_cm3 = 0;
        s.butt = {from.x, c.world.ground(from.x, z) + s.timber.a_mm * .0005, z};
        s.tip = {from.x + len, c.world.ground(from.x + len, z) + s.timber.b_mm * .0005, z};
        c.stand({from.x + len / 2, 0, z + .8});
        const Report r = c.adopt(s);
        CHECK_MSG(r.phase == Phase::Done, said(r));
        ids.push_back(r.made);
        c.wait(120);
    }
    return ids;
}
Report lift(Camp& c, uint32_t id) {
    c.walk_to(c.middle(id) + DVec3{0, 0, .8}, .2);
    return c.act(Do::Shoulder, id);
}
// Put down with `other`, looking at a point `over` from its middle.
Report stack(Camp& c, uint32_t id, uint32_t other, const DVec3& over) {
    const DVec3 at = c.middle(other) + over;
    c.walk_to({at.x, 0, at.z + 1.}, .2);
    Order o;
    o.what = Do::PutDown, o.target = id, o.other = other, o.at = at, o.dir = {0, 0, 1};
    return c.act(o);
}
double across(const Camp& c, uint32_t a, uint32_t b) { return std::abs(c.middle(a).z - c.middle(b).z); }
// Between the axes at the ends and the middle, less both radii: below zero they are inside each other.
double gap(const Camp& c, uint32_t a, uint32_t b) {
    const Log &x = c.wood(a), &y = c.wood(b);
    double least = 1e9;
    for (double u : {0., .5, 1.}) {
        double v;
        const double d = point_gap(lerp3(metres(x.a), metres(x.b), u), metres(y.a), metres(y.b), v);
        auto r = [](const Timber& t, double w) { return (t.a_mm + (t.b_mm - t.a_mm) * w) * .0005; };
        least = std::min(least, d - r(x.timber, u) - r(y.timber, v));
    }
    return least;
}
std::map<uint32_t, DVec3> places(const Camp& c) {
    std::map<uint32_t, DVec3> m;
    for (const auto& [id, l] : c.field->state().logs) m[id] = c.middle(id);
    return m;
}
double furthest(const std::map<uint32_t, DVec3>& was, const std::map<uint32_t, DVec3>& is) {
    double far = 0;
    for (const auto& [id, p] : was) far = std::max(far, length(is.at(id) - p));
    return far;
}

}  // namespace

FT_TEST(field_stack_lays_a_carried_log_beside_another) {
    Camp c(camp_rules());
    const auto id = poles(c, 2);
    DONE(lift(c, id[1]));
    DONE(stack(c, id[1], id[0], {0, 0, .3}));
    const DVec3 put = c.middle(id[1]);
    c.wait(300);
    const DVec3 d = normalize(metres(c.wood(id[0]).b) - metres(c.wood(id[0]).a)), e = normalize(metres(c.wood(id[1]).b) - metres(c.wood(id[1]).a));
    CHECK_MSG(std::abs(dot(d, e)) > .999, dot(d, e));                  // not the way the person faced
    CHECK_MSG(gap(c, id[0], id[1]) > -.002 && gap(c, id[0], id[1]) < .03, gap(c, id[0], id[1]));
    CHECK_MSG(c.middle(id[1]).z > c.middle(id[0]).z, "on the side looked at");
    CHECK_MSG(std::abs(c.middle(id[0]).x - c.middle(id[1]).x) < .02, "ends in line");
    CHECK_MSG(length(c.middle(id[1]) - put) < .01, length(c.middle(id[1]) - put));
}

FT_TEST(field_stack_rests_a_log_in_the_hollow_between_two) {
    Camp c(camp_rules());
    const auto id = poles(c, 3);
    DONE(lift(c, id[1]));
    DONE(stack(c, id[1], id[0], {0, 0, .3}));
    c.wait(200);
    DONE(lift(c, id[2]));
    DONE(stack(c, id[2], id[0], {0, .2, .08}));
    const DVec3 put = c.middle(id[2]);
    for (uint32_t below : {id[0], id[1]}) CHECK_MSG(std::abs(gap(c, id[2], below)) < .004, gap(c, id[2], below));
    c.wait(900);
    CHECK_MSG(length(c.middle(id[2]) - put) < .01, length(c.middle(id[2]) - put));
    for (uint32_t below : {id[0], id[1]}) CHECK_MSG(std::abs(gap(c, id[2], below)) < .006, gap(c, id[2], below));
    CHECK(c.field->moving().empty());
}

FT_TEST(field_stack_never_balances_a_log_on_one_other) {
    Camp c(camp_rules());
    const auto id = poles(c, 2);
    DONE(lift(c, id[1]));
    DONE(stack(c, id[1], id[0], {0, .2, 0}));
    c.wait(120);
    CHECK_MSG(std::abs(c.middle(id[1]).y - c.middle(id[0]).y) < .03, c.middle(id[1]).y - c.middle(id[0]).y);
    CHECK(across(c, id[0], id[1]) > .08);

    // Dropped along the top of one by hand, it rolls off.
    DONE(lift(c, id[1]));
    DONE(c.at(Do::PutDown, c.middle(id[0]) + DVec3{0, 0, .02}, {1, 0, 0}, id[1]));
    c.wait(400);
    CHECK_MSG(std::abs(c.middle(id[1]).y - c.middle(id[0]).y) < .03, c.middle(id[1]).y - c.middle(id[0]).y);
}

FT_TEST(field_stack_of_six_holds_is_saved_and_comes_apart) {
    Camp c(camp_rules());
    const auto id = poles(c, 6);
    auto add = [&](int which, int with, const DVec3& over) {
        const Report up = lift(c, id[which]);
        CHECK_MSG(up.phase == Phase::Done, which << ": " << said(up));
        const Report down = stack(c, id[which], id[with], over);
        CHECK_MSG(down.phase == Phase::Done, which << ": " << said(down));
        c.wait(200);
    };
    add(1, 0, {0, 0, .3});
    add(2, 1, {0, 0, .3});
    add(3, 0, {0, .15, .06});
    add(4, 1, {0, .15, .06});
    add(5, 3, {0, .15, .06});
    const auto built = places(c);
    for (int low : {0, 1, 2}) CHECK_MSG(built.at(id[low]).y < .09, low << " at " << built.at(id[low]).y);
    for (int up : {3, 4}) CHECK_MSG(built.at(id[up]).y > .12 && built.at(id[up]).y < .2, up << " at " << built.at(id[up]).y);
    CHECK_MSG(built.at(id[5]).y > .2, built.at(id[5]).y);
    c.wait(1200);
    CHECK_MSG(furthest(built, places(c)) < .01, furthest(built, places(c)));
    for (size_t i = 0; i < id.size(); ++i)
        for (size_t j = i + 1; j < id.size(); ++j) CHECK_MSG(gap(c, id[i], id[j]) > -.006, i << " in " << j << " " << gap(c, id[i], id[j]));
    std::string err;
    CHECK(c.field->save());
    const auto lies = places(c);
    CHECK_MSG(c.reload(err) && furthest(lies, places(c)) == 0, err);

    c.walk_to(metres(c.wood(id[0]).a) + DVec3{0, 0, -.8}, .2);
    DENIED(c.act(Do::Drag, id[0]), Deny::Blocked);       // two others lie on it
    DONE(lift(c, id[5]));
    DONE(c.at(Do::PutDown, c.who.feet + DVec3{0, 0, 1.2}, {1, 0, 0}, id[5]));
    c.wait(120);
    const double was = c.middle(id[3]).y;
    DONE(c.act(Do::Shoulder, id[0]));                    // pulled out from under it
    c.wait(600);
    CHECK_MSG(c.middle(id[3]).y < was - .04, was << " to " << c.middle(id[3]).y);
    CHECK(c.field->state().logs.size() == 6 && c.wood_balances() && c.field->moving().empty());
    for (int a : {1, 2, 3, 4, 5})
        for (int b : {1, 2, 3, 4, 5}) if (a < b) CHECK_MSG(gap(c, id[a], id[b]) > -.006, a << " in " << b << " " << gap(c, id[a], id[b]));
}

FT_TEST(field_stack_takes_a_board_back_on_top) {
    Camp c(camp_rules());
    c.tools();
    c.stand({1, 0, 1});
    StemFact s = c.stem(3100, {0, 0, 0}, 260, 3000);
    s.branches_cm3 = 0;
    const Report tree = c.adopt(s);
    DONE(tree);
    c.wait(120);
    const Report sawn = c.act(Do::Mill, tree.made);
    DONE(sawn);
    c.wait(200);
    std::vector<uint32_t> boards;
    for (const auto& [id, l] : c.field->state().logs)
        if (l.timber.shape == Shape::Sawn) boards.push_back(id);
    const uint32_t top = *std::max_element(boards.begin(), boards.end(), [&](uint32_t x, uint32_t y) { return c.middle(x).y < c.middle(y).y; });
    const DVec3 from = c.middle(top);
    uint32_t below = 0;
    for (uint32_t id : boards) if (id != top && across(c, id, top) < .003 && std::abs(c.middle(id).x - from.x) < .003) below = id;
    CHECK_MSG(below, "a stack of at least two");
    if (!below) return;
    DONE(lift(c, top));
    c.walk_to(from + DVec3{0, 0, 4}, .2);
    DONE(stack(c, top, below, {0, .1, 0}));
    c.wait(300);
    CHECK_MSG(length(c.middle(top) - from) < .003, length(c.middle(top) - from));
    DENIED(c.act(Do::Shoulder, below), Deny::Blocked);
}

FT_TEST(field_stack_keeps_clear_of_what_stands_there) {
    Camp c(camp_rules());
    const auto id = poles(c, 2, {0, 0, 0}, 2.);
    const DVec3 mid = c.middle(id[0]);
    c.world.tree(960, mid.x, mid.z + .22, .1);           // close by on one side
    DONE(lift(c, id[1]));
    DONE(stack(c, id[1], id[0], {.0, 0, .3}));
    CHECK_MSG(c.middle(id[1]).z < mid.z, c.middle(id[1]).z - mid.z);
    DONE(lift(c, id[1]));
    c.world.tree(961, mid.x, mid.z - .22, .1);           // and on the other
    DENIED(stack(c, id[1], id[0], {.0, 0, .3}), Deny::BadSite);
    CHECK(c.field->view().shoulder == id[1]);
}

FT_TEST(field_stack_shows_where_the_piece_will_lie) {
    Camp c(camp_rules());
    const auto id = poles(c, 2);
    DONE(lift(c, id[1]));
    const DVec3 at = c.middle(id[0]) + DVec3{0, 0, .3};
    c.walk_to({at.x, 0, at.z + 1}, .2);
    Order o;
    o.what = Do::PutDown, o.target = id[1], o.other = id[0], o.at = at;
    Log ghost;
    CHECK(c.field->preview_down(o, ghost));
    DONE(c.act(o));
    CHECK(ghost.a == c.wood(id[1]).a && ghost.b == c.wood(id[1]).b);
    CHECK(!c.field->preview_down(o, ghost));             // nothing is carried any more
}

FT_TEST(field_stack_holds_on_a_slope) {
    Camp c(camp_rules());
    c.world.height = [](double, double z) { return z * .14; };  // 8 degrees, the logs lie along the hill
    const auto id = poles(c, 3);
    DONE(lift(c, id[1]));
    DONE(stack(c, id[1], id[0], {0, .04, .3}));
    c.wait(200);
    DONE(lift(c, id[2]));
    DONE(stack(c, id[2], id[0], {0, .2, .08}));
    const auto built = places(c);
    c.wait(900);
    CHECK_MSG(furthest(built, places(c)) < .02, furthest(built, places(c)));
    CHECK_MSG(std::abs(gap(c, id[2], id[0])) < .006 && std::abs(gap(c, id[2], id[1])) < .006, gap(c, id[2], id[0]) << " " << gap(c, id[2], id[1]));
}

FT_TEST(field_stack_keeps_the_kerf_open_and_detects_a_butt_only_contact) {
    Camp c(camp_rules());
    LogBody log;
    log.a = {0, .18, 0}, log.b = {.6, .17, 0};
    log.ra = .18, log.rb = .17, log.mass_kg = 45;
    LogBody rest = log;
    rest.a = {.604, .17, 0}, rest.b = {6, .08, 0};
    rest.ra = .17, rest.rb = .08;
    CHECK(timber_lift(log, rest) < 0);
    const auto butt = log.a;
    Rope none;
    for (int i = 0; i < 120; ++i) haul(c.world, {}, log, none, {}, 1., false, {rest});
    CHECK_MSG(length(log.a - butt) < .003, length(log.a - butt));
    // A pair with separated tips and midpoints can still overlap at the thick end.
    auto neighbour = rest;
    neighbour.a.z = neighbour.b.z = .30;
    CHECK(timber_lift(neighbour, rest) > .1);
}

FT_TEST(field_stack_preview_among_many_logs_does_not_move_them) {
    Camp c(camp_rules());
    const auto ids = poles(c, 128, {0,0,0}, .21);
    DONE(lift(c, ids.back()));
    const auto at = c.middle(ids[0]);
    c.stand(at + DVec3{0,0,1});
    c.tick();
    Order o;
    o.what = Do::PutDown, o.target = ids.back(), o.other = ids[0], o.at = at + DVec3{0,0,-.2};
    const auto before = c.field->hash();
    Log ghost;
    const auto start = std::chrono::steady_clock::now();
    for (int i = 0; i < 100; ++i) CHECK(c.field->preview_down(o, ghost));
    const double us = std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now()-start).count()/100;
    ft::measure("field.stack_preview.128_logs", us, "us");
    CHECK(before == c.field->hash() && ghost.id == o.target);
}
