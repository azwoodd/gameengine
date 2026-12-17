// The field authority on timber: cutting a tree down to pack size, dragging, hanging trees and building.
#include "FieldCamp.hpp"

using namespace fieldfx;

FT_TEST(field_tree_is_worked_down_to_pieces_that_fit_the_pack) {
    Camp c;
    c.stand({1, 0, .9});
    c.tick();
    const StemFact stem = c.stem(77, {0, 0, 0});
    CHECK(stem.timber.length_mm > 9000);
    const Report felled = c.adopt(stem);
    CHECK_MSG(felled.phase == Phase::Done && felled.made, said(felled));
    if (!felled.made) return;
    const uint32_t tree = felled.made;
    CHECK(c.adopt(stem).phase == Phase::Refused && c.field->state().logs.size() == 1);  // only once
    DENIED(c.act(Do::Limb, tree), Deny::NeedsTool);
    c.tools();
    DENIED(c.act(Do::PackLog, tree), Deny::NotLimbed);
    DONE(c.act(Do::Limb, tree));
    CHECK(c.wood_balances() && c.field->state().piles.size() == 1);
    c.wait(120);
    DENIED(c.act(Do::PackLog, tree), Deny::TooLong);
    DENIED(c.act(Do::Shoulder, tree), Deny::TooHeavy);
    DENIED(c.act(Do::Split, tree), Deny::TooLong);
    DENIED(c.cut(tree, 50), Deny::TooSmall);
    const Report first = c.cut(tree, 600);
    CHECK_MSG(first.phase == Phase::Done && c.field->state().logs.size() == 2 && c.wood_balances(), said(first));
    if (!first.made) return;
    const uint32_t round = first.made, rest = first.made + 1;
    c.wait(200);
    const int32_t len = c.wood(rest).timber.length_mm;
    CHECK(c.wood(round).timber.length_mm == 600 && len == stem.timber.length_mm - 604);
    DENIED(c.act(Do::PackLog, round), Deny::PackFull);  // 60 cm of a thick butt is still more than a pack holds
    DONE(c.act(Do::Split, round));
    CHECK(c.wood_balances());
    const auto piles = c.field->state().piles;
    for (const auto& [id, p] : piles)
        if (count_of(p.stock, item::Firewood)) DONE(c.act(Do::Take, id, item::Firewood, 5));
    CHECK(c.have(item::Firewood) == 5);

    // The thin top gives poles: one short enough for the pack, one to carry on the shoulder.
    c.walk_to(metres(c.wood(rest).b) + DVec3{-1, 0, .6}, .1);
    const Report top = c.cut(rest, len - 604);
    DONE(top);
    if (!top.made) return;
    c.wait(200);
    DONE(c.act(Do::PackLog, top.made + 1));
    CHECK(c.wood(top.made + 1).where == Where::Pack && c.field->view().pack.mass_g > 1600);
    const Report pole = c.cut(top.made, len - 604 - 1804);
    DONE(pole);
    if (!pole.made) return;
    c.wait(200);
    DONE(c.act(Do::Shoulder, pole.made + 1));
    DENIED(c.craft(1), Deny::HandsFull);
    CHECK(c.field->view().shoulder == pole.made + 1 && c.field->view().pace < 1);
    c.walk_to(c.who.feet + DVec3{0, 0, 8}, .1);
    DONE(c.at(Do::PutDown, c.who.feet + DVec3{0, 0, 1}, {1, 0, 0}, pole.made + 1));
    c.wait(300);
    CHECK(metres(c.wood(pole.made + 1).a).z > 8 && c.wood_balances() && c.field->fault().empty());

    CHECK(c.field->save());
    const uint64_t h = c.field->hash();
    std::string err;
    CHECK_MSG(c.reload(err) && c.field->hash() == h, err);
    CHECK(c.adopt(stem).phase == Phase::Refused);
}

