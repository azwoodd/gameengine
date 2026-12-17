#pragma once
// The shortest way a rope can lie between its two ends without passing through anything.
//
// Where the straight line runs into something solid the rope gets a pin on its surface, and more of them as it
// goes on round. A pin goes when the rope no longer bears there. Every turn has pins of its own, so a rope wound
// three times about a trunk is three times about it until it is walked back off again. What is solid is asked of
// the world, never of a list of things a rope knows, so whatever is built or added later holds a rope as well.
#include <vector>

#include "forge/gameplay/FieldWorld.hpp"

namespace forge::play {

class RopeLine {
public:
    std::vector<DVec3> pins;  // from the first end to the second

    // The ends have moved: call it every tick. Closer than `clear_a` and `clear_b` to its end the rope bears on
    // nothing, because a hand or a knot is already against something there.
    void follow(const FieldWorld& w, const DVec3& a, const DVec3& b, double clear_a = .12, double clear_b = .3);
    void forget() { pins.clear(); fresh_ = true; }
    std::vector<DVec3> path() const;
    double length() const;   // drawn tight
    double turned() const;   // radians it is bent through altogether, for friction

    static constexpr double kRadius = .0125;

private:
    DVec3 a_, b_;
    bool fresh_ = true;
    unsigned round_ = 0;
    void step(const FieldWorld& w, double clear_a, double clear_b);
};

}  // namespace forge::play
