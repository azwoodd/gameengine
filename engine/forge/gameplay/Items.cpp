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
        {RawWater, "Untreated water", "250 ml", 250, 0, false, true},  // the vessel takes the room
        {CleanWater, "Clean water", "250 ml", 250, 0, false, true},
        {Vessel, "Bark vessel", "vessel", 240, 1500, true},
        {FireDrill, "Fire drill", "drill", 450, 600, true},
        {StoneKnife, "Stone knife", "knife", 400, 400, true},
        {StoneAxe, "Stone axe", "axe", 1000, 1500, true},
        {Axe, "Wood axe", "axe", 1600, 2500, true},
        {Saw, "Hand saw", "saw", 700, 2500, true},
        {Hammer, "Hammer", "hammer", 900, 1500, true},
        {Pick, "Pickaxe", "pickaxe", 2500, 4000, true},
        {Knife, "Field knife", "knife", 300, 400, true},
        {Hoe, "Hoe", "hoe", 1400, 3500, true},
        {Rake, "Rake", "rake", 1300, 4000, true},
        {Chisel, "Chisel", "chisel", 350, 400, true},
    };
    return all;
}

const ItemDef* find_item(ItemId id) {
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

Load load_of(const Stock& s, const PackRules& r) {
    Load l;
    for (const auto& [id, n] : s) {
        const ItemDef* d = find_item(id);
        if (!d) continue;
        l.mass_g += n * d->mass_g;
        l.bulk_cm3 += n * d->bulk_cm3;
        if (d->liquid) l.water += n;
    }
    l.water_room = count_of(s, item::Vessel) * r.vessel_units;
    return l;
}

Fit fits(const Stock& s, const PackRules& r, const Load& extra) {
    const Load l = load_of(s, r);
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
        {20, "Boil water", Craft::Food, Station::Fire, {{RawWater, 1}}, {{CleanWater, 1}}, {}, 600},
        {21, "Roast root", Craft::Food, Station::Fire, {{Root, 1}}, {{RoastRoot, 1}}, {}, 900},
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
    for (const Stack& s : r.out) d.push_back({s.item, s.count * times});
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

bool Belt::put(int slot, ItemId item) {
    if (slot < 0 || slot >= kWheelSlots - 1 || (item != kEmptyHands && count_of(owned_, item) <= 0)) return false;
    ItemId& to = slots_[(size_t)slot];
    if (item != kEmptyHands)
        if (auto from = std::find(slots_.begin(), slots_.end(), item); from != slots_.end()) std::swap(*from, to);
    to = item;
    return true;
}

}  // namespace forge::play
