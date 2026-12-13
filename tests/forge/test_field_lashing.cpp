// The rope tied anywhere along a piece, and pieces lashed to each other: they keep their identity and mass,
// hold together while they are hauled, and come apart again one lashing at a time.
#include <algorithm>
#include <cmath>
#include <map>

#include "FieldCamp.hpp"

using namespace fieldfx;

namespace {

// A limbed stem from `butt` along `dir`, with nobody near it.
uint32_t stem(Camp& c, uint64_t tree, const DVec3& butt, const DVec3& dir = {1, 0, 0}, int32_t dbh = 200, int32_t height = 6000) {
    StemFact s = c.stem(tree, {0, 0, 0}, dbh, height);
    const double len = s.timber.length_mm * .001;
    s.branches_cm3 = 0;
    s.butt = {butt.x, c.world.ground(butt.x, butt.z) + s.timber.a_mm * .0005, butt.z};
    DVec3 tip = butt;
    for (double reach = len, k = 0; k < 8; ++k) {  // as long along the slope as the timber is
        tip = butt + normalize(dir) * reach;
        s.tip = {tip.x, c.world.ground(tip.x, tip.z) + s.timber.b_mm * .0005, tip.z};
        reach *= len / length(s.tip - s.butt);
    }
    const Report r = c.adopt(s);
    CHECK_MSG(r.phase == Phase::Done, said(r));
    c.tick();
    return r.made;
}
DVec3 on(const LogBody& b, double u) { return lerp3(b.a, b.b, u); }
// Where a piece is right now, moving or not.
LogBody now(const Camp& c, uint32_t id) {
    for (const auto& [i, b] : c.field->moving())
        if (i == id) return b;
    LogBody b;
    const Log& l = c.wood(id);
    b.a = metres(l.a), b.b = metres(l.b), b.ra = l.timber.a_mm * .0005, b.rb = l.timber.b_mm * .0005;
    return b;
}
double bearing(const LogBody& b) { return std::atan2(b.b.z - b.a.z, b.b.x - b.a.x) * 180 / kPi; }
Order lash(uint32_t a, int32_t at_a, uint32_t b, int32_t at_b) {
    Order o;
    o.what = Do::Lash, o.target = a, o.other = b, o.along[0] = at_a, o.along[1] = at_b;
    return o;
}
Report tie(Camp& c, uint32_t log, int32_t along, int32_t rope = 2300) {
    Order o;
    o.what = Do::Tie, o.target = log, o.along[0] = along, o.mm[0] = rope;
    return c.act(o);
}
// Two stems side by side with a hand's width between them, the person between their butts and the rope in the pack.
struct Pair {
    Camp c;
    uint32_t a = 0, b = 0;
    int32_t len = 0;
    explicit Pair(const FieldRules& rules, double gap = .3, std::function<double(double, double)> ground = {}) : c(rules) {
        if (ground) c.world.height = ground;
        c.goods = {{item::Rope, 1}, {item::Cord, 24}};
        c.start();
        a = stem(c, 2001, {0, 0, 0}), b = stem(c, 2002, {0, 0, gap});
        len = c.wood(a).timber.length_mm;
        c.wait(240);
    }
    Report join(int32_t at) {
        c.walk_to(on(now(c, a), (double)at / len) + DVec3{0, 0, -.7}, .1);
        return c.act(lash(a, at, b, at));
    }
    double apart(double u) const { return length(on(now(c, a), u) - on(now(c, b), u)); }
};
FieldRules camp_rules() {
    FieldRules r;
    r.freight = true;
    return r;
}

}  // namespace

// ---- where the rope is tied ----

