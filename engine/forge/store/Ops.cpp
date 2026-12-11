#include "forge/store/Ops.hpp"

#include <cmath>
#include <cstring>

namespace forge {

namespace {
constexpr size_t kBrushPayloadSize = 1 + 6 * 8;

void put(std::vector<uint8_t>& out, double v) {
    uint8_t b[8];
    std::memcpy(b, &v, 8);  // little-endian hosts only (x64, arm64)
    out.insert(out.end(), b, b + 8);
}
double get(const uint8_t* p) {
    double v;
    std::memcpy(&v, p, 8);
    return v;
}
}  // namespace

std::vector<uint8_t> encode_brush(const BrushOp& op) {
    std::vector<uint8_t> out;
    out.reserve(kBrushPayloadSize);
    out.push_back((uint8_t)op.kind);
    for (double v : {op.center.x, op.center.y, op.center.z, op.radius, op.amount, op.target_h}) put(out, v);
    return out;
}

bool decode_brush(const uint8_t* data, size_t size, BrushOp& out) {
    if (size != kBrushPayloadSize || data[0] < 1 || data[0] > 4) return false;
    BrushOp op;
    op.kind = (BrushKind)data[0];
    op.center = {get(data + 1), get(data + 9), get(data + 17)};
    op.radius = get(data + 25);
    op.amount = get(data + 33);
    op.target_h = get(data + 41);
    for (double v : {op.center.x, op.center.y, op.center.z, op.radius, op.amount, op.target_h})
        if (!std::isfinite(v)) return false;
    if (op.radius <= 0.0) return false;
    out = op;
    return true;
}

}  // namespace forge
