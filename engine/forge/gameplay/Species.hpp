#pragma once
// Every animal is one row: where in the world it lives, what ground it keeps to, and how big, quick, shy and
// sociable it is. Behaviour reads the row and never asks which animal it has, so a new row is a new animal.
#include <optional>
#include <vector>

#include "forge/gameplay/FieldState.hpp"

namespace forge::play {

enum class Nature : uint8_t { Grazer, Boar, Forager, Small, Hunter, Bear, Horse };

struct AnimalRules {
    double walk, run;              // metres per second
    double turn;                   // radians per second
    double sight, hearing;         // metres: a person walking in view, and a running person or a blow
    double near_m;                 // closer than this it always runs
    double home_m;                 // how far it wanders
    double safe_m;                 // it runs until it is this far away
    double fire_m;                 // keeps this far from a burning fire
    double radius, step_up;        // body radius, and the rise it will take in one metre
    int32_t calm_ticks;            // after the last alarm
    double trot = 0;               // metres per second: the gait it covers ground in, going somewhere further off
    double sprint = 0;             // metres per second: flat out, only at the start of a bolt or the end of a chase
    double accel = 6;              // metres per second squared, from a stand. It brakes about twice as hard.
    double grip = 7;               // sideways metres per second squared: how sharply it can turn at speed
    double hip_m = .5;             // ground to hip of the real animal: sets the length and rate of its stride
};

struct Homeland { double south, north, west, east; };  // degrees
enum class Active : uint8_t { Day, Night, Always };

struct Species {
    AnimalKind kind;
    const char* id;                // of its model
    const char* name;
    Nature nature;
    AnimalRules rules;
    double mass_kg;
    int health, meat;
    double bold;                   // hunters: below .5 it would rather leave. Others: how readily it defends itself
    double shy;                    // of the distances at which a person alarms it
    double wood;                   // 1 keeps to trees, -1 to open ground
    double leg_m;                  // ground to hip, 0 for the first five
    int32_t bite;                  // thousandths of a person's health
    int group_low, group_high;
    double common;
    Active active;
    int32_t low_m, high_m;         // height above the sea
    bool hops = false, by_water = false, hunts = false;
    std::vector<Homeland> lands;
};
const std::vector<Species>& all_species();  // in the order of AnimalKind
const Species& species(AnimalKind k);
inline const AnimalRules& animal_rules(AnimalKind k) { return species(k).rules; }
bool known(AnimalKind k);
// It will take food from a hand and follow whoever gave it.
bool tameable(const Species& s);
// Whether `hunter` takes `prey` at all.
bool preys_on(const Species& hunter, const Species& prey);
// What lives around a place, at one height or at any.
std::vector<AnimalKind> natives_of(double latitude, double longitude, std::optional<double> height_m = {});
// Radians of its gait to each metre of ground. Half a turn is one pair of legs; a full turn is one stride.
double steps_per_metre(const Species& s, double speed);

}  // namespace forge::play
