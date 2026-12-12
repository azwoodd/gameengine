// Atlas checkpoint 2: one selection state for the hold-Q wheel and the number keys.
#include <algorithm>
#include <cmath>
#include <map>
#include <numbers>
#include <random>
#include <span>

#include "TestHarness.hpp"
#include "forge/gameplay/ItemWheel.hpp"

using namespace forge::play;

namespace {

constexpr double kDeg = std::numbers::pi / 180;

struct Rig {  // a wheel with nine different items, 100 + slot, and a stock table
    ItemWheel wheel;
    std::map<ItemId, int64_t> stock;
    int asked_for_hands = 0;
    WheelInput in;
    StockFn fn = [this](ItemId id) {
        asked_for_hands += id == kEmptyHands;
        auto it = stock.find(id);
        return it == stock.end() ? int64_t(0) : it->second;
    };
    Rig() {
        for (int i = 0; i < 9; ++i) {
            CHECK(wheel.assign(i, 100 + i));
            stock[100 + i] = 5;
        }
        frame();  // everything up once, so that no key counts as held since before the start
    }
    WheelView frame(double dx = 0, double dy = 0) {
        in.dx = dx;
        in.dy = dy;
        return wheel.update(in, fn);
    }
    WheelView open() {
        in.wheel = false;
        frame();
        in.wheel = true;
        return frame();
    }
    WheelView push(double clockwise_deg, double px) {
        return frame(std::sin(clockwise_deg * kDeg) * px, -std::cos(clockwise_deg * kDeg) * px);
    }
    WheelView release() {
        in.wheel = false;
        return frame();
    }
    WheelView key(int digit) {
        in.numbers = 1u << std::max(0, slot_for_digit(digit));
        auto v = frame();
        in.numbers = 0;
        frame();
        return v;
    }
};

}  // namespace

FT_TEST(wheel_sectors_start_at_twelve_and_run_clockwise) {
    const int digits[10] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 0};
    for (int i = 0; i < 10; ++i) CHECK(slot_for_digit(digits[i]) == i);
    for (int bad : {-1, 10, 99}) CHECK(slot_for_digit(bad) == -1);
    CHECK(slot_at(0, -50, 36) == 0);   // up
    CHECK(slot_at(50, -1, 36) == 2);   // just above three o'clock
    CHECK(slot_at(0, 50, 36) == 5);    // down
    CHECK(slot_at(-50, -1, 36) == 8);  // just above nine o'clock
    for (int i = 0; i < 10; ++i)
        for (double r : {36.0001, 60.0, 119.0, 5000.0})
            for (double off : {-18 + 1e-6, -9.0, 0.0, 9.0, 18 - 1e-6}) {
                const double a = (i * 36 + off) * kDeg;
                CHECK_MSG(slot_at(std::sin(a) * r, -std::cos(a) * r, 36) == i, "slot " << i << " offset " << off << " r " << r);
                const double b = (i * 36 + 18 + 1e-6) * kDeg;
                CHECK(slot_at(std::sin(b) * r, -std::cos(b) * r, 36) == (i + 1) % 10);
            }
    for (int i = 0; i < 360; ++i) {
        const double s = std::sin(i * kDeg), c = std::cos(i * kDeg);
        CHECK(slot_at(s * 35.999, c * 35.999, 36) == -1);
        CHECK(slot_at(s * 36.001, c * 36.001, 36) >= 0);
    }
    CHECK(slot_at(0, 0, 0) == -1);
    CHECK(slot_at(NAN, 0, 36) == -1);
}

