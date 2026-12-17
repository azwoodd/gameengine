// Falling trees that catch on their neighbours, logs on a rope and on slopes, and hand-built frames.
#include <algorithm>
#include <map>
#include <set>

#include "FieldFixture.hpp"
#include "TestHarness.hpp"
#include "forge/gameplay/Framing.hpp"
#include "forge/gameplay/Haul.hpp"
#include "forge/gameplay/TreeFall.hpp"

using namespace fieldfx;

// ---- falling trees ----

namespace {
double lowest_gap(const TestWorld& w, const FallPose& p, const Stem& s) {  // of the underside above the ground
    double gap = 1e9;
    for (int i = 0; i <= 60; ++i) {
        const double q = s.length * i / 60;
        const DVec3 at = p.butt + p.axis * q;
        gap = std::min(gap, at.y - s.radius_at(q) - w.ground(at.x, at.z));
    }
    return gap;
}
}  // namespace

FT_TEST(field_fall_reaches_open_ground_and_never_enters_it) {
    const Stem s = oak_stem();
    for (int shape = 0; shape < 5; ++shape) {
        TestWorld w;
        if (shape == 1) w.height = [](double x, double) { return .5 * x; };
        if (shape == 2) w.height = [](double x, double) { return -.6 * x; };
        if (shape == 3) w.height = [](double x, double) { return 1.5 * std::exp(-(x - 6) * (x - 6) / 2); };
        if (shape == 4) w.height = [](double x, double z) { return .3 * std::sin(x * 1.3) + .2 * std::cos(z); };
        const DVec3 pivot{0, w.ground(0, 0) + .3, 0};
        const Fall f = fell_tree(w, s, {}, pivot, {1, 0, 0});
        CHECK(f.end == FallEnd::Ground && !f.holder && f.brushed.empty());
        CHECK_MSG(lowest_gap(w, f.rest, s) > -.06, "shape " << shape << " gap " << lowest_gap(w, f.rest, s));
        CHECK(std::abs(length(f.rest.axis) - 1) < 1e-9 && f.speed > .5 && f.rest.seconds > 1 && f.rest.seconds < 8);
        for (size_t i = 1; i < f.track.size(); ++i) CHECK(f.track[i].seconds > f.track[i - 1].seconds);
    }
}

FT_TEST(field_fall_lodges_in_a_stout_tree_and_slides_off_or_past_others) {
    const Stem s = oak_stem();
    TestWorld w;
    w.tree(7, 5, .1, .3);
    const Fall hung = fell_tree(w, s, {}, {0, .3, 0}, {1, 0, 0});
    CHECK(hung.end == FallEnd::Lodged && hung.holder == 7 && hung.rest.axis.y > .5);
    const DVec3 at = hung.rest.butt + hung.rest.axis * hung.held_at;
    CHECK(std::abs(at.x - 5) < 1e-6);
    const Fall again = fell_tree(w, s, {}, {0, .3, 0}, {1, 0, 0});
    CHECK(again.rest.axis.x == hung.rest.axis.x && again.held_at == hung.held_at);  // the same every time

    TestWorld grove;  // a fall replayed after a reload meets the same trees, in whatever order they are listed
    for (int i = 0; i < 12; ++i) grove.tree(50 + i, 3 + 1.9 * (i * 7 % 6), -4 + 2.3 * (i % 4), .035 + .002 * i);
    const Fall one = fell_tree(grove, s, {}, {0, .3, 0}, {1, 0, .1});
    std::reverse(grove.trees.begin(), grove.trees.end());
    const Fall two = fell_tree(grove, s, {}, {0, .3, 0}, {1, 0, .1});
    CHECK(one.end == two.end && one.holder == two.holder && one.brushed == two.brushed && length(one.rest.axis - two.rest.axis) == 0);
    CHECK(one.track.size() == two.track.size() && !one.brushed.empty());

    TestWorld glance;
    glance.tree(8, 5, .5, .3);
    const Fall off = fell_tree(glance, s, {}, {0, .3, 0}, {1, 0, 0});
    CHECK(off.end == FallEnd::Ground && off.brushed == std::vector<uint64_t>{8} && off.rest.axis.z < -.01);  // turned away

    TestWorld thin;
    thin.tree(9, 5, 0, .04, 12);
    const Fall past = fell_tree(thin, s, {}, {0, .3, 0}, {1, 0, 0});
    CHECK(past.end == FallEnd::Ground && past.brushed == std::vector<uint64_t>{9});
    CHECK(past.rest.seconds > fell_tree(TestWorld{}, s, {}, {0, .3, 0}, {1, 0, 0}).rest.seconds);

    TestWorld behind;
    behind.tree(10, -5, 0, .3);
    CHECK(fell_tree(behind, s, {}, {0, .3, 0}, {1, 0, 0}).brushed.empty());
}

