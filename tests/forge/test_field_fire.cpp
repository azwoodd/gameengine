// Fire on things (Aaron, 16 December: "if we set a tree on fire could it spread n so on, can it burn down
// constructions we make"). A lit torch sets a log, a tree or the ground going; fire spreads to what is near and
// dry, hard rain puts it out, it burns away what it was on, it burns whoever stands in it, and all of it replays.
#include <algorithm>
#include <cmath>

#include "FieldCamp.hpp"
#include "forge/gameplay/CoastalWater.hpp"

using namespace fieldfx;

namespace {

uint32_t lay_log(Camp& c, uint64_t tree, const DVec3& butt, const DVec3& dir = {1, 0, 0}, int32_t dbh = 200, int32_t height = 6000) {
    StemFact s = c.stem(tree, {0, 0, 0}, dbh, height);
    const double len = s.timber.length_mm * .001;
    s.branches_cm3 = 0;
    s.butt = {butt.x, c.world.ground(butt.x, butt.z) + s.timber.a_mm * .0005, butt.z};
    const DVec3 tip = butt + normalize(dir) * len;
    s.tip = {tip.x, c.world.ground(tip.x, tip.z) + s.timber.b_mm * .0005, tip.z};
    const Report r = c.adopt(s);
    CHECK_MSG(r.phase == Phase::Done, said(r));
    c.tick();
    return r.made;
}
bool noted(const Camp& c, const char* what) {
    return std::any_of(c.log.begin(), c.log.end(), [&](const Report& r) { return r.text.find(what) != std::string::npos; });
}
const Blaze* on_fire(const Camp& c, BurnOn on, uint64_t what) {
    for (const auto& [id, b] : c.field->state().blazes)
        if (b.on == on && b.what == what) return &b;
    return nullptr;
}

}  // namespace

FT_TEST(field_torch_sets_a_log_alight_it_spreads_burns_away_and_replays) {
    Camp c;
    c.goods = {{item::Torch, 1}};
    c.start();
    c.field->set_sky(Weather{});
    const uint32_t a = lay_log(c, 3001, {0, 0, 0});
    const uint32_t b = lay_log(c, 3002, {0, 0, .9});   // alongside, close enough to catch
    const uint32_t far = lay_log(c, 3003, {0, 0, 9});  // too far to catch
    c.stand({2, 0, -1});  // beside the middle of the 6 m log
    c.tick();
    const DVec3 mid = c.middle(a);
    CHECK(!c.field->ignite_problem(BurnOn::Log, 999999, mid).empty());  // no such log
    c.stand({-9, 0, 0});
    c.tick();
    CHECK(c.field->ignite_problem(BurnOn::Log, a, mid) == "Out of reach");
    c.stand({2, 0, -1});  // beside the middle of the 6 m log
    c.tick();
    CHECK_MSG(c.field->ignite_problem(BurnOn::Log, a, mid).empty(), c.field->ignite_problem(BurnOn::Log, a, mid));
    const uint32_t fire = c.field->ignite(BurnOn::Log, a, mid);
    CHECK_MSG(fire && on_fire(c, BurnOn::Log, a), c.field->fault());
    if (!fire) return;
    CHECK(c.have(item::Torch) == 1);                                // the torch is not used up
    CHECK(c.field->ignite_problem(BurnOn::Log, a, mid) == "It is burning already");
    CHECK(c.field->blaze_heat(*on_fire(c, BurnOn::Log, a)) < .1);  // just caught
    c.wait(60 * 20);
    CHECK(on_fire(c, BurnOn::Log, a) && c.field->blaze_heat(*on_fire(c, BurnOn::Log, a)) > .9);
    std::string err;
    const auto hash = c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash() == hash, err);  // a fire half way through comes back the same
    c.wait(60 * 40);
    CHECK_MSG(on_fire(c, BurnOn::Log, b), "the log alongside did not catch");
    CHECK(!on_fire(c, BurnOn::Log, far));
    if (!on_fire(c, BurnOn::Log, a)) return;
    const int32_t life = on_fire(c, BurnOn::Log, a)->life;
    c.wait(life);
    CHECK(!c.field->state().logs.contains(a) && !on_fire(c, BurnOn::Log, a));
    CHECK(noted(c, "A log burned away"));
    CHECK(c.field->state().logs.contains(far));
    CHECK_MSG(c.reload(err), err);
    CHECK(!c.field->state().logs.contains(a));
}

