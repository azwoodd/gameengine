#pragma once
// Building by hand from single pieces of timber: where a piece may go, what holds it up and what would
// come down without it. Pure functions over a list of members; Field.hpp owns the list and the stock.
//
// A joint is where two members pass close to each other, measured between their axes as segments, not
// between their centres or ends. A member stands when it is planted upright in the ground, or rests on two
// separated supports with its balance point between them. A manually fastened piece also stands on one
// supported timber contact, including a cantilever. Supports are the ground, a rock, a living tree
// or another member that itself stands. So nothing can hold itself up in a ring, and nothing floats.
#include <string>
#include <map>
#include <set>
#include <vector>

#include "forge/gameplay/Carpentry.hpp"
#include "forge/gameplay/FieldWorld.hpp"

namespace forge::play {

struct FrameRules {  // trial values
    double joint_m = 0.06;          // slack allowed in a joint beyond the two half thicknesses
    double snap_m = 0.40;           // an end this close to a member, the ground or a trunk moves onto it
    double plant_m = 0.35;          // normal socket depth, scaled for stakes and tall posts
    double upright_deg = 20;        // steeper than this from vertical is not a planted post
    double ground_m = 0.10;         // gap to the ground that still counts as resting on it
    double bury_m = 0.15;           // a member may cut this deep into a rise
    double spread = 0.35;           // least distance between two supports, as a share of the length
    double stress_pa = 9e6;         // safe bending stress of green softwood
    double density = 750;           // kg per cubic metre, part dried
    double extra_kg = 80;           // a person standing in the middle
    double gravity = 9.81;
    double reach_m = 4.0;           // from the builder to the nearest point of the piece
    int32_t cord_per_joint = 2;     // metres of cord for each joint to a member or a tree
    int32_t max_members = 512;
};

// Empty set denotes an aggregate joint. Individual fastenings name their supports.
using Fastenings = std::map<uint32_t,std::set<uint32_t>>;
struct Notch {                      // a cut across a standing piece that is not through
    int32_t at = 0, done = 0;       // mm from the butt, and thousandths of the section that are gone
    bool operator==(const Notch&) const = default;
};
struct Member {
    uint32_t id = 0;
    Timber timber;
    Spot a, b;                      // ends of the axis
    int32_t cord = 0;               // in its joints, given back on removal
    std::vector<Notch> cuts;        // filled in for the analysis. The saved state keeps them as marks.
    bool operator==(const Member&) const = default;
};
double half_thickness(const Timber& t);

enum class Holds : uint8_t { Ground = 1, Planted, Rock, Tree, Member };
struct Contact {
    Holds on = Holds::Ground;
    uint64_t with = 0;              // member id or trunk key
    double u = 0, v = 0;            // 0..1 along this member, and along the other one
    DVec3 p;
};
struct Standing {
    uint32_t id = 0;
    bool stands = false;
    int rank = 0;                   // how many members carry it, at the least
    std::vector<Contact> contacts;  // everything it touches
    std::vector<Contact> held_by;   // the supports that count
    double load_kg = 0;             // own weight and what rests on it
    double strain = 0;              // bending stress over the safe stress. Above 1 is too much.
    double balance = .5;            // 0..1 along it, the middle of that load
    double cut_strain = 0;          // at the weakest begun cut, with nobody standing on it. Above 1 it breaks there.
    int32_t cut_at = 0;             // mm from the butt
};
std::vector<Standing> analyse(const FieldWorld& w, const FrameRules& r, const std::vector<Member>& m, const Fastenings& fixed = {});
// Members that would no longer stand without `id`, not counting `id`.
std::vector<uint32_t> would_fall(const FieldWorld& w, const FrameRules& r, const std::vector<Member>& m, uint32_t id, const Fastenings& fixed = {});

struct Placement {
    Spot a, b;
    bool fits = false, provisional = false;
    std::string why;                // empty when it fits
    std::vector<Contact> joints;    // the contacts it would have
    int32_t cord = 0;
    double strain = 0;              // the worst in the frame with this piece in place
    uint32_t weakest = 0;           // the member with that strain, 0 for the new one
};
// `at` is where the near end should go and `dir` where the piece points. An upright direction plants a
// post. Ends snap onto members, trunks and the ground; the piece keeps its length.
Placement propose(const FieldWorld& w, const FrameRules& r, const std::vector<Member>& m, const Timber& t,
                  const DVec3& at, const DVec3& dir, bool snap = true, bool manual = false, Fastenings fixed = {});

}  // namespace forge::play
