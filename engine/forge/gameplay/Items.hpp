#pragma once
// What can be carried, and what can be made from it by hand. Plain data and pure functions.
//
// Units. Every item has a whole-number count and a mass in grams per unit. A recipe never gives out more
// mass than it takes in, so nothing is free. Water is carried only in vessels. Trunks and beams are not
// items: they are individual pieces with their own size, see Field.hpp.
//
// All numbers are provisional, for playtesting.
#include <cstdint>
#include <map>
#include <string>
#include <vector>

#include "forge/gameplay/ItemWheel.hpp"

namespace forge::play {

// New identities start at 100, clear of the numbers the live expedition uses for its wheel (0 to 17).
namespace item {
enum : ItemId {
    Stone = 100, Stick, Fibre, Berries, Root, Bark,                // gathered
    Tinder = 110, Cord, Rope, Flake, Firewood, Bandage, RoastRoot,  // made
    Meat = 117, RoastMeat,
    RawWater = 120, CleanWater,
    Vessel = 130, FireDrill, StoneKnife, StoneAxe,  // made tools
    Cloth = 134, Peg, Nail, Torch,  // 137: bark and cord on a stick; lit at a fire, it burns down to nothing
    Block = 138,                    // a pulley block: fixed to a beam, a rope through it lifts what it is tied to
    Fertiliser = 139,               // wood ash and rotted fibre: a sapling grows on, a picked plant grows back
    Iron = 160, Copper, Coal, Clay, Lead, Limestone, Quartz, Salt, Sulphur, Tin, Zinc,
    Axe = 140, Saw, Hammer, Pick, Knife, Hoe, Rake, Chisel, Shovel,  // the rack, one identity per tool
    Bow = 150, Arrow,                                        // see Archery.hpp
    // Woven cloth boiled with a dye (Aaron, 16 December: tent colours, cloth as a sheet for anything).
    RedCloth = 152, OchreCloth, CharcoalCloth, BarkCloth, GreenCloth,
    Bucket = 157, LargeBucket = 158  // Bucket is the medium one (Aaron, 16 December: a medium and a large)
};
}
// Plain woven cloth or any dyed one: a tent's cover, a tarp.
bool is_cloth(ItemId id);
// Buckets hold water in 250 ml portions. Recipe 29 makes the medium bucket (12 L; every bucket made before
// 16 December is one), recipe 30 the large (20 L).
inline constexpr int kBucketUnits=48;
inline constexpr int kLargeBucketUnits=80;
inline constexpr bool bucket_recipe(int32_t recipe) { return recipe==29 || recipe==30; }

struct ItemDef {
    ItemId id = kEmptyHands;
    const char* name = "";
    const char* unit = "";
    int32_t mass_g = 0;
    int32_t bulk_cm3 = 0;  // room taken in the pack
    bool tool = false;     // used, never used up
    bool liquid = false;   // needs a vessel
};
const ItemDef* find_item(ItemId id);
const std::vector<ItemDef>& items();

struct Stack {
    ItemId item = kEmptyHands;
    int64_t count = 0;
    bool operator==(const Stack&) const = default;
};
using Stock = std::map<ItemId, int64_t>;  // no zero entries
int64_t count_of(const Stock& s, ItemId id);
// Adds signed amounts. Changes nothing and returns false when an amount would fall below zero, an item is
// unknown or a count would overflow.
bool add_to(Stock& s, const std::vector<Stack>& delta);

struct PackRules {
    int32_t max_mass_g = 32'000;
    int32_t max_bulk_cm3 = 70'000;
    int32_t max_length_mm = 650;        // longer timber does not go in the pack
    int32_t vessel_units = 4;           // water portions one vessel holds
    bool external_tools = false;         // one of each rack tool rides on the belt
};
struct Load {
    int64_t mass_g = 0, bulk_cm3 = 0, water = 0, water_room = 0;
};
// Granted units occupy no mass or volume until spent. Water still needs real vessels.
Load load_of(const Stock& s, const PackRules& r, const Stock* granted = nullptr);
enum class Fit : uint8_t { Yes = 0, TooHeavy, NoRoom, NoVessel };
// `extra` is timber already in the pack: only its mass and bulk are used.
Fit fits(const Stock& s, const PackRules& r, const Load& extra = {}, const Stock* granted = nullptr);

enum class Station : uint8_t { Hands = 0, Fire = 1 };
enum class Craft : uint8_t { Materials = 0, Tools, Fire, Food, Care };  // categories for the crafting wheel
struct Recipe {
    uint32_t id = 0;
    const char* name = "";
    Craft group = Craft::Materials;
    Station station = Station::Hands;
    std::vector<Stack> in, out;
    std::vector<ItemId> tools;  // any one of these must be carried. Empty: bare hands will do.
    int32_t ticks = 60;
};
const std::vector<Recipe>& recipes();
const Recipe* find_recipe(uint32_t id);
// Every recipe uses known items, takes something in and never creates mass.
bool check_recipes(const std::vector<Recipe>& list, std::string& err);
std::vector<Stack> recipe_delta(const Recipe& r, int32_t times = 1);  // in as negative, out as positive
// What is still missing for `times` runs, empty when the ingredients are there.
std::vector<Stack> missing_for(const Recipe& r, const Stock& s, int32_t times = 1);
bool has_tool(const Recipe& r, const Stock& s);

// Ten quick slots that fill themselves. An item takes the first free slot when it is first owned, and its
// slot empties when the last one is gone. Nothing unowned ever appears. The last slot is always the hands.
class Belt {
public:
    void refresh(const Stock& owned);      // call after the stock changed
    bool put(int slot, ItemId item);       // a chosen arrangement: swaps when the item already has a slot
    ItemId at(int slot) const { return slots_[(size_t)slot]; }
    const std::array<ItemId, kWheelSlots>& slots() const { return slots_; }

private:
    Stock owned_;
    std::array<ItemId, kWheelSlots> slots_{};
};

// Where each stack lies in a bag or a chest. How much there is belongs to the stock: this only keeps the places,
// so it can be lost or wrong without anything being lost from the world.
class Slots {
public:
    static constexpr size_t columns = 6, rows = 5;
    Slots() : cells_(columns * rows) {}
    // Makes the cells add up to the stock. What was there stays, what is new goes onto its own kind or the first free cell.
    void sync(const Stock& has);
    size_t size() const { return cells_.size(); }
    const Stack& at(size_t i) const;
    // Into a free cell or onto the same item. A whole stack put on another kind changes places with it.
    bool move(size_t from, size_t to, int64_t count);
    void tidy();                           // one stack of each, tools first, then by weight
    void next_from(size_t i) { from_ = i; }  // the cell the next thing to leave will leave from
    void next_to(size_t i) { to_ = i; }      // and the next to arrive will arrive in
    const std::vector<Stack>& cells() const { return cells_; }
    void restore(std::vector<Stack> cells);

private:
    std::vector<Stack> cells_;
    size_t from_ = SIZE_MAX, to_ = SIZE_MAX;
};
const char* about(ItemId id);              // what it is good for, in a line

}  // namespace forge::play
