#pragma once
// The field: gathering, crafting, fires, food and water, warmth, timber handling and building by hand, as
// one 60 Hz authority with orders in, reports out and read-only views. No renderer, input device, file or
// clock. The game does not use it yet; see research/worldforge/CLAUDE_GAMEPLAY_RESULTS.md.
//
// Orders. Each carries a rising request number. preview() answers at any time whether an order would be
// accepted, how long it takes, what it needs and what it gives, with the same code that later carries it
// out. An order that takes time reserves nothing: it is planned again when it finishes, so whatever is
// gone by then is refused and nothing was spent. One thing is done at a time. Walking away stops it.
//
// Cuts. An order to limb, saw, split or mill is one stroke. It lands when its time is up and is reported as
// Struck, or as Done when it was the last one and the piece came apart. The next stroke is the same order
// again with a new number, so holding a key repeats and one press is one stroke. What was cut stays cut.
//
// Saving. Every finished action is one Change, offered to the store before it takes effect. If the store
// refuses, the action is refused and nothing changes. replay() feeds the same changes back in.
#include <functional>

#include "forge/gameplay/FieldState.hpp"

namespace forge::play {

struct FieldConfig {
    uint64_t world_seed = 0;
    LocalFrame landing;                                      // ECEF to the metres used here
    std::function<Habitat(const DVec3& foot_ecef)> habitat;  // the pinned field the places grow from
    FieldRules rules;
    SurvivalRules survival;
    Climate climate;
    uint64_t weather_seed = 0;
    Stock starting_pack;  // immutable initial stock, part of the landing rules identity
};

struct Walker {  // the person, once per tick
    DVec3 feet;
    DVec3 hand;                     // where a rope is held
    Exertion exertion = Exertion::Still;
    bool brace = false;
    std::optional<DVec3> hoist;   // fixed block in reach, replaces the transient hand anchor
    int wind = 0;                // +1 haul, 0 hold, -1 pay out
    uint32_t block = 0;          // the fixture the rope runs through, 0 for the landing cabin's own tackle
};

struct Order {
    Do what = Do::None;
    uint64_t request = 0;
    uint64_t target = 0;            // node key, or the number of a fire, log, pile or member
    ItemId item = kEmptyHands;      // Use, Drop, Take, FeedFire, Collect
    uint32_t recipe = 0;            // Craft, Cook
    int32_t count = 1;              // units. Rest: game hours. TakeFood: the place on the fire.
    DVec3 at, dir;                  // Drink, Fill, BuildFire, PutDown, Place. Tie: dir unused.
    int32_t mm[3] = {};             // Saw: distance from the butt. Mill: length, width, thickness (zeroes rip planks). Tie: rope length.
                                    // Halve: mm[1] is how the split is turned, -90 to 90 degrees, 0 upright
    bool tip = false;               // Tie, Drag: at the thin end
    uint32_t other = 0;             // Lash: the second piece. PutDown: the piece to put it with, `at` says on which side or on top
    int32_t along[2] = {-1, -1};    // Tie: mm from the butt, or below 0 for the end `tip` names. Lash: on both pieces.
    SitePlan site;
    bool force = false;             // Remove: even if other pieces come down too
    uint32_t posts[2] = {};         // Place: optional support IDs rechecked when the work finishes
};

enum class Deny : uint8_t {
    None = 0, Duplicate, Busy, Collapsed, HandsFull, TooFar, Blocked, NothingThere, Missing, NeedsTool, PackFull, NoVessel,
    BadSite, NotNeeded, TooWet, NotLit, StillBurning, TooHeavy, TooLong, TooSmall, NotLimbed, HoldsOthers, NoFit, NotSaved, BadOrder
};
enum class Phase : uint8_t { Started, Done, Refused, Cancelled, Note, Struck };  // Note: something happened by itself

struct Report {
    uint64_t request = 0;
    Do what = Do::None;
    Phase phase = Phase::Refused;
    Deny deny = Deny::None;
    std::string text;               // ready to show
    std::vector<Stack> items;       // what went in (negative) and came out
    uint32_t made = 0;              // the first new fire, log, pile or member. Struck: the piece.
    int32_t left = 0;               // Struck: strokes still to go
    DVec3 at;                       // a cut: where the tool meets the wood
};
struct Preview {
    Deny deny = Deny::None;
    std::string text;               // the reason, or empty
    int32_t ticks = 0;
    std::vector<Stack> items;
    std::vector<Stack> missing;
    int32_t strokes = 0, left = 0;  // a cut: in all, and still to go
    uint32_t support = 0;          // Secure preview, lock this contact through completion
    std::optional<Spike> nail;     // Nail and DrawNail preview: that nail as it would be
    double hold_kg = 0, turn = 0;  // what the joint then holds, and the worst share its joints are asked for
    int32_t mill_count = 0, mill_length_mm = 0; // finished stock, excluding waste and offcuts
    bool ok() const { return deny == Deny::None; }
};

// A piece that has just turned about its one nail, for showing it on the way. The record holds only the end.
struct Swinging {
    uint32_t id = 0;
    Member from;
    int32_t twist = 0;
    DVec3 pivot, axis;
    double turn = 0;
    int64_t tick = 0;
};

enum class TargetKind : uint8_t { Place, Water, Fire, Log, Pile, Member };
struct Target {                     // something within reach of a prompt
    TargetKind kind = TargetKind::Place;
    uint64_t id = 0;
    DVec3 at;
    double distance = 0;            // from the feet, flat
    std::string name;
    ItemId item = kEmptyHands;      // what a place gives, for an icon
    int32_t count = 0;              // units there. Fires: grams of fuel. Logs: kilograms.
    Order order;                    // the obvious thing to do, without a request number
    Preview preview;                // and whether that would work now
};
struct RecipeView {
    const Recipe* recipe = nullptr;
    Preview preview;                // what one run needs, gives and lacks
};
struct JobView {
    Do what = Do::None;
    uint64_t request = 0;
    double progress = 0;            // 0..1. Of a cut: this stroke, with contact at 1.
    int32_t ticks_left = 0;
    int32_t strokes = 0, left = 0;  // a cut: in all, and still to go with this one
    ItemId tool = kEmptyHands;      // a cut
};
struct RopeView {
    bool tied = false;
    uint32_t log = 0;
    std::vector<DVec3> path;        // hand to knot, bent around trunks. Empty when an end is held by hand.
    bool hand = false;              // no rope: one end is held up and dragged
    double at = 0;                  // the knot or the hands, 0 butt to 1 tip
    double lift_kg = 0;             // weight in the hands
    double slack_m = 0, tension_n = 0;
    double over_m = 0;              // drawn out past its stretch
    DVec3 pull;                     // which way the rope leaves the hand. Zero without one.
    double effort = 0;              // 0..1 of what the person can pull unbraced, smoothed
    bool braced = false;
    std::vector<uint32_t> load; // lead piece followed by the lashed boards
    size_t stack = 1;               // boards lashed into one stack, the lead at the bottom
    double mass_kg = 0;             // of everything that comes along
    bool caught = false;            // the log hangs on a tree or rock
};
struct LashView {                   // a rope between two pieces, where it is now
    uint32_t id = 0, piece_a = 0, piece_b = 0;
    DVec3 a, b;                     // the points on their axes
    double length = 0;              // between them when it is taut
    double slack_m = 0, tension_n = 0;
};
struct FieldView {
    Snapshot body;
    int32_t rain_pct = 0;
    int32_t felt = 0;               // tenths of a degree C, with fire, wind-still shelter and effort
    double warmth = 1;              // 0..1
    JobView job;
    Load pack;                      // with timber in the pack
    uint32_t shoulder = 0;          // the log on the shoulder
    double pace = 1;                // 0..1: how much of the walking speed the load leaves
    double footing = 1;             // the same for the ground underfoot: above 1 on a path
    bool run = true;                // false: too much in hand to run
    double strain = 0;              // 0..1 of what the arms can do
    uint64_t strikes = 0;           // strokes landed since the field was loaded
    RopeView rope;
};

// A stem taken over from the forest once it is down, or while it hangs in another tree.
struct StemFact {
    Timber timber;                  // the whole usable stem as one round piece, see whole_stem()
    int64_t branches_cm3 = 0;
    int32_t crown_mm = 0;
    DVec3 butt, tip;
    uint64_t holder = 0;            // 0: on the ground
    double held_at = 0;             // metres from the butt
};
// The usable stem by the live taper, uncut. False when the tree is too thin to use.
bool whole_stem(const eco::TreeDimensions& d, const TimberRules& r, uint64_t tree, eco::Species species, const Uuid& id, Timber& out);

class Field {
public:
    Field(const FieldConfig& config, const FieldWorld& world, const HeightSource& heights, IdSource& ids);

