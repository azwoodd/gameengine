#pragma once

#include "app/WorldForgeNature.hpp"
#include "app/WorldForgePack.hpp"
#include "forge/geo/Frames.hpp"
#include "physics/Physics.hpp"

#include "forge/gameplay/Field.hpp"
#include "gameplay/Input.hpp"
#include <atomic>
#include <set>

struct ImFont;
#include <condition_variable>
#include <deque>
#include <mutex>
#include <thread>

struct sqlite3;
namespace bm {
class Game;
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
    void scatter(NatureTile& tile, DVec3 offset, const forge::Tile& owner) const;
    void attach(std::uint64_t key, NatureTile& tile, DVec3 offset);
    void detach(std::uint64_t key);
    void event(const SDL_Event& e, bool captured);
    void input(InputState& controls, bool captured, bool scripted);
    void atmosphere(Lighting& light) const;
    void setHour(double hour);
    bool paused() const { return pauseOpen; }
    forge::play::LeaveGate::State departure() const { return leave.update(session->unsaved(),store.pending(),store.failed); }
    bool returnToAtlas() const { return departure()==forge::play::LeaveGate::State::Ready; }
    bool finishVisit();
    float localHour() const { return float(status.clock.hours()); }
    void tick(Game& game);
    void draw(Renderer& r, const Camera& cam, Game& game, float alpha);
    void camera(Camera& cam, Game& game, float alpha) const;
    void hud() const;
    bool action(Game& game, const std::string& cmd, double t, TripJson& results, bool& failed);
    TripJson report() const;
private:
    using Site = forge::eco::TreeSite;
    using Tree = forge::play::TreeRecord;
    struct Ids : forge::play::IdSource {
        forge::play::Uuid make(std::uint64_t, std::int64_t) override;
    } ids;
    struct Hut { DVec3 p; int turn = 0; };
    struct Rock { DVec3 p; Vec3 up; float scale, yaw; std::uint32_t body=~0u; int strikes=0; };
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
    std::vector<std::uint32_t> hutBodies;
    struct Flight {
        forge::play::Fall fall;
        forge::play::RestPose finalPose;
        int64_t start=0;
    };
    std::map<uint64_t,Flight> landing;
    Flight predictFall(const Tree& tree,const forge::play::Fall* releasing=nullptr) const;
    std::uint64_t hungNear=0;
    std::int64_t chipTick=-60;
    DVec3 chipPoint{}, chipOut{},impactAt{};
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
    std::uint64_t aim = 0, serial = 0;
    std::int64_t now = 0, lastSwing = -60, milled = 0;
    int messageUntil = 0;
    bool build=false, held=false;
    // Tools on loan are tracked individually in the field journal.
    enum Tool : forge::play::ItemId { Hands, Timber, Bundles, Berries, Bandage, Water, Split, Compass, Plan, Survey,
                                      Axe=forge::play::item::Axe, Saw, Hammer, Pick, Knife, Hoe, Rake, Chisel };
    struct Slot { forge::play::ItemId id; int art; const char* name; const char* action; };
    static constexpr Slot tools[] = {
        {Axe,16,"Wood axe","Fell, limb and split"}, {Saw,17,"Hand saw","Cut across or saw boards"},
        {Hammer,18,"Hammer","Set timber"}, {Pick,19,"Pickaxe","Break rock"},
        {Knife,20,"Field knife","Cut brush"}, {Hoe,21,"Hoe","Turn earth"},
        {Rake,22,"Rake","Clear ground"}, {Chisel,23,"Chisel","Shape timber"},
        {forge::play::item::Rope,7,"Hauling rope","Tie at either end"}, {Hands,0,"Empty hands","Strike"}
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
        {103,"Berries"},{104,"Root"},{105,"Bark"},{120,"Water"},{1,"Campfire"}};
    std::vector<forge::play::Target> places;
    std::optional<forge::play::Target> focus;
    std::vector<forge::DVec3> waterSources;
    std::optional<forge::DVec3> destination;
    std::map<uint64_t,std::vector<forge::play::Node>> forage;
    std::optional<forge::DVec3> findSource(forge::play::ItemId item,forge::DVec3 from) const;
    void guide();
    void scan(bool cycle);
    void survivalKeys(unsigned press,bool use,Game& game);
    void markGoals(forge::play::Do what,const std::vector<forge::play::Stack>& items,int64_t day);
    void menuKey(int key);
    std::vector<forge::play::RecipeView> recipeList() const;
    forge::play::Order cookOrder(const forge::play::Recipe& recipe) const;
    int row=0, track=0, fade=0, downTicks=0;
    unsigned goals=0;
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
    forge::DVec3 fireSite() const;
    static constexpr unsigned complete=63;
    static constexpr unsigned takeKit=64, viewKey=128, mapKey=256;
    struct FieldArt;
    std::shared_ptr<FieldArt> field;
    std::shared_ptr<GpuUiImage> gearIcons;
    bool firstPerson=false, mapOpen=false, temperate=false, toolsPage=false, toolKey=false;
    bool mapKeyHeld=false, hasGear=false, nearKit=false;
    forge::play::LeaveGate leave;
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
    int turn=0, cutMm=0, scroll=0, mapZoom=0;
    uint32_t cutId=0;
    forge::play::Order placement;
    forge::play::Placement ghostWood;
    forge::play::Log stackGhost;  // exact PutDown endpoints, only while a nearby stack is in view
    std::string timberHint,blocked;
    void syncWood();
    void adoptDown(const Tree& tree);
    bool timberKeys(unsigned& press,unsigned down,Game& game);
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
    uint32_t knotId=0, joinId=0;
    int knotMm=0, joinMm=0;
    mutable DVec3 eye{};                     // the view last drawn
    mutable Vec3 gaze{};
    // Cutting. One press is one stroke. Holding repeats until the piece comes apart.
    enum class CutMode : uint8_t { Across, Boards, Beam, Halves, Billets };
    CutMode sawMode=CutMode::Across, axeMode=CutMode::Halves, cutMode=CutMode::Across;
    int splitTurn=0, aimMm=-1, cutRoute=0;
    bool cutting=false, strikeNext=false;
    forge::play::Order stroke;
    forge::play::ItemId strokeTool=0;
    forge::play::Preview cutCheck;
    std::int64_t cutChecked=-60, landedTick=-60;
    uint32_t buildPiece=0;                   // on its way to the shoulder, to be built with
    std::int64_t buildAsked=0;
    float swingPhase(float alpha) const;     // -1 drawn back, 0 at rest, 1 at contact
    forge::play::Order putDown(uint32_t id) const;
    std::int64_t lastWork=-60;
    struct Creature {
        DVec3 p{}, prev{}, home{};
        float yaw=0, stride=0, speed=0, pitch=0, roll=0;
        int alarm=0, pause=0;
        bool spawned=false;
    };
    std::array<Creature,2> fauna{};
    void loadField(Renderer& r);
    void drawField(Renderer& r, const Camera& cam, Game& game, float alpha);
    void wildlife(Game& game);
    double floorAt(DVec3 p, double guess) const;
    bool usingTool() const { return selection.held>=Axe && selection.held<=Chisel; }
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
        std::vector<forge::play::Trunk> trunks(double x,double z,double radius) const override;
        std::vector<forge::play::Boulder> boulders(double x,double z,double radius) const override;
        std::vector<forge::play::Stump> stumps(double x,double z,double radius) const override;
        bool blocked(const forge::DVec3& a,const forge::DVec3& b) const override;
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
    std::map<int,int> streamBeds;
    std::shared_ptr<GpuMesh> streams;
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
    // Derived from the existing cut history, including when loading older camps.
    struct GrainOrigin { int fromMM=0, lengthMM=0, quadrant=0; };
    std::map<uint32_t,GrainOrigin> grainOrigins;
    void traceTimber(const forge::play::Change& change);
    const GpuMesh* bole(Renderer& r,uint32_t id,const forge::play::Timber& t);
};
} // namespace bm