FT_TEST(field_tree_may_land_while_something_is_being_made) {
    Camp c;
    c.goods = {{item::Fibre, 2}};
    c.start();
    Order o;
    o.what = Do::Craft, o.recipe = 1, o.request = c.field->next_request();
    c.tick({o});
    c.wait(50);
    DONE(c.adopt(c.stem(4, {3, 0, 0})));
    c.wait(300);
    CHECK(c.have(item::Cord) == 4 && c.field->state().logs.size() == 1 && c.field->fault().empty());
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err) && c.have(item::Cord) == 4, err);
}

FT_TEST(field_loose_crossing_reloads_then_falls_when_lifted_from_below) {
    FieldRules rules;
    rules.freight=true;
    Camp c(rules);
    c.tools();
    c.stand({1,0,1});
    auto stem=c.stem(992,{0,0,0},140,9000);
    stem.branches_cm3=0;
    const auto tree=c.adopt(stem);
    DONE(tree);
    const auto low=c.cut(tree.made,1100);
    DONE(low);
    if (!low.made) return;
    c.wait(180);
    const auto high=c.cut(low.made+1,1100);
    DONE(high);
    if (!high.made) return;
    c.wait(180);
    DONE(c.act(Do::Shoulder,high.made));
    DONE(c.at(Do::PutDown,c.middle(low.made),{0,0,1},high.made));
    // Leaving immediately takes the same contacts into account as a live tick.
    CHECK(c.field->save());
    const auto y=c.middle(high.made).y;
    CHECK(y>c.middle(low.made).y+.13 && c.wood_balances());
    std::string err;
    CHECK_MSG(c.reload(err) && c.middle(high.made).y==y,err);
    DONE(c.act(Do::Shoulder,low.made));
    c.wait(180);
    CHECK(c.middle(high.made).y<y-.10 && c.wood_balances());
    CHECK_MSG(c.field->save() && c.reload(err) && c.field->view().shoulder==low.made,err);
}

FT_TEST(field_log_is_dragged_by_rope_and_stays_where_it_stops) {
    Camp c;
    c.tools();
    c.stand({0, 0, 1});
    const Report t = c.adopt(c.stem(5, {0, 0, 0}, 160, 9000));
    DONE(t);
    DONE(c.act(Do::Limb, t.made));
    c.wait(100);
    Order tie;
    tie.what = Do::Tie, tie.target = t.made, tie.mm[0] = 3000;
    DENIED(c.act(tie), Deny::Missing);
    c.give({{item::Rope, 1}});
    DONE(c.act(tie));
    CHECK(c.field->view().rope.tied && c.field->view().rope.path.size() == 2);
    const size_t before = c.saved.size();
    c.walk_to({-14, 0, 1}, .2);
    CHECK(c.field->view().rope.tied && c.field->view().rope.tension_n > 0);
    const double live = c.field->moving().empty() ? 0 : c.field->moving()[0].second.a.x;
    CHECK_MSG(live < -9 && metres(c.wood(t.made).a).x > -1, "live " << live);  // not saved while it moves
    c.wait(120);
    const DVec3 butt = metres(c.wood(t.made).a);
    CHECK_MSG(butt.x < -9 && c.saved.size() > before, butt.x);
    DONE(c.act(Do::Untie));
    c.wait(200);
    CHECK(c.field->moving().empty() && c.wood_balances());
    c.give({{item::Rope, -1}});
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err) && length(metres(c.wood(t.made).a) - butt) < .3, err);

    c.give({{item::Rope, 1}});  // the rope slips when the person is simply gone
    c.stand(butt + DVec3{0, 0, 1});
    c.tick();
    DONE(c.act(tie));
    c.stand({80, 0, 0});
    const auto r = c.tick();
    CHECK(!c.field->view().rope.tied && !r.empty() && r.back().phase == Phase::Note);

    // Left in motion and closed: save() lays it to rest, and nothing is doubled.
    c.stand(butt + DVec3{0, 0, 1});
    c.wait(60);
    DONE(c.act(tie));
    c.walk_to(c.who.feet + DVec3{-6, 0, 0}, .1);
    CHECK(!c.field->moving().empty() && c.field->save() && c.field->moving().empty() && !c.field->unsaved());
    CHECK(c.field->state().logs.size() == 1 && c.wood_balances());
}

