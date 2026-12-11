#include "forge/geo/Frames.hpp"

#include "forge/geo/Geodesy.hpp"

namespace forge {

namespace {
DMat3 engine_axes(double lat, double lon) {
    const EnuBasis e = enu_basis(lat, lon);
    return DMat3::from_rows(e.east, e.up, -e.north);  // +X east, +Y up, -Z north
}
}  // namespace

LocalFrame LocalFrame::at_geodetic(double lat, double lon, double h) {
    LocalFrame f;
    f.origin = geodetic_to_ecef({lat, lon, h});
    f.rot = engine_axes(lat, lon);
    return f;
}

LocalFrame LocalFrame::at_ecef(DVec3 p) {
    const Geodetic g = ecef_to_geodetic(p);
    LocalFrame f;
    f.origin = p;
    f.rot = engine_axes(g.lat, g.lon);
    return f;
}

DVec3 LocalFrame::to_local(DVec3 ecef) const { return mul(rot, ecef - origin); }
DVec3 LocalFrame::to_ecef(DVec3 local) const { return mul_t(rot, local) + origin; }
DVec3 LocalFrame::dir_to_local(DVec3 d) const { return mul(rot, d); }
DVec3 LocalFrame::dir_to_ecef(DVec3 d) const { return mul_t(rot, d); }

// Positions are moved through the origin difference rather than through full ECEF coordinates, which
// keeps the intermediate values small.
BodyState to_frame(const BodyState& s, const LocalFrame& from, const LocalFrame& to) {
    BodyState o;
    o.pos = mul(to.rot, mul_t(from.rot, s.pos) + (from.origin - to.origin));
    o.vel = mul(to.rot, mul_t(from.rot, s.vel));
    o.orient = mul(mul(to.rot, transpose(from.rot)), s.orient);
    return o;
}

BodyState to_ecef(const BodyState& s, const LocalFrame& from) {
    return {from.to_ecef(s.pos), from.dir_to_ecef(s.vel), mul(transpose(from.rot), s.orient)};
}

BodyState from_ecef(const BodyState& g, const LocalFrame& to) {
    return {to.to_local(g.pos), to.dir_to_local(g.vel), mul(to.rot, g.orient)};
}

}  // namespace forge
