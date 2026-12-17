// The field authority on gathering, crafting, fires, meals, rest and warmth, and its books and replay.
#include <chrono>
#include <set>

#include "FieldCamp.hpp"
#include "forge/gameplay/Snowpack.hpp"
#include "forge/geo/Hash.hpp"

using namespace fieldfx;

namespace {
const Target* find(const std::vector<Target>& v, TargetKind k) {
    for (const Target& t : v)
        if (t.kind == k) return &t;
    return nullptr;
}
}  // namespace

FT_TEST(field_snow_depth_tracks_raking_and_melt) {
    Snowpack deep(1), boot(1), clear(1), ridge(1), bare(0);
    boot.mark(0,0,false);
    clear.mark(0,0,true);
    ridge.mark(.8,0,true);
    bare.mark(.8,0,true);
    CHECK(deep.depth()==.24 && boot.depth()>0 && boot.depth()<deep.depth());
    CHECK(ridge.depth()>deep.depth() && clear.depth()==0 && bare.depth()==0);
    CHECK(clear.pace()==1 && boot.pace()>deep.pace() && deep.pace()>0);
    CHECK(Snowpack(.5).depth()==deep.depth()*.5);
    ridge.mark(0,0,true);
    CHECK(ridge.depth()==0);
}

FT_TEST(field_birch_cuttings_cost_one_stick_and_grow_across_replay) {
    Camp c;
    c.goods={{item::Stick,2}};
    c.start();
    const DVec3 at{1,0,0};
    DENIED(c.at(Do::Plant,at),Deny::NeedsTool);
    DONE(c.act(Do::Collect,0,item::Hoe));
    c.stand({34,0,0});
    DENIED(c.at(Do::Plant,{35,0,0}),Deny::BadSite);
    c.stand({});
    c.store_works=false;
    DENIED(c.at(Do::Plant,at),Deny::NotSaved);
    CHECK(c.have(item::Stick)==2 && c.field->state().planted.empty());
    c.store_works=true;
    DONE(c.at(Do::Plant,at));
    DENIED(c.at(Do::Plant,{1.7,0,0}),Deny::BadSite);
    CHECK(c.have(item::Stick)==1 && c.field->state().planted.size()==1);
    if (c.field->state().planted.empty()) return;
    auto tree=c.field->state().planted.front();
    CHECK(tree.at==spot(at) && tree.growth(tree.planted)==0 && tree.growth(c.field->tick())>0);
    CHECK(tree.growth(tree.planted+Sapling::mature/2)==.5 && tree.growth(tree.planted+Sapling::mature+1)==1);
    c.wait(300);
    CHECK(c.field->save());
    const auto hash=c.field->hash();
    std::string error;
    CHECK_MSG(c.reload(error) && c.field->hash()==hash,error);
    CHECK(c.field->state().planted.size()==1 && c.have(item::Stick)==1);
    DENIED(c.at(Do::Plant,at),Deny::BadSite);
}

