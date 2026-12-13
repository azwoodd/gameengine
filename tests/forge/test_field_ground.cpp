// Worked ground: turned soil, places cleared of weeds, trodden paths and stumps cut flush. Each stroke
// covers a small area, strokes join up, and all of it is there again after a reload.
#include <algorithm>

#include "FieldCamp.hpp"

using namespace fieldfx;

namespace {

Report work(Camp& c, Do what, const DVec3& at) {  // from a metre and a half away, facing +x
    c.stand(at - DVec3{1.5, 0, 0});
    return c.at(what, at, {1, 0, 0});
}
// Strokes at one place until it is finished.
int finish(Camp& c, Do what, const DVec3& at) {
    int n = 0;
    while (n < 9 && work(c, what, at).phase == Phase::Done) ++n;
    return n;
}
GroundLook look(const Camp& c, double x, double z) { return ground_look(c.field->state().ground, x, z); }
void gear(Camp& c) {
    for (ItemId t : {item::Hoe, item::Rake, item::Chisel}) DONE(c.act(Do::Collect, 0, t));
}

}  // namespace

FT_TEST(ground_hoe_strokes_join_into_one_plot) {
    Camp c;
    DENIED(work(c, Do::Till, {4, 0, 4}), Deny::NeedsTool);
    gear(c);
    DONE(work(c, Do::Till, {4, 0, 4}));
    const GroundLook first = look(c, 4, 4);
    CHECK_MSG(first.soil > .4 && first.soil < .95, "one stroke loosens it, " << first.soil);
    CHECK(first.clear >= first.soil && first.path == 0);  // what grew there is gone
    CHECK(look(c, 5.2, 4).soil == 0 && look(c, 4, 5.2).soil == 0);
    for (double x : {4., 4.6, 5.2})
        for (double z : {4., 4.6, 5.2}) finish(c, Do::Till, {x, 0, z});
    double least = 1;  // anywhere inside the plot, between the strokes too
    for (double x = 4; x <= 5.2; x += .1)
        for (double z = 4; z <= 5.2; z += .1) least = std::min(least, look(c, x, z).soil);
    CHECK_MSG(least > .95, "a gap of " << least);
    CHECK(look(c, 3, 4).soil == 0 && look(c, 6.2, 5).soil == 0);
    DENIED(work(c, Do::Till, {4.6, 0, 4.6}), Deny::NotNeeded);
}

FT_TEST(ground_edges_fade_instead_of_stopping) {
    Camp c;
    gear(c);
    finish(c, Do::Till, {4, 0, 4});
    double last = look(c, 4, 4).soil, jump = 0;
    for (double x = 4; x <= 5.5; x += .05) {
        const double now = look(c, x, 4).soil;
        CHECK(now <= last + 1e-9);
        jump = std::max(jump, last - now), last = now;
    }
    CHECK_MSG(last == 0 && jump < .25, "a step of " << jump);
}

FT_TEST(ground_is_not_dug_where_nothing_can_grow_or_something_stands) {
    Camp c;
    gear(c);
    c.world.cover = [](double x, double) { return Habitat{.4, x > 20 ? .9 : 0, x < -20 ? .9 : 0, x > 34 ? 1. : 0.}; };
    DENIED(work(c, Do::Till, {24, 0, 0}), Deny::BadSite);   // stones
    DENIED(work(c, Do::Till, {-24, 0, 0}), Deny::BadSite);  // sand
    DENIED(work(c, Do::Till, {38, 0, 0}), Deny::BadSite);   // the lake
    DENIED(work(c, Do::Tread, {38, 0, 0}), Deny::BadSite);
    DONE(work(c, Do::Tread, {24, 0, 0}));
    DONE(work(c, Do::Tread, {-24, 0, 0}));
    c.world.tree(71, 6, 0);
    c.world.stumps_left.push_back({72, {6, 0, 4}, .3, .3});
    c.world.rocks.push_back({73, {6, 0, 8}, .5});
    for (double z : {0., 4., 8.}) {
        CHECK(finish(c, Do::Till, {6, 0, z + .5}) > 0);
        CHECK_MSG(look(c, 6.02, z + .02).soil == 0, "it dug through what stands at " << z);
        CHECK(look(c, 6, z + .85).soil > 0);
    }
    finish(c, Do::Till, {6, 0, 8});
    DENIED(work(c, Do::Till, {6, 0, 8}), Deny::Blocked);
    c.stand({0, 0, 0});
    DENIED(c.at(Do::Till, {9, 0, 0}), Deny::TooFar);
}

FT_TEST(ground_raking_weeds_makes_neither_soil_nor_path) {
    Camp c;
    gear(c);
    DONE(work(c, Do::Weed, {4, 0, 0}));
    const GroundLook g = look(c, 4, 0);
    CHECK_MSG(g.clear > .95 && g.soil == 0 && g.path == 0, g.clear);
    DENIED(work(c, Do::Weed, {4, 0, 0}), Deny::NotNeeded);
    // Over a bed and a path it takes the weeds and leaves the ground alone.
    finish(c, Do::Till, {8, 0, 0});
    finish(c, Do::Tread, {8, 0, 1.4});
    const GroundLook bed = look(c, 8, 0), way = look(c, 8, 1.4);
    finish(c, Do::Weed, {8, 0, .7});
    CHECK(look(c, 8, 0).soil == bed.soil && look(c, 8, 1.4).path == way.path && look(c, 8, .7).clear > .95);
}

