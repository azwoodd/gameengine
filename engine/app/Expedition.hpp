#pragma once
#include "app/Wardrobe.hpp"

#include "app/WorldForgeNature.hpp"
#include "app/WorldForgePack.hpp"
#include "app/Cordage.hpp"
#include "app/RopeBody.hpp"
#include "forge/geo/Frames.hpp"
#include "physics/Physics.hpp"

#include "forge/gameplay/Archery.hpp"
#include "forge/gameplay/Field.hpp"
#include "forge/gameplay/Wildlife.hpp"
#include "gameplay/Input.hpp"
#include <ostream>
#include <atomic>
#include <unordered_map>
#include <set>

struct ImFont;
#include <condition_variable>
#include <deque>
#include <mutex>
#include <thread>

struct sqlite3;
namespace bm {
inline constexpr unsigned oneEndKey=1u<<28;
class BowArt;
class Game;
struct FieldGlove;
struct PalmRig;
using TripJson = nlohmann::json;

WorldTerrain expedition_terrain(const TripJson& world, const fs::path& dir);

// Single writer owns the new-mode database after replay. A batch commits as one
// durable prefix. No writer object has access to live game state.
class CampStore {
public:
    CampStore() = default;
    ~CampStore();
    void open(const fs::path& file, const std::string& world, std::function<void(const TripJson&)> replay,
              bool legacyRead=false,bool verifyOnly=false);
    bool flush();
    bool enqueue(const TripJson& op);
    bool pending() const { return queued != 0; }
    bool backlogged() const { return queued >= 96; }
    std::atomic<bool> failed{false};
private:
    void writer();
    sqlite3* db = nullptr;
    std::thread thread;
    std::condition_variable cv;
    std::mutex mutex;
    bool stop = false;
    std::deque<Bytes> queue;
    std::atomic<int> queued{0};
    std::string chain;
    std::int64_t seq = 0;
};

class Expedition {
public:
    Expedition(PhysicsWorld& physics, Renderer* renderer, WorldForgeNature& nature, const forge::HeightSource& ground,
               forge::LocalFrame frame, std::uint64_t seed, const fs::path& dir, const TripJson& doc);
    ~Expedition();
    const forge::play::FieldState& terrainState() const { return session->state(); }

