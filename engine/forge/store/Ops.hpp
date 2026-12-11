#pragma once
// Operation payload encoding for the world store's op log. Payloads are versioned binary records with
// doubles stored as exact IEEE-754 little-endian bytes, so replay reads back exactly what was applied.
#include <cstddef>
#include <cstdint>
#include <vector>

#include "forge/terrain/TerrainEdits.hpp"

namespace forge {

constexpr const char* kOpTerrainBrush = "terrain.brush";
constexpr int kOpTerrainBrushVersion = 1;

std::vector<uint8_t> encode_brush(const BrushOp& op);
bool decode_brush(const uint8_t* data, size_t size, BrushOp& out);

}  // namespace forge
