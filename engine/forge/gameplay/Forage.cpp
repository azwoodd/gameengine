#include "forge/gameplay/Forage.hpp"

#include <algorithm>

#include "forge/geo/Hash.hpp"

namespace forge::play {

namespace {
constexpr uint64_t kSaltS = 0x464F'5241'4745'5F53ull, kSaltT = 0x464F'5241'4745'5F54ull;  // "FORAGE_S", "_T"
constexpr uint64_t kSaltChance = 0x464F'5241'4745'5F43ull, kSaltUnits = 0x464F'5241'4745'5F55ull;
constexpr int64_t kSpan = kChunkIntervals / kForageStrata;  // 8 sample intervals

uint64_t salted(uint64_t key, uint64_t salt) { return mix64(key ^ salt); }

struct Ellipsoid final : HeightSource {
    int32_t height_mm(const CubeInt&) const override { return 0; }
};
}  // namespace

double node_chance(NodeKind k, const Habitat& h) {
    const bool dry = h.water < kDamp, bank = !dry && h.water < kDryLimit;
    const double open = 1 - h.rock;
    switch (k) {
        case NodeKind::Stone: return h.water < kWaterEdge ? std::min(.95, .10 + .75 * h.rock + .65 * h.beach) : 0;
        case NodeKind::Stick: return dry && h.wood > .12 ? .62 * h.wood * open : 0;
        case NodeKind::Fibre: return bank ? .9 * open : dry ? .42 * (1 - .75 * h.wood) * open * (1 - h.beach) : 0;
        case NodeKind::Berries: return dry ? 1.3 * h.wood * (1 - h.wood) * open * (1 - h.beach) : 0;  // the woodland edge
        case NodeKind::Bark: return dry && h.wood > .3 ? .22 * h.wood * open : 0;
        case NodeKind::Root: return dry ? .16 * open * (1 - .5 * h.wood) * (1 - h.beach) : 0;
    }
    return 0;
}

bool make_node(const Tile& t, NodeKind k, uint32_t index, const ForageConfig& cfg, const HeightSource& heights, Node& out) {
    if (index >= (uint32_t)(kForageStrata * kForageStrata) || (int)k < 1 || (int)k > kNodeKinds || t.level != kChunkLevel || !cfg.habitat)
        return false;
    eco::Candidate c;
    c.tile = t;
    c.tuple = {cfg.world_seed, kForageLayer, (uint32_t)k, cfg.major, tile_key(t), index};
    c.key = eco::natural_site_key(c.tuple);
    // Jitter over the stratum less a margin, so a place is strictly inside its own tile.
    constexpr int64_t cell = kSpan * eco::kSubUnits, margin = eco::kSubUnits / 4;
    c.s_q = (index % kForageStrata) * cell + margin + (int64_t)(salted(c.key, kSaltS) % (uint64_t)(cell - 2 * margin));
    c.t_q = (index / kForageStrata) * cell + margin + (int64_t)(salted(c.key, kSaltT) % (uint64_t)(cell - 2 * margin));
    c.foot = eco::root_point(c, Ellipsoid{});
    if (hash01(salted(c.key, kSaltChance)) >= node_chance(k, cfg.habitat(c.foot)) * cfg.rules.plenty) return false;

    out = {c.key, k, c.tuple.tile_key, index, eco::root_point(c, heights), 0};
    // Too steep to rest on: compare the root with points one interval either way.
    DVec3 east, north, up;
    eco::ellipsoid_enu(c.foot, east, north, up);
    double rise = 0;
    for (auto [ds, dt] : {std::pair{1, 0}, std::pair{0, 1}}) {
        eco::Candidate q = c;
        q.s_q = c.s_q + ds * (c.s_q < cell * kForageStrata / 2 ? eco::kSubUnits : -eco::kSubUnits);
        q.t_q = c.t_q + dt * (c.t_q < cell * kForageStrata / 2 ? eco::kSubUnits : -eco::kSubUnits);
        const DVec3 d = eco::root_point(q, heights) - out.root;
        const double h = dot(d, up), run = length(d - up * h);
        rise = std::hypot(rise, h / run);
    }
    if (rise > cfg.rules.max_slope) return false;
    const NodeRule& r = cfg.rules.of(k);
    out.full = r.least + (int32_t)(salted(c.key, kSaltUnits) % (uint64_t)(r.most - r.least + 1));
    return true;
}

std::vector<Node> tile_nodes(const Tile& t, const ForageConfig& cfg, const HeightSource& heights) {
    std::vector<Node> all;
    Node n;
    for (int k = 1; k <= kNodeKinds; ++k)
        for (uint32_t i = 0; i < (uint32_t)(kForageStrata * kForageStrata); ++i)
            if (make_node(t, (NodeKind)k, i, cfg, heights, n)) all.push_back(n);
    return all;
}

int32_t available(const Node& n, const NodeRule& r, const Picked* p, int64_t tick) {
    if (!p) return n.full;
    const int64_t grown = r.regrow_ticks > 0 && tick > p->tick ? (tick - p->tick) / r.regrow_ticks : 0;
    return (int32_t)std::clamp<int64_t>(n.full - p->taken + grown, 0, n.full);
}

Picked after_pick(const Node& n, const NodeRule& r, const Picked* p, int64_t tick, int32_t units) {
    return {n.kind, n.tile, n.index, n.full - available(n, r, p, tick) + units, tick};
}

}  // namespace forge::play