FT_TEST(field_rope_pulls_at_the_point_where_it_is_tied) {
    std::map<double, double> turned;
    for (double share : {0., .25, .5, .75, 1.}) {
        Camp c(camp_rules());
        c.give({{item::Rope, 1}});
        const uint32_t log = stem(c, 2000, {0, 0, 0});
        const int32_t len = c.wood(log).timber.length_mm, at = (int32_t)std::lround(share * len);
        c.stand({share * len * .001, 0, .9});
        c.tick();
        const Report r = tie(c, log, at);
        CHECK_MSG(r.phase == Phase::Done, share << ": " << said(r));
        if (r.phase != Phase::Done) continue;
        CHECK_MSG(std::abs(c.field->view().rope.at - share) < .001, c.field->view().rope.at);
        const DVec3 was = on(now(c, log), share);
        c.walk_to({share * len * .001, 0, 8}, .1);
        const LogBody b = now(c, log);
        turned[share] = bearing(b);
        CHECK_MSG(length(on(b, share) - was) > 3, share << " moved " << length(on(b, share) - was));
        CHECK_MSG(std::abs(c.field->view().rope.at - share) < .001, "the knot crept to " << c.field->view().rope.at);
        CHECK_MSG(on(b, .5).z < on(b, share).z + .05, share << ": the middle is ahead of the knot");
        const DVec3 knot = c.field->view().rope.path.back();
        CHECK(length(knot - on(b, share)) < .05);
    }
    CHECK_MSG(std::abs(turned[.5]) < 20, "pulled by the middle it turned " << turned[.5]);          // sideways
    CHECK_MSG(turned[0.] < -45 && turned[1.] > 45, turned[0.] << " and " << turned[1.]);            // it falls in line
    CHECK_MSG(turned[.25] < -15 && turned[.75] > 15, turned[.25] << " and " << turned[.75]);        // it comes round
}

FT_TEST(field_rope_is_tied_within_reach_and_on_the_piece) {
    Camp c(camp_rules());
    c.give({{item::Rope, 1}});
    const uint32_t log = stem(c, 2000, {0, 0, 0});
    const int32_t len = c.wood(log).timber.length_mm;
    c.stand({0, 0, .9});
    c.tick();
    DENIED(tie(c, log, len), Deny::TooFar);
    DENIED(tie(c, log, len + 1), Deny::BadOrder);
    DONE(tie(c, log, 400));
}

// ---- two pieces ----

FT_TEST(field_logs_lashed_at_both_ends_are_hauled_as_one) {
    Pair p(camp_rules());
    Camp& c = p.c;
    const int64_t cord = c.have(item::Cord);
    const Timber ta = c.wood(p.a).timber, tb = c.wood(p.b).timber;
    const Report first = p.join(400), second = p.join(p.len - 400);
    DONE(first);
    DONE(second);
    CHECK(c.field->state().lashings.size() == 2 && c.have(item::Cord) < cord);
    c.wait(180);
    const double near_butts = p.apart(.07), near_tips = p.apart(.93);
    CHECK_MSG(near_butts < .3 && near_tips < .3, "drawn up to " << near_butts << " and " << near_tips);
    c.walk_to(on(now(c, p.a), 0) + DVec3{-.8, 0, 0}, .1);
    DONE(tie(c, p.a, 100));
    CHECK_MSG(c.field->view().rope.load.size() == 2, c.field->view().rope.load.size());
    const double one = log_g(c.wood(p.a), c.field->rules()) * .001, both = one + log_g(c.wood(p.b), c.field->rules()) * .001;
    CHECK_MSG(std::abs(c.field->view().rope.mass_kg - both) < .1, c.field->view().rope.mass_kg << " of " << both);
    const DVec3 was_a = on(now(c, p.a), .5), was_b = on(now(c, p.b), .5);
    double widest = 0, skew = 0, deepest = 0;
    for (int i = 0; i < 12; ++i) {  // round a bend
        c.walk_to(c.who.feet + DVec3{-.8, 0, i * .12}, .05);
        widest = std::max({widest, p.apart(.07), p.apart(.93)});
        skew = std::max(skew, std::abs(std::remainder(bearing(now(c, p.a)) - bearing(now(c, p.b)), 360.)));
        deepest = std::max(deepest, timber_lift(now(c, p.a), now(c, p.b)) > 0 && p.apart(.5) < .1 ? .2 - p.apart(.5) : 0.);
    }
    CHECK_MSG(length(on(now(c, p.a), .5) - was_a) > 4 && length(on(now(c, p.b), .5) - was_b) > 4, "left behind");
    CHECK_MSG(widest < .32 && skew < 8, "opened to " << widest << " and turned " << skew << " apart");
    CHECK_MSG(deepest == 0, "inside each other by " << deepest);
    DONE(c.act(Do::Untie));
    c.wait(240);
    for (auto& [id, m] : c.field->moving()) printf("still %u va %.3f %.3f %.3f vb %.3f %.3f %.3f y %.3f %.3f\n", id, m.va.x, m.va.y, m.va.z, m.vb.x, m.vb.y, m.vb.z, m.a.y, m.b.y);
    CHECK(c.field->moving().empty());
    CHECK(c.wood(p.a).timber == ta && c.wood(p.b).timber == tb && c.wood_balances());
}