FT_TEST(wheel_and_keys_reach_the_same_item) {
    for (int slot = 0; slot < 10; ++slot) {
        Rig a, b;
        CHECK(a.open().open);
        CHECK(a.frame().hover == -1);
        const auto shown = a.push(slot * 36, 90);
        CHECK(shown.open && shown.hover == slot && shown.hover_ready && !shown.look);
        CHECK(shown.held == kEmptyHands);  // a preview equips nothing
        const auto by_wheel = a.release();
        const auto by_key = b.key(slot == 9 ? 0 : slot + 1);
        const ItemId want = slot == 9 ? kEmptyHands : ItemId(100 + slot);
        CHECK(shown.hover_item == want);
        CHECK(by_wheel.held == want && by_key.held == want);
        CHECK(by_wheel.held_slot == slot && by_key.held_slot == slot);
        CHECK(by_wheel.outcome == by_key.outcome);
        CHECK(by_wheel.outcome == (slot == 9 ? Outcome::Kept : Outcome::Equipped));
        CHECK(!by_wheel.open && !by_wheel.look);  // the release frame's movement went to the wheel
        const auto next = a.frame();
        CHECK(next.outcome == Outcome::None && next.look);  // reported once
        CHECK(a.stock == b.stock);
    }
}

FT_TEST(wheel_cancels_safely) {
    struct Case { Why why; void (*act)(Rig&); };
    const Case cases[] = {
        {Why::DeadZone, [](Rig& r) { r.in.wheel = false; }},
        {Why::Escape, [](Rig& r) { r.in.escape = true; }},
        {Why::FocusLost, [](Rig& r) { r.in.active = false; }},
        {Why::Menu, [](Rig& r) { r.in.menu = true; }},
    };
    for (const auto& c : cases)
        for (bool same_frame_release : {false, true}) {
            Rig r;
            r.key(3);
            CHECK(r.wheel.held() == 102);
            r.open();
            if (c.why != Why::DeadZone) CHECK(r.push(72 * 2, 100).hover == 4);
            c.act(r);
            if (same_frame_release) r.in.wheel = false;
            const auto v = r.frame();
            CHECK(!v.open && v.outcome == Outcome::Cancelled && v.why == c.why);
            CHECK(v.held == 102 && v.held_slot == 2);
            CHECK(v.escape_used == (c.why == Why::Escape));
            // Q still down after the cause has gone does not reopen it. A new press does.
            r.in.escape = r.in.menu = false;
            r.in.active = true;
            for (int i = 0; i < 5; ++i) {
                const auto w = r.push(0, 50);
                CHECK(!w.open && w.outcome == Outcome::None);
            }
            CHECK(r.release().outcome == Outcome::None);
            CHECK(r.wheel.held() == 102);
            CHECK(r.open().open);
        }
    Rig r;  // a press made inside a menu or without focus never opens the wheel
    for (int i = 0; i < 2; ++i) {
        (i ? r.in.menu : r.in.active) = i != 0;
        r.in.wheel = true;
        r.in.numbers = 1;
        CHECK(!r.frame().open);
        r.in.active = true;
        r.in.menu = false;
        CHECK(!r.frame().open);
        CHECK(r.wheel.held() == kEmptyHands);
        r.in.wheel = false;
        r.in.numbers = 0;
        r.frame();
    }
    r.in.escape = true;  // Escape with no wheel open belongs to the game
    CHECK(!r.frame().escape_used);
}

FT_TEST(wheel_pointer_is_bounded_and_returns_to_the_centre) {
    Rig r;
    r.open();
    auto v = r.frame(9000, 0);
    CHECK(std::abs(v.pointer_x - 1) < 1e-9 && std::abs(v.pointer_y) < 1e-9);
    v = r.frame(-90, 0);
    CHECK(v.hover == -1);  // 30 px from the centre, whatever was overshot
    CHECK(r.frame(NAN, INFINITY).hover == -1);
    CHECK(r.release().why == Why::DeadZone);
    CHECK(r.open().hover == -1);  // a new gesture starts centred
    r.release();
    r.in.wheel = true;
    CHECK(r.frame(0, -500).hover == -1);  // movement before and during the press belongs to the camera
}