FT_TEST(field_a_burning_tree_spreads_to_crowns_that_touch_and_stands_on_charred) {
    Camp c;
    c.goods = {{item::Torch, 1}};
    c.start();
    c.field->set_sky(Weather{});
    c.world.tree(701, 3, 0, .3, 16);
    for (int k = 0; k < 6; ++k)  // a ring of six, 3 m off: crowns of 3.5 m, deep in each other
        c.world.tree(710 + k, 3 + 3 * std::cos(k * 1.0472), 3 * std::sin(k * 1.0472), .3, 16);
    c.world.tree(703, 40, 0, .3, 16);    // far away
    c.stand({1.6, 0, 1.4});
    c.tick();
    const uint32_t fire = c.field->ignite(BurnOn::Tree, 701, {2.8, 1.2, 0});
    CHECK_MSG(fire, c.field->ignite_problem(BurnOn::Tree, 701, {2.8, 1.2, 0}) << " " << c.field->fault());
    if (!fire) return;
    c.wait(60 * 160);  // the whole of its burning
    int ring = 0;
    for (int k = 0; k < 6; ++k) ring += on_fire(c, BurnOn::Tree, 710 + k) || c.field->state().charred.contains(710 + k);
    CHECK_MSG(ring >= 1, ring << " of the six round it caught");
    CHECK(!on_fire(c, BurnOn::Tree, 703) && !c.field->state().charred.contains(703));
    c.wait(60 * 600);
    CHECK(c.field->state().charred.contains(701) && c.field->state().blazes.empty());
    CHECK(noted(c, "A tree burned out"));
    CHECK(c.field->ignite_problem(BurnOn::Tree, 701, {2.8, 1.2, 0}) == "It has burned already");
    std::string err;
    const auto hash = c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash() == hash, err);
}

// A closed canopy of 100 trees whose crowns just touch, one set alight in the middle on a dry day: the fire may
// take a few round it, but ten minutes on most of the wood still stands green.
FT_TEST(field_one_burning_tree_does_not_take_the_whole_wood) {
    Camp c;
    c.goods = {{item::Torch, 1}};
    c.start();
    c.field->set_sky(Weather{});
    for (int i = 0; i < 10; ++i)
        for (int j = 0; j < 10; ++j) c.world.tree(2000 + i * 10 + j, 5 + 7 * i, -31.5 + 7 * j, .3, 16);
    const uint64_t middle = 2000 + 5 * 10 + 5;
    c.stand({5 + 7 * 5 - 1.2, 0, -31.5 + 7 * 5 + .9});
    c.tick();
    CHECK(c.field->ignite(BurnOn::Tree, middle, {5 + 7 * 5 - .2, 1.2, -31.5 + 7 * 5}));
    c.stand({-30, 0, 0});
    int burned = 0;
    for (int minute = 0; minute < 10; ++minute) c.wait(60 * 60);
    for (int k = 0; k < 100; ++k) burned += on_fire(c, BurnOn::Tree, 2000 + k) || c.field->state().charred.contains(2000 + k);
    ft::measure("field.fire.wood_burned_of_100_in_10_min", burned, "trees");
    // The same rules run 400 times (scratch firesim.py, 16 December): median 4 trees, 90th percentile 16, most 36.
    CHECK_MSG(burned >= 1 && burned <= 40, burned);
}

FT_TEST(field_rain_puts_fire_out_and_wet_wood_will_not_catch) {
    Camp c;
    c.goods = {{item::Torch, 1}};
    c.start();
    c.field->set_sky(Weather{});
    const uint32_t a = lay_log(c, 3101, {0, 0, 0});
    c.stand({2, 0, -1});  // beside the middle of the 6 m log
    c.tick();
    CHECK(c.field->ignite(BurnOn::Log, a, c.middle(a)));
    c.wait(60 * 5);
    c.field->set_sky(Weather{Sky::Rain, 99, 100, 100});
    c.wait(60 * 20);
    CHECK(!on_fire(c, BurnOn::Log, a) && c.field->state().logs.contains(a));
    CHECK(noted(c, "The rain put a fire out"));
    CHECK(c.field->ignite_problem(BurnOn::Log, a, c.middle(a)) == "Too wet to catch");
}

