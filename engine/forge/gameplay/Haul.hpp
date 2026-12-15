#pragma once
// Moving whole logs: dragging by rope, rolling, sliding, coming to rest and getting caught on trees.
//
// A log is a rigid tapering rod between its two ends, solved with position corrections at 60 Hz. It slides
// along its length with one friction and rolls sideways with a much lower one, so a limbed log lying across
// a slope rolls until something stops it. Only a log that is being moved is simulated. When it comes to
// rest its pose is recorded once; a replay reads the pose and never runs the physics.
//
// Pieces lashed to each other are solved together, each with its own mass, contacts and friction. A lashing
// holds one point of each within its length and never pushes.
//
// The rope has a fixed length and bends around whatever is solid (RopeLine.hpp). It pulls with no more than the hauler's
// strength. `pace` tells the caller how much of the walking speed is left under that load.
#include <vector>

#include "forge/gameplay/FieldWorld.hpp"
#include "forge/gameplay/RopeLine.hpp"

namespace forge::play {

struct HaulRules {
    double gravity = 9.81;
    double slide = 0.42, roll = 0.16;       // friction of a limbed log along and across its length
    double crown_slide = 1.6;               // multiplies both while the branches are on
    double wet_ground = 1.25;               // multiplies sliding friction in the rain
    double strength_n = 850;                // the most a rested person pulls
    double tired_share = 0.5;               // of the strength left at zero energy
    double rope_stretch_m = 0.35;           // stretch at full strength
    double trunk_friction = 0.25;           // of a rope bent around bark
    double rest_speed = 0.06, rest_s = 0.5; // slower than this for this long is at rest
    double max_speed = 9;
};

struct LogBody {
    DVec3 a, b;             // ends of the axis: butt and tip, metres
    DVec3 va, vb;           // their velocities
    double ra = 0, rb = 0;  // radii at the ends
    double mass_kg = 0;
    bool limbed = true;
    double still_s = 0;
    double half_width = 0;  // flat timber; zero uses the local taper radius
    double length() const { return forge::length(b - a); }
    double radius(double u) const { return ra + (rb - ra) * u; }
};

struct Rope {
    bool tied = false;
    double length = 10;       // rest length in use: the hauler may hold it shorter than the whole coil
    double at = 0;            // where on the log, 0 butt to 1 tip
    bool hand = false;        // no rope: this point is held up in the hands, at `hand` itself
    double lift_n = 0;        // and the weight they can take
    RopeLine line;            // from the hand to the log
    double tension_n = 0, slack_m = 0;
    double over_m = 0;        // drawn out past all its stretch: the hauler has to give this much back
};
// Points to draw, from the hand to the log. Hang `slack_m` between them.
std::vector<DVec3> rope_path(const Rope& r, const DVec3& hand, const LogBody& log);

struct HaulTick {
    double pace = 1;          // 0..1 of the hauler's speed away from the log. 0: it will not move.
    bool caught = false;      // a trunk or rock is holding the log back
    uint64_t caught_on = 0;   // trunk key, 0 for a rock
    bool at_rest = false;
};
struct Knot {                 // a rope between two pieces of one load
    size_t a = 0, b = 0;      // which
    double ua = 0, ub = 0;    // where on them, 0 butt to 1 tip
    double length = 0;        // between the points when it is taut
    double slack_m = 0, tension_n = 0;  // after the tick
};
struct HaulPart {
    LogBody* body = nullptr;
    double roll = 0;                 // friction across its length
    std::vector<LogBody> neighbours; // pieces outside the load: they hold still
};
// One 60 Hz tick of a whole load. The hauling rope, if any, is on part `tied`.
HaulTick haul_load(const FieldWorld& w, const HaulRules& r, std::vector<HaulPart>& parts, std::vector<Knot>& knots, Rope& rope, size_t tied,
                   const DVec3& hand, double energy, bool wet);
// One 60 Hz tick. `energy` 0..1. Without a rope (`rope.tied` false) the log moves on its own.
HaulTick haul(const FieldWorld& w, const HaulRules& r, LogBody& log, Rope& rope, const DVec3& hand, double energy, bool wet,
              const std::vector<LogBody>& neighbours = {});

// Positive when a piece put down from above needs raising to clear another piece.
double timber_lift(const LogBody& piece, const LogBody& support);

// Newtons needed to keep a log moving along the ground in a direction, for "too heavy" messages.
double drag_force(const FieldWorld& w, const HaulRules& r, const LogBody& log, const DVec3& direction, bool wet);
double strength(const HaulRules& r, double energy);

}  // namespace forge::play
