#include "forge/gameplay/Groundwork.hpp"

namespace forge::play {

GroundLook ground_look(const WorkedGround& g, double x, double z) {
    GroundLook l;
    if (g.empty()) return l;
    const double u = x * 1000 / kCellMm - .5, v = z * 1000 / kCellMm - .5;
    const GroundAt c{(int32_t)std::floor(u), (int32_t)std::floor(v)};
    const double s = u - c.x, t = v - c.z;
    for (int j = 0; j < 2; ++j)
        for (int i = 0; i < 2; ++i) {
            const auto it = g.find({c.x + i, c.z + j});
            if (it == g.end()) continue;
            const double w = (i ? s : 1 - s) * (j ? t : 1 - t) / 255;
            l.soil += w * it->second.soil, l.path += w * it->second.path, l.clear += w * it->second.clear;
        }
    return l;
}

Surface surface_at(const Habitat& h) {
    if (h.rock > .55) return Surface::Stone;
    if (h.beach > .4) return Surface::Sand;
    if (h.water > kDamp) return Surface::Mud;
    return h.wood > .4 ? Surface::Litter : Surface::Grass;
}

std::vector<GroundMark> ground_stroke(const WorkedGround& g, Ground kind, const Blade& b, const GroundAt& middle, const DVec3& at,
                                      const DVec3& dir, const std::function<bool(double, double)>& open, bool& blocked) {
    std::vector<GroundMark> out;
    const DVec3 along = normalize(flattened(dir));
    for (int dz = -kStrokeCells; dz <= kStrokeCells; ++dz)
        for (int dx = -kStrokeCells; dx <= kStrokeCells; ++dx) {
            const GroundAt c{middle.x + dx, middle.z + dz};
            const DVec3 p = metres(ground_centre(c, 0)), d = p - flattened(at);
            const double far = std::max(std::abs(dot(d, along)) / b.along, std::abs(d.x * along.z - d.z * along.x) / b.across);
            const int most = (int)std::lround(255 * std::clamp((1.3 - far) / .6, 0., 1.));
            if (!most) continue;
            const auto it = g.find(c);
            GroundCell now = it == g.end() ? GroundCell{} : it->second;
            const GroundCell was = now;
            auto raise = [&](uint8_t& v) { v = (uint8_t)std::max<int>(v, std::min(most, v + (int)std::lround(255 * b.bite))); };
            raise(kind == Ground::Till ? now.soil : kind == Ground::Tread ? now.path : now.clear);
            if (kind == Ground::Till) now.path = std::min<uint8_t>(now.path, 255 - now.soil);
            if (kind == Ground::Tread) now.soil = std::min<uint8_t>(now.soil, 255 - now.path);
            now.clear = std::max({now.clear, now.soil, now.path});
            if (now == was) continue;
            if (open(p.x, p.z)) out.push_back({(int8_t)dx, (int8_t)dz, now});
            else blocked = true;
        }
    return out;
}

bool ground_follows(Ground kind, const GroundCell& was, const GroundCell& now) {
    if (now == was || now.soil + now.path > 255 || now.clear < was.clear || now.clear < std::max(now.soil, now.path)) return false;
    if (kind == Ground::Weed) return now.soil == was.soil && now.path == was.path;
    return kind == Ground::Till ? now.soil >= was.soil && now.path <= was.path : now.path >= was.path && now.soil <= was.soil;
}

}  // namespace forge::play