FT_TEST(field_bucket_fill_pour_flood_and_replay) {
    Camp c;
    c.goods={{item::Torch,1},{item::Knife,1},{item::Bark,16},{item::Cord,8},{item::Stick,3}};
    c.start();
    c.field->set_sky(Weather{});
    DONE(c.craft(29));
    DONE(c.craft(30));  // the large bucket
    CHECK(c.field->state().buckets.size()==2);
    if (c.field->state().buckets.size()!=2) return;
    const auto a=c.field->state().buckets.begin()->first,b=c.field->state().buckets.rbegin()->first;
    DONE(c.act(Do::LiftBucket,a));
    DENIED(c.act(Do::LiftBucket,b),Deny::HandsFull);
    c.stand({33,0,0});
    c.tick();
    Order fill{Do::DipBucket};
    fill.at={34.2,0,0};
    fill.target=a;
    for(int i=0;i<kBucketUnits;++i) DONE(c.act(fill));  // a medium bucket holds 12 L
    DENIED(c.act(fill),Deny::NotNeeded);
    CHECK(!c.field->ignite(BurnOn::Ground,0,fill.at));
    c.stand({0,0,0});
    c.tick();
    Order pour{Do::PourBucket};
    pour.target=a;
    DONE(c.act(pour));
    pour.other=c.field->ignite(BurnOn::Ground,0,{1.5,0,0});
    CHECK(pour.other);
    c.stand({9,0,0});
    c.tick();
    DENIED(c.act(pour),Deny::TooFar);
    c.stand({0,0,0});
    c.tick();
    DONE(c.act(pour));
    Order put{Do::SetBucket};
    put.target=a;
    put.at={1,0,0};
    DONE(c.act(put));
    std::string err;
    const auto hash=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
    const auto& buckets=c.field->state().buckets;
    CHECK(buckets.at(a).units==kBucketUnits-5 && buckets.at(a).at.x==1000 && !buckets.at(a).held);
    CHECK(!c.field->state().large_buckets.contains(a) && c.field->state().large_buckets.contains(b));
    // The large one takes 20 L, and keeps its size through the reload.
    DONE(c.act(Do::LiftBucket,b));
    c.stand({33,0,0});
    c.tick();
    fill.target=b;
    for(int i=0;i<kLargeBucketUnits;++i) DONE(c.act(fill));
    DENIED(c.act(fill),Deny::NotNeeded);
    put.target=b;
    put.at={33.5,0,1};
    DONE(c.act(put));
    c.stand({0,0,0});
    c.tick();
    const auto full=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==full,err);
    CHECK(c.field->state().buckets.at(b).units==kLargeBucketUnits && c.field->state().large_buckets.contains(b));
    CHECK(c.field->state().blazes.empty() && !c.have(item::RawWater));
    c.field->set_sky(Weather{});
    c.tick();
    CHECK(c.field->ignite(BurnOn::Ground,0,{1.5,0,0}));
    c.world.cover=[](double,double){return Habitat{.45,.05,0,1.};};
    c.wait(60);
    CHECK(c.field->state().blazes.empty());
}

