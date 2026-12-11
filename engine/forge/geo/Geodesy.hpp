#pragma once
// WGS84 geodesy (contract A1): geodetic <-> ECEF, ellipsoid normals, local east/north/up bases.
// ECEF: X towards (0N, 0E), Y towards (0N, 90E), Z towards the North Pole. Metres, double precision.
#include "forge/geo/Vec.hpp"

namespace forge {

namespace wgs84 {
constexpr double a = 6378137.0;                 // semi-major axis (m)
constexpr double f = 1.0 / 298.257223563;       // flattening
constexpr double b = a * (1.0 - f);             // semi-minor axis (m)
constexpr double e2 = f * (2.0 - f);            // first eccentricity squared
constexpr double ep2 = e2 / (1.0 - e2);         // second eccentricity squared
}  // namespace wgs84

struct Geodetic {
    double lat = 0.0;  // radians, geodetic latitude
    double lon = 0.0;  // radians, (-pi, pi]
    double h = 0.0;    // metres above the ellipsoid
};

DVec3 geodetic_to_ecef(const Geodetic& g);
// Accurate to well below 1 mm for heights from -10 km to +100 km (Bowring iteration, see tests).
Geodetic ecef_to_geodetic(DVec3 p);

struct EnuBasis {
    DVec3 east, north, up;  // unit vectors in ECEF
};
EnuBasis enu_basis(double lat, double lon);

}  // namespace forge