FT_TEST(wheel_never_hands_out_what_is_not_in_stock) {
    Rig r;
    r.stock[104] = 0;
    r.stock.erase(105);
    r.stock[106] = -3;
    r.key(1);
    for (int digit : {5, 6, 7}) {
        const auto v = r.key(digit);
        CHECK(v.outcome == Outcome::Refused && v.why == Why::OutOfStock && v.held == 100 && v.held_slot == 0);
    }
    r.open();
    auto v = r.push(4 * 36, 80);
    CHECK(v.hover == 4 && !v.hover_ready);
    CHECK(r.release().why == Why::OutOfStock);
    // Stock runs out while the item is under the pointer.
    r.open();
    CHECK(r.push(3 * 36, 80).hover_ready);
    r.stock[103] = 0;
    v = r.release();
    CHECK(v.outcome == Outcome::Refused && v.why == Why::OutOfStock && v.held == 100);
    // Stock arrives while previewing.
    r.open();
    CHECK(!r.push(3 * 36, 80).hover_ready);
    r.stock[103] = 1;
    v = r.release();
    CHECK(v.outcome == Outcome::Equipped && v.held == 103);
    // The slot is given another item while previewing. Neither item is taken by surprise.
    r.open();
    r.push(1 * 36, 80);
    CHECK(r.wheel.assign(1, 108));
    CHECK(!r.frame().hover_ready);
    v = r.release();
    CHECK(v.outcome == Outcome::Refused && v.why == Why::SlotChanged && v.held == 103);
    // An unassigned slot is empty hands.
    CHECK(r.wheel.assign(2, kEmptyHands));
    v = r.key(3);
    CHECK(v.outcome == Outcome::Equipped && v.held == kEmptyHands && v.held_slot == 2);
    CHECK(r.asked_for_hands == 0);
}

FT_TEST(wheel_empty_hands_are_always_available) {
    Rig r;
    CHECK(!r.wheel.assign(9, 500));
    CHECK(r.wheel.assign(9, kEmptyHands));
    CHECK(!r.wheel.assign(-1, 5) && !r.wheel.assign(10, 5));
    r.key(1);
    CHECK(r.wheel.held() == 100);
    r.stock.clear();
    // The last one is used up: empty hands, reported once.
    auto v = r.frame();
    CHECK(v.held == kEmptyHands && v.held_slot == 9 && v.outcome == Outcome::RanOut);
    CHECK(r.frame().outcome == Outcome::None);
    r.stock[100] = 1;
    r.key(1);
    CHECK(r.key(0).held == kEmptyHands);
    r.key(1);
    r.open();
    CHECK(r.push(9 * 36, 70).hover_ready);
    CHECK(r.release().held == kEmptyHands);
    WheelRules first;
    first.hands_slot = 0;
    ItemWheel other(first);
    CHECK(!other.assign(0, 7) && other.assign(9, 7));
}