FT_TEST(field_standing_in_fire_burns_and_the_ground_catches) {
    Camp c;
    c.goods = {{item::Torch, 1}};
    c.start();
    c.field->set_sky(Weather{});
    c.stand({0, 0, 0});
    c.tick();
    CHECK(c.field->ignite(BurnOn::Ground, 0, {.6, 0, 0}));
    const int32_t before = c.field->view().body.health.value;
    c.wait(60 * 8);  // the grass at his feet has caught properly
    CHECK(c.field->view().body.health.value < before - 20'000);
    CHECK(noted(c, "You are burning"));
    c.stand({8, 0, 0});
    const int32_t away = c.field->view().body.health.value;
    c.wait(60 * 4);
    CHECK(c.field->view().body.health.value >= away - 200);  // out of it, it stops
    c.wait(60 * 30);
    CHECK(c.field->state().blazes.empty());
}

// Aaron, 16 December: a rope tied to the handle drags a bucket along. Where it ends up is saved, less what
// spilled when it went over; it cannot be dragged from farther than the rope reaches, nor while carried.
FT_TEST(field_bucket_dragged_on_a_rope_moves_and_spills_and_replays) {
    Camp c;
    c.goods={{item::Knife,1},{item::Bark,6},{item::Cord,3},{item::Stick,1}};
    c.start();
    DONE(c.craft(29));
    if (c.field->state().buckets.size()!=1) { CHECK(false); return; }
    const auto a=c.field->state().buckets.begin()->first;
    DONE(c.act(Do::LiftBucket,a));
    c.stand({33,0,0});
    c.tick();
    Order fill{Do::DipBucket};
    fill.at={34.2,0,0};
    fill.target=a;
    for(int i=0;i<20;++i) DONE(c.act(fill));
    Order put{Do::SetBucket};
    put.target=a;
    put.at={32.5,0,0};
    Order drag{Do::DragBucket};
    drag.target=a;
    drag.at={31,0,0};
    DENIED(c.act(drag),Deny::HandsFull);
    DONE(c.act(put));
    drag.count=6;
    DONE(c.act(drag));
    CHECK(c.field->state().buckets.at(a).units==14 && c.field->state().buckets.at(a).at.x==31000);
    drag.at={20,0,0};
    DENIED(c.act(drag),Deny::TooFar);
    std::string err;
    const auto hash=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
    CHECK(c.field->state().buckets.at(a).units==14 && !c.field->state().buckets.at(a).held);
}

FT_TEST(field_bucket_rests_on_top_plank_then_drops_and_replays) {
    Camp c;
    CHECK(c.field->refill());
    DONE(c.craft(29));
    if (c.field->state().buckets.empty()) { CHECK(false); return; }
    const auto bucket=c.field->state().buckets.begin()->first;
    CHECK(c.field->supply_timber({0,0,0},{0,0,-1}));
    uint32_t plank=0;
    for (const auto& [id,l]:c.field->state().logs)
        if (l.timber.b_mm==22 && (!plank || c.middle(id).y>c.middle(plank).y)) plank=id;
    if (!plank) { CHECK(false); return; }
    DONE(c.act(Do::LiftBucket,bucket));
    const auto at=c.middle(plank);
    c.walk_to(at+DVec3{.6,0,0},.1);
    Order put{Do::SetBucket};
    put.target=bucket;
    put.at=at;
    DONE(c.act(put));
    auto level=[&]{return c.field->state().buckets.at(bucket).at.y;};
    const int y=level();
    CHECK(std::abs(y-(at.y*1000+11))<1);
    std::string err;
    CHECK_MSG(c.reload(err) && level()==y,err);
    DONE(c.act(Do::Shoulder,plank));
    c.wait(34);
    CHECK(level()==y-22);
    const auto hash=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==hash && level()==y-22,err);
}

#include "forge/gameplay/WaterPatch.hpp"

FT_TEST(field_water_drawdown_settles_gradually_and_replays) {
    Camp c;
    c.world.cover=[](double x,double z){return Habitat{.45,.05,0,x>=34 && x<34.75 && z>=0 && z<.25?1.:0.};};
    c.goods={{item::Knife,1},{item::Bark,6},{item::Cord,3},{item::Stick,1}};
    c.start();
    DONE(c.craft(29));
    if (c.field->state().buckets.empty()) { CHECK(false); return; }
    Order dip{Do::DipBucket};
    dip.target=c.field->state().buckets.begin()->first;
    dip.at={34.375,0,.125};
    DONE(c.act(Do::LiftBucket,dip.target));
    c.stand({33,0,0});
    c.tick();
    while (c.field->tick()%6!=0) c.tick();
    DONE(c.act(dip));
    auto ml=[&](int x){return source_stock(c.world,c.field->state(),{136+x,0}).ml;};
    CHECK(ml(0)==25000 && ml(1)==24750 && ml(2)==25000);
    c.wait(6);
    CHECK(ml(0)==ml(2) && ml(0)<25000 && ml(0)>ml(1) && ml(1)>24750);
    CHECK(ml(0)+ml(1)+ml(2)==74750);
    const auto hash=c.field->hash();
    std::string err;
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
    c.wait(54);
    CHECK(std::abs(ml(0)-ml(1))<=5 && ml(0)==ml(2));
    CHECK(ml(0)+ml(1)+ml(2)==74750);
    CHECK(level_sources(c.world,c.field->state(),c.who.feet).empty());
}

