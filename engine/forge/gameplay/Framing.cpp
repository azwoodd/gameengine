#include "forge/gameplay/Framing.hpp"

#include <algorithm>
#include <cstdio>

namespace forge::play {

namespace {

double section_modulus(const Timber& t) {  // the weaker way round, so turning a beam is never needed to be safe
    const double a = t.a_mm * .001, b = t.b_mm * .001;
    return t.shape == Shape::QuarterRound ? .009*b*b*b : t.shape == Shape::HalfRound ? .0238*b*b*b : t.shape == Shape::Round ? kPi / 32 * b * b * b : a * b * b / 6;
}
double mass_of(const Timber& t, const FrameRules& r) { return (double)t.volume_cm3 * 1e-6 * r.density; }

double upright(const DVec3& a, const DVec3& b) { return rad2deg(std::acos(std::clamp(std::abs(normalize(b - a).y), 0.0, 1.0))); }

// A stake must still project above the ground. A long split needs a deeper
// socket. Use the stock length in both preview and analysis, even after rounding.
double socket_depth(const FrameRules& r, const Timber& t) {
    const double len = t.length_mm * .001;
    return std::min(.4 * len, r.plant_m + .10 * std::max(0., len - 4.5));
}

bool planted(const FieldWorld& w, const FrameRules& r, const Member& m) {
    const DVec3 a = metres(m.a), b = metres(m.b);
    const DVec3 low = a.y < b.y ? a : b;
    return upright(a, b) <= r.upright_deg && low.y <= w.ground(low.x, low.z) - socket_depth(r, m.timber) * .5;
}

std::vector<Contact> touches(const FieldWorld& w, const FrameRules& r, const std::vector<Member>& all, const Member& m, bool fixed) {
    std::vector<Contact> c;
    const DVec3 a = metres(m.a), b = metres(m.b);
    const double half = half_thickness(m.timber), len = length(b - a);
    if (planted(w, r, m)) {
        const double u = a.y < b.y ? 0 : 1;
        c.push_back({Holds::Planted, 0, u, 0, lerp3(a, b, u)});
    } else {
        for (int i = 0; i <= 8; ++i) {
            const double u = i / 8.0;
            const DVec3 p = lerp3(a, b, u);
            if (p.y - half - w.ground(p.x, p.z) <= r.ground_m) c.push_back({Holds::Ground, 0, u, 0, p});
        }
    }
    const DVec3 mid = lerp3(a, b, .5);
    for (const Boulder& k : w.boulders(mid.x, mid.z, len / 2 + 4)) {
        double u;
        if (point_gap(k.centre, a, b, u) <= k.radius + half + r.ground_m && lerp3(a, b, u).y > k.centre.y)
            c.push_back({Holds::Rock, k.key, u, 0, lerp3(a, b, u)});
    }
    for (const Trunk& t : w.trunks(mid.x, mid.z, len / 2 + 2)) {
        double u, v;
        const double gap = segment_gap(a, b, t.foot, t.foot + DVec3{0, t.height, 0}, u, v);
        if (gap <= half + t.radius_at(v * t.height) + r.joint_m) c.push_back({Holds::Tree, t.key, u, v, lerp3(a, b, u)});
    }
    for (const Member& o : all) {
        if (o.id == m.id) continue;
        double u, v;
        // Planks can meet on their wide edge. Allow a small aiming gap on
        // hand-fastened joints, without changing where loose timber balances.
        const auto extent=[](const Timber& t) {
            return t.shape==Shape::Sawn ? std::max(t.a_mm,t.b_mm)*.0005 : half_thickness(t);
        };
        const double reach=fixed ? extent(m.timber)+extent(o.timber)+.10 : half+half_thickness(o.timber)+r.joint_m;
        if (segment_gap(a, b, metres(o.a), metres(o.b), u, v) <= reach)
            c.push_back({Holds::Member, o.id, u, v, lerp3(a, b, u)});
    }
    return c;
}

// What turns a piece at x (0..1) under its own weight and point loads, in kg times its length. On one support
// it is held like a bracket.
double moment_at(double own, const std::vector<std::pair<double, double>>& loads, double lo, double hi, double x) {
    double moment = 0;
    const bool bracket = hi - lo < 1e-6;
    const double span = std::max(1e-6, hi - lo);
    auto add = [&](double at, double kg) {
        if (bracket) {
            moment += x > lo ? kg * std::max(0., at - x) : kg * std::max(0., x - at);
            return;
        }
        const double right = kg * (at - lo) / span;
        moment += (kg - right) * std::max(0., x - lo) + right * std::max(0., x - hi) - kg * std::max(0., x - at);
    };
    for (int k = 0; k < 8; ++k) add((k + .5) / 8, own / 8);
    for (auto [at, kg] : loads) add(at, kg);
    return std::abs(moment);
}

// A begun cut leaves a thinner section: it bends with the square of what is left and bears with what is left.
double notch_strain(const Member& m, const FrameRules& r, const Notch& k, double moment_kg, double load_kg) {
    const DVec3 d = metres(m.b) - metres(m.a);
    const double up = std::abs(normalize(d).y), left = std::max(.02, 1 - k.done * .001);
    const double across = length(d) * std::sqrt(std::max(0., 1 - up * up));
    const double area = m.timber.volume_cm3 * 1e-3 / std::max(1, m.timber.length_mm);
    return r.gravity / r.stress_pa * (moment_kg * across / (section_modulus(m.timber) * left * left) + load_kg * up / (std::max(1e-6, area) * left));
}

// Bending of a beam on its two outermost supports under its own weight and point loads (kg at 0..1).
double bending(const Member& m, const FrameRules& r, double own, const std::vector<std::pair<double, double>>& loads, double lo, double hi) {
    const double len = length(metres(m.b) - metres(m.a)) * std::sin(std::acos(std::clamp(std::abs(normalize(metres(m.b) - metres(m.a)).y), 0.0, 1.0)));
    const double span = std::max(1e-6, hi - lo);
    double worst = 0;
    for (int i = 0; i <= 16; ++i) {
        const double x = i / 16.0;
        double moment = 0;  // everything on the far side of x, about x, with the reactions
        auto add = [&](double at, double kg) {
            const double right = kg * (at - lo) / span, left = kg - right;
            double mo = -kg * std::max(0.0, x - at);
            mo += left * std::max(0.0, x - lo) + right * std::max(0.0, x - hi);
            moment += mo;
        };
        for (int k = 0; k < 8; ++k) add((k + .5) / 8, own / 8);
        for (auto [at, kg] : loads) add(at, kg);
        worst = std::max(worst, std::abs(moment) * len * r.gravity);
    }
    return worst / (section_modulus(m.timber) * r.stress_pa);
}

}  // namespace

double half_thickness(const Timber& t) {
    return (t.shape == Shape::HalfRound || t.shape == Shape::QuarterRound) ? (t.a_mm + t.b_mm) * .000125 : t.shape == Shape::Round ? (t.a_mm + t.b_mm) * .00025 : t.b_mm * .0005;
}

std::vector<Standing> analyse(const FieldWorld& w, const FrameRules& r, const std::vector<Member>& m, const Fastenings& fixed) {
    std::vector<Standing> s(m.size());
    std::map<uint64_t, size_t> index;
    for (size_t i = 0; i < m.size(); ++i) index[m[i].id] = i;
    for (size_t i = 0; i < m.size(); ++i) s[i].id = m[i].id, s[i].contacts = touches(w, r, m, m[i], fixed.contains(m[i].id));

    // Rounds outward from the ground. A member joins in round n on supports from earlier rounds only.
    std::vector<size_t> order;
    for (int rank = 0; rank <= (int)m.size(); ++rank) {
        std::vector<size_t> now;
        for (size_t i = 0; i < m.size(); ++i) {
            if (s[i].stands) continue;
            std::vector<Contact> good;
            for (const Contact& c : s[i].contacts)
                if (c.on != Holds::Member || (s[index.at(c.with)].stands &&
                    (!fixed.contains(m[i].id) || fixed.at(m[i].id).empty() ||
                     fixed.at(m[i].id).contains(uint32_t(c.with))))) good.push_back(c);
            if (good.empty()) continue;
            auto [lo, hi] = std::minmax_element(good.begin(), good.end(), [](const Contact& x, const Contact& y) { return x.u < y.u; });
            const bool post = std::any_of(good.begin(), good.end(), [](const Contact& c) { return c.on == Holds::Planted; });
            const bool attached=fixed.contains(m[i].id) && std::any_of(good.begin(),good.end(),
                [](const Contact& c){return c.on==Holds::Member;});
            if (!post && !attached && !(hi->u - lo->u >= r.spread && lo->u <= .5 && hi->u >= .5)) continue;
            s[i].held_by = good;
            s[i].rank = rank;
            now.push_back(i);
        }
        if (now.empty()) break;
        for (size_t i : now) s[i].stands = true, order.push_back(i);
    }

    // Propagate loads back down the support graph, including intermediate posts.
    std::vector<std::vector<std::pair<double, double>>> on(m.size());
    for (auto it = order.rbegin(); it != order.rend(); ++it) {
        const size_t i = *it;
        const double own = mass_of(m[i].timber, r);
        double total = own, turn = own * .5;
        for (auto [at, kg] : on[i]) total += kg, turn += at * kg;
        s[i].load_kg = total;
        s[i].balance = turn / total;
        // Begun cuts. `person` also counts one standing at the cut, which a plan should allow for.
        auto weaken = [&](double start, double width, double mass, const std::vector<std::pair<double, double>>& loads, double lo, double hi) {
            double person = 0;
            for (const Notch& k : m[i].cuts) {
                const double u = double(k.at) / std::max(1, m[i].timber.length_mm), x = (u - start) / width;
                if (x < 0 || x > 1) continue;
                const double now = notch_strain(m[i], r, k, moment_at(mass, loads, lo, hi, x) * width, total);
                if (now > s[i].cut_strain) s[i].cut_strain = now, s[i].cut_at = k.at;
                auto more = loads;
                more.push_back({hi - lo < 1e-6 ? x : std::clamp(x, lo, hi), r.extra_kg});
                person = std::max(person, notch_strain(m[i], r, k, moment_at(mass, more, lo, hi, x) * width, total));
            }
            return person;
        };
        const Contact *lo = &s[i].held_by[0], *hi = lo;
        for (const Contact& c : s[i].held_by) {
            if (c.u < lo->u) lo = &c;
            if (c.u > hi->u) hi = &c;
        }
        auto give = [&](const Contact& c, double kg) {
            if (c.on == Holds::Member) on[index.at(c.with)].push_back({c.v, kg});
        };
        // Model consecutive timber bearings as simply supported bays. Split the
        // uniform self weight at each interior post, and apply each incoming
        // point load once. Keep end overhangs in the first and last bay.
        const auto& contacts=s[i].held_by;
        if (contacts.size()>2 && std::all_of(contacts.begin(),contacts.end(),
                [](const Contact& c){return c.on==Holds::Member;})) {
            auto supports=contacts;
            std::sort(supports.begin(),supports.end(),[](const Contact& a,const Contact& b){return a.u<b.u;});
            std::vector<double> reactions(supports.size());
            double worst=0;
            bool balanced=true;
            for (size_t j=1;j<supports.size();++j) {
                const double a=supports[j-1].u,b=supports[j].u;
                if (b-a<1e-6) { balanced=false; break; }
                const double start=j==1?0.:a, end=j+1==supports.size()?1.:b;
                const double width=end-start, mass=own*width;
                double load=mass, moment=mass*((start+end)*.5-a);
                std::vector<std::pair<double,double>> local;
                for (auto [u,kg]:on[i]) {
                    if (u<start || (u>=end && j+1<supports.size())) continue;
                    local.emplace_back((u-start)/width,kg);
                    load+=kg;
                    moment+=kg*(u-a);
                }
                const double right=moment/(b-a);
                reactions[j-1]+=load-right;
                reactions[j]+=right;
                worst=std::max(worst,weaken(start,width,mass,local,(a-start)/width,(b-start)/width));
                // The preview person tests each bay separately, never adding
                // a permanent occupant to the actual post loads.
                local.emplace_back(((a+b)*.5-start)/width,r.extra_kg);
                worst=std::max(worst,width*bending(m[i],r,mass,local,(a-start)/width,(b-start)/width));
            }
            // Coincident bearings and uplift need a different model. Retain
            // the previous outer-span estimate rather than inventing tension.
            if (balanced && *std::min_element(reactions.begin(),reactions.end())>=0) {
                for (size_t j=0;j<supports.size();++j) give(supports[j],reactions[j]);
                s[i].strain=worst;
                continue;
            }
        }
        s[i].cut_strain = 0;
        const double weak = weaken(0, 1, own, on[i], lo->u, hi->u);
        if (hi->u - lo->u < 1e-6) {
            give(*lo, total);
            s[i].strain = weak;
        } else {
            const double right = std::clamp((turn - total * lo->u) / (hi->u - lo->u), 0.0, total);
            give(*hi, right);
            give(*lo, total - right);
            auto loads = on[i];
            loads.push_back({(lo->u + hi->u) / 2, r.extra_kg});
            s[i].strain = std::max(weak, bending(m[i], r, own, loads, lo->u, hi->u));
        }
    }
    return s;
}

std::vector<uint32_t> would_fall(const FieldWorld& w, const FrameRules& r, const std::vector<Member>& m, uint32_t id, const Fastenings& fixed) {
    std::vector<uint32_t> already, out;
    for (const Standing& s : analyse(w, r, m, fixed))
        if (!s.stands) already.push_back(s.id);
    std::vector<Member> rest = m;
    std::erase_if(rest, [&](const Member& x) { return x.id == id; });
    for (const Standing& s : analyse(w, r, rest, fixed))
        if (!s.stands && std::find(already.begin(), already.end(), s.id) == already.end()) out.push_back(s.id);
    return out;
}

Placement propose(const FieldWorld& w, const FrameRules& r, const std::vector<Member>& m, const Timber& t,
                  const DVec3& at, const DVec3& want, bool snap, bool manual, Fastenings fixed) {
    Placement out;
    const double len = t.length_mm * .001, half = half_thickness(t);
    auto no = [&](std::string why) {
        out.fits = false;
        out.why = std::move(why);
        return out;
    };
    if (length(want) < 1e-6 || !std::isfinite(length(want) + length(at))) return no("Point the piece somewhere");
    DVec3 dir = normalize(want), a = at;
    const bool post = rad2deg(std::acos(std::clamp(std::abs(dir.y), 0.0, 1.0))) <= r.upright_deg;
    if (post && dir.y < 0) dir = -dir;

    // The sideways shift that lays this piece against an upright of a given radius instead of through it.
    const DVec3 across = post ? DVec3{1, 0, 0} : normalize(cross(dir, DVec3{0, 1, 0}));
    auto beside = [&](const DVec3& p, const DVec3& centre, double radius) {
        const double off = dot(flattened(p - centre), across);
        return across * ((off < 0 ? -1 : 1) * (radius + half) - off);
    };
    // Where an axis may sit to touch something near `p`: beside or on top of a member, against a trunk, on
    // the ground. The nearest wins, and a member's end wins over its middle when both are in range.
    auto near = [&](const DVec3& p, DVec3& to) {
        double best = r.snap_m;
        bool found = false;
        for (const Member& o : m) {
            double u;
            const DVec3 oa = metres(o.a), ob = metres(o.b);
            double d = point_gap(p, oa, ob, u);
            const double ol = length(ob - oa);
            if (u * ol < .15) u = 0;
            if ((1 - u) * ol < .15) u = 1;
            const DVec3 q = lerp3(oa, ob, u);
            if (d >= best) continue;
            best = d;
            found = true;
            // Rest on top of a level piece or a post head, and lash to the side of an upright one.
            const double gap = half + half_thickness(o.timber);
            const bool standing = upright(oa, ob) <= r.upright_deg;
            const bool head = standing && (oa.y > ob.y ? u < .01 : u > .99);
            if (!standing || head) to = q + DVec3{0, head ? half : gap, 0};
            else to = p + beside(p, q, half_thickness(o.timber));
        }
        for (const Trunk& k : w.trunks(p.x, p.z, 2)) {
            const double h = p.y - k.foot.y, d = std::abs(flat_length(p - k.foot) - k.radius_at(h) - half);
            if (h < 0 || h > k.bole || d >= best) continue;
            best = d;
            found = true;
            to = p + beside(p, k.foot, k.radius_at(h));
        }
        if (!found)
            if (const double g = w.ground(p.x, p.z) + half; std::abs(p.y - g) < best) to = {p.x, g, p.z}, found = true;
        return found;
    };
    const double depth = socket_depth(r, t);
    if (post && (!manual || at.y<=w.ground(a.x,a.z)+.025)) {
        if (snap)  // a post set under a beam lines up with it
            for (const Member& o : m) {
                double u;
                const DVec3 oa = flattened(metres(o.a)), ob = flattened(metres(o.b));
                if (upright(metres(o.a), metres(o.b)) <= r.upright_deg || point_gap(flattened(a), oa, ob, u) >= r.snap_m) continue;
                const DVec3 q = lerp3(metres(o.a), metres(o.b), u);
                a = q;
                break;
            }
        a.y = w.ground(a.x, a.z) - depth;
    } else if (snap) {
        DVec3 to;
        if (near(a, to)) a = to;
        // Swing the far end onto a support, keeping the length. The support may be short of the end.
        DVec3 b = a + dir * len;
        if (near(b, to) && length(to - a) > len * .5) dir = normalize(to - a);
    }
    const DVec3 b = a + dir * len;
    out.a = spot(a);
    out.b = spot(b);

    Member piece{0, t, out.a, out.b, 0};
    for (const Member& o : m) {
        const DVec3 oa = metres(o.a), ob = metres(o.b);
        double u, v;
        const bool parallel = std::abs(dot(dir, normalize(ob - oa))) > .985;
        const double gap = segment_gap(a, b, oa, ob, u, v);
        if (o.timber.id == t.id) return no("That piece is already built in");
        // Two parallel pieces may lie side by side. They may not share the same space.
        if (parallel && gap < (half + half_thickness(o.timber)) * .6) {
            double lo = dot(oa - a, dir), hi = dot(ob - a, dir);
            if (lo > hi) std::swap(lo, hi);
            if (std::min(hi, len) - std::max(lo, 0.0) > .15) return no("Another piece is already there");
        }
    }
    for (int i = 0; i <= 12; ++i) {
        const double u = i / 12.0;
        const DVec3 p = lerp3(a, b, u);
        if (post && u * len * dir.y < depth + .3) continue;
        if (p.y + half < w.ground(p.x, p.z) - r.bury_m + half) return no("The ground is in the way");
    }
    const DVec3 mid = lerp3(a, b, .5);
    if (w.habitat(a.x, a.z).water >= kDryLimit && post) return no("Choose dry ground");
    for (const Trunk& k : w.trunks(mid.x, mid.z, len / 2 + 2)) {
        double u, v;
        const double gap = segment_gap(a, b, k.foot, k.foot + DVec3{0, k.height, 0}, u, v);
        if (gap < k.radius_at(v * k.height) + half * .5) return no("A tree is in the way");
    }
    for (const Boulder& k : w.boulders(mid.x, mid.z, len / 2 + 4)) {
        double u;
        if (point_gap(k.centre, a, b, u) < k.radius + half * .3 - .05) return no("A rock is in the way");
    }
    if ((int)m.size() >= r.max_members) return no("This frame is as large as it can be");

    std::vector<Member> with = m;
    with.push_back(piece);
    if (manual) fixed.try_emplace(0); // prospective fastener, not a free-floating support
    const std::vector<Standing> s = analyse(w, r, with, fixed);
    out.joints = s.back().contacts;
    for (const Contact& c : out.joints)
        if (c.on == Holds::Member || c.on == Holds::Tree) out.cord += r.cord_per_joint;
    if (!s.back().stands) {
        if (manual) {
            out.provisional=true;
            out.cord=0;
            out.fits=true;
            return out;
        }
        if (post) return no("The base needs firm ground. Move the post");
        const bool any = !s.back().contacts.empty();
        return no(any ? "It would tip over. Give it a second support" : "Nothing holds it up");
    }
    for (const Standing& x : s)
        if (x.strain > out.strain) out.strain = x.strain, out.weakest = x.id;
    // The engineering check includes an adult standing on every span.
    // A decorative rail need not support that test load.
    if (!manual && out.strain > 1) return no(out.weakest ? "The piece below cannot carry that" : "Too long and thin to carry a load. Add a post");
    out.fits = true;
    return out;
}

}  // namespace forge::play
