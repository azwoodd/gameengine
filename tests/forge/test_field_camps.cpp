#include "FieldCamp.hpp"
#include "forge/gameplay/LandingCabin.hpp"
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

// Aaron, 15 December: a log too heavy to carry, dragged where it is wanted, is walked up and stood in the ground as a
// post that stays up. Laid flat it still has to be lifted, and one that cannot be lifted by either end is refused.
FT_TEST(field_a_heavy_log_is_raised_upright_as_a_post) {
    FieldRules rules;
    rules.freight=true;
    Camp c(rules);
    c.goods={{item::Saw,1}};
    c.start();
    auto stem=c.stem(991,{-1,0,0},170,10'000);
    stem.branches_cm3=0;
    c.stand({0,0,1});
    auto r=c.adopt(stem);
    DONE(r);
    if (r.phase!=Phase::Done) return;
    c.wait(120);
    const Handling h=c.field->handle(c.field->state().logs.at(r.made));
    CHECK_MSG(h.grip==Grip::Drag,h.mass_kg<<" kg");
    const DVec3 mid=c.middle(r.made);
    c.stand(mid+DVec3{0,0,.8});
    Order flat{Do::Place};
    flat.target=r.made, flat.at=mid+DVec3{0,.4,1.6}, flat.dir={1,0,0};
    DENIED(c.act(flat),Deny::NoFit);
    Order post{Do::Place};
    post.target=r.made, post.at={mid.x,0,mid.z+1.7}, post.dir={0,1,0};
    DONE(c.act(post));
    CHECK(c.field->state().members.contains(r.made) && !c.field->state().logs.contains(r.made));
    if (!c.field->state().members.contains(r.made)) return;
    const auto& m=c.field->state().members.at(r.made);
    CHECK_MSG(metres(m.a).y<-.05 && metres(m.b).y>2.4,metres(m.a).y<<" to "<<metres(m.b).y);
    revisit(c);
    CHECK(c.field->state().members.contains(r.made));
    auto big=c.stem(992,{-1,0,-9},320,15'000);
    big.branches_cm3=0;
    c.stand({0,0,-8});
    auto heavy=c.adopt(big);
    DONE(heavy);
    if (heavy.phase!=Phase::Done) return;
    c.wait(120);
    c.stand(c.middle(heavy.made)+DVec3{0,0,.9});
    post.target=heavy.made, post.at=c.middle(heavy.made)+DVec3{0,0,1.8}, post.at.y=0;
    DENIED(c.act(post),Deny::TooHeavy);
}

// Aaron's saw bench (15 December): set out, fitted with timber and nailed like the chest. A finished bench is fed like
// a sash mill: a log with one end resting on its in-feed, in line with it, goes through the saw frame and comes out past
// the far end as many cabin beams as it yields, with no hand saw and in a quarter of the strokes. What it makes is an
// ordinary Mill change, so the wood balances and the camp and pieces come back from the save.
FT_TEST(field_camps_niagara_single_cabin_is_local_and_persistent) {
    Camp c;
    CHECK(!c.field->discover({0,0,-12},kLandingCabin,false));
    c.cfg.landing=LocalFrame::at_geodetic(43.094823*kPi/180,-79.036943*kPi/180,0);
    c.start();
    CHECK(!c.field->discover({0,0,-4},kLandingCabin,false));
    CHECK(!c.field->discover({0,0,-12},kLandingCabin,true));
    CHECK(c.field->discover({0,0,-12},kLandingCabin,false));
    const auto& s=c.field->state();
    CHECK(s.camps.size()==1 && !built_camps(s) && s.ground.empty() && s.crops.empty());
    const auto& hut=s.camps.at(kLandingCabin);
    CHECK(hut.complete() && sheltered_by(hut,{0,0,-12}) && !sheltered_by(hut,{0,0,-9.6}));
    CHECK(in_camp(hut.plan,{0,0,-9.6}));
    revisit(c);
    CHECK(!c.field->discover({0,0,-22},kLandingCabin,false));
    CHECK(c.field->state().camps.size()==1);
}

FT_TEST(field_camps_saw_bench_accepts_a_carried_round) {
    Camp c;
    c.goods={{item::Hammer,1},{item::Saw,1},{item::Nail,8},{item::Stick,1}};
    c.start();
    DONE(c.act(plan(CampKind::Bench)));
    auto stem=c.stem(888,{-1,0,.8},260,3400);
    stem.branches_cm3=0;
    auto r=c.adopt(stem);
    DONE(r);
    c.wait(240);
    auto supply=work(Do::Supply,1);
    supply.target=r.made;
    DONE(c.act(supply));
    CHECK(!c.field->state().camps.at(1).need_wood());
    DONE(c.act(work(Do::Raise,1)));
    CHECK(c.field->state().camps.at(1).complete() && !c.have(item::Nail));
    CHECK(!sheltered_by(c.field->state().camps.at(1),{0,.5,-2.5}));

    auto pole=c.stem(890,{-1,0,1},180,4000);
    pole.branches_cm3=0;
    auto got=c.adopt(pole);
    DONE(got);
    c.wait(240);
    auto small=c.cut(got.made,600);
    DONE(small);
    c.wait(240);
    DONE(c.act(Do::Shoulder,small.made));
    auto feed=work(Do::PutDown,1);
    feed.target=small.made;
    c.stand({0,0,6});
    DENIED(c.act(feed),Deny::TooFar);
    c.stand({1,0,-2});
    auto plain=feed;
    plain.site.id=0;
    plain.at={0,0,-2};
    DENIED(c.act(plain),Deny::BadSite);
    DONE(c.act(feed));
    c.wait(120);
    revisit(c);
    const auto& state=c.field->state();
    const auto& on=state.logs.at(small.made);
    CHECK(feeding_bench(state,on)==&state.camps.at(1));
    CHECK(on.a.y>620 && on.b.y>620);
    auto mill=work(Do::Mill,1);
    mill.target=small.made;
    CHECK(c.field->preview(mill).ok());
}

FT_TEST(field_camps_saw_bench_cuts_a_log_into_beams) {
    Camp c;
    c.goods={{item::Hammer,1},{item::Saw,1},{item::Nail,8},{item::Stick,1}};
    c.start();
    DONE(c.act(plan(CampKind::Bench)));
    auto stem=c.stem(888,{-1,0,.8},260,3400);
    stem.branches_cm3=0;
    auto r=c.adopt(stem);
    DONE(r);
    c.wait(240);
    auto supply=work(Do::Supply,1);
    supply.target=r.made;
    DONE(c.act(supply));
    CHECK(!c.field->state().camps.at(1).need_wood());
    DONE(c.act(work(Do::Raise,1)));
    CHECK(c.field->state().camps.at(1).complete() && !c.have(item::Nail));
    CHECK(!sheltered_by(c.field->state().camps.at(1),{0,.5,-2.5}));

    auto log=c.stem(889,{0,0,-1.6},360,15'000);  // a tall trunk, so a 2.4 m length is thick at both ends
    log.branches_cm3=0;
    log.tip=log.butt+DVec3{0,0,log.timber.length_mm*.001};  // the butt on the in-feed of the bench, running back out in line
    auto got=c.adopt(log);
    DONE(got);
    c.wait(240);
    const auto length=c.cut(got.made,2400);
    DONE(length);
    c.wait(240);
    Order cut{Do::Mill};
    cut.target=length.made;
    cut.mm[0]=1500, cut.mm[1]=cut.mm[2]=100;
    cut.count=0;  // as many as it yields
    const auto hand=c.field->preview(cut);
    cut.site.id=1;
    const auto bench=c.field->preview(cut);
    CHECK_MSG(hand.deny==Deny::None && bench.deny==Deny::None && bench.strokes>0 && bench.strokes*3<hand.strokes,
              hand.text << " / " << bench.text << " strokes " << hand.strokes << " by hand, " << bench.strokes << " at the bench");
    DONE(c.act(Do::Drop,0,item::Saw,1));
    cut.site.id=0;
    DENIED(c.act(cut),Deny::NeedsTool);
    cut.site.id=1;
    DONE(c.act(cut));
    int beams=0;
    for (const auto& [id,l]:c.field->state().logs)
        beams+=l.timber.shape==Shape::Sawn && l.timber.length_mm==1500 && l.timber.a_mm==100 && l.timber.b_mm==100;
    CHECK_MSG(beams>=2,beams);
    CHECK(bench.mill_count==beams && bench.mill_length_mm==1500);
    for (const auto& [id,l]:c.field->state().logs)  // out past the saw frame end, which is at z -3.82
        if (l.timber.shape==Shape::Sawn && l.timber.a_mm==100) CHECK_MSG((metres(l.a).z+metres(l.b).z)*.5<-3.7,metres(l.a).z);
    std::printf("    saw bench: %d strokes by hand, %d at the bench, %d beams of 1.5 m\n",int(hand.strokes),int(bench.strokes),beams);
    // Lying beside the bench is not on it.
    auto aside=c.stem(890,{1.2,0,-3.4},360,15'000);
    aside.branches_cm3=0;
    aside.tip=aside.butt+DVec3{0,0,aside.timber.length_mm*.001};
    const auto beside=c.adopt(aside);
    DONE(beside);
    c.wait(240);
    Order off=cut;
    off.target=beside.made;
    CHECK(c.field->preview(off).deny==Deny::BadSite);
    CHECK(c.wood_balances());
    revisit(c);
    CHECK(c.field->state().camps.at(1).plan.kind==CampKind::Bench && c.field->state().camps.at(1).complete());
}