FT_TEST(field_water_source_exchange_obeys_crest_and_dry_boundary) {
    Camp c;
    c.world.cover=[](double x,double z){return Habitat{.45,.05,0,x>=0 && x<.5 && z>=0 && z<.25?1.:0.};};
    FieldState state;
    state.sources[{0,0}]={25000,0};
    WaterWalls walls;
    walls[{{0,0},{1,0}}]={{0.,.45}};
    CHECK(level_sources(c.world,state,{},walls).empty());
    walls.begin()->second={{0.,.39}};
    auto spill=level_sources(c.world,state,{},walls);
    CHECK(spill.size()==2 && spill[0].after==625 && spill[1].after==24375);
    auto free=level_sources(c.world,state,{});
    CHECK(free.size()==2 && free[0].after>625 && free[0].after+free[1].after==25000);
}

FT_TEST(field_water_coastal_access_and_tidal_clock) {
    using namespace forge::play;
    const auto tide=CoastalForcing::region(54.493,-3.598);
    CHECK(tide.tide(0)==0.);
    CHECK(tide.tide(3*36000)>3.45);
    CHECK(tide.tide(9*36000)<-3.4);
    CHECK(CoastalForcing::region(43.0946,-79.04).tide(3*36000)==0.);
    // Ocean on the left, below-datum land on the right, one low saddle.
    const std::vector<float> bed{-8,4,-1, -4,1,-1, -3,4,-1};
    auto open=coast_access(3,3,bed,{0},[](int,int){return -100.f;});
    CHECK(open[2]==1.f && open[8]==1.f);
    auto wall=coast_access(3,3,bed,{0},[](int i,int j){
        return (i==3 && j==4)||(i==4 && j==3)?5.f:-100.f;
    });
    CHECK(wall[5]==4.f);
    CHECK(open[5]<tide.tide(3*36000) && wall[5]>tide.tide(3*36000));
    auto dry=coast_access(3,3,bed,{},[](int,int){return -100.f;});
    CHECK(std::isinf(dry[5]));
}

FT_TEST(field_water_soil_saturation_and_cloud_cycle) {
    Camp c;
    FieldState s;
    const WaterCell key{0,0};
    const int cap=soil_capacity(c.world.habitat(.125,.125));
    s.surface_water[key]=50;
    s.moisture[key].soil=cap-2;
    auto advance=[&](Weather w) {
        auto changes=moisture_cycle(c.world,s,{},w,600);
        for (auto d:changes) {
            CHECK(d.x==0 && d.z==0);
            auto& q=s.moisture[key];
            q.soil+=d.soil;
            q.vapour+=d.vapour;
            q.cloud+=d.cloud;
            s.surface_water[key]-=int(d.from_surface());
            CHECK(q.soil>=0 && q.soil<=cap && q.cloud>=0 && q.vapour>=0);
            CHECK(q.soil+q.vapour+q.cloud+s.surface_water[key]==cap+48);
        }
    };
    Weather cool{Sky::Cloud,80,0,100},sun{Sky::Clear,0,0,280},rain{Sky::Rain,100,100,150};
    advance(cool);
    CHECK(s.moisture[key].soil==cap && s.surface_water[key]==48);
    advance(cool);
    CHECK(s.surface_water[key]==48);
    for (int i=0;i<30;++i) advance(sun);
    CHECK(s.surface_water[key]==0 && s.moisture[key].vapour==60 && s.moisture[key].soil==cap-12);
    for (int i=0;i<15;++i) advance(cool);
    CHECK(s.moisture[key].cloud==60 && !s.moisture[key].vapour);
    c.world.roof=true;
    advance(rain);
    CHECK(s.moisture[key].cloud==60 && !s.surface_water[key]);
    c.world.roof=false;
    for (int i=0;i<10;++i) advance(rain);
    CHECK(!s.moisture[key].cloud && s.surface_water[key]==48 && s.moisture[key].soil==cap);
}