FT_TEST(wheel_simultaneous_events_have_one_result) {
    auto mask = [](std::initializer_list<int> digits) {
        uint32_t m = 0;
        for (int d : digits) m |= 1u << std::max(0, slot_for_digit(d));
        return m;
    };
    {   // a number during the preview ends the gesture. The release then does nothing.
        Rig r;
        r.open();
        r.push(4 * 36, 80);
        r.in.numbers = mask({2});
        auto v = r.frame();
        CHECK(!v.open && v.outcome == Outcome::Equipped && v.held == 101);
        CHECK(!r.frame().open);
        CHECK(r.release().outcome == Outcome::None);
        CHECK(r.wheel.held() == 101);
    }
    {   // number and release in one frame: the number, once
        Rig r;
        r.open();
        r.push(4 * 36, 80);
        r.in.numbers = mask({2});
        CHECK(r.release().held == 101);
        CHECK(r.frame().outcome == Outcome::None);
    }
    {   // two numbers in one frame: the lower slot
        Rig r;
        r.in.numbers = mask({7, 3, 0});
        CHECK(r.frame().held == 102);
    }
    {   // Q and a number in one frame: the number, no wheel
        Rig r;
        r.in.wheel = true;
        r.in.numbers = mask({4});
        const auto v = r.frame();
        CHECK(!v.open && v.held == 103);
        CHECK(!r.frame().open);
    }
    for (int cause = 0; cause < 3; ++cause) {  // every cancel beats a number, a release and a press
        Rig r;
        r.key(1);
        r.open();
        r.push(4 * 36, 80);
        r.in.numbers = mask({2});
        (cause == 0 ? r.in.escape : r.in.menu) = cause < 2;
        if (cause == 2) r.in.active = false;
        const auto v = r.release();
        CHECK(v.outcome == Outcome::Cancelled && v.held == 100);
        r.in.escape = r.in.menu = false;
        r.in.active = true;
        CHECK(r.frame().held == 100);  // the number is still down: no new press
    }
    {   // a held number repeats nothing, and a held Q selects nothing
        Rig r;
        r.in.numbers = mask({1});
        CHECK(r.frame().outcome == Outcome::Equipped);
        for (int i = 0; i < 100; ++i) CHECK(r.frame().outcome == Outcome::None);
    }
    {   // the movement of the release frame still counts, as it would at a higher frame rate
        Rig r;
        r.open();
        r.in.wheel = false;
        CHECK(r.push(6 * 36, 90).held == 106);
    }
}

FT_TEST(wheel_held_click_never_leaks_into_the_game) {
    for (uint32_t bit : {uint32_t(kUse), uint32_t(kInteract), uint32_t(kCraft), uint32_t(kBuild), uint32_t(kRotate), uint32_t(kBag)})
        for (int before = 0; before < 2; ++before)
            for (int how = 0; how < 6; ++how) {  // release, dead zone, Escape, focus, menu, number
                Rig r;
                r.wheel.take();
                if (before) {
                    r.in.actions = bit;
                    r.frame();
                    const auto t = r.wheel.take();
                    CHECK(t.held == bit && t.pressed == bit);  // ordinary use passes untouched
                    CHECK(r.wheel.take().pressed == 0);
                }
                r.in.wheel = true;
                r.frame();
                CHECK(r.wheel.take().held == 0);
                r.in.actions = bit;
                if (how != 1) r.push(2 * 36, 80);
                r.frame();
                CHECK(r.wheel.take().held == 0);
                if (how == 2) r.in.escape = true;
                else if (how == 3) r.in.active = false;
                else if (how == 4) r.in.menu = true;
                else if (how == 5) r.in.numbers = 2;
                else r.in.wheel = false;
                r.frame();
                r.in.escape = r.in.menu = r.in.wheel = false;
                r.in.active = true;
                r.in.numbers = 0;
                for (int i = 0; i < 30; ++i) {
                    r.frame();
                    const auto t = r.wheel.take();
                    CHECK_MSG(t.held == 0 && t.pressed == 0, "bit " << bit << " before " << before << " how " << how);
                }
                r.in.actions = 0;
                r.frame();
                r.in.actions = bit;
                r.frame();
                const auto t = r.wheel.take();
                CHECK(t.held == bit && t.pressed == bit);  // and works again after a release
            }
}

