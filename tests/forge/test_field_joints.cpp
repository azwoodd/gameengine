// The real surfaces of timber, pieces laid flush on them, and nails that hold by where and how deep they go.
#include <cmath>

#include "FieldCamp.hpp"

using namespace forge;
using namespace forge::play;
using namespace fieldfx;

namespace {

Timber sawn(int32_t length_mm, int32_t wide, int32_t thick) {
    Timber t;
    t.shape = Shape::Sawn, t.length_mm = length_mm, t.a_mm = wide, t.b_mm = thick;
    t.volume_cm3 = int64_t(length_mm) * wide * thick / 1000;
    return t;
}
bool near(const DVec3& a, const DVec3& b, double d = 1e-6) { return length(a - b) < d; }

// Puts a ready sawn piece into the camp without milling it. It is part of the saved state from the start.
struct Yard {
    Camp c;
    uint32_t next = 900;
    Yard() {
        c.goods = {{item::Hammer, 1}, {item::Nail, 12}};
        c.start();
        c.stand({0, 0, -1.2});
    }
    uint32_t add(const Timber& shape, const DVec3& a, const DVec3& b, int twist) {
        Member m;
        m.id = next++;
        m.timber = shape;
        m.timber.id = m.timber.log = c.ids.make(m.id, 0);
        m.a = spot(a), m.b = spot(b);
        pieces.push_back({m, twist});
        put(pieces.back());
        return m.id;
    }
    uint32_t post(double x, double high = 1.6) { return add(sawn(int(high * 1000) + 350, 100, 100), {x, -.35, 0}, {x, high, 0}, 0); }
    bool reload(std::string& err) {
        c.field = std::make_unique<Field>(c.cfg, c.world, c.ground, c.ids);
        c.give(c.goods);
        for (const auto& p : pieces) put(p);
        for (const Change& change : c.saved) {
            Change back;
            const auto bytes = encode_change(change, c.cfg.landing);
            if (!decode_change(bytes.data(), bytes.size(), c.cfg.landing, back) || !(back == change)) return err = "encoding", false;
            if (!c.field->replay(back, err)) return false;
        }
        c.listen();
        return true;
    }
    // A blow where the view from `eye` towards `p` meets the piece.
    Order blow(uint32_t piece, const DVec3& p, Do what = Do::Nail) {
        Order o{what};
        o.target = piece;
        o.at = p + DVec3{0, 0, -1.1};
        o.dir = {0, 0, 1};
        return o;
    }
    const FieldState& s() { return c.field->state(); }
    std::vector<std::pair<Member, int>> pieces;
    void put(const std::pair<Member, int>& p) {
        auto& s = const_cast<FieldState&>(c.field->state());
        s.members[p.first.id] = p.first;
        if (p.second) s.twists[p.first.id] = p.second;
        s.next_id = std::max(s.next_id, p.first.id + 1);
        s.wood_in += p.first.timber.volume_cm3;
        if (p.first.b.y - p.first.a.y < p.first.timber.length_mm * .9) s.unsecured[p.first.id] = 3600;
    }
};

}  // namespace

