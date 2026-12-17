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
#include <cmath>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <vector>

#include "forge/gameplay/Campfire.hpp"
#include "forge/gameplay/Carpentry.hpp"
#include "forge/gameplay/Forage.hpp"
#include "forge/gameplay/Framing.hpp"
#include "forge/gameplay/Joints.hpp"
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
    Found = 42, Supply = 43, Raise = 44, Door = 45, Store = 46, Retrieve = 47, Quarry = 48, PackCamp = 49,
    Tie = 50, Untie = 51, Cancel = 52, Drag = 53,  // never saved
    Position = 54, Secure = 55, Drive = 56, PullNail = 57,
    // Saved without an order:
    Moved = 60, Collapse = 61, Freed = 62, Save = 63,
    Kill = 64, Dress = 65, Scavenge = 66, Graze = 67, Discover = 68, Harvest = 69, Browse = 70, Befriend = 71, TameHorse = 72, Stay = 73, Follow = 74, LostWolf = 75, Hitch = 76,
    Nail = 77, DrawNail = 78,  // one nail of a joint, blow by blow
    Swing = 79, Torn = 80,     // what a joint could not hold: the piece turned about it, or it let go
    Tame = 81,                 // a companion of any kind. Befriend and TameHorse are the first two, before there were more
    Sever = 82,                // a built piece cut or broken across. The halves stay up if they can.
    Hew = 83,                  // only in a Mark: an axe's notch in built timber
    // Saved without an order, as the wildlife is: an arrow leaves the string, comes to rest, and is picked up.
    Loose = 84, Lodge = 85, Gather = 86, Refill = 87, SupplyTimber = 88,
    // Something fixed to a tree, a built piece or a log (a pulley block, a torch), and taken down again. A load
    // tied off on a block, taken back in hand, and a fixture that came down when what held it went.
    Mount = 89, Unmount = 90, Belay = 91, Unbelay = 92, Unfix = 93,
    // A fire on a tree, a built piece, a log, a camp or the ground: set going with a torch or caught from another,
    // put out by rain or with nothing left of it, and burned through, which takes what it was on.
    Ignite = 94, Douse = 95, BurnOut = 96,
    // Ash fertiliser fed to a planted sapling (`count` its index), which grows on three days, or to a picked plant
    // (`picked`), which is full again.
    Fertilise = 97,
    LiftBucket=98, SetBucket=99, DipBucket=100, PourBucket=101,
    // A bucket dragged on a rope by its handle: where it ended up, less what spilled when it tipped.
    DragBucket=102,
    Decant=103, DepositWater=104, RecoverWater=105, Runoff=106,
    DrinkPool=107, FillPool=108, Infiltrate=109,
    DipSource=110, ReturnSource=111, DrinkSource=112, FillSource=113, SourceFlow=114,
    MoistureCycle=115, Excavate=116, DepositEarth=117
};
const char* do_name(Do d);

