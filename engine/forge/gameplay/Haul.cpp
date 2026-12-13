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
    double side = 1e9, lift = -1e9, below = 0, u = 0, v = 0;
    DVec3 normal;
    bool end_face = false;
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
    // Project the four corners of each footprint. With a taper the two
    // long edges have different normals and the butt may touch by itself.
    const double xa=x.half_width>0?x.half_width:x.ra, xb=x.half_width>0?x.half_width:x.rb;
    const double ya=y.half_width>0?y.half_width:y.ra, yb=y.half_width>0?y.half_width:y.rb;
    auto overlaps = [&](const DVec3& axis, bool end) {
        if (dot(axis,axis)<.5) return true;
        const double sx=std::abs(dot(across,axis)), sy=std::abs(dot(other,axis));
        const double pa=dot(a,axis), pb=dot(b,axis), pc=dot(c,axis), pd=dot(d,axis);
        const double left=std::max(pa+xa*sx,pb+xb*sx)-std::min(pc-ya*sy,pd-yb*sy);
        const double right=std::max(pc+ya*sy,pd+yb*sy)-std::min(pa-xa*sx,pb-xb*sx);
        const double depth=std::min(left,right);
        if (depth<=0) return false;
        if (depth<hit.side) hit.side=depth,hit.normal=left<right?-axis:axis,hit.end_face=end;
        return true;
    };
    auto sides = [&](DVec3 axis,DVec3 side,double len,double taper) {
        if (taper==0) return overlaps(side,false);
        return overlaps(normalize(side*len+axis*taper),false) && overlaps(normalize(side*len-axis*taper),false);
    };
    if (!overlaps(e,true) || !overlaps(f,true) || !sides(e,across,length(b-a),xa-xb) ||
        !sides(f,other,length(d-c),ya-yb)) return {};
    const double dy=lerp3(x.a,x.b,hit.u).y-lerp3(y.a,y.b,v).y;
    const double thick=x.radius(hit.u)+y.radius(v);
    hit.v=v;
    hit.lift=thick-dy;
    hit.below=thick+dy;
    return hit;
}

// Two pieces of one load touch in up to five places: where their axes come closest, and at each end. One place
// is not enough, or tapered logs side by side would rock from butt to tip for ever.
constexpr int kPlaces = 5;
struct Meeting {
    double deep = 0, u = 0, v = 0;
    DVec3 way;  // out, for the first piece
};
Meeting meeting(const LogBody& x, const LogBody& y, int place) {
    Meeting m;
    if (x.half_width > 0 || y.half_width > 0) {  // flat timber bears on its faces
        if (place) return m;
        const Overlap hit = contact(x, y);
        if (hit.lift <= 0 || hit.below <= 0 || hit.side <= 0) return m;
        m.u = hit.u, m.v = hit.v;
        if (hit.side < std::min(hit.lift, hit.below)) m.way = hit.normal, m.deep = hit.side;
        else m.way = {0, hit.lift <= hit.below ? 1. : -1., 0}, m.deep = std::min(hit.lift, hit.below);
        return m;
    }
    switch (place) {
        case 0: segment_gap(x.a, x.b, y.a, y.b, m.u, m.v); break;
        case 1: m.u = 0, point_gap(x.a, y.a, y.b, m.v); break;
        case 2: m.u = 1, point_gap(x.b, y.a, y.b, m.v); break;
        case 3: m.v = 0, point_gap(y.a, x.a, x.b, m.u); break;
        default: m.v = 1, point_gap(y.b, x.a, x.b, m.u); break;
    }
    const DVec3 d = lerp3(x.a, x.b, m.u) - lerp3(y.a, y.b, m.v);
    const double gap = length(d);
    m.way = gap > 1e-6 ? d * (1 / gap) : DVec3{0, 1, 0};
    // The ends are flat: a log reaches its full radius only across its length.
    m.deep = x.radius(m.u) * length(cross(m.way, normalize(x.b - x.a))) + y.radius(m.v) * length(cross(m.way, normalize(y.b - y.a))) - gap;
    return m;
}