FT_TEST(field_lodged_tree_is_freed_by_felling_pulling_or_cutting) {
    Stem s = oak_stem();
    TestWorld w;
    w.tree(7, 5, 0, .3);
    const Fall hung = fell_tree(w, s, {}, {0, .3, 0}, {1, 0, 0});
    CHECK(hung.end == FallEnd::Lodged);
    if (hung.end != FallEnd::Lodged) return;

    TestWorld gone = w;
    gone.cut(7);
    const Fall down = holder_gone(gone, s, {}, hung);
    CHECK(down.end == FallEnd::Ground && lowest_gap(gone, down.rest, s) > -.06);
    gone.tree(11, 9, 0, .3);
    CHECK(holder_gone(gone, s, {}, hung).holder == 11);  // caught again further on

    const Fall little = pull_butt(w, s, {}, hung, .5);
    CHECK(little.end == FallEnd::Lodged && little.rest.butt.x < -.45 && little.rest.axis.y < hung.rest.axis.y);
    const Fall far = pull_butt(w, s, {}, hung, 12);
    CHECK(far.end == FallEnd::Ground && lowest_gap(w, far.rest, s) > -.06);
    CHECK(pull_force(s, {}, hung) > 1000);

    Fall f = hung;
    Stem rest = s;
    double cut = 0;
    int cuts = 0;
    while (f.end == FallEnd::Lodged && cuts < 20) {
        const double tilt = f.rest.axis.y;
        f = cut_butt(w, rest, {}, f, 1.5);
        cut += 1.5;
        ++cuts;
        if (f.end == FallEnd::Lodged) CHECK(std::abs(f.rest.axis.y - tilt) < 1e-9 && f.rest.butt.x < 5);
    }
    CHECK(f.end == FallEnd::Ground && cuts > 2 && std::abs(rest.length + cut - s.length) < 1e-9 && rest.mass_kg < s.mass_kg / 2);
}

// ---- hauling ----

namespace {
LogBody pole(double len, double radius, double kg, double x = 0, double z = 0) {  // along z
    LogBody b;
    b.a = {x, radius, z - len / 2}, b.b = {x, radius, z + len / 2};
    b.ra = b.rb = radius;
    b.mass_kg = kg;
    return b;
}
void drop(const TestWorld& w, LogBody& b) {
    b.a.y = w.ground(b.a.x, b.a.z) + b.ra + .05;
    b.b.y = w.ground(b.b.x, b.b.z) + b.rb + .05;
}
int settle(const TestWorld& w, LogBody& b, int most = 3600) {
    Rope none;
    for (int i = 0; i < most; ++i)
        if (haul(w, {}, b, none, {}, 1, false).at_rest) return i;
    return -1;
}
double under(const TestWorld& w, const LogBody& b) {
    double gap = 1e9;
    for (int i = 0; i <= 40; ++i) {
        const DVec3 p = lerp3(b.a, b.b, i / 40.0);
        gap = std::min(gap, p.y - b.radius(i / 40.0) - w.ground(p.x, p.z));
    }
    return gap;
}
// A person walking along `dir`, slowed by what the rope says. Returns metres walked.
double walk(const TestWorld& w, LogBody& b, Rope& r, DVec3& hand, DVec3 dir, double seconds) {
    double gone = 0;
    for (int i = 0; i < seconds * 60; ++i) {
        const HaulTick t = haul(w, {}, b, r, hand, 1, false);
        hand = hand + dir * (1.4 * t.pace / 60);
        hand.y = w.ground(hand.x, hand.z) + 1;
        gone += 1.4 * t.pace / 60;
    }
    return gone;
}
}  // namespace

