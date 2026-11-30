#include "gameplay/Pedestrians.hpp"

#include "gameplay/Traffic.hpp"
#include "world/Revision.hpp"

#include <algorithm>
#include <cmath>

namespace bm {

namespace {
double plan_dist(const DVec3& a, const DVec3& b) { return std::hypot(a.x - b.x, a.z - b.z); }

void add_line(std::vector<WalkLine>& lines, std::vector<DVec3> pts) {
    if (pts.size() < 2) return;
    WalkLine l;
    l.pts = std::move(pts);
    l.s.assign(l.pts.size(), 0.0);
    for (std::size_t i = 1; i < l.pts.size(); ++i) l.s[i] = l.s[i - 1] + plan_dist(l.pts[i - 1], l.pts[i]);
    if (l.length() >= 4.0) lines.push_back(std::move(l));
}
}  // namespace

void WalkNetwork::build(const std::vector<RoadRecord>& roads) {
    lines.clear();
    static const char* kFoot[] = {"footway", "path", "pedestrian", "steps", "bridleway", "living_street"};
    for (const auto& r : roads) {
        if (r.points.size() < 2) continue;
        bool foot = false;
        for (const char* k : kFoot) foot = foot || r.kind == k;
        if (foot) {
            add_line(lines, smooth_path(r.points, 4));
        } else if (r.width_m >= 3.0f && r.kind != "motorway" && r.kind != "motorway_link") {
            auto centre = smooth_path(r.points, 12);
            // 1.3 m behind the kerb: on a 2 m pavement, clear of lamp posts (0.5 m behind the kerb).
            double off = double(r.width_m) * 0.5 + 1.3;
            add_line(lines, offset_line(centre, off));
            add_line(lines, offset_line(centre, -off));
        }
    }
}

DVec3 WalkNetwork::point_at(int line, double s) const {
    const WalkLine& l = lines[std::size_t(line)];
    if (s <= 0) return l.pts.front();
    if (s >= l.length()) return l.pts.back();
    std::size_t i = std::size_t(std::upper_bound(l.s.begin(), l.s.end(), s) - l.s.begin());
    double seg = l.s[i] - l.s[i - 1];
    return lerp(l.pts[i - 1], l.pts[i], seg > 1e-12 ? (s - l.s[i - 1]) / seg : 0.0);
}

DVec3 WalkNetwork::direction_at(int line, double s) const {
    const WalkLine& l = lines[std::size_t(line)];
    std::size_t i = std::size_t(std::upper_bound(l.s.begin(), l.s.end(), std::clamp(s, 0.0, l.length())) - l.s.begin());
    i = std::clamp<std::size_t>(i, 1, l.pts.size() - 1);
    DVec3 d = l.pts[i] - l.pts[i - 1];
    d.y = 0;
    return normalize(d);
}

std::vector<std::pair<int, bool>> WalkNetwork::ends_near(const DVec3& p, double r, int except) const {
    std::vector<std::pair<int, bool>> out;
    for (std::size_t i = 0; i < lines.size(); ++i) {
        if (int(i) == except) continue;
        if (plan_dist(lines[i].pts.front(), p) < r) out.push_back({int(i), true});
        if (plan_dist(lines[i].pts.back(), p) < r) out.push_back({int(i), false});
    }
    return out;
}

}  // namespace bm