FT_TEST(field_timber_a_view_meets_the_face_edge_or_end_it_looks_at) {
    const Timber t = sawn(2000, 200, 30);
    // Upright and unturned: wide across x, thin through z.
    const Solid s = solid_of(t, {1, 0, 0}, {1, 2, 0}, 0);
    auto hit = meet(s, {1.05, 1, -3}, {0, 0, 1}, 9);
    CHECK(hit && hit->side == Side::Wide && near(hit->p, {1.05, 1, -.015}) && near(hit->normal, {0, 0, -1}) && std::abs(hit->u - .5) < 1e-9);
    CHECK(hit && std::abs(hit->out - hit->in - .03) < 1e-9);
    hit = meet(s, {-3, .5, .01}, {1, 0, 0}, 9);
    CHECK(hit && hit->side == Side::Edge && near(hit->p, {.9, .5, .01}));
    hit = meet(s, {1.02, 5, 0}, {0, -1, 0}, 9);
    CHECK(hit && hit->side == Side::End && near(hit->normal, {0, 1, 0}));
    CHECK(!meet(s, {1.2, 1, -3}, {0, 0, 1}, 9));
    // A quarter turn swaps the width and the thickness.
    const Solid q = solid_of(t, {1, 0, 0}, {1, 2, 0}, 90);
    CHECK(!meet(q, {1.05, 1, -3}, {0, 0, 1}, 9));
    CHECK(std::abs(reach_along(q, {0, 0, 1}, .5) - .1) < 1e-9 && std::abs(reach_along(q, {1, 0, 0}, .5) - .015) < 1e-9);
    // A round log narrows towards the tip.
    Timber log;
    log.shape = Shape::Round, log.length_mm = 3000, log.a_mm = 300, log.b_mm = 200;
    const Solid r = solid_of(log, {0, 1, 0}, {3, 1, 0}, 0);
    hit = meet(r, {1.5, 4, 0}, {0, -1, 0}, 9);
    CHECK(hit && hit->side == Side::Round && std::abs(hit->p.y - 1.125) < 1e-6 && hit->normal.y > .99);
    // Half a log: the flat face is half a radius below the middle of the piece, the bark above.
    Timber half = log;
    half.shape = Shape::HalfRound, half.b_mm = 300;
    const Solid h = solid_of(half, {0, 0, 0}, {0, 3, 0}, 0);
    hit = meet(h, {0, 1, -3}, {0, 0, 1}, 9);
    CHECK(hit && hit->side == Side::Split && std::abs(hit->p.z + .075) < 1e-9 && std::abs(hit->out - hit->in - .15) < 1e-9);
}

FT_TEST(field_timber_lies_flush_on_any_face_at_any_angle) {
    const Timber board = sawn(1800, 160, 25);
    for (int face = 0; face < 24; ++face) for (int way = 0; way < 12; ++way) for (int quarter = 0; quarter < 2; ++quarter) {
        const double a = face * .7, b = std::sin(face * 1.7) * 1.2, c = way * kPi / 6;
        const DVec3 n = normalize(DVec3{std::cos(a) * std::cos(b), std::sin(b), std::sin(a) * std::cos(b)});
        const DVec3 t = normalize(cross(n, std::abs(n.y) < .9 ? DVec3{0, 1, 0} : DVec3{1, 0, 0})), s = cross(n, t);
        const DVec3 dir = t * std::cos(c) + s * std::sin(c), p{3, 2, 1};
        const int twist = twist_to(dir, n, quarter);
        const Lay lay = lay_on(board, p, n, dir, twist, .3);
        CHECK(std::abs(length(lay.b - lay.a) - 1.8) < 1e-9 && std::abs(dot(normalize(lay.b - lay.a), n)) < 1e-6);
        const Solid solid = solid_of(board, lay.a, lay.b, twist);
        // Its nearest side touches the surface. Whole degrees leave under a millimetre.
        const double off = dot(lerp3(lay.a, lay.b, .3) - p, n);
        CHECK(std::abs(off - reach_along(solid, -n, .3)) < 1e-9);
        CHECK_MSG(std::abs(off - (quarter ? .08 : .0125)) < .0011, face << " " << way << " " << quarter << " off " << off);
    }
    // A tapered log rests on its side, not on its axis.
    Timber log;
    log.shape = Shape::Round, log.length_mm = 4000, log.a_mm = 200, log.b_mm = 120;
    const Lay lay = lay_on(log, {}, {0, 1, 0}, {1, 0, 0}, 0, .5);
    CHECK(std::abs(lay.a.y - .1) < .001 && std::abs(lay.b.y - .06) < .001);
    // A rafter from a low plate to a high ridge touches both, and refuses to be too short.
    const auto rafter = lay_between(sawn(3000, 100, 50), {0, 1, 0}, {0, 1, 0}, {2, 2, 0}, {0, 1, 0}, 0, 0);
    CHECK(rafter.has_value());
    if (rafter) {
        const DVec3 along = normalize(rafter->b - rafter->a);
        CHECK(std::abs(along.y / along.x - .5) < .02);
        for (const DVec3& p : {DVec3{0, 1, 0}, DVec3{2, 2, 0}}) {
            double u;
            CHECK(std::abs(point_gap(p, rafter->a, rafter->b, u) - .025) < .003);
        }
    }
    CHECK(!lay_between(sawn(2000, 100, 50), {0, 1, 0}, {0, 1, 0}, {2, 2, 0}, {0, 1, 0}, 0, 0));
}

