#pragma once
// How one person deals with a piece of timber by hand: whether it is carried, dragged by one end or left for
// the rope, and how many strokes a cut takes. Pure functions of the piece, so that a prompt, the simulation
// and a test all give the same answer.
//
// Weights are real: volume times the density in FieldRules. Nothing here changes a mass. What changes with
// the mass is how the piece can be handled, how fast the person walks with it and how soon they tire.
#include <cstdint>

#include "forge/gameplay/Carpentry.hpp"

namespace forge::play {

enum class Grip : uint8_t { Carry = 1, Drag = 2, Rope = 3 };  // the easiest way that works

struct HandlingRules {          // trial values
    double light_kg = 18;       // up to here the person can still run
    double carry_kg = 62;       // the most that is carried in both arms, as it feels
    double lift_kg = 62;        // the most that one end is held up with, the other on the ground
    double long_m = 2.5, long_share = .07;   // a long piece is harder to balance, per metre over this
    double thick_m = .42, thick_share = .6;  // and a thick one harder to hold
    double tired_from = .3, tired_share = .75;  // strength falls below this energy, to this share at none
    double carry_slow = .48;    // of the walking speed lost at the heaviest load
    double drag_pace = .74, drag_slow = .38;
};

struct Handling {
    Grip grip = Grip::Rope;
    double mass_kg = 0;
    double felt_kg = 0;             // mass made worse by length and thickness
    double lift_kg[2] = {};         // weight in the hands when the butt or the tip is raised
    int end = 0;                    // the easier end to raise: 0 butt, 1 tip
    double effort = 0;              // 0..1 of what the person can do, in the way named by grip
    double pace = 1;                // 0..1 of the walking speed
    bool run = true;
};
// `energy` 0..1. `end` 0 or 1 asks about that end only, -1 about the easier one.
Handling handling(const Timber& t, double mass_kg, const HandlingRules& r, double energy = 1, int end = -1);

// Share of the weight that rests on the thin end when both ends are held up: where the centre of mass is,
// from the butt, as a share of the length.
double balance_point(const Timber& t);

struct StrokeRules {                // trial values
    int32_t axe_ticks = 44, saw_ticks = 40;   // from the raised tool to contact
    int32_t axe_energy = 380, saw_energy = 240;  // milli-points per stroke
    double stone_axe = 1.6;         // as many strokes again
};
enum class Work : uint8_t { Crosscut = 1, Limb, Cleave, Firewood, Boards };
// Strokes from start to finish. `across_mm` is the diameter or width where it is cut, `amount` the sticks,
// billets or boards that come of it.
int32_t strokes_for(Work w, const Timber& t, double section_cm2, int64_t amount, bool stone);

}  // namespace forge::play
