// Atlas checkpoint 4, C3: cut lists and the timber ledger. A proposal only: no live recipe, UI or save.
#include <algorithm>
#include <chrono>
#include <map>
#include <numeric>
#include <random>
#include <set>
#include <stdexcept>

#include "TestHarness.hpp"
#include "forge/gameplay/Carpentry.hpp"
#include "forge/geo/Hash.hpp"

using namespace forge;
using namespace forge::play;

namespace {

constexpr uint64_t kOakA = 0x2ff517f45ce59bb7ull, kOakB = 0xabb82b5f5bb90cc2ull;  // the two Holme Wood test oaks

Uuid id_of(uint64_t n) { return uuid7(1'700'000'000'000ull + n % 1000, mix64(n), mix64(n ^ 0x5157)); }

Timber round_log(uint64_t n, int32_t length, int32_t large, int32_t small, uint64_t tree = 7) {
    Piece p;
    p.id = id_of(n);
    p.length_mm = length;
    p.large_mm = large;
    p.small_mm = small;
    p.volume_cm3 = frustum_cm3(length, large, small);
    return log_from(p, tree, eco::Species::Oak);
}

StemCut with_ids(StemCut cut, uint64_t tree) {
    for (Piece& p : cut.pieces) p.id = id_of(hash_combine(tree, (uint64_t)p.index));
    return cut;
}

std::vector<Timber> logs_of(uint64_t tree, const StemCut& cut) {
    std::vector<Timber> out;
    for (const Piece& p : with_ids(cut, tree).pieces) out.push_back(log_from(p, tree, eco::site_species(tree)));
    return out;
}

Part part(Role role, int count, int length, int width, int thickness, Joint joint = Joint::None, int overlap = 0,
          std::vector<int32_t> supports = {}) {
    return {role, count, length, width, thickness, joint, overlap, std::move(supports)};
}

// Checks a plan from its cut positions and the stock alone, without the planner's own bookkeeping.
void check_plan(const CutPlan& plan, const Bill& bill, const SawRules& r, const std::vector<Timber>& stock) {
    std::map<Uuid, Timber> by_id;
    for (const Timber& t : stock) by_id[t.id] = t;
    std::vector<std::vector<Cut>> per(plan.sources.size());
    for (const auto* list : {&plan.parts, &plan.offcuts})
        for (const Cut& c : *list) {
            CHECK(c.source < per.size());
            CHECK(c.length_mm > 0 && c.width_mm > 0 && c.thickness_mm > 0);
            CHECK(c.volume_cm3 == (int64_t)c.length_mm * c.width_mm * c.thickness_mm / 1000);
            per[c.source].push_back(c);
        }
    std::set<Uuid> used;
    for (size_t i = 0; i < per.size(); ++i) {
        const SourceUse& s = plan.sources[i];
        CHECK(used.insert(s.id).second && by_id.contains(s.id));
        const Timber t = by_id[s.id];
        int64_t sum = 0;
        const int64_t d = std::min(t.a_mm, t.b_mm) - 2 * r.bark_mm;
        for (size_t a = 0; a < per[i].size(); ++a) {
            const Cut& c = per[i][a];
            sum += c.volume_cm3;
            const int64_t x0 = c.x_half, x1 = x0 + 2 * c.width_mm, y0 = c.y_half, y1 = y0 + 2 * c.thickness_mm;
            CHECK(c.start_mm >= 0 && c.start_mm + c.length_mm <= t.length_mm);
            if (t.shape == Shape::Round) {
                const int64_t x = std::max(std::abs(x0), std::abs(x1)), y = std::max(std::abs(y0), std::abs(y1));
                CHECK_MSG(x * x + y * y <= d * d, "outside the small end: " << x / 2. << " " << y / 2. << " in " << d);
            } else {
                CHECK(x0 >= -t.a_mm && x1 <= t.a_mm && y0 >= -t.b_mm && y1 <= t.b_mm);
            }
            for (size_t b = 0; b < a; ++b) {  // a saw cut lies between any two pieces
                const Cut& o = per[i][b];
                const int64_t gx = std::max(x0 - (o.x_half + 2 * o.width_mm), o.x_half - x1);
                const int64_t gy = std::max(y0 - (o.y_half + 2 * o.thickness_mm), o.y_half - y1);
                const int64_t gl = std::max(c.start_mm - (o.start_mm + o.length_mm), o.start_mm - (c.start_mm + c.length_mm));
                CHECK_MSG(gx >= 2 * r.kerf_mm || gy >= 2 * r.kerf_mm || gl >= r.kerf_mm, "pieces overlap: " << gx << " " << gy << " " << gl);
            }
        }
        CHECK(s.volume_cm3 == t.volume_cm3 && sum + s.waste_cm3 == s.volume_cm3);
        CHECK_MSG(s.kerf_cm3 >= 0 && s.kerf_cm3 <= s.waste_cm3, s.kerf_cm3 << " of " << s.waste_cm3);
    }
    // Members: right section, whole, and joined only where the bill allows.
    std::map<std::pair<uint32_t, uint32_t>, std::map<uint32_t, int32_t>> members;
    for (const Cut& c : plan.parts) {
        CHECK(c.part < bill.size());
        const Part& p = bill[c.part];
        CHECK(c.width_mm == p.width_mm && c.thickness_mm == p.thickness_mm && c.member < (uint32_t)p.count);
        CHECK((members[{c.part, c.member}].emplace(c.segment, c.length_mm).second));
    }
    std::vector<int32_t> made(bill.size());
    int joints = 0;
    for (const auto& [key, seg] : members) {
        const Part& p = bill[key.first];
        int32_t at = 0;
        uint32_t n = 0;
        for (const auto& [index, length] : seg) {
            CHECK(index == n++);
            at += length;
            if (n < seg.size()) {
                CHECK(p.joint != Joint::None);
                ++joints;
                const int32_t centre = at - (p.overlap_mm - p.overlap_mm / 2);
                CHECK_MSG(std::count(p.supports.begin(), p.supports.end(), centre) == 1, role_name(p.role) << " joint at " << centre);
                at -= p.overlap_mm;
            }
        }
        CHECK_MSG(at == p.length_mm, role_name(p.role) << " " << at << " of " << p.length_mm);
        ++made[key.first];
    }
    CHECK(plan.made == made && plan.butt_joints + plan.scarf_joints == joints);
    const bool all = std::equal(bill.begin(), bill.end(), made.begin(), [](const Part& p, int32_t n) { return p.count == n; });
    CHECK(plan.complete == all);
}

int64_t total(const std::vector<Cut>& cuts) {
    return std::accumulate(cuts.begin(), cuts.end(), int64_t(0), [](int64_t s, const Cut& c) { return s + c.volume_cm3; });
}

Bill simple_bill() {  // a 2 m frame and a few boards
    return {part(Role::Post, 4, 1800, 100, 100), part(Role::Plate, 2, 2000, 100, 100), part(Role::FloorBoard, 6, 900, 150, 25)};
}

struct Rig {
    FixtureIds ids{1'700'000'000'000ull, 60};
    SawRules rules;
    TimberLedger ledger;
    uint64_t request = 0;
    std::vector<LedgerOp> log;
    bool store_works = true;
    explicit Rig(int slots = 64) : ledger(SawRules{}, slots, ids) {
        ledger.set_commit([this](const LedgerOp& op) {
            if (store_works) log.push_back(op);
            return store_works;
        });
    }
    Verdict oak(uint64_t tree) {
        return ledger.fell(++request, tree, eco::Species::Oak, with_ids(cut_stem(eco::site_dimensions(tree, eco::Species::Oak), {}), tree));
    }
    CutPlan preview(const Bill& b) const { return plan_cuts(b, rules, ledger.available()); }
    void check() const {
        const Volumes v = ledger.volumes();
        CHECK_MSG(v.input == v.sum(), v.input << " != " << v.sum());
        // Again from the item list, so that the totals cannot hide a piece counted twice.
        Volumes w;
        std::set<Uuid> seen;
        for (const auto& [id, h] : ledger.items()) {
            CHECK(id == h.timber.id && seen.insert(id).second && h.timber.volume_cm3 >= 0);
            CHECK(!h.reservation || h.place == Place::Carried || h.place == Place::Offcut);
            (h.reservation ? w.reserved : h.place == Place::OnStem ? w.on_stem : h.place == Place::Carried ? w.carried
             : h.place == Place::Offcut ? w.offcut : w.installed) += h.timber.volume_cm3;
        }
        CHECK(w.on_stem == v.on_stem && w.carried == v.carried && w.reserved == v.reserved && w.offcut == v.offcut && w.installed == v.installed);
    }
};

}  // namespace