FT_TEST(field_timber_a_nail_holds_by_how_deep_it_reaches) {
    const Solid post = solid_of(sawn(2000, 100, 100), {0, 0, 0}, {0, 2, 0}, 0);
    const Solid board = solid_of(sawn(1000, 150, 25), {-.5, 1, -.0625}, {.5, 1, -.0625}, twist_to({1, 0, 0}, {0, 0, -1}));
    CHECK(overlap(board, post) < 1e-6);
    const std::vector<std::pair<uint32_t, Solid>> near_by{{7, post}};
    auto at = meet(board, {.02, 1.03, -2}, {0, 0, 1}, 9);
    CHECK(at.has_value());
    auto path = nail_path(board, *at, {0, 0, 1}, near_by);
    CHECK_MSG(path.why.empty() && path.with == 7, path.why);
    CHECK(path.spike.through == 25 && path.spike.thick == 100 && path.spike.length == kNailMost);
    CHECK(path.spike.y == 520 && std::abs(std::abs(path.spike.x) - 30) <= 1);
    double was = -1;
    for (int depth : {0, 28, 36, 56, 84, 110}) {
        path.spike.depth = depth;
        const double hold = nail_hold_kg(path.spike);
        CHECK(depth < 37 ? hold == 0 : hold > was);
        was = hold;
    }
    // Beside the post there is nothing behind the board.
    at = meet(board, {.2, 1, -2}, {0, 0, 1}, 9);
    CHECK(!nail_path(board, *at, {0, 0, 1}, near_by).why.empty());
    // A slanting blow still finds the post from just outside it.
    at = meet(board, {.07, 1, -2}, {0, 0, 1}, 9);
    path = nail_path(board, *at, normalize(DVec3{-.8, 0, 1}), near_by);
    CHECK_MSG(path.why.empty() && std::abs(path.spike.dy) > 300, path.why);
    // Through 150 mm of beam no nail reaches anything.
    const Solid beam = solid_of(sawn(1000, 150, 150), {-.5, 1, -.125}, {.5, 1, -.125}, 0);
    at = meet(beam, {0, 1, -2}, {0, 0, 1}, 9);
    CHECK(nail_path(beam, *at, {0, 0, 1}, near_by).why.find("thick") != std::string::npos);
}