FT_TEST(field_haul_drags_a_light_log_and_a_heavy_one_stays) {
    TestWorld w;
    LogBody light = pole(3, .12, 110);
    Rope r;
    r.tied = true, r.at = 0, r.length = 3;
    DVec3 hand{0, 1, -1.6};
    const double gone = walk(w, light, r, hand, {0, 0, -1}, 15);
    CHECK_MSG(gone > 6 && light.a.z < -6, "walked " << gone << " butt at " << light.a.z);
    CHECK_MSG(std::abs(light.length() - 3) < .01 && under(w, light) > -.02, light.length() << " gap " << under(w, light));
    CHECK(length(hand - light.a) < 3.6);  // never left behind
    CHECK(r.tension_n > 200 && r.tension_n < HaulRules{}.strength_n);

    LogBody heavy = pole(6, .25, 1100);
    Rope q = r;
    hand = {0, 1, -3.2};
    const double tried = walk(w, heavy, q, hand, {0, 0, -1}, 10);
    CHECK_MSG(tried < 4 && std::abs(heavy.a.z + 3) < .2, "walked " << tried << " butt at " << heavy.a.z);
    CHECK(drag_force(w, {}, heavy, {0, 0, -1}, false) > strength({}, 1) && drag_force(w, {}, light, {0, 0, -1}, false) < strength({}, 1));
    CHECK(strength({}, 0) < strength({}, 1));
    ft::measure("field.haul.tension_110kg", r.tension_n, "N");
}

FT_TEST(field_log_rolls_down_a_slope_until_a_tree_stops_it) {
    TestWorld w;
    w.height = [](double x, double) { return x < 12 ? -.35 * x : -4.2; };
    LogBody b = pole(4, .15, 200);
    drop(w, b);
    CHECK(settle(w, b) > 0);
    CHECK_MSG(b.a.x > 11 && under(w, b) > -.03, "rolled to " << b.a.x << " gap " << under(w, b));
    w.tree(5, 6, 0, .2);
    LogBody c = pole(4, .15, 200);
    drop(w, c);
    CHECK(settle(w, c) > 0);
    CHECK_MSG(lerp3(c.a, c.b, .5).x < 6, "passed the tree to " << c.a.x);
    LogBody d = pole(4, .15, 200);
    d.limbed = false;  // the branches hold it
    drop(w, d);
    CHECK(settle(w, d) > 0 && d.a.x < 1);
}

FT_TEST(field_log_bridges_a_ridge_without_sinking) {
    TestWorld w;
    w.height = [](double, double z) { return 1.2 * std::exp(-z * z / .5); };
    LogBody b = pole(6, .14, 250, 0, .4);
    b.a.y = b.b.y = 2;
    CHECK(settle(w, b) > 0);
    CHECK_MSG(under(w, b) > -.05, "gap " << under(w, b));
    CHECK(std::max(b.a.y, b.b.y) > .8);  // one end is propped up
}

