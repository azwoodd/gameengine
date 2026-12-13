#pragma once
// What deer and foxes decide and where they go, without any model, animation or physics engine. The
// renderer reads `mood`, `speed` and the pose, and picks a clip. Nothing is saved: an animal is made again
// from its own key when the player returns.
#include <vector>

#include "forge/gameplay/FieldWorld.hpp"

namespace forge::play {

enum class AnimalKind : uint8_t { Deer = 0, Fox = 1 };
enum class Mood : uint8_t { Idle = 0, Graze, Walk, Drink, Alert, Flee, Return };
const char* mood_name(Mood m);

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
};
const AnimalRules& animal_rules(AnimalKind k);

struct Animal {
    uint64_t key = 0;
    AnimalKind kind = AnimalKind::Deer;
    DVec3 p, home;
    double yaw = 0, speed = 0;     // yaw as the live character: 0 looks north, anticlockwise
    Mood mood = Mood::Idle;
    int64_t until = 0;             // tick at which it decides again
    int64_t alarmed = -1'000'000;  // tick of the last alarm
    DVec3 threat, goal;
    uint32_t choices = 0;          // counts decisions, so each one draws fresh numbers
};

struct Disturbance {
    DVec3 person;
    double speed = 0;              // of the person, metres per second
    bool crouched = false;
    bool blow = false;             // an axe blow, a falling tree
    std::vector<DVec3> fires;      // burning ones
};

class Wildlife {
public:
    explicit Wildlife(double boundary_m) : boundary_(boundary_m) {}
    // Puts an animal on dry, open ground near `at`. False when there is none. The same key gives the same animal.
    bool add(const FieldWorld& w, uint64_t key, AnimalKind kind, const DVec3& at);
    void remove(uint64_t key);
    void step(const FieldWorld& w, int64_t tick, const Disturbance& d);
    const std::vector<Animal>& animals() const { return all_; }

private:
    void decide(const FieldWorld& w, Animal& a, int64_t tick);
    void move(const FieldWorld& w, Animal& a, int64_t tick, const Disturbance& d);
    double boundary_;
    std::vector<Animal> all_;
};

// Ground an animal can stand on: dry, not too steep, clear of trunks and rocks.
bool can_stand(const FieldWorld& w, const AnimalRules& r, const DVec3& p, double boundary);

}  // namespace forge::play