FT_TEST(field_water_isolated_source_depletion_return_and_replay) {
    Camp c;
    // One surveyed 25 cm square with a 40 cm water column contains 25 L.
    c.world.cover=[](double x,double z){return Habitat{.45,.05,0,x>=34 && x<34.25 && z>=0 && z<.25?1.:0.};};
    c.goods={{item::Knife,1},{item::Bark,16},{item::Cord,8},{item::Stick,3}};
    c.start();
    DONE(c.craft(29));
    DONE(c.craft(30));
    if (c.field->state().buckets.size()!=2) { CHECK(false); return; }
    const auto a=c.field->state().buckets.begin()->first,b=c.field->state().buckets.rbegin()->first;
    const DVec3 pond{34.125,0,.125};
    auto stock=[&]{return source_stock(c.world,c.field->state(),water_cell(pond.x,pond.z)).ml;};
    auto total=[&]{
        const auto& state=c.field->state();
        int64_t ml=stock()+state.absorbed_ml;
        for (auto [_,v]:state.surface_water) ml+=v;
        for (auto [_,v]:state.buckets) ml+=v.units*250;
        return ml;
    };
    DONE(c.act(Do::LiftBucket,a));
    c.stand({33,0,0});
    c.tick();
    Order dip{Do::DipBucket};
    dip.target=a;
    dip.at=pond;
    CHECK(stock()==25000);
    for (int i=0;i<40;++i) DONE(c.act(dip));
    CHECK(stock()==15000 && total()==25000);
    c.stand({0,0,0});
    c.tick();
    Order transfer{Do::Decant};
    transfer.target=a;
    transfer.other=b;
    for (int i=0;i<12;++i) DONE(c.act(transfer));
    Order pour{Do::PourBucket};
    pour.target=a;
    pour.at={1.125,0,.125};
    for (int i=0;i<28;++i) DONE(c.act(pour));
    CHECK(total()==25000 && c.field->state().buckets.at(b).units==12 && !c.field->state().buckets.at(a).units);
    Order put{Do::SetBucket};
    put.target=a;
    put.at={-1,0,0};
    DONE(c.act(put));
    DONE(c.act(Do::LiftBucket,b));
    dip.target=pour.target=b;
    pour.at=pond;
    c.stand({33,0,0});
    c.tick();
    for (int i=0;i<60;++i) DONE(c.act(dip));
    DENIED(c.act(dip),Deny::NothingThere);
    CHECK(stock()==0 && total()==25000);
    std::string err;
    const auto hash=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
    c.tick();
    DENIED(c.act(dip),Deny::NothingThere);
    DONE(c.act(pour));
    CHECK(stock()==250 && total()==25000);
    DONE(c.act(dip));
    CHECK(stock()==0 && total()==25000);
    CHECK_MSG(c.reload(err) && stock()==0 && total()==25000,err);
}

FT_TEST(field_water_finite_transfer_ground_scoop_and_replay) {
    Camp c;
    c.goods={{item::Torch,1},{item::Knife,1},{item::Bark,16},{item::Cord,8},{item::Stick,3}};
    c.start();
    DONE(c.craft(29));
    DONE(c.craft(30));
    const auto& b=c.field->state().buckets;
    if (b.size()!=2) { CHECK(false); return; }
    const auto src=b.begin()->first,dst=b.rbegin()->first;
    DONE(c.act(Do::LiftBucket,src));
    c.stand({33,0,0});
    c.tick();
    Order fill{Do::DipBucket};
    fill.at={34.2,0,0};
    fill.target=src;
    for (int i=0;i<40;++i) DONE(c.act(fill));
    Order transfer{Do::Decant};
    transfer.target=src;
    transfer.other=dst;
    DENIED(c.act(transfer),Deny::TooFar);
    c.stand({0,0,0});
    c.tick();
    for (int i=0;i<8;++i) DONE(c.act(transfer));
    CHECK(b.at(src).units==32 && b.at(dst).units==8);
    transfer.other=src;
    DENIED(c.act(transfer),Deny::NothingThere);
    Order pour{Do::PourBucket};
    pour.target=src;
    pour.at={1.125,0,.125};
    for (int i=0;i<20;++i) DONE(c.act(pour));
    CHECK(b.at(src).units==12);
    CHECK(!c.field->ignite(BurnOn::Ground,0,pour.at));
    fill.at=pour.at;
    DONE(c.act(fill));
    c.wait(90);
    int ml=0;
    for (auto [k,v]:c.field->state().surface_water) { CHECK(v>0); ml+=v; }
    CHECK(ml+c.field->state().absorbed_ml==4750 && b.at(src).units==13 && b.at(dst).units==8);
    CHECK(c.field->state().surface_water.size()>1);
    const auto hash=c.field->hash();
    std::string err;
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
}