    // Returns false to refuse a change. Not set: everything is accepted and nothing is stored.
    void set_commit(std::function<bool(const Change&)> f) { commit_ = std::move(f); }
    // Once per stored change, in order, before the first step. False leaves the state as it was.
    bool replay(const Change& c, std::string& err);

    void step(const Walker& who, const std::vector<Order>& orders, std::vector<Report>& out);
    // Runs until the job in hand ends, for resting. Returns the ticks that passed.
    int64_t fast_forward(const Walker& who, int64_t most, std::vector<Report>& out);
    // The weather on screen, when it is not the simulated one: fires, warmth and wet ground must follow what
    // the player sees. Nothing: use the simulated weather.
    void set_sky(std::optional<Weather> w) { sky_ = w; }
    // Changes the environment for subsequent ticks, including fast-forward and warmth.
    void set_local_climate(const Climate& c) { cfg_.climate=c; look_up_weather(); }
    // Moves the clock forward to the next time it is this hour, 0 to 24. Only the time of day moves: nothing
    // burns, cooks, grows back or gets hungry. False for a time that is not a number.
    bool set_hour(double hour);

    // The forest's side. adopt() hands over a stem that is ready to be worked, once per tree, at any time
    // between steps: a job in hand goes on. Call support_changed() after
    // a standing tree or a rock has left the FieldWorld: what hung in it or leaned on it comes down on the
    // next step. A loaded game checks this once by itself.
    Report adopt(const StemFact& stem);
    bool record_kill(uint64_t key, AnimalKind kind, DVec3 at);
    bool scavenge(uint64_t key, DVec3 at);
    bool graze(DVec3 at);
    bool discover(DVec3 centre, uint32_t id, bool pair);
    bool befriend(uint64_t key,DVec3 at,AnimalKind kind=AnimalKind::Wolf);
    bool command_pet(uint64_t key,DVec3 at);
    // Ties a led horse to one tree, member or log within reach of both.
    bool hitch(uint64_t key,DVec3 horse,const HitchKnot& knot);
    // Where a knot sits now, with the axis and girth of what it goes round. None once that is gone. A tree
    // that is still streaming in keeps its recorded place.
    struct Tether { DVec3 p,axis; double radius=0; };
    std::optional<Tether> tether(const HitchKnot& knot) const;
    // Fixtures: a pulley block or a torch fixed by hand to a tree, a built piece or a log within reach. The
    // reason it cannot be, or empty. mount() gives the new fixture's number, 0 when it was not done.
    std::string mount_problem(ItemId item, const HitchKnot& on) const;
    uint32_t mount(ItemId item, const HitchKnot& on, bool lit = false);
    bool unmount(uint32_t id);  // back into the pack. Not while a load is tied off on it.
    // Fire: a lit torch held to a tree, a log, a built piece, a camp or the ground. `at` is where it is held: on a
    // tree, any point of the trunk. The reason it will not catch, or empty; ignite() gives the fire's number, 0 if not.
    std::string ignite_problem(BurnOn on, uint64_t what, const DVec3& at) const;
    uint32_t ignite(BurnOn on, uint64_t what, const DVec3& at);
    double blaze_heat(const Blaze& b) const;                 // 0 to 1: catching, full, dying down
    std::optional<DVec3> blaze_point(const Blaze& b) const;  // the heart of it now; none once its fuel has gone
    bool burns(BurnOn on, uint64_t what) const;              // on fire now
    int32_t blaze_life(BurnOn on, uint64_t what, const DVec3& at) const;  // ticks, 0 for nothing that burns there
    bool burning_player() const { return scorched_; }       // the player stood in fire this half second
    // Where it is now: a block's sheave hangs under a beam or beside a trunk, and follows a log that moves.
    // None once what held it is gone.
    std::optional<DVec3> fixture_point(const Fixture& f) const;
    // What a block can lift there: the provisional 30 t, or less where the beam would bend too far or the tree
    // is thin. 0 on a beam that is not fixed in place yet.
    double hoist_limit_kg(const Fixture& f) const;
    bool line_clear(const DVec3& from, const DVec3& to, uint32_t except_member = 0) const;  // nothing built in the way
    // The load on the rope that runs through Walker::block, tied off there so it stays up when you go, and taken
    // back in hand at that block. Saving ties off a load that hangs.
    bool belay();
    bool take_line(uint32_t fixture);
    bool load_hangs() const;  // the load on the block is off the ground
    bool lose_wolf(uint64_t key,DVec3 at);
    // One shot. The arrow is gone from the pack and the bow a little older; `cost` is energy in milli-points.
    // `broke` tells whether the bow came apart with it.
    bool loose(ItemId bow,ItemId arrow,double draw,int32_t cost,bool* broke=nullptr);
    bool exert(int32_t cost) { return body_.tire(cost); }
    double worn(ItemId bow) const;                        // 0 new, 1 spent
    uint32_t lodge(ItemId arrow,DVec3 point,DVec3 way);   // its number, 0 when that could not be saved
    bool lose_arrow(ItemId arrow);
    bool drop_shaft(uint32_t id,DVec3 point,DVec3 way);   // what it was in is gone
    bool gather(uint32_t id);                             // back into the pack, from within reach
    bool heal();
    bool fill_body();  // every meter full: creative mode
    // The nearest picked plant within `radius` of `p` that has not grown back: its key and where it stands.
    std::optional<std::pair<uint64_t, DVec3>> regrowing(const DVec3& p, double radius) const;
    bool refill();
    bool supply_timber(const DVec3& feet, const DVec3& forward);
    void injure(int32_t amount) { if (body_.harm(amount)) dirty_=true; }
    void nudge_frame(DVec3 p,double radius);
    void support_changed() { supports_changed_ = true; }
    // Writes the running state: before a pause, a departure or closing. Loose logs are laid to rest first.
    bool save();

