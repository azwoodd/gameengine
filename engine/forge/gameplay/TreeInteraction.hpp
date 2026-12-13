#pragma once
// Empty-hand tree interaction as a pure fixed-tick simulation (S7, S8; D-24, D-25). No renderer, input,
// animation, Jolt or sound: poses come from a script, obstruction from an injected blocker distance.
//
// Lifecycle of one natural site: Standing -> (contacts) -> Falling -> (settle) -> Downed -> (gather) ->
// Cleared. Downed and Cleared keep a stump; stump and root removal are a later action.
//
// Authority. Commands (swing, cancel, settle, gather) are validated against the current state and turned
// into ops. An op is offered to the commit callback first (the store, in checkpoint 3) and applied only if
// it commits. apply() is the single state transition, used live and by replay; it re-validates every op.
// Refused commands change nothing and are reported as events with a reason.
//
// All constants are editable test values; timing, reach and balance belong to playtesting.
#include <cstdint>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <vector>

#include "forge/ecology/TreeStand.hpp"
#include "forge/gameplay/Timber.hpp"
#include "forge/gameplay/Uuid7.hpp"

namespace forge::play {

struct Rules {
    int tick_hz = 60;
    int contacts_to_fell = 8;
    static constexpr int punches_per_contact = 6;
    int min_swing_interval_ticks = 30;  // 0.5 s between swing starts by one actor
    int contact_delay_ticks = 9;        // swing start to the contact marker
    int stale_ticks = 6;                // a command delivered later than this is stale (< contact delay)
    double reach_m = 0.9;               // strike origin to the trunk surface
    double strike_height_m = 1.3;       // strike origin above the feet, along the actor's up
    double min_facing_cos = 0.5;        // trunk within 60 degrees of the facing
    double gather_reach_m = 2.5;        // feet to the nearest point of the downed stem
    double cut_height_m = 0.3;          // fall pivot above the root
    int inventory_slots = 12;           // one timber piece per slot
    TimberRules timber;
};

struct Pose {
    DVec3 feet;    // ECEF
    DVec3 facing;  // ECEF direction; only its horizontal part is used
};
using PoseFn = std::function<Pose(uint32_t actor, int64_t tick)>;
// Distance from `from` towards `to` to the first obstruction (terrain, rock, another trunk); a value at
// least |to - from| means the line is clear.
using BlockerFn = std::function<double(const DVec3& from, const DVec3& to)>;

enum class Reject : uint8_t {
    None = 0, NoTarget, OutOfReach, Behind, Blocked, NotStanding, Duplicate, TooEarly, Stale, Cancelled,
    UnknownSwing, AlreadyResolved, NotFalling, AlreadySettled, NotDowned, NothingLeft, InventoryFull, TooFar,
    BadPose, CommitFailed, UnknownSite, BadTick
};
const char* reject_name(Reject r);

struct Strike {
    uint64_t site = 0;
    double distance = 0;  // strike origin to trunk surface (m)
    DVec3 contact;        // nearest point on the finite trunk
};
// Finite trunk: a cylinder of the base diameter from the root up the bole, along the tree's up axis.
Reject check_strike(const Rules& rules, const eco::TreeSite& site, const Pose& pose, const BlockerFn& blocker, Strike& out);

enum class TreeState : uint8_t { Standing = 0, Falling = 1, Downed = 2, Cleared = 3 };
const char* state_name(TreeState s);

struct FallRecord {
    uint32_t actor = 0;
    uint64_t swing = 0;
    int64_t start_tick = 0;
    DVec3 pivot;      // ECEF: root + up * cut height
    DVec3 direction;  // ECEF unit vector on the tree's tangent plane, away from the actor
};

struct RestPose {  // final pose of the downed stem (from a fixture until physics supplies it)
    int64_t tick = 0;
    DVec3 base;    // ECEF butt point
    DVec3 axis;    // ECEF unit vector from butt to tip
};

struct TreeRecord {  // materialised state of a touched site; untouched sites are Standing by definition
    uint64_t site = 0;
    eco::NaturalSiteTuple tuple;
    eco::Species species = eco::Species::Oak;
    eco::TreeDimensions dims;
    TreeState state = TreeState::Standing;
    int32_t contacts = 0;
    FallRecord fall;
    RestPose rest;
    Uuid stump, stem;
    std::vector<Piece> on_stem;  // stock still on the downed stem
    int64_t total_cm3 = 0, waste_cm3 = 0;
};

struct Item {  // a timber piece in an inventory, with its provenance
    Piece piece;
    uint64_t source_site = 0;
    eco::Species species = eco::Species::Oak;
};

struct Actor {
    uint32_t id = 0;
    uint64_t last_swing = 0;    // highest swing id applied (duplicate guard that survives restarts)
    uint64_t last_request = 0;  // highest gather request id applied
    std::vector<Item> items;
};

enum class OpKind : uint8_t { Contact = 1, Fell = 2, Settle = 3, Gather = 4 };
const char* op_name(OpKind k);
constexpr int kTreeOpVersion = 1;

struct TreeOp {
    OpKind kind = OpKind::Contact;
    int64_t tick = 0;
    uint64_t site = 0;
    uint32_t actor = 0;
    uint64_t ref = 0;            // swing id (Contact, Fell) or gather request id (Gather)
    int32_t contacts_after = 0;  // Contact, Fell
    FallRecord fall;             // Fell
    RestPose rest;               // Settle
    Uuid stump, stem;            // Settle
    std::vector<Piece> pieces;   // Settle
    int64_t total_cm3 = 0, waste_cm3 = 0;  // Settle
    std::vector<Uuid> moved;     // Gather
};
// Versioned binary encoding: doubles as exact IEEE-754 bytes, so replay reads back what was applied.
std::vector<uint8_t> encode_op(const TreeOp& op);
bool decode_op(const uint8_t* data, size_t size, TreeOp& out);

enum class CmdKind : uint8_t { Swing = 1, Cancel = 2, Settle = 3, Gather = 4 };
struct Command {
    CmdKind kind = CmdKind::Swing;
    int64_t tick = 0;    // simulation tick at which the command was issued
    uint32_t actor = 0;
    uint64_t id = 0;     // swing id (Swing, Cancel) or request id (Gather); increasing per actor
    uint64_t site = 0;   // Settle, Gather
    RestPose rest;       // Settle
    bool bare_hands = false;  // Swing: capture at start, before any equipment change
};

enum class EvKind : uint8_t {
    SwingStarted, SwingRefused, CancelAccepted, CancelRefused, Contact, Miss, FallStarted, FallRehydrated,
    Settled, SettleIgnored, SettleRefused, Gathered, GatherRefused, CommitFailed
};
struct Event {
    int64_t tick = 0;
    EvKind kind = EvKind::SwingStarted;
    uint32_t actor = 0;
    uint64_t ref = 0;
    uint64_t site = 0;
    Reject reason = Reject::None;
    int64_t value = 0;  // contacts after a contact; pieces gathered; pieces on the stem after settling
};
std::string trace_line(const Event& e);  // one compact JSON object

struct Balance {  // integer cm^3 for one site: total == recovered + remainder + waste
    int64_t total = 0, recovered = 0, remainder = 0, waste = 0;
};

class TreeSim {
public:
    using CommitFn = std::function<bool(const TreeOp&)>;

