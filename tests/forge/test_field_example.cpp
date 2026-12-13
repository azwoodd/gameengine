// The example in research/worldforge/CLAUDE_GAMEPLAY_RESULTS.md, kept here so that it always compiles and
// works. It uses only the public interface, in the order a game frame would.
#include <filesystem>

#include "FieldCamp.hpp"
#include "forge/store/FieldStore.hpp"

using namespace fieldfx;

namespace {

struct Game {  // what the live game would own
    const FieldWorld& world;
    std::unique_ptr<Field> field;
    std::unique_ptr<FieldStore> store;  // tests only, until the wider save scope is approved
    Belt belt;
    LeaveGate leave;
    std::vector<std::string> messages;
    bool paused = false;

    Game(const FieldConfig& cfg, const FieldWorld& w, const HeightSource& heights, IdSource& ids, const std::filesystem::path& file) : world(w) {
        std::string err;
        field = std::make_unique<Field>(cfg, world, heights, ids);
        store = FieldStore::open(file, "seed/landing/rules-1", cfg.landing, [&](const Change& c, std::string& why) { return field->replay(c, why); }, err);
        CHECK_MSG(store, err);
        field->set_commit([this](const Change& c) { return store->enqueue(c); });
        belt.refresh(field->state().pack);
    }

    // Once per 60 Hz tick while the game runs. `pressed` is the player choosing the action on offer.
    void tick(const Walker& who, std::optional<Order> pressed) {
        std::vector<Order> orders;
        if (pressed) pressed->request = field->next_request(), orders.push_back(*pressed);
        std::vector<Report> reports;
        field->step(who, orders, reports);
        for (const Report& r : reports) {
            if (!r.text.empty()) messages.push_back(r.text);  // refusals, interruptions and notes are ready to show
            if (r.phase == Phase::Done) belt.refresh(field->state().pack);
        }
    }

    // Once per drawn frame. True when the game may return to the globe.
    bool may_leave() {
        LeaveGate::State s = leave.update(field->unsaved(), store->pending() > 0, store->failed());
        if (s == LeaveGate::State::Saving && field->unsaved()) paused = true, field->save();
        return leave.update(field->unsaved(), store->pending() > 0, store->failed()) == LeaveGate::State::Ready;
    }
};

}  // namespace

FT_TEST(field_example_in_the_handoff_works) {
    Camp c;  // only for its ground, trees and settings
    Game g(c.cfg, c.world, c.ground, c.ids, ft::scratch_dir("field-example") / "field.db");
    Walker who;

    // Walk to the nearest loose stone. The prompt is target.name, and target.preview says if E would work.
    const auto all = g.field->nearby(70, 2000);
    const auto stone = std::find_if(all.begin(), all.end(), [](const Target& t) { return t.item == item::Stone; });
    CHECK(stone != all.end());
    if (stone == all.end()) return;
    CHECK(stone->name == "Loose stone" && stone->preview.deny == Deny::TooFar && !stone->preview.text.empty());
    who.feet = stone->at + DVec3{.6, 0, 0}, who.hand = who.feet + DVec3{0, 1, 0};
    g.tick(who, {});
    const auto near = g.field->nearby(2.4);
    const auto same = std::find_if(near.begin(), near.end(), [&](const Target& t) { return t.id == stone->id; });
    CHECK(same != near.end() && same->preview.ok() && same->preview.ticks > 0);
    if (same == near.end()) return;

    // E: give the offered order, then draw the progress ring from view().job until it is done.
    g.tick(who, same->order);
    CHECK(g.field->view().job.what == Do::Pick && g.field->view().job.ticks_left > 0);
    while (g.field->view().job.request) g.tick(who, {});
    CHECK(count_of(g.field->state().pack, item::Stone) >= 1);
    CHECK(std::count(g.belt.slots().begin(), g.belt.slots().end(), item::Stone) == 1);  // it found its own slot

    // Q: every recipe with what it needs and lacks.
    for (const RecipeView& r : g.field->crafting())
        if (r.recipe->id == 1) CHECK(r.preview.deny == Deny::Missing && r.preview.missing == (std::vector<Stack>{{item::Fibre, 2}}));
    Order flakes;
    flakes.what = Do::Craft, flakes.recipe = 3;
    g.tick(who, flakes);
    while (g.field->view().job.request) g.tick(who, {});
    CHECK(count_of(g.field->state().pack, item::Flake) == 2);

    // The rack: one order per tool, and the belt shows each of them.
    for (ItemId tool : {item::Axe, item::Saw, item::Hammer}) {
        Order take;
        take.what = Do::Collect, take.item = tool;
        g.tick(who, take);
        CHECK(std::count(g.belt.slots().begin(), g.belt.slots().end(), tool) == 1);
    }

    // G: leave when everything is on disk, and not before.
    CHECK(!g.may_leave());
    g.leave.ask();
    for (int i = 0; i < 5000 && !g.may_leave(); ++i) g.store->flush(1);
    CHECK(g.may_leave() && g.paused && !g.field->unsaved());
}
