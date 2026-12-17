// Deer and foxes as decisions and movement only: no model, animation or physics engine.
#include <set>

#include "FieldFixture.hpp"
#include "FieldCamp.hpp"
#include "TestHarness.hpp"
#include "forge/gameplay/Wildlife.hpp"

using namespace fieldfx;

FT_TEST(field_companion_spends_one_meal_and_survives_reload) {
    Camp c;
    c.goods={{item::Meat,1}};
    c.start();
    c.stand({});
    c.tick();
    Wildlife w(200);
    CHECK(w.add(c.world,61,AnimalKind::Wolf,{1,0,0}));
    CHECK(!w.feed(*c.field,61,{5,0,0}));
    c.store_works=false;
    CHECK(!w.feed(*c.field,61,{}));
    CHECK(c.have(item::Meat)==1 && c.field->state().companions.empty());
    c.store_works=true;
    CHECK(w.feed(*c.field,61,{}));
    std::string err;
    CHECK_MSG(c.reload(err),err);
    CHECK(!c.have(item::Meat) && c.field->state().companions.contains(61));
    CHECK(!w.feed(*c.field,61,{}) && !c.field->record_kill(61,AnimalKind::Wolf,{}));
}

FT_TEST(field_horse_wades_swims_and_seeks_bank) {
    Camp c;
    c.goods={{item::Root,1}};
    c.start();
    c.stand({50,0,0});
    c.tick();
    Wildlife w(200);
    w.water_depth=[](double x,double){return std::clamp((2.-std::abs(x-55))*.85,0.,1.5);};
    c.world.height=[&](double x,double z){return -w.water_depth(x,z);};
    c.world.cover=[&](double x,double z){return Habitat{.45,.05,0,w.water_depth(x,z)>0?1.:0.};};
    CHECK(w.add(c.world,41,AnimalKind::Horse,{51,0,0}));
    if (w.animals().empty()) return;
    CHECK(w.feed(*c.field,41,{50,0,0}));
    w.led=41;
    Disturbance d;
    d.person={60,0,0};
    bool waded=false,swam=false;
    for (int tick=6;tick<=540;tick+=6) {
        w.advance(c.world,*c.field,tick,d,false);
        auto& a=w.animals().front();
        CHECK(a.speed<4.5);
        const double depth=w.water_depth(a.p.x,a.p.z);
        waded|=depth>.2 && depth<.8;
        if (depth>1.1) {
            swam=true;
            CHECK(std::abs(a.p.y+.98)<.001 && a.speed<=1.55);
        }
    }
    CHECK(waded && swam && w.animals().front().p.x>57);
    w.led=0;
    w.mounted=41;
    w.ride({55,-.98,0},0,0);
    w.mounted=0;
    for (int tick=546;tick<=1080;tick+=6) w.advance(c.world,*c.field,tick,d,false);
    const auto p=w.animals().front().p;
    w.populate(c.world,c.field->state(),42,{-120,0,0},{0,0,-1},70);
    CHECK(std::none_of(w.animals().begin(),w.animals().end(),[](auto& a){return a.key==41;}));
    w.populate(c.world,c.field->state(),42,p,{0,0,-1},70);
    CHECK(std::any_of(w.animals().begin(),w.animals().end(),[&](auto& a){return a.key==41 && flat_length(a.p-p)<2;}));
    CHECK_MSG(w.water_depth(p.x,p.z)<.1,"shore x="<<p.x<<" z="<<p.z<<" depth="<<w.water_depth(p.x,p.z));
}

FT_TEST(field_animals_keep_their_heads_out_of_trees) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    for (int i=0;i<70;++i) c.world.tree(500+i,30+3.1*(i*7%23),-28+2.9*(i*5%21),.2+.02*(i%5));
    c.goods={{item::Root,1}};
    c.start();
    c.stand({66,0,0});
    c.tick();
    Wildlife w(300);
    CHECK(w.add(c.world,41,AnimalKind::Horse,{67,0,0}));
    for (int i=0;i<6;++i) CHECK(w.add(c.world,50+i,AnimalKind::Deer,{60.+3*i,0,12.-5*i}));
    CHECK(w.feed(*c.field,41,{66,0,0}));
    w.led=41;
    Disturbance d;
    std::map<uint64_t,double> last,far;
    double deepest=0,behind=0;
    int held=0;
    for (int tick=6;tick<60*240;tick+=6) {  // a person leads the horse in circles through the trees, past the herd
        const double at=std::max(0,tick-400)/60.*.11;  // once it has eaten
        d.person={52+14*std::cos(at),0,14*std::sin(at)};
        d.speed=tick>400?1.54:0;
        w.advance(c.world,*c.field,tick,d,false);
        for (const Animal& a:w.animals()) {
            const double in=head_in(c.world,animal_rules(a.kind),a.p,a.yaw);
            if (last.contains(a.key) && in>last[a.key]+1e-6) deepest=std::max(deepest,in);  // it never goes further in
            last[a.key]=in;
            far[a.key]+=length(a.p-a.previous);
        }
        const double gap=length(w.animals()[0].p-d.person);
        behind=std::max(behind,gap);
        held=gap>5?held+1:0;
        CHECK_MSG(held<80,std::to_string(tick)+" "+std::to_string(gap));  // eight seconds out of reach is a horse that is stuck
        if (held>=80) break;
    }
    CHECK_MSG(deepest<.04,std::to_string(deepest));
    CHECK_MSG(far[41]>250,std::to_string(far[41])+" behind "+std::to_string(behind));
}