FT_TEST(field_water_closed_basin_conserves_volume_and_drains_downhill) {
    Camp c;
    c.world.height=[](double x,double z){return std::abs(z-.125)<.2 && x>=0 && x<2 ? -.07*x:1.;};
    SurfaceWater water{{{0,0},10000}};
    CHECK(runoff(c.world,SurfaceWater{},{}).empty());
    for (int step=0;step<100;++step) {
        const auto changes=runoff(c.world,water,{});
        int balance=0;
        for (auto d:changes) {
            const WaterCell key{d.x,d.z};
            balance+=d.ml;
            water[key]+=d.ml;
            CHECK(water[key]>=0 && d.x>=0 && d.x<8 && d.z==0);
        }
        CHECK(balance==0);
    }
    CHECK(surface_ml(water,{7,0})>surface_ml(water,{0,0}));
    CHECK(runoff(c.world,water,{}).empty());
}

FT_TEST(field_pool_drink_fill_and_soak_balance_on_reload) {
    Camp c;
    c.goods={{item::Knife,1},{item::Bark,6},{item::Cord,3},{item::Stick,1},{item::Vessel,1}};
    c.start();
    DONE(c.craft(29));
    if (c.field->state().buckets.empty()) { CHECK(false); return; }
    const auto id=c.field->state().buckets.begin()->first;
    DONE(c.act(Do::LiftBucket,id));
    c.stand({33,0,0});
    c.tick();
    Order fill{Do::DipBucket};
    fill.at={34.2,0,0};
    fill.target=id;
    for (int i=0;i<40;++i) DONE(c.act(fill));
    c.stand({0,0,0});
    c.tick();
    const DVec3 at{1.125,0,.125};
    Order pour{Do::PourBucket};
    pour.target=id;
    pour.at=at;
    for (int i=0;i<40;++i) DONE(c.act(pour));
    Order put{Do::SetBucket};
    put.target=id;
    put.at={-1,0,0};
    DONE(c.act(put));
    auto near=c.field->nearby(3.);
    CHECK(std::any_of(near.begin(),near.end(),[](const auto& t){return t.kind==TargetKind::Water;}));
    Order vessel{Do::Fill};
    vessel.at=at;
    vessel.count=2;
    DONE(c.act(vessel));
    CHECK(c.have(item::RawWater)==2);
    DONE(c.at(Do::Drink,at));
    c.wait(600);
    const auto& state=c.field->state();
    CHECK(state.absorbed_ml>0);
    int64_t retained=0;
    for (auto [_,m]:state.moisture) retained+=m.soil+m.cloud+m.vapour;
    CHECK(retained==state.absorbed_ml);
    int64_t total=state.absorbed_ml;
    for (auto [_,v]:state.surface_water) total+=v;
    CHECK(total==9250);
    std::string err;
    const auto hash=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
}

FT_TEST(field_water_diversion_around_a_dam_drains_old_channel) {
    // A low eastward bed and a south spillway reached only after the head
    // rises by 4 cm. The two deep terminal pools are finite, closed outlets.
    Camp c;
    c.world.height=[](double x,double z) {
        const auto [i,j]=water_cell(x,z);
        if (j==0 && i>=0 && i<=6) return i==6?-.85:-.04*i;
        if (i==0 && j>=1 && j<=6) return j==6?-.85:.08-.04*j;
        return 1.;
    };
    SurfaceWater water;
    int stock=25000,soil=0,step=0;
    SurfaceWater ground;
    auto advance=[&](int ticks,const WaterWalls& walls,int feed) {
        for (int n=0;n<ticks;++n) {
            const int input=std::min(feed,stock);
            stock-=input;
            if (input) water[{0,0}]+=input;
            for (auto d:runoff(c.world,water,{},walls)) water[{d.x,d.z}]+=d.ml;
            if (++step%20==0) {
                for (auto& [k,ml]:water) {
                    const int amount=soak_amount({},ground[k],ml);
                    soil+=amount;
                    ground[k]+=amount;
                    ml-=amount;
                }
                std::erase_if(water,[](const auto& p){return !p.second;});
            }
            int total=stock+soil;
            for (auto [k,ml]:water) {
                CHECK(ml>=0 && (k.first==0 || k.second==0));
                total+=ml;
            }
            CHECK(total==25000);
        }
    };
    advance(32,{},250);
    CHECK(surface_ml(water,{6,0})>0 && surface_ml(water,{0,6})==0);
    Member dam;
    dam.id=1;
    dam.timber.shape=Shape::Sawn;
    dam.timber.length_mm=750;
    dam.timber.a_mm=200;
    dam.timber.b_mm=200;
    dam.a={250,75,-250};
    dam.b={250,75,500};
    const auto walls=water_walls({{1,dam}},{});
    advance(68,walls,250);
    CHECK(stock==0 && surface_ml(water,{0,6})>0);
    const int blocked=surface_ml(water,{0,0});
    advance(300,walls,0);
    CHECK(surface_ml(water,{3,0})==0 && surface_ml(water,{0,0})>0);
    const int east=surface_ml(water,{6,0});
    advance(60,{},0);
    CHECK(surface_ml(water,{0,0})<blocked && surface_ml(water,{6,0})>east);
}

