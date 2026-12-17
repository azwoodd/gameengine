#pragma once
#include "forge/gameplay/FieldWorld.hpp"
namespace forge::play {
struct FieldState;
struct RestSurface {
    DVec3 at;
    bool stable;
};
// Probe a footprint below a height limit. The limit keeps overhead decks out of a ground placement.
RestSurface rest_surface(const FieldWorld&,const FieldState&,DVec3 ceiling,double radius);
}