FT_TEST(field_horse_and_wolf_orders_and_loss_replay) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    c.goods={{item::Root,1},{item::Meat,1}};
    c.start();
    c.stand({50,0,0});
    c.tick();
    Wildlife w(200);
    CHECK(w.add(c.world,41,AnimalKind::Horse,{51,0,0}));
    CHECK(w.add(c.world,42,AnimalKind::Wolf,{49,0,0}));
    CHECK(w.feed(*c.field,41,{50,0,0}));
    CHECK(w.feed(*c.field,42,{50,0,0}));
    CHECK(c.field->command_pet(41,{51,0,0}));
    CHECK(c.field->command_pet(42,{49,0,0}));
    std::string err;
    CHECK_MSG(c.reload(err),err);
    CHECK(c.field->state().waiting.size()==2 && c.field->state().horses.contains(41));
    CHECK(!c.have(item::Root) && !c.have(item::Meat));
    c.stand({50,0,0});
    c.tick();
    CHECK(c.field->command_pet(42,{49,0,0}));
    CHECK(w.add(c.world,43,AnimalKind::Bear,{48,0,0}));
    Disturbance d;
    d.person={50,0,0};
    for (int tick=6;tick<=240;tick+=6) w.advance(c.world,*c.field,tick,d,false);
    CHECK(c.field->state().dead.contains(42));
    CHECK_MSG(c.reload(err),err);
    CHECK(!c.field->state().companions.contains(42) && c.field->state().waiting.contains(41));
}

FT_TEST(field_hitch_keeps_its_own_anchor_and_slips_when_that_goes) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    c.world.trees={{901,{52,0,0},.2,14,4,2},{902,{50,0,1.2},.2,14,4,2}};
    c.goods={{item::Root,1}};
    c.start();
    c.stand({50,0,0});
    c.tick();
    Wildlife w(200);
    CHECK(w.add(c.world,41,AnimalKind::Horse,{51,0,0}));
    CHECK(w.feed(*c.field,41,{50,0,0}));
    HitchKnot far{HitchOn::Tree,901,1150,spot({52,1.15,0})};
    CHECK(!c.field->hitch(41,{60,0,0},far));               // out of the handler's reach
    CHECK(!c.field->hitch(41,{51,0,0},{HitchOn::Tree,777,1150,spot({52,1.15,0})}));  // no such tree
    CHECK(!c.field->hitch(41,{51,0,0},{HitchOn::Member,5,100,spot({52,1.15,0})}));
    CHECK(c.field->hitch(41,{51,0,0},far));                // not the nearest trunk: the one that was named
    CHECK(!c.field->hitch(41,{51,0,0},far));
    std::string err;
    CHECK_MSG(c.reload(err),err);
    c.stand({50,0,0});
    c.wait(61);
    CHECK(c.field->state().hitched.at(41)==far && c.field->state().waiting.contains(41));
    std::erase_if(c.world.trees,[](auto& t){return t.key==902;});
    c.wait(61);
    CHECK(c.field->state().hitched.contains(41));          // the other tree does not matter
    std::erase_if(c.world.trees,[](auto& t){return t.key==901;});
    c.wait(61);
    CHECK(!c.field->state().hitched.contains(41) && !c.field->state().waiting.contains(41));
    CHECK(c.field->state().companions.contains(41));
    CHECK(std::count_if(c.log.begin(),c.log.end(),[](auto& r){return r.what==Do::Follow;})==1);
    CHECK_MSG(c.reload(err),err);
    CHECK(c.field->state().hitched.empty() && c.field->state().horses.contains(41));
}

FT_TEST(field_game_and_companions_are_recorded_far_from_the_landing) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    c.goods={{item::Root,1}};
    c.start();
    c.stand({4200,0,-3100});
    c.tick();
    CHECK(c.field->record_kill(77,AnimalKind::Deer,{4201,0,-3100}));
    CHECK(c.field->befriend(41,{4201,0,-3100},AnimalKind::Horse));
    CHECK(c.field->command_pet(41,{4201,0,-3100}));
    CHECK(!c.field->record_kill(78,AnimalKind::Deer,{20500,0,0}));
    std::string err;
    CHECK_MSG(c.reload(err),err);
    CHECK(c.field->state().dead.contains(77) && c.field->state().waiting.contains(41));
}

