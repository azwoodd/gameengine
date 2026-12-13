#include "forge/gameplay/Haul.hpp"

#include <algorithm>

namespace forge::play {

double segment_gap(const DVec3& a, const DVec3& b, const DVec3& c, const DVec3& d, double& u, double& v) {
    const DVec3 p = b - a, q = d - c, r = a - c;
    const double pp = dot(p, p), qq = dot(q, q), pq = dot(p, q), pr = dot(p, r), qr = dot(q, r);
    const double den = pp * qq - pq * pq;
    u = den > 1e-9 * pp * qq ? std::clamp((pq * qr - pr * qq) / den, 0.0, 1.0) : 0;
    v = qq > 0 ? (pq * u + qr) / qq : 0;
    if (v < 0 || v > 1) {
        v = std::clamp(v, 0.0, 1.0);
        u = pp > 0 ? std::clamp((pq * v - pr) / pp, 0.0, 1.0) : 0;
    }
    return length(a + p * u - c - q * v);
}

double point_gap(const DVec3& p, const DVec3& a, const DVec3& b, double& u) {
    const DVec3 d = b - a;
    const double l = dot(d, d);
    u = l > 0 ? std::clamp(dot(p - a, d) / l, 0.0, 1.0) : 0;
    return length(p - a - d * u);
}

double strength(const HaulRules& r, double energy) {
    return r.strength_n * (r.tired_share + (1 - r.tired_share) * std::clamp(energy, 0.0, 1.0));
}

double drag_force(const FieldWorld& w, const HaulRules& r, const LogBody& log, const DVec3& direction, bool wet) {
    const DVec3 mid = lerp3(log.a, log.b, .5), n = ground_normal(w, mid.x, mid.z, 1);
    DVec3 d = flattened(direction);
    if (length(d) < 1e-9) return 0;
    d = normalize(d);
    d = normalize(d - n * dot(d, n));
    const double along = std::abs(dot(d, normalize(log.b - log.a)));
    const double mu = (r.slide * along + r.roll * (1 - along)) * (log.limbed ? 1 : r.crown_slide) * (wet ? r.wet_ground : 1);
    return std::max(0.0, log.mass_kg * r.gravity * (mu * n.y + d.y));
}

namespace {

// Moves one point of the rod by `fix`, sharing the correction between the ends like a rigid bar would.
void push(DVec3& a, DVec3& b, double u, const DVec3& fix) {
    const double wa = 1 - u, wb = u, s = wa * wa + wb * wb;
    a = a + fix * (wa / s);
    b = b + fix * (wb / s);
}

DVec3 bend_point(const Trunk& t, const DVec3& from, const DVec3& to, double side, double y) {
    const DVec3 d = normalize(flattened(to - from));
    return {t.foot.x + d.z * side * (t.radius + .02), y, t.foot.z - d.x * side * (t.radius + .02)};
}

// Adds a bend where the rope now runs through a trunk, and drops one that has straightened out.
void route(const FieldWorld& w, Rope& rope, const DVec3& hand, const DVec3& knot) {
    const std::vector<Trunk> near = w.trunks((hand.x + knot.x) / 2, (hand.z + knot.z) / 2, rope.length + 2);
    std::erase_if(rope.bends, [&](const Rope::Bend& b) {  // the tree is gone
        return std::none_of(near.begin(), near.end(), [&](const Trunk& t) { return t.key == b.trunk; });
    });
    auto at = [&](size_t i) { return i == 0 ? hand : i > rope.bends.size() ? knot : rope.bends[i - 1].p; };
    for (size_t i = 0; i < rope.bends.size();) {
        Rope::Bend& b = rope.bends[i];
        const DVec3 p = at(i), q = at(i + 2);
        for (const Trunk& t : near)
            if (t.key == b.trunk) b.p = bend_point(t, p, q, b.side, (p.y + q.y) / 2);
        const DVec3 in = flattened(b.p - p), out = flattened(q - b.p);
        const double away = (in.z * out.x - in.x * out.z) * b.side;  // bends away from the trunk: it has come off
        if (away > 0) rope.bends.erase(rope.bends.begin() + (std::ptrdiff_t)i);
        else ++i;
    }
    for (size_t i = 0; i <= rope.bends.size() && rope.bends.size() < 8; ++i) {
        const DVec3 p = at(i), q = at(i + 1);
        for (const Trunk& t : near) {
            if ((i > 0 && rope.bends[i - 1].trunk == t.key) || (i < rope.bends.size() && rope.bends[i].trunk == t.key)) continue;
            double u;
            const double gap = point_gap(flattened(t.foot), flattened(p), flattened(q), u);
            if (gap >= t.radius || u <= .02 || u >= .98) continue;
            const DVec3 d = q - p, c = t.foot - p;
            // The trunk centre lies to one side of the rope, so the rope passes round the other.
            const double side = d.z * c.x - d.x * c.z > 0 ? -1 : 1;
            rope.bends.insert(rope.bends.begin() + (std::ptrdiff_t)i, {t.key, side, bend_point(t, p, q, side, (p.y + q.y) / 2)});
            break;
        }
    }
}

// Test finite timber footprints, not capsules. Freshly crosscut ends separated
// only by the kerf must not push apart. Width and thickness differ on planks.
struct Overlap {
    double side = 1e9, lift = -1e9, below = 0, u = 0;
    DVec3 normal;
};
Overlap contact(const LogBody& x, const LogBody& y) {
    Overlap hit;
    const auto a = flattened(x.a), b = flattened(x.b), c = flattened(y.a), d = flattened(y.b);
    const auto e = normalize(b-a), f = normalize(d-c);
    const DVec3 across{-e.z,0,e.x}, other{-f.z,0,f.x};
    double v;
    segment_gap(a,b,c,d,hit.u,v);
    if (std::abs(dot(e,f))>.9999) {
        // Parallel pieces bear across the common length, not at the first endpoint.
        const double p=dot(c-a,e), q=dot(d-a,e), len=length(b-a);
        hit.u=std::clamp((std::max(0.,std::min(p,q))+std::min(len,std::max(p,q)))*.5/std::max(.001,len),0.,1.);
        point_gap(lerp3(a,b,hit.u),c,d,v);
    }
    const double wx=x.half_width>0?x.half_width:x.radius(hit.u);
    const double wy=y.half_width>0?y.half_width:y.radius(v);
    for (auto axis : {e,across,f,other}) {
        if (dot(axis,axis)<.5) continue;
        const double delta=dot(a+b-c-d,axis)*.5;
        const double span=.5*(std::abs(dot(b-a,axis))+std::abs(dot(d-c,axis)))+
                          wx*std::abs(dot(across,axis))+wy*std::abs(dot(other,axis));
        const double depth=span-std::abs(delta);
        if (depth<=0) return {};
        if (depth<hit.side) hit.side=depth,hit.normal=delta<0?-axis:axis;
    }
    const double dy=lerp3(x.a,x.b,hit.u).y-lerp3(y.a,y.b,v).y;
    const double thick=x.radius(hit.u)+y.radius(v);
    hit.lift=thick-dy;
    hit.below=thick+dy;
    return hit;
}
}  // namespace

double timber_lift(const LogBody& piece, const LogBody& support) {
    return contact(piece,support).lift;
}

std::vector<DVec3> rope_path(const Rope& r, const DVec3& hand, const LogBody& log) {
    std::vector<DVec3> p{hand};
    for (const Rope::Bend& b : r.bends) p.push_back(b.p);
    p.push_back(lerp3(log.a, log.b, r.at));
    return p;
}

HaulTick haul(const FieldWorld& w, const HaulRules& r, LogBody& log, Rope& rope, const DVec3& hand, double energy, bool wet,
              const std::vector<LogBody>& neighbours) {
    HaulTick out;
    constexpr int kSub = 4, kMost = 49;
    constexpr double dt = 1 / 60.0 / kSub;
    const double len = log.length(), strong = strength(r, energy);
    if (len < .05 || log.mass_kg <= 0) return out;
    const int samples = std::clamp((int)std::ceil(len / .3) + 1, 5, kMost);  // closer than the ground's own detail
    const DVec3 mid = lerp3(log.a, log.b, .5);
    const std::vector<Trunk> trunks = w.trunks(mid.x, mid.z, len / 2 + 2);
    const std::vector<Boulder> rocks = w.boulders(mid.x, mid.z, len / 2 + 3);
    const double slide = r.slide * (log.limbed ? 1 : r.crown_slide) * (wet ? r.wet_ground : 1);
    const double roll = log.limbed ? r.roll : slide;
    double moved = 0;
    auto keep_length = [&](DVec3& a, DVec3& b) {
        const DVec3 axis = b - a, fix = axis * ((1 - len / forge::length(axis)) / 2);
        a = a + fix;
        b = b - fix;
    };

    rope.tension_n = rope.slack_m = 0;
    for (int sub = 0; sub < kSub; ++sub) {
        // The ends carry half the mass each. Gravity first, then the rope.
        log.va.y -= r.gravity * dt;
        log.vb.y -= r.gravity * dt;
        if (rope.tied && rope.hand) {  // carried along at the hands, as far as they are strong enough
            const double u = rope.at, give = 2 * ((1 - u) * (1 - u) + u * u) / log.mass_kg * dt;  // speed per newton
            DVec3 want = (hand - lerp3(log.a, log.b, u)) * 9;
            if (const double s = forge::length(want); s > 2.5) want = want * (2.5 / s);
            DVec3 f = (want - lerp3(log.va, log.vb, u)) * (1 / give);
            const double up = std::clamp(f.y, 0.0, rope.lift_n);
            f.y = 0;
            if (const double s = forge::length(f); s > strong) f = f * (strong / s);
            rope.tension_n = forge::length(f);
            f.y = up;
            log.va = log.va + f * (2 * (1 - u) / log.mass_kg * dt);
            log.vb = log.vb + f * (2 * u / log.mass_kg * dt);
        } else if (rope.tied) {
            const DVec3 knot = lerp3(log.a, log.b, rope.at);
            route(w, rope, hand, knot);
            const std::vector<DVec3> path = rope_path(rope, hand, log);
            double run = 0, turned = 0;
            for (size_t i = 1; i < path.size(); ++i) {
                run += forge::length(path[i] - path[i - 1]);
                if (i + 1 < path.size())
                    turned += std::acos(std::clamp(dot(normalize(path[i] - path[i - 1]), normalize(path[i + 1] - path[i])), -1.0, 1.0));
            }
            const double stretch = run - rope.length;
            rope.slack_m = std::max(0.0, -stretch);
            if (stretch > 0) {
                const double held = strong * std::min(1.0, stretch / r.rope_stretch_m);  // in the hand
                const DVec3 pull = normalize(path[path.size() - 2] - knot) * (held * std::exp(-r.trunk_friction * turned) / log.mass_kg * dt);
                log.va = log.va + pull * (2 * (1 - rope.at));  // each end is half the mass
                log.vb = log.vb + pull * (2 * rope.at);
                rope.tension_n = held;
            }
        }
        const DVec3 a0 = log.a, b0 = log.b;
        DVec3 a = a0 + log.va * dt, b = b0 + log.vb * dt;
        double load[kMost] = {};
        for (int pass = 0; pass < 5; ++pass) {
            for (int i = 0; i < samples; ++i) {
                const double u = i / double(samples - 1);
                const DVec3 p = lerp3(a, b, u);
                const double deep = w.ground(p.x, p.z) + log.radius(u) - p.y;
                if (deep <= 0) continue;
                const DVec3 n = ground_normal(w, p.x, p.z);
                push(a, b, u, n * (deep * n.y * .6));
                load[i] += deep * n.y * .6;
            }
            for (const Trunk& t : trunks) {
                double u, v;
                const DVec3 foot{t.foot.x, t.foot.y - 1, t.foot.z}, top{t.foot.x, t.foot.y + t.height, t.foot.z};
                const double gap = segment_gap(a, b, foot, top, u, v);
                const double need = log.radius(u) + t.radius_at(v * (t.height + 1) - 1);
                if (gap >= need) continue;
                DVec3 n = flattened(lerp3(a, b, u) - lerp3(foot, top, v));
                n = forge::length(n) > 1e-6 ? normalize(n) : normalize(cross(b - a, DVec3{0, 1, 0}));
                push(a, b, u, n * (need - gap));
                out.caught = true;
                out.caught_on = t.key;
            }
            for (const Boulder& k : rocks) {
                double u;
                const double gap = point_gap(k.centre, a, b, u), need = log.radius(u) + k.radius;
                if (gap >= need || gap < 1e-6) continue;
                push(a, b, u, (lerp3(a, b, u) - k.centre) * ((need - gap) / gap));
                out.caught = true;
            }
            for (const auto& other : neighbours) {
                auto current=log;
                current.a=a;
                current.b=b;
                const auto hit=contact(current,other);
                if (hit.lift<=0 || hit.below<=0) continue;
                if (hit.lift<=hit.side && hit.lift<=hit.below) {
                    push(a,b,hit.u,{0,hit.lift,0});
                    load[int(std::round(hit.u*(samples-1)))]+=hit.lift;
                } else {
                    push(a,b,hit.u,hit.below<hit.side ? DVec3{0,-hit.below,0} : hit.normal*hit.side);
                    out.caught=true;
                }
            }
            keep_length(a, b);
        }
        // Friction: what each loaded point slid, along and across the log, is taken back up to its limit.
        const DVec3 axis = normalize(b - a);
        for (int i = 0; i < samples; ++i) {
            if (load[i] <= 0) continue;
            const double u = i / double(samples - 1);
            const DVec3 p = lerp3(a, b, u), n = ground_normal(w, p.x, p.z);
            DVec3 d = p - lerp3(a0, b0, u);
            d = d - n * dot(d, n);
            const DVec3 lengthways = axis * dot(d, axis), sideways = d - lengthways;
            auto back = [&](const DVec3& part, double mu) {
                const double l = forge::length(part);
                return l > 1e-12 ? part * (-std::min(1.0, mu * load[i] / l)) : DVec3{};
            };
            push(a, b, u, back(lengthways, slide) + back(sideways, roll));
        }
        keep_length(a, b);  // last, or the log would grow a little on every tick
        log.va = (a - a0) * (1 / dt);
        log.vb = (b - b0) * (1 / dt);
        for (DVec3* v : {&log.va, &log.vb})
            if (const double s = forge::length(*v); s > r.max_speed) *v = *v * (r.max_speed / s);
        log.a = a;
        log.b = b;
        moved = std::max(forge::length(log.va), forge::length(log.vb));
    }
    if (rope.tied && !rope.hand) out.pace = std::clamp(1 - rope.tension_n / strong, 0.0, 1.0);
    log.still_s = moved < r.rest_speed ? log.still_s + 1 / 60.0 : 0;
    out.at_rest = log.still_s >= r.rest_s;
    return out;
}

}  // namespace forge::play
