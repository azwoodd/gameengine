#include "forge/gameplay/Carpentry.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <tuple>

#include "forge/geo/Hash.hpp"

namespace forge::play {

namespace {

constexpr int32_t kLongest = 30'000, kWidest = 5'000, kMostMembers = 10'000;
constexpr int64_t kMostStem = 10'000'000'000;  // cm3; 10,000 m3, far above any tree

int64_t isqrt(int64_t v) {
    if (v <= 0) return 0;
    int64_t r = (int64_t)std::sqrt((double)v);
    while (r * r > v) --r;
    while ((r + 1) * (r + 1) <= v) ++r;
    return r;
}
constexpr int32_t ceil_div(int64_t a, int64_t b) { return (int32_t)((a + b - 1) / b); }
constexpr int64_t box_cm3(int64_t l, int64_t w, int64_t t) { return l * w * t / 1000; }

bool rules_ok(const SawRules& r) {
    const bool spare = (r.spare_width_mm == 0 && r.spare_thickness_mm == 0) ||
                       (r.spare_thickness_mm > 0 && r.spare_thickness_mm <= r.spare_width_mm && r.spare_width_mm <= kWidest);
    return spare && r.kerf_mm >= 0 && r.kerf_mm <= 50 && r.bark_mm >= 0 && r.bark_mm <= 200 && r.min_log_mm > 0 &&
           r.min_log_mm <= kLongest && r.min_small_mm > 0 && r.min_small_mm <= kWidest && r.min_offcut_mm > 0 && r.min_offcut_mm <= kLongest;
}

// ---- sawing ----

struct Lane {
    int32_t x_half, width, used;  // used: end of the last piece along the length
    int32_t next(int32_t kerf) const { return used ? used + kerf : 0; }
};
struct Layer {
    int32_t y_half, thickness, room, used = 0;  // room: width inside the circle; used: width taken by lanes
    std::vector<Lane> lanes;
    int32_t next(int32_t kerf) const { return used ? used + kerf : 0; }
};
struct Open {
    uint32_t stock;
    int32_t length;
    int64_t circle;             // usable small-end diameter; 0 for a sawn piece, which has one fixed layer
    int32_t above = 0, below = 0;  // extent of the layers from the centre, half millimetres
    std::vector<Layer> layers;
};
struct Bench {  // copied for every attempt, so a member that does not fit leaves no trace
    std::vector<Open> open;
    std::vector<int32_t> opened;  // per stock piece: index into open, or -1
    std::vector<Cut> parts;
};

Open open_up(const std::vector<Timber>& stock, uint32_t i, const SawRules& r) {
    const Timber& t = stock[i];
    Open o{i, t.length_mm, t.shape == Shape::Round ? t.b_mm - 2 * r.bark_mm : 0, 0, 0, {}};
    if (t.shape == Shape::Sawn) o.layers.push_back({-t.b_mm, t.b_mm, t.a_mm, 0, {}});
    return o;
}

// The next layer goes on the side with less on it. Its outer face decides how wide it can be.
bool next_layer(const Open& o, int32_t thickness, int32_t width, int32_t kerf, Layer& out) {
    if (!o.circle) return false;
    const bool up = o.above <= o.below;
    const int32_t from = o.layers.empty() ? -thickness : (up ? o.above : o.below) + 2 * kerf;
    const int32_t far = o.layers.empty() ? thickness : from + 2 * thickness;
    const int32_t room = (int32_t)isqrt(o.circle * o.circle - (int64_t)far * far);
    if (far >= o.circle || room < width) return false;
    out = {o.layers.empty() || up ? from : -far, thickness, room, 0, {}};
    return true;
}
void add_layer(Open& o, const Layer& l) {
    o.above = std::max(o.above, l.y_half + 2 * l.thickness);
    o.below = std::max(o.below, -l.y_half);
    o.layers.push_back(l);
}
Lane& add_lane(Layer& l, int32_t width, int32_t kerf) {
    const int32_t at = l.next(kerf);
    l.lanes.push_back({-l.room + 2 * at, width, 0});
    l.used = at + width;
    return l.lanes.back();
}

class Sawyer {
public:
    Sawyer(const SawRules& r, const std::vector<Timber>& stock, const std::vector<char>& usable) : r_(r), stock_(stock), usable_(usable) {
        bench.opened.assign(stock.size(), -1);
    }
    Bench bench;