FT_TEST(field_a_single_lashing_lets_the_other_log_swing) {
    Pair p(camp_rules());
    Camp& c = p.c;
    DONE(p.join(100));
    c.wait(120);
    const double start = std::remainder(bearing(now(c, p.b)) - bearing(now(c, p.a)), 360.);
    c.walk_to(on(now(c, p.a), 1) + DVec3{.7, 0, -.3}, .1);
    DONE(tie(c, p.a, p.len));
    double most = 0, loosest = 0;
    for (int i = 0; i < 12; ++i) {
        c.walk_to(c.who.feet + DVec3{.1, 0, -.8}, .05);
        most = std::max(most, std::abs(std::remainder(bearing(now(c, p.b)) - bearing(now(c, p.a)), 360.) - start));
        loosest = std::max(loosest, p.apart(100. / p.len));
    }
    CHECK_MSG(most > 15, "only turned " << most);
    CHECK_MSG(loosest < .35, "the lashing opened to " << loosest);
}

FT_TEST(field_lashings_come_off_one_at_a_time) {
    Pair p(camp_rules());
    Camp& c = p.c;
    const int64_t cord = c.have(item::Cord);
    const Report first = p.join(400), middle = p.join(p.len / 2), last = p.join(p.len - 400);
    DONE(first);
    DONE(middle);
    DONE(last);
    if (c.field->state().lashings.size() != 3) return;
    DONE(c.act(Do::Unlash, middle.made));
    CHECK(c.field->state().lashings.size() == 2 && c.field->state().lashings.count(first.made) && c.field->state().lashings.count(last.made));
    DENIED(c.act(Do::Unlash, middle.made), Deny::NothingThere);
    DONE(c.act(Do::Unlash, last.made));
    c.walk_to(on(now(c, p.a), 0), 1.);
    DONE(c.act(Do::Unlash, first.made));
    CHECK_MSG(c.field->state().lashings.empty() && c.have(item::Cord) == cord, c.have(item::Cord) << " of " << cord);
    // On its own again.
    c.walk_to(on(now(c, p.a), 0) + DVec3{-.8, 0, 0}, .1);
    const DVec3 other = on(now(c, p.b), .5);
    DONE(tie(c, p.a, 0));
    c.walk_to(c.who.feet + DVec3{-6, 0, 0}, .1);
    CHECK_MSG(length(on(now(c, p.b), .5) - other) < .1, "the other log came along");
}

