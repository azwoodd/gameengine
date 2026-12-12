#pragma once
// Bearings for the compass tape and north-up coordinates for the minimap. Pure numbers, no drawing.
//
// Landing frame: +X east, -Z north, metres. A camera or character yaw of 0 looks north and grows
// anticlockwise (forward is -sin yaw, -cos yaw), so a bearing is minus the yaw. Bearings are degrees
// clockwise from north in [0, 360). The frame's north is true north at the pin. Over the 1,050 m walk
// radius true north turns by less than 0.01 degrees times the tangent of the latitude.
namespace forge::play {

double bearing_from_yaw(double yaw_radians);
double bearing_to(double from_x, double from_z, double to_x, double to_z);  // 0 for the same point
double bearing_offset(double bearing, double heading);  // turn in [-180, 180), positive to the right

struct TapeMark {
    double x = 0;          // -1 left end, 0 centre, 1 right end
    bool visible = false;  // within the tape. x is clamped to an end otherwise.
};
TapeMark tape_mark(double bearing, double heading, double half_span_deg);

struct MapMark {
    double x = 0, y = 0;   // right (east) and down (south), in map radii
    bool visible = false;  // false for invalid input
    bool inside = false;   // false: x, y is on the rim, in the direction of the place
    double distance_m = 0, bearing_deg = 0;
};
MapMark map_mark(double player_x, double player_z, double x, double z, double radius_m);

}  // namespace forge::play