FT_TEST(field_first_night_from_empty_hands_without_felling_a_tree) {
    Camp c;
    CHECK(c.field->state().pack.empty());
    const int64_t dawn = c.field->tick();
    CHECK(c.gather(item::Stone, 9) && c.gather(item::Fibre, 9) && c.gather(item::Bark, 2));
    DONE(c.craft(3));     // a sharp flake
    DONE(c.craft(1, 2));  // cord
    DONE(c.craft(4, 2));  // tinder
    CHECK(c.gather(item::Stick, 2));
    DONE(c.craft(6));     // fire drill
    DONE(c.craft(9));     // bark vessel
    CHECK(c.gather(item::Berries, 8) && c.gather(item::Root, 3));
    c.walk_to({32.8, 0, 0}, .1);
    const DVec3 shore{34.2, 0, 0};
    for (int i = 0; i < 3; ++i) DONE(c.at(Do::Drink, shore));
    Order fill;
    fill.what = Do::Fill, fill.at = shore, fill.count = 4;
    DONE(c.act(fill));
    CHECK(c.have(item::RawWater) == 4);
    const DVec3 camp{18, 0, 0};
    c.walk_to(camp, .1);
    CHECK(c.gather(item::Stick, 3));
    c.walk_to(camp, .1);
    const Report ring = c.at(Do::BuildFire, camp + DVec3{1.4, 0, 0});
    CHECK_MSG(ring.phase == Phase::Done && ring.made, said(ring));
    if (!ring.made) return;
    DONE(c.act(Do::Light, ring.made));
    for (int round = 0; round < 5 && c.field->state().fires.at(ring.made).fuel_mg < 9'000'000; ++round) {  // a night's fuel
        CHECK(c.gather(item::Stick, 14));
        c.walk_to(camp, .1);
        DONE(c.act(Do::FeedFire, ring.made, item::Stick, 100));
    }
    for (uint32_t recipe : {20u, 20u, 21u}) {
        Order cook;
        cook.what = Do::Cook, cook.target = ring.made, cook.recipe = recipe;
        DONE(c.act(cook));
    }
    c.wait(1800);
    for (int place = 0; place < 3; ++place) DONE(c.act(Do::TakeFood, ring.made, kEmptyHands, place));
    CHECK(c.have(item::CleanWater) == 2 && c.have(item::RoastRoot) == 1);
    DONE(c.act(Do::Use, 0, item::RoastRoot));
    for (int i = 0; i < 4; ++i) DONE(c.act(Do::Use, 0, item::Berries));
    const double hours_awake = (double)(c.field->tick() - dawn) / kGameHour;
    const Snapshot before = c.field->view().body;
    auto night = [&] {
        const GameClock now = c.field->view().body.clock;
        return now.day == 1 || now.hour < 7;
    };
    while (night()) {  // sleep until it is light, drinking on the way
        const Report r = c.act(Do::Rest, 0, kEmptyHands, 2);
        if (r.phase != Phase::Done) {
            CHECK_MSG(r.text == "You woke up thirsty", said(r));
            if (c.act(Do::Use, 0, item::CleanWater).phase != Phase::Done) break;
        }
    }
    const FieldView v = c.field->view();
    CHECK_MSG(v.body.clock.day >= 2 && v.body.health.value > 60'000 && v.body.hunger.value > 10'000 && v.body.thirst.value > 5'000 && v.warmth > .25,
              "day " << v.body.clock.day << " hour " << v.body.clock.hour << " health " << v.body.health.value << " hunger " << v.body.hunger.value
                     << " thirst " << v.body.thirst.value << " warmth " << v.warmth << "; before sleep hour " << before.clock.hour << " hunger "
                     << before.hunger.value << " thirst " << before.thirst.value);
    CHECK(c.field->state().trees.empty() && c.field->state().wood_in == 0 && c.field->fault().empty());
    ft::measure("field.first_day.game_hours_to_prepare", hours_awake, "h");
    ft::measure("field.first_day.changes", (double)c.saved.size(), "records");

    CHECK(c.field->save());
    const uint64_t h = c.field->hash();
    std::string err;
    CHECK_MSG(c.reload(err) && c.field->hash() == h, err);
}

FT_TEST(field_orders_are_done_once_and_refused_for_a_reason) {
    Camp c;
    const auto near = c.field->nearby(70, 2000);
    const auto fibre = std::find_if(near.begin(), near.end(), [](const Target& t) { return t.item == item::Fibre && t.count > 2 && t.distance > 3; });
    CHECK(fibre != near.end());
    if (fibre == near.end()) return;
    CHECK(fibre->preview.deny == Deny::TooFar && fibre->preview.text == "Too far away");
    DENIED(c.act(Do::Pick, fibre->id), Deny::TooFar);
    c.stand(fibre->at + DVec3{.8, 0, 0});
    c.tick();
    Order o = fibre->order, again = o;
    o.request = c.field->next_request(), again.request = o.request + 1;
    auto r = c.tick({o, again});  // two claims on the same place in the same tick
    CHECK(r.size() == 2 && r[0].phase == Phase::Started && r[1].deny == Deny::Busy);
    r = c.tick({o});
    CHECK(r.size() == 1 && r[0].deny == Deny::Duplicate);
    c.wait(100);
    CHECK(c.have(item::Fibre) == 1 && c.saved.size() == 1);
    CHECK(c.tick({o})[0].deny == Deny::Duplicate && c.have(item::Fibre) == 1);

    // Stopping, and walking away, spend and give nothing. A new number may try again.
    o.request = c.field->next_request();
    c.tick({o});
    Order stop;
    stop.what = Do::Cancel;
    r = c.tick({stop});
    CHECK(r.size() == 1 && r[0].phase == Phase::Cancelled && r[0].request == o.request);
    CHECK(c.tick({stop})[0].deny == Deny::NotNeeded);
    o.request = c.field->next_request();
    c.tick({o});
    const DVec3 here = c.who.feet;
    c.stand(here + DVec3{2, 0, 0});
    r = c.tick();
    CHECK(r.size() == 1 && r[0].phase == Phase::Cancelled && c.have(item::Fibre) == 1);
    c.stand(here);
    DONE(c.act(Do::Pick, fibre->id, kEmptyHands, 100));
    CHECK(c.have(item::Fibre) == fibre->count);
    DENIED(c.act(Do::Pick, fibre->id), Deny::NothingThere);
    DENIED(c.act(Do::Pick, 12345), Deny::NothingThere);

    // After a reload the place is still empty, whichever tiles were loaded, and used numbers stay used.
    std::string err;
    CHECK_MSG(c.reload(err), err);
    c.tick();
    DENIED(c.act(Do::Pick, fibre->id), Deny::NothingThere);
    CHECK(c.tick({o})[0].deny == Deny::Duplicate && c.have(item::Fibre) == fibre->count);
    c.wait((int)c.cfg.rules.forage.of(NodeKind::Fibre).regrow_ticks);
    DONE(c.act(Do::Pick, fibre->id, kEmptyHands, 100));
    CHECK(c.have(item::Fibre) == fibre->count + 1);  // one grew back in that time
}