FT_TEST(field_one_nail_is_a_hinge_and_two_posts_carry_a_rail) {
    for (bool second : {false, true}) {
        Yard y;
        const auto left = y.post(0), right = y.post(1.5);
        const auto rail = y.add(sawn(1900, 150, 25), {-.2, 1, -.0625}, {1.7, 1, -.0625}, twist_to({1, 0, 0}, {0, 0, -1}));
        const uint64_t joint = uint64_t(left) << 32 | rail;
        std::string err;
        // Blow by blow. One nail is paid for once, and each blow survives a reload.
        auto seen = y.c.field->preview(y.blow(rail, {.01, 1.02, 0}));
        CHECK_MSG(seen.ok() && seen.support == left && seen.nail && seen.nail->depth == kNailBlow, seen.text);
        y.c.store_works = false;
        DENIED(y.c.act(y.blow(rail, {.01, 1.02, 0})), Deny::NotSaved);
        CHECK(y.s().spikes.empty() && y.c.have(item::Nail) == 12);
        y.c.store_works = true;
        for (int i = 1; i <= 4; ++i) {
            DONE(y.c.act(y.blow(rail, {.01, 1.02, 0})));
            CHECK_MSG(y.reload(err), err);
            CHECK(y.c.have(item::Nail) == 11 && y.s().spikes.at(joint).size() == 1);
            CHECK(y.s().spikes.at(joint)[0].depth == std::min(kNailMost, i * kNailBlow));
            CHECK(y.s().fastened.contains(rail) == (i >= 2));
            CHECK(y.s().unsecured.contains(rail));  // one nail is not enough to take the brace away
        }
        DENIED(y.c.act(y.blow(rail, {.016, 1.018, 0})), Deny::NoFit);  // the wood would split
        DENIED(y.c.act(y.blow(rail, {.75, 1, 0})), Deny::NoFit);       // nothing behind
        if (second) {
            for (int i = 0; i < 2; ++i) DONE(y.c.act(y.blow(rail, {1.5, 1, 0})));
            CHECK(!y.s().unsecured.contains(rail) && y.s().fastened.at(rail).size() == 2);
            y.c.wait(3800);
            CHECK(metres(y.s().members.at(rail).b).y > .99 && y.s().spikes.contains(uint64_t(right) << 32 | rail));
            // Take the far post away and the rail hangs from the nail in the near one.
            DONE(y.c.act(Do::Remove, right));
            y.c.wait(5);
            CHECK(y.s().members.contains(rail) && y.s().fastened.at(rail) == std::set<uint32_t>{left});
            CHECK(y.s().spikes.size() == 1 && y.s().spikes.contains(joint));
            CHECK(metres(y.s().members.at(rail).b).y < .35);
        }
        CHECK_MSG(y.reload(err), err);
        const auto hash = state_hash(y.s());
        CHECK_MSG(y.reload(err), err);
        CHECK(hash == state_hash(y.s()));
        if (second) continue;
        // When the brace runs out the rail turns about its nail until it meets the ground or hangs.
        y.c.wait(3800);
        const Member& m = y.s().members.at(rail);
        const DVec3 a = metres(m.a), b = metres(m.b);
        CHECK_MSG(b.y < .35 && a.y > 1.02 && std::abs(a.z + .0625) < .003 && std::abs(b.z + .0625) < .003, a.y << " " << b.y << " " << b.z);
        double u;
        CHECK(point_gap({.01, 1.02, -.0625}, a, b, u) < .05);  // still about the nail
        CHECK(!y.c.field->swings().empty() && std::abs(y.c.field->swings().back().turn) > .4);
        const auto rest = m;
        y.c.wait(300);
        CHECK(y.s().members.at(rail) == rest);  // and stays there
        CHECK_MSG(y.reload(err), err);
        CHECK(y.s().members.at(rail) == rest);
        // Taking it down gives the nail back.
        DONE(y.c.act(Do::Remove, rail));
        CHECK(y.c.have(item::Nail) == 12 && y.s().spikes.empty());
    }
}

FT_TEST(field_nails_spread_apart_hold_a_bracket_and_give_under_load) {
    Yard y;
    const auto post = y.post(0);
    const int flat = twist_to({1, 0, 0}, {0, 0, -1});
    const auto arm = y.add(sawn(700, 150, 25), {-.06, 1, -.0625}, {.64, 1, -.0625}, flat);
    const std::vector<DVec3> places{{-.03, 1.06, 0}, {.035, .94, 0}, {.035, 1.06, 0}, {-.03, .94, 0}};
    int driven = 0;
    for (const auto& p : places) {
        for (int i = 0; i < 4; ++i) DONE(y.c.act(y.blow(arm, p)));
        ++driven;
        if (!y.s().unsecured.contains(arm)) break;
    }
    CHECK_MSG(driven >= 2 && driven <= 4 && !y.s().unsecured.contains(arm), "nails " << driven);
    y.c.wait(3800);
    CHECK(metres(y.s().members.at(arm).b).y > .99);
    // A heavy beam across its end is more than the bracket can stand.
    y.add(sawn(3000, 200, 200), {.5, 1.175, -1.6}, {.5, 1.175, 1.4}, 0);
    const_cast<FieldState&>(y.s()).unsecured.clear();
    const auto loaded = y.next - 1;
    DONE(y.c.act(y.blow(arm, places[0], Do::DrawNail)));
    y.c.wait(3800);
    CHECK(!y.s().members.contains(loaded));
    CHECK(y.s().members.contains(post));
}