FT_TEST(carp_buck_matches_live_rule) {
    const TimberRules live;
    for (uint64_t n = 0; n < 2000; ++n) {
        const uint64_t key = mix64(n);
        const auto d = eco::site_dimensions(key, eco::site_species(key));
        const StemCut a = cut_stem(d, live), b = buck_stem(d, live, {});
        CHECK(a.total_cm3 == b.total_cm3 && a.waste_cm3 == b.waste_cm3 && a.pieces == b.pieces);
        const StemCut c = buck_stem(d, live, {3000, 2600, 3000});
        int64_t sum = c.waste_cm3, length = 0;
        for (const Piece& p : c.pieces) {
            CHECK(p.length_mm >= live.min_piece_mm && p.small_mm <= p.large_mm && p.small_mm >= live.top_diameter_mm - 1);
            sum += p.volume_cm3;
            length += p.length_mm;
        }
        CHECK(c.total_cm3 == a.total_cm3 && sum == c.total_cm3 && c.waste_cm3 >= 0);
        CHECK(live.cut_height_mm + length <= d.height_mm);
    }
    const auto oak = eco::site_dimensions(kOakA, eco::Species::Oak);
    const StemCut mixed = buck_stem(oak, live, {3000, 1200});
    CHECK(mixed.pieces.size() > 3 && mixed.pieces[0].length_mm == 3000 && mixed.pieces[1].length_mm == 1200 && mixed.pieces[2].length_mm == 2000);
    if (ft::failures_in_current_test()) return;
    CHECK(mixed.pieces[0].large_mm == cut_stem(oak, live).pieces[0].large_mm);
    for (int bad : {-2000, 0, 499}) CHECK(buck_stem(oak, live, {bad}).pieces.empty());
    CHECK(buck_stem(oak, live, {2000000000}).pieces.empty());  // longer than the stem: refused, not trimmed
}

FT_TEST(carp_segments_join_only_at_supports) {
    Part p = part(Role::Plate, 1, 3000, 100, 100, Joint::Scarf, 300, {1500});
    CHECK((segments(p, 3000) == std::vector<Segment>{{0, 3000}}));
    CHECK((segments(p, 2999) == std::vector<Segment>{{0, 1650}, {1350, 3000}}));
    CHECK((segments(p, 1650).size() == 2) && segments(p, 1649).empty());
    p.joint = Joint::Butt;
    p.overlap_mm = 0;
    CHECK((segments(p, 1500) == std::vector<Segment>{{0, 1500}, {1500, 3000}}));
    CHECK(segments(p, 1499).empty());
    p.joint = Joint::None;
    CHECK(segments(p, 2999).empty() && segments(p, 3000).size() == 1);
    // Fewest pieces, checked against every choice of supports.
    std::mt19937_64 rng(5);
    for (int n = 0; n < 3000; ++n) {
        Part q = part(Role::FloorBoard, 1, 1000 + (int)(rng() % 4000), 150, 25, Joint::Butt);
        for (int s = 200 + (int)(rng() % 500); s < q.length_mm; s += 200 + (int)(rng() % 700)) q.supports.push_back(s);
        const int longest = 500 + (int)(rng() % 3000);
        size_t best = 0;
        for (uint32_t mask = 0; mask < 1u << q.supports.size(); ++mask) {
            int from = 0;
            size_t pieces = 1;
            bool ok = true;
            for (size_t i = 0; i < q.supports.size(); ++i)
                if (mask >> i & 1) ok &= q.supports[i] - from <= longest, from = q.supports[i], ++pieces;
            if (ok && q.length_mm - from <= longest && (!best || pieces < best)) best = pieces;
        }
        CHECK_MSG(segments(q, longest).size() == best, segments(q, longest).size() << " " << best);
    }
}