FT_TEST(field_crafting_needs_its_parts_and_a_refused_save_changes_nothing) {
    Camp c;
    for (const RecipeView& v : c.field->crafting()) CHECK(!v.preview.ok() && !v.preview.text.empty());
    DENIED(c.craft(1), Deny::Missing);
    c.give({{item::Fibre, 3}});
    const auto views = c.field->crafting();
    const Preview& cord = views[0].preview;
    CHECK(cord.ok() && cord.ticks == 240 && (cord.items == std::vector<Stack>{{item::Fibre, -2}, {item::Cord, 4}}));
    CHECK((views[1].preview.missing == std::vector<Stack>{{item::Cord, 40}}) && views[1].preview.text == "Needs Cord x40");
    DENIED(c.craft(1, 2), Deny::Missing);
    c.store_works = false;
    DENIED(c.craft(1), Deny::NotSaved);
    CHECK(c.have(item::Fibre) == 3 && c.have(item::Cord) == 0 && c.saved.empty());
    c.store_works = true;
    DONE(c.craft(1));
    CHECK(c.have(item::Fibre) == 1 && c.have(item::Cord) == 4);
    c.give({{item::Stick, 2}});
    DENIED(c.craft(6), Deny::NeedsTool);
    DENIED(c.craft(99), Deny::BadOrder);
    DENIED(c.craft(20), Deny::BadOrder);  // water is boiled on a fire
    DENIED(c.act(Do::Use, 0, item::Stick), Deny::BadOrder);

    // Piles hold what the pack cannot.
    c.give({{item::Stone, 37}});
    DONE(c.act(Do::Drop, 0, item::Stone, 20));
    CHECK(find(c.field->nearby(3), TargetKind::Pile) && c.field->state().piles.size() == 1);
    c.give({{item::Stone, 15}});
    const uint32_t pile = c.field->state().piles.begin()->first;
    DONE(c.act(Do::Take, pile));  // only what still fits
    CHECK(fits(c.field->state().pack, c.cfg.rules.pack) == Fit::Yes && c.have(item::Stone) > 32 && c.field->state().piles.count(pile));
    DENIED(c.act(Do::Take, pile), Deny::PackFull);
    DENIED(c.act(Do::Take, pile, item::Rope), Deny::NothingThere);
    DONE(c.act(Do::Drop, 0, item::Stone, 5));
    CHECK(c.field->state().piles.size() == 1);  // joined the pile
    CHECK(c.field->fault().empty());
}

FT_TEST(field_admin_supply_is_bounded_transactional_and_replayable) {
    Camp c;
    std::string err;
    c.store_works = false;
    CHECK(!c.field->refill() && c.field->state().pack.empty() && c.saved.empty());
    c.store_works = true;
    DONE(c.act(Do::Collect, 0, item::Hammer));
    const auto before = c.field->view().pack.mass_g;
    // The preset is frozen in journal tag 87 (a Refill with count 0). What came after it (torch, pulley block,
    // fertiliser, dyed cloth) is a second Refill change with count 2, so older journals replay unchanged and every item
    // is still supplied: three saved changes, the hammer, then the two refills.
    CHECK(c.field->refill() && c.saved.size()==3);
    for (const auto& d : items()) CHECK_MSG(c.have(d.id)>0, d.name);
    CHECK(c.have(item::Hammer)==1 && c.field->view().pack.mass_g==before);
    CHECK(c.field->refill() && c.saved.size()==3);
    DONE(c.craft(1));
    CHECK(c.have(item::Fibre)==298 && c.have(item::Cord)==504);
    CHECK(c.field->refill() && c.have(item::Fibre)==300 && c.have(item::Cord)==504);
    CHECK(c.field->view().pack.mass_g==before+4*find_item(item::Cord)->mass_g);
    DONE(c.act(Do::Drop, 0, item::Stone, 80));
    const auto pile = c.field->state().piles.begin()->first;
    DONE(c.act(Do::Take, pile));
    CHECK(c.field->state().piles.contains(pile)); // the non-granted units have normal limits
    CHECK(c.field->refill() && c.have(item::Stone)==200);
    const auto hash=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
    ++c.saved[1].pack.front().count;
    CHECK(!c.reload(err));
}

