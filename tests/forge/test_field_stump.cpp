// Stumps take up room. A felled stem comes to rest clear of its own, loose logs stop against one or lie over
// it, and boards are never stacked on one.
#include <algorithm>
#include <cmath>

#include "FieldCamp.hpp"

using namespace fieldfx;

namespace {
double peg(const LogBody& b, double u) { return b.radius(u); }
// How far a round log is inside an upright stump, by sampling points along it. Zero when it is clear.
double inside(const LogBody& b, const Stump& s) {
    double deep = 0;
    for (int i = 0; i <= 200; ++i) {
        const double u = i / 200.;
        const DVec3 p = lerp3(b.a, b.b, u), axis = normalize(b.b - b.a);
        const double r = peg(b, u), low = p.y - r * std::sqrt(std::max(0., 1 - axis.y * axis.y));
        const double up = s.foot.y + s.height - low;                                       // it would have to rise
        // Sideways: the disc at this place reaches its radius only across the log.
        DVec3 d = flattened(p - s.foot);
        const double gap = length(d);
        d = gap > 1e-6 ? d * (1 / gap) : DVec3{1, 0, 0};
        const double side = s.radius + r * length(cross(d, normalize(flattened(axis)))) - gap;
        deep = std::max(deep, std::min(up, side));
    }
    return deep;
}
LogBody where(const Camp& c, uint32_t id) {
    for (const auto& [i, b] : c.field->moving())
        if (i == id) return b;
    const Log& l = c.wood(id);
    LogBody b;
    b.a = metres(l.a), b.b = metres(l.b), b.ra = l.timber.a_mm * .0005, b.rb = l.timber.b_mm * .0005;
    return b;
}
FieldRules camp_rules() {
    FieldRules r;
    r.freight = true;
    return r;
}
uint32_t limbed(Camp& c, uint64_t tree, const DVec3& butt, const DVec3& dir, int32_t dbh = 260, int32_t height = 7000, bool branches = false) {
    StemFact s = c.stem(tree, {0, 0, 0}, dbh, height);
    if (!branches) s.branches_cm3 = 0;
    const double len = s.timber.length_mm * .001;
    const DVec3 tip = butt + normalize(dir) * len;
    s.butt = {butt.x, c.world.ground(butt.x, butt.z) + s.timber.a_mm * .0005, butt.z};
    s.tip = {tip.x, c.world.ground(tip.x, tip.z) + s.timber.b_mm * .0005, tip.z};
    const double k = len / length(s.tip - s.butt);
    s.tip = s.butt + (s.tip - s.butt) * k;
    const Report r = c.adopt(s);
    CHECK_MSG(r.phase == Phase::Done, said(r));
    c.tick();
    return r.made;
}
}  // namespace

// ---- a tree comes down ----

FT_TEST(fall_rests_on_what_holds_it_either_side_of_its_balance) {
    // Level ground: it lies along it.
    RestLine flat = rest_line(std::vector<double>(11, .2), .3);
    CHECK(std::abs(flat.butt - .2) < 1e-9 && std::abs(flat.rise) < 1e-9);
    // A log near the butt: the heavy side tips down beyond it and the butt is lifted.
    std::vector<double> need(11, .2);
    need[1] = .6;
    RestLine over = rest_line(need, .3);
    CHECK_MSG(over.butt > .6 && over.rise < 0, over.butt << " " << over.rise);
    CHECK(std::abs(over.butt + over.rise - .2) < 1e-9);
    // Beyond the balance: the butt stays down and the top is held up.
    need.assign(11, .2), need[6] = .8;
    RestLine top = rest_line(need, .3);
    CHECK(std::abs(top.butt - .2) < 1e-9 && std::abs(top.rise - 1.) < 1e-9);
    // Never inside anything, whatever the ground.
    for (int k = 0; k < 40; ++k) {
        for (size_t i = 0; i < need.size(); ++i) need[i] = .3 * std::sin(i * (1.1 + k * .13)) + .2 * std::cos(i * i * .37 + k);
        const RestLine l = rest_line(need, .1 + .02 * k);
        int held = 0;
        for (size_t i = 0; i < need.size(); ++i) {
            const double room = l.butt + l.rise * i / 10. - need[i];
            CHECK_MSG(room > -1e-9, room);
            held += room < 1e-9;
        }
        CHECK(held >= 2);
    }
}

FT_TEST(fall_ends_ahead_of_its_own_stump) {
    const Stem s{12, .21, 2.4, 4, 700};
    struct Case { const char* name; std::function<double(double, double)> ground; };
    const Case cases[] = {{"level", [](double, double) { return 0.; }},
                          {"uphill", [](double x, double) { return .22 * x; }},
                          {"downhill", [](double x, double) { return -.25 * x; }},
                          {"across", [](double x, double z) { return .05 * x + .3 * z; }},
                          {"rough", [](double x, double z) { return .12 * std::sin(x * 1.3) + .1 * std::cos(z * 1.9); }}};
    for (const Case& k : cases)
        for (double bearing : {0., 1.1, 2.4, 4.}) {
            const DVec3 dir{std::cos(bearing), 0, std::sin(bearing)};
            const Stump stump{7, {0, k.ground(0, 0), 0}, .21, .3};
            const FallPose rest = come_to_rest(s, stump.foot + DVec3{0, .3, 0}, stump.radius, dir,
                                               [&](double d, const DVec3& p) { return k.ground(p.x, p.z) + s.radius_at(d); });
            LogBody b;
            b.a = rest.butt, b.b = rest.butt + rest.axis * s.length, b.ra = s.butt_radius, b.rb = .02;
            CHECK_MSG(inside(b, stump) < .01, k.name << " " << bearing << ": " << inside(b, stump) << " inside its stump");
            CHECK_MSG(flat_length(rest.butt - stump.foot) < .6, "it flew " << flat_length(rest.butt - stump.foot));
            CHECK(dot(normalize(flattened(rest.axis)), dir) > .9999 && std::abs(length(rest.axis) - 1) < 1e-9);
            for (int i = 0; i <= 24; ++i) {
                const DVec3 p = rest.butt + rest.axis * (s.length * i / 24);
                CHECK_MSG(p.y + .02 > k.ground(p.x, p.z) + s.radius_at(s.length * i / 24), k.name << " in the ground at " << i);
            }
        }
}

