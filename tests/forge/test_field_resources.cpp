// Items, recipes, the quick belt, foraging and campfires, each on its own.
#include <algorithm>
#include <map>
#include <set>

#include "FieldFixture.hpp"
#include "TestHarness.hpp"
#include "TreeFixture.hpp"
#include "forge/gameplay/Campfire.hpp"
#include "forge/gameplay/Forage.hpp"

using namespace fieldfx;

// ---- items ----

FT_TEST(field_recipes_never_create_mass) {
    std::string err;
    CHECK_MSG(check_recipes(recipes(), err), err);
    auto bad = recipes();
    bad[0].out[0].count = 50;
    CHECK(!check_recipes(bad, err));
    const Recipe& cord = *find_recipe(1);
    CHECK((missing_for(cord, {}) == std::vector<Stack>{{item::Fibre, 2}}));
    CHECK((missing_for(cord, {{item::Fibre, 3}}, 2) == std::vector<Stack>{{item::Fibre, 1}}));
    CHECK(!has_tool(*find_recipe(6), {{item::Stick, 2}}) && has_tool(*find_recipe(6), {{item::Flake, 1}}));
}

FT_TEST(field_pack_has_limits_and_water_needs_a_vessel) {
    Stock s;
    CHECK(!add_to(s, {{item::Stone, -1}}) && s.empty());
    CHECK(!add_to(s, {{item::Stone, 2}, {item::Stick, -1}}) && s.empty());  // all or nothing
    CHECK(!add_to(s, {{9999, 1}}));
    CHECK(add_to(s, {{item::RawWater, 1}}) && fits(s, {}) == Fit::NoVessel);
    CHECK(add_to(s, {{item::Vessel, 1}, {item::RawWater, 3}}) && fits(s, {}) == Fit::Yes);
    CHECK(add_to(s, {{item::CleanWater, 1}}) && fits(s, {}) == Fit::NoVessel);
    Stock stones{{item::Stone, 41}};
    CHECK(fits(stones, {}) == Fit::TooHeavy);
    CHECK(fits({{item::Fibre, 200}}, {}) == Fit::NoRoom);
}

FT_TEST(field_belt_shows_every_owned_tool_and_nothing_else) {
    Belt b;
    b.refresh({});
    for (ItemId i : b.slots()) CHECK(i == kEmptyHands);
    Stock s;
    for (ItemId t = item::Axe; t <= item::Chisel; ++t) {
        add_to(s, {{t, 1}});
        b.refresh(s);
    }
    for (int i = 0; i < 8; ++i) CHECK(b.at(i) == item::Axe + (ItemId)i);  // all eight, in the order collected
    CHECK(b.at(8) == kEmptyHands && b.at(9) == kEmptyHands);
    CHECK(b.put(0, item::Saw) && b.at(0) == item::Saw && b.at(1) == item::Axe);
    CHECK(!b.put(9, item::Saw) && !b.put(3, item::Stone));
    add_to(s, {{item::Saw, -1}, {item::Stone, 2}});
    b.refresh(s);
    CHECK(b.at(0) == item::Stone);  // the free slot is used again
    std::set<ItemId> seen;
    for (ItemId i : b.slots()) CHECK(i == kEmptyHands || (count_of(s, i) > 0 && seen.insert(i).second));
}

// ---- foraging ----

namespace {
ForageConfig forage(Habitat h, uint64_t seed = treefx::kWorldSeed) {
    ForageConfig c;
    c.world_seed = seed;
    c.habitat = [h](const DVec3&) { return h; };
    return c;
}
std::map<NodeKind, int> census(const std::vector<Node>& n) {
    std::map<NodeKind, int> m;
    for (const Node& x : n) ++m[x.kind];
    return m;
}
}  // namespace