FT_TEST(field_admin_timber_can_be_lifted_built_and_replayed) {
    Camp c;
    std::string err;
    CHECK(c.field->refill());
    CHECK(!c.field->supply_timber({40,0,0},{1,0,0})); // water
    CHECK(c.field->state().logs.empty());
    CHECK(c.field->supply_timber({0,0,0},{0,0,-1}));
    CHECK(c.field->state().logs.size()==20 && c.wood_balances());
    const auto id=c.field->state().logs.begin()->first;
    c.walk_to(c.middle(id)+DVec3{.8,0,0},.2);
    DONE(c.act(Do::Shoulder,id));
    c.walk_to({7,0,6},.2);
    Order post{Do::Place};
    post.target=id;
    post.at={6,0,6};
    post.dir={0,1,0};
    post.force=true;
    DONE(c.act(post));
    CHECK(c.wood_balances() && c.field->state().members.contains(id));
    CHECK_MSG(c.field->save() && c.reload(err),err);
    CHECK(c.field->state().members.contains(id) && c.field->state().logs.size()==19 && c.wood_balances());
}

FT_TEST(field_tools_are_issued_once_and_all_reach_the_belt) {
    Camp c;
    for (ItemId t = item::Axe; t <= item::Chisel; ++t) DONE(c.act(Do::Collect, 0, t));
    DENIED(c.act(Do::Collect, 0, item::Saw), Deny::NothingThere);
    DENIED(c.act(Do::Collect, 0, item::Rope), Deny::BadOrder);
    Belt belt;
    belt.refresh(c.field->state().pack);
    CHECK(std::count_if(belt.slots().begin(), belt.slots().end(), [](ItemId i) { return i != kEmptyHands; }) == 8);
    std::string err;
    CHECK_MSG(c.reload(err), err);
    DENIED(c.act(Do::Collect, 0, item::Saw), Deny::NothingThere);
}

FT_TEST(field_feed_after_burning_more_than_the_top_up_replays) {
    Camp c;
    c.goods = {{item::Stone, 8}, {item::Stick, 3}, {item::FireDrill, 1}, {item::Tinder, 2}};
    c.start();
    c.field->set_sky(Weather{});
    const Report ring = c.at(Do::BuildFire, {1, 0, 0});
    DONE(ring);
    if (!ring.made) return;
    DONE(c.act(Do::Light, ring.made));
    const auto before = c.field->state().fires.at(ring.made).fuel_mg;
    c.wait(1400);
    DONE(c.act(Do::FeedFire, ring.made, item::Tinder, 1));
    CHECK(c.field->state().fires.at(ring.made).fuel_mg < before && !c.have(item::Tinder));
    CHECK(c.field->save());
    const auto hash = c.field->hash();
    std::string err;
    CHECK_MSG(c.reload(err) && c.field->hash() == hash, err);
}