FT_TEST(field_loose_timber_supports_crossings_and_stops_sideways_motion) {
    TestWorld w;
    Rope none;
    LogBody base=pole(3,.1,95);
    base.a={-1.5,.1,0};
    base.b={1.5,.1,0};
    LogBody board=pole(2,.011,4);
    board.half_width=.07;
    board.a={0,.5,-1};
    board.b={0,.5,1};
    for (int i=0;i<180;++i) haul(w,{},board,none,{},1,false,{base});
    CHECK(std::abs(board.a.y-.211)<.002 && std::abs(board.b.y-.211)<.002);
    CHECK(board.still_s>.5 && std::abs(board.length()-2)<.001);
    // Finite, flat ends, including the kerf. Width must not become thickness.
    auto next=board;
    next.a.z+=2.004;
    next.b.z+=2.004;
    CHECK(timber_lift(next,board)<=0);
    next=board;
    next.a.x=next.b.x=.13;
    CHECK(std::abs(timber_lift(next,board)-.022)<1e-6);
    auto sliding=base;
    sliding.a.z=sliding.b.z=-.35;
    sliding.va.z=sliding.vb.z=2;
    bool caught=false;
    for (int i=0;i<100;++i) caught|=haul(w,{},sliding,none,{},1,false,{base}).caught;
    CHECK(caught && sliding.a.z<=-.199 && sliding.b.z<=-.199);
}

FT_TEST(field_rope_bends_round_a_trunk_and_comes_free) {
    TestWorld w;
    w.tree(3, 0, -4, .3);
    LogBody b = pole(2, .1, 60, .05, 0);
    Rope r;
    r.tied = true, r.at = 0, r.length = 10;
    DVec3 hand{.05, 1, -7};
    haul(w, {}, b, r, hand, 1, false);
    CHECK(!r.line.pins.empty());
    const auto p = rope_path(r, hand, b);
    for (size_t i = 1; i < p.size(); ++i) {
        double u;
        CHECK(point_gap(flattened(w.trees[0].foot), flattened(p[i - 1]), flattened(p[i]), u) > .28);
    }
    const double side = r.line.pins.empty() ? 1 : flattened(r.line.pins[0] - w.trees[0].foot).x > 0 ? 1 : -1;
    for (int i = 0; i < 120; ++i) {
        hand.x += side * .1;  // walk out on the side it passes
        haul(w, {}, b, r, hand, 1, false);
    }
    CHECK(r.line.pins.empty());
    Rope again;
    again.tied = true, again.at = 0, again.length = 10;
    b = pole(2, .1, 60, .05, 0);
    hand = {.05, 1, -7};
    haul(w, {}, b, again, hand, 1, false);
    CHECK(!again.line.pins.empty());
    w.cut(3);
    for (int i = 0; i < 30; ++i) haul(w, {}, b, again, hand, 1, false);
    CHECK(again.line.pins.empty());  // a felled tree lets go of the rope
}

namespace {
// How deep any of it is inside a trunk of this girth standing at the origin.
double inside(const RopeLine& line, double radius) {
    double worst = 0, u;
    const auto p = line.path();
    for (size_t i = 1; i < p.size(); ++i)
        worst = std::max(worst, radius - point_gap({}, flattened(p[i - 1]), flattened(p[i]), u));
    return worst;
}
}  // namespace

FT_TEST(field_a_rope_wound_round_a_trunk_stays_wound) {
    for (double girth : {.05, .17, .6}) for (double way : {1., -1.}) {
        TestWorld w;
        w.tree(3, 0, 0, girth, 400);
        RopeLine line;
        const DVec3 knot{0, .8, girth + 2};
        const double out = girth + 1.5;
        auto hand = [&](double turn) { return DVec3{std::sin(turn) * out, 1.1, std::cos(turn) * out}; };
        double worst = 0, longest = 0;
        const double full = 3 * 2 * kPi;
        for (double turn = 0; turn <= full; turn += .02) {
            line.follow(w, hand(way * turn), knot);
            worst = std::max(worst, inside(line, girth));
            // Three and a half turns are longer than three. It never lets go of one on the way.
            if (line.length() < longest - .05) { CHECK(line.length() >= longest - .05); break; }
            longest = std::max(longest, line.length());
        }
        ft::measure(girth < .1 ? "field.rope.inside_post" : girth < .3 ? "field.rope.inside_trunk" : "field.rope.inside_oak", worst * 1000, "mm");
        CHECK(worst < .008);
        // Three turns, less what the first leaves and the last has not taken yet.
        CHECK(line.length() > 2.4 * 2 * kPi * girth + 2 && line.length() < 3 * 2 * kPi * (girth + .04) + out + 2.5);
        CHECK(line.turned() > 5 * kPi / 2);
        const double still = line.length();
        for (int i = 0; i < 600; ++i) line.follow(w, hand(way * full), knot);
        CHECK(std::abs(line.length() - still) < .06);  // standing there changes nothing
        // Pulled hard, it is still round it.
        for (int i = 0; i < 60; ++i) line.follow(w, {0, 1.1, out + i * .03}, knot);
        for (int i = 60; i > 0; --i) line.follow(w, {0, 1.1, out + i * .03}, knot);
        CHECK(line.turned() > 4 * kPi / 2 && inside(line, girth) < .008);
        for (double turn = full; turn >= 0; turn -= .02) line.follow(w, hand(way * turn), knot);  // and walked back off
        for (int i = 0; i < 20; ++i) line.follow(w, hand(0), knot);
        CHECK(line.pins.empty());
    }
}

