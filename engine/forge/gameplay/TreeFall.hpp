#pragma once
// How a cut tree comes down among its neighbours. It may reach the ground, glance off a trunk and turn, push
// a thin tree aside, or lodge in a stout one and hang there until it is freed. Pure and deterministic: the
// result is recorded once and replayed, never solved again.
//
// The stem is a tapering rod hinged at the cut. A neighbour is a tapering post that bends like a cantilever
// and breaks nothing: a tree too thin to hold the load lets the stem through and costs it some speed.
//
// Camp v1 has no state for a lodged tree. Leave its record Falling while it hangs, and send Settle only when
// it reaches the ground. An old reader then simply replays the fall.
#include <functional>

#include "forge/gameplay/FieldWorld.hpp"

namespace forge::play {

struct Stem {  // from the cut upwards
    double length = 0, butt_radius = 0;
    double crown_radius = 0, crown_from = 0;  // where the crown starts, metres from the cut
    double mass_kg = 0;
    double tip_radius = 0;
    double radius_at(double q) const { return std::max(std::min(.02, butt_radius), butt_radius + (tip_radius - butt_radius) * q / length); }
};

struct FallRules {
    double gravity = 9.81;
    double start_tilt = 0.05;        // radians: the cut tips it this far
    double crown_drag = 0.35;        // 1/s at full crown
    double crown_grip = 0.08;        // share of the crown radii that catches on a neighbour
    double hold_slip = 0.70;         // steeper side contact than this slides off (tangent)
    double twig_m = 0.03;            // wood thinner than this radius neither catches nor holds
    double bend_strength = 50e6, bend_stiffness = 10e9;  // green wood, Pa
    double impact_share = 0.35;      // of the swing's energy, the rest goes into twigs
    double push_loss = 0.25;         // of the energy, when a thin tree lets it through
    double free_below_m = 1.5;       // a stem held lower than this drops to the ground
    double drag_friction = 0.55;     // butt on the forest floor
};

enum class FallEnd : uint8_t { Ground = 0, Lodged = 1 };
struct FallPose {
    double seconds = 0;
    DVec3 butt, axis;  // axis: unit vector from butt to tip
};
struct Fall {
    FallEnd end = FallEnd::Ground;
    uint64_t holder = 0;      // the tree it hangs in
    double held_at = 0;       // metres along the stem from the butt
    FallPose rest;            // Ground: lying on the terrain. Lodged: hanging.
    double speed = 0;         // rad/s at the end, for sound and shake
    std::vector<uint64_t> brushed;    // trees it glanced off or pushed past, in order
    std::vector<FallPose> track;      // every 1/30 s from the start of the fall, for the animation
};

// Laying a stem on the terrain: it rests on the highest points under it and never inside the ground.
FallPose lay_down(const FieldWorld& w, const Stem& s, const DVec3& butt, const DVec3& direction);

// A straight piece on uneven support. `need` is the height its axis must have at even steps along it, and
// `balance` its centre of mass, 0 butt to 1 tip. It touches on either side of that and is inside nothing.
struct RestLine { double butt = 0, rise = 0; };  // height of the butt, and how much higher the tip is
RestLine rest_line(const std::vector<double>& need, double balance);

// A felled stem slides off its stump and comes to rest ahead of it. `need(d, p)`: the height of its axis over
// what lies at p, d metres from the butt. `pivot` is the middle of the cut.
FallPose come_to_rest(const Stem& s, const DVec3& pivot, double stump_radius, const DVec3& direction,
                      const std::function<double(double, const DVec3&)>& need);

// `direction` is horizontal, away from the cut. Trees in `ignore` are not obstacles.
Fall fell_tree(const FieldWorld& w, const Stem& s, const FallRules& r, const DVec3& pivot, const DVec3& direction,
               const std::vector<uint64_t>& ignore = {}, double from_tilt = 0);

// A hanging tree is freed in three ways. Each returns the fall that follows.
// 1. The tree that holds it is felled or gone. It may lodge again further down.
Fall holder_gone(const FieldWorld& w, const Stem& s, const FallRules& r, const Fall& hung);
// 2. The butt is dragged back by `metres`. Still lodged when the tip has not slipped off yet.
Fall pull_butt(const FieldWorld& w, const Stem& s, const FallRules& r, const Fall& hung, double metres);
double pull_force(const Stem& s, const FallRules& r, const Fall& hung);  // newtons needed to move the butt
// 3. A length is sawn off the butt. The rest drops and slides down the holder. `s` becomes the shorter stem.
Fall cut_butt(const FieldWorld& w, Stem& s, const FallRules& r, const Fall& hung, double metres);

}  // namespace forge::play