    bool place(int32_t length, const Part& p, uint32_t part, uint32_t member, uint32_t segment) {
        // Lower keys win. Class: 0 sawn offcuts, 1 open lanes, 2 open layers, 3 new layers, 4 new logs.
        using Key = std::tuple<int, int64_t, int64_t, uint32_t, int32_t, int32_t>;  // ..., stock, layer, lane
        constexpr int32_t kNew = INT32_MAX;
        Key best{9, 0, 0, 0, 0, 0};
        const int32_t w = p.width_mm, t = p.thickness_mm, kerf = r_.kerf_mm;
        for (uint32_t i = 0; i < stock_.size(); ++i) {
            if (!usable_[i] || stock_[i].length_mm < length) continue;
            const bool fresh = bench.opened[i] < 0, sawn = stock_[i].shape == Shape::Sawn;
            const Open made = fresh ? open_up(stock_, i, r_) : Open{};
            const Open& o = fresh ? made : bench.open[(size_t)bench.opened[i]];
            for (int32_t y = 0; y < (int32_t)o.layers.size(); ++y) {
                const Layer& l = o.layers[(size_t)y];
                if (l.thickness != t) continue;
                for (int32_t x = 0; x < (int32_t)l.lanes.size(); ++x) {
                    const int32_t end = l.lanes[(size_t)x].next(kerf) + length;
                    if (l.lanes[(size_t)x].width == w && end <= o.length) best = std::min(best, Key{sawn ? 0 : 1, 0, o.length - end, i, y, x});
                }
                if (l.next(kerf) + w <= l.room)
                    best = std::min(best, Key{sawn ? 0 : 2, sawn ? l.room - l.next(kerf) - w : 0, o.length - length, i, y, kNew});
            }
            if (Layer l; !sawn && next_layer(o, t, w, kerf, l))
                best = std::min(best, fresh ? Key{4, o.length, o.circle, i, kNew, kNew} : Key{3, 0, o.length - length, i, kNew, kNew});
        }
        const auto [cls, a, b, i, y, x] = best;
        if (cls == 9) return false;
        if (bench.opened[i] < 0) {
            bench.opened[i] = (int32_t)bench.open.size();
            bench.open.push_back(open_up(stock_, i, r_));
        }
        Open& o = bench.open[(size_t)bench.opened[i]];
        if (y == kNew) {
            Layer l;
            next_layer(o, t, w, kerf, l);
            add_layer(o, l);
        }
        Layer& l = y == kNew ? o.layers.back() : o.layers[(size_t)y];
        Lane& lane = x == kNew ? add_lane(l, w, kerf) : l.lanes[(size_t)x];
        const int32_t start = lane.next(kerf);
        lane.used = start + length;
        bench.parts.push_back({(uint32_t)bench.opened[i], part, member, segment, length, w, t, box_cm3(length, w, t), start, lane.x_half, l.y_half});
        return true;
    }

private:
    const SawRules& r_;
    const std::vector<Timber>& stock_;
    const std::vector<char>& usable_;
};

}  // namespace

const char* role_name(Role r) {
    switch (r) {
        case Role::Sill: return "sill";
        case Role::Joist: return "joist";
        case Role::Post: return "post";
        case Role::Plate: return "plate";
        case Role::GablePost: return "gable_post";
        case Role::Ridge: return "ridge";
        case Role::Rafter: return "rafter";
        case Role::FloorBoard: return "floor_board";
        case Role::RoofBoard: return "roof_board";
        case Role::WallBoard: return "wall_board";
        case Role::GableBoard: return "gable_board";
    }
    return "unknown";
}

StemCut buck_stem(const eco::TreeDimensions& d, const TimberRules& r, const std::vector<int32_t>& lengths_mm) {
    if (lengths_mm.empty()) return cut_stem(d, r);
    StemCut out = cut_stem(d, r);  // the live total; its pieces are replaced below
    out.pieces.clear();
    out.waste_cm3 = out.total_cm3;
    const int64_t H = d.height_mm, cut = r.cut_height_mm;
    if (!out.total_cm3) return out;
    const int64_t d_cut = (int64_t)d.dbh_mm * (H - cut) / (H - 1300);  // the taper of cut_stem()
    auto diameter = [&](int64_t z) { return (int32_t)(d_cut * (H - z) / (H - cut)); };
    if (d_cut <= r.top_diameter_mm) return out;
    const int64_t z_top = H - (int64_t)r.top_diameter_mm * (H - cut) / d_cut;
    std::vector<Piece> pieces;
    int64_t z = cut, sum = 0;
    for (size_t i = 0; i < lengths_mm.size() || z_top - z >= r.min_piece_mm; ++i) {
        const bool chosen = i < lengths_mm.size();
        const int64_t len = chosen ? lengths_mm[i] : std::min<int64_t>(r.piece_length_mm, z_top - z);
        if (chosen && (len < r.min_piece_mm || len > z_top - z)) return out;
        Piece p;
        p.index = (int32_t)i;
        p.length_mm = (int32_t)len;
        p.large_mm = diameter(z);
        p.small_mm = diameter(z + len);
        p.volume_cm3 = frustum_cm3(len, p.large_mm, p.small_mm);
        sum += p.volume_cm3;
        pieces.push_back(p);
        z += len;
    }
    out.pieces = std::move(pieces);
    out.waste_cm3 = out.total_cm3 - sum;
    return out;
}

bool check_bill(const Bill& b, const SawRules& r, std::string& err) {
    auto bad = [&](const char* why) { err = why; return false; };
    if (!rules_ok(r)) return bad("saw rules outside their limits");
    if (b.empty() || b.size() > 1000) return bad("a bill needs 1 to 1000 lines");
    int64_t members = 0;
    for (const Part& p : b) {
        if (p.role < Role::Sill || p.role > Role::GableBoard) return bad("unknown role");
        if (p.count < 1 || (members += p.count) > kMostMembers) return bad("member count outside its limits");
        if (p.length_mm < 1 || p.length_mm > kLongest) return bad("member length outside its limits");
        if (p.thickness_mm < 1 || p.thickness_mm > p.width_mm || p.width_mm > kWidest) return bad("member section outside its limits");
        const bool scarf = p.joint == Joint::Scarf;
        if (p.joint > Joint::Scarf || (scarf ? p.overlap_mm < 1 || p.overlap_mm >= p.length_mm : p.overlap_mm != 0)) return bad("joint and overlap do not match");
        if (p.joint == Joint::None && !p.supports.empty()) return bad("a continuous member has no joints");
        int32_t last = 0;
        for (int32_t s : p.supports) {
            if (s <= last || s >= p.length_mm) return bad("supports must rise inside the member");
            last = s;
        }
    }
    return true;
}

std::vector<Segment> segments(const Part& p, int32_t longest_mm) {
    const int32_t before = p.overlap_mm / 2, after = p.overlap_mm - before;  // of the support
    std::vector<Segment> out;
    int32_t from = 0;
    while (p.length_mm - from > longest_mm) {  // reach as far as one piece can
        int32_t at = -1;
        for (int32_t s : p.supports)
            if (p.joint != Joint::None && s - before > from && s + after < p.length_mm && s + after - from <= longest_mm) at = s;
        if (at < 0) return {};
        out.push_back({from, at + after});
        from = at - before;
    }
    out.push_back({from, p.length_mm});
    return out;
}

Bill shelter_bill(const Shelter& s, std::string& err) {
    auto within = [](int32_t v, int32_t lo, int32_t hi) { return v >= lo && v <= hi; };
    auto bad = [&](const char* why) { err = why; return Bill{}; };
    err.clear();
    if (!within(s.side_mm, 1500, 12000)) return bad("side must be 1.5 to 12 m");
    if (!within(s.frame_mm, 50, 400)) return bad("frame section must be 50 to 400 mm");
    if (!within(s.wall_mm, 2 * s.frame_mm + 1000, 6000)) return bad("wall height must leave at least 1 m between sill and plate, up to 6 m");
    if (!within(s.door_mm, 400, s.side_mm - 4 * s.frame_mm)) return bad("the doorway does not fit between the corner posts");
    if (!within(s.rib_thickness_mm, 10, s.rib_width_mm) || !within(s.rib_width_mm, 10, 400)) return bad("rib section outside its limits");
    if (!within(s.spacing_mm, 100, 2000) || !within(s.bay_mm, 500, 4000)) return bad("spacing outside its limits");
    if (!within(s.rise_mm, s.rib_width_mm + 100, s.side_mm) || !within(s.eaves_mm, 0, 2000)) return bad("roof outside its limits");
    if (!within(s.board_thickness_mm, 5, s.board_width_mm) || !within(s.board_width_mm, 20, 600)) return bad("board section outside its limits");
    if (!within(s.scarf_mm, 2, s.side_mm / 4)) return bad("scarf outside its limits");

    const int32_t side = s.side_mm, inner = side - 2 * s.frame_mm, f = s.frame_mm;
    auto evenly = [](int32_t length, int32_t gaps, int32_t shift = 0) {  // interior points of equal gaps
        std::vector<int32_t> at;
        for (int32_t i = 1; i < gaps; ++i) at.push_back((int32_t)((int64_t)length * i / gaps) + shift);
        return at;
    };
    auto ground = [](int32_t length) {  // a member lying on the ground may be joined every 100 mm
        std::vector<int32_t> at;
        for (int32_t x = 100; x < length; x += 100) at.push_back(x);
        return at;
    };
    const int32_t bays = ceil_div(side, s.bay_mm), joist_gaps = ceil_div(inner, s.spacing_mm), rafter_gaps = ceil_div(side, s.spacing_mm);
    const auto posts = evenly(side, bays), joists = evenly(inner, joist_gaps, f), rafters = evenly(side, rafter_gaps);

    Bill b;
    auto frame = [&](Role role, int32_t count, int32_t length, std::vector<int32_t> at = {}) {
        const bool joined = !at.empty();
        b.push_back({role, count, length, f, f, joined ? Joint::Scarf : Joint::None, joined ? s.scarf_mm : 0, std::move(at)});
    };
    auto rib = [&](Role role, int32_t count, int32_t length, std::vector<int32_t> at = {}) {
        const Joint j = at.empty() ? Joint::None : Joint::Butt;
        b.push_back({role, count, length, s.rib_width_mm, s.rib_thickness_mm, j, 0, std::move(at)});
    };
    auto board = [&](Role role, int32_t count, int32_t length, std::vector<int32_t> at = {}) {
        const Joint j = at.empty() ? Joint::None : Joint::Butt;
        b.push_back({role, count, length, s.board_width_mm, s.board_thickness_mm, j, 0, std::move(at)});
    };
    frame(Role::Sill, 2, side, ground(side));    // left and right
    frame(Role::Sill, 2, inner, ground(inner));  // front and back, between them
    if (joist_gaps > 1) rib(Role::Joist, joist_gaps - 1, inner, ground(inner));
    frame(Role::Post, 4 + 2 + 3 * (bays - 1), s.wall_mm - 2 * f);  // corners, door jambs, three closed walls
    frame(Role::Plate, 2, side, posts);
    frame(Role::Plate, 1, inner, evenly(side, bays, -f));  // back
    const int32_t jamb = (s.door_mm + f) / 2;              // front: joined over the jambs, never over the doorway
    frame(Role::Plate, 1, inner, {inner / 2 - jamb, inner / 2 + jamb});
    frame(Role::GablePost, 2, s.rise_mm - s.rib_width_mm);
    rib(Role::Ridge, 1, side, rafters);
    // From the face of the ridge to the end of the eaves, along the slope, rounded up.
    const int64_t run = side / 2 + s.eaves_mm - s.rib_thickness_mm / 2, drop = ceil_div(run * s.rise_mm * 2, side);
    const int32_t slope = (int32_t)isqrt(run * run + drop * drop - 1) + 1;
    rib(Role::Rafter, 2 * (rafter_gaps + 1), slope);
    auto rows = [&](int32_t height) { return ceil_div(height, s.board_width_mm); };
    board(Role::FloorBoard, rows(side), side, joists);
    board(Role::RoofBoard, 2 * rows(slope), side, rafters);
    board(Role::WallBoard, 3 * rows(s.wall_mm), side, posts);
    board(Role::WallBoard, 2 * rows(s.wall_mm), (side - s.door_mm + 1) / 2);
    for (int32_t i = 0; i < rows(s.rise_mm); ++i) {  // each row as long as the gable at its lower edge
        const int32_t length = ceil_div((int64_t)side * (s.rise_mm - i * s.board_width_mm), s.rise_mm);
        board(Role::GableBoard, 2, length, length > 1 ? std::vector<int32_t>{length / 2} : std::vector<int32_t>{});
    }
    return b;
}

Timber log_from(const Piece& p, uint64_t tree, eco::Species species) {
    return {p.id, Shape::Round, tree, p.id, species, p.length_mm, p.large_mm, p.small_mm, p.volume_cm3};
}

bool check_timber(const Timber& t, std::string& err) {
    auto bad = [&](const char* why) { err = why; return false; };
    if (t.id.nil() || t.log.nil()) return bad("a piece needs its own id and its log's id");
    if (t.species < eco::Species::Oak || t.species > eco::Species::Hazel) return bad("unknown species");
    if (t.length_mm < 1 || t.length_mm > kLongest || t.b_mm < 1 || t.b_mm > t.a_mm || t.a_mm > kWidest) return bad("piece size outside its limits");
    if (t.shape == Shape::Round ? t.log != t.id || t.volume_cm3 != frustum_cm3(t.length_mm, t.a_mm, t.b_mm)
                                : t.shape == Shape::HalfRound || t.shape == Shape::QuarterRound
                                  ? t.volume_cm3 != frustum_cm3(t.length_mm,t.a_mm,t.b_mm)/(t.shape==Shape::HalfRound?2:4)
                                : t.shape != Shape::Sawn || t.volume_cm3 != box_cm3(t.length_mm, t.a_mm, t.b_mm))
        return bad("piece volume does not follow from its size");
    return true;
}

CutPlan plan_cuts(const Bill& bill, const SawRules& rules, std::vector<Timber> stock) {
    std::string err;
    if (!check_bill(bill, rules, err)) throw std::invalid_argument(err);
    for (const Timber& t : stock)
        if (!check_timber(t, err)) throw std::invalid_argument(err);
    std::sort(stock.begin(), stock.end(), [](const Timber& a, const Timber& b) { return a.id < b.id; });
    if (std::adjacent_find(stock.begin(), stock.end(), [](const Timber& a, const Timber& b) { return a.id == b.id; }) != stock.end())
        throw std::invalid_argument("the same piece was offered twice");

    CutPlan plan;
    std::vector<char> usable(stock.size(), 1);
    std::vector<int32_t> lengths;
    for (size_t i = 0; i < stock.size(); ++i) {
        const Timber& t = stock[i];
        if (t.shape == Shape::HalfRound || t.shape == Shape::QuarterRound || (t.shape == Shape::Round && (t.length_mm < rules.min_log_mm || t.b_mm - 2 * rules.bark_mm < rules.min_small_mm))) {
            plan.refused.push_back({t.id, t.length_mm < rules.min_log_mm ? LogFault::TooShort : LogFault::TooNarrow});
            usable[i] = 0;
        } else {
            lengths.push_back(t.length_mm);
        }
    }
    std::sort(lengths.rbegin(), lengths.rend());
    lengths.erase(std::unique(lengths.begin(), lengths.end()), lengths.end());

    Sawyer saw(rules, stock, usable);
    plan.made.assign(bill.size(), 0);
    plan.complete = true;
    for (uint32_t n = 0; n < bill.size() && plan.complete; ++n) {
        const Part& p = bill[n];
        std::vector<std::vector<Segment>> ways;  // fewest joints first
        for (int32_t longest : lengths)
            if (auto way = segments(p, longest); !way.empty() && (ways.empty() || way != ways.back())) ways.push_back(std::move(way));
        for (uint32_t m = 0; m < (uint32_t)p.count; ++m) {
            bool made = false;
            for (const auto& way : ways) {
                const Bench before = saw.bench;
                made = true;
                for (uint32_t k = 0; k < way.size() && made; ++k) made = saw.place(way[k].length(), p, n, m, k);
                if (made) {
                    (p.joint == Joint::Scarf ? plan.scarf_joints : plan.butt_joints) += (int32_t)way.size() - 1;
                    break;
                }
                saw.bench = before;
            }
            if (!made) {
                plan.complete = false;
                plan.missing_part = n;
                plan.missing_member = m;
                break;
            }
            ++plan.made[n];
        }
    }

    plan.parts = std::move(saw.bench.parts);
    const int32_t kerf = rules.kerf_mm, sw = rules.spare_width_mm, st = rules.spare_thickness_mm;
    for (uint32_t i = 0; i < saw.bench.open.size(); ++i) {
        Open& o = saw.bench.open[i];
        const Timber& t = stock[o.stock];
        auto spare = [&](const Layer& l, const Lane& lane, int32_t start, int32_t length) {
            plan.offcuts.push_back({i, kOffcut, 0, 0, length, lane.width, l.thickness, box_cm3(length, lane.width, l.thickness), start, lane.x_half, l.y_half});
        };
        for (const Layer& l : o.layers)
            for (const Lane& lane : l.lanes)
                if (const int32_t rest = o.length - lane.used - kerf; rest >= rules.min_offcut_mm) spare(l, lane, lane.used + kerf, rest);
        if (o.circle && sw && o.length >= rules.min_offcut_mm) {  // the rest of an opened log becomes full-length boards
            auto fill = [&](Layer& l) {
                while (l.thickness == st && l.next(kerf) + sw <= l.room) {
                    Lane& lane = add_lane(l, sw, kerf);
                    lane.used = o.length;
                    spare(l, lane, 0, o.length);
                }
            };
            for (Layer& l : o.layers) fill(l);
            for (Layer l; next_layer(o, st, sw, kerf, l);) {
                add_layer(o, l);
                fill(o.layers.back());
            }
        }
        // Saw cuts between pieces. Each later layer adds one cut along its inner face.
        int64_t dust = 0;
        for (size_t y = 0; y < o.layers.size(); ++y) {
            const Layer& l = o.layers[y];
            if (y) dust += (int64_t)kerf * l.used * o.length;
            if (!l.lanes.empty()) dust += (int64_t)(l.lanes.size() - 1) * kerf * l.thickness * o.length;
            for (const Lane& lane : l.lanes) {
                int64_t cuts = std::min(kerf, o.length - lane.used);
                for (const Cut& c : plan.parts)
                    if (c.source == i && c.x_half == lane.x_half && c.y_half == l.y_half && c.start_mm > 0) cuts += kerf;
                dust += cuts * lane.width * l.thickness;
            }
        }
        plan.sources.push_back({t.id, t.volume_cm3, t.volume_cm3, dust / 1000});
    }
    for (const auto* list : {&plan.parts, &plan.offcuts})
        for (const Cut& c : *list) plan.sources[c.source].waste_cm3 -= c.volume_cm3;
    for (SourceUse& s : plan.sources) s.kerf_cm3 = std::min(s.kerf_cm3, s.waste_cm3);  // rounding only
    return plan;
}

// ---- ledger ----

const char* verdict_name(Verdict v) {
    static constexpr const char* names[] = {"ok", "duplicate", "stale", "insufficient stock", "inventory full", "unknown tree",
                                            "nothing left", "unknown reservation", "commit failed", "bad input"};
    return (size_t)v < std::size(names) ? names[(size_t)v] : "unknown";
}

TimberLedger::TimberLedger(const SawRules& rules, int slots, IdSource& ids) : rules_(rules), slots_(slots), ids_(ids) {
    if (!rules_ok(rules) || slots < 0) throw std::invalid_argument("ledger rules outside their limits");
}

Verdict TimberLedger::offer(const LedgerOp& op) {
    std::string err;
    if (!valid(op, err)) return Verdict::BadInput;
    if (commit_ && !commit_(op)) return Verdict::CommitFailed;
    enact(op);
    return Verdict::Ok;
}

bool TimberLedger::apply(const LedgerOp& op, std::string& err) {
    if (!valid(op, err)) return false;
    enact(op);
    return true;
}

Verdict TimberLedger::fell(uint64_t request, uint64_t tree, eco::Species species, const StemCut& cut) {
    if (request <= last_request_) return Verdict::Duplicate;
    LedgerOp op;
    op.kind = LedgerKind::Fell;
    op.request = request;
    op.tree = tree;
    op.total_cm3 = cut.total_cm3;
    op.waste_cm3 = cut.waste_cm3;
    for (const Piece& p : cut.pieces) op.logs.push_back(log_from(p, tree, species));
    return offer(op);
}

Verdict TimberLedger::gather(uint64_t request, uint64_t tree) {
    if (request <= last_request_) return Verdict::Duplicate;
    if (!trees_.contains(tree)) return Verdict::UnknownTree;
    std::vector<const Timber*> stem;
    for (const auto& [_, h] : items_)
        if (h.place == Place::OnStem && h.timber.tree == tree) stem.push_back(&h.timber);
    if (stem.empty()) return Verdict::NothingLeft;
    const int room = slots_ - carried_count();
    if (room <= 0) return Verdict::InventoryFull;
    std::stable_sort(stem.begin(), stem.end(), [](const Timber* a, const Timber* b) { return a->a_mm > b->a_mm; });  // butt first
    LedgerOp op;
    op.kind = LedgerKind::Gather;
    op.request = request;
    op.tree = tree;
    for (const Timber* t : stem)
        if ((int)op.ids.size() < room) op.ids.push_back(t->id);
    return offer(op);
}

std::vector<Timber> TimberLedger::available() const {
    std::vector<Timber> out;
    for (const auto& [_, h] : items_)
        if (!h.reservation && (h.place == Place::Carried || h.place == Place::Offcut)) out.push_back(h.timber);
    return out;
}

Verdict TimberLedger::reserve(uint64_t request, const Bill& bill, const CutPlan& preview) {
    if (request <= last_request_) return Verdict::Duplicate;
    std::string err;
    if (!check_bill(bill, rules_, err)) return Verdict::BadInput;
    if (plan_cuts(bill, rules_, available()) != preview) return Verdict::Stale;
    if (!preview.complete) return Verdict::InsufficientStock;
    LedgerOp op;
    op.kind = LedgerKind::Reserve;
    op.request = request;
    op.bill = bill;
    op.plan = preview;
    return offer(op);
}

Verdict TimberLedger::release(uint64_t request, uint64_t reservation) {
    if (request <= last_request_) return Verdict::Duplicate;
    if (!reservations_.contains(reservation)) return Verdict::UnknownReservation;
    LedgerOp op;
    op.kind = LedgerKind::Release;
    op.request = request;
    op.reservation = reservation;
    return offer(op);
}

Verdict TimberLedger::commit(uint64_t request, uint64_t reservation, int64_t tick) {
    if (request <= last_request_) return Verdict::Duplicate;
    const auto it = reservations_.find(reservation);
    if (it == reservations_.end()) return Verdict::UnknownReservation;
    const CutPlan& plan = it->second.plan;
    if (carried_count() - (int)plan.sources.size() + (int)plan.offcuts.size() > slots_) return Verdict::InventoryFull;
    LedgerOp op;
    op.kind = LedgerKind::Commit;
    op.request = request;
    op.reservation = reservation;
    for (size_t i = 0; i < plan.parts.size() + plan.offcuts.size(); ++i)
        op.ids.push_back(ids_.make(hash_combine(hash_combine(reservation, request), i), tick));
    return offer(op);
}

bool TimberLedger::valid(const LedgerOp& op, std::string& err) const {
    auto bad = [&](const char* why) { err = why; return false; };
    if (op.request <= last_request_) return bad("duplicate request");
    std::set<Uuid> fresh;
    auto is_new = [&](const Uuid& id) { return !id.nil() && !items_.contains(id) && !spent_.contains(id) && fresh.insert(id).second; };
    switch (op.kind) {
        case LedgerKind::Fell: {
            if (trees_.contains(op.tree)) return bad("this tree is already felled");
            if (op.total_cm3 <= 0 || op.total_cm3 > kMostStem || op.waste_cm3 < 0 || op.waste_cm3 > op.total_cm3) return bad("stem volume outside its limits");
            int64_t sum = op.waste_cm3;
            for (const Timber& t : op.logs) {
                if (!check_timber(t, err)) return false;
                if (t.shape != Shape::Round || t.tree != op.tree || !is_new(t.id)) return bad("a log does not belong to this tree, or exists already");
                sum += t.volume_cm3;
            }
            if (sum != op.total_cm3) return bad("the stem does not balance");
            return true;
        }
        case LedgerKind::Gather: {
            if (op.ids.empty() || carried_count() + (int64_t)op.ids.size() > slots_) return bad("nothing to gather, or no room");
            for (const Uuid& id : op.ids) {
                const auto it = items_.find(id);
                if (it == items_.end() || it->second.place != Place::OnStem || it->second.timber.tree != op.tree || !fresh.insert(id).second)
                    return bad("a piece is not on this stem");
            }
            return true;
        }
        case LedgerKind::Reserve: {
            if (!check_bill(op.bill, rules_, err)) return false;
            if (!op.plan.complete || op.plan.sources.empty()) return bad("the plan does not meet the bill");
            std::vector<int64_t> left;
            std::vector<const Timber*> from;
            for (const SourceUse& s : op.plan.sources) {
                const auto it = items_.find(s.id);
                if (it == items_.end() || it->second.reservation || (it->second.place != Place::Carried && it->second.place != Place::Offcut) ||
                    !fresh.insert(s.id).second)
                    return bad("a source is not free");
                if (s.volume_cm3 != it->second.timber.volume_cm3 || s.waste_cm3 < 0) return bad("a source has another volume");
                left.push_back(s.volume_cm3 - s.waste_cm3);
                from.push_back(&it->second.timber);
            }
            for (const auto* list : {&op.plan.parts, &op.plan.offcuts})
                for (const Cut& c : *list) {
                    if (c.source >= from.size()) return bad("a piece has no source");
                    const Timber& t = *from[c.source];
                    const int64_t w = c.width_mm, h = c.thickness_mm, d = t.b_mm - 2 * rules_.bark_mm;
                    if (c.length_mm < 1 || c.length_mm > t.length_mm || h < 1 || h > w || w > kWidest ||
                        (t.shape == Shape::Round ? w * w + h * h > d * d : w > t.a_mm || h > t.b_mm) || c.volume_cm3 != box_cm3(c.length_mm, w, h))
                        return bad("a piece is larger than its source, or its volume is wrong");
                    left[c.source] -= c.volume_cm3;
                }
            if (std::any_of(left.begin(), left.end(), [](int64_t v) { return v != 0; })) return bad("a source does not balance");
            for (const Cut& c : op.plan.offcuts)
                if (c.part != kOffcut || c.member || c.segment) return bad("an offcut claims to be a part");
            // Every member whole: its segments, less their overlaps, add up to its length.
            std::map<std::pair<uint32_t, uint32_t>, std::pair<int64_t, std::set<uint32_t>>> members;
            for (const Cut& c : op.plan.parts) {
                if (c.part >= op.bill.size() || c.member >= (uint32_t)op.bill[c.part].count || c.width_mm != op.bill[c.part].width_mm ||
                    c.thickness_mm != op.bill[c.part].thickness_mm)
                    return bad("a part does not belong to the bill");
                auto& [length, index] = members[{c.part, c.member}];
                length += c.length_mm - (index.empty() ? 0 : op.bill[c.part].overlap_mm);
                if (!index.insert(c.segment).second) return bad("a segment appears twice");
                if (index.size() > 1 && op.bill[c.part].joint == Joint::None) return bad("a continuous member was joined");
            }
            size_t wanted = 0;
            for (const Part& p : op.bill) wanted += (size_t)p.count;
            if (members.size() != wanted) return bad("a member is missing");
            for (const auto& [key, m] : members)
                if (m.first != op.bill[key.first].length_mm || *m.second.rbegin() + 1 != m.second.size()) return bad("a member is not whole");
            return true;
        }
        case LedgerKind::Release:
            return reservations_.contains(op.reservation) || bad("unknown reservation");
        case LedgerKind::Commit: {
            const auto it = reservations_.find(op.reservation);
            if (it == reservations_.end()) return bad("unknown reservation");
            const CutPlan& p = it->second.plan;
            if (op.ids.size() != p.parts.size() + p.offcuts.size() || !std::all_of(op.ids.begin(), op.ids.end(), is_new)) return bad("new ids are missing or in use");
            if (carried_count() - (int64_t)p.sources.size() + (int64_t)p.offcuts.size() > slots_) return bad("no room for the offcuts");
            return true;
        }
    }
    return bad("unknown operation");
}

void TimberLedger::enact(const LedgerOp& op) {
    last_request_ = op.request;
    switch (op.kind) {
        case LedgerKind::Fell:
            trees_.insert(op.tree);
            input_ += op.total_cm3;
            waste_ += op.waste_cm3;
            for (const Timber& t : op.logs) items_[t.id] = {t, Place::OnStem, 0, Role::Post, 0};
            break;
        case LedgerKind::Gather:
            for (const Uuid& id : op.ids) items_.at(id).place = Place::Carried;
            break;
        case LedgerKind::Reserve:
            for (const SourceUse& s : op.plan.sources) items_.at(s.id).reservation = op.request;
            reservations_[op.request] = {op.bill, op.plan};
            break;
        case LedgerKind::Release:
            for (const SourceUse& s : reservations_.at(op.reservation).plan.sources) items_.at(s.id).reservation = 0;
            reservations_.erase(op.reservation);
            break;
        case LedgerKind::Commit: {
            const Reservation r = reservations_.at(op.reservation);
            std::vector<Timber> from;
            for (const SourceUse& s : r.plan.sources) {
                from.push_back(items_.at(s.id).timber);
                items_.erase(s.id);
                spent_.insert(s.id);
                waste_ += s.waste_cm3;
            }
            size_t i = 0;
            for (const auto* list : {&r.plan.parts, &r.plan.offcuts})
                for (const Cut& c : *list) {
                    const Timber& t = from.at(c.source);
                    const bool part = list == &r.plan.parts;
                    items_[op.ids[i]] = {{op.ids[i], Shape::Sawn, t.tree, t.log, t.species, c.length_mm, c.width_mm, c.thickness_mm, c.volume_cm3},
                                         part ? Place::Installed : Place::Offcut, 0, part ? r.bill.at(c.part).role : Role::Post, part ? op.reservation : 0};
                    ++i;
                }
            reservations_.erase(op.reservation);
            break;
        }
    }
}

Volumes TimberLedger::volumes() const {
    Volumes v;
    v.input = input_;
    v.waste = waste_;
    for (const auto& [_, h] : items_)
        (h.reservation ? v.reserved : h.place == Place::OnStem ? v.on_stem : h.place == Place::Carried ? v.carried
         : h.place == Place::Offcut ? v.offcut : v.installed) += h.timber.volume_cm3;
    return v;
}

int TimberLedger::carried_count() const {
    return (int)std::count_if(items_.begin(), items_.end(), [](const auto& i) { return i.second.place == Place::Carried || i.second.place == Place::Offcut; });
}

uint64_t TimberLedger::state_hash() const {
    uint64_t h = hash_combine(mix64(last_request_), (uint64_t)input_);
    auto put = [&](uint64_t v) { h = hash_combine(h, v); };
    auto id = [&](const Uuid& u) {
        uint64_t a = 0, b = 0;
        for (int i = 0; i < 8; ++i) a = a << 8 | u.b[(size_t)i], b = b << 8 | u.b[(size_t)i + 8];
        put(a);
        put(b);
    };
    put((uint64_t)waste_);
    for (const auto& [key, i] : items_) {
        const Timber& t = i.timber;
        id(key);
        id(t.log);
        for (uint64_t v : {t.tree, (uint64_t)t.shape, (uint64_t)t.species, (uint64_t)t.length_mm, (uint64_t)t.a_mm, (uint64_t)t.b_mm,
                           (uint64_t)t.volume_cm3, (uint64_t)i.place, i.reservation, (uint64_t)i.role, i.building})
            put(v);
    }
    put(items_.size());
    for (const Uuid& u : spent_) id(u);
    for (uint64_t t : trees_) put(t);
    for (const auto& [key, _] : reservations_) put(key);
    put(spent_.size() << 40 | trees_.size() << 20 | reservations_.size());
    return h;
}

}  // namespace forge::play