// Against a stump: up onto its flat top, or away from its side.
Meeting meeting(const LogBody& x, const Stump& s) {
    Meeting m;
    const DVec3 a = flattened(x.a), b = flattened(x.b), foot = flattened(s.foot), e = normalize(b - a);
    const double len = length(b - a);
    if (len < .05) return m;
    double u;
    const double gap = point_gap(foot, a, b, u);
    DVec3 n = gap > 1e-6 ? (lerp3(a, b, u) - foot) * (1 / gap) : DVec3{-e.z, 0, e.x};
    // The ends are flat, so only its width counts, not the way it points.
    const double wide = (x.half_width > 0 ? x.half_width : x.radius(u)) * length(cross(n, e)), side = s.radius + wide - gap;
    if (side <= 0) return m;
    double up = -1, over = u;
    const double chord = std::sqrt(std::max(0., s.radius * s.radius - gap * gap)) / len;
    for (double at : {u - chord, u, u + chord}) {  // the lowest part of it over the top
        at = std::clamp(at, 0., 1.);
        const double rise = s.foot.y + s.height + x.radius(at) - lerp3(x.a, x.b, at).y;
        if (rise > up) up = rise, over = at;
    }
    if (up <= 0) return m;
    if (up <= side) m.deep = up, m.u = over, m.way = {0, 1, 0};
    else m.deep = side, m.u = u, m.way = n;
    return m;
}
}  // namespace

double timber_lift(const LogBody& piece, const LogBody& support) {
    const Overlap box = contact(piece, support);
    if (box.lift < -1e8 || piece.half_width > 0 || support.half_width > 0) return box.lift;
    // Round on round: less when it lies to one side of the top.
    const DVec3 a = flattened(piece.a), b = flattened(piece.b), c = flattened(support.a), d = flattened(support.b);
    double lift = -1e9;
    for (int place = 0; place < kPlaces; ++place) {
        double u, v;
        switch (place) {
            case 0: segment_gap(a, b, c, d, u, v); break;
            case 1: u = 0, point_gap(a, c, d, v); break;
            case 2: u = 1, point_gap(b, c, d, v); break;
            case 3: v = 0, point_gap(c, a, b, u); break;
            default: v = 1, point_gap(d, a, b, u); break;
        }
        const double side = length(lerp3(a, b, u) - lerp3(c, d, v)), both = piece.radius(u) + support.radius(v);
        if (side < both) lift = std::max(lift, std::sqrt(both * both - side * side) - lerp3(piece.a, piece.b, u).y + lerp3(support.a, support.b, v).y);
    }
    return lift;
}

std::vector<DVec3> rope_path(const Rope& r, const DVec3& hand, const LogBody& log) {
    std::vector<DVec3> p{hand};
    for (const Rope::Bend& b : r.bends) p.push_back(b.p);
    p.push_back(lerp3(log.a, log.b, r.at));
    return p;
}

HaulTick haul(const FieldWorld& w, const HaulRules& r, LogBody& log, Rope& rope, const DVec3& hand, double energy, bool wet,
              const std::vector<LogBody>& neighbours) {
    std::vector<HaulPart> one{{&log, r.roll, neighbours}};
    std::vector<Knot> none;
    return haul_load(w, r, one, none, rope, 0, hand, energy, wet);
}