FT_TEST(field_water_built_barrier_overflow_bridge_and_removal) {
    Camp c;
    c.world.height=[](double x,double z){ return z>0 && z<.25 && x>0 && x<.5?0.:1.; };
    Member m;
    m.id=1;
    m.timber.shape=Shape::Sawn;
    m.timber.length_mm=1000;
    m.timber.a_mm=140;
    m.timber.b_mm=100;
    m.a={250,50,-400};
    m.b={250,50,600};
    const auto walls=water_walls({{1,m}},{});
    const SurfaceWater pool{{{0,0},5000}};
    CHECK(runoff(c.world,pool,{},walls).empty());
    const SurfaceWater high{{{0,0},9000}};
    const auto overflow=runoff(c.world,high,{},walls);
    CHECK(overflow.size()==2 && overflow.front().ml<0 && overflow.front().ml==-overflow.back().ml);
    const auto released=runoff(c.world,pool,{});
    CHECK(released.size()==2 && released.back().x==1 && released.back().ml>0);
    m.a.y=m.b.y=550;
    CHECK(runoff(c.world,pool,{},water_walls({{1,m}},{}))==released);
    m.a.y=m.b.y=150;
    Member sill=m;
    sill.a.y=sill.b.y=50;
    CHECK(runoff(c.world,high,{},water_walls({{1,m},{2,sill}},{})).empty());
}

FT_TEST(field_earth_conserved_across_stream_bank_and_reload) {
    Camp c;
    c.goods={{item::Shovel,1},{item::Pick,1}};
    c.world.cover=[](double x,double){return Habitat{0,x>1.5?1.:0.,0.,x<0?1.:0.};};
    c.start();
    c.world.height=[&](double x,double z){return (x<0?-.4:0.)+earth_height(c.field->state().earth,x,z);};
    c.stand({0,0,1.25}); c.tick();
    Order dig{Do::Excavate},fill{Do::DepositEarth};
    dig.item=item::Pick; dig.at={0,0,0};
    CHECK(c.field->preview(dig).deny==Deny::NeedsTool);
    dig.item=fill.item=item::Shovel;
    auto mass=c.field->view().pack.mass_g;
    DONE(c.act(dig));
    CHECK(!c.field->preview(dig).ok());
    CHECK(c.field->view().pack.mass_g==mass+7000);
    CHECK(std::abs(c.world.ground(0,0)+.08)<1e-6);
    double ml=0;
    for (int i:{-1,0}) for (int j:{-1,0}) ml-=62500*bed_shift(c.field->state().earth,{i,j});
    CHECK(std::abs(ml-5000)<.001);
    c.wait(72);
    int64_t net=0,bank=0;
    for (auto& [key,v]:c.field->state().sources) {
        net+=v.ml-v.initial;
        if (key.first>=0) bank+=v.ml;
    }
    CHECK(!net && bank>0);
    std::string err;
    const auto hash=c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash()==hash,err);
    c.tick();
    fill.at={0,-.08,0};
    DONE(c.act(fill));
    CHECK(!c.field->preview(fill).ok());
    CHECK(c.world.ground(0,0)==0 && !c.field->state().spoil);
    c.wait(120);
    net=0;
    for (auto& [key,v]:c.field->state().sources) net+=v.ml-v.initial;
    CHECK(!net);
    c.stand({2,0,1.25}); c.tick();
    dig.at={2,0,0};
    CHECK(c.field->preview(dig).deny==Deny::NeedsTool);
    dig.item=item::Pick;
    DONE(c.act(dig));
    CHECK(c.field->state().spoil==2);
    fill.at={1,0,0}; fill.item=item::Pick;
    DONE(c.act(fill));
    CHECK_MSG(c.reload(err),err);
    CHECK(c.world.ground(1,0)==.08 && c.world.ground(2,0)==-.08);
    CHECK(!c.field->state().spoil);
}
