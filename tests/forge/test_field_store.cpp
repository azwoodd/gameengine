// The trial field store, leaving without losing anything, and inputs held through a pause.
#include <sqlite3.h>

#include <atomic>
#include <filesystem>
#include <fstream>

#include "FieldCamp.hpp"
#include "forge/gameplay/ItemWheel.hpp"
#include "forge/store/FieldStore.hpp"

using namespace fieldfx;
namespace fs = std::filesystem;

namespace {

const char* kIdentity = "seed/landing/rules-1";

// A short session that leaves a mixed history behind.
void session(Camp& c) {
    CHECK(c.gather(item::Stone, 8) && c.gather(item::Fibre, 4) && c.gather(item::Stick, 4));
    DONE(c.craft(1));
    DONE(c.at(Do::BuildFire, c.who.feet + DVec3{1, 0, 0}));
    c.tools();
    DONE(c.adopt(c.stem(3, c.who.feet)));
    DONE(c.act(Do::Limb, c.field->state().logs.begin()->first));
    c.wait(100);
}

std::unique_ptr<FieldStore> open_into(Camp& c, const fs::path& file, std::string& err, const char* identity = kIdentity) {
    c.start();
    auto store = FieldStore::open(file, identity, c.cfg.landing, [&](const Change& x, std::string& why) { return c.field->replay(x, why); }, err);
    if (store) c.field->set_commit([s = store.get()](const Change& x) { return s->enqueue(x); });
    return store;
}

void sql(const fs::path& file, const std::string& text) {
    sqlite3* db = nullptr;
    CHECK(sqlite3_open(file.string().c_str(), &db) == SQLITE_OK && sqlite3_exec(db, text.c_str(), nullptr, nullptr, nullptr) == SQLITE_OK);
    sqlite3_close(db);
}

}  // namespace

FT_TEST(field_store_returns_exactly_what_was_played) {
    const fs::path file = ft::scratch_dir("field-store") / "field.db";
    std::string err;
    uint64_t h = 0;
    int64_t n = 0;
    {
        Camp c;
        auto store = open_into(c, file, err);
        CHECK_MSG(store, err);
        if (!store) return;
        session(c);
        CHECK(c.field->save() && store->flush() && !store->pending() && !store->failed());
        h = c.field->hash(), n = store->written();
        CHECK(n == c.field->state().changes && n > 10);
    }
    for (int again = 0; again < 2; ++again) {  // twice: opening writes nothing
        Camp c;
        auto store = open_into(c, file, err);
        CHECK_MSG(store && c.field->hash() == h && store->written() == n && !c.field->unsaved(), err);
    }
    {  // play on in the same file, then close without flushing: the destructor writes the rest
        Camp c;
        auto store = open_into(c, file, err);
        c.who.feet = metres(c.field->state().fires.begin()->second.at) + DVec3{-1, 0, 0};
        DONE(c.act(Do::FeedFire, c.field->state().fires.begin()->first, item::Stick));
        h = c.field->hash();
    }
    Camp c;
    auto store = open_into(c, file, err);
    CHECK_MSG(store && c.field->hash() == h && store->written() == n + 1, err);
    ft::measure("field.store.bytes_per_change", (double)fs::file_size(file) / (double)(n + 1), "B");
}

FT_TEST(field_store_refuses_damage_and_leaves_the_file_alone) {
    const fs::path dir = ft::scratch_dir("field-damage"), good = dir / "good.db";
    std::string err;
    {
        Camp c;
        auto store = open_into(c, good, err);
        session(c);
        CHECK(c.field->save() && store->flush());
    }
    auto bytes = [](const fs::path& f) {
        std::ifstream in(f, std::ios::binary);
        return std::string(std::istreambuf_iterator<char>(in), {});
    };
    auto refused = [&](const char* name, const std::string& change, const std::string& want, const char* identity = kIdentity) {
        const fs::path f = dir / (std::string(name) + ".db");
        fs::copy_file(good, f);
        if (!change.empty()) sql(f, change);
        const std::string before = bytes(f);
        Camp c;
        auto store = open_into(c, f, err, identity);
        CHECK_MSG(!store && err.find(want) != std::string::npos, name << ": " << err);
        store.reset();
        CHECK_MSG(bytes(f) == before, name << " was changed by a refused open");
        return c.field->state().changes;
    };
    refused("other-world", "", "another world", "seed/elsewhere/rules-1");
    refused("other-rules", "", "other rules", "seed/landing/rules-2");
    refused("newer", "UPDATE field SET version=2", "another version");
    refused("truncated", "DELETE FROM changes WHERE seq=(SELECT max(seq) FROM changes)", "cut short");
    refused("truncated-neatly", "DELETE FROM changes WHERE seq=(SELECT max(seq) FROM changes); UPDATE field SET head=head-1", "cut short");
    refused("hole", "DELETE FROM changes WHERE seq=4", "missing");
    refused("swapped", "UPDATE changes SET payload=(SELECT payload FROM changes WHERE seq=2) WHERE seq=3", "damaged");
    refused("extra-table", "CREATE TABLE more(x)", "unknown");
    refused("trigger", "CREATE TRIGGER t AFTER INSERT ON changes BEGIN DELETE FROM changes; END", "unknown");
    {
        const fs::path f = dir / "not-a-store.db";
        std::ofstream(f, std::ios::binary) << "this is a text file, and long enough to be read as a database header by mistake, or so it hopes.";
        Camp c;
        CHECK(!open_into(c, f, err) && !err.empty());
    }
    Camp c;
    CHECK_MSG(open_into(c, good, err), err);
}