FT_TEST(field_wolf_accepts_quiet_offer_but_pack_stays_dangerous) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    c.goods={{item::Meat,1}};
    c.start();
    c.stand({50,0,0});
    c.tick();
    Wildlife w(200);
    CHECK(w.add(c.world,61,AnimalKind::Wolf,{55,0,0}));
    Disturbance d;
    d.person={50,0,0};
    d.crouched=true;
    d.offer=61;
    for (int t=6;t<=300;t+=6) CHECK(!w.advance(c.world,*c.field,t,d,false));
    CHECK(c.have(item::Meat)==1);
    CHECK(w.animals().size()==1 && w.animals().front().mood==Mood::Alert);
    CHECK(w.add(c.world,62,AnimalKind::Wolf,{49,0,0}));
    CHECK(w.advance(c.world,*c.field,306,d,false)>0);
    CHECK(w.feed(*c.field,61,d.person));
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err),err);
    CHECK(!c.have(item::Meat) && c.field->state().companions.contains(61));
}

FT_TEST(field_wolf_assesses_then_closes_on_running_player) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    Wildlife w(300);
    CHECK(w.add(c.world,601,AnimalKind::Wolf,{50,0,0}));
    if (w.animals().empty()) return;
    Disturbance d;
    d.person={58,0,0};
    w.advance(c.world,*c.field,6,d,false);
    CHECK(w.animals()[0].mood==Mood::Alert);
    int damage=0;
    for (int tick=12;tick<=600;tick+=6) {
        if (tick>96) d.person.x+=.55;
        damage+=w.advance(c.world,*c.field,tick,d,false);
    }
    CHECK(damage>0);
    d.fires={d.person};
    for (int tick=606;tick<=750;tick+=6) CHECK(!w.advance(c.world,*c.field,tick,d,false));
}

FT_TEST(field_wolf_routes_around_trunk_and_hunts) {
    Camp c;
    c.goods={{item::Meat,1}};
    c.start();
    c.stand({});
    c.tick();
    Wildlife w(200);
    CHECK(w.add(c.world,51,AnimalKind::Wolf,{1,0,0}));
    CHECK(w.feed(*c.field,51,{}));
    c.world.tree(10,5,0,.45);
    Disturbance d;
    d.person={10,0,0};
    for (int tick=6;tick<=300;tick+=6) {
        w.advance(c.world,*c.field,tick,d,false);
        CHECK(flat_length(w.animals()[0].p-DVec3{5,0,0})>=.83);
    }
    const auto p=w.animals()[0].p;
    CHECK(p.x>5);
    CHECK(w.add(c.world,52,AnimalKind::Deer,p+DVec3{1,0,0}));
    w.advance(c.world,*c.field,306,d,false);
    CHECK(w.animals()[1].health<100);
}

FT_TEST(field_life_kill_once_cook_eat_and_reload) {
    Camp c;
    c.goods={{item::Knife,1},{item::Axe,1},{item::Stone,8},{item::Stick,10},{item::FireDrill,1},{item::Tinder,1}};
    c.start();
    c.field->set_sky(Weather{});
    Wildlife w(150);
    CHECK(w.add(c.world,55,AnimalKind::Deer,{0,0,-1}));
    c.store_works=false;
    CHECK(!w.hit(*c.field,55,item::Axe,1) && c.field->state().dead.empty());
    c.store_works=true;
    CHECK(w.hit(*c.field,55,item::Axe,40) && !w.hit(*c.field,55,item::Axe,80));
    DONE(c.act(Do::Dress,55));
    CHECK(c.have(item::Meat)==2 && !c.field->scavenge(55,{0,0,-1}));
    std::string err;
    CHECK_MSG(c.reload(err),err);
    CHECK(!c.field->record_kill(55,AnimalKind::Deer,{}));
    DENIED(c.act(Do::Dress,55),Deny::NothingThere);
    c.field->set_sky(Weather{});
    auto ring=c.at(Do::BuildFire,{1.3,0,0});
    DONE(ring);
    Order roast{Do::Cook}; roast.target=ring.made; roast.recipe=22;
    DENIED(c.act(roast),Deny::NotLit);
    DONE(c.act(Do::Light,ring.made));
    DONE(c.act(Do::FeedFire,ring.made,item::Stick,5));
    DONE(c.act(roast));
    c.wait(1800);
    DONE(c.act(Do::TakeFood,ring.made,kEmptyHands,0));
    CHECK(c.have(item::RoastMeat)==1 && c.have(item::Meat)==1);
    auto hunger=c.field->view().body.hunger.value;
    DONE(c.act(Do::Use,0,item::RoastMeat));
    CHECK(c.field->view().body.hunger.value>hunger);
    CHECK_MSG(c.reload(err),err);
    CHECK(c.have(item::Meat)==1 && !c.have(item::RoastMeat) && c.field->state().dead.at(55).taken);
}