FT_TEST(carp_shelter_bill_from_geometry) {
    std::string err;
    const Shelter s;
    const Bill b = shelter_bill(s, err);
    CHECK_MSG(err.empty() && check_bill(b, {}, err), err);
    if (ft::failures_in_current_test()) return;
    std::map<Role, std::vector<Part>> by;
    for (const Part& p : b) by[p.role].push_back(p);
    auto count = [&](Role r) { return std::accumulate(by[r].begin(), by[r].end(), 0, [](int n, const Part& p) { return n + p.count; }); };
    // By hand, from a 3 m square with 100 mm frame, 600 mm spacing, 900 mm rise and 200 mm eaves.
    CHECK(count(Role::Sill) == 4 && count(Role::Plate) == 4 && count(Role::Post) == 9 && count(Role::Joist) == 4);
    CHECK(count(Role::Rafter) == 12 && count(Role::Ridge) == 1 && count(Role::GablePost) == 2);
    CHECK(by[Role::Post][0].length_mm == 2000 && by[Role::GablePost][0].length_mm == 800);
    CHECK(by[Role::Rafter][0].length_mm == 1954 && by[Role::Rafter][0].joint == Joint::None);
    CHECK(count(Role::FloorBoard) == 20 && count(Role::RoofBoard) == 28 && count(Role::WallBoard) == 75 && count(Role::GableBoard) == 12);
    // Boards cover their surfaces and no more than one extra row each.
    auto area = [&](Role r) { return std::accumulate(by[r].begin(), by[r].end(), 0., [](double n, const Part& p) { return n + p.count * 1e-6 * p.length_mm * p.width_mm; }); };
    const double walls = 4 * 3. * 2.2 - 1.16 * 2.2;
    CHECK(area(Role::FloorBoard) >= 9 && area(Role::FloorBoard) < 9.45);
    CHECK(area(Role::WallBoard) >= walls && area(Role::WallBoard) < walls + 4 * 3 * .15);
    CHECK(area(Role::RoofBoard) >= 2 * 3 * 1.954 && area(Role::RoofBoard) < 2 * 3 * (1.954 + .15));
    CHECK(area(Role::GableBoard) >= 2 * .5 * 3 * .9 && area(Role::GableBoard) < 2 * (.5 * 3 * .9 + 3 * .15));
    // The doorway: no joint over the opening, and 1,160 x 1,975 mm stays clear above the floor.
    const Part front = by[Role::Plate].back();
    CHECK(front.length_mm == 2800);
    for (int32_t at : front.supports) CHECK(std::abs(at - 1400) - front.overlap_mm / 2 < 1400 && std::abs(at - 1400) >= 580);
    CHECK(s.wall_mm - 2 * s.frame_mm - s.board_thickness_mm == 1975);
    // The bill follows the geometry.
    Shelter wide;
    wide.side_mm = 4000;
    const Bill w = shelter_bill(wide, err);
    CHECK(err.empty() && w[0].length_mm == 4000);
    auto volume = [](const Bill& x) { return std::accumulate(x.begin(), x.end(), 0., [](double n, const Part& p) { return n + 1e-9 * p.count * p.length_mm * p.width_mm * p.thickness_mm; }); };
    CHECK(volume(w) > volume(b) * 1.2);
    ft::measure("carp_shelter_net_volume", volume(b), "m3");
    ft::measure("carp_shelter_members", std::accumulate(b.begin(), b.end(), 0, [](int n, const Part& p) { return n + p.count; }), "members");
    // Impossible geometry is refused with a reason.
    for (auto change : std::vector<void (*)(Shelter&)>{
             [](Shelter& x) { x.side_mm = -3000; }, [](Shelter& x) { x.door_mm = 2900; }, [](Shelter& x) { x.door_mm = 0; },
             [](Shelter& x) { x.wall_mm = 150; }, [](Shelter& x) { x.spacing_mm = 0; }, [](Shelter& x) { x.rise_mm = 0; },
             [](Shelter& x) { x.board_thickness_mm = -25; }, [](Shelter& x) { x.eaves_mm = -1; }, [](Shelter& x) { x.side_mm = INT32_MAX; },
             [](Shelter& x) { x.scarf_mm = -2; }}) {
        Shelter x;
        change(x);
        err.clear();
        CHECK(shelter_bill(x, err).empty() && !err.empty());
    }
}

FT_TEST(carp_plans_are_possible_and_exact) {
    std::mt19937_64 rng(1212);
    auto pick = [&](int lo, int hi) { return lo + (int)(rng() % (uint64_t)(hi - lo + 1)); };
    int complete = 0, refused = 0, offcuts = 0;
    for (int n = 0; n < 600; ++n) {
        std::vector<Timber> stock;
        for (int i = pick(1, 14); i > 0; --i) {
            const int small = pick(60, 600);
            stock.push_back(round_log(rng(), pick(300, 4200), small + pick(0, 120), small));
        }
        for (int i = pick(0, 6); i > 0; --i) {
            Timber t = round_log(rng(), pick(400, 3000), 100, 100);
            t.shape = Shape::Sawn;
            t.log = id_of(rng());
            t.a_mm = pick(1, 3) * 50;
            t.b_mm = std::min(t.a_mm, pick(0, 1) ? 25 : 50);
            t.volume_cm3 = (int64_t)t.length_mm * t.a_mm * t.b_mm / 1000;
            stock.push_back(t);
        }
        Bill bill;
        for (int i = pick(1, 5); i > 0; --i) {
            const bool board = pick(0, 1);
            Part p = part(board ? Role::WallBoard : Role::Post, pick(1, 9), pick(300, 3200), board ? 150 : 100, board ? 25 : pick(1, 2) * 50);
            if (pick(0, 1)) {
                p.joint = pick(0, 1) ? Joint::Butt : Joint::Scarf;
                p.overlap_mm = p.joint == Joint::Scarf ? 200 : 0;
                for (int at = 400; at < p.length_mm - 200; at += 300) p.supports.push_back(at);
            }
            bill.push_back(p);
        }
        const CutPlan plan = plan_cuts(bill, {}, stock);
        check_plan(plan, bill, {}, stock);
        std::shuffle(stock.begin(), stock.end(), rng);
        CHECK(plan_cuts(bill, {}, stock) == plan);  // the order of the pieces does not matter
        complete += plan.complete;
        refused += (int)plan.refused.size();
        offcuts += (int)plan.offcuts.size();
        if (!plan.complete) CHECK(plan.missing_part < bill.size() && plan.made[plan.missing_part] == (int)plan.missing_member);
        if (ft::failures_in_current_test() > 5) return;
    }
    CHECK_MSG(complete > 100 && complete < 500 && refused > 100 && offcuts > 100, complete << " " << refused << " " << offcuts);
    ft::measure("carp_random_plans_complete_of_600", complete, "plans");
}