FT_TEST(field_forage_places_are_stable_and_belong_to_their_tile) {
    const SyntheticHeight ground(treefx::kWorldSeed);
    const auto area = treefx::pilot_area();
    const ForageConfig cfg = forage({.35, .1, 0, 0});
    const auto a = tile_nodes(area.corner_tile, cfg, ground), b = tile_nodes(area.corner_tile, cfg, ground);
    CHECK(!a.empty() && a.size() == b.size());
    std::set<uint64_t> keys;
    for (size_t i = 0; i < a.size(); ++i) {
        CHECK(a[i].key == b[i].key && a[i].full == b[i].full && length(a[i].root - b[i].root) == 0);
        CHECK(keys.insert(a[i].key).second && tile_key(tile_at(a[i].root, kChunkLevel)) == a[i].tile);
        Node alone;  // one place regenerates without its neighbours
        CHECK(make_node(area.corner_tile, a[i].kind, a[i].index, cfg, ground, alone) && alone.key == a[i].key);
        const NodeRule& r = cfg.rules.of(a[i].kind);
        CHECK(a[i].full >= r.least && a[i].full <= r.most);
    }
    for (uint32_t i = 0; i < 4096; ++i)
        CHECK(!keys.count(eco::make_candidate(area.corner_tile, i, treefx::stand_config()).key));  // never a tree's key
    const auto other = tile_nodes(area.corner_tile, forage({.35, .1, 0, 0}, 5), ground);
    CHECK(other.empty() || other[0].key != a[0].key);
    Node none;
    CHECK(!make_node(area.corner_tile, NodeKind::Stone, 256, cfg, ground, none));
    ft::measure("field.forage.places_per_tile", (double)a.size(), "places");
}

FT_TEST(field_forage_follows_the_habitat) {
    const SyntheticHeight ground(treefx::kWorldSeed);
    const Tile t = treefx::pilot_area().corner_tile;
    CHECK(tile_nodes(t, forage({.5, .5, .5, .9}), ground).empty());  // nothing under the lake
    auto wood = census(tile_nodes(t, forage({.9, 0, 0, 0}), ground)), meadow = census(tile_nodes(t, forage({0, 0, 0, 0}), ground));
    auto bank = census(tile_nodes(t, forage({.2, 0, 0, .12}), ground)), beach = census(tile_nodes(t, forage({0, 0, 1, 0}), ground));
    auto edge = census(tile_nodes(t, forage({.5, 0, 0, 0}), ground));
    CHECK(wood[NodeKind::Stick] > 80 && meadow[NodeKind::Stick] == 0 && meadow[NodeKind::Bark] == 0);
    CHECK(bank[NodeKind::Fibre] > meadow[NodeKind::Fibre] && bank[NodeKind::Berries] == 0);
    CHECK(edge[NodeKind::Berries] > wood[NodeKind::Berries] && meadow[NodeKind::Berries] == 0);
    CHECK(beach[NodeKind::Stone] > 3 * meadow[NodeKind::Stone] && beach[NodeKind::Fibre] == 0);
}

FT_TEST(field_forage_regrows_with_time_and_stone_never_does) {
    const ForageRules r;
    Node n{1, NodeKind::Berries, 2, 3, {}, 5};
    const NodeRule& berry = r.of(NodeKind::Berries);
    Picked p = after_pick(n, berry, nullptr, 1000, 4);
    CHECK(available(n, berry, &p, 1000) == 1 && available(n, berry, &p, 0) == 1);  // an earlier time changes nothing
    CHECK(available(n, berry, &p, 1000 + berry.regrow_ticks - 1) == 1);
    CHECK(available(n, berry, &p, 1000 + berry.regrow_ticks) == 2);
    CHECK(available(n, berry, &p, 1000 + 1000 * berry.regrow_ticks) == 5);  // never more than it held
    Picked q = after_pick(n, berry, &p, 1000 + 2 * berry.regrow_ticks, 3);
    CHECK(q.taken == 5 && available(n, berry, &q, q.tick) == 0);
    n.kind = NodeKind::Stone;
    p = after_pick(n, r.of(NodeKind::Stone), nullptr, 5, 5);
    CHECK(available(n, r.of(NodeKind::Stone), &p, INT64_MAX / 2) == 0);
}

// ---- fires ----

namespace {
Fire lit_fire(int grams, int heat = 500) {
    Fire f;
    f.id = 1, f.stones = 8, f.fuel_mg = grams * 1000LL, f.lit = true, f.heat = heat;
    return f;
}
}  // namespace