FT_TEST(field_lashings_survive_leaving_and_coming_back) {
    Pair p(camp_rules());
    Camp& c = p.c;
    DONE(p.join(400));
    DONE(p.join(p.len - 400));
    c.walk_to(on(now(c, p.a), 0) + DVec3{-.8, 0, 0}, .1);
    DONE(tie(c, p.a, 0));
    c.walk_to(c.who.feet + DVec3{-4, 0, 1}, .1);
    CHECK(c.field->save());
    const auto kept = c.field->state().lashings;
    const uint64_t hash = c.field->hash();
    const double width = p.apart(.5);
    std::string err;
    CHECK_MSG(c.reload(err), err);
    CHECK(c.field->state().lashings == kept && kept.size() == 2 && c.field->hash() == hash);
    CHECK(std::abs(p.apart(.5) - width) < .01);
    c.walk_to(on(now(c, p.a), 0) + DVec3{-.8, 0, 0}, .1);
    DONE(tie(c, p.a, 0));
    const DVec3 was = on(now(c, p.b), .5);
    c.walk_to(c.who.feet + DVec3{-5, 0, 0}, .1);
    CHECK_MSG(length(on(now(c, p.b), .5) - was) > 2 && p.apart(.07) < .33, "after a reload " << length(on(now(c, p.b), .5) - was) << " m, " << p.apart(.07));
}

FT_TEST(field_lashed_wood_is_not_cut_lifted_or_lashed_wrongly) {
    Pair p(camp_rules());
    Camp& c = p.c;
    c.tools();
    DENIED(c.act(lash(p.a, 400, p.a, 900)), Deny::BadOrder);
    DENIED(c.act(lash(p.a, 400, 999, 900)), Deny::NothingThere);
    DENIED(c.act(lash(p.a, 400, p.b, p.len + 1)), Deny::BadOrder);
    DENIED(c.act(lash(p.a, 0, p.b, p.len)), Deny::TooFar);
    const Report ok = p.join(400);
    DONE(ok);
    DENIED(p.join(450), Deny::NotNeeded);  // in the same place
    for (Do what : {Do::Saw, Do::Halve, Do::Mill, Do::Split, Do::Shoulder, Do::Drag}) {
        Order o;
        o.what = what, o.target = p.a, o.mm[0] = what == Do::Saw ? 500 : 0;
        const Report r = c.act(o);
        CHECK_MSG(r.phase == Phase::Refused && r.deny == Deny::Blocked, do_name(what) << ": " << said(r));
    }
    c.give({{item::Cord, -c.have(item::Cord)}});
    DENIED(p.join(p.len - 400), Deny::Missing);
    CHECK(c.field->state().lashings.size() == 1 && c.wood_balances());
}

// ---- awkward loads ----