FT_TEST(wheel_click_edges_around_a_gesture) {
    {   // pressed in the frame before Q, at a frame rate above the tick rate: dropped, not delayed
        Rig r;
        r.in.actions = kUse;
        r.frame();
        r.in.wheel = true;
        r.frame();
        CHECK(r.wheel.take().pressed == 0);
    }
    {   // a click shorter than a tick still arrives once
        Rig r;
        r.in.actions = kUse;
        r.frame();
        r.in.actions = 0;
        r.frame();
        auto t = r.wheel.take();
        CHECK(t.pressed == kUse && t.held == 0);
        t = r.wheel.take();
        CHECK(t.pressed == 0);
    }
    {   // click together with a number key: the new item does not act
        Rig r;
        r.in.actions = kUse;
        r.in.numbers = 1;
        CHECK(r.frame().held == 100);
        auto t = r.wheel.take();
        CHECK(t.held == 0 && t.pressed == 0);
        r.in.numbers = 0;
        r.frame();
        CHECK(r.wheel.take().held == 0);
    }
    {   // the same item chosen again leaves steady chopping alone
        Rig r;
        r.key(1);
        r.in.actions = kUse;
        r.frame();
        CHECK(r.wheel.take().held == kUse);
        r.in.numbers = 1;
        CHECK(r.frame().outcome == Outcome::Kept);
        CHECK(r.wheel.take().held == kUse);
    }
    {   // the last berry is eaten with the button down: no bare-handed strike follows
        Rig r;
        r.key(4);
        r.in.actions = kUse;
        r.frame();
        CHECK(r.wheel.take().held == kUse);
        r.stock[103] = 0;
        CHECK(r.frame().outcome == Outcome::RanOut);
        CHECK(r.wheel.take().held == 0);
    }
    {   // the click that captures the mouse, and a key held since before the start
        Rig r;
        r.in.active = false;
        r.frame();
        r.in.actions = kUse;
        r.frame();
        r.in.active = true;
        r.frame();
        CHECK(r.wheel.take().held == 0);
        ItemWheel fresh;
        fresh.update(r.in, r.fn);
        CHECK(fresh.take().held == 0 && fresh.take().pressed == 0);
    }
}

FT_TEST(wheel_bag_is_an_action_not_an_item) {
    Rig r;
    r.key(2);
    r.wheel.take();
    r.in.actions = kBag;
    const auto v = r.frame();
    CHECK(v.held == 101 && v.outcome == Outcome::None);
    CHECK(r.wheel.take().pressed == kBag);
    r.in.menu = true;  // the bag is open now
    r.in.actions = 0;
    r.frame();
    r.in.actions = kUse;  // clicking in the bag
    r.frame();
    r.in.menu = false;
    r.frame();
    CHECK(r.wheel.take().held == 0);
    CHECK(r.wheel.held() == 101);
}