FT_TEST(field_a_nail_from_behind_holds_the_piece_that_waits) {
    Yard y;
    // Thin stakes with the rail on their far side, so that the nails go in through the stakes.
    const auto stake = [&](double x) { return y.add(sawn(1950, 90, 40), {x, -.35, 0}, {x, 1.6, 0}, 0); };
    const auto left = stake(0), right = stake(1.5);
    const auto rail = y.add(sawn(1900, 120, 50), {-.2, 1, .045}, {1.7, 1, .045}, twist_to({1, 0, 0}, {0, 0, -1}));
    std::string err;
    for (double x : {0., 1.5}) {
        const auto post = x > 0 ? right : left;
        const auto seen = y.c.field->preview(y.blow(post, {x + .01, 1.02, 0}));
        CHECK_MSG(seen.ok() && seen.support == post && seen.nail && seen.nail->back == 1, seen.text);
        for (int i = 0; i < 4; ++i) {
            const Order o = y.blow(post, {x + .01, 1.02, 0});
            if (y.c.field->preview(o).ok()) DONE(y.c.act(o));
        }
        CHECK_MSG(y.reload(err), err);
        CHECK(y.s().spikes.at(uint64_t(post) << 32 | rail).size() == 1 && y.s().fastened.at(rail).contains(post));
        CHECK(!y.s().fastened.contains(post));
        CHECK(y.s().unsecured.contains(rail) == (x == 0));
    }
    y.c.wait(3800);
    CHECK(std::abs(metres(y.s().members.at(rail).a).y - 1) < .001);
    DONE(y.c.act(y.blow(right, {1.51, 1.02, 0}, Do::DrawNail)));
    CHECK(y.s().fastened.at(rail).size() == 1 && !y.s().unsecured.contains(rail));
    y.c.wait(5);
    CHECK(metres(y.s().members.at(rail).b).y < .4);  // it turned at once about the nail that is left
    CHECK_MSG(y.reload(err), err);
    CHECK(metres(y.s().members.at(rail).b).y < .4);
}