FT_TEST(field_hanging_tree_is_freed_in_every_way_and_survives_a_reload) {
    for (int way = 0; way < 4; ++way) {
        Camp c;
        c.tools();
        c.world.tree(900, 5, 0, .3);
        const bool pull = way == 1;  // one person cannot shift the big one
        StemFact s = c.stem(78, {0, 0, 0}, pull ? 200 : 300, pull ? 11'000 : 14'000);
        s.butt = {0, .3, 0};
        const Fall f = fell_tree(c.world, {pull ? 10.7 : 13.7, s.timber.a_mm * .0005, 2.6, 5, pull ? 150. : 400.}, {}, s.butt, {1, 0, 0});
        CHECK(f.end == FallEnd::Lodged && f.holder == 900);
        s.tip = f.rest.butt + f.rest.axis * (s.timber.length_mm * .001);
        s.holder = f.holder, s.held_at = f.held_at;
        c.stand({-1, 0, .5});
        const Report r = c.adopt(s);
        CHECK_MSG(r.phase == Phase::Done, said(r));
        if (!r.made) return;
        c.wait(5);
        CHECK(c.wood(r.made).where == Where::Hung);
        DENIED(c.act(Do::Limb, r.made), Deny::Blocked);
        std::string err;
        if (way == 0) {  // the tree that holds it is felled
            c.give({{item::Rope, 1}});
            DENIED(c.act(Do::Pull, r.made), Deny::TooHeavy);
            c.give({{item::Rope, -1}});
            c.world.cut(900);
            c.field->support_changed();
            c.wait(2);
        } else if (way == 1) {  // pulled back with a rope
            DENIED(c.act(Do::Pull, r.made), Deny::Missing);
            c.give({{item::Rope, 1}});
            int pulls = 0;
            for (bool ok = true; ok && pulls < 30 && c.wood(r.made).where == Where::Hung; ++pulls) {
                c.walk_to(metres(c.wood(r.made).a) + DVec3{-1, 0, .5}, .2);
                const Report p = c.act(Do::Pull, r.made);
                CHECK_MSG(p.phase == Phase::Done, said(p));
                ok = p.phase == Phase::Done;
            }
            CHECK(pulls > 1);
            c.give({{item::Rope, -1}});
        } else if (way == 2) {  // shortened from the butt until it drops
            for (int i = 0; i < 12; ++i) {
                const auto& logs = c.field->state().logs;
                const auto hung = std::find_if(logs.begin(), logs.end(), [](const auto& l) { return l.second.where == Where::Hung; });
                if (hung == logs.end()) break;
                const uint32_t id = hung->first;
                c.walk_to(metres(hung->second.a) + DVec3{-1, 0, .5}, .2);
                const Report p = c.cut(id, 1200);
                CHECK_MSG(p.phase == Phase::Done, said(p));
                if (p.phase != Phase::Done) break;
            }
            CHECK(c.field->state().logs.size() > 2);
        } else {  // saved while it hangs. The holder is gone when the game is opened again.
            CHECK_MSG(c.reload(err) && c.wood(r.made).where == Where::Hung, err);
            c.world.cut(900);
            c.world.loaded = [](double, double) { return false; };  // its tile is not there yet, which is no reason to fall
            c.wait(100);
            CHECK(c.wood(r.made).where == Where::Hung);
            c.world.loaded = [](double, double) { return true; };
            c.wait(61);
        }
        for (const auto& [id, l] : c.field->state().logs) CHECK_MSG(l.where == Where::Ground, "way " << way);
        CHECK(c.field->last_fall() && c.field->last_fall()->end == FallEnd::Ground && !c.field->last_fall()->track.empty());
        CHECK(c.wood_balances() && c.field->fault().empty());
        CHECK_MSG(c.field->save() && c.reload(err), err);
    }
}

