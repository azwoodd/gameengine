#pragma once
// Bows and arrows: what they are, how hard one shoots, and how an arrow flies and stops.
//
// Nothing here draws anything, plays a sound or knows about a key on a keyboard. A bow is a row of numbers, so a
// second bow or another kind of arrow is another row. Whatever an arrow can meet answers through ArrowWorld,
// which is the solid world and every living body in it: there is no list of things that can be hit.
//
// Units: metres, seconds, newtons, kilograms. Durations are in 60 Hz ticks. Trial values, for playtesting.
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

#include "forge/gameplay/Items.hpp"
#include "forge/geo/Vec.hpp"

namespace forge::play {

struct BowDef {
    ItemId id = kEmptyHands;
    const char* name = "";
    std::vector<ItemId> arrows;      // what it shoots, the one taken first in front
    // The bow itself
    double draw_n = 215;             // held at full draw, about 48 lb
    double draw_m = .70;             // back of the grip to the string at full draw
    double brace_m = .165;           // the same at rest
    double efficiency = .72;         // of what the limbs store that the arrow leaves with
    double limb_kg = .012;           // string and limb tips that move with the arrow
    double length_m = 1.72;          // nock to nock, strung
    int32_t life = 900;              // full shots before it breaks
    // The archer
    int32_t nock_ticks = 42;         // from the quiver onto the string
    int32_t draw_ticks = 66;         // to full draw, rested
    int32_t settle_ticks = 24;       // at full draw until the aim is as steady as it gets
    int32_t hold_ticks = 260;        // at full draw before the arms begin to shake
    double least = .22;              // of the draw. Let go below this and the arrow stays on the string.
    int32_t draw_cost = 900;         // of energy, in milli-points, for a full draw
    int32_t hold_cost = 700;         // and for each second held there
    double steady_deg = .28, loose_deg = 2.6;  // the cone a shot falls in: settled, and at its worst
    double pace = .58;               // of the walking pace with the string drawn
    // Where hands and string meet it, in the bow's own space: the grip at the origin, up along the limbs, the
    // archer behind it at +Z and the arrow leaving at -Z.
    DVec3 grip{0, 0, 0}, rest{.012, .022, 0};
    const char *hold_clip = "bow-hold", *nock_clip = "bow-nock", *draw_clip = "bow-draw", *aim_clip = "bow-aim", *loose_clip = "bow-loose";
    const char *model = "longbow";
};
struct ArrowDef {
    ItemId id = kEmptyHands;
    const char* name = "";
    double mass_kg = .034, length_m = .76, thick_m = .0085;
    double drag = .0026;             // per metre: v' = -drag v|v|
    double damage = 1.;              // for each unit of momentum, see arrow_damage
    double bite_m = .055;            // how deep it goes into wood at full speed
    double snaps = .34;              // of those that strike stone at full speed, how many break
    const char* model = "arrow";
};
const std::vector<BowDef>& bows();
const std::vector<ArrowDef>& arrows();
const BowDef* find_bow(ItemId id);
const ArrowDef* find_arrow(ItemId id);

// Speed of the arrow as it leaves, for a draw between 0 and 1. `worn` is how much of its life the bow has spent.
double arrow_speed(const BowDef& b, const ArrowDef& a, double draw, double worn = 0);
// How far the string is behind the grip.
double string_back(const BowDef& b, double draw);
// The bent stave, side on: `z` runs towards the archer and `y` up, both from the grip. The string keeps its length,
// so how far the limbs are bent follows from where the string is and nothing has to be animated by hand.
struct BowShape {
    double bend = 0;                 // how far the tip has turned from straight, radians
    double tip_y = 0, tip_z = 0;     // of the upper limb. The lower one is its mirror image.
    double string_half = 0;          // from a tip to the middle of the string, the same at every draw
};
struct LimbPoint { double y = 0, z = 0, turn = 0; };
LimbPoint limb_point(const BowDef& b, double bend, double u);  // u: 0 at the grip, 1 at the tip
BowShape bow_shape(const BowDef& b, double back);
// The cone an arrow let go this moment falls in, degrees.
struct BowState;
double bow_spread(const BowState& s, const BowDef& b, bool tired, double speed_mps);
// Whole points of an animal's health. `vital` is 1 for the chest, more for the head and less for a leg.
int arrow_damage(const ArrowDef& a, double speed, double vital);

// The bow in hand, from tick to tick. It only says what happens: who holds it, pays for it and sees it is for
// the caller. Every phase carries how far it has come, so a figure can be posed from it without clocks of its own.
enum class BowPhase : uint8_t { Idle = 0, Nock, Ready, Draw, Hold, Loose, Lower };
struct BowState {
    BowPhase phase = BowPhase::Idle;
    ItemId bow = kEmptyHands, arrow = kEmptyHands;
    int32_t ticks = 0;               // in this phase
    double draw = 0;                 // 0..1, where the string is
    double strain = 0;               // 0..1, how much the arms shake
    bool nocked() const { return phase == BowPhase::Ready || phase == BowPhase::Draw || phase == BowPhase::Hold || phase == BowPhase::Lower; }
};
struct BowInput {
    bool held = false;               // the bow is in hand and nothing else is going on
    bool pull = false;               // the button that draws is down
    bool ease = false;               // let it down again without shooting
    bool tired = false;              // too little energy left for a full draw
};
struct BowTurn {                     // what this tick did
    bool nock = false, start = false, loose = false, eased = false, empty = false;
    double draw = 0;                 // of the shot
    double spread_deg = 0;
    int32_t cost = 0;                // energy, milli-points
};
// `left` is how many of the arrow it would take next are at hand.
BowTurn step_bow(BowState& s, const BowDef& b, ItemId next, int64_t left, const BowInput& in, double speed_mps);

enum class Struck : uint8_t { Nothing = 0, Wood, Soil, Stone, Flesh, Water, Cloth, Metal };
const char* struck_name(Struck s);
struct ArrowHit {
    Struck what = Struck::Nothing;
    DVec3 at, normal{0, 1, 0};
    double part = 1;                 // along the step, 0..1
    uint64_t body = 0;               // the animal
    int32_t limb = -1;
    double vital = 1;
};
struct ArrowWorld {
    // The first thing on the way from a to b, or nothing.
    std::function<ArrowHit(const DVec3& a, const DVec3& b)> strike;
};

struct Flight {
    uint64_t id = 0;
    ItemId item = kEmptyHands;
    DVec3 p, was;                    // its point, now and a tick ago
    DVec3 v;
    DVec3 from;                      // where it was shot
    int32_t ticks = 0;
    bool done = false;
};
struct Landing {
    uint64_t flight = 0;
    ArrowHit hit;
    DVec3 way;                       // the direction it points in, at rest
    double speed = 0, depth = 0;
    bool broke = false, glanced = false;
};
// One tick of one arrow. True when it came to rest, broke or was lost. `seed` decides the chances, so the same
// shot always ends the same way.
bool fly(Flight& f, const ArrowWorld& w, const DVec3& wind, uint64_t seed, Landing& out);
// Direction with the spread of a shot in it. Uniform over the cone, the same for the same seed.
DVec3 scatter(const DVec3& aim, double spread_deg, uint64_t seed);

}  // namespace forge::play
