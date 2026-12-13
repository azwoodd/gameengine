#pragma once
// A disposable camp for the field tests: flat synthetic ground, a wood with a lake to the east, and a
// scripted person who walks at 1.4 m/s and gives orders. Nothing here touches a player folder.
#include <algorithm>
#include <initializer_list>
#include <memory>
#include <vector>

#include "FieldFixture.hpp"
#include "TestHarness.hpp"
#include "TreeFixture.hpp"
#include "forge/gameplay/Field.hpp"

namespace fieldfx {

// The terrain the places grow on: the same ground as TestWorld, 100 m up.
struct CampGround final : HeightSource {
    const TestWorld* world = nullptr;
    const LocalFrame* landing = nullptr;
    int32_t height_mm(const CubeInt& p) const override {
        const DVec3 l = landing->to_local(lattice_ecef(p, 100));
        return 100'000 + (int32_t)std::lround(world->height(l.x, l.z) * 1000);
    }
};

struct Camp {
    TestWorld world;
    CampGround ground;
    FixtureIds ids{1'700'000'000'000ull, 60};
    FieldConfig cfg;
    std::unique_ptr<Field> field;
    std::vector<Change> saved;
    bool store_works = true;
    Walker who;
    uint64_t request = 0;
    std::vector<Report> log;  // everything that was reported
    std::vector<Stack> goods;  // in the pack from the start, and after every reload