FT_TEST(field_building_takes_real_pieces_and_falls_without_its_supports) {
    Camp c;
    c.goods = {{item::Cord, 40}};
    c.start();
    c.tools();
    c.stand({1, 0, 1});
    const Report t = c.adopt(c.stem(6, {0, 0, 0}, 420, 18'000));
    DONE(t);
    DONE(c.act(Do::Limb, t.made));
    c.wait(200);
    struct Lot { uint32_t made, rest; };
    auto mill = [&](uint32_t log, int32_t mm, int32_t n, int32_t length) {  // cut a length off the butt and saw it to size
        c.walk_to(metres(c.wood(log).a) + DVec3{1, 0, 1}, .2);
        const Report cut = c.cut(log, length);
        CHECK_MSG(cut.phase == Phase::Done, said(cut));
        c.wait(300);
        Order o;
        o.what = Do::Mill, o.target = cut.made, o.count = n, o.mm[0] = mm, o.mm[1] = 100, o.mm[2] = 100;
        const Report r = c.act(o);
        CHECK_MSG(r.phase == Phase::Done && c.wood_balances(), said(r));
        c.wait(60);
        return Lot{r.made, cut.made + 1};
    };
    const Lot posts = mill(t.made, 2400, 2, 2500);
    const Lot beam = mill(posts.rest, 2500, 1, 2600);
    if (!posts.made || !beam.made) return;
    const DVec3 site{6, 0, 6};
    auto build = [&](uint32_t id, const DVec3& at, const DVec3& dir) {
        if (c.wood(id).where == Where::Ground) {
            c.walk_to(c.middle(id) + DVec3{0, 0, .8}, .2);
            const Report up = c.act(Do::Shoulder, id);
            CHECK_MSG(up.phase == Phase::Done, said(up));
        }
        c.walk_to(at + DVec3{1, 0, 0}, .2);
        Order o{Do::Place};
        o.at=at; o.dir=dir; o.target=id;
        if (dir.y==1) o.force=true;
        if (id==beam.made && c.field->state().members.contains(posts.made+1) &&
            c.field->state().members.contains(posts.made)) {
            o.posts[0]=posts.made;
            o.posts[1]=posts.made;
            CHECK(c.field->preview(o).deny==Deny::NoFit);
            o.posts[1]=posts.made+1;
        }
        return c.act(o);
    };
    DONE(build(posts.made, site, {0, 1, 0}));
    const Placement ghost = c.field->preview_place(beam.made, site + DVec3{0, 2.1, 0}, {0, 0, -1});
    CHECK(!ghost.fits && ghost.why == "It would tip over. Give it a second support");
    DENIED(build(beam.made, site + DVec3{0, 2.1, 0}, {0, 0, -1}), Deny::NoFit);
    DONE(c.at(Do::PutDown, c.who.feet + DVec3{1, 0, 0}, {0, 0, 1}, beam.made));
    c.wait(60);
    DONE(build(posts.made + 1, site + DVec3{0, 0, -2.4}, {0, 1, 0}));
    DONE(build(beam.made, site + DVec3{0, 2.1, .05}, {0, 0, -1}));
    CHECK(c.field->state().members.size() == 3 && c.have(item::Cord) == 36 && c.wood_balances());
    c.walk_to(site + DVec3{1, 0, 0}, .2);
    c.wait(3700);
    CHECK(c.field->state().unsecured.contains(posts.made));
    c.field->nudge_frame(site+DVec3{0,1,0},.42);
    c.tick();
    CHECK(c.field->state().members.size()==3);
    DENIED(c.act(Do::Remove, posts.made), Deny::HoldsOthers);
    Order force;
    force.what = Do::Remove, force.target = posts.made, force.force = true;
    DONE(c.act(force));
    CHECK(c.field->state().members.size() == 1 && c.have(item::Cord) == 40 && c.wood_balances());
    c.wait(200);
    for (const auto& [id, l] : c.field->state().logs) CHECK(l.where == Where::Ground && metres(l.a).y < .5);

    // A rail lashed between two living trees comes down when one of them is felled.
    c.world.tree(902, 6, 12, .2);
    c.world.tree(903, 6, 14, .2);
    DONE(build(beam.made, {6.3, 1.5, 11.8}, {0, 0, 1}));
    c.world.tree(904, 8.5, 12.7, .2);
    DONE(build(posts.made, {6.2, 1.6, 13}, {1, 0, 0}));  // and a piece from that rail to a third tree
    c.wait(60);
    CHECK(c.field->state().members.size() == 3);
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err) && c.field->state().members.size() == 3, err);
    const auto trees = c.world.trees;
    c.world.trees.clear(), c.world.loaded = [](double, double) { return false; };  // the first steps run before the trees are loaded
    c.wait(100);
    CHECK(c.field->state().members.size() == 3);
    c.world.trees = {trees.back()}, c.world.loaded = [](double x, double) { return x > 7; };  // only the far end is loaded
    c.wait(100);
    CHECK(c.field->state().members.size() == 3);
    c.world.trees = trees, c.world.loaded = [](double, double) { return true; };
    c.wait(61);
    CHECK_MSG(c.field->state().members.size() == 3 && c.field->save() && c.reload(err), err);
    c.world.cut(903);  // felled while the field was not loaded: found on the first step
    c.wait(2);
    CHECK(c.field->state().members.size() == 1 && c.wood_balances() && c.field->fault().empty());
    c.wait(200);
    CHECK(c.field->save());
    const uint64_t h = c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash() == h, err);
}