FT_TEST(field_a_lean_to_of_single_nails_stands_and_comes_down_piece_by_piece) {
    Yard y;
    y.c.goods = {{item::Hammer, 1}, {item::Nail, 60}};
    y.c.give({{item::Nail, 48}});
    auto post = [&](double x, double z, double high) {
        return y.add(sawn(int(high * 1000) + 350, 100, 100), {x, -.35, z}, {x, high, z}, 0);
    };
    const uint32_t posts[] = {post(0, 0, 1.62), post(1.6, 0, 1.62), post(0, 1.4, 1.32), post(1.6, 1.4, 1.32)};
    const DVec3 up{0, 1, 0}, north{0, 0, -1}, south{0, 0, 1};
    const Timber beam = sawn(1900, 150, 50), rafter = sawn(1900, 100, 50), board = sawn(1900, 150, 25);
    const auto front = y.add(beam, {-.15, 1.5, -.075}, {1.75, 1.5, -.075}, twist_to({1, 0, 0}, north));
    const auto back = y.add(beam, {-.15, 1.2, 1.475}, {1.75, 1.2, 1.475}, twist_to({1, 0, 0}, south));
    // Rafters rest on the top edges of both beams, at whatever slope that gives.
    const DVec3 slope = normalize(DVec3{0, -.3, 1.55}), roof = normalize(cross(slope, DVec3{1, 0, 0}));
    std::vector<uint32_t> rafters, boards;
    for (double x : {.15, .8, 1.45}) {
        const int twist = twist_to(slope, up);
        const auto lay = lay_between(rafter, {x, 1.575, -.075}, up, {x, 1.275, 1.475}, up, twist, 0);
        CHECK(lay.has_value());
        rafters.push_back(y.add(rafter, lay->a, lay->b, twist));
    }
    auto solid = [&](uint32_t id) {
        const auto& m = y.s().members.at(id);
        const auto t = y.s().twists.find(id);
        return solid_of(m.timber, metres(m.a), metres(m.b), t == y.s().twists.end() ? 0 : t->second);
    };
    y.c.stand({.8, 0, .7});
    int blows = 0;
    // Drives one nail home where the view down `way` meets the piece.
    auto nail = [&](uint32_t piece, const DVec3& p, const DVec3& way) {
        const size_t had = y.c.have(item::Nail);
        for (int i = 0; i < 4; ++i) {
            Order o{Do::Nail};
            o.target = piece, o.at = p - way * .5, o.dir = way;
            if (!y.c.field->preview(o).ok()) break;
            DONE(y.c.act(o));
            ++blows;
        }
        CHECK_MSG(y.c.have(item::Nail) == int64_t(had) - 1, "piece " << piece << " nail at " << p.x << " " << p.y << " " << p.z << ": " << y.c.field->preview([&] {
            Order o{Do::Nail};
            o.target = piece, o.at = p - way * .5, o.dir = way;
            return o;
        }()).text);
    };
    for (double x : {.01, 1.59}) nail(front, {x, 1.5, -.1}, south), nail(back, {x, 1.2, 1.5}, north);
    const DVec3 down = roof * (roof.y > 0 ? -1. : 1.);
    for (size_t i = 0; i < rafters.size(); ++i) {
        const auto s = solid(rafters[i]);
        for (double z : {-.075, 1.475}) nail(rafters[i], lerp3(s.a, s.b, (z - s.a.z) / (s.b.z - s.a.z)) - down * .025, down);
    }
    for (int i = 0; i < 4; ++i) {  // boards edge to edge up the slope
        const auto s = solid(rafters[1]);
        const DVec3 at = lerp3(s.a, s.b, .22 + i * .152 / s.length) - down * .025;
        const int twist = twist_to({1, 0, 0}, down * -1);
        const auto lay = lay_on(board, at, down * -1, {1, 0, 0}, twist, .5);
        boards.push_back(y.add(board, lay.a, lay.b, twist));
        for (double x : {.15, .8, 1.45}) nail(boards.back(), DVec3{x, at.y, at.z} - down * .025, down);
    }
    CHECK_MSG(y.s().spikes.size() == 4 + 6 + 12 && y.s().unsecured.empty(), "joints " << y.s().spikes.size() << " waiting " << y.s().unsecured.size());
    const auto built = y.s().members;
    y.c.wait(4000);
    CHECK(y.s().members == built);
    std::string err;
    CHECK_MSG(y.reload(err), err);
    CHECK(y.s().members == built);
    // Walk off with a corner post. Nothing is left hanging in the air, and no nail is lost.
    y.c.stand({.8, 0, 2.1});
    DONE(y.c.act(Do::Remove, posts[3]));
    y.c.wait(600);
    const auto left = y.s().members;
    CHECK(!left.contains(posts[3]) && left.contains(posts[0]) && left.contains(posts[1]) && left.contains(front));
    CHECK_MSG(!left.contains(back) || metres(left.at(back).b).y < .6, "the back beam floats at " << metres(left.at(back).b).y);
    int64_t nails = y.c.have(item::Nail);
    for (const auto& [joint, list] : y.s().spikes) nails += int64_t(list.size());
    for (const auto& [id, pile] : y.s().piles) nails += count_of(pile.stock, item::Nail);
    CHECK_MSG(nails == 60, "nails " << nails);
    CHECK_MSG(y.reload(err), err);
    CHECK(y.s().members == left);
}

