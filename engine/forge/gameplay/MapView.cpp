#include "forge/gameplay/MapView.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>

namespace forge::play {

namespace {
constexpr double kDegrees = 180 / std::numbers::pi;

double wrap_bearing(double degrees) {
    const double r = std::fmod(degrees, 360.0);
    const double up = r < 0 ? r + 360 : r;
    return up >= 360 ? 0 : up + 0.0;  // a tiny negative angle rounds up to 360
}
}  // namespace

double bearing_from_yaw(double yaw_radians) { return wrap_bearing(-yaw_radians * kDegrees); }

double bearing_to(double from_x, double from_z, double to_x, double to_z) {
    const double east = to_x - from_x, north = from_z - to_z;
    return east == 0 && north == 0 ? 0 : wrap_bearing(std::atan2(east, north) * kDegrees);
}

double bearing_offset(double bearing, double heading) {
    const double d = std::remainder(bearing - heading, 360.0);
    return d >= 180 ? -180 : d;
}

TapeMark tape_mark(double bearing, double heading, double half_span_deg) {
    if (!std::isfinite(bearing) || !std::isfinite(heading) || !(half_span_deg > 0 && half_span_deg <= 180)) return {};
    const double x = bearing_offset(bearing, heading) / half_span_deg;
    return {std::clamp(x, -1.0, 1.0), std::abs(x) <= 1};
}

MapMark map_mark(double player_x, double player_z, double x, double z, double radius_m) {
    MapMark m;
    const double east = x - player_x, south = z - player_z, distance = std::hypot(east, south);
    if (!std::isfinite(distance) || !std::isfinite(radius_m) || radius_m <= 0) return m;
    const double scale = std::max(distance, radius_m);  // beyond the rim: the unit vector
    m.visible = true;
    m.inside = distance <= radius_m;
    m.x = east / scale;
    m.y = south / scale;
    m.distance_m = distance;
    m.bearing_deg = bearing_to(player_x, player_z, x, z);
    return m;
}

}  // namespace forge::play