// Slung: hangs in the air on a rope tied off at a pulley block, with whatever is lashed to it.
enum class Where : uint8_t { Ground = 1, Hung = 2, Shoulder = 3, Pack = 4, Slung = 5 };
struct Log {  // any loose piece of timber: a whole stem, a sawn log, a beam, a board
    uint32_t id = 0;
    Timber timber;
    Where where = Where::Ground;
    Spot a, b;                 // ends of the axis, butt first. Ground, Hung and Slung only.
    int64_t branches_cm3 = 0;  // still on it. 0 once limbed.
    int32_t crown_mm = 0;      // crown radius, for catching on trees
    uint64_t holder = 0;       // Hung: the tree it hangs in. Slung: the fixture whose rope holds the load.
    int32_t held_mm = 0;       // Hung: distance from the butt to the holder. Slung: 0, the rope's knot is on the fixture.
    bool operator==(const Log&) const = default;
};
// A cut that was begun. It stays on the piece until the piece is cut up, so it can be left and finished
// later, with another tool if need be.
struct Mark {
    uint32_t log = 0;
    Do cut = Do::None;         // Limb, Saw, Halve, Split or Mill. Sever (saw) and Hew (axe) are cuts across built timber.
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
// An arrow where it came to rest: in a tree, a wall, the ground, or lying on a rock.
struct Shaft {
    uint32_t id = 0;
    ItemId item = kEmptyHands;
    Spot at;                        // of its point
    int32_t dx = 0, dy = 0, dz = 0; // the way it points, thousandths
    int32_t lost = 0;               // 1: it broke, or nobody will find it. Then it has no id and no place.
    bool operator==(const Shaft&) const = default;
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

// Saved as a byte: append only (Bench: Aaron's saw bench, 15 December; Tarp: a sheet of cloth pitched as a lean-to with rope
// and pegs, 16 December).
enum class CampKind : uint8_t { None, Tent, Cabin, Chest, Bench, Tarp };
struct SitePlan {
    uint32_t id = 0;
    CampKind kind = CampKind::None;
    Spot at;
    int32_t turn = 0;  // 15 degree increments
    bool operator==(const SitePlan&) const = default;
};
struct CampStructure {
    SitePlan plan;
    int stage = 0;
    int64_t wood_cm3 = 0;
    bool open = false;
    Stock stock;
    ItemId cloth = kEmptyHands;  // a tent's cover or a tarp: which cloth, so its colour, and what packing up gives back
    bool complete() const { return stage == (plan.kind == CampKind::Chest || plan.kind == CampKind::Bench || plan.kind == CampKind::Tarp ? 1 : 3); }
    int64_t need_wood() const;
    std::vector<Stack> bill() const;
};
constexpr int kNailBox = 32;
constexpr int kSheaf = 12;  // arrows lent with the bow
// How many of a thing the rack hands out, 0 for what it does not have.
int lent(const FieldRules& r, ItemId item);
constexpr int kMaxCamps = 64;         // built by the player
constexpr int kMaxSettled = 768;      // tents and chests of settlements come out of their own allowance
constexpr double kTravel = 20000.;  // metres from the landing that records may name
constexpr int kMaxQuarries = 2048;
constexpr int kChestGrams = 120000;
uint64_t rock_key(Spot at);
ItemId mineral(Spot at);
bool in_camp(const SitePlan& site, DVec3 p, double margin = 0.);
// Out of the cabin wall nearest `p`, towards the side of it `p` is on: outdoors, or into the room.
DVec3 wall_normal(const SitePlan& site, DVec3 p);
// Whether a torch fixed at `p` on a cabin wall would cross a window, its shutters or the doorway.
bool by_opening(const SitePlan& site, DVec3 p);
// Aaron's saw bench is fed like a sash mill: a log in line with the bed, one end resting on its in-feed half (local +Z,
// away from the saw frame). The finished bench it lies on, or null; `end` is then the end on the bed, 0 for a.
struct FieldState;
const CampStructure* feeding_bench(const FieldState& state, const Log& log, int* end = nullptr);
// Where pieces sawn there come out: the ground just past the saw frame end of the bench, and the way out.
void bench_outfeed(const SitePlan& site, DVec3& from, DVec3& way);
bool sheltered_by(const CampStructure& camp, DVec3 p);

enum class AnimalKind : uint8_t {  // saved: never renumber. What each one is: Species.cpp
    Deer = 0, Fox = 1, Wolf = 2, Horse = 3, Bear = 4,
    Roe, Axis, Sika, Whitetail, Mule, Moose, Boar, GrayWolf, WhiteWolf, EuroWolf, RedWolf, GrayFox, KitFox, EarFox, Maned, Bobcat,
    BlackBear, Grizzly, Badger, HoneyBadger, Raccoon, Skunk, Otter, Hedgehog, Porcupine, Hare, MountainHare, Snowshoe, Cottontail
};
struct Carcass {
    AnimalKind kind = AnimalKind::Deer;
    Spot at;
    int64_t tick = 0;
    bool taken = false;
};
struct NailPair {
    int32_t hits=0;
    int32_t at[2]={0,0}; // millimetres from the butt, fixed on the first tap
    int used() const { return (hits+2)/3; }
};
// What a horse's lead is tied to. The knot follows that one tree, member or log across visits, and slips
// when it is gone. Horses left waiting by older records have none.
// Camp: the wall of a built cabin (id the camp, `at` a point just off the wall face; Aaron, 16 December).
enum class HitchOn : uint8_t { None = 0, Tree = 1, Member = 2, Log = 3, Camp = 4 };
struct HitchKnot {
    HitchOn on = HitchOn::None;
    uint64_t id = 0;           // trunk key, member or log
    int32_t along_mm = 0;      // above the foot of a tree, from the butt of a piece
    Spot at;                   // where it was tied
    bool operator==(const HitchKnot&) const = default;
};
constexpr double kLeadLength = 3.6;  // knot to halter
// Something fixed by hand to a tree, a built piece or a log lying on the ground. It stays at that spot on that
// one thing, follows it when it moves, and comes down when it goes.
struct Fixture {
    uint32_t id = 0;
    ItemId item = kEmptyHands;  // what was fixed: see mountable()
    HitchKnot on;               // what holds it, and where
    uint32_t line = 0;          // a block: the piece the rope is tied to while it is tied off here, else 0
    int32_t knot_mm = 0;        // where on that piece, from the butt
    int32_t line_mm = 0;        // rope from the block to the knot
    bool lit = false;           // a torch fixed up alight burns on there
    bool operator==(const Fixture&) const = default;
};
bool mountable(ItemId item);
constexpr size_t kMaxFixtures = 1024;
// A fire burning on one thing. It grows, spreads to what is near and dry, and burns that thing away: a log or a
// built piece goes, a camp burns down, a tree stands on charred. `life` is the ticks it burns for, set by how much
// there is of it; the heat at any moment follows from that and the tick it caught (Field::blaze_heat).
enum class BurnOn : uint8_t { Ground = 0, Tree = 1, Member = 2, Log = 3, Camp = 4 };
inline constexpr int douse_units(BurnOn on) {
    return on==BurnOn::Ground?4:on==BurnOn::Tree || on==BurnOn::Camp?16:8;
}
struct Blaze {
    uint32_t id = 0;
    BurnOn on = BurnOn::Ground;
    uint64_t what = 0;   // trunk key, member, log or camp; 0 on the ground
    Spot at;             // a tree's foot, a camp's centre, the patch of ground, where a piece was set alight
    int64_t lit = 0;     // the tick it caught
    int32_t life = 0;    // ticks
    bool operator==(const Blaze&) const = default;
};
constexpr size_t kMaxBlazes = 96;
struct FieldState;
bool burnable(const FieldState& s, const Blaze& b);  // it could catch now
inline constexpr double kHoistLimitKg = 30000.;  // provisional: one block, with everything lashed to the load
struct FieldState;
// A tree, a built piece, or a log lying on the ground, at a place on it that exists.
bool fixture_host(const FieldState& s, const HitchKnot& on);
struct WaterBucket {
    uint32_t id=0;
    Spot at{};
    int32_t units=0;
    uint8_t held=0;
    bool operator==(const WaterBucket&) const = default;
};
// Quarter-metre ground cells, millilitres. Only changed cells enter the journal.
using WaterCell=std::pair<int32_t,int32_t>;
using SurfaceWater=std::map<WaterCell,int32_t>;
struct WaterDelta {
    int32_t x=0,z=0,ml=0;
    bool operator==(const WaterDelta&) const = default;
};
// A zero balance is persistent. Keep the original surveyed stock for replay
// even if the terrain changes or the survey is unavailable on the next visit.
constexpr int kMaxSourceMl=62500*12000; // deepest supported column, 12 km
struct WaterStock {
    int32_t initial=0, ml=0;
    bool operator==(const WaterStock&) const = default;
};
struct WaterTransfer {
    int32_t x=0,z=0,before=0,after=0;
    bool operator==(const WaterTransfer&) const = default;
};
struct Moisture {
    int32_t soil=0,vapour=0,cloud=0; // millilitres of water equivalent
    bool operator==(const Moisture&) const = default;
};
struct MoistureDelta {
    int32_t x=0,z=0,soil=0,vapour=0,cloud=0;
    int64_t from_surface() const { return int64_t(soil)+vapour+cloud; }
    bool operator==(const MoistureDelta&) const = default;
};
// One 80 mm vertex stroke on the 250 mm triangular lattice integrates to 5 litres.
// Removed original layers and redeposited layers are separate so mixed fills replay exactly.
struct EarthColumn {
    int cut=0;
    std::vector<int> fill;
    int steps() const { return int(fill.size())-cut; }
};
using EarthMap=std::map<WaterCell,EarthColumn>;
inline int earth_steps(const EarthMap& m,int x,int z) {
    auto i=m.find({x,z});
    return i==m.end()?0:i->second.steps();
}
inline double earth_height(const EarthMap& m,double x,double z) {
    if (m.empty()) return 0;
    int i=int(std::floor(x*4)),j=int(std::floor(z*4));
    double u=x*4-i,v=z*4-j;
    return .08*((1-std::max(u,v))*earth_steps(m,i,j)+std::min(u,v)*earth_steps(m,i+1,j+1)
        +std::abs(u-v)*earth_steps(m,i+(u>v),j+(v>u)));
}
inline const char* spoil_name(int m) {
    return m==1?"topsoil":m==2?"stone":m==3?"sand":m==4?"subsoil":"empty";
}
inline Load spoil_load(int m) { return {m==1?7000:m==2?13000:m==3?8000:9000,5000}; }
struct Change {
    int32_t earth_x=0,earth_z=0;
    std::vector<MoistureDelta> moisture;
    std::vector<WaterTransfer> source_water;
    uint32_t receiver=0;
    std::vector<WaterDelta> water;
    WaterBucket bucket{};
    HitchKnot knot;                 // only Do::Hitch
    Fixture fixture;                // only Do::Mount to Do::Unfix: the fixture as it is afterwards
    Blaze blaze;                    // only Do::Ignite to Do::BurnOut: the fire as it was lit
    Spike spike;                   // only Do::Nail: that nail as it is after the blow, `count` its place in the joint
    Spot swung[2];                  // only Do::Swing: where the ends came to rest, with `twist`
    int32_t nail_mm=0;
    Do what = Do::None;
    int32_t twist=0, temporary=0; // Position: degrees and unsecured flag. Nail: the piece still needs its brace.
    uint64_t request = 0;  // 0 for changes nobody ordered
    int64_t tick = 0;
    ItemId item = kEmptyHands;  // Use, FeedFire, Collect
    uint32_t recipe = 0;        // Craft, Cook, TakeFood
    int32_t count = 0;          // Craft: how many times. FeedFire: units. Sever: mm of it that became dust and chips.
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
    SitePlan site;  // Found and subsequent work. Quarry uses only the position.
    uint64_t resource = 0;  // stable animal or crop key
    AnimalKind species = AnimalKind::Deer;
    Spot fallen;
    std::vector<SitePlan> settlement;  // one discovery, including its chest
    Shaft shaft;                // Loose: what left the string, `item` the bow and `count` how far it was drawn. Lodge: where it is.
    bool operator==(const Change&) const = default;
};

constexpr int32_t kFullWarmth = 1'000'000;
struct FieldState {
    EarthMap earth;
    int spoil=0; // 0 empty, 1 topsoil, 2 stone, 3 sand, 4 subsoil
    uint64_t earth_revision=0;
    SurfaceWater surface_water;
    std::map<WaterCell,WaterStock> sources;
    uint64_t source_revision=0; // derived dirty flag, excluded from the durable hash
    std::map<WaterCell,Moisture> moisture;
    int64_t absorbed_ml=0; // net held off the surface, including legacy unlocated absorption
    std::map<uint32_t,WaterBucket> buckets;
    std::set<uint32_t> large_buckets;  // made by recipe 30; the rest are medium
    int bucket_units(uint32_t id) const { return large_buckets.contains(id) ? kLargeBucketUnits : kBucketUnits; }
    std::map<uint64_t,NailPair> nails;
    Spikes spikes;                  // nails placed one by one. A joint in here holds by what they hold.
    int released_nails(const std::vector<uint32_t>& gone) const;
    std::map<uint32_t,int32_t> twists;
    Fastenings fastened; // derived from Position/Secure on replay, never a new record
    std::map<uint32_t,int64_t> unsecured; // tick when the temporary support expires
    std::map<uint64_t, Carcass> dead;
    std::set<uint64_t> companions, horses;
    std::map<uint64_t,AnimalKind> breeds;  // of companions that are neither the first wolf nor a horse
    AnimalKind companion(uint64_t key) const;
    std::map<uint64_t,Spot> waiting;
    std::map<uint64_t,HitchKnot> hitched; // the waiting horses on a named anchor
    std::map<uint32_t,Fixture> fixtures;   // blocks and torches fixed in place
    std::map<uint32_t,Blaze> blazes;       // what is on fire
    std::set<uint64_t> charred;            // trees that have burned, still standing
    std::map<uint64_t, Spot> crops;
    std::map<uint32_t, CampStructure> camps;
    std::map<uint64_t, Spot> quarried;
    Stock pack;
    Stock granted;  // unspent testing supplies, derived only from journal entries
    std::vector<Sapling> planted;   // append-only, index is part of the tree identity
    std::map<uint64_t, Picked> picked;  // by node key
    std::map<uint32_t, Fire> fires;
    std::map<uint32_t, Log> logs;
    std::map<uint32_t, Pile> piles;
    std::map<uint32_t, Member> members;
    std::map<uint32_t, Shaft> shafts;
    std::map<ItemId, int64_t> aloft;    // shot and not yet come to rest
    std::map<ItemId, int64_t> wear;     // of the bow in use, thousandths of a full shot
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
const std::vector<Cut>& testing_timber();
std::vector<Stack> refill_delta(const Stock& pack, const PackRules& rules);
// The second admin catalogue (16 December), a Refill change with `count` 2: what came after the frozen tag 87 preset.
std::vector<Stack> restock_delta(const Stock& pack);
uint64_t state_hash(const FieldState& s);

// The generator's answer for one place, from its record alone.
using NodeLookup = std::function<bool(uint64_t tile, NodeKind kind, uint32_t index, Node& out)>;

std::string camp_delta(const FieldState& state, const Change& c, std::vector<Stack>& delta);
bool valid_settlement(const FieldState& s, const std::vector<SitePlan>& plans);
void settle(FieldState& s, const std::vector<SitePlan>& plans);
inline bool generated_site(uint32_t id) { return (id & 0x80000000u)!=0; }
size_t built_camps(const FieldState& s);  // the player's own
bool check_change(const FieldRules& r, const NodeLookup& nodes, const FieldState& s, const Change& c, std::string& err);
void enact(const NodeLookup& nodes, FieldState& s, const Change& c);  // after check_change only

constexpr uint8_t kChangeFormat = 1;
// Positions leave as ECEF doubles and come back as the same whole millimetres, or the record is refused.
std::vector<uint8_t> encode_change(const Change& c, const LocalFrame& landing);
bool decode_change(const uint8_t* data, size_t size, const LocalFrame& landing, Change& out);

}  // namespace forge::play