FT_TEST(field_built_timber_is_cut_through_and_the_joints_stay_with_their_halves) {
    for (const bool saw : {true, false}) {
        Yard y;
        const ItemId tool = saw ? item::Saw : item::Axe;
        y.c.goods = {{item::Hammer, 1}, {item::Nail, 12}, {tool, 1}};
        y.c.give({{tool, 1}});
        const auto left = y.post(0), right = y.post(1.5);
        const auto rail = y.add(sawn(1900, 150, 25), {-.2, 1, -.0625}, {1.7, 1, -.0625}, twist_to({1, 0, 0}, {0, 0, -1}));
        for (double x : {0., 1.5}) for (int i = 0; i < 4; ++i) DONE(y.c.act(y.blow(rail, {x + .01, 1.02, 0})));
        CHECK(y.s().spikes.size() == 2 && !y.s().unsecured.contains(rail));
        const int64_t wood = standing_wood(y.s());
        const Timber was = y.s().members.at(rail).timber;

        Order cut{Do::Sever};
        cut.target = rail, cut.item = tool, cut.mm[0] = 600;
        DENIED(y.c.act([&] { Order o = cut; o.mm[0] = 90; return o; }()), Deny::TooSmall);
        DENIED(y.c.act([&] { Order o = cut; o.item = item::Hammer; return o; }()), Deny::NeedsTool);
        y.c.stand({.4, 0, -1});
        const auto first = y.c.once(cut);
        CHECK_MSG(first.phase == Phase::Struck && first.left >= 1, first.text);
        CHECK(y.s().marks.size() == 1 && y.s().marks[0].log == rail && y.s().marks[0].cut == (saw ? Do::Sever : Do::Hew) && y.s().members.contains(rail));
        std::string err;
        CHECK_MSG(y.reload(err), err);
        CHECK(y.s().marks.size() == 1);
        Report r = first;
        for (int i = 0; i < 20 && r.phase == Phase::Struck; ++i) {
            Order o = cut;
            o.mm[0] = 615;  // near enough: it goes on with the one that was begun
            r = y.c.once(o);
        }
        CHECK_MSG(r.phase == Phase::Done, r.text);
        y.c.wait(3);
        CHECK(!y.s().members.contains(rail) && y.s().marks.empty());
        uint32_t low = 0, high = 0;
        for (const auto& [id, m] : y.s().members) if (id != left && id != right) (metres(m.a).x < 0 ? low : high) = id;
        CHECK(low && high);
        if (!low || !high) return;
        const auto& a = y.s().members.at(low);
        const auto& b = y.s().members.at(high);
        const int gone = saw ? 4 : 60;
        CHECK(a.timber.length_mm == 600 && b.timber.length_mm == was.length_mm - 600 - gone && !(a.timber.id == b.timber.id) && !(a.timber.id == was.id));
        CHECK(wood - standing_wood(y.s()) == was.volume_cm3 - a.timber.volume_cm3 - b.timber.volume_cm3);
        // The nail in the near post holds the short end, the far one the long end. Nothing was lost.
        CHECK(y.s().spikes.size() == 2 && y.s().spikes.contains(uint64_t(left) << 32 | low) && y.s().spikes.contains(uint64_t(right) << 32 | high));
        CHECK(y.s().fastened.at(low) == std::set<uint32_t>{left} && y.s().fastened.at(high) == std::set<uint32_t>{right});
        const auto& k = y.s().spikes.at(uint64_t(right) << 32 | high)[0];
        CHECK_MSG(std::abs(k.y - (1710 - 600 - gone)) < 12, k.y);
        // Each half hangs about its one nail.
        y.c.wait(300);
        CHECK_MSG(y.reload(err), err);
        const auto hash = state_hash(y.s());
        CHECK_MSG(y.reload(err), err);
        CHECK(hash == state_hash(y.s()));
        DONE(y.c.act(Do::Remove, low));
        y.c.stand({1.4, 0, -1});
        DONE(y.c.act(Do::Remove, high));
        CHECK(y.c.have(item::Nail) == 12);
    }
}