FT_TEST(field_fire_is_laid_lit_fed_and_relit_from_embers) {
    Camp c;
    const Weather dry{}, pouring{Sky::Rain, 99, 100, 100};
    c.field->set_sky(dry);
    DENIED(c.at(Do::BuildFire, {1, 0, 0}), Deny::Missing);
    c.give({{item::Stone, 8}, {item::Stick, 20}, {item::Tinder, 2}});
    DENIED(c.at(Do::BuildFire, {9, 0, 0}), Deny::TooFar);
    const Report ring = c.at(Do::BuildFire, {1, 0, 0});
    DONE(ring);
    if (!ring.made) return;
    auto fire = [&]() -> const Fire& { return c.field->state().fires.at(ring.made); };
    CHECK(c.have(item::Stone) == 0 && c.have(item::Stick) == 17);
    DENIED(c.act(Do::Light, ring.made), Deny::NeedsTool);
    c.give({{item::FireDrill, 1}, {item::Vessel, 1}, {item::RawWater, 2}});
    Order cook;
    cook.what = Do::Cook, cook.target = ring.made, cook.recipe = 20;
    DENIED(c.act(cook), Deny::NotLit);
    c.field->set_sky(pouring);
    c.wait(5000);
    DENIED(c.act(Do::Light, ring.made), Deny::TooWet);
    c.field->set_sky(dry);
    c.wait(30'000);
    DONE(c.act(Do::Light, ring.made));
    CHECK(c.have(item::Tinder) == 1 && fire().lit);
    DENIED(c.act(Do::Light, ring.made), Deny::NotNeeded);
    DENIED(c.act(Do::Dismantle, ring.made), Deny::StillBurning);
    DENIED(c.act(Do::FeedFire, ring.made, item::Stone), Deny::BadOrder);
    DONE(c.act(Do::FeedFire, ring.made, item::Stick, 4));
    DONE(c.act(cook));
    CHECK(fire().cooking[0].recipe == 20 && c.have(item::RawWater) == 1);
    DONE(c.act(Do::TakeFood, ring.made, kEmptyHands, 0));
    CHECK(c.have(item::RawWater) == 2 && c.have(item::CleanWater) == 0);  // taken off too early
    while (fire().lit) c.tick();
    CHECK(std::any_of(c.log.begin(), c.log.end(), [](const Report& r) { return r.phase == Phase::Note && r.text == "The fire has burned down to embers"; }));
    DONE(c.act(Do::FeedFire, ring.made, item::Stick, 2));
    CHECK(fire().lit && c.have(item::Tinder) == 1);  // no drill, no tinder
    c.wait(60'000);
    DONE(c.act(Do::Dismantle, ring.made));
    CHECK(c.have(item::Stone) == 8 && c.field->state().fires.empty() && c.field->fault().empty());
}

FT_TEST(field_rest_low_reserves_wake_once_and_refuse_repeat) {
    Camp c;
    c.cfg.rules.cold.on=false;
    c.cfg.survival.rates[1]={-78000,-84000,0};
    c.start();
    c.wait(kGameHour);
    c.field->injure(70000);
    auto start=c.field->view().body;
    CHECK(start.health.value==30000 && start.hunger.value==22000 && start.thirst.value==16000);
    Order sleep{Do::Rest};
    sleep.count=11;
    sleep.request=c.field->next_request();
    c.tick({sleep});
    std::vector<Report> reports;
    auto skipped=c.field->fast_forward(c.who,11*kGameHour,reports);
    CHECK(skipped==kGameHour*8/5 && !reports.empty() && reports.back().text=="You woke up thirsty");
    CHECK(c.field->view().body.health.value==30000);
    DENIED(c.act(Do::Rest),Deny::Blocked);
    CHECK(c.field->fast_forward(c.who,3600,reports)==0);
    c.cfg.survival.rates[1]={-90000,0,0};
    c.start();
    c.wait(kGameHour);
    DENIED(c.act(Do::Rest),Deny::Blocked);
}

FT_TEST(field_rest_stops_when_the_body_needs_something) {
    Camp c;
    DENIED(c.act(Do::Rest, 0, kEmptyHands, 99), Deny::BadOrder);
    Order o;
    o.what = Do::Rest, o.count = 3, o.request = c.field->next_request();
    c.tick({o});
    std::vector<Report> r;
    const int64_t passed = c.field->fast_forward(c.who, 1'000'000, r);
    CHECK(std::abs(passed - 3 * kGameHour) < 3 && !r.empty() && r.back().phase == Phase::Done);
    CHECK(c.field->view().body.clock.hour == 11);

    Camp cold;  // a winter night in the open
    cold.cfg.climate.month_mean.fill(-60);
    cold.start();
    int rests = 0;
    Report last;
    do last = cold.act(Do::Rest, 0, kEmptyHands, 8);
    while (last.phase == Phase::Done && ++rests < 10);
    CHECK_MSG(last.phase == Phase::Cancelled && last.text == "You woke up cold", said(last));
    CHECK(cold.field->view().warmth < .26 && cold.field->view().felt < -20);
    DENIED(cold.act(Do::Rest),Deny::Blocked);
    cold.wait(60'000);
    CHECK(cold.field->view().warmth == 0 && cold.field->view().body.health.value < 100'000);

    FieldRules mild;
    mild.cold.on = false;
    Camp off(mild);
    off.cfg.climate.month_mean.fill(-60);
    off.start();
    off.wait(8000);
    CHECK(off.field->view().warmth == 1);
}

// The live game lets the player choose the hour and the sky. The simulation has to live in the same ones.
FT_TEST(field_chosen_hour_and_sky_are_the_ones_that_count) {
    Camp c;
    c.wait(10);
    const int64_t tick = c.field->tick();
    const auto before = c.field->state().body.level;
    CHECK(c.field->set_hour(22.5) && c.field->view().body.clock.hour == 22 && c.field->view().body.clock.minute == 30);
    const int64_t day = c.field->view().body.clock.day;
    CHECK(c.field->set_hour(21) && c.field->view().body.clock.hour == 21 && c.field->view().body.clock.day == day + 1);  // forward only
    CHECK(c.field->set_hour(21) && c.field->view().body.clock.day == day + 1 && !c.field->set_hour(NAN));
    CHECK(c.field->tick() == tick && c.field->state().body.level == before && c.field->unsaved());
    c.tick();
    const int32_t mild = c.field->view().felt;
    c.field->set_sky(Weather{Sky::Rain, 97, 72, -100});  // a snow preview
    c.tick();
    CHECK(c.field->view().rain_pct == 72 && c.field->view().body.weather.temperature == -100 && c.field->view().felt < mild - 50);
    c.field->set_sky({});
    c.tick();
    CHECK(c.field->view().felt == mild);
    std::string err;
    CHECK(c.field->save());
    const uint64_t h = c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash() == h && c.field->view().body.clock.hour == 21, err);
}

FT_TEST(field_meals_are_spent_once_and_a_half_eaten_one_is_not) {
    Camp c;
    c.stand({33, 0, 0});
    c.wait(600);
    DENIED(c.at(Do::Drink, {33.5, 0, 0}), Deny::NothingThere);
    const auto v = c.field->nearby(4);
    const Target* water = find(v, TargetKind::Water);
    CHECK(water && water->preview.ok());
    const FieldView dry = c.field->view();
    DONE(c.at(Do::Drink, {34.3, 0, 0}));
    CHECK(c.field->view().body.thirst.value > dry.body.thirst.value && c.field->view().body.health.value < dry.body.health.value);  // untreated
    Order fill;
    fill.what = Do::Fill, fill.at = {34.3, 0, 0}, fill.count = 9;
    DENIED(c.act(fill), Deny::NoVessel);
    c.give({{item::Vessel, 1}, {item::Berries, 3}});
    DONE(c.act(fill));
    CHECK(c.have(item::RawWater) == 4);
    DENIED(c.act(fill), Deny::NotNeeded);
    DENIED(c.act(Do::Drop, 0, item::Vessel), Deny::NoVessel);  // there is water in it
    c.wait(3000);
    c.store_works = false;
    const int32_t hunger = c.field->view().body.hunger.value;
    DENIED(c.act(Do::Use, 0, item::Berries), Deny::NotSaved);
    CHECK(c.have(item::Berries) == 3 && c.field->view().body.hunger.value <= hunger);
    c.store_works = true;

    Camp d;  // saved in the middle of a mouthful, then closed
    d.give({{item::Berries, 3}});
    d.wait(2000);
    Order eat;
    eat.what = Do::Use, eat.item = item::Berries, eat.request = 1;
    d.tick({eat});
    CHECK(d.field->save() && d.field->state().body.active_request == 1);
    std::string err;
    CHECK_MSG(d.reload(err), err);
    d.give({{item::Berries, 3}});
    d.wait(300);
    CHECK(d.have(item::Berries) == 3 && d.field->next_request() == 2);
    DONE(d.act(Do::Use, 0, item::Berries));
    CHECK(d.have(item::Berries) == 2 && d.field->fault().empty());
}

FT_TEST(field_collapse_refuses_orders_until_the_owner_decides) {
    Camp c;
    c.cfg.survival.parched = -9'000'000;
    c.cfg.survival.rates[(int)Exertion::Still] = {-9'000'000, -9'000'000, 0};
    c.start();
    c.wait(400);
    CHECK(c.field->view().body.collapsed);
    DENIED(c.act(Do::Rest), Deny::Collapsed);
    DONE(c.act(Do::ComeRound));
    CHECK(c.field->view().body.health.value > 0);
    DENIED(c.act(Do::ComeRound), Deny::NotNeeded);
}

// ---- books and replay ----

FT_TEST(field_random_orders_keep_the_books_and_replay_exactly) {
    std::set<Do> kinds;
    for (uint64_t seed = 1; seed <= 6; ++seed) {
        FieldRules rules;
        for (NodeRule& n : rules.forage.kind) n.pick_ticks = 2, n.regrow_ticks /= 50;
        rules.fire.build_ticks = rules.fire.light_ticks = 5;
        Camp c(rules);
        if (seed % 2 == 0) c.world.height = [](double x, double z) { return 2.5 * std::sin(x / 8) * std::cos(z / 10); };  // logs roll here
        c.world.tree(900, 4, 3, .3);
        c.goods = {{item::FireDrill, 1}, {item::Vessel, 2}, {item::Cord, 40}, {item::Rope, 1}, {item::Tinder, 8}, {item::RawWater, 4}};
        c.start();
        c.tools();
        uint64_t n = mix64(seed);
        auto roll = [&](uint32_t k) { return (uint32_t)((n = mix64(n + 0x9e3779b97f4a7c15ull)) >> 33) % k; };
        uint64_t tree = 1;
        bool books = true;
        for (int i = 0; i < 2500; ++i) {
            const auto near = c.field->nearby(40, 60);
            const FieldState& s = c.field->state();
            Order o;
            if (roll(100) < 4) c.adopt(c.stem(tree++, c.who.feet + DVec3{0, 0, 1}, 150 + (int32_t)roll(250)));
            std::vector<const Target*> work;  // anything but another berry bush
            for (const Target& t : near)
                if (t.kind != TargetKind::Place) work.push_back(&t);
            const Load load = load_of(s.pack, rules.pack);
            if (load.bulk_cm3 > 45'000 || load.mass_g > 24'000) {
                auto heap = std::next(s.pack.begin(), roll((uint32_t)s.pack.size()));
                o.what = Do::Drop, o.item = heap->first, o.count = (int32_t)heap->second;
            } else if (!near.empty() && roll(3)) {
                const Target& t = !work.empty() && roll(2) ? *work[roll((uint32_t)work.size())] : near[roll((uint32_t)near.size())];
                c.stand(t.at + DVec3{.4 * roll(3), 0, .5});
                o = t.order;
                if (t.kind == TargetKind::Log && roll(2)) {
                    const Do any[] = {Do::Limb, Do::Saw, Do::Split, Do::Mill, Do::PackLog, Do::Shoulder, Do::Pull, Do::Tie, Do::Place, Do::Halve, Do::Drag};
                    o.what = any[roll(11)];
                    o.mm[0] = 200 + (int32_t)roll(3000), o.mm[1] = 100, o.mm[2] = 50;
                    o.at = c.who.feet + DVec3{1, (double)roll(3), 0}, o.dir = {(double)roll(2), (double)roll(2), 1};
                }
                if (o.what != Do::TakeFood) o.count = 1 + (int32_t)roll(6);
                o.force = roll(2) != 0;
            } else {
                const Do any[] = {Do::Craft, Do::Craft, Do::Use, Do::Drop, Do::BuildFire, Do::PutDown, Do::Place, Do::Cook, Do::TakeFood, Do::Dismantle, Do::Untie, Do::Cancel, Do::Take, Do::FeedFire, Do::Light, Do::Rest};
                o.what = any[roll(16)];
                o.recipe = recipes()[roll((uint32_t)recipes().size())].id, o.count = 1 + (int32_t)roll(4);
                o.item = s.pack.empty() || !roll(4) ? items()[roll((uint32_t)items().size())].id : std::next(s.pack.begin(), roll((uint32_t)s.pack.size()))->first;
                o.at = c.who.feet + DVec3{1, 0, .3 * roll(4)}, o.dir = {1, (double)roll(2), 0};
                o.target = 1 + roll(s.next_id + 1);
                if (!s.fires.empty() && o.what >= Do::BuildFire && o.what <= Do::Dismantle && roll(4)) {
                    const Fire& f = std::next(s.fires.begin(), roll((uint32_t)s.fires.size()))->second;
                    o.target = f.id;
                    c.stand(metres(f.at) + DVec3{1, 0, 0});
                }
                for (const auto& [id, l] : s.logs)
                    if (l.where == Where::Shoulder && roll(2)) o.target = id;
            }
            if (c.field->view().body.collapsed) o = {}, o.what = Do::ComeRound;
            o.request = c.field->next_request();
            c.store_works = roll(20) != 0;
            c.tick({o});
            if (roll(6)) for (int w = 0; w < 9000 && c.field->view().job.request; ++w) c.tick();
            else c.wait((int)roll(900));
            for (int more = 0; more < 12 && !c.log.empty() && c.log.back().phase == Phase::Struck && roll(7); ++more) {  // most cuts are finished
                o.request = c.field->next_request();
                c.tick({o});
                for (int w = 0; w < 600 && c.field->view().job.request; ++w) c.tick();
            }
            c.store_works = true;
            books &= c.wood_balances() && fits(c.field->state().pack, c.cfg.rules.pack, timber_load(c.field->state(), c.cfg.rules)) == Fit::Yes;
            CHECK_MSG(c.field->fault().empty(), do_name(o.what) << " " << c.field->fault());
            if (!c.field->fault().empty()) return;
        }
        const auto done = std::count_if(c.log.begin(), c.log.end(), [](const Report& r) { return r.phase == Phase::Done; });
        for (const Change& x : c.saved) kinds.insert(x.what);
        CHECK_MSG(books && done > 150, "seed " << seed << ": " << done << " done");
        CHECK(c.field->save());
        const uint64_t h = c.field->hash();
        std::string err;
        CHECK_MSG(c.reload(err) && c.field->hash() == h, "seed " << seed << ": " << err);
        ft::measure("field.random.changes", (double)c.saved.size(), "records");
    }
    std::string list;
    for (Do k : kinds) list += std::string(" ") + std::to_string((int)k);
    CHECK_MSG(kinds.size() >= 24, "kinds of change seen:" << list);
    ft::measure("field.random.kinds", (double)kinds.size(), "kinds");
}

FT_TEST(field_step_is_cheap_enough_for_sixty_a_second) {
    using Clock = std::chrono::steady_clock;
    auto us = [](Clock::time_point from, double n) { return std::chrono::duration<double, std::micro>(Clock::now() - from).count() / n; };
    Camp c;
    c.world.height = [](double x, double z) { return 1.5 * std::sin(x / 9) * std::cos(z / 11); };
    for (int i = 0; i < 80; ++i) c.world.tree(2000 + i, -40 + 7.3 * (i % 11), 8 + 4.1 * (i / 11));
    c.goods = {{item::Stone, 8}, {item::Stick, 20}, {item::Tinder, 1}, {item::FireDrill, 1}, {item::Rope, 1}};
    c.start();
    const Report ring = c.at(Do::BuildFire, {1, 0, 0});
    DONE(ring);
    DONE(c.act(Do::Light, ring.made));
    auto t = Clock::now();
    c.wait(20'000);
    ft::measure("field.step.idle_with_a_fire", us(t, 20'000), "us");
    t = Clock::now();
    for (int i = 0; i < 200; ++i) c.field->nearby(4);
    ft::measure("field.nearby.4m", us(t, 200), "us");
    t = Clock::now();
    for (int i = 0; i < 1000; ++i) c.field->view();
    ft::measure("field.view", us(t, 1000), "us");
    StemFact s = c.stem(1, {0, 0, 3}, 160, 9000);
    s.branches_cm3 = 0;
    const Report log = c.adopt(s);
    c.stand({0, 0, 4});
    Order tie;
    tie.what = Do::Tie, tie.target = log.made;
    DONE(c.act(tie));
    t = Clock::now();
    int ticks = 0;
    for (; ticks < 1200 && c.field->view().rope.tied; ++ticks) {
        c.stand(c.who.feet + DVec3{-1.4 / 60 * c.field->view().pace, 0, 0});
        c.who.exertion = Exertion::Walk;
        c.tick();
    }
    const double drag = us(t, ticks);
    ft::measure("field.step.dragging_a_log", drag, "us");
    CHECK_MSG(ticks == 1200 && drag < 4000, drag);  // a quarter of a frame would already be far too much
}

FT_TEST(field_forged_and_damaged_changes_are_refused) {
    Camp c;
    CHECK(c.gather(item::Stone, 9) && c.gather(item::Fibre, 4));
    DONE(c.craft(1));
    DONE(c.act(Do::Drop, 0, item::Fibre, 1));
    CHECK(c.gather(item::Stick, 3));
    DONE(c.at(Do::BuildFire, c.who.feet + DVec3{1, 0, 0}));
    c.tools();
    DONE(c.adopt(c.stem(9, c.who.feet)));
    c.wait(2);
    DONE(c.act(Do::Limb, c.field->state().logs.begin()->first));
    c.wait(200);
    DONE(c.cut(c.field->state().logs.begin()->first, 600));
    std::string err;
    CHECK_MSG(c.reload(err), err);

    const std::vector<std::function<void(Change&)>> forges{
        [](Change& x) { x.pack.push_back({item::Stone, 1}); },
        [](Change& x) { x.pack.push_back({item::Axe, 1}); },
        [](Change& x) { x.request = x.request ? 0 : 5000; },
        [](Change& x) { x.tick -= 100'000'000; },
        [](Change& x) { x.body.tick += 1; },
        [](Change& x) { x.wood_waste += 1; },
        [](Change& x) { x.wood_in += 1000; },
        [](Change& x) { if (x.fires.empty()) x.fires.push_back({}); else x.fires[0].fuel_mg += 1'000'000; },
        [](Change& x) { if (x.logs.empty()) x.logs.push_back({}); else x.logs[0].timber.length_mm += 1; },
        [](Change& x) { x.logs.push_back(x.logs.empty() ? Log{} : x.logs[0]); },
        [](Change& x) { if (x.piles.empty()) x.piles.push_back({900, {}, {{item::Stone, 1}}}); else x.piles[0].stock[item::Rope] += 1; },
        [](Change& x) { x.members.push_back({}); },
        [](Change& x) { x.what = x.what == Do::Save ? Do::Pick : Do::Save; },
        [](Change& x) { x.what = (Do)99; },
        [](Change& x) { x.warmth = kFullWarmth + 1; },
    };
    Camp d;
    int tried = 0;
    for (const Change& good : c.saved) {
        const uint64_t h = d.field->hash();
        for (size_t f = 0; f < forges.size(); ++f) {
            Change bad = good;
            forges[f](bad);
            ++tried;
            CHECK_MSG(!d.field->replay(bad, err) && d.field->hash() == h, "forge " << f << " on " << do_name(good.what));
        }
        CHECK_MSG(d.field->replay(good, err), err);
        if (good.request) CHECK(!d.field->replay(good, err));  // the same change twice
    }
    CHECK(tried > 150 && d.field->hash() == c.field->hash());

    uint64_t n = 7;
    for (const Change& good : c.saved) {
        const auto bytes = encode_change(good, c.cfg.landing);
        Change back;
        for (size_t cut : {(size_t)0, (size_t)1, bytes.size() / 2, bytes.size() - 1}) CHECK(!decode_change(bytes.data(), cut, c.cfg.landing, back));
        auto longer = bytes;
        longer.push_back(0);
        CHECK(!decode_change(longer.data(), longer.size(), c.cfg.landing, back));
        for (int i = 0; i < 60; ++i) {  // flipped bits are refused, or decode to a record of the same size
            auto b = bytes;
            n = mix64(n);
            b[n % b.size()] ^= (uint8_t)(1u << ((n >> 40) % 8));
            if (decode_change(b.data(), b.size(), c.cfg.landing, back)) CHECK(encode_change(back, c.cfg.landing).size() == b.size());
        }
    }
}
