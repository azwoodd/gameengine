// Things fixed up by hand: a pulley block or a torch on a tree, a built piece or a log. They stay through a
// reload, come down when what holds them goes, and a load hoisted through a block can be tied off there and
// taken back later without anything dropping or being counted twice.
#include <algorithm>
#include <cmath>

#include "FieldCamp.hpp"
#include "forge/gameplay/LandingCabin.hpp"

using namespace fieldfx;

namespace {

// A limbed stem from `butt` along `dir`, with nobody near it.
uint32_t stem(Camp& c, uint64_t tree, const DVec3& butt, const DVec3& dir = {1, 0, 0}, int32_t dbh = 200, int32_t height = 6000) {
    StemFact s = c.stem(tree, {0, 0, 0}, dbh, height);
    const double len = s.timber.length_mm * .001;
    s.branches_cm3 = 0;
    s.butt = {butt.x, c.world.ground(butt.x, butt.z) + s.timber.a_mm * .0005, butt.z};
    DVec3 tip = butt;
    for (double reach = len, k = 0; k < 8; ++k) {
        tip = butt + normalize(dir) * reach;
        s.tip = {tip.x, c.world.ground(tip.x, tip.z) + s.timber.b_mm * .0005, tip.z};
        reach *= len / length(s.tip - s.butt);
    }
    const Report r = c.adopt(s);
    CHECK_MSG(r.phase == Phase::Done, said(r));
    c.tick();
    return r.made;
}
// The middle of a piece right now, moving or not.
DVec3 middle_now(const Camp& c, uint32_t id) {
    for (const auto& [i, b] : c.field->moving())
        if (i == id) return lerp3(b.a, b.b, .5);
    return c.middle(id);
}
FieldRules freight() {
    FieldRules r;
    r.freight = true;
    return r;
}
bool noted(const Camp& c, const char* what) {
    return std::any_of(c.log.begin(), c.log.end(), [&](const Report& r) { return r.text.find(what) != std::string::npos; });
}

}  // namespace

FT_TEST(field_block_and_torch_fix_to_a_tree_come_down_with_it_and_replay) {
    Camp c;
    c.world.cover = [](double, double) { return Habitat{.45, .05, 0, 0}; };
    c.world.trees = {{901, {52, 0, 0}, .2, 14, 4, 2}};
    c.goods = {{item::Block, 1}, {item::Torch, 1}};
    c.start();
    c.stand({51, 0, 0});
    c.tick();
    const HitchKnot low{HitchOn::Tree, 901, 1500, spot({51.8, 1.5, 0})}, high{HitchOn::Tree, 901, 1700, spot({51.8, 1.7, 0})};
    CHECK(!c.field->mount_problem(item::Block, {HitchOn::Tree, 777, 1500, spot({51.8, 1.5, 0})}).empty());  // no such tree
    CHECK(!c.field->mount(item::Stick, low));                                                                // not a fixture
    CHECK(!c.field->mount(item::Block, low, true));                                                          // only a torch burns
    const uint32_t block = c.field->mount(item::Block, low);
    const uint32_t torch = c.field->mount(item::Torch, high, true);
    CHECK(block && torch && !c.have(item::Block) && !c.have(item::Torch));
    CHECK(!c.field->mount(item::Block, low));  // none left
    const auto pulley=c.field->fixture_point(c.field->state().fixtures.at(block));
    CHECK(pulley && std::abs(pulley->x-51.68)<.001); // 12 cm clearance from measured bark
    CHECK(c.field->state().fixtures.at(torch).lit && !c.field->state().fixtures.at(block).lit);
    // Back in the pack, and up again.
    CHECK(c.field->unmount(block) && c.have(item::Block) == 1 && !c.field->state().fixtures.contains(block));
    const uint32_t again = c.field->mount(item::Block, low);
    CHECK(again && again != block);
    const auto fixed = c.field->state().fixtures;
    std::string err;
    CHECK_MSG(c.reload(err), err);
    CHECK(c.field->state().fixtures == fixed && c.field->state().fixtures.at(torch).lit);
    // Out of reach, nothing comes down by hand.
    c.stand({58, 0, 0});
    CHECK(!c.field->unmount(again));
    // The tree goes: both fall, to a pile where they were, and the record replays.
    std::erase_if(c.world.trees, [](auto& t) { return t.key == 901; });
    c.wait(61);
    CHECK_MSG(c.field->state().fixtures.empty(), c.field->state().fixtures.size());
    CHECK(noted(c, "A block fell") && noted(c, "A torch fell"));
    CHECK(c.have(item::Block) == 0 && c.have(item::Torch) == 0);
    CHECK_MSG(c.reload(err), err);
    CHECK(c.field->state().fixtures.empty());
}

