#pragma once
// Loose resources on the ground: where they are, how much each place holds and when it grows back.
//
// Identity follows the tree stand (contract A5): one candidate of each kind per 8 x 8 stratum of a chunk
// tile, keyed by seed, layer, tile and index before any acceptance test. A place is therefore the same
// after a reload, from any direction and whatever the renderer has loaded. Acceptance reads pinned base
// fields only. What a player took is a small record beside it, never a change to the generator.
#include <functional>
#include <vector>

#include "forge/ecology/TreeStand.hpp"
#include "forge/gameplay/FieldWorld.hpp"
#include "forge/gameplay/Items.hpp"

namespace forge::play {

enum class NodeKind : uint8_t { Stone = 1, Stick, Fibre, Berries, Bark, Root };
constexpr int kNodeKinds = 6;
constexpr int kForageStrata = 16;  // per tile edge, about 9.4 m each
constexpr uint32_t kForageLayer = 100;

struct NodeRule {
    ItemId item = kEmptyHands;
    const char* name = "";
    int32_t least = 1, most = 1;     // units a place holds when full
    int32_t pick_ticks = 30;         // per unit
    int64_t regrow_ticks = 0;        // for one unit. 0: never comes back.
};
constexpr int64_t kGameHour = 7200;  // ticks at the live 30 game seconds a second
struct ForageRules {
    NodeRule kind[kNodeKinds] = {
        {item::Stone, "Loose stone", 1, 4, 30, 0},
        {item::Stick, "Fallen sticks", 2, 6, 24, 48 * kGameHour},
        {item::Fibre, "Plant fibre", 2, 6, 45, 12 * kGameHour},
        {item::Berries, "Berries", 2, 6, 40, 18 * kGameHour},
        {item::Bark, "Loose birch bark", 1, 3, 60, 240 * kGameHour},
        {item::Root, "Wild root", 1, 3, 150, 96 * kGameHour},
    };
    double plenty = 1.0;             // multiplies every chance
    double max_slope = 0.84;         // rise over run, about 40 degrees
    const NodeRule& of(NodeKind k) const { return kind[(int)k - 1]; }
};

struct ForageConfig {
    uint64_t world_seed = 0;
    uint32_t major = 1;
    std::function<Habitat(const DVec3& foot_ecef)> habitat;  // pinned base field, never player edits
    ForageRules rules;
};

struct Node {
    uint64_t key = 0;
    NodeKind kind = NodeKind::Stone;
    uint64_t tile = 0;
    uint32_t index = 0;
    DVec3 root;         // ECEF, on the terrain triangle the mesh draws
    int32_t full = 0;   // units when untouched
};
// The chance of one place per stratum. Exposed so that the habitat rules can be tested directly.
double node_chance(NodeKind k, const Habitat& h);
// False when this stratum holds nothing of that kind.
bool make_node(const Tile& t, NodeKind k, uint32_t index, const ForageConfig& cfg, const HeightSource& heights, Node& out);
std::vector<Node> tile_nodes(const Tile& t, const ForageConfig& cfg, const HeightSource& heights);

struct Picked {  // the record of a place somebody took from
    NodeKind kind = NodeKind::Stone;
    uint64_t tile = 0;
    uint32_t index = 0;
    int32_t taken = 0;  // units short of full at `tick`
    int64_t tick = 0;
    bool operator==(const Picked&) const = default;
};
// Units there now. Growth uses the simulation tick, which only moves forward, so changing the displayed
// hour can neither regrow nor remove anything.
int32_t available(const Node& n, const NodeRule& r, const Picked* p, int64_t tick);
// The record after taking `units`. Growth towards the next unit starts again, so picking often never pays.
Picked after_pick(const Node& n, const NodeRule& r, const Picked* p, int64_t tick, int32_t units);

}  // namespace forge::play