FT_TEST(field_a_wound_rope_runs_out_and_stops_the_hauler) {
    TestWorld w;
    w.tree(3, 0, 0, .25, 400);
    LogBody b = pole(2, .1, 60, 0, 3);
    Rope r;
    r.tied = true, r.at = 0, r.length = 8;
    DVec3 hand{0, 1, 4.5};
    double turn = 0;
    const double before = length(b.a - DVec3{});
    // Walk round and round the tree. `pace` is what the game lets the hauler do away from the first bend.
    for (int i = 0; i < 60 * 60; ++i) {
        const auto t = haul(w, {}, b, r, hand, 1, false);
        const auto path = rope_path(r, hand, b);
        DVec3 step{std::cos(turn) * .025, 0, -std::sin(turn) * .025};
        const DVec3 line = normalize(flattened(path[1] - path[0]));
        if (const double away = -dot(step, line); away > 0) step = step + line * (away * (1 - t.pace));
        step = step + line * std::min(.02, r.over_m * .2);
        if (flat_length(hand + step) > .55) hand = hand + step;  // the tree is solid to the hauler too
        turn = std::atan2(hand.x, hand.z);
    }
    double run = 0;
    const auto path = rope_path(r, hand, b);
    for (size_t i = 1; i < path.size(); ++i) run += length(path[i] - path[i - 1]);
    ft::measure("field.rope.run_out", run, "m");
    CHECK(run < r.length + .45);           // it never pays out more than there is
    CHECK(r.line.turned() > 2 * kPi);      // and it is still wound
    CHECK(inside(r.line, .25) < .008);
    CHECK(length(b.a - DVec3{}) < before + .2);
}

// ---- framing ----

namespace {
Timber sawn(int32_t mm, int32_t w = 100, int32_t t = 100, uint64_t n = 1) {
    Timber x;
    x.id = uuid7(1, n, n), x.log = uuid7(1, 0, 99);
    x.shape = Shape::Sawn, x.length_mm = mm, x.a_mm = w, x.b_mm = t;
    x.volume_cm3 = (int64_t)mm * w * t / 1000;
    return x;
}
struct Frame {
    TestWorld w;
    FrameRules r;
    std::vector<Member> m;
    uint32_t next = 1;
    Placement put(int32_t mm, DVec3 at, DVec3 dir, int32_t wide = 100, int32_t thick = 100) {
        const Timber t = sawn(mm, wide, thick, next);
        const Placement p = propose(w, r, m, t, at, dir);
        if (p.fits) m.push_back({next, t, p.a, p.b, p.cord});
        ++next;
        return p;
    }
};
}  // namespace