FT_TEST(field_life_pack_pursuit_safety_and_defence) {
    Camp c;
    c.goods={{item::Knife,1}};
    c.start();
    c.world.cover=[](double,double){return Habitat{.35,0,0,0};};
    Wildlife w(300);
    w.populate(c.world,c.field->state(),1234,{}, {0,0,-1},96.);
    CHECK(!w.animals().empty() && w.animals().size()<=Wildlife::capacity);
    auto wolf=std::find_if(w.animals().begin(),w.animals().end(),[](auto& a){return a.kind==AnimalKind::Wolf;});
    CHECK(wolf!=w.animals().end());
    if (wolf==w.animals().end()) return;
    const auto p=wolf->p;
    Disturbance d;
    d.person=p+DVec3{0,0,1};
    d.fires={d.person};
    CHECK(!w.advance(c.world,*c.field,6,d,false));
    d.fires.clear();
    CHECK(w.advance(c.world,*c.field,12,d,false)>0);
    int pack=0;
    for (auto& a:w.animals()) if (a.group==wolf->group && a.mood==Mood::Pursue) ++pack;
    CHECK(pack>=2 && pack<=5 && c.field->view().body.health.value<100000);
    const auto id=wolf->key;
    CHECK(w.hit(*c.field,id,item::Knife,18) && w.hit(*c.field,id,item::Knife,48));
    CHECK(c.field->state().dead.contains(id));
    c.wait(901);
    CHECK(c.field->scavenge(id,p) && !c.field->scavenge(id,p));
    std::string err;
    CHECK_MSG(c.reload(err),err);
    w.populate(c.world,c.field->state(),1234,{}, {0,0,-1},96.);
    for (auto& a:w.animals()) CHECK(a.key!=id);
}

FT_TEST(field_life_farm_harvest_browse_loot_and_reload) {
    Camp c;
    const uint32_t base=0x80000004u;
    CHECK(!c.field->discover({},base,true));
    CHECK(!c.field->discover({62,0,0},base,true));
    c.world.tree(9,-65,0,.3);
    CHECK(!c.field->discover({-65,0,0},base,true));
    CHECK(c.field->discover({-82,0,0},base,true));
    auto& s=c.field->state();
    CHECK(s.camps.size()==3 && s.crops.size()==10 && !s.ground.empty());
    c.stand(metres(s.camps.at(base).plan.at));
    Order pack{Do::PackCamp};
    pack.site.id=base;
    CHECK(c.act(pack).text=="This building belongs to the settlement");
    CHECK(s.camps.contains(base) && !c.have(item::Cloth));
    if (s.crops.empty()) return;
    auto [key,at]=*s.crops.begin();
    CHECK(c.field->graze(metres(at)));
    CHECK(!s.crops.contains(key) && !c.have(item::Root));
    auto crop=*s.crops.begin();
    c.stand(metres(crop.second));
    DONE(c.act(Do::Harvest,crop.first));
    c.stand(metres(s.camps.at(base+1).plan.at)+DVec3{0,0,1});
    Order take{Do::Retrieve}; take.site.id=base+1; take.item=item::Bandage;
    DONE(c.act(take));
    std::string err;
    auto hash=state_hash(s);
    CHECK_MSG(c.reload(err),err);
    CHECK(state_hash(c.field->state())==hash && c.field->state().crops.size()==8);
    CHECK(!c.field->discover({-82,0,0},base,true));
    CHECK(c.act(take).phase==Phase::Refused);
    CHECK(c.have(item::Bandage)==1 && c.have(item::Root)==1);
}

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

FT_TEST(field_species_table_is_in_order_and_every_region_has_its_own) {
    const auto& rows=all_species();
    CHECK(rows.size()==size_t(AnimalKind::Cottontail)+1);
    std::set<std::string> names,ids;
    for (size_t i=0;i<rows.size();++i) {
        const auto& s=rows[i];
        CHECK_MSG(size_t(s.kind)==i,s.id);
        CHECK_MSG(names.insert(s.name).second && ids.insert(s.id).second,s.id);
        CHECK_MSG(s.rules.run>s.rules.walk && s.rules.walk>0 && s.health>0 && s.meat>=1 && s.group_low>=1 && s.group_high>=s.group_low && s.common>0,s.id);
        CHECK_MSG(i<5 || s.leg_m>0,s.id);
        CHECK_MSG(!s.lands.empty(),s.id);
        CHECK_MSG((s.nature!=Nature::Hunter && s.nature!=Nature::Bear) || s.bite>0,s.id);
    }
    CHECK(!known(AnimalKind(rows.size())));
    auto lives=[](double lat,double lon,double high,AnimalKind k) {
        const auto all=natives_of(lat,lon,high);
        return std::find(all.begin(),all.end(),k)!=all.end();
    };
    CHECK(lives(47,8,600,AnimalKind::EuroWolf) && lives(47,8,600,AnimalKind::Boar) && !lives(47,8,600,AnimalKind::Raccoon));
    CHECK(lives(44,-110,2100,AnimalKind::Grizzly) && lives(44,-110,2100,AnimalKind::GrayWolf) && !lives(44,-110,2100,AnimalKind::Badger));
    CHECK(!lives(35,-80,200,AnimalKind::Grizzly) && lives(35,-80,200,AnimalKind::BlackBear));
    CHECK(lives(22,78,300,AnimalKind::Axis) && lives(-2,35,1500,AnimalKind::EarFox) && lives(-15,-48,900,AnimalKind::Maned));
    CHECK(natives_of(-80,0,2000).empty());
}

