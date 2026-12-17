#pragma once
// Live residents stream from stable ranges. Death and food records live in the field journal.
#include <functional>
#include <optional>
#include <vector>

#include "forge/gameplay/Species.hpp"

namespace forge::play {

class Field;
enum class Mood : uint8_t { Idle = 0, Graze, Walk, Drink, Alert, Flee, Return, Stalk, Pursue, Feed };
const char* mood_name(Mood m);

struct Animal {
    uint64_t key = 0;
    AnimalKind kind = AnimalKind::Deer;
    DVec3 p, home;
    double yaw = 0, speed = 0;     // yaw as the live character: 0 looks north, anticlockwise
    Mood mood = Mood::Idle;
    int64_t until = 0;             // tick at which it decides again
    int64_t alarmed = -1'000'000;  // tick of the last alarm
    int64_t put_up = -1'000'000;   // tick a person last flushed it (a hare runs far from people, briefly from a fox)
    DVec3 threat, goal;
    DVec3 escapeTrail[5]{};
    unsigned escapeSteps=0;
    uint32_t choices = 0;          // counts decisions, so each one draws fresh numbers
    uint64_t group = 0, quarry = 0;
    int flank = 0, health = 100;
    double hunger = .55, stride = 0, previous_yaw=0, previous_stride=0, pace=1;
    int blocked=0;
    int64_t shore_check=0;
    DVec3 shore;
    int64_t bite = 0, fed = 0, offer_until = 0;
    int64_t struck = -1'000'000;   // last bite or blow it landed
    int64_t stagger = 0;           // thrown off its stride until, by a blow
    double wind = 1;               // 0 is run out
    int64_t startled = -1'000'000; // last alarm it raised itself, rather than one it caught from another
    int64_t bolted = -1'000'000;   // tick its present flight began: the first seconds of one are run flat out
    int64_t cue = 0;               // when another's alarm will have reached it
    int64_t angry = 0, warned = -1'000'000, shaken = 0, rest = 0; // ticks: fights until, faced a person, keeps off until, will not hunt until
    DVec3 previous;
};

struct Disturbance {
    DVec3 person;
    double speed = 0;              // of the person, metres per second
    bool crouched = false;
    bool blow = false;             // an axe blow, a falling tree
    std::vector<DVec3> fires;      // burning ones
    uint64_t offer=0;               // one visible wolf facing an empty-handed player
    std::vector<DVec3> strikes;     // where something shot came down since the last step
    std::vector<DVec3> lead;        // the way the lead takes, from the horse to the hand
};

class Wildlife {
public:
    explicit Wildlife(double boundary_m) : boundary_(boundary_m) {}
    // Puts an animal on dry, open ground near `at`. False when there is none. The same key gives the same animal.
    bool add(const FieldWorld& w, uint64_t key, AnimalKind kind, const DVec3& at);
    void remove(uint64_t key);
    bool range_pack=false;
    std::vector<AnimalKind> natives;  // what lives in this part of the world. Empty: the first five, anywhere
    double daylight=1;
    AnimalKind biter=AnimalKind::Wolf;  // of the last wound given to a person
    DVec3 biter_at;
    uint64_t mounted=0, led=0;
    std::function<double(double,double)> water_depth;
    void ride(DVec3 at,double yaw,double speed);
    void step(const FieldWorld& w, int64_t tick, const Disturbance& d);
    static constexpr size_t capacity=18;
    void populate(const FieldWorld& w, const FieldState& saved, uint64_t seed, DVec3 player, DVec3 look, double radius);
    int advance(const FieldWorld& w, Field& field, int64_t tick, const Disturbance& d, bool protected_player);
    bool feed(Field& field,uint64_t key,DVec3 from);
    // From afar. `damage` is in points of its health. False when it cannot be hurt: a companion or a horse.
    bool shot(Field& field, uint64_t key, int damage, int64_t tick, DVec3 from);
    bool hit(Field& field, uint64_t key, ItemId tool, int64_t tick, std::optional<DVec3> from = {});
    const std::vector<Animal>& animals() const { return all_; }

private:
    bool wound(Field& field, uint64_t key, int damage, int64_t tick, std::optional<DVec3> from);
    void decide(const FieldWorld& w, Animal& a, int64_t tick);
    std::optional<AnimalKind> resident(const FieldWorld& w, uint64_t key, DVec3 home, std::initializer_list<Nature> natures) const;
    void move(const FieldWorld& w, Animal& a, int64_t tick, const Disturbance& d);
    double boundary_;
    int64_t next_bite_=0;
    std::map<uint64_t,DVec3> horse_rest_;
    std::vector<Animal> all_;
};

// Ground an animal can stand on: dry, not too steep, clear of trunks and rocks.
// How deep the neck and head of one standing at p are in something solid. They reach well past the body.
double head_in(const FieldWorld& w, const AnimalRules& r, const DVec3& p, double yaw);
bool can_stand(const FieldWorld& w, const AnimalRules& r, const DVec3& p, double boundary);

}  // namespace forge::play