HaulTick haul_load(const FieldWorld& w, const HaulRules& r, std::vector<HaulPart>& parts, std::vector<Knot>& knots, Rope& rope, size_t tied,
                   const DVec3& hand, double energy, bool wet) {
    HaulTick out;
    constexpr int kSub = 4, kMost = 49;
    constexpr double dt = 1 / 60.0 / kSub, kEase = .0015, kSag = .0005;
    const double strong = strength(r, energy);
    struct Work {
        LogBody* log;
        const std::vector<LogBody>* neighbours;
        double len, slide, roll;
        int samples;
        std::vector<Trunk> trunks;
        std::vector<Boulder> rocks;
        std::vector<std::pair<Stump, double>> stumps;  // and how deep it already was in each
        DVec3 a0, b0, a, b;
        double load[kMost], sunk[kMost];  // per sample: what it carries, what was under ground before the tick
        double moved = 0;
        // Metres a point gives way per unit of push: each end is half the mass.
        double give(double u) const { return 2 * ((1 - u) * (1 - u) + u * u) / log->mass_kg; }
        void keep_length() {
            const DVec3 axis = b - a, fix = axis * ((1 - len / forge::length(axis)) / 2);
            a = a + fix;
            b = b - fix;
        }
    };
    std::vector<Work> all;
    for (const HaulPart& p : parts) {
        LogBody& log = *p.body;
        Work k;
        k.log = &log, k.neighbours = &p.neighbours, k.len = log.length();
        if (k.len < .05 || log.mass_kg <= 0) return out;
        k.samples = std::clamp((int)std::ceil(k.len / .3) + 1, 5, kMost);  // closer than the ground's own detail
        const DVec3 mid = lerp3(log.a, log.b, .5);
        k.trunks = w.trunks(mid.x, mid.z, k.len / 2 + 2);
        k.rocks = w.boulders(mid.x, mid.z, k.len / 2 + 3);
        for (const Stump& s : w.stumps(mid.x, mid.z, k.len / 2 + 2)) k.stumps.push_back({s, 0});
        k.slide = r.slide * (log.limbed ? 1 : r.crown_slide) * (wet ? r.wet_ground : 1);
        k.roll = log.limbed ? p.roll : k.slide;
        all.push_back(std::move(k));
    }
    if (tied >= all.size()) return out;
    struct Touch { size_t i, j; int place; double u = 0, v = 0, load = 0, old = 0; };  // one piece of the load against another
    std::vector<Touch> touches;
    for (size_t i = 0; i < all.size(); ++i)
        for (size_t j = i + 1; j < all.size(); ++j)
            for (int place = 0; place < kPlaces; ++place) touches.push_back({i, j, place});

    auto meet = [&](const Touch& t, const Work& x, const DVec3& xa, const DVec3& xb, const Work& y, const DVec3& ya, const DVec3& yb) {
        LogBody p = *x.log, q = *y.log;
        p.a = xa, p.b = xb, q.a = ya, q.b = yb;
        return meeting(p, q, t.place);
    };
    rope.tension_n = rope.slack_m = 0;
    for (Knot& k : knots) k.tension_n = 0;
    for (int sub = 0; sub < kSub; ++sub) {
        // The ends carry half the mass each. Gravity first, then the rope.
        for (Work& k : all) k.log->va.y -= r.gravity * dt, k.log->vb.y -= r.gravity * dt;
        LogBody& log = *all[tied].log;
        if (rope.tied && rope.hand) {  // carried along at the hands, as far as they are strong enough
            const double u = rope.at, give = all[tied].give(u) * dt;  // speed per newton
            DVec3 want = (hand - lerp3(log.a, log.b, u)) * 9;
            if (const double s = forge::length(want); s > 2.5) want = want * (2.5 / s);
            DVec3 f = (want - lerp3(log.va, log.vb, u)) * (1 / give);
            const double up = std::clamp(f.y, 0.0, rope.lift_n);
            f.y = 0;
            if (const double s = forge::length(f); s > strong) f = f * (strong / s);
            rope.tension_n += forge::length(f) / kSub;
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
                rope.tension_n += held / kSub;
            }
        }
        for (Work& k : all) {
            k.a0 = k.log->a, k.b0 = k.log->b;
            k.a = k.a0 + k.log->va * dt, k.b = k.b0 + k.log->vb * dt;
            std::fill(std::begin(k.load), std::end(k.load), 0.);
            int worst = 0;
            for (int i = 0; i < k.samples; ++i) {
                const double u = i / double(k.samples - 1);
                const DVec3 p = lerp3(k.a0, k.b0, u);
                k.sunk[i] = w.ground(p.x, p.z) + k.log->radius(u) - p.y - kSag;
                if (k.sunk[i] > k.sunk[worst]) worst = i;
            }
            if (k.sunk[worst] <= 0) continue;
            // A piece put down in the ground is raised out of it. It does not jump.
            const double u = worst / double(k.samples - 1);
            const DVec3 up{0, std::min(k.sunk[worst], kEase), 0};
            push(k.a0, k.b0, u, up);
            push(k.a, k.b, u, up);
            k.sunk[worst] -= up.y;
        }
        for (Work& k : all)
            for (auto& [s, old] : k.stumps) {  // as older camps left them
                LogBody now = *k.log;
                now.a = k.a0, now.b = k.b0;
                const Meeting m = meeting(now, s);
                const double ease = std::min(m.deep, kEase);
                old = std::max(0., m.deep - ease);
                if (m.deep <= 0) continue;
                push(k.a0, k.b0, m.u, m.way * ease);
                push(k.a, k.b, m.u, m.way * ease);
            }
        for (Touch& t : touches) {
            // What already overlapped, such as a piece just drawn in, comes apart slowly and without gaining speed.
            Work &x = all[t.i], &y = all[t.j];
            const Meeting m = meet(t, x, x.a0, x.b0, y, y.a0, y.b0);
            t.load = 0;
            if (m.deep <= 0) continue;
            const double ease = std::min(m.deep, kEase), gx = x.give(m.u), gy = y.give(m.v);
            for (auto [a, b] : {std::pair{&x.a0, &x.b0}, std::pair{&x.a, &x.b}}) push(*a, *b, m.u, m.way * (ease * gx / (gx + gy)));
            for (auto [a, b] : {std::pair{&y.a0, &y.b0}, std::pair{&y.a, &y.b}}) push(*a, *b, m.v, m.way * (-ease * gy / (gx + gy)));
        }
        for (Touch& t : touches) t.old = std::max(0., meet(t, all[t.i], all[t.i].a0, all[t.i].b0, all[t.j], all[t.j].a0, all[t.j].b0).deep);
        for (int pass = 0; pass < 5; ++pass) {
            for (Work& k : all) {
                auto at = [&](double u) -> double& { return k.load[(int)std::round(u * (k.samples - 1))]; };
                for (int i = 0; i < k.samples; ++i) {
                    const double u = i / double(k.samples - 1);
                    const DVec3 p = lerp3(k.a, k.b, u);
                    const double deep = w.ground(p.x, p.z) + k.log->radius(u) - p.y - std::max(0., k.sunk[i]);
                    if (deep <= 0) continue;
                    const DVec3 n = ground_normal(w, p.x, p.z);
                    push(k.a, k.b, u, n * (deep * n.y * .6));
                    k.load[i] += deep * n.y * .6;
                }
                for (const Trunk& t : k.trunks) {
                    double u, v;
                    const DVec3 foot{t.foot.x, t.foot.y - 1, t.foot.z}, top{t.foot.x, t.foot.y + t.height, t.foot.z};
                    const double gap = segment_gap(k.a, k.b, foot, top, u, v);
                    const double need = k.log->radius(u) + t.radius_at(v * (t.height + 1) - 1);
                    if (gap >= need) continue;
                    DVec3 n = flattened(lerp3(k.a, k.b, u) - lerp3(foot, top, v));
                    n = forge::length(n) > 1e-6 ? normalize(n) : normalize(cross(k.b - k.a, DVec3{0, 1, 0}));
                    push(k.a, k.b, u, n * (need - gap));
                    out.caught = true;
                    out.caught_on = t.key;
                }
                for (const auto& [s, old] : k.stumps) {
                    LogBody now = *k.log;
                    now.a = k.a, now.b = k.b;
                    const Meeting m = meeting(now, s);
                    if (m.deep <= old) continue;
                    push(k.a, k.b, m.u, m.way * (m.deep - old));
                    if (m.way.y > 0) at(m.u) += m.deep - old;
                    else out.caught = true;
                }
                for (const Boulder& q : k.rocks) {
                    double u;
                    const double gap = point_gap(q.centre, k.a, k.b, u), need = k.log->radius(u) + q.radius;
                    if (gap >= need || gap < 1e-6) continue;
                    push(k.a, k.b, u, (lerp3(k.a, k.b, u) - q.centre) * ((need - gap) / gap));
                    out.caught = true;
                }
                for (const auto& other : *k.neighbours) {
                    auto current = *k.log;
                    current.a = k.a;
                    current.b = k.b;
                    // A fresh crosscut leaves only the kerf between flat end
                    // faces. Test finite footprints before radial contact, or
                    // gravity makes the ends act like overlapping spheres.
                    const auto hit = contact(current, other);
                    if (hit.lift < -1e8) continue;
                    if (current.half_width <= 0 && other.half_width <= 0 && !hit.end_face) {
                        // Height at the closest point alone can miss contact
                        // at the broad end of a tapered log.
                        for (int place = 0; place < kPlaces; ++place) {
                            current.a = k.a, current.b = k.b;
                            const Meeting m = meeting(current, other, place);
                            if (m.deep <= 0) continue;
                            push(k.a, k.b, m.u, m.way * m.deep);
                            if (m.way.y > .3) at(m.u) += m.deep * m.way.y;
                            else out.caught = true;
                        }
                        continue;
                    }
                    if (hit.lift <= 0 || hit.below <= 0) continue;
                    if (hit.lift <= hit.side && hit.lift <= hit.below) {
                        push(k.a, k.b, hit.u, {0, hit.lift, 0});
                        at(hit.u) += hit.lift;
                    } else {
                        push(k.a, k.b, hit.u, hit.below < hit.side ? DVec3{0, -hit.below, 0} : hit.normal * hit.side);
                        out.caught = true;
                    }
                }
            }
            for (Touch& t : touches) {  // the load's own pieces share the correction by mass
                Work &x = all[t.i], &y = all[t.j];
                const Meeting m = meet(t, x, x.a, x.b, y, y.a, y.b);
                const double deep = m.deep - t.old;
                if (deep <= 0) continue;
                const double gx = x.give(m.u), gy = y.give(m.v);
                push(x.a, x.b, m.u, m.way * (deep * gx / (gx + gy)));
                push(y.a, y.b, m.v, m.way * (-deep * gy / (gx + gy)));
                t.u = m.u, t.v = m.v, t.load += deep * std::abs(m.way.y);
            }
            for (Knot& k : knots) {
                Work &x = all[k.a], &y = all[k.b];
                const DVec3 d = lerp3(y.a, y.b, k.ub) - lerp3(x.a, x.b, k.ua);
                const double gap = forge::length(d), over = gap - k.length;
                k.slack_m = std::max(0.0, -over);
                if (over <= 0 || gap < 1e-6) continue;
                const double gx = x.give(k.ua), gy = y.give(k.ub), take = std::min(over, 2 * kEase);
                push(x.a, x.b, k.ua, d * (take / gap * gx / (gx + gy)));
                push(y.a, y.b, k.ub, d * (-take / gap * gy / (gx + gy)));
                k.tension_n += take / (gx + gy) / (dt * dt) / kSub;
            }
            for (Work& k : all) k.keep_length();
        }
        // Friction: what each loaded point slid, along and across the log, is taken back up to its limit.
        for (Work& k : all) {
            const DVec3 axis = normalize(k.b - k.a);
            for (int i = 0; i < k.samples; ++i) {
                if (k.load[i] <= 0) continue;
                const double u = i / double(k.samples - 1);
                const DVec3 p = lerp3(k.a, k.b, u), n = ground_normal(w, p.x, p.z);
                DVec3 d = p - lerp3(k.a0, k.b0, u);
                d = d - n * dot(d, n);
                const DVec3 lengthways = axis * dot(d, axis), sideways = d - lengthways;
                auto back = [&](const DVec3& part, double mu) {
                    const double l = forge::length(part);
                    return l > 1e-12 ? part * (-std::min(1.0, mu * k.load[i] / l)) : DVec3{};
                };
                push(k.a, k.b, u, back(lengthways, k.slide) + back(sideways, k.roll));
            }
        }
        for (const Touch& t : touches) {  // a piece on top is carried along by the one below
            if (t.load <= 0) continue;
            Work &x = all[t.i], &y = all[t.j];
            const DVec3 d = flattened(lerp3(x.a, x.b, t.u) - lerp3(x.a0, x.b0, t.u) - lerp3(y.a, y.b, t.v) + lerp3(y.a0, y.b0, t.v));
            const double l = forge::length(d), gx = x.give(t.u), gy = y.give(t.v);
            if (l < 1e-12) continue;
            const DVec3 back = d * (-std::min(1.0, r.slide * t.load / l));
            push(x.a, x.b, t.u, back * (gx / (gx + gy)));
            push(y.a, y.b, t.v, back * (-gy / (gx + gy)));
        }
        for (Work& k : all) {
            k.keep_length();  // last, or the log would grow a little on every tick
            k.log->va = (k.a - k.a0) * (1 / dt);
            k.log->vb = (k.b - k.b0) * (1 / dt);
            for (DVec3* v : {&k.log->va, &k.log->vb})
                if (const double s = forge::length(*v); s > r.max_speed) *v = *v * (r.max_speed / s);
            k.log->a = k.a;
            k.log->b = k.b;
            k.moved = std::max(forge::length(k.log->va), forge::length(k.log->vb));
        }
    }
    if (rope.tied && !rope.hand) out.pace = std::clamp(1 - rope.tension_n / strong, 0.0, 1.0);
    out.at_rest = true;
    for (Work& k : all) {
        k.log->still_s = k.moved < r.rest_speed ? k.log->still_s + 1 / 60.0 : 0;
        out.at_rest &= k.log->still_s >= r.rest_s;
    }
    return out;
}

}  // namespace forge::play