    TreeSim(const Rules& rules, std::vector<eco::TreeSite> sites, IdSource& ids);
    // Register on approach or replay. Only the frame thread touches the simulation.
    void include_site(const eco::TreeSite& s);
    void set_commit(CommitFn f) { commit_ = std::move(f); }

    // One fixed simulation tick, t strictly increasing. Accepts the commands delivered at t (any order:
    // they are processed by (issue tick, actor, kind, id)), then resolves the contacts due at t.
    void step(int64_t t, const std::vector<Command>& delivered, const PoseFn& pose, const BlockerFn& blocker,
              std::vector<Event>& events);
    // The single state transition (live and replay). Refuses ops that do not follow from the state.
    bool apply(const TreeOp& op, std::string& err);

    uint64_t state_hash() const;
    TreeState state_of(uint64_t site) const;
    const TreeRecord* record(uint64_t site) const;
    const eco::TreeSite* site(uint64_t key) const;
    const std::map<uint64_t, TreeRecord>& records() const { return records_; }
    const std::map<uint32_t, Actor>& actors() const { return actors_; }
    const Actor& actor(uint32_t id);
    Balance balance(uint64_t site) const;
    const Rules& rules() const { return rules_; }
    size_t pending_swings() const { return pending_.size(); }
    int punches(uint64_t site) const {
        const auto it = punches_.find(site);
        return it == punches_.end() ? 0 : it->second;
    }

    // Restart: replaces the durable state with materialised records (checkpoint 3). Session-only state
    // (pending swings, cooldowns) starts empty. Then rehydrate() reports each falling tree once.
    bool load(const std::vector<TreeRecord>& records, const std::vector<Actor>& actors, std::string& err);
    void rehydrate(int64_t tick, std::vector<Event>& events) const;

private:
    struct Pending {
        uint32_t actor = 0;
        uint64_t swing = 0;
        int64_t start = 0, contact = 0;
        uint64_t target = 0;
        bool bare_hands = false;
    };
    struct Session {
        uint64_t max_swing = 0;
        bool started = false;
        int64_t last_start = 0;
    };

    Reject find_target(const Pose& pose, const BlockerFn& blocker, Strike& out) const;
    TreeRecord& touch(uint64_t site);
    bool offer(const TreeOp& op, std::vector<Event>& events);
    void on_swing(const Command& c, const PoseFn& pose, const BlockerFn& blocker, std::vector<Event>& ev);
    void on_cancel(const Command& c, std::vector<Event>& ev);
    void on_settle(const Command& c, std::vector<Event>& ev);
    void on_gather(const Command& c, const PoseFn& pose, std::vector<Event>& ev);
    void resolve_contacts(int64_t t, const PoseFn& pose, const BlockerFn& blocker, std::vector<Event>& ev);

    Rules rules_;
    std::vector<eco::TreeSite> sites_;
    std::map<uint64_t, size_t> site_index_;
    IdSource& ids_;
    CommitFn commit_;
    std::map<uint64_t, TreeRecord> records_;
    std::map<uint32_t, Actor> actors_;
    std::map<std::pair<uint32_t, uint64_t>, Pending> pending_;
    std::map<uint32_t, Session> session_;
    std::map<uint64_t, int> punches_;  // incomplete contact, local to this visit
    int64_t now_ = INT64_MIN;
};

// Canonical serialisation shared by the state hash and the test store's materialised rows.
std::vector<uint8_t> encode_record(const TreeRecord& r);
bool decode_record(const uint8_t* data, size_t size, TreeRecord& out);
std::vector<uint8_t> encode_actor(const Actor& a);
bool decode_actor(const uint8_t* data, size_t size, Actor& out);

}  // namespace forge::play
