#pragma once
// Worked ground: soil turned with a hoe, places raked clear of weeds, and trodden paths. The landing frame is
// divided into 25 cm cells. Each holds how much of it is turned, trodden and cleared, and it is read smoothly
// between their centres, so strokes join into one bed or one path with soft edges. The height of the ground
// never changes. Natural ground has no cell.
#include <compare>
#include <functional>
#include <map>
#include <vector>

#include "forge/gameplay/FieldWorld.hpp"

namespace forge::play {

struct GroundAt {  // column and row: the centre is at (x + 1/2, z + 1/2) cells
    int32_t x = 0, z = 0;
    auto operator<=>(const GroundAt&) const = default;
};
struct GroundCell {  // 0..255 each. Soil and path share the cell: together at most 255.
    uint8_t soil = 0, path = 0, clear = 0;
    bool operator==(const GroundCell&) const = default;
};
using WorkedGround = std::map<GroundAt, GroundCell>;

struct GroundMark {  // one cell of a stroke, from the cell the stroke names
    int8_t dx = 0, dz = 0;
    GroundCell now;
    bool operator==(const GroundMark&) const = default;
};
constexpr int32_t kCellMm = 250;
constexpr size_t kMaxGround = 65'536;  // cells, 4096 square metres
constexpr int kStrokeCells = 4;        // a stroke reaches this many cells each way

inline GroundAt ground_at(double x, double z) { return {(int32_t)std::floor(x * 1000 / kCellMm), (int32_t)std::floor(z * 1000 / kCellMm)}; }
inline Spot ground_centre(const GroundAt& c, double y) {
    return {c.x * kCellMm + kCellMm / 2, (int32_t)std::llround(y * 1000), c.z * kCellMm + kCellMm / 2};
}

struct GroundLook { double soil = 0, path = 0, clear = 0; };  // 0..1
GroundLook ground_look(const WorkedGround& g, double x, double z);

enum class Surface : uint8_t { Grass, Litter, Stone, Sand, Mud };  // what a path is made of here
Surface surface_at(const Habitat& h);

struct Blade {                       // what one stroke covers, in metres from its middle
    double across = .45, along = .5;
    double bite = 1;                 // how far one stroke gets, 0..1
    int32_t ticks = 40, energy = 200;  // milli-points
};
struct GroundRules {                 // trial values
    Blade hoe{.45, .5, .6, 42, 260};
    Blade rake{.6, .6, 1, 36, 130};
    Blade knife{.4, .4, 1, 40, 160};
    Blade tread{.5, .5, .6, 36, 190};  // the rake, pressing down
    double soil_pace = -.14, path_pace = .08;  // on the walking speed
    double step_m = 1.4;             // the person may move this far during a stroke
    int32_t flush_ticks = 90, flush_energy = 700;
};
enum class Ground : uint8_t { Till, Weed, Tread };

// The cells one stroke would change, with their new values. `open` says whether a place may be worked;
// `blocked` is set when a cell was left out because it is not. Every cell only gets nearer to finished.
std::vector<GroundMark> ground_stroke(const WorkedGround& g, Ground kind, const Blade& b, const GroundAt& middle, const DVec3& at,
                                      const DVec3& dir, const std::function<bool(double, double)>& open, bool& blocked);
// Whether a saved cell may follow the one before it.
bool ground_follows(Ground kind, const GroundCell& was, const GroundCell& now);

}  // namespace forge::play