FT_TEST(field_a_notched_beam_breaks_when_more_is_laid_on_it) {
    Yard y;
    y.c.goods = {{item::Axe, 1}, {item::Saw, 1}};
    y.c.give({{item::Axe, 1}, {item::Saw, 1}});
    y.post(0), y.post(2.4);
    // Resting on the two posts, a long way apart.
    const auto beam = y.add(sawn(2700, 60, 60), {-.15, 1.63, 0}, {2.55, 1.63, 0}, 0);
    const_cast<FieldState&>(y.s()).unsecured.clear();
    y.c.stand({1.2, 0, -.8});
    Order cut{Do::Sever};
    cut.target = beam, cut.item = item::Saw, cut.mm[0] = 1350;
    auto r = y.c.once(cut);
    CHECK_MSG(r.phase == Phase::Struck, r.text);
    y.c.wait(30);
    CHECK(y.s().members.contains(beam) && y.s().marks.size() == 1);
    const int done = y.s().marks[0].done;
    // The same again without the cut would stand.
    auto heavy = [&] {
        const auto id = y.add(sawn(1800, 180, 180), {1.2, 1.75, -.9}, {1.2, 1.75, .9}, 0);
        const_cast<FieldState&>(y.s()).unsecured.clear();
        const_cast<FieldState&>(y.s()).fastened[id] = {beam};
        return id;
    };
    const auto& rules = y.c.cfg.rules.frame;
    const auto load = heavy();
    std::vector<Member> whole;
    for (const auto& [id, m] : y.s().members) whole.push_back(m);
    auto strain = [&](std::vector<Member> m, int cut_done) {
        for (Member& x : m) if (x.id == beam && cut_done) x.cuts = {{1350, cut_done}};
        for (const Standing& s : analyse(y.c.world, rules, m, y.s().fastened)) if (s.id == beam) return s;
        return Standing{};
    };
    CHECK_MSG(strain(whole, 0).stands && strain(whole, 0).cut_strain == 0 && strain(whole, done).cut_strain > strain(whole, 0).strain * .5, done);
    double last = 0;
    for (int part : {100, 300, 500, 700, 900}) {
        const double now = strain(whole, part).cut_strain;
        CHECK_MSG(now > last, part);  // the deeper, the weaker
        last = now;
    }
    CHECK_MSG(last > 1, last);
    // Nobody touches it again. It gives way as soon as the frame is looked at.
    CHECK(strain(whole, done).cut_strain > 1);
    const auto spare = y.post(1.2, .5);
    const size_t before = y.c.log.size();
    DONE(y.c.act(Do::Remove, spare));
    y.c.wait(30);
    CHECK(std::any_of(y.c.log.begin() + before, y.c.log.end(), [](const Report& x) { return x.what == Do::Sever && x.phase == Phase::Note; }));
    CHECK(!y.s().members.contains(beam) && !y.s().members.contains(load));
    CHECK(y.s().marks.empty());
    CHECK(std::count_if(y.s().logs.begin(), y.s().logs.end(), [](const auto& l) { return l.second.where == Where::Ground; }) == 4);
}

FT_TEST(field_a_cut_goes_with_the_timber_when_it_is_built_in_again) {
    Yard y;
    y.c.goods = {{item::Axe, 1}};
    y.c.give({{item::Axe, 1}});
    const auto post = y.post(0, 1.4);
    y.c.stand({.1, 0, -.9});
    Order cut{Do::Sever};
    cut.target = post, cut.item = item::Axe, cut.mm[0] = 1100;
    CHECK(y.c.once(cut).phase == Phase::Struck);
    const Mark mark = y.s().marks.at(0);
    DONE(y.c.act(Do::Remove, post));
    CHECK(y.s().marks.size() == 1 && y.s().logs.contains(post));
    y.c.wait(240);
    Order place{Do::Place};
    place.target = post, place.at = {0, 0, 0}, place.dir = {0, 1, 0};
    const auto r = y.c.act(place);
    CHECK_MSG(r.phase == Phase::Done, r.text);
    CHECK(y.s().members.contains(post) && y.s().marks.size() == 1 && y.s().marks[0] == mark);
    std::string err;
    CHECK_MSG(y.reload(err), err);
    CHECK(y.s().marks.at(0) == mark);
}