FT_TEST(field_frame_first_post_supports_whole_and_split_logs) {
    Frame f;
    f.w.height = [](double x, double z) { return 178.125 + .13*x - .15*z; };
    for (auto shape : {Shape::Round,Shape::HalfRound,Shape::QuarterRound,Shape::Sawn}) {
        for (int mm : {200,500,2400,4500,4501,6000,8592,12000}) {
            Timber t = sawn(mm,140,100);
            t.shape = shape;
            const auto p = propose(f.w,f.r,{},t,{2,0,1},{0,1,0});
            CHECK_MSG(p.fits && !p.cord, mm << " " << p.why);
            CHECK(p.b.y-p.a.y == mm && p.a.x == p.b.x && p.a.z == p.b.z);
            const double ground = f.w.ground(2,1);
            CHECK(metres(p.a).y < ground && metres(p.b).y > ground);
            const auto s = analyse(f.w,f.r,{{1,t,p.a,p.b,0}});
            CHECK(s[0].stands && s[0].held_by.front().on == Holds::Planted);
        }
    }
}

FT_TEST(field_frame_stands_on_posts_and_refuses_orphans) {
    Frame f;
    CHECK(f.put(2500, {0, 1.8, 0}, {0, 0, -1}).why == "Nothing holds it up");
    CHECK(f.put(2400, {0, 0, 0}, {0, 1, 0}).fits);  // member 2
    const Placement one = f.put(2500, {0, 2.1, 0}, {0, 0, -1});
    CHECK_MSG(!one.fits && one.why == "It would tip over. Give it a second support", one.why);
    CHECK(f.put(2400, {0, 0, -2.4}, {0, 1, 0}).fits);  // member 4
    const Placement beam = f.put(2500, {.1, 2.0, .1}, {0, 0, -1});  // member 5
    CHECK_MSG(beam.fits && beam.cord == 4, beam.why << " cord " << beam.cord);
    CHECK(std::abs(metres(beam.a).y - 2.1) < .01 && std::abs(metres(beam.a).x) < .01);  // snapped to the post heads
    const auto s = analyse(f.w, f.r, f.m);
    CHECK(std::all_of(s.begin(), s.end(), [](const Standing& x) { return x.stands; }));
    CHECK((would_fall(f.w, f.r, f.m, 2) == std::vector<uint32_t>{5}) && would_fall(f.w, f.r, f.m, 5).empty());
    CHECK(f.put(2500, {.1, 2.0, .1}, {0, 0, -1}).why == "Another piece is already there");
}

FT_TEST(field_frame_joints_use_the_distance_between_segments) {
    Frame f;
    for (double x : {0.0, 3.0})
        for (double z : {0.0, -3.0}) CHECK(f.put(2400, {x, 0, z}, {0, 1, 0}).fits);
    CHECK(f.put(3200, {0, 2.1, .1}, {0, 0, -1}).fits && f.put(3200, {3, 2.1, .1}, {0, 0, -1}).fits);
    // A joist between the middles of two beams: far from every centre and end, close to both segments.
    const Placement joist = f.put(3200, {0, 2.2, -1.5}, {1, 0, 0});
    CHECK_MSG(joist.fits && joist.joints.size() == 2, joist.why << " joints " << joist.joints.size());
    for (const Contact& c : joist.joints) CHECK(c.on == Holds::Member && c.v > .3 && c.v < .7);
    const auto falls = would_fall(f.w, f.r, f.m, 1);
    CHECK((falls == std::vector<uint32_t>{5, 7}));  // the beam, and the joist on it
}

