#pragma once
// Cut lists and a timber ledger: a headless proposal (S8, S9). Nothing in the game uses it. The live recipe
// stays 16 bundles of 50 L and the live stem is still cut into 2 m pieces.
//
// Units: integer millimetres, and integer cubic centimetres rounded down per piece. Whatever rounding,
// bark, slabs and saw cuts take is waste, so for every source: volume = parts + offcuts + waste exactly.
//
// Sawing. A log is squared inside its small end, under the bark. It is sawn through and through into flat
// layers, each layer is ripped into lanes and each lane is cross-cut into pieces, with one kerf between
// neighbours. Nothing is glued up: a piece is never longer, wider or thicker than the log allows.
//
// Joints. A member is one continuous piece unless its bill line names a joint and the places where a joint
// may sit (over a post, a joist, a rafter or the ground). Every segment is listed in the plan.
#include <cstdint>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <vector>

#include "forge/gameplay/Timber.hpp"
#include "forge/gameplay/Uuid7.hpp"

namespace forge::play {

// Live taper and waste rules, but with chosen lengths from the butt upwards. When the list ends, the
// rules' own piece length continues. No lengths at all gives exactly cut_stem(). Empty pieces on bad input.
StemCut buck_stem(const eco::TreeDimensions& d, const TimberRules& r, const std::vector<int32_t>& lengths_mm);

struct SawRules {  // trial values
    int32_t kerf_mm = 4;
    int32_t bark_mm = 10;          // removed all round before squaring
    int32_t min_log_mm = 500;      // shorter logs are refused
    int32_t min_small_mm = 90;     // small-end diameter under the bark; thinner logs are refused
    int32_t min_offcut_mm = 400;   // shorter sawn remainders are waste
    int32_t spare_width_mm = 150;  // what is left of an opened log is sawn into boards of this section
    int32_t spare_thickness_mm = 25;
};

enum class Role : uint8_t { Sill = 1, Joist, Post, Plate, GablePost, Ridge, Rafter, FloorBoard, RoofBoard, WallBoard, GableBoard };
const char* role_name(Role r);

enum class Joint : uint8_t { None = 0, Butt = 1, Scarf = 2 };  // None: continuous only

struct Part {  // one bill line: `count` equal members
    Role role = Role::Post;
    int32_t count = 0, length_mm = 0, width_mm = 0, thickness_mm = 0;  // thickness <= width
    Joint joint = Joint::None;
    int32_t overlap_mm = 0;          // Scarf: shared length of the two segments, centred on the support
    std::vector<int32_t> supports;   // mm from one end, ascending
    bool operator==(const Part&) const = default;
};
using Bill = std::vector<Part>;  // in build order
bool check_bill(const Bill& b, const SawRules& r, std::string& err);

struct Segment {
    int32_t from_mm = 0, to_mm = 0;
    int32_t length() const { return to_mm - from_mm; }
    bool operator==(const Segment&) const = default;
};
// Fewest segments no longer than `longest_mm`, joined at supports only. Empty when there is no such way.
std::vector<Segment> segments(const Part& p, int32_t longest_mm);

// A square gabled shelter, outside of frame to outside of frame. Trial values. The wall height and the
// doorway follow the live hut's collision boxes.
struct Shelter {
    int32_t side_mm = 3000, wall_mm = 2200;  // wall: underside of the sill to the top of the plate
    int32_t door_mm = 1160;                  // clear width between the jambs, in the middle of the front
    int32_t frame_mm = 100;                  // sills, posts and plates are square
    int32_t bay_mm = 1500;                   // largest distance between posts in a closed wall
    int32_t rib_width_mm = 100, rib_thickness_mm = 50, spacing_mm = 600;  // joists, rafters, ridge
    int32_t rise_mm = 900, eaves_mm = 200;   // ridge above the plates; horizontal overhang
    int32_t board_width_mm = 150, board_thickness_mm = 25;
    int32_t scarf_mm = 300;
};
// Every member comes from the geometry. Cut-outs around posts and bevels are not deducted.
// Returns an empty bill and a reason when the geometry is impossible.
Bill shelter_bill(const Shelter& s, std::string& err);

enum class Shape : uint8_t { Round = 1, Sawn = 2, HalfRound = 3, QuarterRound = 4 };
struct Timber {  // one physical piece
    Uuid id;
    Shape shape = Shape::Round;
    uint64_t tree = 0;  // natural-site key
    Uuid log;           // the gathered log it came from; its own id for a log
    eco::Species species = eco::Species::Oak;
    int32_t length_mm = 0;
    int32_t a_mm = 0, b_mm = 0;  // Round: large and small end diameter. Sawn: width and thickness.
    int64_t volume_cm3 = 0;
    bool operator==(const Timber&) const = default;
};
Timber log_from(const Piece& p, uint64_t tree, eco::Species species);
// Dimensions, order, finite size and the volume that follows from them.
bool check_timber(const Timber& t, std::string& err);

constexpr uint32_t kOffcut = UINT32_MAX;
struct Cut {
    uint32_t source = 0;                     // index into CutPlan::sources
    uint32_t part = kOffcut, member = 0, segment = 0;
    int32_t length_mm = 0, width_mm = 0, thickness_mm = 0;
    int64_t volume_cm3 = 0;
    // Where it lies in the source: start along the length, and the low corner of the section from the
    // centre, in half millimetres.
    int32_t start_mm = 0, x_half = 0, y_half = 0;
    bool operator==(const Cut&) const = default;
};
struct SourceUse {
    Uuid id;
    int64_t volume_cm3 = 0;
    int64_t waste_cm3 = 0;  // volume less parts and offcuts
    int64_t kerf_cm3 = 0;   // the share of the waste that saw cuts between pieces took
    bool operator==(const SourceUse&) const = default;
};
enum class LogFault : uint8_t { TooShort = 1, TooNarrow = 2 };
struct CutPlan {
    bool complete = false;
    std::vector<SourceUse> sources;        // only the pieces that are cut
    std::vector<Cut> parts, offcuts;
    std::vector<int32_t> made;             // whole members per bill line
    uint32_t missing_part = kOffcut, missing_member = 0;  // the first member in build order that cannot be made
    std::vector<std::pair<Uuid, LogFault>> refused;       // logs this plan will not touch
    int32_t butt_joints = 0, scarf_joints = 0;
    bool operator==(const CutPlan&) const = default;
};
// Members are made in build order and planning stops at the first that cannot be made. Sawn offcuts are
// used first, then logs already opened, then the smallest log that is big enough. The result depends on
// the set of pieces only, not on their order. Throws std::invalid_argument for bad input.
CutPlan plan_cuts(const Bill& bill, const SawRules& rules, std::vector<Timber> stock);

// ---- ledger ----

enum class Verdict : uint8_t {
    Ok = 0, Duplicate, Stale, InsufficientStock, InventoryFull, UnknownTree, NothingLeft, UnknownReservation,
    CommitFailed, BadInput
};
const char* verdict_name(Verdict v);

enum class Place : uint8_t { OnStem = 1, Carried = 2, Offcut = 3, Installed = 4 };
struct Held {
    Timber timber;
    Place place = Place::OnStem;
    uint64_t reservation = 0;  // not 0: promised to that bill
    Role role = Role::Post;    // Installed only
    uint64_t building = 0;     // Installed only: the reservation that built it
    bool operator==(const Held&) const = default;
};

struct Volumes {  // cm^3; input == the sum of all the others
    int64_t input = 0, on_stem = 0, carried = 0, reserved = 0, offcut = 0, installed = 0, waste = 0;
    int64_t sum() const { return on_stem + carried + reserved + offcut + installed + waste; }
};

enum class LedgerKind : uint8_t { Fell = 1, Gather = 2, Reserve = 3, Release = 4, Commit = 5 };
struct LedgerOp {
    LedgerKind kind = LedgerKind::Fell;
    uint64_t request = 0;
    uint64_t tree = 0;                     // Fell, Gather
    int64_t total_cm3 = 0, waste_cm3 = 0;  // Fell
    std::vector<Timber> logs;              // Fell
    std::vector<Uuid> ids;                 // Gather: moved. Commit: new ids for parts, then offcuts.
    uint64_t reservation = 0;              // Release, Commit. A Reserve op's own request names it.
    Bill bill;                             // Reserve
    CutPlan plan;                          // Reserve
};

// Every piece has one record with one place, so nothing can be owned twice. Changes happen through
// apply() only, live and in replay. Request numbers rise; a number at or below the last applied one is a
// duplicate. A refused request changes nothing and does not use up its number.
class TimberLedger {
public:
    using CommitFn = std::function<bool(const LedgerOp&)>;  // the store; false refuses the operation