// Aaron, 16 December: a torch on a cabin wall, outside or in, by the same F. A block needs a beam or a tree.
FT_TEST(field_torch_fixes_to_a_cabin_wall_inside_or_out_and_replays) {
    Camp c;
    c.cfg.landing = LocalFrame::at_geodetic(43.094823 * kPi / 180, -79.036943 * kPi / 180, 0);
    c.goods = {{item::Block, 1}, {item::Torch, 2}};
    c.start();
    CHECK(c.field->discover({0, 0, -12}, kLandingCabin, false));
    const auto& hut = c.field->state().camps.at(kLandingCabin);
    const double floor = metres(hut.plan.at).y;
    c.stand({2.4, 0, -13.25});
    c.tick();
    const HitchKnot outside{HitchOn::Camp, kLandingCabin, 0, spot({1.62, floor + 1.6, -13.25})};
    const HitchKnot inside{HitchOn::Camp, kLandingCabin, 0, spot({1.38, floor + 1.6, -13.25})};
    CHECK(wall_normal(hut.plan, metres(outside.at)).x > .9 && wall_normal(hut.plan, metres(inside.at)).x < -.9);
    CHECK(!c.field->mount_problem(item::Block, outside).empty());  // a block hangs from a beam
    CHECK(!c.field->mount_problem(item::Torch, {HitchOn::Camp, kLandingCabin, 0, spot({6, floor + 1.6, -12})}).empty());  // off the wall
    CHECK(!c.field->mount_problem(item::Torch, {HitchOn::Camp, kLandingCabin, 0, spot({1.62, floor + 3.4, -12})}).empty());  // up on the roof
    // Under, over or beside a window, or by the door: the torch would cross it.
    const DVec3 mid = metres(hut.plan.at);
    const HitchKnot bottom{HitchOn::Camp, kLandingCabin, 0, spot(mid + DVec3{1.632, .255, -.4})};
    auto below = bottom;
    --below.at.y;
    CHECK(!fixture_host(c.field->state(), below));
    const auto low = c.field->mount(item::Torch, bottom, true);
    CHECK(low && c.field->unmount(low));
    for (const DVec3 by : {DVec3{1.62, 1.0, -.4}, DVec3{1.62, 1.6, .3}, DVec3{1.62, 1.4, .8}, DVec3{.2, 1.4, 1.62}})
        CHECK(by_opening(hut.plan, mid + by));
    CHECK(!by_opening(hut.plan, metres(outside.at)) && !by_opening(hut.plan, metres(inside.at)));
    CHECK(c.field->mount_problem(item::Torch, {HitchOn::Camp, kLandingCabin, 0, spot(mid + DVec3{1.62, 1.0, -.6})}) ==
          "No room there: it would cross a window or the door");
    const uint32_t out = c.field->mount(item::Torch, outside, true);
    CHECK(out && c.field->fixture_point(c.field->state().fixtures.at(out)).has_value());
    c.stand({.6, 0, -13.25});
    c.tick();
    const uint32_t in = c.field->mount(item::Torch, inside, true);
    CHECK(in && c.have(item::Torch) == 0);
    const auto fixed = c.field->state().fixtures;
    std::string err;
    CHECK_MSG(c.reload(err), err);
    CHECK(c.field->state().fixtures == fixed);
    c.stand({.6, 0, -13.25});
    c.tick();
    CHECK_MSG(c.field->unmount(in), length(*c.field->fixture_point(fixed.at(in)) - c.who.feet));
    CHECK(c.have(item::Torch) == 1);
}

