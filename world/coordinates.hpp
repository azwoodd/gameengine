#pragma once
#include <array>
#include <cmath>

namespace bobbin {
using Position = std::array<double, 3>;
inline Position from_blender(Position p) { return {p[0], p[2], -p[1]}; }
inline Position to_blender(Position p) { return {p[0], -p[2], p[1]}; }
// Inputs are validated finite project coordinates and a positive cell size.
inline std::array<double, 2> owner_cell(Position p, double size) {
    return {std::floor(p[0] / size), std::floor(-p[2] / size)};
}
inline std::array<double, 4> rotation_from_blender(std::array<double,4> q) {
    return {q[0], q[2], -q[1], q[3]};
}
}