    TimberLedger(const SawRules& rules, int slots, IdSource& ids);
    void set_commit(CommitFn f) { commit_ = std::move(f); }

    // A felled, settled tree. Every piece of `cut` needs its id. The stem's own waste enters the books here.
    Verdict fell(uint64_t request, uint64_t tree, eco::Species species, const StemCut& cut);
    // Butt first, as many as there are free slots.
    Verdict gather(uint64_t request, uint64_t tree);
    // Free pieces, sorted by id: the input for a preview with plan_cuts().
    std::vector<Timber> available() const;
    // Stale when the same bill would now be cut differently from the preview.
    Verdict reserve(uint64_t request, const Bill& bill, const CutPlan& preview);
    Verdict release(uint64_t request, uint64_t reservation);
    // Saws the reserved pieces: parts are installed, offcuts go to the pack. All of it or nothing.
    Verdict commit(uint64_t request, uint64_t reservation, int64_t tick);

    bool apply(const LedgerOp& op, std::string& err);

    const std::map<Uuid, Held>& items() const { return items_; }
    Volumes volumes() const;
    int carried_count() const;  // slots in use: carried logs, offcuts and reserved pieces
    uint64_t last_request() const { return last_request_; }
    uint64_t state_hash() const;

private:
    struct Reservation {
        Bill bill;
        CutPlan plan;
    };
    bool valid(const LedgerOp& op, std::string& err) const;
    void enact(const LedgerOp& op);  // valid operations only
    Verdict offer(const LedgerOp& op);

    SawRules rules_;
    int slots_;
    IdSource& ids_;
    CommitFn commit_;
    std::map<Uuid, Held> items_;
    std::set<Uuid> spent_;  // logs and offcuts that were sawn up
    std::set<uint64_t> trees_;
    std::map<uint64_t, Reservation> reservations_;
    int64_t input_ = 0, waste_ = 0;
    uint64_t last_request_ = 0;
};

}  // namespace forge::play