    Preview preview(const Order& o) const;             // from where the person stood last
    uint32_t top_board(const Log& l) const;           // same id unless another board lies on it
    Handling handle(const Log& l, int end = -1) const;  // how the person could move it now
    Placement preview_place(uint32_t log, const DVec3& at, const DVec3& dir, bool manual=false, bool snap=true) const;  // for a ghost
    bool preview_down(const Order& o, Log& lies) const;                              // PutDown: how it would lie
    std::vector<Target> nearby(double radius, size_t most = 16) const;               // nearest first
    std::vector<RecipeView> crafting() const;          // every recipe, makeable or not
    FieldView view() const;
    const FieldState& state() const { return s_; }
    const std::vector<Swinging>& swings() const { return swings_; }  // of this visit, oldest first
    const FieldRules& rules() const { return cfg_.rules; }
    int64_t tick() const { return body_.state().tick; }
    uint64_t next_request() const { return std::max({seen_, s_.last_request, body_.state().last_request}) + 1; }
    bool unsaved() const { return dirty_; }            // the running state is ahead of the store
    uint64_t hash() const { return state_hash(s_); }   // of the state as last saved
    const std::optional<Fall>& last_fall() const { return fall_; }  // a freed tree's path, for its animation
    const std::string& fault() const { return fault_; }  // why the last change failed its own check. Always a bug.
    std::vector<std::pair<uint32_t, LogBody>> moving() const;       // logs that slide or roll right now
    std::vector<LashView> lashings() const;
    std::vector<uint32_t> lashed_to(uint32_t id) const { return lashed_load(s_, id); }  // every piece of the same load, this one first

private:
    struct Plan {
        Change change;
        int32_t ticks = 0;
        Deny deny = Deny::None;
        std::string text;
        std::vector<Stack> missing;
        std::optional<Fall> fall;
        std::vector<uint32_t> wake;  // logs that may roll afterwards
        double hold_kg = 0, turn = 0;  // Nail
        int32_t strokes = 0;         // a cut: in all
        Mark mark;                   // and how far it was before this stroke
        ItemId tool = kEmptyHands;
        DVec3 at;
        int32_t tire = 0;            // energy taken when it is done, in milli-points
        int32_t step() const { return (999 + strokes) / strokes; }
        int32_t left() const { return (999 - mark.done + step()) / step(); }
        uint32_t made = 0;
    };
    struct Job {
        Order order;
        int32_t done = 0, ticks = 0;
        DVec3 feet;
        bool meal = false;           // Survival runs it
        int32_t strokes = 0, left = 0;
        ItemId tool = kEmptyHands;
    };
    struct Loose {
        LogBody body;
        Rope rope;
        std::vector<uint32_t> boards;
        bool caught = false;
        int32_t ticks = 0;
    };
    struct TilePlaces {
        std::vector<Node> nodes;
        std::vector<DVec3> at;
    };

