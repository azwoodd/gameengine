// Checkpoint 2: empty-hand tree interaction as a pure fixed-tick simulation (S7, S8; D-24, D-25).
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <map>
#include <set>

#include "TestHarness.hpp"
#include "TreeFixture.hpp"
#include "forge/gameplay/TreeInteraction.hpp"

using namespace treefx;
using namespace forge::play;

// Shared with test_tree_store.cpp.
TreeSite forge_tree_fab(const LocalFrame& f, double x, double z, uint32_t index, int height_mm, int dbh_mm, int bole_mm) {
    TreeSite s;
    const DVec3 root = f.to_ecef({x, 0.0, z});
    s.cand.tile = tile_at(root, kChunkLevel);
    s.cand.tuple = {kWorldSeed, kLayerTrees, kGroupWoody, 1, tile_key(s.cand.tile), index};
    s.cand.key = natural_site_key(s.cand.tuple);
    s.cand.foot = root;
    s.species = Species::Oak;
    s.dims = {height_mm, dbh_mm, dbh_mm * 115 / 100, bole_mm, height_mm * 22 / 100};
    DVec3 e, n, u;
    ellipsoid_enu(root, e, n, u);
    s.anchor.tile_key = tile_key(s.cand.tile);
    s.anchor.ecef = root;
    s.anchor.orient = transpose(DMat3::from_rows(e, u, cross(e, u)));
    return s;
}

namespace {

constexpr uint64_t kEpochMs = 1'797'000'000'000ull;  // fixture clock origin for UUIDv7 ids

TreeSite fab(const LocalFrame& f, double x, double z, uint32_t index, int height_mm = 17000, int dbh_mm = 500, int bole_mm = 4000) {
    return forge_tree_fab(f, x, z, index, height_mm, dbh_mm, bole_mm);
}
Pose at(const LocalFrame& f, double x, double z, double fx, double fz, double y = 0.0) {
    return {f.to_ecef({x, y, z}), f.dir_to_ecef({fx, 0.0, fz})};
}
Command swing(int64_t t, uint32_t actor, uint64_t id) { return {CmdKind::Swing, t, actor, id, 0, {}}; }
Command cancel(int64_t t, uint32_t actor, uint64_t id) { return {CmdKind::Cancel, t, actor, id, 0, {}}; }
Command settle(int64_t t, uint64_t site, const RestPose& rest) { return {CmdKind::Settle, t, 0, 0, site, rest}; }
Command gather(int64_t t, uint32_t actor, uint64_t id, uint64_t site) { return {CmdKind::Gather, t, actor, id, site, {}}; }

struct Script {
    std::map<int64_t, std::vector<Command>> at;  // delivery tick -> commands
    PoseFn pose;
    BlockerFn blocker = [](const DVec3& a, const DVec3& b) { return length(b - a) + 1.0; };
    void add(const Command& c) { at[c.tick].push_back(c); }
    void add_late(const Command& c, int64_t delivered) { at[delivered].push_back(c); }
};

std::vector<Event> run(TreeSim& sim, Script& s, int64_t first, int64_t last) {
    std::vector<Event> ev;
    static const std::vector<Command> none;
    for (int64_t t = first; t <= last; ++t) {
        auto it = s.at.find(t);
        sim.step(t, it == s.at.end() ? none : it->second, s.pose, s.blocker, ev);
    }
    return ev;
}

// Display frames at `fps` drive the same 60 Hz simulation schedule: tick n runs in the first frame k with
// n * fps <= k * tick_hz (integer arithmetic, no accumulated float error).
std::vector<Event> run_fps(TreeSim& sim, Script& s, int64_t ticks, int fps, int64_t* frames_out = nullptr) {
    std::vector<Event> ev;
    static const std::vector<Command> none;
    const int hz = sim.rules().tick_hz;
    int64_t tick = 0, frame = 0;
    while (tick < ticks) {
        ++frame;
        while (tick < ticks && (tick + 1) * fps <= frame * hz) {
            ++tick;
            auto it = s.at.find(tick);
            sim.step(tick, it == s.at.end() ? none : it->second, s.pose, s.blocker, ev);
        }
    }
    if (frames_out) *frames_out = frame;
    return ev;
}

int count_ev(const std::vector<Event>& ev, EvKind k) { return (int)std::count_if(ev.begin(), ev.end(), [&](const Event& e) { return e.kind == k; }); }
const Event* find_ev(const std::vector<Event>& ev, EvKind k, uint64_t ref = 0, uint32_t actor = 0) {
    for (const Event& e : ev)
        if (e.kind == k && (!ref || e.ref == ref) && (!actor || e.actor == actor)) return &e;
    return nullptr;
}
Reject reason(const std::vector<Event>& ev, EvKind k, uint64_t ref, uint32_t actor = 1) {
    const Event* e = find_ev(ev, k, ref, actor);
    return e ? e->reason : Reject::None;
}

// Swings ids first..last by `actor`, one per interval from `t0`. Returns the tick after the last contact.
int64_t add_swings(Script& s, uint32_t actor, uint64_t first, uint64_t last, int64_t t0, const Rules& r) {
    int64_t t = t0;
    for (uint64_t id = first; id <= last; ++id, t += r.min_swing_interval_ticks) s.add(swing(t, actor, id));
    return t - r.min_swing_interval_ticks + r.contact_delay_ticks + 1;
}

}  // namespace