FT_TEST(field_load_tied_off_at_a_block_stays_up_through_reloads_and_comes_down_again) {
    Camp c(freight());
    c.world.cover = [](double, double) { return Habitat{.45, .05, 0, 0}; };
    c.world.trees = {{901, {3, 0, -1.3}, .25, 14, 4, 2}};
    c.goods = {{item::Rope, 1}, {item::Block, 1}};
    c.start();
    const uint32_t a = stem(c, 2001, {0, 0, 0}, {1, 0, 0}, 150);  // hangs clear of the trunk under the block
    const int32_t len = c.wood(a).timber.length_mm;
    c.wait(240);
    c.stand({3, 0, .8});  // on the far side: the log swings away from the person
    c.tick();
    const HitchKnot knot{HitchOn::Tree, 901, 2400, spot({3, 2.4, -1})};
    CHECK_MSG(c.field->mount_problem(item::Block, knot).empty(), c.field->mount_problem(item::Block, knot));
    const uint32_t block = c.field->mount(item::Block, knot);
    CHECK(block);
    const DVec3 ground = c.middle(a);
    Order tie;
    tie.what = Do::Tie, tie.target = a, tie.along[0] = len / 2, tie.mm[0] = 2300;
    DONE(c.act(tie));
    c.who.block = block;
    c.who.wind = 1;
    c.wait(170);
    c.who.wind = 0;
    c.wait(40);
    const double lift = middle_now(c, a).y - ground.y;
    CHECK_MSG(lift > .5 && c.field->load_hangs(), "up " << lift);
    // Saved while it hangs, it is tied off at the block: the rope stays there, the log in the air.
    CHECK(c.field->save());
    const auto& tied = c.field->state().fixtures.at(block);
    CHECK(tied.line == a && tied.line_mm > 100 && !c.have(item::Rope));
    CHECK(c.wood(a).where == Where::Slung && c.wood(a).holder == block);
    const double slung = c.middle(a).y;
    CHECK_MSG(slung - ground.y > .4, "slung at " << slung - ground.y);
    // While it hangs it is not cut or carried off.
    CHECK(c.cut(a, len / 3).phase == Phase::Refused);
    CHECK(c.act(Do::Shoulder, a).phase == Phase::Refused);
    // Two reloads: one log, one block, one rope, all where they were.
    std::string err;
    const auto logs = c.field->state().logs.size();
    for (int i = 0; i < 2; ++i) {
        CHECK_MSG(c.reload(err), err);
        c.wait(90);
        CHECK(c.field->state().logs.size() == logs && c.field->state().fixtures.size() == 1 && c.wood_balances());
        CHECK_MSG(std::abs(c.middle(a).y - slung) < .01, c.middle(a).y - slung);
    }
    // Taking the line back holds it where it was: nothing drops. Then it is let down.
    CHECK(c.field->take_line(block));
    CHECK(c.have(item::Rope) == 1 && !c.field->state().fixtures.at(block).line && c.wood(a).where == Where::Ground);
    c.wait(40);
    CHECK_MSG(std::abs(middle_now(c, a).y - slung) < .2, middle_now(c, a).y - slung);
    c.who.wind = -1;
    c.wait(420);
    c.who.wind = 0;
    CHECK_MSG(middle_now(c, a).y - ground.y < .25, middle_now(c, a).y - ground.y);
    DONE(c.act(Do::Untie));
    c.who.block = 0;
    c.wait(240);
    CHECK_MSG(c.reload(err), err);
    CHECK(c.wood_balances() && c.have(item::Rope) == 1 && c.field->state().fixtures.size() == 1);
}

FT_TEST(field_block_strength_follows_its_host_and_stops_at_the_hoist_limit) {
    Camp c;
    c.world.cover = [](double, double) { return Habitat{.45, .05, 0, 0}; };
    c.world.trees = {{901, {52, 0, 0}, 1.0, 30, 6, 2}, {902, {50, 0, 2}, .05, 6, 2, 1}};
    c.goods = {{item::Block, 2}};
    c.start();
    c.stand({51, 0, 1});
    c.tick();
    const uint32_t big = c.field->mount(item::Block, {HitchOn::Tree, 901, 1500, spot({51, 1.5, 0})});
    const uint32_t thin = c.field->mount(item::Block, {HitchOn::Tree, 902, 1500, spot({50, 1.5, 1.8})});
    CHECK(big && thin);
    const double strong = c.field->hoist_limit_kg(c.field->state().fixtures.at(big));
    const double weak = c.field->hoist_limit_kg(c.field->state().fixtures.at(thin));
    CHECK_MSG(strong == kHoistLimitKg, strong);  // a great trunk: no more than any hoist is rated for
    CHECK_MSG(weak > 200 && weak < 1500, weak);  // a sapling bends under a few hundred kilograms
}