// Timelines in continuous time, sampled at different frame rates with a fixed 60 Hz simulation.
namespace {

struct Gesture {
    double at = 0, length = 0;      // Q down, seconds
    double angle1 = 0, angle2 = 0;  // two straight mouse strokes, degrees clockwise
    double px1 = 0, px2 = 0;
    double click_at = 0, click_length = 0;
    int end = 0;                    // 0 release, 1 Escape shortly before the release
};

struct Played {
    std::vector<ItemId> held;         // after each gesture
    std::vector<double> angle;        // pointer direction in the last open frame
    int outcomes = 0, leaked = 0, strikes = 0, double_results = 0;
};

Played play(const std::vector<Gesture>& all, double fps, double until) {
    Rig r;
    Played out;
    // Gestures sit 1.7 s apart, so only the neighbours of the current one can matter.
    auto near = [&](double t) {
        const size_t i = size_t(std::max(0.0, (t - 1) / 1.7));
        const size_t a = std::min(all.size(), i ? i - 1 : 0);
        return std::span(all).subspan(a, std::min<size_t>(3, all.size() - a));
    };
    auto path = [&](std::span<const Gesture> some, double t) {
        double x = 0, y = 0;
        for (const auto& g : some) {
            const double a = std::clamp((t - g.at - g.length * 0.2) / (g.length * 0.3), 0.0, 1.0);
            const double b = std::clamp((t - g.at - g.length * 0.5) / (g.length * 0.3), 0.0, 1.0);
            x += std::sin(g.angle1 * kDeg) * g.px1 * a + std::sin(g.angle2 * kDeg) * g.px2 * b;
            y += -std::cos(g.angle1 * kDeg) * g.px1 * a - std::cos(g.angle2 * kDeg) * g.px2 * b;
        }
        return std::pair{x, y};
    };
    size_t done = 0;
    int64_t tick = 0;
    int here = 0;
    double angle = 0;
    for (int64_t f = 1; f / fps < until; ++f) {
        const double t = f / fps;
        r.in = {};
        bool intended = false;
        const auto some = near(t);
        for (const auto& g : some) {
            r.in.wheel |= t >= g.at && t < g.at + g.length;
            r.in.escape |= g.end == 1 && t >= g.at + g.length * 0.9 && t < g.at + g.length + 0.1;
            if (t >= g.click_at && t < g.click_at + g.click_length) r.in.actions |= kUse;
            // One deliberate click well after each gesture.
            if (t >= g.at + g.length + 0.5 && t < g.at + g.length + 0.6) { r.in.actions |= kUse; intended = true; }
        }
        const auto [x, y] = path(some, t);
        const auto [px, py] = path(some, (f - 1) / fps);
        const auto v = r.frame(x - px, y - py);
        if (v.open && v.hover >= 0) angle = std::atan2(v.pointer_x, -v.pointer_y) / kDeg;
        if (v.outcome != Outcome::None) ++out.outcomes, ++here;
        while (double(tick + 1) / 60 <= t + 1e-9) {
            ++tick;
            const auto a = r.wheel.take();
            if (a.pressed) ++(intended ? out.strikes : out.leaked);
            else if (a.held && !intended) ++out.leaked;
        }
        if (done < all.size() && t > all[done].at + all[done].length + 0.3) {
            out.held.push_back(r.wheel.held());
            out.angle.push_back(angle);
            out.double_results += here > 1;
            here = 0;
            ++done;
        }
    }
    return out;
}

}  // namespace

FT_TEST(wheel_one_selection_per_gesture_at_every_frame_rate) {
    std::mt19937_64 rng(1212);
    auto u = [&](double a, double b) { return std::uniform_real_distribution<double>(a, b)(rng); };
    std::vector<Gesture> all;
    std::vector<ItemId> want;
    for (int i = 0; i < 400; ++i) {  // straight strokes to the middle of a sector, with a held click somewhere
        Gesture g;
        g.at = 1 + i * 1.7 + u(0, 0.1);
        g.length = u(0.12, 0.6);
        const int slot = i % 10;
        g.angle1 = g.angle2 = slot * 36 + u(-15, 15);
        g.px1 = g.px2 = u(25, 200);
        g.click_at = g.at + g.length * u(0.1, 0.9);
        g.click_length = u(0.05, 0.4);
        g.end = i % 7 == 3;
        all.push_back(g);
        want.push_back(g.end ? (want.empty() ? kEmptyHands : want.back()) : slot == 9 ? kEmptyHands : ItemId(100 + slot));
    }
    const double until = 1 + 400 * 1.7 + 2;
    for (double fps : {30.0, 60.0, 144.0}) {
        const auto p = play(all, fps, until);
        CHECK_MSG(p.held == want, "fps " << fps);
        CHECK_MSG(p.outcomes == 400 && p.double_results == 0, "fps " << fps << " outcomes " << p.outcomes);
        CHECK_MSG(p.leaked == 0, "fps " << fps << " leaked " << p.leaked);
        CHECK_MSG(p.strikes == 400, "fps " << fps << " strikes " << p.strikes);
        ft::measure("wheel_gestures_" + std::to_string(int(fps)) + "fps", p.outcomes, "outcomes");
    }
    // Bent strokes that run into the rim. A fast bend can fall inside one 30 fps frame, which then sees a
    // straight line. The direction may differ by less than 8 degrees, so nearer edges are not compared.
    std::vector<Gesture> bent;
    for (int i = 0; i < 400; ++i) {
        Gesture g;
        g.at = 1 + i * 1.7;
        g.length = u(0.2, 0.8);
        g.angle1 = u(0, 360);
        g.angle2 = g.angle1 + u(-130, 130);
        g.px1 = u(60, 260);
        g.px2 = u(40, 200);
        g.click_at = g.at - 0.02;
        g.click_length = u(0.05, 0.9);
        bent.push_back(g);
    }
    const auto fine = play(bent, 2000, until);
    double worst = 0;
    int compared = 0;
    for (double fps : {30.0, 60.0, 144.0}) {
        const auto p = play(bent, fps, until);
        CHECK(p.outcomes == 400 && p.double_results == 0);
        CHECK(p.held.size() == 400 && fine.held.size() == 400);
        for (size_t i = 0; i < std::min(p.held.size(), fine.held.size()); ++i) {
            worst = std::max(worst, std::abs(std::remainder(p.angle[i] - fine.angle[i], 360)));
            const double edge = std::abs(std::remainder(fine.angle[i] - 18, 36));
            if (edge < 8) continue;
            ++compared;
            CHECK_MSG(p.held[i] == fine.held[i], "fps " << fps << " gesture " << i << " angle " << fine.angle[i]);
        }
    }
    CHECK_MSG(compared > 500, compared);
    CHECK_MSG(worst < 8, worst);
    ft::measure("wheel_bent_strokes_compared", compared, "gestures");
    ft::measure("wheel_bent_strokes_worst_direction_difference", worst, "deg");
}

