#pragma once
// One selection state for the hold-Q item wheel and the number keys. Pure: no input device, renderer,
// clock or inventory. The caller samples key levels once per drawn frame and passes a stock lookup.
//
// A slot stores an inventory identity and nothing else. It never creates, spends or reserves stock, and
// an illustration index is not an identity. One slot is always empty hands, so empty hands can be chosen
// whatever the other nine hold.
//
// Who acts. Gameplay actions pass through here. They are withheld while the wheel is open, while a menu
// is up or the game has no focus. Any action that was down during that time stays withheld until the key
// or button has been physically released, so a held click cannot become a strike or a placement when the
// wheel closes. The same rule applies when the held item changes under a held click.
//
// Frames and ticks. update() runs once per drawn frame, take() once per 60 Hz simulation tick. A press
// between two ticks is kept for the next tick, and dropped if the wheel opens first.
#include <array>
#include <cstdint>
#include <functional>

namespace forge::play {

using ItemId = uint64_t;              // stable inventory identity chosen by the caller
constexpr ItemId kEmptyHands = 0;
constexpr int kWheelSlots = 10;

enum Action : uint32_t {              // one bit per gameplay key
    kUse = 1, kInteract = 2, kCraft = 4, kBuild = 8, kRotate = 16,
    kBag = 32                         // opens the bag. Never equips anything.
};

struct WheelRules {                   // provisional, for playtesting
    double dead_px = 36;              // closer to the centre than this selects nothing
    double reach_px = 120;            // the pointer stops here, so turning back is quick
    int hands_slot = 9;               // key 0, the empty slot in the owner's HUD reference
};

struct WheelInput {                   // levels for one drawn frame
    bool active = true;               // the game window has focus and the captured mouse
    bool menu = false;                // a menu, bag or text field owns the keyboard
    bool wheel = false;               // Q
    bool escape = false;
    uint32_t numbers = 0;             // bit n is the key for slot n, see slot_for_digit
    uint32_t actions = 0;             // Action bits
    double dx = 0, dy = 0;            // mouse movement since the last frame, pixels right and down
};

// Available count of an identity, 0 when unknown. Never asked about empty hands.
using StockFn = std::function<int64_t(ItemId)>;

enum class Outcome : uint8_t { None, Equipped, Kept, Cancelled, Refused, RanOut };
enum class Why : uint8_t { None, DeadZone, Escape, FocusLost, Menu, OutOfStock, SlotChanged };

struct WheelView {                    // read-only result of one frame
    bool open = false;
    int hover = -1;                   // slot under the pointer, -1 in the dead zone
    ItemId hover_item = kEmptyHands;
    bool hover_ready = false;         // releasing now would select it
    double pointer_x = 0, pointer_y = 0;   // -1..1 of the reach, right and down
    int held_slot = 9;
    ItemId held = kEmptyHands;
    Outcome outcome = Outcome::None;  // set for one frame
    Why why = Why::None;
    bool look = true;                 // the camera may use this frame's mouse movement
    bool escape_used = false;         // Escape closed the wheel, do not also open a menu
};

struct TickActions {
    uint32_t held = 0;                // down now and allowed
    uint32_t pressed = 0;             // allowed presses since the previous tick
};

int slot_for_digit(int digit);        // 1..9 -> 0..8, 0 -> 9, otherwise -1
// Slot 0 is centred on twelve o'clock and slots run clockwise, 36 degrees each. The clockwise edge
// belongs to the next slot. x right, y down.
int slot_at(double x, double y, double dead_px);

class ItemWheel {
public:
    explicit ItemWheel(const WheelRules& rules = {});

    // False for a bad slot, or for an item in the empty-hands slot. The same item may sit in two slots.
    bool assign(int slot, ItemId item);
    // The secondary tool page can use all sectors. The normal belt reserves 0 for hands.
    void assign_tool_sector(int slot,ItemId item) {
        if (slot>=0 && slot<kWheelSlots) slots_[size_t(slot)]=item;
    }
    ItemId assigned(int slot) const { return slots_[(size_t)slot]; }

    WheelView update(const WheelInput& in, const StockFn& stock);
    TickActions take();
    ItemId held() const { return held_; }

private:
    void choose(int slot, ItemId expected, const StockFn& stock, WheelView& out);

    WheelRules rules_;
    std::array<ItemId, kWheelSlots> slots_{};
    std::array<ItemId, kWheelSlots> shown_{};  // the slots as they were when the wheel opened
    ItemId held_ = kEmptyHands;
    int held_slot_ = 9;
    bool open_ = false;
    double x_ = 0, y_ = 0;
    WheelInput prev_;
    uint32_t withheld_ = ~0u;   // must be released before it may act
    uint32_t level_ = 0, pressed_ = 0;
};

}  // namespace forge::play
