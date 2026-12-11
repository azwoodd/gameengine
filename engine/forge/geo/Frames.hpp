#pragma once
// Local simulation frames (contract A3). Saved positions are global (ECEF); a LocalFrame is a temporary,
// re-anchorable working frame using the engine's axes: +X east, +Y up, -Z north (engine/core/Math.hpp).
// Frames are fixed to the Earth (ECEF); Earth rotation is not simulated.
#include "forge/geo/Vec.hpp"

namespace forge {

struct LocalFrame {
    DVec3 origin;  // ECEF
    DMat3 rot;     // rows: local X, Y, Z axes expressed in ECEF. local = rot * (ecef - origin)

    static LocalFrame at_geodetic(double lat, double lon, double h);
    // Frame whose origin is p and whose up axis is the ellipsoid normal below p.
    static LocalFrame at_ecef(DVec3 p);

    DVec3 to_local(DVec3 ecef) const;
    DVec3 to_ecef(DVec3 local) const;
    DVec3 dir_to_local(DVec3 ecef_dir) const;
    DVec3 dir_to_ecef(DVec3 local_dir) const;
};

// Kinematic state expressed in one frame. orient maps body axes to frame axes.
struct BodyState {
    DVec3 pos;
    DVec3 vel;
    DMat3 orient;
};

BodyState to_frame(const BodyState& s, const LocalFrame& from, const LocalFrame& to);
// Global (ECEF) form of a state; orient maps body axes to ECEF.
BodyState to_ecef(const BodyState& s, const LocalFrame& from);
BodyState from_ecef(const BodyState& global, const LocalFrame& to);

}  // namespace forge
