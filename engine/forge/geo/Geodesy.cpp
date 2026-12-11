#include "forge/geo/Geodesy.hpp"

#include <cmath>

namespace forge {

DVec3 geodetic_to_ecef(const Geodetic& g) {
    const double sl = std::sin(g.lat), cl = std::cos(g.lat);
    const double so = std::sin(g.lon), co = std::cos(g.lon);
    const double n = wgs84::a / std::sqrt(1.0 - wgs84::e2 * sl * sl);  // prime vertical radius
    return {(n + g.h) * cl * co, (n + g.h) * cl * so, (n * (1.0 - wgs84::e2) + g.h) * sl};
}

// Bowring's iteration on the parametric latitude. One iteration is sub-millimetre for terrestrial
// heights; four make it converge to double precision. Height uses the form that is stable at the poles.
Geodetic ecef_to_geodetic(DVec3 p) {
    using namespace wgs84;
    Geodetic g;
    g.lon = std::atan2(p.y, p.x);
    const double r = std::hypot(p.x, p.y);
    if (r < 1e-9) {
        g.lat = p.z >= 0.0 ? kPi / 2.0 : -kPi / 2.0;
        g.h = std::abs(p.z) - b;
        return g;
    }
    double beta = std::atan2(a * p.z, b * r);
    double lat = 0.0;
    for (int k = 0; k < 4; ++k) {
        const double sb = std::sin(beta), cb = std::cos(beta);
        lat = std::atan2(p.z + ep2 * b * sb * sb * sb, r - e2 * a * cb * cb * cb);
        beta = std::atan2((1.0 - f) * std::sin(lat), std::cos(lat));
    }
    const double sl = std::sin(lat);
    g.lat = lat;
    g.h = r * std::cos(lat) + p.z * sl - a * std::sqrt(1.0 - e2 * sl * sl);
    return g;
}

EnuBasis enu_basis(double lat, double lon) {
    const double sl = std::sin(lat), cl = std::cos(lat);
    const double so = std::sin(lon), co = std::cos(lon);
    EnuBasis e;
    e.east = {-so, co, 0.0};
    e.north = {-sl * co, -sl * so, cl};
    e.up = {cl * co, cl * so, sl};
    return e;
}

}  // namespace forge