FT_TEST(field_residents_suit_their_ground_and_come_back_the_same) {
    Camp c;
    // Forest to the east, open land to the west, a lake in the south.
    c.world.cover=[](double x,double z){return Habitat{x>0?.9:.05,0,0,z>60?1.:0.};};
    Wildlife w(1e5);
    w.range_pack=true;
    w.natives=natives_of(47,8,300);
    std::map<uint64_t,AnimalKind> seen;
    std::map<AnimalKind,int> wooded,open;
    for (int pass=0;pass<2;++pass) for (int i=-40;i<40;++i) {
        const DVec3 at{i*90.+10,0,-900};
        w.populate(c.world,c.field?c.field->state():FieldState{},77,at,{0,0,-1},120);
        CHECK(w.animals().size()<=Wildlife::capacity);
        for (const auto& a:w.animals()) {
            CHECK_MSG(std::find(w.natives.begin(),w.natives.end(),a.kind)!=w.natives.end(),species(a.kind).id);
            CHECK(a.health==species(a.kind).health);
            const auto [it,fresh]=seen.emplace(a.key,a.kind);
            CHECK(it->second==a.kind);
            if (fresh) ++(a.home.x>0?wooded:open)[a.kind];
        }
    }
    std::set<AnimalKind> kinds;
    for (auto& [_,k]:seen) kinds.insert(k);
    CHECK_MSG(kinds.size()>=8,"kinds "<<kinds.size());
    CHECK_MSG(open[AnimalKind::Hare]>wooded[AnimalKind::Hare],open[AnimalKind::Hare]<<" / "<<wooded[AnimalKind::Hare]);
    CHECK_MSG(wooded[AnimalKind::Roe]>open[AnimalKind::Roe],wooded[AnimalKind::Roe]<<" / "<<open[AnimalKind::Roe]);
    CHECK(!wooded[AnimalKind::Otter] && !open[AnimalKind::Otter]);   // no water up here
    CHECK(!kinds.contains(AnimalKind::Badger) || w.daylight>.5);
}

FT_TEST(field_flight_spreads_through_a_herd_as_a_ripple) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.3,0,0,0};};
    Wildlife w(300);
    for (int i=0;i<4;++i) CHECK(w.add(c.world,700+i,AnimalKind::Roe,{60.+i*5,0,0}));
    Disturbance d;
    d.person={54,0,0};
    d.speed=1.4;   // walking: a jog (3.1 m/s since the movement-realism pass) is heard further off
    std::map<uint64_t,int> ran;
    for (int tick=6;tick<=240;tick+=6) {
        w.advance(c.world,*c.field,tick,d,false);
        for (auto& a:w.animals()) if (a.mood==Mood::Flee) ran.try_emplace(a.key,tick);
        d.person={-200,0,0};   // only the first look counts
    }
    CHECK_MSG(ran.size()==4,ran.size());
    std::set<int> when;
    for (auto& [_,t]:ran) when.insert(t);
    CHECK_MSG(when.size()>=3,when.size());
}

FT_TEST(field_boar_faces_you_before_it_charges_and_leaves_when_it_has_struck) {
    int struck=0,warned=0,calm=0;
    for (uint64_t key=1;key<=24;++key) {
        Camp c;
        c.world.cover=[](double,double){return Habitat{.3,0,0,0};};
        Wildlife w(300);
        if (!w.add(c.world,key,AnimalKind::Boar,{60,0,0})) continue;
        Disturbance d;
        bool faced=false,hit=false;
        for (int tick=6;tick<=900 && !hit;tick+=6) {
            const auto p=w.animals()[0].p;   // someone who keeps coming, then stands there
            if (flat_length(d.person-p)>2.7) d.person=p+DVec3{0,0,2.5};
            hit=w.advance(c.world,*c.field,tick,d,false)>0;
            if (!hit) faced|=w.animals()[0].mood==Mood::Alert;
        }
        struck+=hit;
        warned+=hit && faced;
        calm+=!hit;
        if (!hit) continue;
        d.person={-100,0,0};
        for (int tick=906;tick<=1200;tick+=6) CHECK(!w.advance(c.world,*c.field,tick,d,false));
    }
    CHECK_MSG(struck>=4 && calm>=4 && warned==struck,struck<<" struck, "<<warned<<" warned, "<<calm<<" calm");
}