FT_TEST(field_frame_middle_post_carries_load_and_shortens_span) {
    Frame f;
    for (double x : {0.,2.,4.}) CHECK(f.put(2400,{x,0,0},{0,1,0}).fits);
    const auto beam=sawn(4000,100,60,4);
    auto preview=propose(f.w,f.r,f.m,beam,{0,2.1,0},{1,0,0},false);
    CHECK_MSG(preview.fits,preview.why);
    f.m.push_back({4,beam,spot({0,2.1,0}),spot({4,2.1,0}),6});
    const auto all=analyse(f.w,f.r,f.m);
    const auto ends=analyse(f.w,f.r,f.m,{{4,{1,3}}});
    CHECK(all[3].stands && all[3].held_by.size()==3);
    CHECK(all[3].strain<1 && ends[3].strain>1);
    const double post=ends[1].load_kg,weight=all[3].load_kg;
    CHECK(std::abs(all[1].load_kg-post-weight*.5)<1e-6);
    CHECK(std::abs(all[0].load_kg-post-weight*.25)<1e-6);
    CHECK(std::abs(all[0].load_kg+all[1].load_kg+all[2].load_kg-3*post-weight)<1e-6);
    std::swap(f.m.back().a,f.m.back().b);
    const auto reversed=analyse(f.w,f.r,f.m);
    for (int i=0;i<3;++i) CHECK(std::abs(all[i].load_kg-reversed[i].load_kg)<1e-6);
    // An upper crosspiece is carried only by the two posts flanking it.
    f.m.push_back({5,sawn(1200,100,100,5),spot({1,2.2,-.6}),spot({1,2.2,.6}),2});
    const auto upper=analyse(f.w,f.r,f.m,{{5,{4}}});
    CHECK(upper[4].stands && upper[4].load_kg>0);
    for (int i=0;i<3;++i) {
        const double expected=i==2?0.:upper[4].load_kg*.5;
        CHECK(std::abs(upper[i].load_kg-all[i].load_kg-expected)<1e-6);
    }
}

FT_TEST(field_frame_cannot_hold_itself_up_in_a_ring) {
    Frame f;  // three pieces in the air, each touching the next, none touching the ground
    auto air = [&](uint32_t id, DVec3 a, DVec3 b) { f.m.push_back({id, sawn(1000, 100, 100, id), spot(a), spot(b), 0}); };
    air(1, {0, 3, 0}, {1, 3, 0});
    air(2, {1, 3, 0}, {.5, 3, .87});
    air(3, {.5, 3, .87}, {0, 3, 0});
    for (const Standing& s : analyse(f.w, f.r, f.m)) CHECK(!s.stands && !s.contacts.empty());
}

FT_TEST(field_frame_respects_trees_rocks_ground_and_load) {
    Frame f;
    f.w.tree(40, 2, 0, .2);
    f.w.tree(41, 2, -3, .2);
    f.w.rocks.push_back({50, {8, .3, 0}, .7});
    CHECK(f.put(2000, {1, .6, 0}, {1, 0, 0}).why == "A tree is in the way");
    CHECK(f.put(2000, {7, .6, 0}, {1, 0, 0}).why == "A rock is in the way");
    const Placement lash = f.put(3400, {2.3, 1.8, .2}, {0, 0, -1});  // a rail lashed between two living trees
    CHECK_MSG(lash.fits && lash.cord == 4, lash.why);
    CHECK(std::count_if(lash.joints.begin(), lash.joints.end(), [](const Contact& c) { return c.on == Holds::Tree; }) == 2);
    f.w.cut(41);
    CHECK(f.m.empty() || !analyse(f.w, f.r, f.m)[0].stands);  // felling a supporting tree drops it

    Frame thin;
    for (double z : {0.0, -5.8}) CHECK(thin.put(2400, {0, 0, z}, {0, 1, 0}).fits);
    const Placement weak = thin.put(6000, {0, 2.1, .1}, {0, 0, -1}, 100, 40);
    CHECK_MSG(!weak.fits && weak.strain > 1, weak.why << " " << weak.strain);
    CHECK(thin.put(6000, {0, 2.1, .1}, {0, 0, -1}, 200, 200).fits);

    Frame hill;
    hill.w.height = [](double x, double) { return .7 * x; };
    const Placement post = hill.put(2400, {2, 0, 0}, {0, 1, 0});
    CHECK(post.fits && std::abs(metres(post.a).y - (1.4 - hill.r.plant_m)) < .01);
    CHECK(hill.put(3000, {0, .1, 0}, {1, 0, 0}).why == "The ground is in the way");
    CHECK(hill.put(3000, {0, .1, 0}, {1, .7, 0}).fits);  // lying along the slope
    CHECK(!propose(hill.w, hill.r, {}, sawn(2000), {}, {}).fits);
}