    void scatter(NatureTile& tile, DVec3 offset, const forge::Tile& owner) const;
    void attach(std::uint64_t key, NatureTile& tile, DVec3 offset);
    void detach(std::uint64_t key);
    void event(const SDL_Event& e, bool captured);
    void input(InputState& controls, bool captured, bool scripted);
    void atmosphere(Lighting& light) const;
    void setHour(double hour);
    WorldForgeNature::Basin basin(double x,double z) const;
    Vec3 surfaceCurrent(double x,double z) const;
    WorldForgeNature::Basin initialBasin(double x,double z) const;
    DVec3 surveyTarget(DVec3 focus) const { return pendingGround.value_or(focus); }
    bool onLand() const { return !pendingGround && !noclip && !landAdmin && !swimming && !status.collapsed; }
    double blanket() const { return snowBody!=~0u?.24*surfaceCover:0.; }
    DVec3 snowCentre() const { return snowOrigin; }
    bool paused() const { return pauseOpen; }
    forge::play::LeaveGate::State departure() const { return leave.update(session->unsaved(),store.pending(),store.failed); }
    bool returnToAtlas() const { return departure()==forge::play::LeaveGate::State::Ready; }
    bool canMarkWalk() const {
        return visitOpen && onLand() && !store.failed && !store.pending() &&
               !view.job.request && !view.shoulder && !view.rope.tied;
    }
    bool finishVisit();
    float localHour() const { return float(status.clock.hours()); }
    void tick(Game& game);
    void draw(Renderer& r, const Camera& cam, Game& game, float alpha);
    void camera(Camera& cam, Game& game, float alpha) const;
    std::ostream* filmAudio=nullptr; // Optional 24 kHz mono float export, 400 samples per simulation tick.
    void hud() const;
    bool action(Game& game, const std::string& cmd, double t, TripJson& results, bool& failed);
    TripJson report() const;
    double fieldMs=0;                    // time in the field rules this frame, for the slow-frame log
    // Time in each part of tick() this frame, so a slow frame's log line names the part (names in Expedition.cpp).
    static constexpr int kTickParts=11;
    double tickMs[kTickParts]{};
    std::string slowestParts() const;    // "trees 210, wood 40, scan 12": the three costliest parts this frame
private:
    using Site = forge::eco::TreeSite;
    using Tree = forge::play::TreeRecord;
    struct Ids : forge::play::IdSource {
        forge::play::Uuid make(std::uint64_t, std::int64_t) override;
    } ids;
    struct Hut { DVec3 p; int turn = 0; };
    struct Rock { DVec3 p; Vec3 up; float scale, yaw; std::uint32_t body=~0u; int strikes=0;
        forge::play::Spot centre() const {
            auto q=p+DVec3(up)*(.06*scale);
            return forge::play::spot({q.x,q.y,q.z});
        }
    };
    struct Cluster { DVec3 center; std::vector<Site> sites; std::vector<Rock> rocks; };
    static constexpr int cost = 16, unit = 50000, duration = 92;
    static constexpr std::uint64_t treeTag = 0x5452000000000000ULL;
    static constexpr std::uint64_t stumpTag = 0x5354000000000000ULL;  // solid to walk into, low enough to reach over
    PhysicsWorld& physics;
    WorldForgeNature& nature;
    const forge::HeightSource& ground;
    forge::LocalFrame frame;
    forge::eco::StandConfig cfg;
    forge::play::TreeSim sim;
    CampStore store;
    void openVisit(const fs::path& saves,const std::string& identity);
    void validateReplay();
    bool restoredField=false,visitOpen=false;
    std::map<std::uint64_t, Cluster> clusters;
    std::vector<Site> plantings;
    size_t matureTrees=0;
    void growTrees();
    std::map<std::uint64_t, std::uint32_t> trunks;
    std::vector<std::uint32_t> hutBodies, campBodies;
    // Rain stops on whatever solid is overhead: a roof, a deck, a built beam, a log. Half-metre cells around the
    // camera hold the height of the first solid a ray from the sky meets, ground and trees excepted.
    struct RainCover { std::int64_t key=INT64_MIN, stamp=-1000000; float top=-1e9f; };
    std::vector<RainCover> rainCover=std::vector<RainCover>(4096);
    float coverTop(double x,double z,double above,int& budget);
    int rainUnderCover=0;  // drops the last drawn frame left out under cover
    static constexpr float cabinSill=.13f;
    // A plank cot along the right-hand wall of a finished cabin, head to the back wall (Aaron, 16 December: beds
    // you can sleep in). Its centre in the cabin's frame, on the floor; the mattress top stands kCotTop over it.
    static constexpr Vec3 kCot{.98f,0,-.42f};
    static constexpr float kCotTop=.46f;
    // Tackle supplied with the demonstration cabin. No inventory or timber
    // ownership changes hands. On a new visit the ladder is always accessible.
    struct Ladder {
        static constexpr float axisX=.375f, drumZ=-3.477f, axle=1.97f, radius=.168f;
        static constexpr int duration=210;
        static constexpr float pitch=.273f;
        // Aaron's winch (assets/winch-v1, written by scripts/worldforge/winch_pack.py) hangs under the outrigger
        // arms. Deck coordinates of its pivots, the drum barrel the ladder winds onto, and the base rail's outer
        // top edge the ladder hangs over. The rails and plank rungs gain .005 m of radius per radian wound.
        static constexpr float winchAxle=1.70101f, winchX=.27379f, frameY=1.41316f, frameZ=-3.47546f;
        static constexpr float pinionY=1.58575f, pinionZ=-3.64678f, pawlX=-.15897f, pawlY=1.87663f, pawlZ=-3.29957f;
        static constexpr float barrel=.1275f, layer=.005f, lipZ=-.1885f, lipY=1.5167f, winchLength=1.68f;
        static constexpr int winchRungs=6;
        bool raised=false;
        float wound=0;
        int climb=0, direction=0;
        DVec3 foot{}, landing{}, start{};
    } ladder;
    void stepLadder(Game& game);
    void woodWinch(const std::vector<const GpuMaterial*>& wood);  // the winch takes the cabin's wood
    bool winch() const;                                              // Aaron's winch model is loaded
    struct FixedTorch { DVec3 plate,grip,head; Quat holder,torch; };
    std::optional<FixedTorch> fixedTorch(const forge::play::Fixture& f) const;  // the holder on its host, the torch in its rings
    void fixtureArt(Renderer& r,const Camera& cam);
    std::optional<forge::play::HitchKnot> mountAim() const;  // the tree, built piece or log in view, to fix something to
    uint32_t aimFixture() const;                           // the block or torch in view and in reach, 0 for none
    bool fixtureKeys(unsigned& press);
    // What a lit torch held out sets alight: the tree, built piece, log or camp in front and in reach, else the
    // ground where the eyes meet it, else the ground just in front of the feet.
    struct FireAim { forge::play::BurnOn on=forge::play::BurnOn::Ground; std::uint64_t what=0; forge::DVec3 at{}; };
    FireAim fireAim() const;
    int64_t torchDip=-1000;  // tick the torch was last held out to something; it dips to it and back
    bool torchDipLow=false;  // to the ground, rather than ahead
    uint32_t pulley=0;
    forge::DVec3 blockAt{};
    int windHoist=0;
    uint32_t blockLine=0;    // a block fixed up earlier that the rope in hand runs through, 0 for none
    int64_t blockTaken=-1000;
    void syncCamp();
    bool campKeys(unsigned& press,Game& game);
    void nudge(unsigned press,forge::DVec3& at,float yaw,float step=.10f) const;
    bool campMode=false, chestSide=false, freeLay=false;
    uint32_t chestId=0;
    int layTurn=0;
    float layYaw=0;
    bool fineFrame=false, frameSnap=true, fixedFrame=false, layBlocked=false;
    forge::DVec3 placementAnchor{};
    forge::play::Log layGhost;
    forge::play::Order proposal;
    std::string campHint,campHelp,campBlock;
    Vec3 trailMarker{};
    static constexpr unsigned campKey=1u<<20, leftKey=1u<<21, rightKey=1u<<22, upKey=1u<<23, downKey=1u<<24;
    bool prop(Renderer& r,const std::string& name,Vec3 p,Quat q,float scale=1);
    std::shared_ptr<GpuMesh> flysheet, looseSheet;
    std::shared_ptr<GpuMesh> bedPad, bedBag, bedPillow;  // the bedroll laid out in a pitched tent
    std::shared_ptr<GpuMesh> tarpSheet;  // a cloth pitched as a lean-to: ridge across the open front, back pegged down
    int dyeSlots=0;                      // the first of five dyed canvas finishes, in item order from RedCloth
    Cordage cordage;
    std::shared_ptr<GpuMaterial> ropeCloth;
    std::vector<const GpuMaterial*> ropeSlots;
    void loadRope(Renderer& r);
    std::map<uint64_t,RopeBody> ropes;  // by horse, and the one in hand
    static constexpr uint64_t haulRope=1;
    forge::play::RopeLine leadLine;  // of the horse in hand, from its halter to the hand
    forge::play::RopeLine leadShown; // the same from where the head and the hand are drawn this moment
    bool memoryTold=false;
    double leadOver=0;               // how far that is past its length
    void followLead();
    // Living things by animal key, the player under 0, as they were last posed.
    struct Posed { std::vector<PosedLimb> limbs; DVec3 centre; double reach=0,clock=-1; };
    std::map<uint64_t,Posed> living;
    void poseLimbs(uint64_t key,const std::vector<Limb>& limbs,const std::vector<Mat4>& pose,const Mat4& world,DVec3 camera,double clock);
    nlohmann::json ropeReport() const;
    mutable bool watchRopes=false;  // a check is running: measure every drawn frame and not only the reported ones
    const std::vector<DVec3>& hangRope(uint64_t key,double clock,DVec3 from,DVec3 to,double want,double most,double radius,
                                       const std::vector<DVec3>& path={});
    struct Flight {
        forge::play::Fall fall;
        forge::play::RestPose finalPose;
        int64_t start=0;
        bool struck=false;
    };
    std::pair<DVec3,DVec3> flightPose(const Tree&,const Flight&,float alpha) const;
    std::map<uint64_t,Flight> landing;
    Flight predictFall(const Tree& tree,const forge::play::Fall* releasing=nullptr) const;
    std::uint64_t hungNear=0;
    std::int64_t chipTick=-60;
    DVec3 chipPoint{}, chipOut{},impactAt{};
    DVec3 swingAt{},workAt{};
    Vec3 workAxis{};
    bool atTree=false,sawdust=false,bareImpact=false;
    struct Notch { float height,angle; };
    std::map<uint64_t,Notch> notches;
    float posture=0;
    bool swimming=false,jointNailed=false;
    int64_t doorTick=-1,jointTick=-1;
    int64_t impactTick=-1,stepTick=-1;
    uint64_t impactType=0;
    bool winterLight=false;
    struct Ambience;
    std::shared_ptr<Ambience> sound;
    void soundscape(bool start,float volume=0);
    std::vector<Hut> huts;
    std::vector<std::shared_ptr<GpuMaterial>> mats;
    std::vector<std::vector<const GpuMaterial*>> slots;
    struct Traveller;
    std::shared_ptr<Traveller> traveller;
    std::shared_ptr<GpuMesh> cube, ball, log, halfLog, quarterLog;
    std::vector<std::pair<Vec3,Vec3>> walls;
    DVec3 feet{}, nearOrigin{1e9,0,0};
    float facing = 0;
    int64_t torchLit = -1;   // tick the carried torch was lit at a fire; -1 while it is out (not saved: a reload finds it out)
    DVec3 torchHead{};       // where its burning head was last drawn, in the local frame
    int64_t torchDrawn = -1; // tick that head was drawn
    DVec3 bucketGrip{};      // the right palm carrying a held bucket by its handle, as drawn this frame
    float bucketYaw = 0;     // the carrier's body yaw that frame
    int64_t bucketGripDrawn = -1;
    Vec3 torchDrift{};       // which way its older fire is left behind: against the carrier's motion
    // One flicker drives both the flame's height and its light, so they pulse together. 0..1.
    static float torchFlicker(double s) {
        return .5f+.5f*float(.55*std::sin(11.3*s)+.30*std::sin(23.7*s+1.3)+.15*std::sin(41.0*s+.4));
    }
    float hammerFace = 0;
    int tiredHint = -1000;  // tick of the last "too tired to sprint" note   // 0..1: how far the drawn body turns to the camera's facing while nailing (eased per tick)
    std::uint64_t aim = 0, serial = 0;
    std::int64_t now = 0, lastPick = -60, lastSwing = -60, milled = 0;
    int messageUntil = 0;
    bool build=false, held=false;
    // Tools on loan are tracked individually in the field journal.
    enum Tool : forge::play::ItemId { Hands, Timber, Bundles, Berries, Bandage, Water, Split, Compass, Plan, Survey,
                                      Axe=forge::play::item::Axe, Saw, Hammer, Pick, Knife, Hoe, Rake, Chisel, Shovel };
    struct Slot { forge::play::ItemId id; int art; const char* name; const char* action; };
    static constexpr Slot tools[] = {
        {Axe,16,"Wood axe","Fell, limb and split"}, {Saw,17,"Hand saw","Cut across or saw boards"},
        {Hammer,18,"Hammer","Set timber"}, {Pick,19,"Pickaxe","Break rock"},
        {Knife,20,"Field knife","Cut brush"}, {Hoe,21,"Hoe","Turn earth"},
        {Rake,22,"Rake","Clear ground"}, {Chisel,23,"Chisel","Shape timber"},
        {forge::play::item::Rope,7,"Hauling rope","Tie at either end"}, {Shovel,21,"Wooden shovel","Move earth"}, {Hands,0,"Empty hands","Strike"}
    };
    Slot belt[10]{};
    forge::play::Belt inventory;
    void refreshPack();
    // The same physical key path is used by the expedition script and the live player.
    enum Button : unsigned {
        Recipes=512, Ring=1024, Rest=2048, Drink=4096, Cycle=8192, Track=16384,
        Eat=32768, Quench=65536, Cancel=131072, Fuel=262144, Rack=524288
    };
    struct Trail { forge::play::ItemId item; const char* name; };
    static constexpr Trail trails[]={{0,"Next goal"},{100,"Stone"},{101,"Sticks"},{102,"Fibre"},
        {103,"Berries"},{104,"Root"},{105,"Bark"},{120,"Water"},{1,"Campfire"},{160,"Iron ore"},{2,"Minerals"},{3,"Camp"},
        {4,"Deer"},{5,"Farm"},{6,"Carcass"}};
    std::vector<forge::play::Target> places;
    std::optional<forge::play::Target> focus;
    std::vector<forge::DVec3> waterSources;
    std::optional<forge::DVec3> destination;
    std::map<uint64_t,std::vector<forge::play::Node>> forage;
    std::optional<forge::DVec3> findSource(forge::play::ItemId item,forge::DVec3 from) const;
    void guide();
    void scan(bool cycle);
    uint32_t douseTarget() const;
    bool bucketKeys(unsigned& press,unsigned down);
    // A bucket dragged on a rope by its handle (Aaron, 16 December). Pulled hard, uphill or fast, it tips and spills.
    struct BucketTow {
        uint32_t id=0;
        forge::DVec3 at{};        // where it is, ahead of the saved record
        float yaw=0, tip=0;       // tip: 0 standing, 1 on its side, mouth towards the puller
        double risk=0, spill=0;   // builds while it is yanked; part portions spilling
        int spilled=0;            // portions lost since the last record
        int64_t tick=0, saved=0;
    };
    BucketTow tow;
    std::map<uint32_t,float> tippedBuckets;  // left lying on their side: the yaw they lie at, until lifted
    bool towStep(unsigned& press);
    void towCommit();
    int bucketNext=0,bucketPour=0,bucketDip=0;
    DVec3 bucketImpact{};
    bool acceleratedHeadless=false;
    int64_t coastTestOffset=0;
    int64_t previewTideStart=-1;
    std::int64_t bucketStart=0;
    float bucketMotion(int until) const {
        if (until<=now) return 0;
        const float t=std::min(1.f,float(std::min(now-bucketStart,until-now))/6.f);
        return t*t*(3.f-2.f*t);
    }
    void survivalKeys(unsigned press,bool use,Game& game);
    void markGoals(forge::play::Do what,const std::vector<forge::play::Stack>& items,int64_t day);
    void menuKey(int key);
    void collectKit();
    // Pointer coordinates are relative to the centre of the inventory panels.
    float packX=0,packY=0;
    int stockTop[2]={};
    mutable float hudTall=1071;    // height of the screen in the units the panels are drawn in
    void openStock();
    void stockPointer(float dx,float dy,int button,bool whole=false);
    void stockRelease();
    void stockWheel(int way);
    int stockFirst(int side) const;
    // Places in the pack and in each chest. They are the player's own business: kept beside the journal, never in it.
    static constexpr forge::play::ItemId PackedLog=1ull<<40;   // and above: a piece of timber on the pack, by its number
    forge::play::Slots bag;
    std::map<uint32_t,forge::play::Slots> chests;
    std::set<forge::play::ItemId> racked;                      // tools that have been given a quick slot once
    struct Lifted { int side=-1; size_t from=0; int64_t count=0; bool half=false,moved=false; float x=0,y=0; } lifted;
    int clickedCell=-1;
    int64_t clickedAt=-100;
    std::string placesKept;                                    // what the file says
    fs::path placesFile;
    const forge::play::Slots& slotsOf(int side) const;
    std::optional<std::pair<int,int>> stockCell() const;       // under the pointer: which side, which cell
    int beltCell() const;
    void transfer(int side,size_t from,int64_t count,int to=-1);
    void useStack(size_t cell,bool drop);
    void keepPlaces();
    void recallPlaces();
    std::vector<forge::play::RecipeView> recipeList() const;
    forge::play::Order cookOrder(const forge::play::Recipe& recipe) const;
    int row=0, track=0, fade=0, downTicks=0;
    unsigned goals=0, badges=0;
    std::map<uint64_t,bool> jointMaterials;
    bool northAmerica=false;
    std::optional<DVec3> pendingGround;
    bool noclip=false, progressOpen=false, landAdmin=false;
    bool cookbook=false, recipeBook=false;
    int page=0,cell=0;
    float matX=0,matY=0;
    void aimMat(float dx,float dy);
    std::vector<std::pair<std::string,forge::play::Order>> contextActions() const;
    std::array<forge::play::Stack,9> mat{};
    std::vector<forge::play::ItemId> ingredients() const;
    const forge::play::Recipe* matchPattern() const;
    void openMat();
    std::string craftNote;
    uint64_t targetId=0, lookedAt=0;
    std::string hint, task, objective;
    int artFor(forge::play::ItemId item) const;
    int sleepHours() const;
    forge::play::ItemId chosenCloth() const;  // the cloth held, else plain cloth, else the first dyed one carried
    int clothFinish(forge::play::ItemId cloth) const;
    bool wolfNearby() const;
    forge::DVec3 fireSite() const;
    static constexpr unsigned complete=63;
    static constexpr unsigned takeKit=64, viewKey=128, mapKey=256;
    Wardrobe wardrobe;
    struct FieldArt;
    std::shared_ptr<FieldArt> field;
    // Bow and arrows: the rules are in forge/gameplay/Archery.hpp, the rest of it in ExpeditionBow.cpp.
    static constexpr unsigned easeKey=1u<<27;  // the right mouse button: let the string down again
    struct Archer {
        forge::play::BowState now,was;        // this tick and the one before
        float raised=0,raisedWas=0;           // 0 carried low, 1 up to shoot
        float hand=0,handWas=0;               // 1 while the right hand is at the string
        std::vector<forge::play::Flight> flights;
        struct Stuck { forge::play::ItemId item=0; uint64_t body=0; int32_t limb=-1; Vec3 at,way{0,1,0}; };
        std::vector<Stuck> stuck;             // in living animals, in the space of a limb
        std::vector<forge::DVec3> strikes;    // since the animals last looked
        uint64_t serial=0,shots=0,hits=0;
        int64_t loosed=-1000,sound=-1000,struckTick=-1000,hitTick=-1000;
        double looseDraw=0,spread=0;
        forge::play::Struck struck=forge::play::Struck::Nothing;
        forge::DVec3 struckAt;
        uint32_t near=0;                      // an arrow within reach and in view
        bool begun=false;
        TripJson last;
        float aside=0;                        // tests only: the figure is drawn turned by this, to be seen from its side
        bool sighting=false,thirdBefore=false;// drawn, so looking along the arrow; the view to go back to after
        bool keepView=false;                  // tests only: leave the view as it is, to picture the archer
    } archer;
    struct BowHold {                          // one drawn frame of it, for whoever poses the archer
        const forge::play::BowDef* bow=nullptr;
        const char* clip="";                  // the movement, as named in the BowDef, and how far it has come
        float progress=0;
        float raised=0,hand=0,draw=0,shake=0;
        double back=0;                        // the string behind the grip
        bool arrow=false,nocking=false;
        Mat4 frame,shaft;                     // of the bow, and of the arrow: string end at the origin, point at -Z
        Vec3 grip,string,reach;               // for the left hand, where the string is, and where the right hand is to be
    };
    std::shared_ptr<BowArt> bowArt;
    std::string archerHint;
    bool bowOut() const { return forge::play::find_bow(selection.held) || !archer.flights.empty() || !archer.stuck.empty(); }
    forge::play::ArrowHit arrowMeets(const forge::DVec3& a,const forge::DVec3& b) const;
    bool archery(unsigned& press,unsigned down,Game& game);
    void shoot(Game& game,const forge::play::BowDef& bow,forge::play::ItemId arrow,const forge::play::BowTurn& turn);
    void land(const forge::play::Flight& f,const forge::play::Landing& out);
    void tendArrows(unsigned& press,Game& game,bool hands);
    bool sightBow(Game& game,forge::DVec3 target);
    TripJson archerReport() const;
    BowHold bowHold(float alpha) const;
    void poseArcher(std::vector<Mat4>& pose,const Vec3* bind,BowHold& hold,float look,float time,
                    const PalmRig& palms,float speed,float crouch) const;
    Mat4 archerGesture(BowHold& hold,Vec3 hip,Vec3 relaxed) const;
    void drawBow(Renderer& r,const BowHold& hold,const Mat4& at,bool shadow);
    void drawArcherView(Renderer& r,FieldGlove& glove,float yaw,float pitch,float speed,float time,float alpha);
    void drawArrows(Renderer& r,const Camera& cam,float alpha);
    std::shared_ptr<GpuUiImage> gearIcons;
    bool firstPerson=false, mapOpen=false, temperate=false, toolsPage=false, toolKey=false;
    bool mapKeyHeld=false, hasGear=false, nearKit=false;
    forge::play::LeaveGate leave;
    bool autoRefill=false, refillDue=false;
    bool creative=false;
    uint32_t bedSite=0;    // the tent whose bedroll the player lies in while resting
    int64_t bedSince=0;
    int64_t restDue=0;  // laid on a cot this frame: the rest begins a few frames on, where the body now is  // Aaron, 16 December: a proper creative/survival switch. Kept with the world's places.
    std::string adminMessage;
    bool pauseOpen=false, resume=false, coldLanding=false;
    enum Forecast { Auto, Sunny, Overcast, Wet, Mist, Flurries, ForecastCount };
    int forecast=Auto;
    forge::play::Weather sky() const;
    bool snowing() const;
    SnowSurface snow{};
    static constexpr uint64_t snowTag=0x534e000000000000ULL;
    uint32_t snowBody=~0u;
    std::shared_ptr<GpuMesh> snowMesh;
    std::vector<const GpuMaterial*> snowMaterials;
    MeshData snowData;
    DVec3 snowOrigin{};
    std::vector<float> snowGround;
    float surfaceCover=0;
    bool snowChanged=false, uploadSnow=false;
    double snowDepth(double x,double z) const;
    void updateSnow(Game& game);
    DVec3 lastStep{};
    unsigned nextMark=0;
    bool leftStep=false;
    void markSnow(DVec3 pos,float yaw,bool rake);
    void selectForecast(int mode);
    DVec3 bench{};
    int stones=0, fibre=0, cuts=0;
    bool stumpGone(std::uint64_t tree) const { return session->state().flushed.contains(tree); }
    // Hoe, rake and knife on the ground. R changes what the rake does.
    bool rakePath=false;
    forge::play::Order groundWork{};
    std::string groundHint;
    bool groundStale=true;
    DVec3 groundCentre{1e8,0,0};
    DVec3 groundSpot() const;
    bool groundTool() const { return selection.held==Hoe || selection.held==Rake || selection.held==Knife; }
    void workGround(unsigned press,bool use,bool hold);
    std::map<std::uint64_t,uint32_t> stumpBodies;
    static constexpr uint64_t woodTag=0x4652000000000000ULL;
    struct Solid {
        forge::play::Spot a,b;
        uint32_t body;
    };
    std::map<uint32_t,Solid> woodBodies;
    int64_t woodVersion=-1;
    bool woodMoving=false, horizontal=false, haulBrace=false, rackPage=false;
    uint32_t railStart=0, railEnd=0;
    int railSlide=0;
    double railSide=1;
    int frameLift=0, frameTilt=0, frameRoll=0;
    bool tiltWheel=false;
    int turn=0, cutMm=0, scroll=0, mapZoom=0;
    uint32_t cutId=0;
    forge::play::Order placement;
    forge::play::Placement ghostWood;
    forge::play::Log stackGhost;  // exact PutDown endpoints, only while a nearby stack is in view
    std::string timberHint,blocked;
    void syncWood();
    void adoptDown(const Tree& tree);
    bool timberKeys(unsigned& press,unsigned down,Game& game);
    // Joinery: the surface in view, the piece on it, and the nail about to be driven.
    struct Onto { uint32_t id=0; forge::play::SurfaceHit at; };
    Onto faceFrom;                           // the first end of a piece that goes from one surface to another
    std::optional<forge::play::Lay> faceLay;
    bool facePinned=false, faceOut=false, faceFix=false, faceInteract=false;
    int faceTurn=0, faceQuarter=0, faceSlide=0, faceTwist=0;
    uint32_t nailOn=0;
    bool nailReady=false, hammering=false;
    bool driving=false;                  // a started nail struck again is driven home blow by blow, button or not
    uint32_t hammerOn=0;
    int32_t hammerAt[3]{};
    std::optional<forge::play::Spike> nailGhost;
    forge::DVec3 nailAt, nailNormal;
    forge::play::Solid standing(const forge::play::Member& m) const;
    Onto faceAt(double far) const;
    bool faceKeys(unsigned& press,const forge::play::Timber& stock);
    void beside(forge::play::Lay& lay,const forge::play::Solid& piece,const forge::DVec3& n) const;
    bool nailKeys(unsigned& press,unsigned down,const Onto& on);
    std::optional<std::pair<forge::play::Spot,forge::play::Spot>> swinging(uint32_t id,int& twist,float alpha) const;
    float camera_yaw() const { return float(std::atan2(-gaze.x,-gaze.z)); }
    forge::play::Order tieAt(const forge::play::Log& l,bool bundle) const;
    forge::play::Order dragEnd(const forge::play::Log& l) const;
    double aimAlong(const forge::play::Log& l) const;
    uint32_t aimPiece(uint32_t but,double& along) const;
    int ropeSpot(const forge::play::Log& l,double along) const;
    uint32_t aimLashing() const;
    // How well a ray meets a piece: its distance along the ray, worse when it only passes beyond an end. Below
    // zero for a miss. `along` is where on the piece.
    static double aimRank(const forge::DVec3& from,const forge::DVec3& to,const forge::DVec3& a,const forge::DVec3& b,double wide,double& along);
    // Where the rope would go round, for the preview: on the piece in focus, and on a second one to lash to it.
    uint32_t knotId=0, joinId=0, jointRail=0, jointPost=0;
    int knotMm=0, joinMm=0;
    mutable DVec3 eye{};                     // the view last drawn
    mutable Vec3 gaze{};
    // Cutting. One press is one stroke. Holding repeats until the piece comes apart.
    enum class CutMode : uint8_t { Across, Boards, Beam, Halves, Billets };
    CutMode sawMode=CutMode::Across, axeMode=CutMode::Halves, cutMode=CutMode::Across;
    int splitTurn=0, aimMm=-1, cutRoute=0;
    // Hold-to-step is transient. Never journal a cut until the feet are in range.
    struct WorkStep {
        DVec3 goal{},mark{};
        int64_t until=0;
        uint64_t tree=0;
        bool manual=false;
    } approach;
    bool cutting=false, strikeNext=false;
    forge::play::Order stroke;
    forge::play::ItemId strokeTool=0;
    forge::play::Preview cutCheck;
    // Aaron's saw bench: one F keeps it sawing the fed log through, stroke after stroke, while the sawyer stays by it.
    bool benchFeed=false, benchBoards=false;
    forge::play::Preview benchCheck;
    std::int64_t benchChecked=-60;
    uint32_t benchSite=0, benchLog=0;
    std::int64_t cutChecked=-60, landedTick=-60;
    std::int64_t strokeStart=-60;
    uint32_t buildPiece=0;                   // on its way to the shoulder, to be built with
    std::int64_t buildAsked=0;
    float swingPhase(float alpha) const;     // -1 drawn back, 0 at rest, 1 at contact
    forge::play::Order putDown(uint32_t id) const;
    std::int64_t lastWork=-60;
    forge::play::Wildlife fauna{1050};
    // The trunk, rail or log a lead would go round: nearest the hand, with the horse still able to reach it.
    std::optional<forge::play::HitchKnot> hitchPoint(forge::DVec3 horse,forge::DVec3 from) const;
    void poseHorses(Game& game,const Camera& cam,float alpha);
    // The halter of one posed horse and its lead to `to`. A post has an axis and a radius to go round.
    void leadRope(Renderer& r,const Camera& cam,uint64_t horse,Vec3 to,Vec3 axis,float radius,
                  const std::function<void(Vec3,Vec3,float)>& cord);
    double wildlifeRadius=120.;
    int64_t hurtTick=-500;
    std::string injury;
    std::map<uint64_t,std::pair<int64_t,float>> fallAnimations;
    int64_t lastHunt=-120,hitTick=-500;
    bool chopping=false,cutBears=false;   // the axe cuts built timber across instead of taking it down
    struct Blow { uint64_t target=0; int64_t lands=0; forge::play::ItemId tool=0; } blow;  // on its way to an animal
    void landBlow(Game& game);
    forge::DVec3 hurtFrom;
    std::string wildHint;
    std::map<uint64_t,int> surveyed;
    double settled(DVec3 p) const;
    bool wildKeys(unsigned& press,unsigned down,Game& game);
    void surveyFarms();
    void loadField(Renderer& r);
    void drawField(Renderer& r, const Camera& cam, Game& game, float alpha, std::optional<Vec3>& ropePalm);
    void wildlife(Game& game);
    double floorAt(DVec3 p, double guess) const;
    bool usingTool() const { return selection.held>=Axe && selection.held<=Shovel; }
    Rock* facingRock();
    std::string rockHint;
    void fieldWork();
    using Hotbar = std::array<std::int64_t,forge::play::kWheelSlots>;
    Hotbar hotbar() const;
    std::int64_t count(forge::play::ItemId id) const;
    forge::play::ItemWheel wheel;
    forge::play::WheelInput taps{}, route{};
    forge::play::WheelView selection{};
    struct GroundView final : forge::play::FieldWorld {
        const Expedition& trip;
        explicit GroundView(const Expedition& e) : trip(e) {}
        bool ready(double x,double z,double radius) const override;
        double ground(double x,double z) const override;
        forge::play::Habitat habitat(double x,double z) const override;
        double initial_water_depth(double x,double z) const override;
        bool open_basin(double x,double z) const override;
        std::vector<forge::play::Trunk> trunks(double x,double z,double radius) const override;
        std::vector<forge::play::Boulder> boulders(double x,double z,double radius) const override;
        std::vector<forge::play::Stump> stumps(double x,double z,double radius) const override;
        bool blocked(const forge::DVec3& a,const forge::DVec3& b) const override;
        bool push_out(const forge::DVec3& a,const forge::DVec3& b,double radius,forge::DVec3& out) const override;
        bool sheltered(const forge::DVec3& p) const override;
    } terrain{*this};
    std::unique_ptr<forge::play::Field> session;
    forge::play::Climate sessionClimate;
    double latitude=0;
    uint64_t weatherSeed=0;
    std::string biome,difficulty="Surveying";
    std::string climateZone(double lat,double lon,int elev) const;
    void drainage(const fs::path& dir,Renderer* r);
    double streamMask(double x,double z) const;
    forge::play::Habitat forageHabitat(double x,double z) const;
    std::map<int,int> streamBeds;
    std::unordered_map<int,float> streamDistance; // signed metres on a half-metre lattice
    double streamBank(double x,double z) const;
    std::shared_ptr<GpuMesh> streams,puddles;
    std::shared_ptr<GpuMesh> changedLake,changedStream;
    Renderer::WaterMask waterMask;
    void updateDrawdown(Renderer& r,const Camera& cam);
    uint64_t drawnSourceRevision=0;
    forge::play::SurfaceWater waterDrawn;
    std::shared_ptr<GpuMaterial> liquid;
    int suppliesFound=0;
    double nearestWater=0;
    forge::play::FieldView view;
    forge::play::Snapshot status{};
    std::vector<forge::play::Order> orders;
    TripJson survey() const;
    std::uint64_t selections = 0, swings = 0;
    bool newCapture = false, bagDown = false, wideMap = false;
    bool controlsActive = false;
    double bearing = 0;
    std::shared_ptr<GpuUiImage> icons, chart;
    ImFont *bodyFont = nullptr, *titleFont = nullptr;
    void prepareHud(Renderer& r);
    std::shared_ptr<GpuUiImage> landingChart;
    struct Contours {
        DVec3 origin{};
        DdsImage image;
        std::vector<float> heights;
        int row=0;
        unsigned revision=0;
    } contours;
    unsigned chartRevision=0;
    DVec3 chartOrigin{};
    double chartSpan=4100;
    void relief(Renderer& r);
    void needs(Game& game);
    bool book = false;
    std::string message, region;
    double boundary = 1050;
    DVec3 local(forge::DVec3 pos) const;
    forge::DVec3 global(DVec3 pos) const;
    double groundY(double x, double z) const;
    void nearby();
    void body(const Tree& rec);
    void construct(Hut hut);
    void notify(std::string s);
    void replay(const TripJson& op);
    std::int64_t stock() const;
    int kits() const { return int(milled/unit) - int(huts.size())*cost; }
    forge::play::RestPose rest(const Tree& tree,DVec3 direction) const;
    void art(Renderer& r, const fs::path& dir);
    std::map<uint32_t,std::pair<forge::play::Timber,std::shared_ptr<GpuMesh>>> boles;
    std::vector<const GpuMaterial*> woodSlots, birchSlots;   // bark, split face, end grain
    std::vector<const GpuMaterial*> charSlots;               // the same, from a tree that burned: black bark
    // Derived from the existing cut history, including when loading older camps.
    struct GrainOrigin { int fromMM=0, lengthMM=0, quadrant=0; };
    std::map<uint32_t,GrainOrigin> grainOrigins;
    void traceTimber(const forge::play::Change& change);
    const GpuMesh* bole(Renderer& r,uint32_t id,const forge::play::Timber& t);
};
} // namespace bm