    Plan plan(const Order& o) const;
    void plan_camp(const Order& o, Plan& p) const;
    void plan_fire(const Order& o, Plan& p) const;
    void plan_wood(const Order& o, Plan& p) const;
    void plan_cut(const Order& o, const Log& l, Plan& p) const;
    void in_strokes(Plan& p, const Log& l, Do cut, int32_t at, int32_t strokes, ItemId tool) const;
    bool lay_boards(const Log& from, const std::vector<Cut>& cuts, Plan& p) const;
    bool clear_strip(const DVec3& a, const DVec3& b, double half_width, uint32_t but, const std::vector<Log>& also, uint32_t bed_id=0) const;
    void plan_frame(const Order& o, Plan& p) const;
    void plan_sever(const Order& o, Plan& p) const;
    void halves(const Member& m, int32_t x, int32_t gone, uint64_t seed, Change& c) const;
    void plan_nail(const Order& o, Plan& p) const;
    bool in_reach(const DVec3& at, double reach, Plan& p) const;
    bool afford(const std::vector<Stack>& need, Plan& p) const;
    bool carry(Plan& p, const Load& timber = {}) const;
    void add_pile(Change& c, const DVec3& at, const std::vector<Stack>& items, uint32_t& next_id) const;
    void drop_members(const std::vector<uint32_t>& ids, Change& c) const;
    Uuid new_id(uint64_t request, uint32_t entity) const;

