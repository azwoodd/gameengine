#include "FieldCamp.hpp"
using namespace fieldfx;

namespace {
Order plan(CampKind kind) {
    Order o{Do::Found};
    o.site={0,kind,spot({0,0,-2.5}),0};
    return o;
}
Order work(Do what, uint32_t id) {
    Order o{what};
    o.site.id=id;
    return o;
}
void revisit(Camp& c) {
    std::string err;
    const auto hash=state_hash(c.field->state());
    CHECK_MSG(c.reload(err),err);
    CHECK(hash==state_hash(c.field->state()));
    CHECK(c.wood_balances());
}
} // namespace

FT_TEST(field_camps_cloth_and_four_pegs_required_for_shelter) {
    Camp c;
    c.goods={{item::Stick,8},{item::Fibre,6},{item::Cord,8},{item::Knife,1}};
    c.start();
    DONE(c.craft(13));
    DONE(c.act(plan(CampKind::Tent)));
    auto finish=work(Do::Raise,1);
    DONE(c.act(finish));
    CHECK(c.act(finish).phase==Phase::Refused);
    CHECK(!sheltered_by(c.field->state().camps.at(1),{0,0,-2}));
    revisit(c);
    DONE(c.craft(14));
    DONE(c.act(finish));
    CHECK(!c.have(item::Peg) && !c.have(item::Cord) && !c.have(item::Cloth));
    CHECK(sheltered_by(c.field->state().camps.at(1),{0,0,-2}));
    CHECK(c.act(plan(CampKind::Cabin)).phase==Phase::Refused);
    revisit(c);
    c.give({{item::Stone,39}});
    DENIED(c.act(work(Do::PackCamp,1)),Deny::PackFull);
    CHECK(!c.have(item::Cloth) && c.field->state().camps.at(1).complete());
    c.give({{item::Stone,-39}});
    c.store_works=false;
    CHECK(c.act(work(Do::PackCamp,1)).deny==Deny::NotSaved);
    CHECK(!c.have(item::Cloth) && c.field->state().camps.at(1).complete());
    c.store_works=true;
    DONE(c.act(work(Do::PackCamp,1)));
    CHECK(c.act(work(Do::PackCamp,1)).phase==Phase::Refused);
    CHECK(c.have(item::Cloth)==1 && c.have(item::Peg)==4 && c.have(item::Cord)==6);
    CHECK(c.field->state().camps.empty());
    revisit(c);
}

FT_TEST(field_camps_blocked_preview_mines_once_and_makes_nails) {
    Camp c;
    c.goods={{item::Pick,1},{item::Stick,7},{item::Hammer,1},{item::Firewood,1}};
    c.start();
    Spot rock{0,300,-1450};
    while (mineral(rock)!=item::Iron) ++rock.x;
    c.world.rocks.push_back({9,metres(rock),.55});
    CHECK(!c.field->preview(plan(CampKind::Tent)).ok());
    Order o{Do::Quarry};
    o.site.at=rock;
    c.store_works=false;
    CHECK(c.act(o).deny==Deny::NotSaved);
    CHECK(!c.have(item::Iron));
    c.store_works=true;
    DONE(c.act(o));
    CHECK(c.have(item::Iron)==2);
    revisit(c);
    CHECK(c.act(o).phase==Phase::Refused);
    DONE(c.craft(15));
    CHECK(c.have(item::Nail)==32);
    revisit(c);
}

FT_TEST(field_camps_nail_a_cabin_and_open_its_door) {
    FieldRules rules;
    rules.freight=true;
    Camp c(rules);
    c.goods={{item::Hammer,1},{item::Saw,1},{item::Stick,1}};
    c.start();
    DONE(c.act(Do::Collect,0,item::Nail));
    DONE(c.act(plan(CampKind::Cabin)));
    auto supply=work(Do::Supply,1);
    auto stem=c.stem(777,{-1,0,.8},600,3400);
    stem.branches_cm3=0;
    auto r=c.adopt(stem);
    DONE(r);
    c.wait(240);
    supply.target=r.made;
    DONE(c.act(supply));
    CHECK(!c.field->state().logs.count(r.made));
    CHECK(c.act(supply).phase==Phase::Refused);
    revisit(c);
    for (int i=0;i<3;++i) DONE(c.act(work(Do::Raise,1)));
    CHECK(c.have(item::Nail)==8);
    CHECK(sheltered_by(c.field->state().camps.at(1),{0,0,-2}));
    DONE(c.act(work(Do::Door,1)));
    revisit(c);
    CHECK(c.field->state().camps.at(1).open);
}