FT_TEST(carp_refuses_short_and_narrow_logs) {
    const SawRules r;
    const Bill post{part(Role::Post, 1, 2000, 100, 100)};
    auto plan = [&](const Timber& t) { return plan_cuts(post, r, {t}); };
    // A 100 mm square needs a 141.4 mm circle plus 10 mm of bark all round.
    CHECK(plan(round_log(1, 2000, 200, 162)).complete && !plan(round_log(1, 2000, 200, 161)).complete);
    CHECK(!plan(round_log(1, 1999, 400, 390)).complete);  // 1 mm short
    const CutPlan thin = plan(round_log(1, 3000, 400, 109));  // a fat butt does not help
    CHECK(!thin.complete && thin.refused.size() == 1 && thin.refused[0].second == LogFault::TooNarrow && thin.sources.empty());
    const CutPlan stub = plan(round_log(1, 499, 400, 390));
    CHECK(!stub.complete && stub.refused.size() == 1 && stub.refused[0].second == LogFault::TooShort);
    if (ft::failures_in_current_test()) return;
    // Any number of 2 m logs and long offcuts never becomes one continuous 3 m beam.
    std::vector<Timber> many;
    for (int i = 0; i < 30; ++i) many.push_back(round_log(10 + i, 2000, 500, 480));
    const CutPlan beam = plan_cuts({part(Role::Plate, 1, 3000, 100, 100)}, r, many);
    CHECK(!beam.complete && beam.missing_part == 0 && beam.parts.empty() && beam.made[0] == 0);
    const CutPlan joined = plan_cuts({part(Role::Plate, 1, 3000, 100, 100, Joint::Scarf, 300, {1500})}, r, many);
    CHECK(joined.complete && joined.scarf_joints == 1 && joined.parts.size() == 2 && joined.parts[0].length_mm + joined.parts[1].length_mm == 3300);
    many.push_back(round_log(99, 3000, 200, 170));
    const CutPlan whole = plan_cuts({part(Role::Plate, 1, 3000, 100, 100, Joint::Scarf, 300, {1500})}, r, many);
    CHECK(whole.complete && whole.scarf_joints == 0 && whole.sources[0].id == id_of(99));
}

FT_TEST(carp_two_holme_wood_oaks) {
    std::string err;
    const Bill shelter = shelter_bill({}, err);
    const TimberRules live;
    CHECK(eco::site_species(kOakA) == eco::Species::Oak && eco::site_species(kOakB) == eco::Species::Oak);
    CHECK(shelter.size() > 10);
    if (ft::failures_in_current_test()) return;
    const std::vector<std::pair<std::string, std::vector<int32_t>>> bucking{
        {"live_2m", {}}, {"one_3m", {3000}}, {"two_3m", {3000, 3000}}, {"three_3m", {3000, 3000, 3000}}};
    std::map<std::string, int> joints;
    for (const auto& [name, lengths] : bucking) {
        std::vector<Timber> stock;
        int64_t gathered = 0;
        auto fell = [&](uint64_t key) {
            for (const Timber& t : logs_of(key, buck_stem(eco::site_dimensions(key, eco::site_species(key)), live, lengths))) {
                stock.push_back(t);
                gathered += t.volume_cm3;
            }
        };
        fell(kOakA);
        fell(kOakB);
        if (name == "live_2m") {
            int64_t sum = 0;
            for (uint64_t k : {kOakA, kOakB})
                for (const Piece& p : cut_stem(eco::site_dimensions(k, eco::Species::Oak), live).pieces) sum += p.volume_cm3;
            CHECK(sum == gathered && sum >= 800000);  // enough for the live 16 bundles
            ft::measure("carp_oaks_logs", (double)stock.size(), "logs");
            for (uint64_t k : {kOakA, kOakB}) {
                const auto d = eco::site_dimensions(k, eco::Species::Oak);
                ft::measure("carp_oak_height", d.height_mm / 1000., "m");
                ft::measure("carp_oak_dbh", d.dbh_mm, "mm");
            }
        }
        CutPlan plan = plan_cuts(shelter, {}, stock);
        check_plan(plan, shelter, {}, stock);
        CHECK(!plan.complete && plan.missing_part < shelter.size());
        const Part& short_of = shelter[plan.missing_part];
        int64_t waste = 0, kerf = 0, opened = 0;
        for (const SourceUse& s : plan.sources) waste += s.waste_cm3, kerf += s.kerf_cm3, opened += s.volume_cm3;
        ft::measure("carp_" + name + "_gathered", gathered / 1000., "L");
        ft::measure("carp_" + name + "_two_oaks_made_" + role_name(short_of.role) + "_" + std::to_string(short_of.length_mm), plan.made[plan.missing_part], "members, then short");
        ft::measure("carp_" + name + "_two_oaks_parts", total(plan.parts) / 1000., "L");
        ft::measure("carp_" + name + "_two_oaks_offcuts_" + std::to_string(plan.offcuts.size()), total(plan.offcuts) / 1000., "L");
        ft::measure("carp_" + name + "_two_oaks_unopened_logs", (double)(stock.size() - plan.sources.size() - plan.refused.size()), "logs");
        ft::measure("carp_" + name + "_two_oaks_sawn_yield", 100. * (opened - waste) / opened, "%");
        ft::measure("carp_" + name + "_two_oaks_kerf", kerf / 1000., "L");
        // More oaks from the species table until the bill is met.
        int trees = 2;
        for (uint64_t n = 1; !plan.complete && trees < 30; ++n)
            if (const uint64_t key = mix64(n); eco::site_species(key) == eco::Species::Oak) {
                fell(key);
                ++trees;
                plan = plan_cuts(shelter, {}, stock);
            }
        CHECK(plan.complete);
        check_plan(plan, shelter, {}, stock);
        joints[name] = plan.scarf_joints;
        ft::measure("carp_" + name + "_oaks_needed", trees, "trees");
        ft::measure("carp_" + name + "_gathered_then", gathered / 1000., "L");
        ft::measure("carp_" + name + "_scarf_joints", plan.scarf_joints, "joints");
        ft::measure("carp_" + name + "_butt_joints", plan.butt_joints, "joints");
    }
    // 2 m logs: one scarf in each sill and in three plates, two in the front plate, which must miss the doorway.
    CHECK_MSG(joints["live_2m"] == 9 && joints["two_3m"] == 0, joints["live_2m"] << " " << joints["two_3m"]);
    // A bill these two trees can meet: the floor of the same shelter.
    Bill floor;
    for (const Part& p : shelter)
        if (p.role == Role::Sill || p.role == Role::Joist || p.role == Role::FloorBoard) floor.push_back(p);
    std::vector<Timber> stock = logs_of(kOakA, cut_stem(eco::site_dimensions(kOakA, eco::Species::Oak), live));
    for (const Timber& t : logs_of(kOakB, cut_stem(eco::site_dimensions(kOakB, eco::Species::Oak), live))) stock.push_back(t);
    const CutPlan plan = plan_cuts(floor, {}, stock);
    check_plan(plan, floor, {}, stock);
    CHECK(plan.complete);
    ft::measure("carp_floor_only_unopened_logs", (double)(stock.size() - plan.sources.size() - plan.refused.size()), "logs");
    const auto t0 = std::chrono::steady_clock::now();
    (void)plan_cuts(shelter, {}, stock);
    ft::measure("carp_plan_time", std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count(), "ms");
}

