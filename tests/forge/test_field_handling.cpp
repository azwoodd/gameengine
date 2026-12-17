// Handling timber by hand: what can be carried, what is dragged by one end, cuts made stroke by stroke,
// splitting along the grain and boards laid in stacks.
#include <algorithm>
#include <map>
#include <set>

#include "FieldCamp.hpp"

using namespace fieldfx;

namespace {

// Across and along a row of boards, from their middles and half sizes.
struct Footprint { double across = 0, along = 0, high = 0; };
Footprint footprint(const Camp& c, const std::vector<uint32_t>& ids) {
    const DVec3 dir = normalize(flattened(metres(c.wood(ids[0]).b) - metres(c.wood(ids[0]).a))), side{-dir.z, 0, dir.x};
    double lo = 1e9, hi = -1e9, from = 1e9, to = -1e9, top = -1e9;
    for (uint32_t id : ids) {
        const Log& l = c.wood(id);
        for (const DVec3& p : {metres(l.a), metres(l.b)}) {
            lo = std::min(lo, dot(p, side) - l.timber.a_mm * .0005), hi = std::max(hi, dot(p, side) + l.timber.a_mm * .0005);
            from = std::min(from, dot(p, dir)), to = std::max(to, dot(p, dir));
            top = std::max(top, p.y + l.timber.b_mm * .0005 - c.world.ground(p.x, p.z));
        }
    }
    return {hi - lo, to - from, top};
}
LogBody body(const Log& l) {  // a board or a round piece, as the simulation sees it
    LogBody b;
    b.a = metres(l.a), b.b = metres(l.b);
    b.ra = l.timber.shape == Shape::Sawn ? l.timber.b_mm * .0005 : l.timber.a_mm * .0005, b.rb = l.timber.b_mm * .0005;
    if (l.timber.shape == Shape::Sawn) b.half_width = l.timber.a_mm * .0005;
    return b;
}
std::vector<uint32_t> sawn(const Camp& c) {
    std::vector<uint32_t> v;
    for (const auto& [id, l] : c.field->state().logs)
        if (l.timber.shape == Shape::Sawn) v.push_back(id);
    return v;
}
// A limbed length of trunk lying along +x from the origin, with the person beside it.
uint32_t trunk(Camp& c, uint64_t tree, int32_t dbh_mm, int32_t height_mm) {
    StemFact s = c.stem(tree, {0, 0, 0}, dbh_mm, height_mm);
    s.branches_cm3 = 0;
    s.butt.y += c.world.ground(s.butt.x, s.butt.z);
    s.tip.y = c.world.ground(s.tip.x, s.tip.z) + s.timber.b_mm * .0005;
    const Report r = c.adopt(s);
    CHECK_MSG(r.phase == Phase::Done, said(r));
    c.stand({1, 0, 1});
    c.tick();
    return r.made;
}

}  // namespace

FT_TEST(field_axe_does_not_cut_across_the_grain) {
    Camp c;
    c.tools();
    const uint32_t tree = trunk(c, 1201, 240, 9000);
    Order o;
    o.what = Do::Saw, o.target = tree, o.mm[0] = 1000, o.item = item::Axe;
    DENIED(c.act(o), Deny::NeedsTool);
    CHECK(c.field->state().logs.size() == 1);
    o.item = item::Saw;
    DONE(c.act(o));
    CHECK(c.field->state().logs.size() == 2 && c.wood_balances());
}