FT_TEST(field_split_and_haul_half_logs_and_lashed_boards) {
    FieldRules rules;
    rules.loan_rope=true;
    Camp c(rules);
    c.tools();
    DONE(c.act(Do::Collect,0,item::Rope));
    DONE(c.act(Do::ReturnTool,0,item::Saw));
    CHECK(!c.have(item::Saw));
    DONE(c.act(Do::Collect,0,item::Saw));
    c.stand({0,0,1});
    auto whole=c.adopt(c.stem(981,{0,0,0},410,15000));
    DONE(whole);
    DONE(c.act(Do::Limb,whole.made));
    c.wait(120);
    auto cut=c.cut(whole.made,2400);
    DONE(cut);
    if (!cut.made) return;
    c.wait(150);
    auto halves=c.act(Do::Halve,cut.made);
    DONE(halves);
    if (!halves.made) return;
    CHECK(c.wood(halves.made).timber.shape==Shape::HalfRound && c.wood_balances());
    DONE(c.act(Do::Tie,halves.made));
    DENIED(c.act(Do::ReturnTool,0,item::Rope),Deny::HandsFull);
    c.walk_to({-7,0,1},.3);
    DONE(c.act(Do::Untie));
    c.wait(240);
    CHECK(metres(c.wood(halves.made).a).x<-2);
    uint32_t top=cut.made+1;
    c.stand(metres(c.wood(top).a)+DVec3{0,0,1});
    auto blank=c.cut(top,2200);
    DONE(blank);
    c.wait(180);
    Order mill{Do::Mill};
    mill.target=blank.made;
    mill.count=4;
    mill.mm[0]=2100; mill.mm[1]=90; mill.mm[2]=32;
    auto sawn=c.act(mill);
    DONE(sawn);
    if (!sawn.made) return;
    c.wait(60);
    DONE(c.act(Do::Tie,sawn.made,0,4));
    auto line=c.field->view().rope;
    CHECK(line.load.size()==4 && line.mass_kg>18 && c.field->moving().size()==4);
    DENIED(c.act(Do::Shoulder,sawn.made+1),Deny::Blocked);
    // Contact can let the load coast into slack on the final step.
    const auto peak=c.walk_to({-6,0,1},.2);
    CHECK(peak>0 && c.field->view().rope.tied && c.field->view().rope.slack_m<.15);
    DONE(c.act(Do::Untie));
    c.wait(250);
    for (auto id:line.load) CHECK(metres(c.wood(id).a).x<0);
    DONE(c.act(Do::ReturnTool,0,item::Rope));
    if (line.load.size()!=4) return;
    c.stand(metres(c.wood(line.log).a)+DVec3{0,0,1});
    CHECK(c.field->top_board(c.wood(line.log))==line.load.back());
    DENIED(c.act(Do::Shoulder,line.log),Deny::Blocked);
    DONE(c.act(Do::Shoulder,line.load.back()));
    CHECK(c.field->top_board(c.wood(line.log))==line.load[line.load.size()-2]);
    CHECK(c.wood_balances());
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err) && c.wood_balances(),err);
}