FT_TEST(carp_reserve_release_commit_once) {
    Rig rig;
    auto& l = rig.ledger;
    CHECK(rig.oak(kOakA) == Verdict::Ok && rig.oak(kOakB) == Verdict::Ok);
    rig.check();
    CHECK(l.volumes().on_stem > 0 && l.volumes().carried == 0 && l.available().empty());  // a stem is not stock yet
    CHECK(rig.preview(simple_bill()).complete == false);
    CHECK(l.reserve(++rig.request, simple_bill(), rig.preview(simple_bill())) == Verdict::InsufficientStock);
    CHECK(l.gather(++rig.request, kOakA) == Verdict::Ok && l.gather(++rig.request, kOakB) == Verdict::Ok);
    CHECK(l.gather(++rig.request, kOakA) == Verdict::NothingLeft && l.gather(rig.request, 12345) == Verdict::UnknownTree);
    rig.check();

    const CutPlan plan = rig.preview(simple_bill());
    CHECK(plan.complete);
    const uint64_t r1 = ++rig.request, before = l.state_hash();
    CHECK(l.reserve(r1, simple_bill(), plan) == Verdict::Ok);
    rig.check();
    CHECK(l.volumes().reserved > 0);
    if (ft::failures_in_current_test()) return;
    for (const SourceUse& s : plan.sources) CHECK(l.items().at(s.id).reservation == r1);
    for (const Timber& t : l.available())
        for (const SourceUse& s : plan.sources) CHECK(!(t.id == s.id));  // promised wood is not offered again
    CHECK(l.reserve(r1, simple_bill(), plan) == Verdict::Duplicate);
    CHECK(l.reserve(++rig.request, simple_bill(), plan) == Verdict::Stale);  // the same pieces, promised twice

    const uint64_t drop = ++rig.request;
    CHECK(l.release(drop, r1) == Verdict::Ok && l.release(drop, r1) == Verdict::Duplicate);
    CHECK(l.release(++rig.request, r1) == Verdict::UnknownReservation && l.commit(++rig.request, r1, 60) == Verdict::UnknownReservation);
    CHECK(l.volumes().reserved == 0 && l.available().size() == l.items().size() && l.state_hash() != before);  // the number is used up
    rig.check();

    const uint64_t r2 = ++rig.request;
    CHECK(l.reserve(r2, simple_bill(), plan) == Verdict::Ok);
    // The store fails: nothing is sawn and the reservation stands.
    rig.store_works = false;
    const uint64_t held = l.state_hash();
    CHECK(l.commit(++rig.request, r2, 100) == Verdict::CommitFailed && l.state_hash() == held);
    rig.store_works = true;
    const uint64_t c = ++rig.request;
    CHECK(l.commit(c, r2, 120) == Verdict::Ok);
    const uint64_t done = l.state_hash();
    CHECK(l.commit(c, r2, 121) == Verdict::Duplicate && l.commit(++rig.request, r2, 122) == Verdict::UnknownReservation);
    CHECK(l.release(++rig.request, r2) == Verdict::UnknownReservation && l.state_hash() == done);
    rig.check();
    int installed = 0;
    for (const auto& [id, h] : l.items())
        if (h.place == Place::Installed) {
            ++installed;
            CHECK(h.building == r2 && h.timber.shape == Shape::Sawn && h.timber.species == eco::Species::Oak && is_uuid7(id));
            CHECK(h.timber.tree == kOakA || h.timber.tree == kOakB);  // provenance survives the saw
            CHECK(!l.items().contains(h.timber.log));                // the log itself is gone
        }
    CHECK(installed == 12 && l.volumes().installed == total(plan.parts) && l.volumes().offcut == total(plan.offcuts));
}