FT_TEST(field_boards_are_laid_in_a_compact_stack_beside_the_log) {
    FieldRules rules;
    rules.freight = true;
    Camp c(rules);
    c.tools();
    const uint32_t tree = trunk(c, 1202, 420, 15'000);
    const Report cut = c.cut(tree, 2400);
    DONE(cut);
    if (!cut.made) return;
    c.wait(200);
    const DVec3 was = c.middle(cut.made);
    DONE(c.act(Do::Mill, cut.made));
    const auto boards = sawn(c);
    CHECK_MSG(boards.size() >= 10, boards.size());
    if (boards.empty()) return;
    const Footprint f = footprint(c, boards);
    CHECK_MSG(f.across < 1.0 && f.along < 2.5 && f.high < .6, "across " << f.across << " along " << f.along << " high " << f.high);
    for (uint32_t id : boards) CHECK(flat_length(c.middle(id) - was) < 2.0);
}

// ---- weight and grip ----

namespace {
// The stem the live game makes: butt 1.15 times the breast-height diameter.
Timber section(int32_t dbh_mm, int32_t height_mm, int32_t length_mm) {
    const eco::TreeDimensions d{height_mm, dbh_mm, dbh_mm * 115 / 100, 5000, 2600};
    Timber whole;
    CHECK(whole_stem(d, {}, 1, eco::Species::Birch, uuid7(1, 1, 1), whole));
    Timber t = whole;
    t.length_mm = length_mm;
    t.b_mm = whole.a_mm - (int32_t)((int64_t)(whole.a_mm - whole.b_mm) * length_mm / whole.length_mm);
    t.volume_cm3 = frustum_cm3(length_mm, t.a_mm, t.b_mm);
    return t;
}
double kilos(const Timber& t) { return timber_g(t, {}) * .001; }
}  // namespace

FT_TEST(field_smallest_sections_are_carried_then_dragged_then_roped) {
    // The sizes the saw offers, on the trees met most: birch and oak of 260 to 360 mm.
    for (int32_t dbh : {260, 300, 340, 360}) {
        const Timber one = section(dbh, 15'000, 300), two = section(dbh, 15'000, 500), three = section(dbh, 15'000, 1000), big = section(dbh, 15'000, 2000);
        const Handling a = handling(one, kilos(one), {}), b = handling(two, kilos(two), {}), c = handling(three, kilos(three), {}), d = handling(big, kilos(big), {});
        CHECK_MSG(a.grip == Grip::Carry && a.effort < .62 && a.pace > .7, dbh << ": " << a.mass_kg << " kg effort " << a.effort << " pace " << a.pace);
        CHECK_MSG(b.grip == Grip::Carry && b.pace > .5, dbh << ": " << b.mass_kg << " kg effort " << b.effort << " pace " << b.pace);
        CHECK_MSG(c.grip != Grip::Rope && c.pace < b.pace, dbh << ": " << c.mass_kg << " kg pace " << c.pace);
        CHECK_MSG(d.grip != Grip::Carry, dbh << ": " << d.mass_kg << " kg");
    }
    // The section in the report weighed 118 kg. That is about as much as one person moves without a rope.
    Timber reported = section(405, 16'000, 1070);
    const double kg = kilos(reported);
    CHECK_MSG(kg > 112 && kg < 124, kg);
    const Handling h = handling(reported, 118, {});
    CHECK_MSG(h.grip == Grip::Drag && h.effort > .85 && h.pace < .45 && !h.run, h.effort << " pace " << h.pace);
    CHECK(handling(reported, 140, {}).grip == Grip::Rope);
    // A whole mature trunk never moves by hand. A thin pole does, by its thin end.
    const Timber trunk = section(320, 15'000, 11'000), pole = section(170, 10'000, 7000);
    CHECK(handling(trunk, kilos(trunk), {}).grip == Grip::Rope);
    const Handling p = handling(pole, kilos(pole), {});
    CHECK_MSG(p.grip == Grip::Drag && p.end == 1 && p.lift_kg[1] < p.lift_kg[0], p.mass_kg << " kg " << p.lift_kg[0] << " / " << p.lift_kg[1]);
    CHECK(std::abs(p.lift_kg[0] + p.lift_kg[1] - p.mass_kg) < 1e-9);
    // Tired arms carry less, long pieces are harder to balance.
    CHECK(handling(reported, 58, {}, 1).grip == Grip::Carry && handling(reported, 58, {}, 0).grip == Grip::Drag);
    CHECK(handling(pole, 40, {}).felt_kg > handling(reported, 40, {}).felt_kg + 5);
    // Distances between the grades are gradual: the pace never jumps by more than a little.
    double last = 1;
    for (double m = 1; m < 120; m += 1) {
        const double pace = handling(reported, m, {}).pace;
        CHECK_MSG(pace <= last + .25 && pace > last - .05, m << " kg: " << last << " to " << pace);
        last = pace;
    }
}

FT_TEST(field_heavy_section_is_carried_slowly_and_heavier_one_dragged_by_its_end) {
    FieldRules rules;
    rules.freight = true;
    Camp c(rules);
    c.tools();
    const uint32_t tree = trunk(c, 1203, 410, 16'000);
    const Report small = c.cut(tree, 450);
    DONE(small);
    if (!small.made) return;
    c.wait(120);
    const Report big = c.cut(small.made + 1, 950);
    DONE(big);
    if (!big.made) return;
    c.wait(120);
    const double light = timber_g(c.wood(small.made).timber, rules) * .001, heavy = timber_g(c.wood(big.made).timber, rules) * .001;
    CHECK_MSG(light > 45 && light < 60 && heavy > 95 && heavy < 124, light << " and " << heavy);

    DONE(c.act(Do::Shoulder, small.made));
    const FieldView up = c.field->view();
    CHECK_MSG(up.shoulder == small.made && up.pace > .5 && up.pace < .7 && !up.run, up.pace);
    const double before = c.field->view().body.energy.value;
    c.walk_to(c.who.feet + DVec3{0, 0, 5}, .1);
    CHECK(c.field->view().body.energy.value < before - 200);
    DONE(c.at(Do::PutDown, c.who.feet + DVec3{0, 0, 1}, {1, 0, 0}, small.made));
    c.wait(120);

    c.walk_to(metres(c.wood(big.made).a) + DVec3{0, 0, .8}, .1);
    DENIED(c.act(Do::Shoulder, big.made), Deny::TooHeavy);
    const DVec3 from = c.middle(big.made);
    DONE(c.act(Do::Drag, big.made));
    const FieldView held = c.field->view();
    CHECK_MSG(held.rope.tied && held.rope.hand && held.rope.path.empty() && held.pace < .55 && !held.run, held.pace);
    c.walk_to(c.who.feet + DVec3{0, 0, 6}, .1);
    c.wait(30);
    CHECK(!c.field->moving().empty());
    if (c.field->moving().empty()) return;
    const LogBody b = c.field->moving()[0].second;
    const double raised = std::max(b.a.y, b.b.y), low = std::min(b.a.y, b.b.y);
    CHECK_MSG(raised > b.ra + .2 && low < b.ra + .12, "ends at " << b.a.y << " and " << b.b.y);  // one end in the hands, one on the ground
    CHECK_MSG(length(flattened(lerp3(b.a, b.b, .5) - from)) > 4, "moved " << length(flattened(lerp3(b.a, b.b, .5) - from)));
    DONE(c.act(Do::Untie));
    c.wait(240);
    CHECK(c.field->moving().empty() && c.wood_balances());
    const Log& l = c.wood(big.made);
    CHECK_MSG(std::max(metres(l.a).y, metres(l.b).y) < b.ra + .05, metres(l.a).y << " " << metres(l.b).y);
    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err) && c.middle(big.made).z > from.z + 4, err);

    const uint32_t rest = big.made + 1;
    c.walk_to(metres(c.wood(rest).a) + DVec3{0, 0, .8}, .1);
    DENIED(c.act(Do::Drag, rest), Deny::TooHeavy);
    Order heave{Do::Drag};
    heave.target=rest;
    heave.force=true;
    DONE(c.act(heave));
    c.wait(90);
    CHECK(c.field->view().rope.hand && c.field->view().pace>0 && !c.field->view().run);
    bool lifted=false;
    for (const auto& [id,body]:c.field->moving()) if(id==rest) lifted=body.a.y>body.ra+.15;
    CHECK(lifted);
    DONE(c.act(Do::Untie));
    c.wait(180);
    CHECK(c.wood_balances());
    // Leaving while an end is held up lays it down first. Nothing is saved hanging in the air.
    c.walk_to(metres(c.wood(big.made).a) + DVec3{.6, 0, 0}, .1);
    DONE(c.act(Do::Drag, big.made));
    c.walk_to(c.who.feet + DVec3{1, 0, 0}, .1);
    CHECK(c.field->save() && !c.field->view().rope.tied && metres(c.wood(big.made).a).y < b.ra + .05);
}

// ---- strokes ----

FT_TEST(field_cuts_take_a_few_strokes_and_never_ten_seconds) {
    auto across = [](int32_t mm) { return kPi / 400 * mm * mm; };
    auto saw = [&](int32_t mm) { return strokes_for(Work::Crosscut, section(400, 16'000, 2000), across(mm), 0, false); };
    for (int32_t mm : {60, 90, 120}) CHECK_MSG(saw(mm) >= 2 && saw(mm) <= 3, mm << " mm: " << saw(mm));
    for (int32_t mm : {180, 220, 280}) CHECK_MSG(saw(mm) >= 4 && saw(mm) <= 6, mm << " mm: " << saw(mm));
    for (int32_t mm : {340, 420, 600, 805}) CHECK_MSG(saw(mm) >= 6 && saw(mm) <= 9, mm << " mm: " << saw(mm));
    const StrokeRules r;
    int32_t worst = 0;
    for (int32_t dbh : {90, 180, 320, 700})
        for (int32_t len : {300, 500, 2000, 8000})
            for (bool stone : {false, true}) {
                const Timber t = section(dbh, dbh > 200 ? 18'000 : 12'000, len);
                const int32_t limb = strokes_for(Work::Limb, t, 0, 24, stone), cleave = strokes_for(Work::Cleave, t, across(t.a_mm), 2, stone),
                              wood = strokes_for(Work::Firewood, t, across(t.a_mm), t.volume_cm3 / 2500, stone);
                if (!stone) CHECK_MSG(limb >= 2 && limb <= 4 && cleave >= 2 && cleave <= 5 && wood >= 2 && wood <= 5, limb << " " << cleave << " " << wood);
                worst = std::max({worst, limb * r.axe_ticks, cleave * r.axe_ticks, wood * r.axe_ticks});
                for (int64_t n : {2, 12, 40}) {
                    const int32_t b = strokes_for(Work::Boards, t, across(t.a_mm), n, false);
                    CHECK(b >= 4 && b <= 9);
                    worst = std::max(worst, b * r.saw_ticks);
                }
                worst = std::max(worst, strokes_for(Work::Crosscut, t, across(t.a_mm), 0, false) * r.saw_ticks);
            }
    CHECK_MSG(worst <= 600, worst << " ticks");
    CHECK(strokes_for(Work::Limb, section(90, 6000, 300), 0, 1, false) <= 2);  // a small branch
}

FT_TEST(field_each_stroke_counts_on_that_cut_of_that_piece_and_is_kept) {
    Camp c;
    c.tools();
    const uint32_t tree = trunk(c, 1204, 300, 12'000);
    Order o;
    o.what = Do::Saw, o.target = tree, o.mm[0] = 1000, o.item = item::Saw;
    const Preview whole = c.field->preview(o);
    CHECK_MSG(whole.ok() && whole.strokes >= 4 && whole.left == whole.strokes && whole.ticks < 60, whole.strokes << " strokes of " << whole.ticks);
    const double fresh = c.field->view().body.energy.value;
    const Report first = c.once(o);
    CHECK_MSG(first.phase == Phase::Struck && first.left == whole.strokes - 1 && first.made == tree, said(first) << " left " << first.left);
    CHECK(c.field->state().logs.size() == 1 && c.field->state().marks.size() == 1 && c.field->view().strikes == 1);
    CHECK_MSG(c.field->view().body.energy.value < fresh - 200, fresh - c.field->view().body.energy.value);
    DONE_OR_STRUCK(c.once(o));
    CHECK(c.field->preview(o).left == whole.strokes - 2);

    // A cut started somewhere else is another cut. Close to the first one it is the same one.
    Order other = o;
    other.mm[0] = 2500;
    CHECK(c.field->preview(other).left == whole.strokes || c.field->preview(other).left == whole.strokes - 1);
    other.mm[0] = 1020;
    CHECK(c.field->preview(other).left == whole.strokes - 2);

    // Stopped half way through a stroke: that stroke never landed.
    Order again = o;
    again.request = c.field->next_request();
    c.tick({again});
    c.wait(5);
    c.stand(c.who.feet + DVec3{0, 0, 1});
    const auto r = c.tick();
    CHECK(!r.empty() && r.back().phase == Phase::Cancelled && c.field->preview(o).left == whole.strokes - 2 && c.field->state().logs.size() == 1);
    c.stand(c.who.feet - DVec3{0, 0, 1});
    c.tick();

    std::string err;
    CHECK_MSG(c.field->save() && c.reload(err), err);
    c.tick();
    CHECK(c.field->preview(o).left == whole.strokes - 2);
    Report end;
    int strokes = 0;
    while ((end = c.once(o)).phase == Phase::Struck && strokes < 20) ++strokes;
    DONE(end);
    CHECK_MSG(strokes == whole.strokes - 3 && c.field->state().logs.size() == 2 && c.field->state().marks.empty() && c.wood_balances(), strokes);
    if (end.made) CHECK(c.wood(end.made).timber.length_mm == 1000);
    const uint64_t h = c.field->save() ? c.field->hash() : 0;
    CHECK_MSG(c.reload(err) && c.field->hash() == h, err);
}

// ---- splitting along the grain ----

FT_TEST(field_whole_trunk_splits_along_the_grain_the_way_it_is_turned) {
    for (int32_t turn : {0, 60, -60, 90}) {
        Camp c;
        c.tools();
        const uint32_t tree = trunk(c, 1205, 300, 12'000);
        const int32_t len = c.wood(tree).timber.length_mm;
        const double r = c.wood(tree).timber.a_mm * .0005;
        Order o;
        o.what = Do::Halve, o.target = tree, o.mm[1] = turn;
        const Report half = c.act(o);
        DONE(half);
        if (!half.made) return;
        const Log &a = c.wood(half.made), &b = c.wood(half.made + 1);
        CHECK(a.timber.length_mm == len && b.timber.length_mm == len && a.timber.shape == Shape::HalfRound && !(a.timber.id == b.timber.id));
        const double za = metres(a.a).z, zb = metres(b.a).z;
        CHECK_MSG(std::abs(za - zb) > 2 * r, "halves at " << za << " and " << zb);
        if (turn == 0) CHECK(std::abs(za + zb) < .01);
        else CHECK_MSG((turn > 0 ? za + zb : -za - zb) > r, "turn " << turn << ": " << za << " and " << zb);  // the upper half opens to that side
        c.walk_to(metres(b.a) + DVec3{1, 0, 1}, .1);
        DONE(c.act(Do::Halve, half.made + 1));
        CHECK(c.field->state().logs.size() == 3 && c.wood_balances());
    }
}

// ---- boards ----

FT_TEST(field_new_boards_lie_flat_with_the_widest_at_the_bottom) {
    FieldRules rules;
    rules.freight = true;
    Camp c(rules);
    c.tools();
    const Report cut = c.cut(trunk(c, 1206, 400, 15'000), 2200);
    DONE(cut);
    c.wait(200);
    DONE(c.act(Do::Mill, cut.made));
    const auto boards = sawn(c);
    CHECK_MSG(boards.size() >= 10, boards.size());
    for (uint32_t id : boards) {
        const Log& l = c.wood(id);
        const DVec3 a = metres(l.a), b = metres(l.b);
        CHECK_MSG(std::abs(a.y - b.y) < .005, "board " << id << " leans by " << b.y - a.y);
        double gap = a.y - l.timber.b_mm * .0005;  // down to the ground, or to the board below
        for (uint32_t other : boards) {
            const Log& m = c.wood(other);
            const double up = a.y - metres(m.a).y, apart = std::abs(a.z - metres(m.a).z);
            if (other == id || up < .005 || apart > .02) continue;
            gap = std::min(gap, up - (l.timber.b_mm + m.timber.b_mm) * .0005);
            CHECK_MSG(m.timber.a_mm >= l.timber.a_mm, l.timber.a_mm << " mm lies on " << m.timber.a_mm);
        }
        CHECK_MSG(std::abs(gap) < .004, "board " << id << " has " << gap << " under it");
    }
}

FT_TEST(field_board_stacks_stay_put_and_come_apart_from_the_top) {
    FieldRules rules;
    rules.freight = true;
    for (int ground = 0; ground < 4; ++ground) {
        Camp c(rules);
        if (ground == 1) c.world.height = [](double x, double z) { return .12 * x + .1 * z; };
        if (ground == 2) c.world.height = [](double x, double z) { return .05 * std::sin(x * 2.1) + .04 * std::cos(z * 1.7); };
        if (ground == 3) c.world.tree(31, .9, -1.1, .2), c.world.rocks.push_back({32, {1.2, .2, 1.9}, .3});
        c.tools();
        const uint32_t tree = trunk(c, 1206, 400, 15'000);
        const Report cut = c.cut(tree, 2200);
        DONE(cut);
        if (!cut.made) return;
        c.wait(200);
        DONE(c.act(Do::Mill, cut.made));
        const auto boards = sawn(c);
        CHECK_MSG(boards.size() >= 10, boards.size());
        if (boards.size() < 10) return;
        const Footprint f = footprint(c, boards);
        CHECK_MSG(f.across < 1.1 && f.along < 2.3 && f.high < .7, "ground " << ground << ": " << f.across << " x " << f.along << " x " << f.high);
        std::map<uint32_t, DVec3> was;
        std::set<uint32_t> top;
        for (uint32_t id : boards) was[id] = c.middle(id), top.insert(c.field->top_board(c.wood(id)));
        CHECK_MSG(top.size() <= 5, top.size());
        for (uint32_t id : boards) {  // clear of the rest of the trunk, the tree and the rock
            CHECK(timber_lift(body(c.wood(id)), body(c.wood(cut.made + 1))) < .004);
            for (const Trunk& t : c.world.trees) {
                double u;
                CHECK(point_gap(flattened(t.foot), flattened(metres(c.wood(id).a)), flattened(metres(c.wood(id).b)), u) > t.radius + c.wood(id).timber.a_mm * .0005);
            }
        }
        // Take the top board off and lay it aside. The others do not stir.
        const uint32_t first = *top.begin();
        c.walk_to(c.middle(first) + DVec3{0, 0, .9}, .1);
        DONE(c.act(Do::Shoulder, first));
        c.wait(300);
        for (uint32_t id : boards)
            if (id != first) CHECK_MSG(length(c.middle(id) - was[id]) < .03, "ground " << ground << " board " << id << " moved " << length(c.middle(id) - was[id]));
        DONE(c.at(Do::PutDown, c.who.feet + DVec3{0, 0, 1.2}, {1, 0, 0}, first));
        c.wait(240);
        CHECK(c.field->save() && c.wood_balances());
        std::string err;
        CHECK_MSG(c.reload(err) && sawn(c).size() == boards.size(), err);
    }
}

// Aaron's way of working: saw a log, then lash what one trip can move. The stack is taller than one load.
FT_TEST(field_lashes_the_top_of_a_tall_stack) {
    FieldRules rules;
    rules.freight = true;
    Camp c(rules);
    c.tools();
    c.goods.push_back({item::Rope, 1});
    c.start();
    c.tools();
    const uint32_t tree = trunk(c, 1207, 400, 15'000);
    const Report cut = c.cut(tree, 2000);
    DONE(cut);
    if (!cut.made) return;
    c.wait(200);
    DONE(c.act(Do::Mill, cut.made));
    const auto boards = sawn(c);
    CHECK_MSG(boards.size() > 2 * (size_t)rules.bundle_limit, boards.size());
    if (boards.empty()) return;
    std::map<uint32_t, DVec3> was;
    for (uint32_t id : boards) was[id] = c.middle(id);
    const uint32_t top = c.field->top_board(c.wood(boards[0]));
    c.walk_to(metres(c.wood(top).a), .9);
    Order o;
    o.what = Do::Tie, o.target = top, o.count = rules.bundle_limit, o.mm[0] = 2300;
    const Report tied = c.act(o);
    CHECK_MSG(tied.phase == Phase::Done, tied.text);
    const auto load = c.field->view().rope.load;
    CHECK_MSG((int)load.size() == rules.bundle_limit, load.size());
    c.walk_to(c.who.feet + DVec3{0, 0, 4}, .1);
    c.wait(60);
    for (uint32_t id : boards)
        if (std::find(load.begin(), load.end(), id) == load.end()) CHECK_MSG(length(c.middle(id) - was[id]) < .03, "board " << id << " left its stack");
    CHECK(c.act(Do::Untie).phase == Phase::Done && c.field->save() && c.wood_balances());
    for (uint32_t id : load) CHECK_MSG(length(c.middle(id) - was[id]) > .5, "board " << id << " stayed behind");
}
