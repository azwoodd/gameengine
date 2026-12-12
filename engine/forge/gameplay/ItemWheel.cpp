#include "forge/gameplay/ItemWheel.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <numbers>

namespace forge::play {

int slot_for_digit(int digit) {
    return digit >= 1 && digit <= 9 ? digit - 1 : digit == 0 ? 9 : -1;
}

int slot_at(double x, double y, double dead_px) {
    const double r = std::hypot(x, y);
    if (!std::isfinite(r) || !(r > 0) || r < dead_px) return -1;
    const double clockwise = std::atan2(x, -y) * 180 / std::numbers::pi;  // 0 is up
    return ((int)std::floor((clockwise + 18) / 36) + kWheelSlots) % kWheelSlots;
}

ItemWheel::ItemWheel(const WheelRules& rules) : rules_(rules), held_slot_(rules.hands_slot) {
    prev_.wheel = true;  // whatever is down at the start must be pressed again to count
    prev_.numbers = ~0u;
}

bool ItemWheel::assign(int slot, ItemId item) {
    if (slot < 0 || slot >= kWheelSlots || (slot == rules_.hands_slot && item != kEmptyHands)) return false;
    slots_[(size_t)slot] = item;
    return true;
}

void ItemWheel::choose(int slot, ItemId expected, const StockFn& stock, WheelView& out) {
    const ItemId item = slots_[(size_t)slot];
    out.outcome = Outcome::Refused;
    if (item != expected) {
        out.why = Why::SlotChanged;
    } else if (item != kEmptyHands && stock(item) <= 0) {
        out.why = Why::OutOfStock;
    } else {
        out.outcome = item == held_ ? Outcome::Kept : Outcome::Equipped;
        held_ = item;
        held_slot_ = slot;
    }
}

WheelView ItemWheel::update(const WheelInput& in, const StockFn& stock) {
    WheelView out;
    const ItemId before = held_;
    const bool was_open = open_, playing = in.active && !in.menu;
    const uint32_t digits = in.numbers & ~prev_.numbers & ((1u << kWheelSlots) - 1);
    const int digit_slot = digits ? std::countr_zero(digits) : -1;

    if (open_) {
        if (!playing || in.escape) {
            open_ = false;
            out.outcome = Outcome::Cancelled;
            out.why = !in.active ? Why::FocusLost : in.menu ? Why::Menu : Why::Escape;
            out.escape_used = in.escape;
        } else if (digits) {
            open_ = false;
            choose(digit_slot, slots_[(size_t)digit_slot], stock, out);
        } else {
            if (std::isfinite(in.dx) && std::isfinite(in.dy)) {
                // Steps of about a pixel, so the rim bends a stroke the same way at any frame rate.
                const int n = (int)std::clamp(std::ceil(std::hypot(in.dx, in.dy)), 1.0, 4096.0);
                for (int i = 0; i < n; ++i) {
                    x_ += in.dx / n;
                    y_ += in.dy / n;
                    if (const double r = std::hypot(x_, y_); r > rules_.reach_px) {
                        x_ *= rules_.reach_px / r;
                        y_ *= rules_.reach_px / r;
                    }
                }
            }
            if (!in.wheel) {
                open_ = false;
                const int slot = slot_at(x_, y_, rules_.dead_px);
                if (slot >= 0) {
                    choose(slot, shown_[(size_t)slot], stock, out);
                } else {
                    out.outcome = Outcome::Cancelled;
                    out.why = Why::DeadZone;
                }
            }
        }
    } else if (playing && !in.escape) {
        if (digits) {
            choose(digit_slot, slots_[(size_t)digit_slot], stock, out);
        } else if (in.wheel && !prev_.wheel) {
            open_ = true;
            x_ = y_ = 0;
            shown_ = slots_;
        }
    }

    if (held_ != kEmptyHands && stock(held_) <= 0) {  // used up: never keep a phantom in hand
        held_ = kEmptyHands;
        held_slot_ = rules_.hands_slot;
        if (out.outcome == Outcome::None) out.outcome = Outcome::RanOut;
    }

    withheld_ &= in.actions;
    if (was_open || open_ || !playing || held_ != before) {
        withheld_ |= in.actions;
        pressed_ = 0;
    }
    const uint32_t allowed = in.actions & ~withheld_;
    pressed_ |= allowed & ~level_;
    level_ = allowed;

    out.open = open_;
    if (open_) {
        out.hover = slot_at(x_, y_, rules_.dead_px);
        if (out.hover >= 0) {
            out.hover_item = shown_[(size_t)out.hover];
            out.hover_ready = out.hover_item == slots_[(size_t)out.hover] &&
                              (out.hover_item == kEmptyHands || stock(out.hover_item) > 0);
        }
        out.pointer_x = x_ / rules_.reach_px;
        out.pointer_y = y_ / rules_.reach_px;
    }
    out.held = held_;
    out.held_slot = held_slot_;
    out.look = !was_open;
    prev_ = in;
    return out;
}

TickActions ItemWheel::take() {
    const TickActions t{level_, pressed_};
    pressed_ = 0;
    return t;
}

}  // namespace forge::play