FT_TEST(carp_stale_preview_and_full_pack) {
    Rig rig;
    auto& l = rig.ledger;
    rig.oak(kOakA);
    rig.oak(kOakB);
    l.gather(++rig.request, kOakA);
    const CutPlan old = rig.preview(simple_bill());
    CHECK(old.complete);
    if (ft::failures_in_current_test()) return;
    // New wood arrives and a better cut exists: the old preview is refused, a new one is accepted.
    const Bill tiny{part(Role::Post, 1, 1800, 100, 100)};
    CHECK(l.reserve(++rig.request, tiny, rig.preview(tiny)) == Verdict::Ok);
    CHECK(l.reserve(++rig.request, simple_bill(), old) == Verdict::Stale);
    CutPlan forged = rig.preview(simple_bill());
    CHECK(forged.complete);
    forged.sources[0].waste_cm3 -= 1000;
    CHECK(l.reserve(rig.request, simple_bill(), forged) == Verdict::Stale);
    Bill bigger = simple_bill();
    bigger[0].count = 5;
    CHECK(l.reserve(rig.request, bigger, rig.preview(simple_bill())) == Verdict::Stale);  // a preview of another bill
    CHECK(l.reserve(rig.request, simple_bill(), rig.preview(simple_bill())) == Verdict::Ok);
    rig.check();

    // Three slots: gathering stops at the limit and says so.
    Rig small(3);
    small.oak(kOakA);
    CHECK(small.ledger.gather(++small.request, kOakA) == Verdict::Ok && small.ledger.carried_count() == 3);
    CHECK(small.ledger.gather(++small.request, kOakA) == Verdict::InventoryFull && small.ledger.volumes().on_stem > 0);
    small.check();
    // One log gives a post and spare boards. They do not fit in the pack, so nothing is sawn and nothing is lost.
    const CutPlan one = small.preview(tiny);
    CHECK(one.complete && one.sources.size() == 1 && one.offcuts.size() >= 2);
    if (ft::failures_in_current_test()) return;
    const uint64_t r = ++small.request;
    CHECK(small.ledger.reserve(r, tiny, one) == Verdict::Ok);
    const uint64_t before = small.ledger.state_hash();
    CHECK(small.ledger.commit(++small.request, r, 60) == Verdict::InventoryFull && small.ledger.state_hash() == before);
    CHECK(small.ledger.release(small.request, r) == Verdict::Ok);
    small.check();
}

FT_TEST(carp_offcuts_are_used_again) {
    Rig rig;
    auto& l = rig.ledger;
    rig.oak(kOakA);
    l.gather(++rig.request, kOakA);
    const Bill post{part(Role::Post, 1, 1800, 180, 180)}, boards{part(Role::FloorBoard, 2, 900, 150, 25)};  // a stout post opens a wide log
    uint64_t r = ++rig.request;
    CHECK(l.reserve(r, post, rig.preview(post)) == Verdict::Ok && l.commit(++rig.request, r, 60) == Verdict::Ok);
    rig.check();
    const Volumes first = l.volumes();
    CHECK(first.offcut > 0);
    if (ft::failures_in_current_test()) return;
    // Two 0.9 m boards fit in one 2 m spare board: the plan takes that one offcut and opens no log.
    const CutPlan plan = rig.preview(boards);
    CHECK(plan.complete && plan.sources.size() == 1 && l.items().at(plan.sources[0].id).place == Place::Offcut);
    r = ++rig.request;
    CHECK(l.reserve(r, boards, plan) == Verdict::Ok && l.commit(++rig.request, r, 90) == Verdict::Ok);
    rig.check();
    CHECK(l.volumes().carried == first.carried && l.volumes().offcut < first.offcut);
    CHECK(!l.items().contains(plan.sources[0].id));
    // The remainder of 196 mm is shorter than the smallest useful offcut, so it is waste.
    CHECK(plan.offcuts.empty() && plan.sources[0].waste_cm3 == l.volumes().waste - first.waste);
    // Half a board used: the other half comes back as a shorter offcut from the same log.
    const Bill half{part(Role::FloorBoard, 1, 900, 150, 25)};
    const CutPlan part_used = rig.preview(half);
    CHECK(part_used.complete && part_used.offcuts.size() == 1 && part_used.offcuts[0].length_mm == 1096);
    if (ft::failures_in_current_test()) return;
    const Uuid log = l.items().at(part_used.sources[0].id).timber.log;
    r = ++rig.request;
    CHECK(l.reserve(r, half, part_used) == Verdict::Ok && l.commit(++rig.request, r, 95) == Verdict::Ok);
    int remainders = 0;
    for (const auto& [_, h] : l.items())
        if (h.place == Place::Offcut && h.timber.length_mm == 1096) {
            ++remainders;
            CHECK(h.timber.log == log && h.timber.tree == kOakA);
        }
    CHECK(remainders == 1);
    rig.check();
}