FT_TEST(field_wounded_prey_slows_and_a_spent_hunter_gives_up) {
    Camp c;
    c.goods={{item::Knife,1}};
    c.start();
    c.world.cover=[](double,double){return Habitat{.3,0,0,0};};
    Wildlife w(2000);
    CHECK(w.add(c.world,801,AnimalKind::Whitetail,{60,0,0}));
    const auto from=w.animals()[0].p;
    CHECK(w.hit(*c.field,801,item::Knife,6) && !c.field->state().dead.contains(801));
    Disturbance d;
    d.person=from+DVec3{1,0,0};
    double fastest=0;
    for (int tick=12;tick<=300;tick+=6) {
        w.advance(c.world,*c.field,tick,d,false);
        fastest=std::max(fastest,w.animals()[0].speed);
    }
    const auto& deer=species(AnimalKind::Whitetail);
    CHECK_MSG(flat_length(w.animals()[0].p-from)>8 && fastest<deer.rules.run*w.animals()[0].pace*.86,fastest);
    w.remove(801);
    // Prey that can keep its distance for ever is let go.
    CHECK(w.add(c.world,802,AnimalKind::GrayWolf,{100,0,0}));
    d.person=w.animals()[0].p+DVec3{9,0,0};
    d.speed=6;
    bool chased=false,rested=false;
    for (int tick=306;tick<=306+60*90 && !rested;tick+=6) {
        const auto p=w.animals()[0].p;
        d.person.x=std::max(d.person.x,p.x+9);
        w.advance(c.world,*c.field,tick,d,false);
        chased|=w.animals()[0].mood==Mood::Pursue;
        rested=chased && w.animals()[0].rest>tick;
    }
    CHECK(chased && rested);
}

FT_TEST(field_fox_takes_hare_but_never_a_person) {
    int caught=0;
    for (uint64_t i=0;i<12;++i) {
        Camp c;
        c.world.cover=[](double,double){return Habitat{.2,0,0,0};};
        Wildlife w(400);
        if (!w.add(c.world,900+i,AnimalKind::Fox,{60,0,0}) || !w.add(c.world,950+i,AnimalKind::Hedgehog,{60,0,30}) ||
            !w.add(c.world,970+i,AnimalKind::Cottontail,{70,0,0})) continue;
        Disturbance d;
        d.person={-100,0,0};
        for (int tick=6;tick<=60*600 && !c.field->state().dead.contains(970+i);tick+=6) CHECK(!w.advance(c.world,*c.field,tick,d,false));
        caught+=c.field->state().dead.contains(970+i);
        CHECK(!c.field->state().dead.contains(950+i));
    }
    CHECK_MSG(caught>=1 && caught<12,caught);
}

FT_TEST(field_a_grey_wolf_stays_grey_when_tamed_and_lost) {
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    c.goods={{item::Meat,2}};
    c.start();
    c.stand({50,0,0});
    c.tick();
    Wildlife w(200);
    CHECK(w.add(c.world,42,AnimalKind::GrayWolf,{51,0,0}));
    CHECK(w.add(c.world,43,AnimalKind::Wolf,{50,0,1}));
    if (w.animals().size()!=2) return;
    CHECK(!c.field->befriend(44,{50,0,0},AnimalKind::Moose) && !c.field->befriend(44,{50,0,0},AnimalKind(200)));
    CHECK(w.feed(*c.field,42,{50,0,0}) && w.feed(*c.field,43,{50,0,0}));
    std::string err;
    const auto hash=state_hash(c.field->state());
    CHECK_MSG(c.reload(err),err);
    auto& s=c.field->state();
    CHECK(state_hash(s)==hash && !c.have(item::Meat));
    CHECK(s.companion(42)==AnimalKind::GrayWolf && s.companion(43)==AnimalKind::Wolf && s.breeds.size()==1);
    Wildlife again(200);
    again.populate(c.world,s,5,{50,0,0},{0,0,-1},70);
    for (auto& a:again.animals()) if (a.key==42) CHECK(a.kind==AnimalKind::GrayWolf);
    CHECK(c.field->lose_wolf(42,{51,0,0}));
    CHECK_MSG(c.reload(err),err);
    CHECK(c.field->state().dead.at(42).kind==AnimalKind::GrayWolf && c.field->state().breeds.empty());
    CHECK(!c.field->record_kill(60,AnimalKind(200),{50,0,0}) && c.field->record_kill(60,AnimalKind::Moose,{50,0,0}));
}