    Deny commit(Change& c);
    Report carry_out(Plan& p);
    void begin(const Order& o, std::vector<UseCommand>& meals, std::vector<Report>& out);
    void finish(std::vector<Report>& out);
    void stop(const std::string& why, std::vector<UseCommand>* meals, std::vector<Report>& out);
    void live_body(const std::vector<UseCommand>& meals, std::vector<Report>& out);
    void burn_fires(std::vector<Report>& out);
    void burn_blazes(std::vector<Report>& out);  // grow, spread, go out and burn away; and burn whoever stands in fire
    bool scorched_ = false;
    void feel_cold();
    void move_logs(std::vector<Report>& out);
    void wake(uint32_t id);
    void tie(const Order& o);
    void let_go();
    bool covered(const Log& l) const { return top_board(l) != l.id; }
    bool stack_on(const Log& base, const DVec3& at, Log& l, bool& supported) const;
    void bed(Change& c) const;
    bool supports_timber(const Log& l, const std::vector<uint32_t>& load = {}) const;
    std::vector<uint32_t> boards_for(const Order& o) const;
    std::vector<std::pair<uint32_t,LogBody>> unpack(uint32_t lead,const LogBody& b) const;
    struct Taut { double length = 0, slack = 0, tension = 0; };
    HaulTick haul_loose(const std::vector<uint32_t>& load, const HaulRules& r, const DVec3& hand, double energy, bool wet);
    bool settle(const std::vector<uint32_t>& load);
    LogBody body_now(uint32_t id) const;  // where it is while it moves
    bool lashed(uint32_t id) const { return lashed_load(s_, id).size() > 1; }
    void check_supports(std::vector<Report>& out);
    bool check_joints(const std::vector<Standing>& all, const std::set<uint32_t>& waiting, std::vector<Report>& out);
    void check_hitches(std::vector<Report>& out);
    void check_fixtures(std::vector<Report>& out);
    LogBody member_body(const Member& m) const;
    void look_up_weather();