FT_TEST(carp_random_operations_balance_and_replay) {
    int64_t commits = 0, refusals = 0, steps = 0;
    for (uint64_t seed = 1; seed <= 12; ++seed) {
        std::mt19937_64 rng(seed);
        auto pick = [&](int lo, int hi) { return lo + (int)(rng() % (uint64_t)(hi - lo + 1)); };
        auto run = [&](std::vector<LedgerOp>& ops, std::vector<uint64_t>& hashes) {
            rng.seed(seed);
            Rig rig(pick(6, 90));
            auto& l = rig.ledger;
            std::vector<uint64_t> trees, reservations;
            CutPlan preview;
            Bill bill;
            for (int n = 0; n < 160; ++n) {
                const bool repeat = pick(0, 9) == 0 && rig.request > 0;  // a duplicate request now and then
                const uint64_t q = repeat ? rig.request : ++rig.request;
                const uint64_t before = l.state_hash(), last = l.last_request();
                Verdict v = Verdict::Ok;
                switch (pick(0, 7)) {
                    case 0: {
                        const uint64_t key = pick(0, 4) == 0 && !trees.empty() ? trees[0] : mix64(rng());
                        const auto species = eco::site_species(key);
                        v = l.fell(q, key, species, with_ids(buck_stem(eco::site_dimensions(key, species), {}, pick(0, 1) ? std::vector<int32_t>{} : std::vector<int32_t>{2500}), key));
                        if (v == Verdict::Ok) trees.push_back(key);
                        break;
                    }
                    case 1: case 2: v = l.gather(q, trees.empty() ? 1 : trees[(size_t)pick(0, (int)trees.size() - 1)]); break;
                    case 3: case 4:
                        bill = {part(Role::Post, pick(1, 3), pick(8, 24) * 100, 100, 100), part(Role::WallBoard, pick(1, 8), pick(4, 22) * 100, 150, 25)};
                        preview = plan_cuts(bill, {}, l.available());
                        [[fallthrough]];
                    case 5:
                        if (bill.empty()) continue;
                        v = l.reserve(q, bill, preview);
                        if (v == Verdict::Ok) reservations.push_back(q);
                        break;
                    case 6: v = l.release(q, reservations.empty() ? 9 : reservations[(size_t)pick(0, (int)reservations.size() - 1)]); break;
                    case 7: v = l.commit(q, reservations.empty() ? 9 : reservations[(size_t)pick(0, (int)reservations.size() - 1)], n); break;
                }
                if (v != Verdict::Ok) {
                    CHECK(l.state_hash() == before && l.last_request() == last);
                    ++refusals;
                } else {
                    CHECK(!repeat || q > last);
                }
                commits += v == Verdict::Ok && !rig.log.empty() && rig.log.back().kind == LedgerKind::Commit && rig.log.back().request == q;
                rig.check();
                hashes.push_back(l.state_hash());
                ++steps;
                if (ft::failures_in_current_test() > 5) return;
            }
            ops = rig.log;
        };
        std::vector<LedgerOp> a, b;
        std::vector<uint64_t> ha, hb;
        run(a, ha);
        run(b, hb);
        CHECK(ha == hb);  // same inputs, same result at every step
        // Replaying the operations alone, with no ids to mint and no planning, gives the same state.
        struct NoIds final : IdSource {
            Uuid make(uint64_t, int64_t) override { ft::fail(__FILE__, __LINE__, "replay minted an id"); return {}; }
        } none;
        rng.seed(seed);
        TimberLedger copy({}, pick(6, 90), none);
        std::string err;
        for (const LedgerOp& op : a) CHECK_MSG(copy.apply(op, err), err);
        CHECK(!ha.empty() && copy.state_hash() == ha.back());
        // Applied again, every operation is refused and nothing moves.
        for (const LedgerOp& op : a) CHECK(!copy.apply(op, err));
        CHECK(!ha.empty() && copy.state_hash() == ha.back());
    }
    CHECK_MSG(commits > 60 && refusals > 300, commits << " " << refusals);
    ft::measure("carp_random_steps", (double)steps, "steps");
    ft::measure("carp_random_commits", (double)commits, "commits");
    ft::measure("carp_random_refusals", (double)refusals, "refusals");
}

FT_TEST(carp_forged_operations_cannot_spend_twice) {
    Rig rig;
    auto& l = rig.ledger;
    rig.oak(kOakA);
    l.gather(++rig.request, kOakA);
    const Bill post{part(Role::Post, 1, 1800, 100, 100)};
    const uint64_t r = ++rig.request;
    CHECK(l.reserve(r, post, rig.preview(post)) == Verdict::Ok && l.commit(++rig.request, r, 60) == Verdict::Ok);
    const std::vector<LedgerOp> good = rig.log;
    if (ft::failures_in_current_test()) return;
    const uint64_t state = l.state_hash();
    std::string err;
    auto refuse = [&](LedgerOp op, const char* what) {
        op.request = l.last_request() + 1;
        CHECK_MSG(!l.apply(op, err) && l.state_hash() == state, what);
        rig.check();
    };
    refuse(good.back(), "the same commit under a new number");
    LedgerOp again = good[good.size() - 2];
    refuse(again, "reserving a log that was already sawn");
    refuse(good[0], "felling the same tree again");
    LedgerOp reborn = good[0];  // another tree, flawless except that its only log was sawn up already
    std::erase_if(reborn.logs, [&](const Timber& t) { return l.items().contains(t.id); });
    CHECK(reborn.logs.size() == 1);
    reborn.tree = reborn.logs[0].tree = 99;
    reborn.total_cm3 = reborn.logs[0].volume_cm3 + reborn.waste_cm3;
    refuse(reborn, "another tree that brings back a spent log");
    reborn.logs[0].id = reborn.logs[0].log = id_of(31337);
    reborn.request = l.last_request() + 1;
    {
        TimberLedger other = l;
        CHECK(other.apply(reborn, err));  // with a new id the same operation is fine
    }

    // The same log twice in one plan, a missing source, an inflated part and an early commit.
    const CutPlan fresh = rig.preview(simple_bill());
    CHECK(fresh.complete && fresh.sources.size() > 1);
    if (ft::failures_in_current_test()) return;
    LedgerOp hold;
    hold.kind = LedgerKind::Reserve;
    hold.bill = simple_bill();
    hold.plan = fresh;
    hold.plan.sources[1] = hold.plan.sources[0];
    refuse(hold, "one log listed twice");
    hold.plan = fresh;
    hold.plan.sources[0].id = id_of(424242);
    refuse(hold, "a log nobody owns");
    hold.plan = fresh;
    hold.plan.parts[0].volume_cm3 += 5000;
    refuse(hold, "a part larger than its size");
    hold.plan = fresh;
    hold.plan.sources[0].waste_cm3 -= 1;
    refuse(hold, "a balance that is off by 1 cm3");
    hold.plan = fresh;
    hold.plan.parts.pop_back();
    refuse(hold, "a plan that leaves a part out");
    // An offcut that claims to be a member would be installed for nothing, or read past the end of the bill.
    CHECK(!fresh.offcuts.empty());
    if (ft::failures_in_current_test()) return;
    for (uint32_t claim : {0u, (uint32_t)hold.bill.size(), 1'000'000u}) {
        hold.plan = fresh;
        hold.plan.offcuts[0].part = claim;
        refuse(hold, "an offcut that claims to be a part");
    }
    hold.plan = fresh;
    hold.plan.offcuts[0].member = 1;
    refuse(hold, "an offcut with a member number");
    hold.plan = fresh;
    hold.plan.parts[0].part = kOffcut;
    refuse(hold, "a part that claims to be an offcut");
    LedgerOp vast = reborn;  // balances, but would overflow the running totals
    vast.total_cm3 = INT64_MAX;
    vast.waste_cm3 = INT64_MAX - vast.logs[0].volume_cm3;
    refuse(vast, "a stem of impossible volume");
    LedgerOp early;
    early.kind = LedgerKind::Commit;
    early.reservation = 777;
    refuse(early, "a commit without a reservation");
    // New ids that already exist would put one name in two places.
    const uint64_t r2 = ++rig.request;
    CHECK(l.reserve(r2, simple_bill(), fresh) == Verdict::Ok);
    LedgerOp clash;
    clash.kind = LedgerKind::Commit;
    clash.request = l.last_request() + 1;
    clash.reservation = r2;
    for (size_t i = 0; i < fresh.parts.size() + fresh.offcuts.size(); ++i) clash.ids.push_back(id_of(5000 + i));
    const uint64_t held = l.state_hash();
    for (const Uuid& id : {l.available()[0].id, fresh.sources[0].id, clash.ids[1], Uuid{}}) {
        LedgerOp op = clash;
        op.ids[0] = id;
        CHECK(!l.apply(op, err) && l.state_hash() == held);
    }
    clash.ids.pop_back();
    CHECK(!l.apply(clash, err) && l.state_hash() == held);
    rig.check();
}