FT_TEST(field_leaving_waits_for_the_last_change_and_a_failed_write_keeps_the_player) {
    const fs::path file = ft::scratch_dir("field-leave") / "field.db";
    std::string err;
    uint64_t on_disk = 0;
    {
        Camp c;
        auto store = open_into(c, file, err);
        CHECK_MSG(store, err);
        if (!store) return;
        LeaveGate gate;
        using State = LeaveGate::State;
        auto state = [&] { return gate.update(c.field->unsaved(), store->pending() > 0, store->failed()); };
        CHECK(state() == State::Stay);
        CHECK(c.gather(item::Stone, 2));
        std::atomic<bool> hold{true};
        store->set_fault([&](int64_t) {  // a slow disk: the write waits, then succeeds
            while (hold) std::this_thread::sleep_for(std::chrono::milliseconds(1));
            return false;
        });
        c.tick();
        gate.ask();  // pressed while the state is ahead of the store
        CHECK(state() == State::Saving && std::string(LeaveGate::text(state())) == "Saving before you leave");
        CHECK(c.field->save() && !c.field->unsaved());  // what the owner does on Saving: pause, then save once
        CHECK(state() == State::Saving && store->pending() > 0);
        CHECK(state() == State::Saving);  // the wish is kept, not dropped
        hold = false;
        CHECK(store->flush() && state() == State::Ready);
        gate.stay();
        CHECK(state() == State::Stay);

        on_disk = c.field->hash();
        store->set_fault([](int64_t) { return true; });  // the disk fails from here on
        c.act(Do::Drop, 0, item::Stone, 1);
        store->flush(2000);
        gate.ask();
        CHECK(store->failed() && store->pending() > 0 && state() == State::Failed && *LeaveGate::text(State::Failed));
        DENIED(c.act(Do::Drop, 0, item::Stone, 1), Deny::NotSaved);  // and nothing more is accepted
        CHECK(!c.field->save() && state() == State::Failed);
        c.wait(c.cfg.rules.autosave_ticks * 2);
        const auto notes = std::count_if(c.log.begin(), c.log.end(), [](const Report& r) { return r.what == Do::Save && r.deny == Deny::NotSaved; });
        CHECK_MSG(notes == 1, "warned " << notes << " times");
    }
    Camp c;
    CHECK_MSG(open_into(c, file, err) && c.field->hash() == on_disk, err);  // back to the last whole batch
}

FT_TEST(field_queue_is_bounded_and_refuses_instead_of_losing) {
    const fs::path file = ft::scratch_dir("field-queue") / "field.db";
    std::string err;
    std::atomic<bool> hold{true};
    uint64_t h = 0;
    {
        Camp c;
        auto store = open_into(c, file, err);
        CHECK_MSG(store, err);
        if (!store) return;
        store->set_fault([&](int64_t) {
            while (hold) std::this_thread::sleep_for(std::chrono::milliseconds(1));
            return false;
        });
        CHECK(c.act(Do::Collect, 0, item::Axe).phase == Phase::Done);
        c.give({});
        int accepted = 0;
        Report last;
        for (int i = 0; i < 400; ++i) {
            last = c.act(Do::Drop, 0, item::Axe);
            if (last.phase != Phase::Done) break;
            last = c.act(Do::Take, c.field->state().piles.begin()->first);
            if (last.phase != Phase::Done) break;
            accepted += 2;
        }
        CHECK_MSG(last.deny == Deny::NotSaved && accepted <= FieldStore::kMostPending && accepted > 100, accepted << " " << said(last));
        h = c.field->hash();
        hold = false;
        CHECK(store->flush() && c.field->hash() == h);
        CHECK(c.have(item::Axe) + (c.field->state().piles.empty() ? 0 : 1) == 1);  // still exactly one axe
    }
    Camp c;
    CHECK_MSG(open_into(c, file, err) && c.field->hash() == h, err);
}

// The live pause branch feeds the wheel an input with no actions. A button that is really still down is
// then forgotten, and counts as a new press on resume. Passing the true levels keeps it withheld.
FT_TEST(field_held_button_does_not_act_after_a_pause) {
    const StockFn none = [](ItemId) { return int64_t(0); };
    auto after_pause = [&](bool true_levels) {
        ItemWheel wheel;
        WheelInput in;
        wheel.update(in, none);
        in.actions = kUse | kBuild;  // held down when the game pauses
        wheel.update(in, none);
        wheel.take();
        WheelInput paused;
        paused.menu = true;
        paused.actions = true_levels ? in.actions : 0;
        for (int i = 0; i < 10; ++i) wheel.update(paused, none), wheel.take();
        wheel.update(in, none);  // resumed, the button never moved
        const TickActions t = wheel.take();
        return t.pressed | t.held;
    };
    CHECK(after_pause(true) == 0);
    CHECK(after_pause(false) == (kUse | kBuild));  // the defect, as the live code calls it today

    // The same wheel after a real release acts again.
    ItemWheel wheel;
    WheelInput in;
    wheel.update(in, none);
    in.menu = true, in.actions = kUse;
    wheel.update(in, none);
    in.menu = false;
    wheel.update(in, none);
    CHECK(wheel.take().held == 0);
    in.actions = 0;
    wheel.update(in, none);
    in.actions = kUse;
    wheel.update(in, none);
    CHECK(wheel.take().pressed == kUse);
}
