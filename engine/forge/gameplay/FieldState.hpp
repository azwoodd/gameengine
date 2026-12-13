#pragma once
// Everything the field systems own, and the single way it changes.
//
// A Change is one finished action: picking a stone, sawing a log, placing a beam. check_change() holds it
// against the state before it. Items, wood and places must balance and every new piece must come from
// something. A change is refused whole or enacted whole, and live play and replay use the same check, so a
// saved history cannot say anything the game could not have done. Physics is never replayed: a change
// holds where a log came to rest, not how.
//
// Volumes are cm^3, amounts are whole units. Positions are whole millimetres in the landing frame and are
// written to a store as ECEF (contract A3), so no render tile, stream state or region frame is saved.
#include <map>
#include <optional>
#include <set>
#include <string>
#include <vector>

#include "forge/gameplay/Campfire.hpp"
#include "forge/gameplay/Carpentry.hpp"
#include "forge/gameplay/Forage.hpp"
#include "forge/gameplay/Framing.hpp"
#include "forge/gameplay/Groundwork.hpp"
#include "forge/gameplay/Handwork.hpp"
#include "forge/gameplay/Haul.hpp"
#include "forge/gameplay/Survival.hpp"
#include "forge/gameplay/TreeFall.hpp"

namespace forge::play {

enum class Do : uint8_t {  // what a player can order. The numbers are saved: never reuse one.
    None = 0,
    Pick = 1, Drink = 2, Fill = 3, Use = 4, Craft = 5, Drop = 6, Take = 7, Collect = 8, ReturnTool = 9,
    BuildFire = 10, FeedFire = 11, Light = 12, Cook = 13, TakeFood = 14, Dismantle = 15,
    Adopt = 20, Limb = 21, Saw = 22, Split = 23, Mill = 24, PackLog = 25, Shoulder = 26, PutDown = 27, Pull = 28, Halve = 29,
    Place = 30, Remove = 31, Plant = 32,
    Strike = 33,  // one stroke of a cut that is not through yet. Ordered as the cut itself.
    Lash = 34, Unlash = 35,  // one rope between two loose pieces
    Till = 36, Weed = 37, Tread = 38,  // one stroke on the ground
    Flush = 39,  // a stump cut level with the ground
    Rest = 40, ComeRound = 41,
    Tie = 50, Untie = 51, Cancel = 52, Drag = 53,  // never saved
    // Saved without an order:
    Moved = 60, Collapse = 61, Freed = 62, Save = 63
};
const char* do_name(Do d);

enum class Where : uint8_t { Ground = 1, Hung = 2, Shoulder = 3, Pack = 4 };
struct Log {  // any loose piece of timber: a whole stem, a sawn log, a beam, a board
    uint32_t id = 0;
    Timber timber;
    Where where = Where::Ground;
    Spot a, b;                 // ends of the axis, butt first. Ground and Hung only.
    int64_t branches_cm3 = 0;  // still on it. 0 once limbed.
    int32_t crown_mm = 0;      // crown radius, for catching on trees
    uint64_t holder = 0;       // Hung: the tree it hangs in
    int32_t held_mm = 0;       // Hung: distance from the butt to the holder
    bool operator==(const Log&) const = default;
};
// A cut that was begun. It stays on the piece until the piece is cut up, so it can be left and finished
// later, with another tool if need be.
struct Mark {
    uint32_t log = 0;
    Do cut = Do::None;         // Limb, Saw, Halve, Split or Mill
    int32_t at = 0;            // Saw: mm from the butt. Halve: how the split is turned, degrees. Mill: the width asked for.
    int32_t done = 0;          // thousandths, below 1000
    bool operator==(const Mark&) const = default;
};
// One rope between two loose pieces. It holds the same spot on both, however they lie. The pieces stay
// separate: each keeps its own identity, mass and cuts.
struct Lashing {
    uint32_t id = 0;
    uint32_t a = 0, b = 0;          // the pieces
    int32_t at_a = 0, at_b = 0;     // mm from their butts
    int32_t length_mm = 0;          // between their axes with the rope taut
    int32_t cord = 0;               // in it, given back when it is undone
    bool operator==(const Lashing&) const = default;
};
struct Pile {  // loose items on the ground
    uint32_t id = 0;
    Spot at;
    Stock stock;
    bool operator==(const Pile&) const = default;
};

struct ColdRules {  // trial values, and the owner may not want this at all: see `on`
    bool on = true;
    int32_t comfort = 80;         // felt temperature, tenths of a degree C, at which warmth holds
    int32_t fall_pct = 28;        // warmth units (of a million) per tick and tenth below that, times 100
    int32_t rise_pct = 90;        // the same above it
    int32_t walk = 30, work = 60; // tenths of a degree gained by moving
    int32_t rain = 40;            // tenths lost in full rain without a roof
    int32_t shelter = 20;         // tenths gained under a roof
    int32_t harm_per_hour = 4000; // milli-points of health at no warmth
    int32_t wake_at = 250'000;    // sleep ends below this
};

struct FieldRules {
    ForageRules forage;
    FireRules fire;
    PackRules pack;
    SawRules saw;
    FrameRules frame;
    HaulRules haul;
    HandlingRules hand;
    StrokeRules stroke;
    GroundRules ground;
    FallRules fall;
    ColdRules cold;
    bool loan_rope = false;
    int32_t loan_cord = 0;           // lent once with the tools, for lashings. It is used up.
    bool freight = false;  // Expedition: only short quarters fit, every structural piece must be liftable
    int32_t plank_mm = 22, plank_width_mm = 140;
    int32_t bundle_limit = 8;
    int32_t knot_ticks = 60, lash_ticks = 15;
    double bundle_radius_m = 1.6;
    double haul_brace = 8.;           // game leverage during a slow, braced pull
    double haul_pace_kg = 210.;       // above this load, shorten the stride further
    double braced_pace = .48;
    double reach_m = 2.4;             // from the chest
    double pile_m = 1.2;              // dropped things join a pile this close
    int32_t wood_g_per_l = 800;       // all loose timber
    int32_t stick_cm3 = 320, sticks_per_stem = 24;  // from the branches; the rest is brash
    int32_t billet_cm3 = 2500;        // one unit of firewood, so 2 kg
    int32_t saw_kerf_mm = 4, axe_kerf_mm = 60;
    int32_t min_cut_mm = 200;         // shortest piece that may be cut off
    int32_t mark_mm = 30;             // a cut this close to a begun one carries on with it
    double stack_width_m = .6;        // boards are laid side by side up to this, then on top of each other
    int32_t stack_layers = 16;
    double stack_high_m = 1.5;       // how high a pile can be built by hand
    double lash_span_m = 2.5;         // between the two points
    double lash_draw_m = .6;          // a gap up to this is drawn together, a wider one is left as a tether
    double lash_play_m = .05;         // what a hand-tied lashing gives
    int32_t lash_apart_mm = 150;      // between two lashings of the same pair
    int32_t lash_pair = 4, lash_pieces = 8;  // lashings of one pair, pieces in one load
    double stack_away_m = 2.4;        // how far from the log a place for them is looked for
    int32_t max_fires = 16, max_logs = 512, max_piles = 256;
    int32_t pull_mm = 750;            // a hanging butt moves this far per pull
    double pull_brace = 2.2;          // a short pull braced with a turn round a trunk, against a steady drag
    int32_t autosave_ticks = 3600;
    int32_t rest_hours_max = 12;
    std::vector<Consumable> food = default_food();
    static std::vector<Consumable> default_food();
};
int64_t timber_g(const Timber& t, const FieldRules& r);
int64_t log_g(const Log& l, const FieldRules& r);  // with its branches

struct Sapling {
    Spot at;
    int64_t planted = 0;
    static constexpr int64_t mature = 10 * 24 * kGameHour;
    double growth(int64_t tick) const { return std::clamp(double(tick-planted)/mature,0.,1.); }
};
constexpr size_t kMaxSaplings = 64;
constexpr size_t kMaxMarks = 8;  // on one piece
constexpr size_t kMaxLashings = 256;
constexpr double kTreeSpacing = 3.;

struct Change {
    Do what = Do::None;
    uint64_t request = 0;  // 0 for changes nobody ordered
    int64_t tick = 0;
    ItemId item = kEmptyHands;  // Use, FeedFire, Collect
    uint32_t recipe = 0;        // Craft, Cook, TakeFood
    int32_t count = 0;          // Craft: how many times. FeedFire: units.
    std::vector<Stack> pack;    // signed
    std::vector<Picked> picked;
    Spot plant_at;             // only Do::Plant carries the new root position
    Mark mark;                 // only Do::Strike: the cut as it is after the stroke
    Lashing lashing;           // only Do::Lash and Do::Unlash
    Spot ground_at;            // only Do::Till, Weed and Tread: the cell in the middle
    std::vector<GroundMark> ground;  // and the cells around it as they are now
    uint64_t stump = 0;        // only Do::Flush: the tree it was
    std::vector<Fire> fires;    // all of them, as they burn at this tick
    std::vector<uint32_t> fires_gone;
    std::vector<Log> logs;      // new or altered
    std::vector<uint32_t> logs_gone;
    std::vector<Pile> piles;    // new or altered. An empty one is gone.
    std::vector<Member> members;
    std::vector<uint32_t> members_gone;
    int64_t wood_in = 0, wood_waste = 0;
    Survival::State body;       // meters and clock at this tick
    int32_t warmth = 0;
    bool operator==(const Change&) const = default;
};

constexpr int32_t kFullWarmth = 1'000'000;
struct FieldState {
    Stock pack;
    std::vector<Sapling> planted;   // append-only, index is part of the tree identity
    std::map<uint64_t, Picked> picked;  // by node key
    std::map<uint32_t, Fire> fires;
    std::map<uint32_t, Log> logs;
    std::map<uint32_t, Pile> piles;
    std::map<uint32_t, Member> members;
    std::vector<Mark> marks;            // begun cuts, oldest first
    std::map<uint32_t, Lashing> lashings;
    WorkedGround ground;
    std::set<uint64_t> flushed;         // trees whose stumps are gone
    std::set<uint64_t> trees;           // stems taken over from the forest, once each
    std::set<ItemId> issued;            // tools taken from the rack, once each
    int64_t wood_in = 0, wood_waste = 0, wood_split = 0;  // in == lying and built + waste + split
    Survival::State body;
    int32_t warmth = kFullWarmth;
    uint32_t next_id = 1;
    uint64_t last_request = 0;
    int64_t tick = 0;
    int64_t changes = 0;
};
const Mark* mark_on(const FieldState& s, uint32_t log, Do cut, int32_t at, int32_t near_by = 0);  // null: not begun
// Every piece roped together with this one, itself first.
std::vector<uint32_t> lashed_load(const FieldState& s, uint32_t id);
int64_t standing_wood(const FieldState& s);  // timber and branches in logs and members
Load timber_load(const FieldState& s, const FieldRules& r);  // timber in the pack
uint64_t state_hash(const FieldState& s);

// The generator's answer for one place, from its record alone.
using NodeLookup = std::function<bool(uint64_t tile, NodeKind kind, uint32_t index, Node& out)>;

bool check_change(const FieldRules& r, const NodeLookup& nodes, const FieldState& s, const Change& c, std::string& err);
void enact(const NodeLookup& nodes, FieldState& s, const Change& c);  // after check_change only

constexpr uint8_t kChangeFormat = 1;
// Positions leave as ECEF doubles and come back as the same whole millimetres, or the record is refused.
std::vector<uint8_t> encode_change(const Change& c, const LocalFrame& landing);
bool decode_change(const uint8_t* data, size_t size, const LocalFrame& landing, Change& out);

}  // namespace forge::play
