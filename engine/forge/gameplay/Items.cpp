#include "forge/gameplay/Items.hpp"

#include <algorithm>

namespace forge::play {

const std::vector<ItemDef>& items() {
    using namespace item;
    static const std::vector<ItemDef> all{
        {Stone, "Stone", "stone", 800, 400},
        {Stick, "Stick", "stick", 250, 500},
        {Fibre, "Plant fibre", "bundle", 50, 400},
        {Berries, "Berries", "handful", 100, 150},
        {Root, "Wild root", "root", 150, 200},
        {Bark, "Birch bark", "sheet", 120, 400},
        {Tinder, "Tinder", "bundle", 40, 250},
        {Cord, "Cord", "metre", 20, 30},
        {Rope, "Rope", "10 m coil", 760, 1500},
        {Flake, "Sharp flake", "flake", 200, 80},
        {Firewood, "Firewood", "billet", 2000, 2900},
        {Bandage, "Bandage", "bandage", 100, 200},
        {RoastRoot, "Roast root", "root", 120, 200},
        {Meat, "Raw meat", "portion", 320, 350},
        {RoastMeat, "Roast meat", "portion", 250, 280},
        {RawWater, "Untreated water", "250 ml", 250, 0, false, true},  // the vessel takes the room
        {CleanWater, "Clean water", "250 ml", 250, 0, false, true},
        {Vessel, "Bark vessel", "vessel", 240, 1500, true},
        {FireDrill, "Fire drill", "drill", 450, 600, true},
        {StoneKnife, "Stone knife", "knife", 400, 400, true},
        {StoneAxe, "Stone axe", "axe", 1000, 1500, true},
        {Cloth, "Woven cloth", "sheet", 300, 2200},
        {Peg, "Tent peg", "peg", 110, 140},
        {Nail, "Iron nail", "nail", 10, 4},
        {Torch, "Torch", "torch", 420, 1800},
        {Block, "Pulley block", "block", 600, 900},
        {Fertiliser, "Ash fertiliser", "handful", 150, 250},
        {RedCloth, "Berry-red cloth", "sheet", 300, 2200},
        {OchreCloth, "Ochre cloth", "sheet", 300, 2200},
        {CharcoalCloth, "Charcoal cloth", "sheet", 300, 2200},
        {BarkCloth, "Bark-brown cloth", "sheet", 300, 2200},
        {GreenCloth, "Nettle-green cloth", "sheet", 300, 2200},
        {Iron, "Iron ore", "chunk", 600, 260},
        {Copper, "Copper ore", "chunk", 600, 260},
        {Coal, "Coal", "chunk", 600, 260},
        {Clay, "Clay", "chunk", 600, 260},
        {Lead, "Lead ore", "chunk", 600, 260},
        {Limestone, "Limestone", "chunk", 600, 260},
        {Quartz, "Quartz", "chunk", 600, 260},
        {Salt, "Salt", "chunk", 600, 260},
        {Sulphur, "Sulphur", "chunk", 600, 260},
        {Tin, "Tin ore", "chunk", 600, 260},
        {Zinc, "Zinc ore", "chunk", 600, 260},
        {Axe, "Wood axe", "axe", 1600, 2500, true},
        {Saw, "Hand saw", "saw", 700, 2500, true},
        {Hammer, "Hammer", "hammer", 900, 1500, true},
        {Pick, "Pickaxe", "pickaxe", 2500, 4000, true},
        {Knife, "Field knife", "knife", 300, 400, true},
        {Hoe, "Hoe", "hoe", 1400, 3500, true},
        {Rake, "Rake", "rake", 1300, 4000, true},
        {Shovel, "Wooden shovel", "shovel", 1450, 4000, true},
        {Chisel, "Chisel", "chisel", 350, 400, true},
        {Bow, "Longbow", "bow", 680, 2600, true},
        {Arrow, "Arrow", "arrow", 40, 90},
    };
    return all;
}

bool is_cloth(ItemId id) { return id == item::Cloth || (id >= item::RedCloth && id <= item::GreenCloth); }

const ItemDef* find_item(ItemId id) {
    // Recipe display only. The finished bucket is a world object.
    static const ItemDef bucket{item::Bucket,"Medium bucket","bucket",1000,16000};
    static const ItemDef large{item::LargeBucket,"Large bucket","bucket",1750,36000};
    if (id==item::Bucket) return &bucket;
    if (id==item::LargeBucket) return &large;
    for (const ItemDef& d : items())
        if (d.id == id) return &d;
    return nullptr;
}

int64_t count_of(const Stock& s, ItemId id) {
    auto it = s.find(id);
    return it == s.end() ? 0 : it->second;
}

bool add_to(Stock& s, const std::vector<Stack>& delta) {
    Stock next = s;
    for (const Stack& d : delta) {
        if (!find_item(d.item) || d.count > 1'000'000 || d.count < -1'000'000) return false;
        next[d.item] += d.count;
    }
    for (auto it = next.begin(); it != next.end();) {
        if (it->second < 0 || it->second > 1'000'000) return false;
        it = it->second ? std::next(it) : next.erase(it);
    }
    s = std::move(next);
    return true;
}

Load load_of(const Stock& s, const PackRules& r, const Stock* granted) {
    Load l;
    for (const auto& [id, n] : s) {
        const ItemDef* d = find_item(id);
        if (!d) continue;
        const bool belt=r.external_tools && ((id>=item::Axe && id<=item::Shovel) || id==item::Rope || id==item::Bow);
        const auto ordinary=granted ? std::max<int64_t>(0,n-count_of(*granted,id)) : n;
        const auto packed=ordinary-(belt && ordinary>0?1:0);
        l.mass_g += packed*d->mass_g;
        l.bulk_cm3 += packed*d->bulk_cm3;
        if (d->liquid) l.water += n;
    }
    l.water_room = count_of(s, item::Vessel) * r.vessel_units;
    return l;
}

Fit fits(const Stock& s, const PackRules& r, const Load& extra, const Stock* granted) {
    const Load l = load_of(s, r, granted);
    if (l.water > l.water_room) return Fit::NoVessel;
    if (l.mass_g + extra.mass_g > r.max_mass_g) return Fit::TooHeavy;
    return l.bulk_cm3 + extra.bulk_cm3 > r.max_bulk_cm3 ? Fit::NoRoom : Fit::Yes;
}

const std::vector<Recipe>& recipes() {
    using namespace item;
    const std::vector<ItemId> edge{Flake, StoneKnife, StoneAxe, Knife, Axe, Chisel};
    static const std::vector<Recipe> all{
        {1, "Twist cord", Craft::Materials, Station::Hands, {{Fibre, 2}}, {{Cord, 4}}, {}, 240},
        {2, "Lay a rope", Craft::Materials, Station::Hands, {{Cord, 40}}, {{Rope, 1}}, {}, 900},
        {3, "Knock off flakes", Craft::Materials, Station::Hands, {{Stone, 1}}, {{Flake, 2}}, {}, 150},
        {4, "Tease out tinder", Craft::Fire, Station::Hands, {{Fibre, 1}}, {{Tinder, 1}}, {}, 90},
        {5, "Shred bark", Craft::Fire, Station::Hands, {{Bark, 1}}, {{Tinder, 2}}, {}, 120},
        {6, "Fire drill", Craft::Fire, Station::Hands, {{Stick, 2}, {Cord, 1}}, {{FireDrill, 1}}, edge, 300},
        {7, "Stone knife", Craft::Tools, Station::Hands, {{Flake, 1}, {Stick, 1}, {Cord, 1}}, {{StoneKnife, 1}}, {}, 240},
        {8, "Stone axe", Craft::Tools, Station::Hands, {{Stone, 1}, {Stick, 1}, {Cord, 3}}, {{StoneAxe, 1}}, edge, 420},
        {9, "Bark vessel", Craft::Tools, Station::Hands, {{Bark, 2}, {Cord, 1}}, {{Vessel, 1}}, edge, 300},
        {10, "Bandage", Craft::Care, Station::Hands, {{Fibre, 2}, {Cord, 1}}, {{Bandage, 1}}, {}, 180},
        {11, "Stone pick", Craft::Tools, Station::Hands, {{Stone, 3}, {Stick, 2}}, {{Pick, 1}}, {}, 480},
        {12, "Split kindling", Craft::Fire, Station::Hands, {{Stick, 1}}, {{Tinder, 1}}, edge, 90},
        {13, "Weave tent cloth", Craft::Materials, Station::Hands, {{Fibre, 6}, {Cord, 2}}, {{Cloth, 1}}, {}, 360},
        {14, "Carve four pegs", Craft::Materials, Station::Hands, {{Stick, 2}}, {{Peg, 4}}, edge, 130},
        {15, "Forge 32 nails", Craft::Materials, Station::Hands, {{Iron, 1}, {Firewood, 1}}, {{Nail, 32}}, {Hammer}, 300},
        {16, "Longbow", Craft::Tools, Station::Hands, {{Stick, 3}, {Cord, 3}}, {{Bow, 1}}, edge, 900},
        {17, "Four arrows", Craft::Tools, Station::Hands, {{Stick, 1}, {Flake, 1}, {Fibre, 1}}, {{Arrow, 4}}, edge, 240},
        {18, "Torch", Craft::Fire, Station::Hands, {{Stick, 1}, {Bark, 2}, {Cord, 2}}, {{Torch, 1}}, {}, 240},
        // A wheel cut from a stick turning on a peg, between two cheeks bound with cord.
        {19, "Pulley block", Craft::Tools, Station::Hands, {{Stick, 2}, {Peg, 1}, {Cord, 2}}, {{Block, 1}}, edge, 420},
        {20, "Boil water", Craft::Food, Station::Fire, {{RawWater, 1}}, {{CleanWater, 1}}, {}, 600},
        {21, "Roast root", Craft::Food, Station::Fire, {{Root, 1}}, {{RoastRoot, 1}}, {}, 900},
        {22, "Roast meat", Craft::Food, Station::Fire, {{Meat, 1}}, {{RoastMeat, 1}}, {}, 1080},
        // Aaron, 16 December: something like bone meal. Charcoal crushed to ash and worked into rotted fibre.
        {23, "Ash fertiliser", Craft::Materials, Station::Hands, {{Coal, 1}, {Fibre, 2}}, {{Fertiliser, 4}}, {}, 300},
        // A dye bath in a vessel: berries, clay, charcoal, bark or green fibre worked into a sheet of cloth. (A fire place
        // holds one portion of food, so the bath is a hand recipe that needs the vessel.)
        {24, "Dye cloth red", Craft::Materials, Station::Hands, {{Cloth, 1}, {Berries, 3}}, {{RedCloth, 1}}, {Vessel}, 600},
        {25, "Dye cloth ochre", Craft::Materials, Station::Hands, {{Cloth, 1}, {Clay, 1}}, {{OchreCloth, 1}}, {Vessel}, 600},
        {26, "Dye cloth charcoal", Craft::Materials, Station::Hands, {{Cloth, 1}, {Coal, 1}}, {{CharcoalCloth, 1}}, {Vessel}, 600},
        {27, "Dye cloth bark-brown", Craft::Materials, Station::Hands, {{Cloth, 1}, {Bark, 3}}, {{BarkCloth, 1}}, {Vessel}, 600},
        {28, "Dye cloth nettle-green", Craft::Materials, Station::Hands, {{Cloth, 1}, {Fibre, 4}}, {{GreenCloth, 1}}, {Vessel}, 600},
        {29, "Medium bucket", Craft::Tools, Station::Hands, {{Bark, 6}, {Cord, 3}, {Stick, 1}}, {{Bucket, 1}}, edge, 480},
        {30, "Large bucket", Craft::Tools, Station::Hands, {{Bark, 10}, {Cord, 5}, {Stick, 2}}, {{LargeBucket, 1}}, edge, 720},
    };
    return all;
}

const Recipe* find_recipe(uint32_t id) {
    for (const Recipe& r : recipes())
        if (r.id == id) return &r;
    return nullptr;
}

bool check_recipes(const std::vector<Recipe>& list, std::string& err) {
    auto bad = [&](const Recipe& r, const char* why) {
        err = std::string(r.name) + ": " + why;
        return false;
    };
    for (size_t i = 0; i < list.size(); ++i) {
        const Recipe& r = list[i];
        for (size_t j = 0; j < i; ++j)
            if (list[j].id == r.id) return bad(r, "recipe number used twice");
        if (!r.id || r.in.empty() || r.out.empty() || r.ticks < 1) return bad(r, "incomplete recipe");
        int64_t in = 0, out = 0;
        for (auto [side, sum] : {std::pair{&r.in, &in}, std::pair{&r.out, &out}})
            for (const Stack& s : *side) {
                const ItemDef* d = find_item(s.item);
                if (!d || s.count < 1) return bad(r, "unknown item or amount");
                *sum += s.count * d->mass_g;
            }
        if (out > in) return bad(r, "gives out more mass than it takes in");
        for (ItemId t : r.tools)
            if (const ItemDef* d = find_item(t); !d) return bad(r, "unknown tool");
        if (r.station == Station::Fire && (r.in.size() != 1 || r.in[0].count != 1 || r.out.size() != 1 || r.out[0].count != 1))
            return bad(r, "a fire place holds one portion");
    }
    return true;
}

std::vector<Stack> recipe_delta(const Recipe& r, int32_t times) {
    std::vector<Stack> d;
    for (const Stack& s : r.in) d.push_back({s.item, -s.count * times});
    for (const Stack& s : r.out) if (s.item!=item::Bucket && s.item!=item::LargeBucket) d.push_back({s.item, s.count * times});
    return d;
}

std::vector<Stack> missing_for(const Recipe& r, const Stock& s, int32_t times) {
    std::vector<Stack> m;
    for (const Stack& i : r.in)
        if (const int64_t short_by = i.count * times - count_of(s, i.item); short_by > 0) m.push_back({i.item, short_by});
    return m;
}

bool has_tool(const Recipe& r, const Stock& s) {
    return r.tools.empty() || std::any_of(r.tools.begin(), r.tools.end(), [&](ItemId t) { return count_of(s, t) > 0; });
}

void Belt::refresh(const Stock& owned) {
    for (ItemId& s : slots_)
        if (s != kEmptyHands && count_of(owned, s) <= 0) s = kEmptyHands;
    for (const auto& [id, n] : owned) {
        if (n <= 0 || count_of(owned_, id) > 0 || std::find(slots_.begin(), slots_.end(), id) != slots_.end()) continue;
        auto free = std::find(slots_.begin(), slots_.end() - 1, (ItemId)kEmptyHands);
        if (free != slots_.end() - 1) *free = id;
    }
    owned_ = owned;
}

const Stack& Slots::at(size_t i) const {
    static const Stack none;
    return i < cells_.size() ? cells_[i] : none;
}

void Slots::sync(const Stock& has) {
    Stock seen;
    for (Stack& c : cells_) {
        if (c.count <= 0 || count_of(has, c.item) <= 0) c = {};
        else seen[c.item] += c.count;
    }
    for (const auto& [id, n] : has) {
        int64_t more = n - count_of(seen, id);
        if (more < 0) {
            auto take = [&](Stack& c) {
                if (c.item != id || more >= 0) return;
                const int64_t k = std::min(c.count, -more);
                more += k;
                if (!(c.count -= k)) c = {};
            };
            if (from_ < cells_.size()) take(cells_[from_]);
            for (size_t i = cells_.size(); i--;) take(cells_[i]);
        } else if (more > 0) {
            Stack* to = to_ < cells_.size() && (cells_[to_].item == id || !cells_[to_].count) ? &cells_[to_] : nullptr;
            for (Stack& c : cells_) if (!to && c.item == id) to = &c;
            for (Stack& c : cells_) if (!to && !c.count) to = &c;
            if (!to) {
                cells_.resize(cells_.size() + columns);
                to = &cells_[cells_.size() - columns];
            }
            *to = {id, to->count + more};
        }
    }
    from_ = to_ = SIZE_MAX;
    while (cells_.size() > columns * rows && std::all_of(cells_.end() - columns, cells_.end(), [](const Stack& c) { return !c.count; }))
        cells_.resize(cells_.size() - columns);
}

bool Slots::move(size_t from, size_t to, int64_t count) {
    if (from >= cells_.size() || to >= cells_.size() || from == to || count <= 0 || cells_[from].count < count) return false;
    Stack &a = cells_[from], &b = cells_[to];
    if (b.count && b.item != a.item) {
        if (count != a.count) return false;
        std::swap(a, b);
        return true;
    }
    b = {a.item, b.count + count};
    if (!(a.count -= count)) a = {};
    return true;
}

void Slots::tidy() {
    Stock all;
    for (const Stack& c : cells_) if (c.count) all[c.item] += c.count;
    std::vector<Stack> v;
    for (auto [id, n] : all) v.push_back({id, n});
    auto tool = [](ItemId id) { const auto* d = find_item(id); return d && d->tool; };
    auto mass = [](const Stack& s) { const auto* d = find_item(s.item); return d ? d->mass_g * s.count : 0; };
    std::stable_sort(v.begin(), v.end(), [&](const Stack& a, const Stack& b) {
        return tool(a.item) != tool(b.item) ? tool(a.item) : tool(a.item) ? a.item < b.item : mass(a) > mass(b);
    });
    std::fill(cells_.begin(), cells_.end(), Stack{});
    std::copy(v.begin(), v.end(), cells_.begin());
}

void Slots::restore(std::vector<Stack> cells) {
    if (cells.size() > 600) return;
    for (Stack& c : cells) if (c.count < 0) c = {};
    cells.resize(std::max(columns * rows, (cells.size() + columns - 1) / columns * columns));
    cells_ = std::move(cells);
}

const char* about(ItemId id) {
    using namespace item;
    static const std::map<ItemId, const char*> lines{
        {Stone, "Rings a fire. Two make a sharp flake"}, {Stick, "Frames, fires, tools and pegs"},
        {Fibre, "Twist into cord, weave into cloth"}, {Berries, "Eat as they are"},
        {Root, "Roast it, plant it, or offer it to a horse"}, {Bark, "Folds into a vessel"},
        {Tinder, "Catches the first spark. Keep it dry"}, {Cord, "Ties frames, tools and tents"},
        {Rope, "Hauls timber, lashes joints, leads a horse"}, {Flake, "An edge for a stone knife or axe"},
        {Firewood, "Burns long and hot"}, {Bandage, "Closes a wound"}, {RoastRoot, "A filling meal"},
        {Meat, "Roast it first. A wolf takes it raw"}, {RoastMeat, "The best meal there is out here"},
        {RawWater, "Boil it before you drink"}, {CleanWater, "Safe to drink"}, {Vessel, "Carries water, and boils it"},
        {FireDrill, "Lights a laid fire"}, {StoneKnife, "Cuts, trims and dresses game"}, {StoneAxe, "Fells small trees"},
        {Cloth, "Covers a tent, or pitch it as a tarp with rope and pegs"}, {Peg, "Holds a tent or tarp down"}, {Nail, "Hold timber together, one blow at a time"},
        {Torch, "Lit at a fire. Fix it to a wall or tree with F"},
        {Block, "Fix it to a beam or tree with F, then run a rope through it to lift a load"},
        {Fertiliser, "Feed a sapling to grow it on, or a picked bush or root to grow it back"},
        {RedCloth, "Covers a tent or makes a tarp, in red"}, {OchreCloth, "Covers a tent or makes a tarp, in ochre"},
        {CharcoalCloth, "Covers a tent or makes a tarp, in charcoal"}, {BarkCloth, "Covers a tent or makes a tarp, in brown"},
        {GreenCloth, "Covers a tent or makes a tarp, in green"},
        {Bucket, "12 litres. E to pick up, hold LMB in water, hold RMB to pour"},
        {LargeBucket, "20 litres. E to pick up, hold LMB in water, hold RMB to pour"},
        {Clay, "Dug from the bank"}, {Salt, "Cut from the rock"}, {Coal, "Burns hotter than wood"},
        {Axe, "Fells, limbs and splits"}, {Saw, "Crosscuts logs, rips beams and boards"}, {Hammer, "Drives nails"},
        {Pick, "Breaks rock and ore"}, {Knife, "Cuts cord, dresses game"}, {Hoe, "Opens a bed for planting"},
        {Rake, "Levels and smooths a bed"}, {Chisel, "Cuts joints, draws nails"}};
    const auto it = lines.find(id);
    return it != lines.end() ? it->second : find_item(id) ? "Broken from the rock" : "";
}

bool Belt::put(int slot, ItemId item) {
    if (slot < 0 || slot >= kWheelSlots - 1 || (item != kEmptyHands && count_of(owned_, item) <= 0)) return false;
    ItemId& to = slots_[(size_t)slot];
    if (item != kEmptyHands)
        if (auto from = std::find(slots_.begin(), slots_.end(), item); from != slots_.end()) std::swap(*from, to);
    to = item;
    return true;
}

}  // namespace forge::play