    explicit Camp(const FieldRules& rules = {}) {
        cfg.world_seed = treefx::kWorldSeed;
        const Tile t = treefx::pilot_area().corner_tile;
        cfg.landing = LocalFrame::at_ecef(lattice_ecef(tile_corner(t, 1, 1, kSampleLevel), 100));
        world.cover = [](double x, double) { return Habitat{.45, .05, 0, x > 34 ? 1. : x > 28 ? .12 : 0.}; };
        cfg.habitat = [this](const DVec3& p) {
            const DVec3 l = cfg.landing.to_local(p);
            return world.cover(l.x, l.z);
        };
        cfg.rules = rules;
        ground.world = &world, ground.landing = &cfg.landing;
        start();
    }
    Camp(const Camp&) = delete;
    void listen() {
        field->set_commit([this](const Change& c) {
            if (store_works) saved.push_back(c);
            return store_works;
        });
    }
    void start() {
        field = std::make_unique<Field>(cfg, world, ground, ids);
        give(goods);
        listen();
    }
    // Everything in memory is thrown away and read back from the saved changes.
    bool reload(std::string& err) {
        field = std::make_unique<Field>(cfg, world, ground, ids);
        give(goods);
        for (const Change& c : saved) {
            Change back;
            const auto bytes = encode_change(c, cfg.landing);
            if (!decode_change(bytes.data(), bytes.size(), cfg.landing, back) || !(back == c)) {
                err = "the record does not survive its own encoding";
                return false;
            }
            if (!field->replay(back, err)) return false;
        }
        listen();
        return true;
    }
    std::vector<Report> tick(const std::vector<Order>& o = {}) {
        std::vector<Report> r;
        field->step(who, o, r);
        log.insert(log.end(), r.begin(), r.end());
        return r;
    }
    void wait(int ticks) {
        for (int i = 0; i < ticks; ++i) tick();
    }
    // Gives one order and waits for its end. A cut is struck until the piece comes apart.
    Report act(const Order& o, int most = 200'000) {
        Report r = once(o, most);
        for (int i = 0; i < 60 && r.phase == Phase::Struck; ++i) r = once(o, most);
        return r;
    }
    // One order: of a cut, a single stroke.
    Report once(Order o, int most = 200'000) {
        o.request = request = std::max(request + 1, field->next_request());
        auto r = tick({o});
        for (int i = 0; i <= most; ++i) {
            for (const Report& x : r)
                if (x.request == o.request && x.phase != Phase::Started) return x;
            r = tick();
        }
        return {o.request, o.what, Phase::Refused, Deny::BadOrder, "it never ended", {}, 0};
    }
    Report act(Do what, uint64_t target = 0, ItemId item = kEmptyHands, int32_t count = 1) {
        Order o;
        o.what = what, o.target = target, o.item = item, o.count = count;
        return act(o);
    }
    Report craft(uint32_t recipe, int32_t times = 1) {
        Order o;
        o.what = Do::Craft, o.recipe = recipe, o.count = times;
        return act(o);
    }
    Report at(Do what, const DVec3& p, const DVec3& dir = {}, uint64_t target = 0) {
        Order o;
        o.what = what, o.at = p, o.dir = dir, o.target = target;
        return act(o);
    }
    Report cut(uint64_t log_id, int32_t mm) {
        Order o;
        o.what = Do::Saw, o.target = log_id, o.mm[0] = mm;
        return act(o);
    }
    Report adopt(const StemFact& s) { return field->adopt(s); }
    void stand(const DVec3& p) {
        who.feet = {p.x, world.ground(p.x, p.z), p.z};
        who.hand = who.feet + DVec3{0, 1, 0};
        who.exertion = Exertion::Still;
    }
    double walk_to(const DVec3& p, double stop_short = 1.0) {
        double peak_tension = 0;
        for (int i = 0; i < 60 * 600; ++i) {
            const DVec3 d = flattened(p - who.feet);
            if (length(d) <= stop_short) break;
            stand(who.feet + normalize(d) * std::min(1.4 / 60 * field->view().pace, length(d)));
            who.exertion = Exertion::Walk;
            tick();
            peak_tension = std::max(peak_tension, field->view().rope.tension_n);
        }
        who.exertion = Exertion::Still;
        return peak_tension;
    }
    // Walks from place to place until the pack holds `n` of an item. False when there is none in sight.
    bool gather(ItemId item, int64_t n, double sight = 70) {
        while (have(item) < n) {
            const auto all = field->nearby(sight, 2000);
            const auto t = std::find_if(all.begin(), all.end(), [&](const Target& x) { return x.item == item; });
            if (t == all.end()) return false;
            walk_to(t->at);
            if (act(Do::Pick, t->id, kEmptyHands, 100).phase != Phase::Done) return false;
        }
        return true;
    }
    int64_t have(ItemId i) const { return count_of(field->state().pack, i); }
    const Log& wood(uint32_t id) const { return field->state().logs.at(id); }
    DVec3 middle(uint32_t id) const { return lerp3(metres(wood(id).a), metres(wood(id).b), .5); }
    bool wood_balances() const {
        const FieldState& s = field->state();
        return s.wood_in == standing_wood(s) + s.wood_waste + s.wood_split;
    }
    // A stem as the forest would hand it over, lying along +x from `butt`.
    StemFact stem(uint64_t tree, const DVec3& butt, int32_t dbh_mm = 320, int32_t height_mm = 15'000) {
        eco::TreeDimensions d{height_mm, dbh_mm, dbh_mm + 60, 5000, 2600};
        StemFact f;
        whole_stem(d, {}, tree, eco::Species::Birch, ids.make(tree, 0), f.timber);
        f.branches_cm3 = f.timber.volume_cm3 / 4;
        f.crown_mm = d.crown_radius_mm;
        f.butt = butt + DVec3{0, f.timber.a_mm * .0005, 0};
        f.tip = f.butt + DVec3{f.timber.length_mm * .001, 0, 0};
        return f;
    }
    // Puts goods in the pack without gathering them. They are not in the saved changes, so a test that
    // reloads must take them out again first or not use this at all.
    void give(const std::vector<Stack>& more) {
        Stock& pack = const_cast<FieldState&>(field->state()).pack;
        for (const Stack& s : more) add_to(pack, {s});
    }
    void tools() {
        for (ItemId t : {item::Axe, item::Saw}) act(Do::Collect, 0, t);
    }
};

inline std::string said(const Report& r) { return r.text + " (phase " + std::to_string((int)r.phase) + ", deny " + std::to_string((int)r.deny) + ")"; }

}  // namespace fieldfx

#define DONE(call)                                                                                   \
    do {                                                                                             \
        const forge::play::Report done_ = (call);                                                    \
        CHECK_MSG(done_.phase == forge::play::Phase::Done, #call << ": " << fieldfx::said(done_));    \
    } while (0)
#define DONE_OR_STRUCK(call)                                                                          \
    do {                                                                                             \
        const forge::play::Report done_ = (call);                                                    \
        CHECK_MSG(done_.phase == forge::play::Phase::Done || done_.phase == forge::play::Phase::Struck, #call << ": " << fieldfx::said(done_)); \
    } while (0)
#define DENIED(call, reason)                                                                          \
    do {                                                                                             \
        const forge::play::Report denied_ = (call);                                                  \
        CHECK_MSG(denied_.phase == forge::play::Phase::Refused && denied_.deny == (reason) && !denied_.text.empty(), \
                  #call << ": " << fieldfx::said(denied_));                                          \
    } while (0)
