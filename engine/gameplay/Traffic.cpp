#include "gameplay/Traffic.hpp"

#include "world/Revision.hpp"

#include <algorithm>
#include <cmath>
#include <map>

namespace bm {

namespace {

double plan_dist(const DVec3& a, const DVec3& b) { return std::hypot(a.x - b.x, a.z - b.z); }

struct Piece {
    std::vector<DVec3> pts;
    int road;
};

// Plan intersection of segments ab and cd: parameters (t on ab, u on cd).
bool seg_cross(const DVec3& a, const DVec3& b, const DVec3& c, const DVec3& d, double& t, double& u) {
    double rx = b.x - a.x, rz = b.z - a.z, qx = d.x - c.x, qz = d.z - c.z;
    double den = rx * qz - rz * qx;
    if (std::fabs(den) < 1e-12) return false;
    double wx = c.x - a.x, wz = c.z - a.z;
    t = (wx * qz - wz * qx) / den;
    u = (wx * rz - wz * rx) / den;
    return t >= 0 && t <= 1 && u >= 0 && u <= 1;
}

// Nearest point on a polyline (plan): distance and arc length.
void nearest(const std::vector<DVec3>& pts, const DVec3& p, double& dist, double& at) {
    dist = 1e300;
    at = 0;
    double run = 0;
    for (std::size_t i = 0; i + 1 < pts.size(); ++i) {
        const DVec3 &a = pts[i], &b = pts[i + 1];
        double dx = b.x - a.x, dz = b.z - a.z, l2 = dx * dx + dz * dz;
        double t = l2 < 1e-12 ? 0 : std::clamp(((p.x - a.x) * dx + (p.z - a.z) * dz) / l2, 0.0, 1.0);
        double d = std::hypot(p.x - a.x - dx * t, p.z - a.z - dz * t);
        double seg = std::sqrt(l2);
        if (d < dist) {
            dist = d;
            at = run + seg * t;
        }
        run += seg;
    }
}

std::vector<double> cumulative(const std::vector<DVec3>& pts) {
    std::vector<double> s(pts.size(), 0.0);
    for (std::size_t i = 1; i < pts.size(); ++i) s[i] = s[i - 1] + plan_dist(pts[i - 1], pts[i]);
    return s;
}

// Split a polyline at the given arc lengths (sorted, merged within `merge`), keeping pieces > 0.5 m.
std::vector<std::vector<DVec3>> split(const std::vector<DVec3>& pts, std::vector<double> cuts, double merge = 1.0) {
    auto s = cumulative(pts);
    double total = s.back();
    std::sort(cuts.begin(), cuts.end());
    std::vector<double> keep;
    for (double c : cuts) {
        if (c < merge || c > total - merge) continue;
        if (!keep.empty() && c - keep.back() < merge) continue;
        keep.push_back(c);
    }
    std::vector<std::vector<DVec3>> out;
    std::vector<DVec3> cur{pts[0]};
    std::size_t k = 0;
    for (std::size_t i = 1; i < pts.size(); ++i) {
        while (k < keep.size() && keep[k] <= s[i]) {
            double seg = s[i] - s[i - 1];
            double t = seg > 1e-12 ? (keep[k] - s[i - 1]) / seg : 0.0;
            DVec3 cut = lerp(pts[i - 1], pts[i], t);
            if (plan_dist(cut, cur.back()) > 1e-6) cur.push_back(cut);
            if (cur.size() >= 2) out.push_back(cur);
            cur = {cut};
            ++k;
        }
        if (plan_dist(pts[i], cur.back()) > 1e-6) cur.push_back(pts[i]);
    }
    if (cur.size() >= 2) out.push_back(cur);
    std::vector<std::vector<DVec3>> res;
    for (auto& piece : out)
        if (cumulative(piece).back() > 0.5) res.push_back(std::move(piece));
    return res;
}

}  // namespace

// Drivable path: resampled at ~1 m, then smoothed (binomial passes; ends fixed) so corners drawn sharper
// than a car can turn (survey data has 1 m hairpins) become curves a car can follow.
std::vector<DVec3> smooth_path(const std::vector<DVec3>& pts, int passes) {
    std::vector<DVec3> r{pts[0]};
    for (std::size_t i = 1; i < pts.size(); ++i) {
        double d = plan_dist(pts[i - 1], pts[i]);
        int n = std::max(1, int(std::ceil(d / 1.0)));
        for (int k = 1; k <= n; ++k) r.push_back(lerp(pts[i - 1], pts[i], double(k) / n));
    }
    if (r.size() < 3) return r;
    std::vector<DVec3> t(r.size());
    for (int pass = 0; pass < passes; ++pass) {
        t.front() = r.front();
        t.back() = r.back();
        for (std::size_t i = 1; i + 1 < r.size(); ++i) t[i] = r[i - 1] * 0.25 + r[i] * 0.5 + r[i + 1] * 0.25;
        r.swap(t);
    }
    return r;
}

std::vector<DVec3> offset_line(const std::vector<DVec3>& pts, double off) {
    // Positive offset = left of travel. Left of plan direction (dx, dz) in runtime axes is (dz, -dx).
    std::vector<DVec3> out(pts.size());
    for (std::size_t i = 0; i < pts.size(); ++i) {
        const DVec3& a = pts[i == 0 ? 0 : i - 1];
        const DVec3& b = pts[i + 1 < pts.size() ? i + 1 : i];
        double dx = b.x - a.x, dz = b.z - a.z, l = std::hypot(dx, dz);
        if (l < 1e-9) l = 1;
        out[i] = pts[i] + DVec3{dz / l * off, 0, -dx / l * off};
    }
    return out;
}


float road_speed_limit(const std::string& kind) {
    static const std::map<std::string, float> table{
        {"motorway", 31.3f}, {"motorway_link", 17.9f}, {"trunk", 22.4f}, {"trunk_link", 13.4f},
        {"primary", 13.4f}, {"primary_link", 13.4f}, {"secondary", 13.4f}, {"secondary_link", 13.4f},
        {"tertiary", 13.4f}, {"tertiary_link", 13.4f}, {"unclassified", 11.2f}, {"residential", 8.9f},
        {"living_street", 4.5f}, {"service", 4.5f}};
    auto it = table.find(kind);
    return it == table.end() ? 11.2f : it->second;
}

void LaneGraph::build(const std::vector<RoadRecord>& roads, bool drive_left, double max_turn_deg) {
    lanes.clear();
    nodes.clear();
    static const char* kNotDriveable[] = {"footway", "path", "cycleway", "steps", "bridleway", "pedestrian", "track"};
    std::vector<int> use;
    for (std::size_t i = 0; i < roads.size(); ++i) {
        const auto& r = roads[i];
        bool walk = false;
        for (const char* k : kNotDriveable) walk = walk || r.kind == k;
        // Two-way traffic needs room to pass (>= 5 m); narrow one-way roads get one centred lane.
        bool room = r.oneway ? r.width_m >= 3.0f : r.width_m >= 5.0f;
        if (!walk && r.points.size() >= 2 && r.lanes != 0 && room) use.push_back(int(i));
    }
    // 1. Split points: crossings and T-ends (an end of one road within its half width of another; that end
    // is snapped onto the other road's centre line so the two meet at one node).
    std::vector<std::vector<double>> cuts(roads.size());
    std::vector<std::vector<DVec3>> P(roads.size());
    for (int i : use) P[std::size_t(i)] = roads[std::size_t(i)].points;
    struct Box { double x0, z0, x1, z1; };
    std::vector<Box> box(roads.size());
    for (int i : use) {
        Box b{1e300, 1e300, -1e300, -1e300};
        for (const auto& p : roads[i].points) {
            b.x0 = std::min(b.x0, p.x); b.z0 = std::min(b.z0, p.z);
            b.x1 = std::max(b.x1, p.x); b.z1 = std::max(b.z1, p.z);
        }
        box[i] = b;
    }
    for (std::size_t ai = 0; ai < use.size(); ++ai) {
        int a = use[ai];
        const auto& pa = roads[a].points;
        auto sa = cumulative(pa);
        for (std::size_t bi = ai + 1; bi < use.size(); ++bi) {
            int b = use[bi];
            const auto& pb = roads[b].points;
            double pad = 10.0;
            if (box[a].x0 > box[b].x1 + pad || box[b].x0 > box[a].x1 + pad || box[a].z0 > box[b].z1 + pad ||
                box[b].z0 > box[a].z1 + pad)
                continue;
            auto sb = cumulative(pb);
            for (std::size_t i = 0; i + 1 < pa.size(); ++i)
                for (std::size_t j = 0; j + 1 < pb.size(); ++j) {
                    double t, u;
                    if (!seg_cross(pa[i], pa[i + 1], pb[j], pb[j + 1], t, u)) continue;
                    // Layers: a bridge over a road does not join it (vertical separation).
                    double ya = pa[i].y + (pa[i + 1].y - pa[i].y) * t, yb = pb[j].y + (pb[j + 1].y - pb[j].y) * u;
                    if (std::fabs(ya - yb) > 2.5) continue;
                    cuts[a].push_back(sa[i] + (sa[i + 1] - sa[i]) * t);
                    cuts[b].push_back(sb[j] + (sb[j + 1] - sb[j]) * u);
                }
            for (int pass = 0; pass < 2; ++pass) {
                int me = pass ? b : a, other = pass ? a : b;
                const auto& mp = roads[me].points;
                for (int end = 0; end < 2; ++end) {
                    const DVec3& e = end ? mp.back() : mp.front();
                    double d, at;
                    nearest(roads[other].points, e, d, at);
                    if (d >= roads[other].width_m * 0.5 + 1.0) continue;
                    cuts[other].push_back(at);
                    const auto& op = roads[other].points;
                    auto so = cumulative(op);
                    std::size_t k = std::size_t(std::upper_bound(so.begin(), so.end(), at) - so.begin());
                    k = std::clamp<std::size_t>(k, 1, op.size() - 1);
                    double seg = so[k] - so[k - 1];
                    DVec3 on = lerp(op[k - 1], op[k], seg > 1e-12 ? (at - so[k - 1]) / seg : 0.0);
                    (end ? P[std::size_t(me)].back() : P[std::size_t(me)].front()) = on;
                }
            }
        }
    }
    // 2. Pieces, nodes (centre-line ends merged within 2.5 m), lanes.
    std::vector<Piece> pieces;
    for (int i : use)
        for (auto& p : split(P[std::size_t(i)], cuts[i])) pieces.push_back({std::move(p), i});
    auto node_of = [&](const DVec3& p) {
        for (std::size_t k = 0; k < nodes.size(); ++k)
            if (plan_dist(nodes[k], p) < 2.5) return int(k);
        nodes.push_back(p);
        return int(nodes.size() - 1);
    };
    for (auto& piece : pieces) {
        const auto& r = roads[piece.road];
        int n0 = node_of(piece.pts.front()), n1 = node_of(piece.pts.back());
        piece.pts = smooth_path(piece.pts);
        if (n0 == n1) continue;  // a loop shorter than the merge distance
        double lane_off = r.oneway ? 0.0 : std::min(double(r.width_m) * 0.25, 1.9);
        double side = drive_left ? 1.0 : -1.0;
        float limit = road_speed_limit(r.kind);
        Lane fwd;
        fwd.pts = offset_line(piece.pts, side * lane_off);
        fwd.s = cumulative(fwd.pts);
        fwd.speed = limit;
        fwd.road = piece.road;
        fwd.start_node = n0;
        fwd.end_node = n1;
        lanes.push_back(std::move(fwd));
        if (!r.oneway) {
            std::vector<DVec3> rev(piece.pts.rbegin(), piece.pts.rend());
            Lane back;
            back.pts = offset_line(rev, side * lane_off);
            back.s = cumulative(back.pts);
            back.speed = limit;
            back.road = piece.road;
            back.start_node = n1;
            back.end_node = n0;
            back.reverse = int(lanes.size()) - 1;
            lanes[lanes.size() - 1].reverse = int(lanes.size());
            lanes.push_back(std::move(back));
        }
    }
    // 3. Connections at nodes.
    double cos_max = std::cos(max_turn_deg * kPi / 180.0);
    for (std::size_t i = 0; i < lanes.size(); ++i) {
        DVec3 din = direction_at(int(i), lanes[i].length());
        for (std::size_t j = 0; j < lanes.size(); ++j) {
            if (i == j || int(j) == lanes[i].reverse || lanes[j].start_node != lanes[i].end_node) continue;
            DVec3 dout = direction_at(int(j), 0.0);
            if (dot(din, dout) < cos_max) continue;
            lanes[i].next.push_back(int(j));
        }
        if (lanes[i].next.empty() && lanes[i].reverse >= 0) lanes[i].next.push_back(lanes[i].reverse);  // dead end
    }
    // 3b. Priority: a lane entering a node from a road ranked below another road at that node gives way
    // (rank: speed limit, then width) - the same rule WorldBuilder uses for its give-way markings.
    {
        auto rank = [&](int road) { return std::pair<float, float>(road_speed_limit(roads[std::size_t(road)].kind), roads[std::size_t(road)].width_m); };
        for (auto& l : lanes) {
            bool dead_end = l.next.size() == 1 && l.next[0] == l.reverse;
            if (dead_end || l.next.empty()) continue;
            for (const auto& o : lanes)
                if (o.road != l.road && (o.end_node == l.end_node || o.start_node == l.end_node) && rank(o.road) > rank(l.road))
                    l.give_way = true;
        }
    }
    // 4. Junction connectors: lanes that turn at a node would meet at a sharp corner no car can follow. Each
    // lane leading into a node with a real choice or turn is trimmed back (up to 6 m), as is each lane leaving
    // it, and joined by a curve tangent to both (quadratic; straight when in line).
    const std::size_t base = lanes.size();
    std::vector<double> cut_end(base, 0.0), cut_start(base, 0.0);
    auto turning = [&](std::size_t i, int j) {
        return dot(direction_at(int(i), lanes[i].length()), direction_at(j, 0.0)) < std::cos(15.0 * kPi / 180.0);
    };
    for (std::size_t i = 0; i < base; ++i) {
        const auto& n = lanes[i].next;
        bool dead_end = n.size() == 1 && n[0] == lanes[i].reverse;
        if (dead_end || n.empty()) continue;
        bool junction = n.size() > 1 || turning(i, n[0]);
        if (!junction) continue;
        cut_end[i] = std::min(6.0, lanes[i].length() / 3.0);
        for (int j : n) cut_start[std::size_t(j)] = std::max(cut_start[std::size_t(j)], std::min(6.0, lanes[std::size_t(j)].length() / 3.0));
    }
    // Endpoints before trimming (connectors are built from the trimmed ends).
    std::vector<DVec3> end_pt(base), start_pt(base), end_dir(base), start_dir(base);
    for (std::size_t i = 0; i < base; ++i) {
        end_pt[i] = point_at(int(i), lanes[i].length() - cut_end[i]);
        end_dir[i] = direction_at(int(i), lanes[i].length() - cut_end[i]);
        start_pt[i] = point_at(int(i), cut_start[i]);
        start_dir[i] = direction_at(int(i), cut_start[i]);
    }
    auto trim = [&](Lane& l, double from, double to) {
        std::vector<DVec3> pts{point_at_on(l, from)};
        for (std::size_t k = 0; k < l.pts.size(); ++k)
            if (l.s[k] > from + 1e-6 && l.s[k] < to - 1e-6) pts.push_back(l.pts[k]);
        pts.push_back(point_at_on(l, to));
        l.pts = std::move(pts);
        l.s = cumulative(l.pts);
    };
    for (std::size_t i = 0; i < base; ++i)
        if (cut_start[i] > 0 || cut_end[i] > 0) trim(lanes[i], cut_start[i], lanes[i].length() - cut_end[i]);
    for (std::size_t i = 0; i < base; ++i) {
        if (cut_end[i] <= 0) continue;
        std::vector<int> connectors;
        for (int j : lanes[i].next) {
            DVec3 a = end_pt[i], b = start_pt[std::size_t(j)];
            DVec3 da = end_dir[i], db = start_dir[std::size_t(j)];
            // Control point: where the two tangents meet (if in front of both), else the midpoint (straight).
            DVec3 c = (a + b) * 0.5;
            double den = da.x * db.z - da.z * db.x;
            if (std::fabs(den) > 1e-6) {
                double wx = b.x - a.x, wz = b.z - a.z;
                double t = (wx * db.z - wz * db.x) / den, u = (wx * da.z - wz * da.x) / den;
                if (t > 0 && u > 0 && t < 30 && u < 30) c = DVec3{a.x + da.x * t, 0.5 * (a.y + b.y), a.z + da.z * t};
            }
            Lane con;
            for (int k = 0; k <= 10; ++k) {
                double t = k / 10.0, w = 1 - t;
                con.pts.push_back(a * (w * w) + c * (2 * w * t) + b * (t * t));
            }
            con.s = cumulative(con.pts);
            con.speed = std::min(lanes[i].speed, lanes[std::size_t(j)].speed);
            con.road = lanes[std::size_t(j)].road;
            con.start_node = con.end_node = lanes[i].end_node;
            con.connector = true;
            con.next = {j};
            connectors.push_back(int(lanes.size()));
            lanes.push_back(std::move(con));
        }
        lanes[i].next = std::move(connectors);
    }
}

DVec3 LaneGraph::point_at_on(const Lane& l, double s) {
    if (s <= 0) return l.pts.front();
    if (s >= l.length()) return l.pts.back();
    std::size_t i = std::size_t(std::upper_bound(l.s.begin(), l.s.end(), s) - l.s.begin());
    double seg = l.s[i] - l.s[i - 1];
    return lerp(l.pts[i - 1], l.pts[i], seg > 1e-12 ? (s - l.s[i - 1]) / seg : 0.0);
}

DVec3 LaneGraph::point_at(int lane, double s) const {
    const Lane& l = lanes[std::size_t(lane)];
    if (s <= 0) return l.pts.front();
    if (s >= l.length()) return l.pts.back();
    std::size_t i = std::size_t(std::upper_bound(l.s.begin(), l.s.end(), s) - l.s.begin());
    double seg = l.s[i] - l.s[i - 1];
    return lerp(l.pts[i - 1], l.pts[i], seg > 1e-12 ? (s - l.s[i - 1]) / seg : 0.0);
}

DVec3 LaneGraph::direction_at(int lane, double s) const {
    const Lane& l = lanes[std::size_t(lane)];
    std::size_t i = std::size_t(std::upper_bound(l.s.begin(), l.s.end(), std::clamp(s, 0.0, l.length())) - l.s.begin());
    i = std::clamp<std::size_t>(i, 1, l.pts.size() - 1);
    DVec3 d = l.pts[i] - l.pts[i - 1];
    d.y = 0;
    return normalize(d);
}

double LaneGraph::project(int lane, const DVec3& p, double hint, double window) const {
    const Lane& l = lanes[std::size_t(lane)];
    double best = 1e300, at = 0;
    for (std::size_t i = 0; i + 1 < l.pts.size(); ++i) {
        if (window > 0 && (l.s[i + 1] < hint - window || l.s[i] > hint + window)) continue;
        const DVec3 &a = l.pts[i], &b = l.pts[i + 1];
        double dx = b.x - a.x, dz = b.z - a.z, l2 = dx * dx + dz * dz;
        double t = l2 < 1e-12 ? 0 : std::clamp(((p.x - a.x) * dx + (p.z - a.z) * dz) / l2, 0.0, 1.0);
        double d = std::hypot(p.x - a.x - dx * t, p.z - a.z - dz * t);
        if (d < best) {
            best = d;
            at = l.s[i] + (l.s[i + 1] - l.s[i]) * t;
        }
    }
    return at;
}

double LaneGraph::min_radius(int lane, double s0, double s1) const {
    // Radius of the circle through points 5 m before and after, sampled every 2.5 m: short segments at
    // junction splits must not read as hairpins.
    const Lane& l = lanes[std::size_t(lane)];
    double r = 1e9;
    if (l.length() < 2.0) return r;
    for (double s = std::max(0.0, s0); s <= std::min(s1, l.length()) + 1e-9; s += 2.5) {
        DVec3 a = point_at(lane, s - 5.0), b = point_at(lane, s), c = point_at(lane, s + 5.0);
        double ab = plan_dist(a, b), bc = plan_dist(b, c), ca = plan_dist(c, a);
        if (ab < 1.0 || bc < 1.0) continue;
        double area2 = std::fabs((b.x - a.x) * (c.z - a.z) - (b.z - a.z) * (c.x - a.x));
        if (area2 > 1e-9) r = std::min(r, ab * bc * ca / (2 * area2));
    }
    return r;
}

DriveCommand drive_toward(const DVec3& pos, const Vec3& fwd, float speed, const DVec3& target, float target_speed,
                          float wheelbase, float max_steer_deg) {
    DriveCommand c;
    double fx = fwd.x, fz = fwd.z, fl = std::hypot(fx, fz);
    if (fl < 1e-6) return c;
    fx /= fl;
    fz /= fl;
    double rx = -fz, rz = fx;  // right of forward (runtime axes)
    double dx = target.x - pos.x, dz = target.z - pos.z;
    double ahead = dx * fx + dz * fz, lateral = dx * rx + dz * rz;
    double ld = std::max(1.0, std::hypot(dx, dz));
    double alpha = std::atan2(lateral, ahead);
    double delta = std::atan2(2.0 * wheelbase * std::sin(alpha), ld);  // pure pursuit
    c.steer = float(std::clamp(delta / (max_steer_deg * kPi / 180.0), -1.0, 1.0));
    // Vehicle::drive treats brake at a standstill as reverse (the player's controls); the AI never wants
    // that: it coasts for small overspeed, brakes only while moving, and holds with the handbrake.
    float err = target_speed - speed;
    if (speed < -0.3f) {
        c.throttle = 0.4f;  // rolling backwards: forward input brakes first
    } else if (target_speed < 0.3f) {
        if (speed > 1.0f) c.brake = 1.f;
        else c.handbrake = true;
    } else if (err > 0) {
        c.throttle = std::clamp(err * 0.35f, 0.f, 0.8f);
    } else if (err < -1.5f && speed > 1.0f) {
        c.brake = std::clamp(-err * 0.3f, 0.f, 1.f);
    }
    // else: coast
    return c;
}

}  // namespace bm