FT_TEST(field_rings_of_lashed_logs_stay_calm) {
    const std::function<double(double, double)> grounds[] = {[](double, double) { return 0.; }, [](double x, double z) { return .1 * x + .06 * z; },
                                                             [](double x, double z) { return .07 * std::sin(x * 1.9) + .06 * std::cos(z * 2.3); }};
    for (const auto& ground : grounds) {
        Camp c(camp_rules());
        c.world.height = ground;
        c.world.tree(41, 2.9, 7.5, .2);
        c.give({{item::Rope, 1}, {item::Cord, 40}});
        // A triangle: every log is tied to both others.
        const uint32_t a = stem(c, 2101, {0, 0, 0}, {1, 0, 0});
        const double side = c.wood(a).timber.length_mm * .001 + .3;
        const uint32_t b = stem(c, 2102, {side, 0, .25}, {-.5, 0, .866}), d = stem(c, 2103, {side / 2 - .2, 0, side * .9}, {-.5, 0, -.866});
        c.wait(300);
        auto knots = [&](uint32_t x, uint32_t y) {  // at the closest two points
            double u, v;
            const LogBody p = now(c, x), q = now(c, y);
            segment_gap(p.a, p.b, q.a, q.b, u, v);
            const int32_t lx = c.wood(x).timber.length_mm, ly = c.wood(y).timber.length_mm;
            const DVec3 mid = lerp3(on(p, u), on(q, v), .5);
            c.walk_to(mid, .6);
            return c.act(lash(x, (int32_t)std::lround(u * lx), y, (int32_t)std::lround(v * ly)));
        };
        for (auto [x, y] : {std::pair{a, b}, std::pair{b, d}, std::pair{d, a}}) {
            const Report r = knots(x, y);
            CHECK_MSG(r.phase == Phase::Done, said(r));
        }
        c.walk_to(on(now(c, a), .5) + DVec3{0, 0, -.8}, .1);
        const Report r = tie(c, a, c.wood(a).timber.length_mm / 2);
        CHECK_MSG(r.phase == Phase::Done, said(r));
        double fastest = 0, stretched = 0;
        for (int i = 0; i < 60 * 12; ++i) {  // out, then back against a tree
            c.stand(c.who.feet + DVec3{0, 0, i < 360 ? -.012 : .02});
            c.tick();
            for (const auto& [id, m] : c.field->moving()) {
                fastest = std::max({fastest, length(m.va), length(m.vb)});
            }
            for (const LashView& l : c.field->lashings()) stretched = std::max(stretched, length(l.a - l.b) - l.length);
        }
        CHECK_MSG(std::isfinite(fastest) && fastest < 4, "speed " << fastest);
        CHECK_MSG(stretched < .12, "stretched by " << stretched);
        if (c.field->view().rope.tied) DONE(c.act(Do::Untie));
        c.wait(60 * 12);
        CHECK_MSG(c.field->moving().empty(), c.field->moving().size() << " still move");
        CHECK(c.wood_balances() && c.field->fault().empty());
        for (uint32_t id : {a, b, d}) CHECK_MSG(std::abs(now(c, id).length() - c.wood(id).timber.length_mm * .001) < .005, now(c, id).length());
    }
}

// ---- what it takes, and what it shows ----

FT_TEST(field_the_rack_lends_a_coil_of_cord_once) {
    FieldRules rules = camp_rules();
    rules.loan_rope = true, rules.loan_cord = 18;
    Camp c(rules);
    auto loan = [&](Do what) {
        Order o;
        o.what = what, o.item = item::Cord;
        return c.act(o);
    };
    DONE(loan(Do::Collect));
    CHECK(c.have(item::Cord) == 18);
    DENIED(loan(Do::Collect), Deny::NothingThere);
    DENIED(loan(Do::ReturnTool), Deny::BadOrder);  // it gets used up, so it cannot be swapped for a new one
    Camp plain(camp_rules());
    Order o;
    o.what = Do::Collect, o.item = item::Cord;
    DENIED(plain.act(o), Deny::BadOrder);
}

FT_TEST(field_rope_shows_the_pull_for_the_body_to_follow) {
    Camp c(camp_rules());
    c.give({{item::Rope, 1}});
    const uint32_t log = stem(c, 2000, {0, 0, 0});
    c.stand({0, 0, .9});
    c.tick();
    DONE(tie(c, log, 0));
    CHECK(c.field->view().rope.effort == 0);
    c.who.brace = true;
    double sum = 0;
    for (int i = 0; i < 240; ++i) {
        c.stand(c.who.feet + DVec3{0, 0, .012 * c.field->view().pace});
        c.tick();
        const auto& rope = c.field->view().rope;
        CHECK(rope.effort >= 0 && rope.effort <= 1 && rope.braced);
        if (rope.tension_n > 1) CHECK_MSG(dot(rope.pull, normalize(rope.path[1] - rope.path[0])) > .999, "pulls elsewhere");
        if (i >= 180) sum += rope.effort / 60;
    }
    // One end of a log rolling sideways: half its weight times the rolling friction.
    const HaulRules& h = c.field->rules().haul;
    const double want = h.roll * c.field->view().rope.mass_kg * h.gravity / 2 / h.strength_n;
    CHECK_MSG(sum > want * .6 && sum < want * 1.6, "effort " << sum << ", about " << want << " expected");
}