FT_TEST(field_settlements_are_found_far_out_and_leave_room_to_build) {
    Camp c;
    c.goods={{item::Stick,8},{item::Fibre,6},{item::Cord,8},{item::Knife,1}};
    c.start();
    c.world.cover=[](double,double){return Habitat{.3,0,0,0};};
    int found=0;
    for (int i=0;i<30;++i) found+=c.field->discover({3000.+i*60,0,-2000},0x80000000u|uint32_t(i*4+4000),true);
    auto& s=c.field->state();
    CHECK_MSG(found==30,found);
    CHECK(s.camps.size()==90 && built_camps(s)==0);
    CHECK(!c.field->discover({kTravel+5,0,0},0x80000000u,true));
    std::string err;
    const auto hash=state_hash(s);
    CHECK_MSG(c.reload(err),err);
    CHECK(state_hash(c.field->state())==hash);
    DONE(c.craft(13));
    Order tent{Do::Found};
    tent.site={0,CampKind::Tent,spot({0,0,-2.5}),0};
    DONE(c.act(tent));                    // ninety found tents and chests do not use up the player's own
    CHECK(built_camps(c.field->state())==1);
}

// Every species moves in gaits of its own, in order, and its legs turn over as fast as a real animal of its size
// would at that speed (Alexander's dynamic similarity; MOVEMENT_REALISM_2026-12-15.md). The legs of a bear in a run
// used to turn over half again as fast as a real bear's, and a walking deer's at little more than half.
FT_TEST(field_species_gaits_and_leg_rate_match_their_size) {
    using namespace forge::play;
    const double two_pi = 6.283185307179586;
    auto cycles = [](const Species& s, double v) { return v * steps_per_metre(s, v) / 6.283185307179586; };
    for (const Species& s : all_species()) {
        const AnimalRules& r = s.rules;
        CHECK_MSG(r.walk > 0 && r.walk < r.trot && r.trot < r.run && r.run < r.sprint, s.name);
        CHECK_MSG(r.accel > 0 && r.grip > 0 && r.hip_m > .05 && r.hip_m < 2, s.name);
        // Stride length: about the hip height or a little more at a walk, several hip heights flat out.
        const double walk_stride = two_pi / steps_per_metre(s, r.walk), sprint_stride = two_pi / steps_per_metre(s, r.sprint);
        CHECK_MSG(walk_stride > .6 * r.hip_m && walk_stride < 3 * r.hip_m, s.name);
        CHECK_MSG(sprint_stride > 2 * r.hip_m && sprint_stride < 12 * r.hip_m, s.name);  // a porcupine never gallops
        // Quickening lengthens the stride more than it hurries the legs: the rate rises far less than the speed.
        CHECK_MSG(cycles(s, r.sprint) / cycles(s, r.walk) < .5 * r.sprint / r.walk, s.name);
    }
    // A bear runs with slow, heavy strides, a hare's legs blur, and a moose walks slower than a roe.
    const Species &bear = species(AnimalKind::Bear), &hare = species(AnimalKind::Hare), &moose = species(AnimalKind::Moose),
                  &roe = species(AnimalKind::Roe);
    std::printf("  strides a second: bear at a run %.2f, hare flat out %.2f, moose walking %.2f, roe walking %.2f\n",
                cycles(bear, bear.rules.run), cycles(hare, hare.rules.sprint), cycles(moose, moose.rules.walk), cycles(roe, roe.rules.walk));
    CHECK(cycles(bear, bear.rules.run) > 1.7 && cycles(bear, bear.rules.run) < 2.4);
    CHECK(cycles(hare, hare.rules.sprint) > 4 && cycles(hare, hare.rules.sprint) < 7);
    CHECK(cycles(moose, moose.rules.walk) < cycles(roe, roe.rules.walk));
}

// Aaron, 15 December: hares "hopping around like crazy", animals "chasing or running crazy". Each animal alone on open
// ground, a person walking towards it from 40 m and then standing at 6 m, or standing 18 m off a wolf as it grows
// hungry. Records when it goes, how far, how often it changes its mind, and how long a wolf spends coming at a person.
namespace {
struct Flight { double flushed=-1, ran=0, flight_s=0, turns=0, legs=0, settled=0, chase_s=0, first_chase=-1, peak=0, bound=0; bool added=false; };
Flight watch(AnimalKind kind, uint64_t key, bool approach, int seconds) {
    // Wolves well clear of the landing: within 26 m of it a person counts as safe and is never hunted, which made
    // the first version of this measurement (tag 201) say nothing about wolves. The camp stands
    // where the person is, as in the other wolf tests (a wolf is not added 200 m from the camp; a hare or deer is).
    // On dry land all round: the camp world is open water past x 34 m, which the first runs fled into (tags 201-210).
    const DVec3 at{kind==AnimalKind::Wolf?150.:0.,0,0};
    Camp c;
    c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
    c.start();
    c.stand(kind==AnimalKind::Wolf?at+DVec3{-18,0,0}:DVec3{-200,0,0});
    c.tick();
    Wildlife w(400);
    Flight f;
    if (!w.add(c.world,key,kind,at) || w.animals().empty()) return f;
    f.added=true;
    Disturbance d;
    d.person=at+DVec3{approach?-40.:-18.,0,0};
    double lastYaw=w.animals().front().yaw;
    bool fleeing=false;
    for (int tick=6;tick<=60*seconds;tick+=6) {
        auto& a0=w.animals().front();
        if (approach) {
            const double gap=flat_length(a0.p-d.person);
            d.speed=gap>6?2.0:0;
            if (gap>6) d.person=d.person+flattened(a0.p-d.person)*(2.0*.1/gap);
        }
        w.advance(c.world,*c.field,tick,d,false);
        const auto& a=w.animals().front();
        const double t=tick/60.;
        const bool flee=a.mood==Mood::Flee;
        if (flee && f.flushed<0) f.flushed=flat_length(a.p-d.person);
        if (flee) {
            f.flight_s+=.1, f.ran+=a.speed*.1, f.peak=std::max(f.peak,a.speed);
            if (a.speed>.5) f.bound+=.1*6.283185307179586/steps_per_metre(species(kind),a.speed);  // stride length, time weighted
            if (!fleeing) ++f.legs;
            if (std::abs(std::remainder(a.yaw-lastYaw,6.283185307179586))>.35) ++f.turns;  // over 20 degrees in a tenth of a second
        }
        if (a.mood==Mood::Pursue && a.quarry==0) { f.chase_s+=.1; if (f.first_chase<0) f.first_chase=t; }
        fleeing=flee;
        lastYaw=a.yaw;
        f.settled=flat_length(a.p-d.person);
    }
    return f;
}
}