FT_TEST(field_fire_burns_its_fuel_and_a_full_one_lasts_the_night) {
    const FireRules r;
    Fire f = lit_fire(12'000);
    const double guess = hours_left(f, r);
    int64_t ticks = 0, before = f.fuel_mg;
    while (f.lit && ticks < 100 * kGameHour) {
        burn(f, r, 0, false);
        CHECK(f.fuel_mg <= before && f.fuel_mg >= 0 && f.heat >= 0 && f.heat <= 1000);
        before = f.fuel_mg;
        ++ticks;
    }
    const double hours = (double)ticks / kGameHour;
    CHECK_MSG(hours > 8 && hours < 13 && std::abs(hours - guess) < .1, hours << " h, predicted " << guess);
    CHECK(f.fuel_mg == 0 && f.embers > 0);
    for (int i = 0; i < r.ember_ticks + 2000; ++i) burn(f, r, 0, false);
    CHECK(f.embers == 0 && f.heat == 0);
    ft::measure("field.fire.hours_on_12kg", hours, "h");
}

FT_TEST(field_rain_drowns_a_small_fire_and_not_a_fed_or_covered_one) {
    const FireRules r;
    auto after = [&](int grams, int rain, bool roof) {
        Fire f = lit_fire(grams);
        bool drowned = false;
        for (int i = 0; i < kGameHour / 2; ++i) drowned |= burn(f, r, rain, roof).drowned;
        return std::pair{f, drowned};
    };
    const auto [small, gone] = after(500, 94, false);
    CHECK(gone && !small.lit && small.fuel_mg > 0 && small.embers == 0);
    const auto [fed, no] = after(6000, 94, false);
    CHECK(!no && fed.lit && fed.heat > r.cook_heat);
    CHECK(after(700, 94, true).first.lit);
    Fire cold;
    for (int i = 0; i < kGameHour; ++i) burn(cold, r, 94, false);
    CHECK(cold.wet > r.too_wet);
    for (int i = 0; i < 7 * kGameHour; ++i) burn(cold, r, 0, false);
    CHECK(cold.wet == 0);
}

FT_TEST(field_cooking_waits_while_the_fire_is_too_cool) {
    const FireRules r;
    Fire f = lit_fire(3000, 0);
    f.cooking[1].recipe = 21;
    for (int i = 0; i < r.cook_heat - 1; ++i) burn(f, r, 0, false);
    CHECK(f.cooking[1].done == 0);
    int done = -1;
    for (int i = 0; i < 2000 && done < 0; ++i)
        if (burn(f, r, 0, false).cooked == 2) done = i;
    CHECK(done == find_recipe(21)->ticks - 1 && cooked(f.cooking[1]));
    const CookPlace ready = f.cooking[1];
    for (int i = 0; i < 100; ++i) CHECK(burn(f, r, 0, false).cooked == 0);
    CHECK(f.cooking[1] == ready);
    CHECK(warmth_at(f, r, 1) > 100 && warmth_at(f, r, 6) == 0);
}

FT_TEST(field_fire_sites_are_dry_level_and_clear) {
    TestWorld w;
    const FireRules r;
    w.tree(1, 3, 0);
    w.rocks.push_back({2, {0, .2, 5}, .6});
    CHECK(check_fire_site(w, r, {0, 0, 0}, {}) == FireSite::Ok);
    CHECK(check_fire_site(w, r, {2.2, 0, 0}, {}) == FireSite::TreeTooClose);
    CHECK(check_fire_site(w, r, {0, 0, 4.5}, {}) == FireSite::RockInTheWay);
    CHECK(check_fire_site(w, r, {-1, 0, 0}, {lit_fire(1)}) == FireSite::FireTooClose);
    w.cover = [](double, double) { return Habitat{0, 0, 0, .3}; };
    CHECK(check_fire_site(w, r, {}, {}) == FireSite::Wet);
    TestWorld hill;
    hill.height = [](double x, double) { return x * .4; };
    CHECK(check_fire_site(hill, r, {}, {}) == FireSite::Steep);
}