FT_TEST(field_freight_quarters_and_ripping_a_half_log) {
    FieldRules rules;
    rules.freight=true;
    Camp c(rules);
    c.tools();
    c.stand({0,0,1});
    auto whole=c.adopt(c.stem(982,{0,0,0},210,6000));
    DONE(whole);
    DONE(c.act(Do::Limb,whole.made));
    c.wait(180);
    auto cut=c.cut(whole.made,550);
    DONE(cut);
    c.wait(180);
    if (!cut.made) return;
    DENIED(c.act(Do::PackLog,cut.made),Deny::TooHeavy);
    auto halves=c.act(Do::Halve,cut.made);
    DONE(halves);
    if (!halves.made) return;
    DENIED(c.act(Do::PackLog,halves.made),Deny::TooHeavy);
    auto quarters=c.act(Do::Halve,halves.made);
    DONE(quarters);
    if (!quarters.made) return;
    CHECK(c.wood(quarters.made).timber.shape==Shape::QuarterRound);
    DONE(c.act(Do::PackLog,quarters.made));
    DENIED(c.act(Do::Halve,quarters.made+1),Deny::BadOrder);
    auto boards=c.act(Do::Mill,halves.made+1);
    DONE(boards);
    if (!boards.made) return;
    CHECK(c.wood(boards.made+1).timber.shape==Shape::Sawn);
    DENIED(c.act(Do::PackLog,c.field->top_board(c.wood(boards.made))),Deny::TooHeavy);
    CHECK(c.wood_balances());
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err) && c.wood_balances(),err);
}

FT_TEST(field_four_lengths_split_twice_give_sixteen_quarters) {
    FieldRules rules;
    rules.freight=true;
    Camp c(rules);
    c.tools();
    auto start=c.adopt(c.stem(983,{0,0,0},320,11000));
    DONE(start);
    if (!start.made) return;
    c.stand({0,0,1});
    DONE(c.act(Do::Limb,start.made));
    c.wait(180);
    std::vector<uint32_t> sections{start.made};
    for (int pass=0;pass<4;++pass) {
        std::vector<uint32_t> next;
        for (auto id:sections) {
            auto l=c.wood(id);
            c.stand(metres(l.a)+DVec3{0,0,1});
            auto split=pass<2?c.cut(id,(l.timber.length_mm-rules.saw_kerf_mm)/2):c.act(Do::Halve,id);
            DONE(split);
            if (!split.made) return;
            next.push_back(split.made);
            next.push_back(split.made+1);
            c.wait(120);
            CHECK(c.wood_balances());
        }
        sections=next;
    }
    CHECK(c.field->state().logs.size()==16);
    for (auto id:sections) {
        CHECK(c.wood(id).timber.shape==Shape::QuarterRound);
        c.stand(metres(c.wood(id).a)+DVec3{0,0,1});
        DENIED(c.act(Do::PackLog,id),Deny::TooLong);
    }
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err) && c.field->state().logs.size()==16 && c.wood_balances(),err);
}
