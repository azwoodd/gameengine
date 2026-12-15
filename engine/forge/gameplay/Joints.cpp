#include "forge/gameplay/Joints.hpp"

#include <algorithm>
#include <cmath>

namespace forge::play {

namespace {

// The turn of a piece that is not twisted, as it is drawn and as it collides: yaw, then pitch.
void frame(const DVec3& y, DVec3& x, DVec3& z) {
    const double yaw = std::atan2(y.x, y.z), c = std::cos(yaw), s = std::sin(yaw);
    x = {c, 0, -s};
    z = cross(x, y);
}
DVec3 turned(const DVec3& v, const DVec3& axis, double angle) {
    const double c = std::cos(angle), s = std::sin(angle);
    return v * c + cross(axis, v) * s + axis * (dot(axis, v) * (1 - c));
}
int whole(double v) { return (int)std::lround(v); }
bool split(const Timber& t) { return t.shape == Shape::HalfRound || t.shape == Shape::QuarterRound; }
// The pith of a split piece lies off its middle, as a share of the radius.
double pith_x(const Timber& t) { return t.shape == Shape::QuarterRound ? -.5 : 0; }
double pith_z(const Timber& t) { return split(t) ? -.5 : 0; }

}  // namespace

Solid solid_of(const Timber& t, const DVec3& a, const DVec3& b, int twist_deg) {
    Solid s;
    s.timber = t, s.a = a, s.b = b;
    s.length = std::max(1e-6, length(b - a));
    s.y = (b - a) * (1 / s.length);
    frame(s.y, s.x, s.z);
    if (twist_deg) {
        const double turn = twist_deg * kPi / 180;
        s.x = turned(s.x, s.y, turn), s.z = turned(s.z, s.y, turn);
    }
    return s;
}

double reach_along(const Solid& s, const DVec3& n, double u) {
    const double x = dot(n, s.x), z = dot(n, s.z);
    if (s.timber.shape == Shape::Sawn) return std::abs(x) * s.timber.a_mm * .0005 + std::abs(z) * s.timber.b_mm * .0005;
    const double r = s.radius(u), px = pith_x(s.timber), pz = pith_z(s.timber), flat = std::hypot(x, z);
    if (flat < 1e-9) return 0;
    // The farthest point of the section: on the bark when the arc reaches that way, else a corner or a face.
    const double ax = x / flat, az = z / flat;
    double most = -1e9;
    auto at = [&](double cx, double cz) { most = std::max(most, (cx + px) * x + (cz + pz) * z); };
    if (!split(s.timber)) at(ax, az);
    else {
        if (az >= 0 && (s.timber.shape == Shape::HalfRound || ax >= 0)) at(ax, az);
        at(0, 0), at(1, 0);
        if (s.timber.shape == Shape::HalfRound) at(-1, 0);
        else at(0, 1);
    }
    return most * r;
}

int twist_to(const DVec3& dir, const DVec3& n, int quarter) {
    const DVec3 y = normalize(dir), flat = n - y * dot(n, y);
    if (length(flat) < 1e-6) return ((quarter * 90) % 360 + 360) % 360;
    DVec3 x, z;
    frame(y, x, z);
    const DVec3 to = normalize(flat);
    // Turning about y by an angle carries z towards x.
    const double angle = std::atan2(dot(to, x), dot(to, z)) * 180 / kPi;
    return ((whole(angle) + quarter * 90) % 360 + 360) % 360;
}

std::optional<SurfaceHit> meet(const Solid& s, const DVec3& from, const DVec3& dir, double far) {
    const DVec3 o = s.local(from), d{dot(dir, s.x), dot(dir, s.y), dot(dir, s.z)};
    SurfaceHit hit;
    hit.in = 0, hit.out = far;
    DVec3 n;
    bool inside = true;  // the ray starts in the timber
    // Keep the stretch of the ray where value + slope * t <= 0.
    auto plane = [&](double value, double slope, const DVec3& normal, Side side) {
        if (std::abs(slope) < 1e-12) {
            if (value > 0) hit.out = -1;
            return;
        }
        const double t = -value / slope;
        if (slope < 0) {
            if (t > hit.in) hit.in = t, n = normal, hit.side = side, inside = false;
        } else hit.out = std::min(hit.out, t);
    };
    plane(-o.y, -d.y, {0, -1, 0}, Side::End);
    plane(o.y - s.length, d.y, {0, 1, 0}, Side::End);
    if (s.timber.shape == Shape::Sawn) {
        const double hx = s.timber.a_mm * .0005, hz = s.timber.b_mm * .0005;
        plane(-o.x - hx, -d.x, {-1, 0, 0}, Side::Edge);
        plane(o.x - hx, d.x, {1, 0, 0}, Side::Edge);
        plane(-o.z - hz, -d.z, {0, 0, -1}, Side::Wide);
        plane(o.z - hz, d.z, {0, 0, 1}, Side::Wide);
    } else {
        const double r0 = s.radius(0), taper = (s.radius(1) - r0) / s.length, R0 = r0 + taper * o.y, R1 = taper * d.y;
        const double px = pith_x(s.timber), pz = pith_z(s.timber);
        const double X0 = o.x - px * R0, X1 = d.x - px * R1, Z0 = o.z - pz * R0, Z1 = d.z - pz * R1;
        if (split(s.timber)) plane(-Z0, -Z1, {0, 0, -1}, Side::Split);
        if (s.timber.shape == Shape::QuarterRound) plane(-X0, -X1, {-1, 0, 0}, Side::Split);
        const double A = X1 * X1 + Z1 * Z1 - R1 * R1, B = X0 * X1 + Z0 * Z1 - R0 * R1, C = X0 * X0 + Z0 * Z0 - R0 * R0;
        if (A > 1e-12) {
            const double root = B * B - A * C;
            if (root < 0) return std::nullopt;
            const double q = std::sqrt(root), t0 = (-B - q) / A, t1 = (-B + q) / A;
            if (t0 > hit.in) {
                hit.in = t0, hit.side = Side::Round, inside = false;
                n = normalize(DVec3{X0 + X1 * t0, -taper * (R0 + R1 * t0), Z0 + Z1 * t0});
            }
            hit.out = std::min(hit.out, t1);
        } else if (C > 0) return std::nullopt;  // along the grain, outside the bark
    }
    if (hit.out <= hit.in) return std::nullopt;
    hit.p = from + dir * hit.in;
    hit.normal = inside ? -dir : s.x * n.x + s.y * n.y + s.z * n.z;
    hit.u = std::clamp((o.y + d.y * hit.in) / s.length, 0., 1.);
    return hit;
}

Lay lay_on(const Timber& t, const DVec3& p, const DVec3& normal, const DVec3& along, int twist_deg, double grip) {
    const double len = t.length_mm * .001;
    DVec3 dir = along - normal * dot(along, normal);
    if (length(dir) < 1e-4) dir = cross(normal, std::abs(normal.y) < .9 ? DVec3{0, 1, 0} : DVec3{1, 0, 0});
    dir = normalize(dir);
    // A taper leans the axis a little, so that the surface and not the axis lies flush.
    Solid s = solid_of(t, {}, dir * len, twist_deg);
    const double butt = reach_along(s, -normal, 0), tip = reach_along(s, -normal, 1);
    dir = normalize(dir * len + normal * (tip - butt));
    const DVec3 a = p + normal * (butt + (tip - butt) * grip) - dir * (len * grip);
    return {a, a + dir * len};
}

std::optional<Lay> lay_between(const Timber& t, const DVec3& p, const DVec3& pn, const DVec3& q, const DVec3& qn, int twist_deg, double slide) {
    const double len = t.length_mm * .001;
    DVec3 from = p, to = q;
    for (int i = 0; i < 6; ++i) {  // the offset from each surface depends on the lean, which depends on the offsets
        const double span = length(to - from);
        if (span < .05 || span > len) return std::nullopt;
        const DVec3 dir = (to - from) * (1 / span);
        const DVec3 a = from - dir * ((len - span) * .5);
        const Solid s = solid_of(t, a, a + dir * len, twist_deg);
        auto off = [&](const DVec3& n, double u) {
            // A surface met at an angle touches along the piece's own side.
            const DVec3 side = n - dir * dot(n, dir);
            if (length(side) < .2) return DVec3{};
            const DVec3 out = normalize(side);
            return out * reach_along(s, -out, u);
        };
        from = p + off(pn, std::clamp((len - span) * .5 / len, 0., 1.));
        to = q + off(qn, std::clamp((len + span) * .5 / len, 0., 1.));
    }
    const double span = length(to - from), spare = (len - span) * .5;
    if (span < .05 || spare < 0) return std::nullopt;
    const DVec3 dir = (to - from) * (1 / span);
    const DVec3 a = from - dir * (spare - std::clamp(slide, -spare, spare));
    return Lay{a, a + dir * len};
}

double overlap(const Solid& s, const Solid& o) {
    double u, v;
    const double gap = segment_gap(s.a, s.b, o.a, o.b, u, v);
    const DVec3 p = lerp3(s.a, s.b, u), q = lerp3(o.a, o.b, v);
    DVec3 n = gap > 1e-4 ? (p - q) * (1 / gap) : cross(s.y, o.y);
    if (length(n) < 1e-6) return 0;
    n = normalize(n);
    // Past an end the pieces only overlap as far as the end goes in.
    const double side = gap - reach_along(s, -n, u) - reach_along(o, n, v);
    return std::max(0., -side);
}

double nail_hold_kg(const Spike& s) { return s.bite() < kNailBite ? 0 : 2.2 * std::min(60, s.bite()); }

NailPath nail_path(const Solid& s, const SurfaceHit& at, const DVec3& look, const std::vector<std::pair<uint32_t, Solid>>& near) {
    NailPath best;
    best.why = "No timber behind it there";
    bool deep = false;
    for (const DVec3& way : {-at.normal, normalize(look - at.normal), normalize(look)}) {
        if (dot(way, at.normal) > -.35) continue;  // it would skid along the surface
        const DVec3 from = at.p - way * 1e-5;
        const auto own = meet(s, from, way, 2);
        if (!own) continue;
        const double through = own->out - 1e-5;
        uint32_t with = 0;
        double in = 1e9, out = 0;
        for (const auto& [id, o] : near)
            if (const auto hit = meet(o, from, way, through + .35); hit && hit->out > through && std::max(hit->in, through) < in)
                in = std::max(hit->in, through), out = hit->out, with = id;
        if (!with || in - through > .02) continue;
        const double thick = out - in;
        if (in * 1000 + kNailBite > kNailMost || thick * 1000 < kNailBite) {
            deep = true;
            continue;
        }
        const DVec3 p = s.local(at.p);
        Spike k;
        k.x = whole(p.x * 1000), k.y = whole(p.y * 1000), k.z = whole(p.z * 1000);
        k.dx = whole(dot(way, s.x) * 1000), k.dy = whole(dot(way, s.y) * 1000), k.dz = whole(dot(way, s.z) * 1000);
        k.through = whole(in * 1000), k.thick = whole(thick * 1000);
        k.length = std::clamp(k.through + k.thick - 4, 30, kNailMost);  // cut short of the far side
        best.spike = k, best.with = with, best.why.clear();
        return best;
    }
    if (deep) best.why = "Too thick for a nail here. Rope it, or nail a thinner side";
    return best;
}

Judged judge(const Built& f, const Standing& s) {
    Judged out;
    const auto mine = std::find_if(f.members.begin(), f.members.end(), [&](const Member& m) { return m.id == s.id; });
    if (!s.stands || mine == f.members.end() || !f.fixed.contains(s.id) || f.fixed.at(s.id).empty()) return out;
    auto twist = [&](uint32_t id) { const auto it = f.twists->find(id); return it == f.twists->end() ? 0 : it->second; };
    const Solid own = solid_of(mine->timber, metres(mine->a), metres(mine->b), twist(s.id));
    struct Held { DVec3 p, way; double hold = 0; };  // one nail in this piece's own frame, metres
    struct Prop { double u = 0, hold = 1e9; uint32_t with = 0; std::vector<Held> nails; };
    std::vector<Prop> props;
    const auto& fixed = f.fixed.at(s.id);
    for (const Contact& c : s.contacts) {
        if (c.on != Holds::Member) {  // the ground, a rock, a trunk: something to lean on
            props.push_back({c.u});
            continue;
        }
        const auto id = (uint32_t)c.with;
        const auto other = std::find_if(f.members.begin(), f.members.end(), [&](const Member& m) { return m.id == id; });
        if (other == f.members.end()) continue;
        const auto it = f.spikes->find(c.with << 32 | s.id);
        if (fixed.contains(id)) {
            if (it == f.spikes->end()) {  // cord, or nails from before they were placed one by one
                props.push_back({c.u});
                continue;
            }
            double hold = 0, at = 0;
            std::vector<Held> nails;
            const Solid from = solid_of(other->timber, metres(other->a), metres(other->b), twist(id));
            for (const Spike& k : it->second) {
                Held h{{k.x * .001, k.y * .001, k.z * .001}, {k.dx * .001, k.dy * .001, k.dz * .001}, nail_hold_kg(k)};
                if (k.back) {  // where it comes into this piece
                    const DVec3 way = from.x * h.way.x + from.y * h.way.y + from.z * h.way.z;
                    h.p = own.local(from.world(h.p) + way * (k.through * .001));
                    h.way = {dot(way, own.x), dot(way, own.y), dot(way, own.z)};
                }
                hold += h.hold, at += h.hold * h.p.y / own.length;
                nails.push_back(h);
            }
            if (hold > 0) props.push_back({at / hold, hold, id, std::move(nails)});
            continue;
        }
        // Not fixed, but it may still lie on top of it.
        const Solid below = solid_of(other->timber, metres(other->a), metres(other->b), twist(id));
        const DVec3 gap = c.p - lerp3(below.a, below.b, c.v);
        if (length(gap) > 1e-6 && normalize(gap).y > .6 &&
            length(gap) < reach_along(own, -normalize(gap), c.u) + reach_along(below, normalize(gap), c.v) + .02) props.push_back({c.u});
    }
    if (props.empty()) return out;
    std::sort(props.begin(), props.end(), [](const Prop& a, const Prop& b) { return a.u < b.u; });
    const Prop &lo = props.front(), &hi = props.back();
    const double level = std::hypot(own.y.x, own.y.z) * own.length;  // the lever that gravity sees
    if ((hi.u - lo.u) * own.length > .12) {
        const double right = s.load_kg * (s.balance - lo.u) / (hi.u - lo.u), left = s.load_kg - right;
        for (auto [prop, kg] : {std::pair{&lo, left}, {&hi, right}}) {
            const double share = std::abs(kg) / prop->hold;
            if (!prop->with || share <= out.share) continue;
            out.share = share;
            if (share > 1) out.gives = Judged::Gives::Pulls, out.with = prop->with;
        }
        return out;
    }
    const Prop* only = nullptr;
    for (const Prop& p : props) if (p.with) only = &p;
    if (!only || std::any_of(props.begin(), props.end(), [](const Prop& p) { return !p.with; })) return out;
    out.share = s.load_kg / only->hold;
    out.with = only->with;
    if (out.share > 1) {
        out.gives = Judged::Gives::Pulls;
        return out;
    }
    // One joint has to stop the piece turning. Several nails do that by how far apart they sit.
    DVec3 middle, way;
    for (const Held& k : only->nails) {
        middle = middle + k.p * k.hold;
        way = way + k.way * ((dot(k.way, only->nails.front().way) < 0 ? -1 : 1) * k.hold);
    }
    middle = middle * (1 / only->hold);
    double grip = 0;
    for (const Held& k : only->nails) grip += k.hold * length(k.p - middle);
    const double lean = s.load_kg * std::abs(s.balance * own.length - middle.y) * level / own.length;
    const double turn = lean / std::max(grip, .35);  // friction under one head is worth a little
    if (turn > out.share) out.share = turn;
    if (turn <= 1) return out;
    out.gives = Judged::Gives::Turns;
    out.pivot = own.world(middle);
    out.axis = normalize(own.x * way.x + own.y * way.y + own.z * way.z);
    if (std::abs(out.axis.y) > .75) out.gives = Judged::Gives::Pulls;  // nailed from above it tips off instead
    return out;
}

std::optional<Swung> swing(const FieldWorld& w, const Built& f, const Member& m, const Judged& j) {
    const auto found = f.twists->find(m.id);
    const Solid own = solid_of(m.timber, metres(m.a), metres(m.b), found == f.twists->end() ? 0 : found->second);
    const DVec3 arm = lerp3(own.a, own.b, .5) - j.pivot;
    const double torque = dot(cross(arm, DVec3{0, -1, 0}), j.axis);
    if (std::abs(torque) < 1e-4) return std::nullopt;
    const double way = torque > 0 ? 1 : -1;
    auto at = [&](double turn) {
        Solid s = own;
        s.a = j.pivot + turned(own.a - j.pivot, j.axis, turn), s.b = j.pivot + turned(own.b - j.pivot, j.axis, turn);
        s.x = turned(own.x, j.axis, turn), s.y = turned(own.y, j.axis, turn), s.z = turned(own.z, j.axis, turn);
        return s;
    };
    std::vector<std::pair<Solid, double>> others;  // and how far they already run into each other
    for (const Member& o : f.members) {
        if (o.id == m.id || o.id == j.with) continue;
        const auto t = f.twists->find(o.id);
        const Solid s = solid_of(o.timber, metres(o.a), metres(o.b), t == f.twists->end() ? 0 : t->second);
        others.push_back({s, overlap(own, s)});
    }
    const DVec3 mid = lerp3(own.a, own.b, .5);
    const auto trunks = w.trunks(mid.x, mid.z, own.length + 2);
    auto stopped = [&](const Solid& s) {
        for (int i = 0; i <= 8; ++i) {
            const DVec3 p = lerp3(s.a, s.b, i / 8.);
            if (p.y - reach_along(s, {0, -1, 0}, i / 8.) < w.ground(p.x, p.z) - .01) return true;
        }
        for (const auto& [o, was] : others)
            if (overlap(s, o) > was + .008) return true;
        for (const Trunk& t : trunks) {
            double u, v;
            const double gap = segment_gap(s.a, s.b, t.foot, t.foot + DVec3{0, t.height, 0}, u, v);
            if (gap < t.radius_at(v * t.height) + half_thickness(m.timber) * .5) return true;
        }
        return false;
    };
    double turn = 0;
    const bool free = !stopped(own);
    for (int i = 1; i <= 180; ++i) {
        const double next = i * way * kPi / 180;
        const Solid s = at(next);
        if (free && stopped(s)) break;
        const double pull = dot(cross(lerp3(s.a, s.b, .5) - j.pivot, DVec3{0, -1, 0}), j.axis) * way;
        if (pull <= 0) break;
        turn = next;
    }
    if (std::abs(turn) < .5 * kPi / 180) return std::nullopt;
    const Solid end = at(turn);
    Swung out{spot(end.a), spot(end.b), 0, turn};
    DVec3 x, z;
    frame(normalize(metres(out.b) - metres(out.a)), x, z);
    const double twist = std::atan2(dot(end.z, x), dot(end.z, z)) * 180 / kPi;
    out.twist = (whole(twist) % 360 + 360) % 360;
    return out;
}

}  // namespace forge::play