FT_TEST(carp_negative_and_absurd_sizes_are_refused) {
    const SawRules r;
    const std::vector<Timber> stock{round_log(1, 2000, 400, 380)};
    std::string err;
    auto refused = [&](const Part& p) {
        bool threw = false;
        try { (void)plan_cuts({p}, r, stock); } catch (const std::invalid_argument&) { threw = true; }
        return threw && !check_bill({p}, r, err);
    };
    CHECK(refused(part(Role::Post, 1, -2000, 100, 100)) && refused(part(Role::Post, 1, 0, 100, 100)));
    CHECK(refused(part(Role::Post, 1, 2000, -100, 100)) && refused(part(Role::Post, 1, 2000, 100, -100)) && refused(part(Role::Post, 1, 2000, 100, 0)));
    CHECK(refused(part(Role::Post, -1, 2000, 100, 100)) && refused(part(Role::Post, 0, 2000, 100, 100)));
    CHECK(refused(part(Role::Post, 1, 2000, 50, 100)));          // thickness above width
    CHECK(refused(part(Role::Post, INT32_MAX, 2000, 100, 100)) && refused(part(Role::Post, 1, INT32_MAX, 100, 100)));
    CHECK(refused(part(Role::Plate, 1, 3000, 100, 100, Joint::Scarf, -300, {1500})) && refused(part(Role::Plate, 1, 3000, 100, 100, Joint::Scarf, 0, {1500})));
    CHECK(refused(part(Role::Plate, 1, 3000, 100, 100, Joint::Butt, 0, {1500, 1400})) && refused(part(Role::Plate, 1, 3000, 100, 100, Joint::Butt, 0, {3000})));
    CHECK(refused(part(Role::Plate, 1, 3000, 100, 100, Joint::Butt, 0, {-5})) && refused(part(Role::Plate, 1, 3000, 100, 100, Joint::None, 0, {1500})));

    std::vector<Timber> bad(9, stock[0]);
    bad[0].length_mm = -2000;
    bad[1].a_mm = -400;
    bad[2].b_mm = 0;
    bad[3].volume_cm3 = -bad[3].volume_cm3;
    bad[4].volume_cm3 += 1;
    bad[5].id = {};
    bad[6].b_mm = bad[6].a_mm + 1;  // the small end is the larger one
    bad[7].length_mm = INT32_MAX;
    bad[8].shape = Shape::Sawn;     // a sawn piece with a log's volume
    for (const Timber& t : bad) {
        CHECK(!check_timber(t, err));
        bool threw = false;
        try { (void)plan_cuts(simple_bill(), r, {t}); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
    }
    bool twice = false;
    try { (void)plan_cuts(simple_bill(), r, {stock[0], stock[0]}); } catch (const std::invalid_argument&) { twice = true; }
    CHECK(twice);  // the same piece offered twice

    for (int i = 0; i < 6; ++i) {
        SawRules x;
        (i == 0 ? x.kerf_mm : i == 1 ? x.bark_mm : i == 2 ? x.min_log_mm : i == 3 ? x.min_small_mm : i == 4 ? x.min_offcut_mm : x.spare_width_mm) = -4;
        bool threw = false;
        try { (void)plan_cuts(simple_bill(), x, stock); } catch (const std::invalid_argument&) { threw = true; }
        CHECK_MSG(threw, i);
    }
    Rig rig;
    StemCut cut = with_ids(cut_stem(eco::site_dimensions(kOakA, eco::Species::Oak), {}), kOakA);
    const uint64_t state = rig.ledger.state_hash();
    for (int i = 0; i < 5; ++i) {
        StemCut x = cut;
        if (i == 0) x.pieces[0].length_mm = -x.pieces[0].length_mm;
        if (i == 1) x.waste_cm3 -= 1;
        if (i == 2) x.pieces[1].id = x.pieces[0].id;
        if (i == 3) x.pieces[2].id = {};
        if (i == 4) x.total_cm3 += x.waste_cm3 - 2 * x.waste_cm3 - 1, x.waste_cm3 = -1;  // balances, with negative waste
        CHECK(rig.ledger.fell(1, kOakA, eco::Species::Oak, x) == Verdict::BadInput && rig.ledger.state_hash() == state);
    }
    CHECK(rig.ledger.fell(1, kOakA, eco::Species::Oak, cut) == Verdict::Ok);
}