FT_TEST(ground_path_strokes_join_into_one_way) {
    Camp c;
    gear(c);
    for (double x = 2; x <= 8; x += .7) finish(c, Do::Tread, {x, 0, 3});
    double least = 1;
    for (double x = 2; x <= 7.6; x += .05) least = std::min(least, look(c, x, 3).path);  // first stroke to last
    CHECK_MSG(least > .95, "a break of " << least);
    CHECK(look(c, 5, 3).clear > .95 && look(c, 5, 3).soil == 0);
    CHECK(look(c, 5, 4.2).path == 0 && look(c, 5, 1.8).path == 0);
}

FT_TEST(ground_path_and_soil_take_each_others_place) {
    Camp c;
    gear(c);
    finish(c, Do::Till, {4, 0, 0});
    CHECK(look(c, 4, 0).soil > .95);
    finish(c, Do::Tread, {4, 0, 0});
    CHECK_MSG(look(c, 4, 0).path > .95 && look(c, 4, 0).soil < .05, look(c, 4, 0).soil);
    finish(c, Do::Till, {4, 0, 0});
    CHECK(look(c, 4, 0).soil > .95 && look(c, 4, 0).path < .05);
    for (const auto& [at, g] : c.field->state().ground) CHECK(g.soil + g.path <= 255);
}

FT_TEST(ground_changes_how_fast_one_walks) {
    Camp c;
    gear(c);
    finish(c, Do::Till, {4, 0, 0});
    finish(c, Do::Tread, {4, 0, 4});
    auto footing = [&](const DVec3& p) { c.stand(p), c.tick(); return c.field->view().footing; };
    const double grass = footing({0, 0, 0}), soil = footing({4, 0, 0}), path = footing({4, 0, 4});
    CHECK_MSG(grass == 1 && soil < .95 && path > 1.03, "soil " << soil << " path " << path);
}

FT_TEST(ground_is_the_same_after_a_reload) {
    Camp c;
    gear(c);
    c.world.stumps_left.push_back({901, {10, 0, 0}, .2, .3});
    finish(c, Do::Till, {-4.3, 0, -7.1});  // west and north of the landing, where cells count down
    finish(c, Do::Tread, {-4.3, 0, -5.9});
    finish(c, Do::Weed, {-4.3, 0, -4.4});
    c.stand({9, 0, 0});
    DONE(c.act(Do::Flush, 901));
    DENIED(c.act(Do::Flush, 901), Deny::NotNeeded);
    CHECK(c.field->state().flushed.contains(901));
    CHECK(c.field->save());
    const auto hash = c.field->hash();
    const auto cells = c.field->state().ground;
    std::string error;
    CHECK_MSG(c.reload(error) && c.field->hash() == hash, error);
    CHECK(c.field->state().ground == cells && cells.size() > 30 && c.field->state().flushed.contains(901));
}

FT_TEST(ground_that_could_not_be_saved_is_not_worked) {
    Camp c;
    gear(c);
    c.store_works = false;
    DENIED(work(c, Do::Till, {4, 0, 0}), Deny::NotSaved);
    CHECK(c.field->state().ground.empty() && look(c, 4, 0).soil == 0);
}

FT_TEST(ground_records_that_were_tampered_with_are_refused) {
    Camp c;
    gear(c);
    DONE(work(c, Do::Till, {4, 0, 0}));
    const Change good = c.saved.back();
    CHECK(good.what == Do::Till && good.ground.size() > 4);
    if (good.ground.size() < 5) return;
    c.saved.pop_back();
    std::string err;
    CHECK_MSG(c.reload(err), err);
    auto refused = [&](auto spoil) {
        Change bad = good;
        spoil(bad);
        return !c.field->replay(bad, err);
    };
    CHECK(refused([](Change& x) { x.ground.clear(); }));
    CHECK(refused([](Change& x) { x.ground.push_back(x.ground[0]); }));
    CHECK(refused([](Change& x) { x.ground[0].now.soil = x.ground[0].now.path = 200; }));
    CHECK(refused([](Change& x) { x.ground[0].dx = 90; }));
    CHECK(refused([](Change& x) { x.ground_at.x += 1; }));
    CHECK(refused([](Change& x) { x.what = Do::Weed; }));  // raking weeds turns no soil
    CHECK(c.field->replay(good, err));
}

FT_TEST(ground_birch_grows_in_a_bed_and_the_hoe_goes_round_it) {
    Camp c;
    c.goods = {{item::Stick, 2}};
    c.start();
    gear(c);
    finish(c, Do::Till, {4, 0, 0});
    c.stand({2.5, 0, 0});
    DONE(c.at(Do::Plant, {4, 0, 0}));
    finish(c, Do::Tread, {4, 0, 0});
    CHECK_MSG(look(c, 4.02, .02).soil > .9, "the path went over the cutting");
    CHECK(c.field->state().planted.size() == 1);
}

FT_TEST(ground_kinds_are_told_apart) {
    CHECK(surface_at({.1, 0, 0, 0}) == Surface::Grass);
    CHECK(surface_at({.8, .1, 0, 0}) == Surface::Litter);
    CHECK(surface_at({.5, .8, 0, 0}) == Surface::Stone);
    CHECK(surface_at({.2, 0, .8, .1}) == Surface::Sand);
    CHECK(surface_at({.2, 0, .1, .25}) == Surface::Mud);
}