// ---- loose timber ----

FT_TEST(field_logs_stop_against_a_stump_or_ride_over_it) {
    for (double aside : {0., .12, .3})
        for (double tall : {.3, .12}) {
            Camp c(camp_rules());
            c.give({{item::Rope, 1}});
            const Stump stump{91, {-3, 0, aside}, .2, tall};
            c.world.stumps_left = {stump};
            const uint32_t log = limbed(c, 2200, {0, 0, 0}, {1, 0, 0});
            c.stand({-.8, 0, 0});
            c.tick();
            DONE(c.act(Do::Tie, log));
            c.who.brace = true;
            double worst = 0, fastest = 0;
            for (int i = 0; i < 60 * 25; ++i) {
                c.stand(c.who.feet + DVec3{-1.2 / 60 * c.field->view().pace, 0, 0});
                c.tick();
                const LogBody b = where(c, log);
                worst = std::max(worst, inside(b, stump));
                fastest = std::max({fastest, length(b.va), length(b.vb)});
            }
            CHECK_MSG(worst < .03, "stump " << tall << " at " << aside << ": " << worst << " inside it");
            CHECK_MSG(fastest < 4, "thrown at " << fastest);
            DONE(c.act(Do::Untie));
            c.wait(400);
            CHECK_MSG(c.field->moving().empty(), "never comes to rest");
            CHECK_MSG(inside(where(c, log), stump) < .02, "settled " << inside(where(c, log), stump) << " inside it");
        }
}

FT_TEST(field_a_stump_stops_a_rolling_log) {
    Camp c(camp_rules());
    c.world.height = [](double, double z) { return -.3 * z; };
    const Stump stump{92, {1.2, -.3 * 2.2, 2.2}, .22, .3};
    c.world.stumps_left = {stump};
    c.tools();
    const uint32_t log = limbed(c, 2201, {0, 0, 0}, {1, 0, 0}, 260, 4200, true);
    c.stand({0, 0, -.8});
    c.tick();
    DONE(c.act(Do::Limb, log));  // the branches held it
    double worst = 0;
    for (int i = 0; i < 600; ++i) c.tick(), worst = std::max(worst, inside(where(c, log), stump));
    CHECK_MSG(worst < .04, worst << " inside it");
    const LogBody b = where(c, log);
    double u;
    point_gap(stump.foot, b.a, b.b, u);
    CHECK_MSG(lerp3(b.a, b.b, .5).z > .5 && lerp3(b.a, b.b, u).z < stump.foot.z, "it lies at " << lerp3(b.a, b.b, u).z);
}

FT_TEST(field_wood_saved_inside_a_stump_comes_out_calmly) {
    Camp c(camp_rules());
    c.give({{item::Rope, 1}});
    const Stump stump{93, {0, 0, 0}, .2, .3};  // where older camps left their trunks
    const uint32_t log = limbed(c, 2202, {0, 0, 0}, {1, 0, 0});
    c.world.stumps_left = {stump};
    c.stand({0, 0, .9});
    c.tick();
    DONE(c.act(Do::Tie, log));
    double fastest = 0;
    for (int i = 0; i < 400; ++i) {
        c.tick();
        const LogBody b = where(c, log);
        fastest = std::max({fastest, length(b.va), length(b.vb)});
    }
    CHECK_MSG(fastest < 1.5, "thrown at " << fastest);
    CHECK_MSG(inside(where(c, log), stump) < .02, "still " << inside(where(c, log), stump) << " inside it");
}

FT_TEST(field_boards_are_not_stacked_on_a_stump) {
    Camp c(camp_rules());
    c.tools();
    const uint32_t tree = limbed(c, 2203, {.3, 0, 0}, {1, 0, 0}, 360, 12'000);
    c.stand({1, 0, 1});
    c.tick();
    const Report cut = c.cut(tree, 2200);
    DONE(cut);
    if (!cut.made) return;
    c.wait(200);
    c.world.stumps_left = {{94, {.1, 0, 0}, .2, .3}, {95, {1.2, 0, .5}, .15, .3}};
    DONE(c.act(Do::Mill, cut.made));
    int boards = 0;
    for (const auto& [id, l] : c.field->state().logs) {
        if (l.timber.shape != Shape::Sawn) continue;
        ++boards;
        for (const Stump& s : c.world.stumps_left) {
            double u;
            const double gap = point_gap(flattened(s.foot), flattened(metres(l.a)), flattened(metres(l.b)), u);
            CHECK_MSG(gap > s.radius + l.timber.a_mm * .0005 - .01, "board " << id << " is " << gap << " from a stump");
        }
    }
    CHECK(boards >= 8 && c.wood_balances());
}