    bool lookup(uint64_t tile, NodeKind kind, uint32_t index, Node& out) const;
    const TilePlaces& places(const Tile& t) const;
    std::vector<Tile> tiles_near(double r) const;
    const Node* find_place(uint64_t key, DVec3& at) const;
    const Log* shouldered() const;
    std::vector<Member> frame() const;
    std::vector<Swinging> swings_;
    bool still(uint32_t id) const;
    double energy() const;
    Exertion effort() const;
    int32_t felt() const;
    LogBody body_of(const Log& l) const;
    std::vector<LogBody> neighbours(const std::vector<uint32_t>& load, const LogBody& body) const;
    Stem stem_of(const Log& l) const;

    FieldConfig cfg_;
    ForageConfig forage_;
    const FieldWorld& world_;
    const HeightSource& heights_;
    IdSource& ids_;
    std::function<bool(const Change&)> commit_;
    FieldState s_;                   // fires are live, everything else as last saved
    Survival body_;
    int32_t warmth_ = kFullWarmth;
    std::optional<Weather> sky_;
    Weather weather_;
    Walker who_;
    std::optional<Job> job_;
    uint64_t seen_ = 0;              // highest request accepted, saved or not
    std::map<uint32_t, Loose> loose_;  // logs in motion, and the one on the rope
    std::map<uint32_t, Taut> taut_;      // the lashings of what moves now
    uint32_t tied_ = 0;
    std::optional<DVec3> hoist_;
    uint64_t strikes_ = 0;
    double pace_ = 1;
    double effort_ = 0;              // of the pull, for RopeView
    bool caught_ = false;
    std::optional<Fall> fall_;
    std::string fault_;
    std::set<uint32_t> knocked_;
    bool dirty_ = false, save_failed_ = false, supports_changed_ = true, supports_waiting_ = false;
    uint64_t settled_source_revision_=0;
    mutable std::map<uint64_t, TilePlaces> tiles_;
};

// Leaving the field without losing anything. The wish is kept, so a key pressed while the last change is
// still being written is not forgotten, and a failed write never lets the player go.
struct LeaveGate {
    enum class State : uint8_t { Stay = 0, Saving, Ready, Failed };
    void ask() { wanted_ = true; }
    void stay() { wanted_ = false; }
    bool wanted() const { return wanted_; }
    // `pending`: changes not yet on disk. `failed`: the writer has stopped. `unsaved`: call Field::save().
    State update(bool unsaved, bool pending, bool failed) const {
        return !wanted_ ? State::Stay : failed ? State::Failed : unsaved || pending ? State::Saving : State::Ready;
    }
    static const char* text(State s) {
        switch (s) {
            case State::Saving: return "Saving before you leave";
            case State::Failed: return "The last changes could not be saved, so you cannot leave yet";
            default: return "";
        }
    }

private:
    bool wanted_ = false;
};

}  // namespace forge::play