FT_TEST(wheel_random_input_keeps_its_promises) {
    std::mt19937_64 rng(77);
    Rig r;
    r.wheel.take();
    uint32_t dirty = 0;  // actions seen down while the game may not act, and not yet released
    bool was_open = false;
    int equips = 0, opens = 0, acted = 0;
    ItemId held = kEmptyHands;
    for (int i = 0; i < 200000; ++i) {
        auto chance = [&](int n) { return rng() % n == 0; };
        if (chance(9)) r.in.wheel = !r.in.wheel;
        r.in.escape = chance(60);
        if (chance(r.in.active ? 200 : 8)) r.in.active = !r.in.active;
        if (chance(r.in.menu ? 8 : 150)) r.in.menu = !r.in.menu;
        r.in.numbers = chance(12) ? uint32_t(rng() % 1024) : 0;
        for (int b = 0; b < 6; ++b)
            if (chance(7)) r.in.actions ^= 1u << b;
        if (chance(40)) r.stock[100 + rng() % 9] = int64_t(rng() % 3);
        if (chance(300)) r.wheel.assign(int(rng() % 10), rng() % 4 ? 100 + rng() % 9 : 0);
        const auto v = r.frame(double(int(rng() % 121)) - 60, double(int(rng() % 121)) - 60);
        dirty &= r.in.actions;
        if (v.open || was_open || !r.in.active || r.in.menu || v.held != held) dirty |= r.in.actions;
        const auto t = r.wheel.take();
        CHECK((t.held & dirty) == 0);
        CHECK((t.pressed & dirty) == 0);
        CHECK(!v.open || (t.held | t.pressed) == 0);
        CHECK(v.held == kEmptyHands || r.stock[v.held] > 0);
        CHECK(!(v.open && (!r.in.active || r.in.menu || !r.in.wheel)));
        CHECK(v.outcome != Outcome::Equipped || v.held != held);
        CHECK(v.held == held || v.outcome == Outcome::Equipped || v.held == kEmptyHands);
        equips += v.outcome == Outcome::Equipped;
        opens += v.open && !was_open;
        acted += t.pressed != 0;
        was_open = v.open;
        held = v.held;
        if (ft::failures_in_current_test() > 5) return;
    }
    CHECK(equips > 1000 && opens > 1000 && acted > 1000);
    CHECK(r.asked_for_hands == 0);
}