FT_TEST(field_camps_chest_transfers_checked_across_visits) {
    Camp c;
    c.goods={{item::Hammer,1},{item::Saw,1},{item::Stick,4},{item::Nail,6}};
    c.start();
    auto site=plan(CampKind::Chest);
    site.site.at.z=-1400;
    DONE(c.act(site));
    auto supply=work(Do::Supply,1);
    auto stem=c.stem(888,{-1,0,.8},260,3400);
    stem.branches_cm3=0;
    auto r=c.adopt(stem);
    DONE(r);
    c.wait(240);
    supply.target=r.made;
    DONE(c.act(supply));
    DONE(c.act(work(Do::Raise,1)));
    auto put=work(Do::Store,1);
    put.item=item::Stick; put.count=3;
    DONE(c.act(put));
    CHECK(c.act(put).phase==Phase::Refused);
    CHECK(!c.have(item::Stick));
    revisit(c);
    CHECK(count_of(c.field->state().camps.at(1).stock,item::Stick)==3);
    put.what=Do::Retrieve;
    DONE(c.act(put));
    CHECK(c.act(put).phase==Phase::Refused);
    CHECK(c.have(item::Stick)==3);
    revisit(c);
    c.saved.back().pack.front().count=4;
    std::string err;
    CHECK(!c.reload(err));
}

FT_TEST(field_camps_round_contact_cannot_launch_short_slice) {
    Camp c;
    LogBody left;
    left.a={-.10,.285,0}; left.b={.10,.28,0};
    left.ra=.285; left.rb=.28; left.mass_kg=42;
    auto right=left, top=left;
    right.a.z=right.b.z=.575;
    top.a.z=top.b.z=.2875;
    top.a.y=.770;
    top.b.y=.754;
    Rope none;
    for (int i=0;i<240;++i) {
        haul(c.world,{},top,none,{},1.,false,{left,right});
        CHECK(top.a.y<.81 && top.b.y<.81);
        CHECK(length(top.va)<.5 && length(top.vb)<.5);
    }
}

FT_TEST(field_camps_running_moves_a_free_round) {
    Camp c;
    auto stem=c.stem(902,{-1,0,0},190,3400);
    stem.branches_cm3=0;
    c.stand({-.6,0,1});
    auto r=c.adopt(stem);
    DONE(r);
    c.wait(180);
    c.give({{item::Saw,1}});
    auto section=c.cut(r.made,450);
    DONE(section);
    c.wait(180);
    auto p=c.middle(section.made);
    c.stand(p+DVec3{0,0,.59});
    c.tick();
    c.stand(p+DVec3{0,0,.50});
    c.who.exertion=Exertion::Run;
    c.tick();
    c.wait(240);
    CHECK(c.middle(section.made).z<p.z-.08);
    CHECK(c.wood_balances());
}

FT_TEST(field_camps_nail_a_rail_without_spending_or_recovering_cord) {
    Camp c;
    c.goods={{item::Hammer,1},{item::Nail,6},{item::Saw,1}};
    c.start();
    auto stem=c.stem(981,{-1,0,0},140,5200);
    stem.branches_cm3=0;
    c.stand({0,0,1});
    auto r=c.adopt(stem);
    DONE(r);
    c.wait(120);
    c.stand({1.5,0,.8});
    auto rail=c.cut(r.made,2500);
    DONE(rail);
    if (rail.phase!=Phase::Done) return;
    c.wait(120);
    c.world.tree(902,6,12,.2);
    c.world.tree(903,6,14,.2);
    c.stand({7,0,12});
    Order o{Do::Place};
    o.item=item::Nail;
    o.target=rail.made;
    o.at={6.3,1.5,11.8};
    o.dir={0,0,1};
    c.stand(c.middle(rail.made)+DVec3{0,0,.6});
    DONE(c.act(Do::Shoulder,rail.made));
    c.stand({7,0,12});
    DONE(c.act(o));
    CHECK(c.have(item::Nail)==2);
    revisit(c);
    DONE(c.act(Do::Remove,rail.made));
    CHECK(!c.have(item::Cord) && c.have(item::Nail)==2);
}