FT_TEST(tree_uuid7_format_and_fixture_ids) {
    const Uuid u = uuid7(0x0123456789ABull, 0xABC, 0x3FFF'FFFF'FFFF'FFFFull);
    CHECK(to_string(u) == "01234567-89ab-7abc-bfff-ffffffffffff");
    CHECK(is_uuid7(u) && uuid7_unix_ms(u) == 0x0123456789ABull);
    Uuid back;
    CHECK(parse_uuid(to_string(u), back) && back == u);
    CHECK(!parse_uuid("", back) && !parse_uuid("01234567-89ab-7abc-bfff-fffffffffff", back));
    CHECK(!parse_uuid("01234567089ab-7abc-bfff-ffffffffffff", back) && !parse_uuid("0123456g-89ab-7abc-bfff-ffffffffffff", back));
    FixtureIds ids(kEpochMs, 60);
    const Uuid a = ids.make(1, 0), b = ids.make(1, 0), c = ids.make(2, 0), d = ids.make(1, 60);
    CHECK(a == b && a != c && is_uuid7(a) && is_uuid7(d));
    CHECK(uuid7_unix_ms(d) == kEpochMs + 1000 && a < d);  // byte order is time order
}

FT_TEST(tree_timber_cut_balances_in_integer_units) {
    // Vectors from an independent Python implementation (scratch timber_ref.py).
    const TimberRules r;
    const StemCut big = cut_stem({17000, 500, 575, 5950, 3740}, r);
    CHECK(big.total_cm3 == 1232747 && big.pieces.size() == 7 && big.waste_cm3 == 7998);
    CHECK(big.pieces.size() == 7 && big.pieces[0].length_mm == 2000 && big.pieces[0].large_mm == 531 && big.pieces[0].small_mm == 467 &&
          big.pieces[0].volume_cm3 == 391666);
    CHECK(big.pieces.size() == 7 && big.pieces[6].large_mm == 149 && big.pieces[6].small_mm == 85 && big.pieces[6].volume_cm3 == 22038);
    const StemCut mid = cut_stem({5500, 120, 138, 2000, 1210}, r), small = cut_stem({4000, 80, 92, 2000, 880}, r);
    CHECK(mid.total_cm3 == 29819 && mid.pieces.size() == 2 && mid.waste_cm3 == 3215 && mid.pieces[1].length_mm == 741);
    CHECK(small.total_cm3 == 11508 && small.pieces.size() == 1 && small.waste_cm3 == 3133 && small.pieces[0].length_mm == 1324);
    // Every accepted site of the pilot stand balances exactly.
    const StandArea a = pilot_area();
    int64_t total = 0, pieces = 0, bad = 0;
    for (const Candidate& c : accept_owned(a.tiles, stand_config())) {
        const Species sp = site_species(c.key);
        const StemCut cut = cut_stem(site_dimensions(c.key, sp), r);
        int64_t sum = 0;
        for (const Piece& p : cut.pieces) {
            sum += p.volume_cm3;
            if (p.small_mm > p.large_mm || p.length_mm < r.min_piece_mm || p.length_mm > r.piece_length_mm) ++bad;
        }
        if (cut.waste_cm3 < 0 || sum + cut.waste_cm3 != cut.total_cm3) ++bad;
        total += cut.total_cm3, pieces += (int64_t)cut.pieces.size();
    }
    ft::measure("trees.timber.stand_stem_volume", (double)total / 1e6, "m3");
    ft::measure("trees.timber.stand_pieces", (double)pieces, "pieces");
    CHECK(bad == 0);
}

FT_TEST(tree_strike_targeting_geometry) {
    const LocalFrame f = pilot_area().frame;
    const Rules rules;
    const auto clear = [](const DVec3& p, const DVec3& q) { return length(q - p) + 1.0; };
    Strike st;
    // Trunk radius 0.2875 m: reach 0.9 m from the strike origin means an axis distance up to 1.1875 m.
    CHECK(check_strike(rules, fab(f, 0, -1.18, 1), at(f, 0, 0, 0, -1), clear, st) == Reject::None);
    CHECK(std::abs(st.distance - (1.18 - 0.2875)) < 1e-3);
    CHECK(check_strike(rules, fab(f, 0, -1.20, 1), at(f, 0, 0, 0, -1), clear, st) == Reject::OutOfReach);
    // Behind the player, and the 60 degree facing limit (50 in, 70 out).
    CHECK(check_strike(rules, fab(f, 0, -1.0, 1), at(f, 0, 0, 0, 1), clear, st) == Reject::Behind);
    CHECK(check_strike(rules, fab(f, 0.766, -0.643, 1), at(f, 0, 0, 0, -1), clear, st) == Reject::None);
    CHECK(check_strike(rules, fab(f, 0.940, -0.342, 1), at(f, 0, 0, 0, -1), clear, st) == Reject::Behind);
    // Blocking terrain: the injected blocker reports an obstruction before the trunk.
    CHECK(check_strike(rules, fab(f, 0, -1.0, 1), at(f, 0, 0, 0, -1), [](const DVec3&, const DVec3&) { return 0.3; }, st) == Reject::Blocked);
    // Finite trunk: from 5 m up a bank the strike origin is above a 2 m bole.
    CHECK(check_strike(rules, fab(f, 0, -0.6, 1, 17000, 500, 2000), at(f, 0, 0, 0, -1, 5.0), clear, st) == Reject::OutOfReach);
    CHECK(check_strike(rules, fab(f, 0, -0.6, 1, 17000, 500, 2000), at(f, 0, 0, 0, -1, 0.0), clear, st) == Reject::None);
    // Facing straight up has no horizontal direction.
    CHECK(check_strike(rules, fab(f, 0, -1.0, 1), {f.to_ecef({0, 0, 0}), f.dir_to_ecef({0, 1, 0})}, clear, st) == Reject::BadPose);

    // Through the simulation: nearest eligible trunk, deterministic ties, misses.
    FixtureIds ids(kEpochMs, rules.tick_hz);
    const TreeSite near_t = fab(f, 0.3, -0.95, 1), far_t = fab(f, 0, -1.15, 2);
    // An exact tie needs identical geometry: two sites at one position, different keys.
    const TreeSite l = fab(f, 0.2, -0.9, 3), r = fab(f, 0.2, -0.9, 4);
    {
        TreeSim sim(rules, {near_t, far_t}, ids);
        Script s;
        s.pose = [&](uint32_t, int64_t) { return at(f, 0, 0, 0, -1); };
        s.add(swing(1, 1, 1));
        const auto ev = run(sim, s, 1, 12);
        CHECK(find_ev(ev, EvKind::SwingStarted) && find_ev(ev, EvKind::SwingStarted)->site == near_t.key());
        CHECK(sim.record(near_t.key()) && sim.record(near_t.key())->contacts == 1 && !sim.record(far_t.key()));
    }
    {
        TreeSim sim(rules, {l, r}, ids);
        Script s;
        s.pose = [&](uint32_t, int64_t) { return at(f, 0, 0, 0, -1); };
        s.add(swing(1, 1, 1));
        const auto ev = run(sim, s, 1, 12);
        CHECK(find_ev(ev, EvKind::SwingStarted) && find_ev(ev, EvKind::SwingStarted)->site == std::min(l.key(), r.key()));
    }
    {
        TreeSim sim(rules, {fab(f, 0, -3.0, 1)}, ids);
        Script s;
        s.pose = [&](uint32_t, int64_t) { return at(f, 0, 0, 0, -1); };
        s.add(swing(1, 1, 1));
        const auto ev = run(sim, s, 1, 12);
        CHECK(find_ev(ev, EvKind::SwingStarted) && find_ev(ev, EvKind::SwingStarted)->site == 0);
        CHECK(reason(ev, EvKind::Miss, 1) == Reject::NoTarget && sim.records().empty());
    }
}

FT_TEST(tree_strike_reaches_across_a_tile_edge) {
    const StandArea a = pilot_area();
    const SyntheticHeight h(kWorldSeed);
    const std::vector<TreeSite> sites = make_sites(accept_owned(a.tiles, stand_config()), h);
    const Rules rules;
    // A core site near its tile edge, struck from a point that lies in the neighbouring tile.
    const TreeSite* target = nullptr;
    Pose from;
    for (const TreeSite& s : sites) {
        if (zone(a, s.cand.foot) != Zone::Core || s.species == Species::Hazel) continue;
        DVec3 e, n, u;
        ellipsoid_enu(s.anchor.ecef, e, n, u);
        const double d = s.dims.base_diameter_mm / 2000.0 + 0.4;
        for (int k = 0; k < 8 && !target; ++k) {
            const DVec3 dir = k == 0 ? e : k == 1 ? n : k == 2 ? e * -1.0 : k == 3 ? n * -1.0 : normalize((k & 1 ? e : e * -1.0) + (k & 2 ? n : n * -1.0));
            const Pose p{s.anchor.ecef + dir * d, dir * -1.0};
            if (tile_at(p.feet, kChunkLevel) == s.cand.tile) continue;
            Strike st;
            if (check_strike(rules, s, p, nullptr, st) == Reject::None) target = &s, from = p;
        }
        if (target) break;
    }
    CHECK(target != nullptr);
    if (!target) return;
    FixtureIds ids(kEpochMs, rules.tick_hz);
    TreeSim sim(rules, sites, ids);
    Script s;
    s.pose = [&](uint32_t, int64_t) { return from; };
    s.add(swing(1, 1, 1));
    const auto ev = run(sim, s, 1, 12);
    const Event* hit = find_ev(ev, EvKind::Contact);
    CHECK(hit && sim.site(hit->site) && !(sim.site(hit->site)->cand.tile == tile_at(from.feet, kChunkLevel)));
    ft::measure("trees.tile_edge.struck_site_distance_from_feet", length(target->anchor.ecef - from.feet), "m");
}

FT_TEST(tree_swing_rules_refuse_duplicate_early_stale_and_cancelled) {
    const LocalFrame f = pilot_area().frame;
    const Rules rules;
    FixtureIds ids(kEpochMs, rules.tick_hz);
    const TreeSite A = fab(f, 0, -1.0, 1), B = fab(f, 0.95, -0.2, 2);  // B is in reach once the actor turns east
    TreeSim sim(rules, {A, B}, ids);
    Script s;
    s.pose = [&](uint32_t, int64_t t) { return t >= 135 ? at(f, 0, 0, 1, 0) : at(f, 0, 0, 0, -1); };
    s.add(swing(10, 1, 1));       // contact 19
    s.add(swing(20, 1, 2));       // too early (last start 10)
    s.add(swing(40, 1, 1));       // duplicate id
    s.add(swing(40, 1, 3));       // contact 49
    s.add(swing(70, 1, 4));       // cancelled before its contact at 79
    s.add(cancel(72, 1, 4));
    s.add(cancel(80, 1, 4));      // already resolved
    s.add(cancel(80, 1, 99));     // unknown
    s.add_late(swing(100, 1, 5), 110);  // delivered 10 ticks late: stale
    s.add(swing(130, 1, 6));      // aimed at A; the actor turns to B before the contact at 139
    s.add_late(swing(200, 1, 7), 150);  // issued in the future: refused
    const auto ev = run(sim, s, 1, 220);
    CHECK(reason(ev, EvKind::SwingRefused, 2) == Reject::TooEarly);
    CHECK(reason(ev, EvKind::SwingRefused, 1) == Reject::Duplicate);
    CHECK(find_ev(ev, EvKind::CancelAccepted, 4) != nullptr);
    CHECK(reason(ev, EvKind::CancelRefused, 4) == Reject::AlreadyResolved);
    CHECK(reason(ev, EvKind::CancelRefused, 99) == Reject::UnknownSwing);
    CHECK(reason(ev, EvKind::SwingRefused, 5) == Reject::Stale);
    CHECK(reason(ev, EvKind::SwingRefused, 7) == Reject::BadTick);
    CHECK(find_ev(ev, EvKind::SwingStarted, 6) && find_ev(ev, EvKind::SwingStarted, 6)->site == A.key());
    CHECK(reason(ev, EvKind::Miss, 6) == Reject::Behind);  // revalidated against A; never moved to B
    CHECK(count_ev(ev, EvKind::Contact) == 2 && sim.record(A.key()) && sim.record(A.key())->contacts == 2);
    CHECK(sim.record(B.key()) == nullptr && sim.pending_swings() == 0);
}

FT_TEST(tree_punches_need_six_clean_hits_per_axe_contact) {
    const LocalFrame f = pilot_area().frame;
    const Rules rules;
    FixtureIds ids(kEpochMs, rules.tick_hz);
    const TreeSite tree = fab(f, 0, -1, 1);
    TreeSim sim(rules, {tree}, ids);
    Script s;
    s.pose = [&](uint32_t, int64_t) { return at(f, 0, 0, 0, -1); };
    for (int i = 1; i <= 7; ++i) {
        auto hit = swing(i * 30, 1, i);
        hit.bare_hands = true;
        s.add(hit);
    }
    s.add(cancel(31, 1, 1));
    run(sim, s, 1, 209);
    CHECK(sim.punches(tree.key()) == 5 && !sim.record(tree.key()));
    run(sim, s, 210, 230);
    CHECK(sim.punches(tree.key()) == 0 && sim.record(tree.key())->contacts == 1);
    add_swings(s, 1, 8, 14, 240, rules);
    auto events = run(sim, s, 231, 460);
    CHECK(count_ev(events, EvKind::FallStarted) == 1 && sim.record(tree.key())->contacts == 8);
}

FT_TEST(tree_eighth_contact_fells_once_then_settles_once) {
    const LocalFrame f = pilot_area().frame;
    const Rules rules;
    FixtureIds ids(kEpochMs, rules.tick_hz);
    const TreeSite A = fab(f, 0, -1.0, 1), B = fab(f, 4.0, -1.0, 2);
    TreeSim sim(rules, {A, B}, ids);
    Script s;
    s.pose = [&](uint32_t, int64_t t) { return t < 280 ? at(f, 0, 0, 0, -1) : at(f, 0.5, -2.0, 0, -1); };
    add_swings(s, 1, 1, 7, 10, rules);  // contacts at 19 .. 199
    const auto ev7 = run(sim, s, 1, 219);
    CHECK(count_ev(ev7, EvKind::Contact) == 7 && sim.state_of(A.key()) == TreeState::Standing && sim.record(A.key())->contacts == 7);
    s.add(swing(220, 1, 8));  // contact 229: the eighth
    s.add(swing(250, 1, 9));  // A is falling: nothing standing in reach
    s.add(gather(240, 1, 1, A.key()));  // collection while falling fails
    s.add(settle(241, A.key(), {200, {}, {1, 0, 0}}));  // rest pose before the fall began
    s.add(settle(242, B.key(), {242, B.anchor.ecef, {1, 0, 0}}));  // B is standing
    const auto ev8 = run(sim, s, 220, 270);
    CHECK(count_ev(ev8, EvKind::FallStarted) == 1 && sim.state_of(A.key()) == TreeState::Falling);
    const FallRecord& fall = sim.record(A.key())->fall;
    const DVec3 up = A.anchor.up();
    CHECK(fall.start_tick == 229 && fall.actor == 1 && fall.swing == 8);
    CHECK(length(fall.pivot - (A.anchor.ecef + up * 0.3)) < 1e-9);
    CHECK(dot(fall.direction, f.dir_to_ecef({0, 0, -1})) > 0.9999 && std::abs(dot(fall.direction, up)) < 1e-9);
    CHECK(sim.actor(1).items.empty() && sim.balance(A.key()).total == 0);  // no award for the last punch
    CHECK(find_ev(ev8, EvKind::SwingStarted, 9) && find_ev(ev8, EvKind::SwingStarted, 9)->site == 0);
    CHECK(reason(ev8, EvKind::GatherRefused, 1) == Reject::NotDowned);
    CHECK(find_ev(ev8, EvKind::SettleRefused) && find_ev(ev8, EvKind::SettleRefused)->reason == Reject::BadPose);
    CHECK(count_ev(ev8, EvKind::SettleRefused) == 2);
    // Settle from a fixture pose: one stump, one stem, timber on the stem.
    const RestPose rest{300, fall.pivot, fall.direction};
    s.add(settle(300, A.key(), rest));
    s.add(settle(320, A.key(), rest));  // repeated
    s.add(gather(330, 1, 2, B.key()));  // B still standing
    const auto ev9 = run(sim, s, 271, 400);
    const TreeRecord* rec = sim.record(A.key());
    CHECK(count_ev(ev9, EvKind::Settled) == 1 && find_ev(ev9, EvKind::SettleIgnored) && find_ev(ev9, EvKind::SettleIgnored)->reason == Reject::AlreadySettled);
    CHECK(rec->state == TreeState::Downed && is_uuid7(rec->stump) && is_uuid7(rec->stem) && rec->on_stem.size() == 7);
    CHECK(reason(ev9, EvKind::GatherRefused, 2) == Reject::NotDowned);
    const uint64_t settled_hash = sim.state_hash();
    s.add(settle(5000, A.key(), rest));  // a much later settle changes nothing
    const auto ev10 = run(sim, s, 401, 5001);
    CHECK(count_ev(ev10, EvKind::SettleIgnored) == 1 && sim.state_hash() == settled_hash);
    CHECK(sim.records().size() == 1 && sim.state_of(B.key()) == TreeState::Standing);  // neighbour untouched
    const Balance b = sim.balance(A.key());
    CHECK(b.total == 1232747 && b.remainder + b.waste == b.total && b.recovered == 0);
}

FT_TEST(tree_fall_direction_fallback_when_actor_is_on_the_axis) {
    const LocalFrame f = pilot_area().frame;
    Rules rules;
    rules.contacts_to_fell = 1;  // editable test value
    FixtureIds ids(kEpochMs, rules.tick_hz);
    const TreeSite A = fab(f, 0, 0, 1);
    TreeSim sim(rules, {A}, ids);
    Script s;
    s.pose = [&](uint32_t, int64_t) { return at(f, 0, 0, 1, 0); };  // feet on the trunk axis, facing east
    s.add(swing(1, 1, 1));
    const auto ev = run(sim, s, 1, 12);
    CHECK(count_ev(ev, EvKind::FallStarted) == 1);
    CHECK(sim.record(A.key()) && dot(sim.record(A.key())->fall.direction, f.dir_to_ecef({1, 0, 0})) > 0.9999);
}

FT_TEST(tree_gather_transfers_once_and_keeps_the_remainder) {
    const LocalFrame f = pilot_area().frame;
    Rules rules;
    rules.contacts_to_fell = 2;
    rules.inventory_slots = 4;
    FixtureIds ids(kEpochMs, rules.tick_hz);
    const TreeSite A = fab(f, 0, -1.0, 1);
    TreeSim sim(rules, {A}, ids);
    Script s;
    s.pose = [&](uint32_t actor, int64_t t) {
        if (t < 100) return at(f, 0, 0, 0, -1);
        if (t < 120) return at(f, 12, 0, 0, -1);           // too far from the stem
        return actor == 1 ? at(f, 0.6, -3.0, 0, -1) : at(f, -0.6, -5.0, 0, -1);
    };
    add_swings(s, 1, 1, 2, 10, rules);
    const auto ev0 = run(sim, s, 1, 60);
    const FallRecord fall = sim.record(A.key())->fall;
    s.add(settle(80, A.key(), {80, fall.pivot, fall.direction}));
    s.add(gather(110, 1, 1, A.key()));   // too far
    s.add(gather(130, 1, 1, A.key()));   // moves 4 of 7
    s.add(gather(140, 1, 1, A.key()));   // duplicate request id
    s.add(gather(150, 1, 2, A.key()));   // inventory full: the stock stays recoverable
    s.add(gather(160, 2, 1, A.key()));   // a second actor takes the remaining 3
    s.add(gather(170, 1, 3, A.key()));   // nothing left
    const auto ev = run(sim, s, 61, 200);
    CHECK(reason(ev, EvKind::GatherRefused, 1, 1) == Reject::TooFar);
    CHECK(find_ev(ev, EvKind::Gathered, 1, 1) && find_ev(ev, EvKind::Gathered, 1, 1)->value == 4);
    CHECK(reason(ev, EvKind::GatherRefused, 2, 1) == Reject::InventoryFull);
    CHECK(find_ev(ev, EvKind::Gathered, 1, 2) && find_ev(ev, EvKind::Gathered, 1, 2)->value == 3);
    CHECK(reason(ev, EvKind::GatherRefused, 3, 1) == Reject::NothingLeft);
    int dup = 0;
    for (const Event& e : ev)
        if (e.kind == EvKind::GatherRefused && e.reason == Reject::Duplicate) ++dup;
    CHECK(dup == 1);
    const TreeRecord* rec = sim.record(A.key());
    CHECK(rec->state == TreeState::Cleared && rec->on_stem.empty() && is_uuid7(rec->stump));  // the stump remains
    const Balance b = sim.balance(A.key());
    CHECK(b.total == b.recovered + b.remainder + b.waste && b.remainder == 0 && b.recovered == 1232747 - 7998);
    std::set<Uuid> seen;
    for (uint32_t id : {1u, 2u})
        for (const Item& i : sim.actor(id).items) {
            CHECK(seen.insert(i.piece.id).second);
            CHECK(i.source_site == A.key() && i.species == Species::Oak && i.piece.length_mm > 0 && is_uuid7(i.piece.id));
        }
    CHECK(seen.size() == 7 && sim.actor(1).items.size() == 4);
}

FT_TEST(tree_simultaneous_final_hits_and_gathers_do_not_double_pay) {
    const LocalFrame f = pilot_area().frame;
    const Rules rules;
    for (bool reversed : {false, true}) {
        FixtureIds ids(kEpochMs, rules.tick_hz);
        const TreeSite A = fab(f, 0, -1.0, 1);
        TreeSim sim(rules, {A}, ids);
        int fell_ops = 0, gather_ops = 0;
        sim.set_commit([&](const TreeOp& op) {
            fell_ops += op.kind == OpKind::Fell;
            gather_ops += op.kind == OpKind::Gather;
            return true;
        });
        Script s;
        s.pose = [&](uint32_t actor, int64_t t) {
            if (t >= 300) return actor == 1 ? at(f, 0.6, -3.0, 0, -1) : at(f, -0.6, -3.0, 0, -1);
            return actor == 1 ? at(f, 0, 0, 0, -1) : at(f, 0, -2.0, 0, 1);  // either side of the trunk
        };
        add_swings(s, 1, 1, 7, 10, rules);
        s.add(swing(250, 1, 8));
        s.add(swing(250, 2, 1));  // both contacts land at tick 259
        s.add(settle(280, A.key(), {280, A.anchor.ecef + A.anchor.up() * 0.3, f.dir_to_ecef({0, 0, -1})}));
        s.add(gather(310, 1, 1, A.key()));
        s.add(gather(310, 2, 1, A.key()));
        if (reversed)
            for (auto& [t, v] : s.at) std::reverse(v.begin(), v.end());
        const auto ev = run(sim, s, 1, 340);
        CHECK(fell_ops == 1 && count_ev(ev, EvKind::FallStarted) == 1);
        CHECK(reason(ev, EvKind::Miss, 1, 2) == Reject::NotStanding);
        CHECK(gather_ops == 1 && sim.actor(1).items.size() == 7 && sim.actor(2).items.empty());
        CHECK(reason(ev, EvKind::GatherRefused, 1, 2) == Reject::NothingLeft);
        const Balance b = sim.balance(A.key());
        CHECK(b.recovered + b.waste == b.total && b.remainder == 0);
    }
}

namespace {
// The pilot fixture: the stand's tree nearest the centre, struck from the side away from its nearest
// neighbour, felled, settled and gathered, with a few refused commands on the way.
struct PilotScene {
    std::vector<TreeSite> sites;
    const TreeSite* target = nullptr;
    Pose strike, collect;
    Script script;
};
PilotScene pilot_scene(const Rules&) {
    PilotScene p;
    const StandArea a = pilot_area();
    const SyntheticHeight h(kWorldSeed);
    p.sites = make_sites(accept_owned(a.tiles, stand_config()), h);
    double best = 1e9;
    for (const TreeSite& s : p.sites) {
        const double d = length(s.anchor.ecef - a.frame.origin);
        if (s.species == Species::Oak && d < best) best = d, p.target = &s;
    }
    const TreeSite* nb = nullptr;
    double nd = 1e9;
    for (const TreeSite& s : p.sites) {
        const double d = length(s.anchor.ecef - p.target->anchor.ecef);
        if (&s != p.target && d < nd) nd = d, nb = &s;
    }
    const DVec3 U = p.target->anchor.up();
    DVec3 away = p.target->anchor.ecef - nb->anchor.ecef;
    away = normalize(away - U * dot(away, U));
    const double stand_off = p.target->dims.base_diameter_mm / 2000.0 + 0.45;
    p.strike = {p.target->anchor.ecef + away * stand_off, away * -1.0};
    return p;
}
}  // namespace

FT_TEST(tree_same_outcome_at_30_60_144_fps) {
    const Rules rules;
    std::map<int, uint64_t> hashes;
    std::map<int, std::vector<std::string>> traces;
    std::map<int, Balance> stock;
    for (int fps : {30, 60, 144}) {
        PilotScene p = pilot_scene(rules);
        const uint64_t key = p.target->key();
        FixtureIds ids(kEpochMs, rules.tick_hz);
        TreeSim sim(rules, p.sites, ids);
        int ops = 0;
        sim.set_commit([&](const TreeOp&) { return ++ops, true; });
        Script& s = p.script;
        const Pose strike = p.strike;
        FallRecord fall;
        s.pose = [&](uint32_t, int64_t t) {
            if (t < 300) return strike;
            return Pose{fall.pivot + fall.direction * 2.0, fall.direction};  // beside the stem
        };
        add_swings(s, 1, 1, 3, 10, rules);   // contacts at 19, 49, 79
        s.add(swing(95, 1, 4));              // too early
        s.add(swing(100, 1, 3));             // duplicate
        s.add(swing(100, 1, 4));             // contact 109
        s.add(swing(130, 1, 5));
        s.add(cancel(133, 1, 5));            // cancelled
        add_swings(s, 1, 6, 9, 160, rules);  // contacts 169, 199, 229, 259: the last fells
        const auto ev1 = run_fps(sim, s, 280, fps);
        fall = sim.record(key) ? sim.record(key)->fall : FallRecord{};
        s.add(settle(290, key, {290, fall.pivot, fall.direction}));
        s.add(settle(291, key, {291, fall.pivot, fall.direction}));  // repeated
        s.add(gather(310, 1, 1, key));
        std::vector<Event> ev;
        {
            // Continue the same display cadence from tick 281.
            static const std::vector<Command> none;
            const int hz = rules.tick_hz;
            int64_t tick = 280, frame = 280 * fps / hz;
            while (tick < 360) {
                ++frame;
                while (tick < 360 && (tick + 1) * fps <= frame * hz) {
                    ++tick;
                    auto it = s.at.find(tick);
                    sim.step(tick, it == s.at.end() ? none : it->second, s.pose, s.blocker, ev);
                }
            }
        }
        ev.insert(ev.begin(), ev1.begin(), ev1.end());
        hashes[fps] = sim.state_hash();
        stock[fps] = sim.balance(key);
        for (const Event& e : ev) traces[fps].push_back(trace_line(e));
        CHECK(sim.state_of(key) == TreeState::Cleared && sim.records().size() == 1);  // neighbours untouched
        CHECK(count_ev(ev, EvKind::Contact) == 8 && count_ev(ev, EvKind::FallStarted) == 1 && count_ev(ev, EvKind::Settled) == 1);
        CHECK(ops == 10);  // 7 contacts, 1 fell, 1 settle, 1 gather
    }
    CHECK(hashes[30] == hashes[60] && hashes[60] == hashes[144]);
    CHECK(traces[30] == traces[60] && traces[60] == traces[144]);
    CHECK(stock[30].recovered == stock[144].recovered && stock[60].recovered > 0);
    const Balance& b = stock[60];
    CHECK(b.total == b.recovered + b.remainder + b.waste);
    char line[160];
    std::snprintf(line, sizeof line, "0x%016llx", (unsigned long long)hashes[60]);
    std::printf("    DIGEST trees.pilot.state_hash %s\n", line);
    ft::measure("trees.pilot.events", (double)traces[60].size(), "events");
    ft::measure("trees.pilot.recovered", (double)b.recovered, "cm3");
    ft::measure("trees.pilot.waste", (double)b.waste, "cm3");
    std::ofstream out(ft::ctx().tmp / "trees_pilot_trace_60fps.jsonl", std::ios::binary);
    for (const std::string& l : traces[60]) {
        out << l << "\n";
        std::printf("    TRACE %s\n", l.c_str());
    }
}

FT_TEST(tree_ops_round_trip_and_invalid_ops_are_refused) {
    const LocalFrame f = pilot_area().frame;
    Rules rules;
    rules.contacts_to_fell = 2;
    rules.inventory_slots = 4;
    FixtureIds ids(kEpochMs, rules.tick_hz);
    const TreeSite A = fab(f, 0, -1.0, 1), B = fab(f, 4.0, -1.0, 2);
    std::vector<TreeOp> log;
    TreeSim live(rules, {A, B}, ids);
    live.set_commit([&](const TreeOp& op) {
        std::vector<uint8_t> bytes = encode_op(op);
        TreeOp back;
        CHECK(decode_op(bytes.data(), bytes.size(), back) && encode_op(back) == bytes);
        log.push_back(back);
        return true;
    });
    Script s;
    s.pose = [&](uint32_t, int64_t t) { return t < 100 ? at(f, 0, 0, 0, -1) : at(f, 0.6, -3.0, 0, -1); };
    add_swings(s, 1, 1, 2, 10, rules);
    run(live, s, 1, 60);
    const FallRecord fall = live.record(A.key())->fall;
    s.add(settle(80, A.key(), {80, fall.pivot, fall.direction}));
    s.add(gather(120, 1, 1, A.key()));
    run(live, s, 61, 130);
    CHECK(log.size() == 4 && live.record(A.key())->on_stem.size() == 3);
    // Replay from empty reproduces the live state exactly.
    TreeSim replay(rules, {A, B}, ids);
    std::string err;
    for (const TreeOp& op : log) CHECK_MSG(replay.apply(op, err), err);
    CHECK(replay.state_hash() == live.state_hash());
    // Malformed bytes are refused.
    std::vector<uint8_t> bytes = encode_op(log[2]);
    TreeOp junk;
    CHECK(!decode_op(bytes.data(), bytes.size() - 1, junk));
    bytes.push_back(0);
    CHECK(!decode_op(bytes.data(), bytes.size(), junk));
    bytes = encode_op(log[0]);
    bytes[0] = 2;  // unknown op version
    CHECK(!decode_op(bytes.data(), bytes.size(), junk));
    bytes = encode_op(log[0]);
    bytes[1] = 9;  // unknown op kind
    CHECK(!decode_op(bytes.data(), bytes.size(), junk));
    // Ops that do not follow from the state are refused and change nothing.
    const uint64_t h = replay.state_hash();
    auto refused = [&](TreeOp op) {
        std::string e;
        const bool ok = replay.apply(op, e);
        return !ok && !e.empty() && replay.state_hash() == h;
    };
    TreeOp op = log[0];  // a contact on a tree that has fallen
    CHECK(refused(op));
    op = log[1], op.site = B.key(), op.ref = 50;  // fell with the wrong count
    CHECK(refused(op));
    op = log[0], op.site = B.key();  // a swing id already applied
    CHECK(refused(op));
    CHECK(refused(log[2]));  // settle twice
    op = log[3], op.actor = 2, op.ref = 1;  // pieces already gathered (actor 2 has room)
    CHECK(refused(op));
    op = log[3], op.actor = 2, op.ref = 1, op.moved = {live.record(A.key())->on_stem[0].id, live.record(A.key())->on_stem[0].id};
    CHECK(refused(op));  // the same piece twice
    op = log[3], op.ref = 9, op.moved = {live.record(A.key())->on_stem[0].id};
    CHECK(refused(op));  // capacity: actor 1 already holds 4 of 4
    op = log[3], op.actor = 2, op.ref = 1, op.site = B.key();
    CHECK(refused(op));  // B is standing
    // Settle variants against a fresh falling tree.
    TreeSim fresh(rules, {A, B}, ids);
    CHECK(fresh.apply(log[0], err) && fresh.apply(log[1], err));
    const uint64_t hf = fresh.state_hash();
    auto refused_fresh = [&](TreeOp o) {
        std::string e;
        return !fresh.apply(o, e) && fresh.state_hash() == hf;
    };
    op = log[2], op.waste_cm3 += 1;
    CHECK(refused_fresh(op));  // timber does not balance
    op = log[2], op.pieces[1].id = op.pieces[0].id;
    CHECK(refused_fresh(op));  // repeated piece id
    op = log[2], op.rest.tick = 0;
    CHECK(refused_fresh(op));  // before the fall
    // Records and actors round-trip; damaged records are refused.
    for (auto& [k, r] : live.records()) {
        const std::vector<uint8_t> rb = encode_record(r);
        TreeRecord back;
        CHECK(decode_record(rb.data(), rb.size(), back) && encode_record(back) == rb);
        std::vector<uint8_t> bad = rb;
        bad[1 + 8 + 8 + 4 + 4 + 4 + 8 + 4 + 1 + 20] = 7;  // state byte out of range
        CHECK(!decode_record(bad.data(), bad.size(), back));
        CHECK(!decode_record(rb.data(), rb.size() - 3, back));
    }
    for (auto& [id, a] : live.actors()) {
        const std::vector<uint8_t> ab = encode_actor(a);
        Actor back;
        CHECK(decode_actor(ab.data(), ab.size(), back) && encode_actor(back) == ab);
    }
}
