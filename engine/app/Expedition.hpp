#pragma once

#include "app/WorldForgeNature.hpp"
#include "app/WorldForgePack.hpp"
#include "forge/geo/Frames.hpp"
#include "physics/Physics.hpp"

#include <atomic>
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
    void open(const fs::path& file, const std::string& world, std::function<void(const TripJson&)> replay);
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
    void input(bool captured, bool scripted);
    void tick(Game& game);
    void draw(Renderer& r, const Camera& cam, Game& game, float alpha);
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
    struct Cluster { DVec3 center; std::vector<Site> sites; std::vector<DVec3> rocks; };
    static constexpr int cost = 16, unit = 50000, duration = 92;
    static constexpr std::uint64_t treeTag = 0x5452000000000000ULL;
    PhysicsWorld& physics;
    WorldForgeNature& nature;
    const forge::HeightSource& ground;
    forge::LocalFrame frame;
    forge::eco::StandConfig cfg;
    forge::play::TreeSim sim;
    CampStore store;
    std::map<std::uint64_t, Cluster> clusters;
    std::map<std::uint64_t, std::uint32_t> trunks;
    std::vector<std::uint32_t> hutBodies;
    std::vector<Hut> huts;
    std::vector<std::shared_ptr<GpuMaterial>> mats;
    std::vector<std::vector<const GpuMaterial*>> slots;
    std::shared_ptr<GpuMesh> cube, ball, log;
    std::vector<std::pair<Vec3,Vec3>> walls;
    DVec3 feet{}, nearOrigin{1e9,0,0};
    float facing = 0;
    std::uint64_t gatherSite = 0, aim = 0, serial = 0;
    std::int64_t now = 0, lastSwing = -60, milled = 0;
    int turn = 0, messageUntil = 0;
    bool build = false, held = false, craft = false, collect = false, rotate = false, toggle = false, place = false;
    unsigned prev = 0;
    bool book = false;
    Hut ghost;
    std::string message, why, region;
    double boundary = 1050;
    DVec3 local(forge::DVec3 pos) const;
    forge::DVec3 global(DVec3 pos) const;
    double groundY(double x, double z) const;
    void nearby();
    void body(const Tree& rec);
    void construct(Hut hut);
    std::string check(Hut& hut) const;
    void notify(std::string s);
    void replay(const TripJson& op);
    std::int64_t stock() const;
    int kits() const { return int(milled/unit) - int(huts.size())*cost; }
    forge::play::RestPose rest(const Tree& tree) const;
    void art(Renderer& r, const fs::path& dir);
};
} // namespace bm