FT_TEST(field_animal_flight_and_chase_measured) {
    for (auto kind:{AnimalKind::Hare,AnimalKind::Deer}) for (uint64_t key:{101ull,202ull,303ull,404ull}) {
        const auto f=watch(kind,key,true,120);
        CHECK(f.added);
        std::printf("  %-8s %llu: flushed at %5.1f m, %4.1f s in %d flights over %5.1f m, %3.0f sharp turns, ends %5.1f m away\n",
            species(kind).id,(unsigned long long)key,f.flushed,f.flight_s,int(f.legs),f.ran,f.turns,f.settled);
    }
    // Aaron's second note: hares hop "too far too quick", and running or chasing animals move too fast; wolves
    // held up by a river "flew at me". Speeds through each flight, and how far one hop or stride carries.
    for (auto kind:{AnimalKind::Hare,AnimalKind::Deer,AnimalKind::Fox}) {
        const auto f=watch(kind,202,true,120);
        CHECK(f.added);
        std::printf("  %-8s flight: mean %4.1f m/s, peak %4.1f m/s, a stride %4.2f m (%4.1f a second at the mean)\n",species(kind).id,
            f.ran/std::max(.1,f.flight_s),f.peak,f.bound/std::max(.1,f.flight_s),
            f.ran/std::max(.1,f.flight_s)*steps_per_metre(species(kind),f.ran/std::max(.1,f.flight_s))/6.283185307179586);
        // Before pacing (tag 212): hare 8.3 m/s in 1.77 m bounds, deer 7.5 m/s. A walker is outpaced, not outrun flat out.
        if (kind!=AnimalKind::Fox) CHECK_MSG(f.ran/std::max(.1,f.flight_s)<6.5,species(kind).id);
        if (kind==AnimalKind::Hare) CHECK(f.bound/std::max(.1,f.flight_s)<1.5);
    }
    // A wolf 9 m behind a person walking, jogging or sprinting away: how fast it comes and when it reaches them.
    for (double pace:{2.,4.,6.}) {
        Camp c;
        c.world.cover=[](double,double){return Habitat{.45,.05,0,0};};
        c.start();
        c.stand({109,0,0});
        c.tick();
        Wildlife w(400);
        CHECK(w.add(c.world,77,AnimalKind::Wolf,{100,0,0}));
        if (w.animals().empty()) continue;
        Disturbance d;
        d.person={109,0,0};
        d.speed=pace;
        double chase=0,ran=0,peak=0,reached=-1;
        for (int tick=6;tick<=60*30 && reached<0;tick+=6) {
            d.person.x+=pace*.1;
            w.advance(c.world,*c.field,tick,d,false);
            const auto& a=w.animals().front();
            if (a.mood==Mood::Pursue) chase+=.1,ran+=a.speed*.1,peak=std::max(peak,a.speed);
            if (flat_length(a.p-d.person)<1.5) reached=tick/60.;
        }
        std::printf("  wolf after a person at %.0f m/s: chases %4.1f s at a mean %4.1f m/s, peak %4.1f, reaches them after %5.1f s\n",
            pace,chase,ran/std::max(.1,chase),peak,reached);
        // It still comes, and reaches a walker, but at a run (was 11.4 m/s flat out at tag 212).
        if (pace<3) CHECK_MSG(reached>0 && peak<9,peak);
    }
    for (uint64_t key:{11ull,22ull,33ull,44ull,55ull,66ull}) {
        const auto f=watch(AnimalKind::Wolf,key,false,600);
        CHECK(f.added);
        std::printf("  wolf %llu, person standing 18 m off for 10 min: comes at them for %5.1f s, first after %5.1f s\n",
            (unsigned long long)key,f.chase_s,f.first_chase);
    }
}
