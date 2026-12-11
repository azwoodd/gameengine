// Streaming stability tests (no GPU): request identities and cancellation (B01), failed collision
// readiness and retry (B02), texture cache retirement (B04, headless bookkeeping) and bounded queues
// (B05). Every test builds a disposable revision store in a temp directory and drives the real
// AssetManager + World + PhysicsWorld. Worker timing is controlled with AssetManager::test_before_read
// (a gate that holds individual reads) instead of sleeps.
#include "physics/Physics.hpp"
#include "world/AssetManager.hpp"
#include "world/World.hpp"

#include <nlohmann/json.hpp>

#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <functional>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>

using namespace bm;
using json = nlohmann::json;

static int g_failures = 0, g_checks = 0;
#define CHECK(cond)                                                                    \
    do {                                                                               \
        ++g_checks;                                                                    \
        if (!(cond)) {                                                                 \
            ++g_failures;                                                              \
            std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);              \
        }                                                                              \
    } while (0)

constexpr std::uint32_t kNoBody = 0xffffffffu;

// ---------------------------------------------------------------- payload + store helpers

static void put32(Bytes& b, std::uint32_t v) {
    for (int i = 0; i < 4; ++i) b.push_back(std::uint8_t(v >> (8 * i)));
}
static void put64(Bytes& b, std::uint64_t v) {
    for (int i = 0; i < 8; ++i) b.push_back(std::uint8_t(v >> (8 * i)));
}
static void putf(Bytes& b, float f) {
    std::uint32_t v;
    std::memcpy(&v, &f, 4);
    put32(b, v);
}
static void put_magic(Bytes& b, const char* m) {
    for (int i = 0; i < 4; ++i) b.push_back(std::uint8_t(m[i]));
}

// OWPK 1.0 envelope: <4sHHIIQQ32s> = "OWPK", 1, 0, 64, 0, 64, len, sha256(payload).
static Bytes owpk(const Bytes& payload) {
    Bytes b;
    put_magic(b, "OWPK");
    b.push_back(1); b.push_back(0);  // u16 version major
    b.push_back(0); b.push_back(0);  // u16 version minor
    put32(b, 64);
    put32(b, 0);
    put64(b, 64);
    put64(b, payload.size());
    Digest d = sha256(payload);
    b.insert(b.end(), d.begin(), d.end());
    b.insert(b.end(), payload.begin(), payload.end());
    return b;
}

// COL1 box (contract 1.2): 64-byte header + half extents + centre.
static Bytes col1_box(Vec3 he, Vec3 c = {}) {
    Bytes b;
    put_magic(b, "COL1");
    put32(b, 1);
    put32(b, 3);
    put32(b, 0);
    put32(b, 0);
    put32(b, 2);  // concrete
    putf(b, c.x - he.x); putf(b, c.y - he.y); putf(b, c.z - he.z);
    putf(b, c.x + he.x); putf(b, c.y + he.y); putf(b, c.z + he.z);
    for (int i = 0; i < 4; ++i) put32(b, 0);
    putf(b, he.x); putf(b, he.y); putf(b, he.z);
    putf(b, c.x); putf(b, c.y); putf(b, c.z);
    return b;
}
// COL1 triangle mesh whose only triangle is degenerate (valid envelope, invalid geometry).
static Bytes col1_degenerate() {
    Bytes b;
    put_magic(b, "COL1");
    put32(b, 1);
    put32(b, 1);
    put32(b, 3);
    put32(b, 3);
    put32(b, 0);
    putf(b, 0); putf(b, 0); putf(b, 0);
    putf(b, 2); putf(b, 0); putf(b, 0);
    for (int i = 0; i < 4; ++i) put32(b, 0);
    for (float x : {0.f, 1.f, 2.f}) { putf(b, x); putf(b, 0); putf(b, 0); }  // collinear
    put32(b, 0); put32(b, 1); put32(b, 2);
    return b;
}
// GEO1: `quads` separate quads (4 points, 6 indices each), offset by `seed` to make digests distinct.
static Bytes geo1(std::uint32_t quads, float seed) {
    Bytes b;
    put_magic(b, "GEO1");
    put32(b, quads * 4);
    put32(b, quads * 6);
    for (std::uint32_t q = 0; q < quads; ++q) {
        float x = float(q % 256) * 2.f + seed * 0.001f, z = float(q / 256) * 2.f;
        for (auto [dx, dz] : {std::pair{0.f, 0.f}, {1.f, 0.f}, {1.f, 1.f}, {0.f, 1.f}}) {
            putf(b, x + dx); putf(b, 0); putf(b, z + dz);
        }
    }
    for (std::uint32_t q = 0; q < quads; ++q)
        for (std::uint32_t i : {0u, 2u, 1u, 0u, 3u, 2u}) put32(b, q * 4 + i);
    return b;
}
// DDS RGBA8 4x4 with 3 mips (DX10 header), filled with `fill`.
static Bytes dds_rgba(std::uint8_t fill) {
    Bytes b(148, 0);
    auto w32 = [&](std::size_t off, std::uint32_t v) { for (int i = 0; i < 4; ++i) b[off + i] = std::uint8_t(v >> (8 * i)); };
    std::memcpy(b.data(), "DDS ", 4);
    w32(4, 124);
    w32(12, 4);   // height
    w32(16, 4);   // width
    w32(28, 3);   // mips
    w32(76, 32);
    std::memcpy(b.data() + 84, "DX10", 4);
    w32(128, 28); // R8G8B8A8_UNORM
    w32(132, 3);
    w32(136, 0);
    w32(140, 1);
    b.insert(b.end(), 64 + 16 + 4, fill);
    return b;
}

static std::string uuid(std::uint32_t n) {
    char buf[40];
    std::snprintf(buf, sizeof buf, "00000000-0000-4000-8000-%012x", n);
    return buf;
}

struct TestStore {
    fs::path root;
    std::uint32_t next_uuid = 1;
    explicit TestStore(const std::string& name) : root(fs::temp_directory_path() / ("bobbin_streaming_tests_" + name)) {
        std::error_code ec;
        fs::remove_all(root, ec);
        fs::create_directories(root / "objects");
        fs::create_directories(root / "revisions");
    }
    ~TestStore() {
        std::error_code ec;
        fs::remove_all(root, ec);
    }
    // Stores a payload in an OWPK envelope; the object name is the SHA-256 of the envelope file.
    std::string put(const Bytes& payload) {
        Bytes env = owpk(payload);
        std::string d = to_hex(sha256(env));
        write_file_atomic(root / "objects" / d, env);
        return d;
    }
    // A digest whose file is absent.
    std::string missing(std::uint8_t tag) {
        Bytes x{tag, 1, 2, 3};
        return to_hex(sha256(x));
    }
    // A file whose content does not match its name.
    std::string corrupt(std::uint8_t tag) {
        Bytes env = owpk(col1_box({1.f + tag * 0.125f, 1, 1}));
        std::string d = to_hex(sha256(env));
        env.back() ^= tag | 1;  // flip payload bits after naming
        write_file_atomic(root / "objects" / d, env);
        return d;
    }
};

struct RevBuilder {
    TestStore& store;
    json materials = json::object(), assets = json::object(), placements = json::array();
    std::uint32_t base_uuid;
    explicit RevBuilder(TestStore& s, std::uint32_t base) : store(s), base_uuid(base) {}
    std::uint32_t n = 0;
    std::string material(const std::string& tex_base) {
        std::string id = uuid(base_uuid + ++n);
        materials[id] = {{"name", "m"}, {"base_color", {1, 1, 1, 1}}, {"metallic", 0}, {"roughness", 1}, {"alpha", "opaque"},
                         {"textures", {{"base", tex_base.empty() ? json(nullptr) : json(tex_base)}, {"normal", nullptr}, {"orm", nullptr}}}};
        return id;
    }
    std::string asset(const std::string& mesh, const std::string& collision, const std::string& mat = {}) {
        std::string id = uuid(base_uuid + ++n);
        assets[id] = {{"mesh", mesh}, {"collision", collision.empty() ? json(nullptr) : json(collision)},
                      {"materials", mat.empty() ? json::array() : json::array({mat})}, {"bounds", {-1, -1, -1, 1, 1, 1}}};
        return id;
    }
    std::string place(const std::string& asset_id, double x, double z) {
        std::string id = uuid(base_uuid + ++n);
        placements.push_back({{"id", id}, {"asset", asset_id}, {"runtime_m", {x, 0.0, z}}, {"rotation_xyzw", {0, 0, 0, 1}}, {"scale", 1},
                              {"owner_cell", {std::int32_t(std::floor(x / 125.0)), std::int32_t(std::floor(-z / 125.0))}}});
        return id;
    }
    std::shared_ptr<const Revision> publish(const RevisionStore& rs) {
        json j = {{"version", 3}, {"world", uuid(base_uuid)}, {"cell_m", 125}, {"materials", materials}, {"assets", assets},
                  {"placements", placements}};
        std::string s = j.dump();
        Bytes raw(s.begin(), s.end());
        std::string d = to_hex(sha256(raw));
        write_file_atomic(store.root / "revisions" / d, raw);
        write_file_atomic(store.root / "active", ByteSpan(reinterpret_cast<const std::uint8_t*>(d.data()), d.size()));
        return rs.load(d);
    }
};

// Holds worker reads. Each arrival gets a ticket; a held read waits until its ticket (or its
// digest) is released. Must outlive the AssetManager whose hook points at it.
struct Gate {
    std::mutex m;
    std::condition_variable cv;
    bool hold_all = false;
    std::set<std::string> held_digests;
    std::set<int> released_tickets;
    std::vector<std::string> arrivals;  // ticket -> digest
    int finished = 0;
    void hook(const std::string& d) {
        std::unique_lock l(m);
        int ticket = int(arrivals.size());
        arrivals.push_back(d);
        cv.notify_all();
        cv.wait(l, [&] { return released_tickets.count(ticket) || !(hold_all || held_digests.count(d)); });
        ++finished;
        cv.notify_all();
    }
    void attach(AssetManager& am) {
        am.test_before_read = [this](const std::string& d) { hook(d); };
    }
    bool wait_arrivals(int n, double timeout_s = 5) {
        std::unique_lock l(m);
        return cv.wait_for(l, std::chrono::milliseconds(int(timeout_s * 1000)), [&] { return int(arrivals.size()) >= n; });
    }
    int arrived() {
        std::lock_guard l(m);
        return int(arrivals.size());
    }
    void release_ticket(int t) {
        std::lock_guard l(m);
        released_tickets.insert(t);
        cv.notify_all();
    }
    void open() {
        std::lock_guard l(m);
        hold_all = false;
        held_digests.clear();
        cv.notify_all();
    }
    bool wait_finished(int n, double timeout_s = 5) {
        std::unique_lock l(m);
        return cv.wait_for(l, std::chrono::milliseconds(int(timeout_s * 1000)), [&] { return finished >= n; });
    }
};

// Bounded poll for worker completions (no fixed sleeps on the success path).
static bool wait_completed(AssetManager& am, std::uint32_t n, double timeout_s = 5) {
    Stopwatch sw;
    while (sw.seconds() < timeout_s) {
        if (am.queue_snapshot().completed >= n) return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    return false;
}

static std::uint32_t outstanding(AssetManager& am) {
    auto q = am.queue_snapshot();
    return q.queued + q.in_flight + q.completed;
}

// Runs frames until `done()` or the iteration limit. Waits for workers between frames.
static bool settle(AssetManager& am, std::uint64_t& frame, const std::function<bool()>& done, int limit = 400,
                   const std::function<void()>& per_frame = {}) {
    for (int i = 0; i < limit; ++i) {
        if (per_frame) per_frame();
        am.wait_idle(1.0);
        am.update(++frame, true);
        if (done()) return true;
    }
    return false;
}

// ---------------------------------------------------------------- B01: request identities

// Uniform view over meshes and collisions for lifecycle tests.
struct KindOps {
    const char* name;
    std::function<void(AssetManager&, const std::string&)> acquire, release;
    std::function<LoadState(AssetManager&, const std::string&, bool&)> state;  // exists flag
    std::function<std::uint32_t(AssetManager&, const std::string&)> refs;
    std::function<const void*(AssetManager&, const std::string&)> identity;   // shape/gpu holder pointer or bytes marker
};

static KindOps collision_ops() {
    return {"collision",
            [](AssetManager& a, const std::string& d) { a.acquire_collision(d, 1.f); },
            [](AssetManager& a, const std::string& d) { a.release_collision(d); },
            [](AssetManager& a, const std::string& d, bool& ex) {
                auto* e = a.collision(d);
                ex = e != nullptr;
                return e ? e->state : LoadState::Unloaded;
            },
            [](AssetManager& a, const std::string& d) { auto* e = a.collision(d); return e ? e->refs : 0u; },
            [](AssetManager& a, const std::string& d) -> const void* { auto* e = a.collision(d); return e ? e->shape.holder.get() : nullptr; }};
}
static KindOps mesh_ops() {
    // Headless meshes have no GPU object; identity is unavailable (nullptr) so the overwrite check
    // relies on request ids and the obsolete-result counter.
    return {"mesh",
            [](AssetManager& a, const std::string& d) { a.acquire_mesh(d, 1.f); },
            [](AssetManager& a, const std::string& d) { a.release_mesh(d); },
            [](AssetManager& a, const std::string& d, bool& ex) {
                auto* e = a.mesh(d);
                ex = e != nullptr;
                return e ? e->state : LoadState::Unloaded;
            },
            [](AssetManager& a, const std::string& d) { auto* e = a.mesh(d); return e ? e->refs : 0u; },
            [](AssetManager&, const std::string&) -> const void* { return nullptr; }};
}

static void test_lifecycle(const KindOps& ops) {
    PhysicsWorld phys;
    phys.init(1024, 1);
    TestStore store(std::string("life_") + ops.name);
    RevisionStore rs(store.root);
    std::string obj = std::string(ops.name) == "collision" ? store.put(col1_box({1, 1, 1})) : store.put(geo1(4, 1));
    Gate gate;
    AssetManager am(rs, nullptr, 2);
    gate.attach(am);
    std::uint64_t frame = 0;
    bool ex = false;

    // 1. Request -> Ready; release keeps it cached; idle eviction removes it.
    ops.acquire(am, obj);
    CHECK(ops.state(am, obj, ex) == LoadState::Queued);
    CHECK(settle(am, frame, [&] { return ops.state(am, obj, ex) == LoadState::Ready; }));
    CHECK(ops.refs(am, obj) == 1);
    ops.release(am, obj);
    am.update(++frame, true);
    CHECK(ops.state(am, obj, ex) == LoadState::Ready && ex);
    frame += 1000;
    am.update(frame, true);
    ops.state(am, obj, ex);
    CHECK(!ex);  // evicted: nothing retained after final release

    // 2. Release before the load completes -> cancelled, never Ready with zero refs.
    std::uint32_t cancelled0 = am.stats().cancelled, obsolete0 = am.stats().obsolete_results;
    { std::lock_guard l(gate.m); gate.hold_all = true; }
    int t0 = gate.arrived();
    ops.acquire(am, obj);
    CHECK(gate.wait_arrivals(t0 + 1));  // job in flight (held inside the worker)
    ops.release(am, obj);
    CHECK(ops.state(am, obj, ex) == LoadState::Unloaded);
    CHECK(am.stats().cancelled == cancelled0 + 1);
    gate.release_ticket(t0);
    CHECK(wait_completed(am, 1));
    am.update(++frame, true);
    CHECK(am.stats().obsolete_results == obsolete0 + 1);
    LoadState s = ops.state(am, obj, ex);
    CHECK(!ex || s == LoadState::Unloaded);
    CHECK(outstanding(am) == 0);

    // 3. Reacquire before the cancellation completes (old job still in flight).
    t0 = gate.arrived();
    ops.acquire(am, obj);
    CHECK(gate.wait_arrivals(t0 + 1));
    ops.release(am, obj);
    ops.acquire(am, obj);  // new request id
    CHECK(ops.state(am, obj, ex) == LoadState::Queued);
    CHECK(gate.wait_arrivals(t0 + 2));  // second worker holds the new request
    // Deliver the NEW request first, then the obsolete one: the newer state must survive.
    gate.release_ticket(t0 + 1);
    CHECK(wait_completed(am, 1));
    am.update(++frame, true);
    CHECK(ops.state(am, obj, ex) == LoadState::Ready);
    const void* id_new = ops.identity(am, obj);
    std::uint32_t obs = am.stats().obsolete_results;
    gate.release_ticket(t0);
    CHECK(wait_completed(am, 1));
    am.update(++frame, true);
    CHECK(am.stats().obsolete_results == obs + 1);  // obsolete completion ignored
    CHECK(ops.state(am, obj, ex) == LoadState::Ready);
    CHECK(ops.identity(am, obj) == id_new);          // not overwritten
    CHECK(ops.refs(am, obj) == 1);
    ops.release(am, obj);

    // 4. Obsolete completion delivered while the newer request is still in flight.
    frame += 1000;
    am.update(frame, true);  // evict
    t0 = gate.arrived();
    ops.acquire(am, obj);
    CHECK(gate.wait_arrivals(t0 + 1));
    ops.release(am, obj);
    ops.acquire(am, obj);
    CHECK(gate.wait_arrivals(t0 + 2));
    gate.release_ticket(t0);  // old first
    CHECK(wait_completed(am, 1));
    am.update(++frame, true);
    CHECK(ops.state(am, obj, ex) == LoadState::Queued);  // old result did not complete the new request
    gate.release_ticket(t0 + 1);
    CHECK(wait_completed(am, 1));
    am.update(++frame, true);
    CHECK(ops.state(am, obj, ex) == LoadState::Ready);
    ops.release(am, obj);

    // 5. Reacquire after the cancellation completed.
    frame += 1000;
    am.update(frame, true);
    t0 = gate.arrived();
    ops.acquire(am, obj);
    CHECK(gate.wait_arrivals(t0 + 1));
    ops.release(am, obj);
    gate.release_ticket(t0);
    am.wait_idle(2);
    am.update(++frame, true);  // obsolete result integrated
    gate.open();
    ops.acquire(am, obj);
    CHECK(settle(am, frame, [&] { return ops.state(am, obj, ex) == LoadState::Ready; }, 50));
    CHECK(ops.refs(am, obj) == 1);
    ops.release(am, obj);
    frame += 1000;
    am.update(frame, true);
    ops.state(am, obj, ex);
    CHECK(!ex);
    CHECK(outstanding(am) == 0 && am.pending_request_count() == 0);

    // 6. Release of a job that never started (worker queue) frees its slot immediately.
    {
        std::lock_guard l(gate.m);
        gate.hold_all = true;
    }
    std::vector<std::string> extra;
    for (int i = 0; i < 6; ++i)
        extra.push_back(std::string(ops.name) == "collision" ? store.put(col1_box({1.f + i, 1, 1})) : store.put(geo1(2, 100.f + i)));
    t0 = gate.arrived();
    for (auto& d : extra) ops.acquire(am, d);
    CHECK(gate.wait_arrivals(t0 + 2));  // both workers busy
    auto q = am.queue_snapshot();
    CHECK(q.queued == 4 && q.in_flight == 2);
    for (auto& d : extra) ops.release(am, d);
    q = am.queue_snapshot();
    CHECK(q.queued == 0);  // queued jobs removed, in-flight ones marked obsolete
    gate.open();
    am.wait_idle(2);
    am.update(++frame, true);
    CHECK(outstanding(am) == 0);
    for (auto& d : extra) {
        LoadState st = ops.state(am, d, ex);
        CHECK(!ex || st == LoadState::Unloaded);
    }
    std::printf("  %s: cancelled=%u obsolete=%u evicted=%u\n", ops.name, am.stats().cancelled, am.stats().obsolete_results, am.stats().evicted);
}

// World: one body per placement across release/reacquire; everything released at the end.
static void test_world_single_body() {
    PhysicsWorld phys;
    phys.init(4096, 1);
    TestStore store("world_body");
    RevisionStore rs(store.root);
    RevBuilder rb(store, 0x1000);
    std::string col = store.put(col1_box({1, 1, 1}));
    std::string mesh = store.put(geo1(4, 2));
    std::string a = rb.asset(mesh, col);
    const int n = 12;
    for (int i = 0; i < n; ++i) rb.place(a, 10.0 + i * 8, -20.0);
    auto rev = rb.publish(rs);
    Gate gate;
    AssetManager am(rs, nullptr, 2);
    gate.attach(am);
    World world(am, phys);
    world.set_revision(rev);
    std::uint64_t frame = 0;
    DVec3 near{50, 0, -20}, far{5000, 0, -20};
    { std::lock_guard l(gate.m); gate.hold_all = true; }
    for (int cycle = 0; cycle < 5; ++cycle) {  // release/reacquire while the load is held in flight
        world.update(near, {}, ++frame);
        am.update(frame, true);
        world.update(far, {}, ++frame);
        am.update(frame, true);
    }
    world.update(near, {}, ++frame);
    gate.open();
    bool ok = settle(am, frame, [&] { return world.telemetry().pending_bodies == 0; }, 200, [&] { world.update(near, {}, frame); });
    world.update(near, {}, ++frame);
    CHECK(ok);
    CHECK(phys.static_body_count() == std::uint32_t(n));
    std::set<std::uint32_t> bodies;
    for (int p = 0; p < n; ++p) {
        auto b = world.placement_body(std::uint32_t(p));
        CHECK(b != kNoBody);
        bodies.insert(b);
    }
    CHECK(bodies.size() == std::size_t(n));
    CHECK(world.collision_ready(near, 4.f));
    auto* ce = am.collision(col);
    CHECK(ce && ce->refs == std::uint32_t(n));
    // Final release + eviction.
    world.update(far, {}, ++frame);
    am.update(frame, true);
    CHECK(phys.static_body_count() == 0);
    frame += 1000;
    world.update(far, {}, frame);
    am.update(frame, true);
    CHECK(am.collision(col) == nullptr && am.mesh(mesh) == nullptr);
    CHECK(outstanding(am) == 0 && am.pending_request_count() == 0);
    std::printf("  placements=%d bodies=%u cancelled=%u obsolete=%u\n", n, std::uint32_t(bodies.size()), am.stats().cancelled,
                am.stats().obsolete_results);
    world.set_revision(nullptr);
}

// ---------------------------------------------------------------- V1.5: base terrain viewing distance

// Assets flagged base_terrain are drawn far beyond ordinary objects. Their collision still follows gameplay
// distance, and picking never selects them by bounding box (that would steal clicks from objects behind).
static void test_base_terrain_reach() {
    PhysicsWorld phys;
    phys.init(4096, 1);
    TestStore store("base_terrain");
    RevisionStore rs(store.root);
    RevBuilder rb(store, 0x7000);
    std::string col = store.put(col1_box({1, 1, 1}));
    std::string ground_mesh = store.put(geo1(1, 7)), object_mesh = store.put(geo1(2, 8));
    std::string ground = rb.asset(ground_mesh, col), object = rb.asset(object_mesh, col);
    rb.assets[ground]["base_terrain"] = true;
    rb.place(ground, 5000, 0);   // 0: inside the terrain radius, far outside the ordinary one
    rb.place(ground, 30000, 0);  // 1: outside both
    rb.place(object, 5000, 0);   // 2: an ordinary object just as far
    rb.place(ground, 400, 300);  // 3: render-only distance, on the pick ray
    rb.place(object, 500, 375);  // 4: behind it on the same ray
    AssetManager am(rs, nullptr, 2);
    World world(am, phys);
    world.config().terrain_radius = 7000.f;  // between the near region (5 km) and the far one (30 km)
    world.set_revision(rb.publish(rs));
    std::uint64_t frame = 0;
    auto at = [&](const DVec3& focus) {
        settle(am, frame, [&] { return world.telemetry().pending_bodies == 0; }, 100, [&] { world.update(focus, {}, frame); });
        world.update(focus, {}, ++frame);
        am.update(frame, true);
    };
    at({0, 0, 0});
    CHECK(world.has_base_terrain());
    CHECK(world.telemetry().terrain_regions == 3);
    CHECK(world.telemetry().terrain_resident == 2);
    CHECK(world.telemetry().terrain_collision == 0);
    CHECK(am.mesh(ground_mesh) && am.mesh(ground_mesh)->refs == 2);
    CHECK(am.mesh(object_mesh) && am.mesh(object_mesh)->refs == 1);  // only the near object, not the far one
    CHECK(world.pick({0, 0, 0}, normalize(Vec3{4, 0, 3}), 2000.f) == 4u);
    at({4990, 0, 0});  // next to the far region: now it needs collision
    CHECK(world.placement_body(0) != kNoBody);
    CHECK(world.telemetry().terrain_collision == 1);
    at({-8000, 0, 0});  // beyond the terrain radius again: released
    CHECK(world.telemetry().terrain_resident == 0);
    CHECK(world.telemetry().terrain_collision == 0);
    CHECK(!am.mesh(ground_mesh) || am.mesh(ground_mesh)->refs == 0);
    world.set_revision(nullptr);
}

// Detailed ground (roads, water channels) over a base-terrain region collides in its place.
static void test_detail_ground() {
    PhysicsWorld phys;
    phys.init(4096, 1);
    TestStore store("detail_ground");
    RevisionStore rs(store.root);
    RevBuilder rb(store, 0x7100);
    std::string col = store.put(col1_box({1, 1, 1}));
    std::string base_mesh = store.put(geo1(1, 7)), fine_mesh = store.put(geo1(2, 8));
    std::string base = rb.asset(base_mesh, col), fine = rb.asset(fine_mesh, col);
    rb.assets[base]["base_terrain"] = true;
    const std::string under = rb.place(base, 0, 0);  // 0
    rb.assets[fine]["covers"] = under;
    rb.place(fine, 0, 0);       // 1
    rb.place(base, 40, 0);      // 2: a base region with nothing over it keeps its collision
    AssetManager am(rs, nullptr, 2);
    World world(am, phys);
    world.set_revision(rb.publish(rs));
    std::uint64_t frame = 0;
    settle(am, frame, [&] { return world.collision_ready({0, 0, 0}, 60); }, 200, [&] { world.update({0, 0, 0}, {}, frame); });
    CHECK(world.collision_ready({0, 0, 0}, 60));
    CHECK(world.placement_body(0) == kNoBody);
    CHECK(world.placement_body(1) != kNoBody);
    CHECK(world.placement_body(2) != kNoBody);
    world.set_revision(nullptr);

    // Covering ground with no collision of its own must not leave a hole to fall through.
    RevBuilder visual(store, 0x7200);
    std::string solid = visual.asset(base_mesh, col), look = visual.asset(fine_mesh, {});
    visual.assets[solid]["base_terrain"] = true;
    visual.assets[look]["covers"] = visual.place(solid, 0, 0);  // 0
    visual.place(look, 0, 0);
    world.set_revision(visual.publish(rs));
    settle(am, frame, [&] { return world.placement_body(0) != kNoBody; }, 200, [&] { world.update({0, 0, 0}, {}, frame); });
    CHECK(world.placement_body(0) != kNoBody);
    world.set_revision(nullptr);

    // "covers" must name a base-terrain placement that exists.
    auto rejected = [&](std::uint32_t seed, bool terrain, bool exists) {
        RevBuilder bad(store, seed);
        std::string under_asset = bad.asset(base_mesh, col), over = bad.asset(fine_mesh, col);
        if (terrain) bad.assets[under_asset]["base_terrain"] = true;
        const std::string id = bad.place(under_asset, 0, 0);
        bad.assets[over]["covers"] = exists ? id : std::string("00000000-0000-4000-8000-0000000000ff");
        bad.place(over, 0, 0);
        try { bad.publish(rs); } catch (const std::exception&) { return true; }
        return false;
    };
    CHECK(rejected(0x7300, true, false));
    CHECK(rejected(0x7400, false, true));
}

// ---------------------------------------------------------------- B04: textures (headless bookkeeping)

static void test_textures() {
    TestStore store("textures");
    RevisionStore rs(store.root);
    std::string t1 = store.put(dds_rgba(1)), t2 = store.put(dds_rgba(2)), t3 = store.put(dds_rgba(3));
    std::string mesh = store.put(geo1(1, 3));
    RevBuilder ra(store, 0x2000);
    std::string ma = ra.material(t1), mb = ra.material(t2);
    ra.place(ra.asset(mesh, {}, ma), 1, -1);
    ra.place(ra.asset(mesh, {}, mb), 2, -1);
    auto rev_a = ra.publish(rs);
    RevBuilder rbld(store, 0x3000);
    std::string mb2 = rbld.material(t2), mc = rbld.material(t3);
    rbld.place(rbld.asset(mesh, {}, mb2), 1, -1);
    rbld.place(rbld.asset(mesh, {}, mc), 2, -1);
    auto rev_b = rbld.publish(rs);

    Gate gate;
    AssetManager am(rs, nullptr, 2);
    gate.attach(am);
    am.headless_textures = true;
    am.set_revision(rev_a);
    std::uint64_t frame = 0;
    auto touch_all = [&] {
        for (std::uint32_t i = 0; i < am.materials().size(); ++i) am.touch_material(i, 10.f);
    };
    // Every frame touches all materials at 10 m (as World::render would), so residency targets
    // never drift with worker timing.
    auto tick = [&] {
        touch_all();
        am.update(++frame, true);
    };
    am.acquire_material(0);
    am.acquire_material(1);
    // Progressive: level 3 first, then level 0 (distance 10 m).
    CHECK(settle(am, frame, [&] { return am.materials()[0].resident_level == 0 && am.materials()[1].resident_level == 0; }, 100, touch_all));
    auto* e1 = am.texture(t1, 0);
    CHECK(e1 && e1->state == LoadState::Ready && e1->bytes == 84);
    CHECK(am.texture(t1, 3) == nullptr);  // level-3 copy retired after refinement
    std::uint32_t retired0 = am.stats().textures_retired;
    CHECK(retired0 >= 2);
    CHECK(am.stats().textures_referenced == 2);

    // Cancellation in flight: the material stops wanting a texture while its read is held.
    am.release_material(1);
    tick();
    CHECK(am.texture(t2, 0) == nullptr);  // released material: texture retired
    CHECK(am.stats().texture_retiring_bytes > 0);
    { std::lock_guard l(gate.m); gate.held_digests.insert(t2); }
    int t0 = gate.arrived();
    am.acquire_material(1);
    tick();
    CHECK(gate.wait_arrivals(t0 + 1));
    am.release_material(1);
    tick();
    CHECK(am.texture(t2, 3) == nullptr);  // pending entry dropped and its request cancelled
    std::uint32_t obs = am.stats().obsolete_results;
    gate.open();
    am.wait_idle(2);
    tick();
    CHECK(am.stats().obsolete_results == obs + 1);
    CHECK(am.texture(t2, 3) == nullptr);

    // Revision change: t1 is unused by B -> retired now; t2 shared -> kept Ready for reuse.
    am.acquire_material(1);
    CHECK(settle(am, frame, [&] { return am.materials()[1].resident_level == 0; }, 100, touch_all));
    std::uint64_t ret_before = am.stats().textures_retired_bytes;
    std::uint32_t retired_before = am.stats().textures_retired;
    am.set_revision(rev_b);
    CHECK(am.texture(t1, 0) == nullptr);
    CHECK(am.texture(t2, 0) && am.texture(t2, 0)->state == LoadState::Ready);
    tick();
    CHECK(am.stats().textures_retired == retired_before + 1);
    CHECK(am.stats().textures_retired_bytes == ret_before + 84);
    CHECK(am.stats().texture_retiring_bytes >= 84);  // still counted while frames are in flight
    // Material 0 of B binds t2 at level 0: reused immediately (no new read).
    int reads_before = gate.arrived();
    am.acquire_material(0);
    CHECK(settle(am, frame, [&] { return am.materials()[0].resident_level == 0; }, 100, touch_all));
    // It walked 3 -> 0: the level-3 copy is a new read, the level-0 one must be the cached entry.
    int reads = gate.arrived() - reads_before;
    CHECK(reads == 1);
    for (int i = 0; i < 6; ++i) tick();
    CHECK(am.stats().texture_retiring_bytes == 0);  // dropped after kRetireFrames

    // Orphan pass: release everything; with no material references the cache empties.
    am.release_material(0);
    for (int i = 0; i < 4; ++i) tick();
    CHECK(am.texture_count() == 0);
    // Stale entry kept from a revision change but never bound again is retired after the grace period.
    am.acquire_material(0);
    CHECK(settle(am, frame, [&] { return am.materials()[0].resident_level == 0; }, 100, touch_all));
    am.set_revision(rev_a);  // t2 still used by rev A material 1 -> kept, but nobody binds it now
    CHECK(am.texture(t2, 0) != nullptr);
    for (int i = 0; i < 130; ++i) tick();
    CHECK(am.texture_count() == 0);
    std::printf("  cached=%u referenced=%u retired=%u retired_bytes=%llu retiring_now=%llu obsolete=%u\n", am.stats().textures_cached,
                am.stats().textures_referenced, am.stats().textures_retired, (unsigned long long)am.stats().textures_retired_bytes,
                (unsigned long long)am.stats().texture_retiring_bytes, am.stats().obsolete_results);
}

// ---------------------------------------------------------------- V1.3 ADR-024: layered terrain materials

static void test_terrain_material() {
    TestStore store("terrain");
    RevisionStore rs(store.root);
    std::string grass = store.put(dds_rgba(4)), rock = store.put(dds_rgba(5)), splat = store.put(dds_rgba(6));
    std::string mesh = store.put(geo1(1, 3));
    RevBuilder rb(store, 0x4000);
    std::string lg = rb.material(grass), lr = rb.material(rock), terr = rb.material({});
    rb.materials[terr]["textures"]["splat"] = splat;
    rb.materials[terr]["terrain"] = {{"layers", {lg, lr}}, {"tile_m", {4.0, 8.0}}};
    rb.place(rb.asset(mesh, {}, terr), 1, -1);
    auto rev = rb.publish(rs);
    std::uint32_t ti = 0;
    for (std::uint32_t i = 0; i < rev->materials.size(); ++i)
        if (rev->materials[i].terrain()) ti = i;
    const auto& d = rev->materials[ti];
    CHECK(d.terrain() && d.terrain_layers.size() == 2 && d.tex_splat == splat);
    CHECK(rev->materials[d.terrain_layers[0]].tex_base == grass && rev->materials[d.terrain_layers[1]].tex_base == rock);
    CHECK(d.terrain_tile_m.size() == 2 && d.terrain_tile_m[1] == 8.f);

    // Streaming: binding the terrain material makes its splat AND every layer's textures resident.
    AssetManager am(rs, nullptr, 2);
    am.headless_textures = true;
    am.set_revision(rev);
    std::uint64_t frame = 0;
    auto touch = [&] { am.touch_material(ti, 10.f); };
    am.acquire_material(ti);
    CHECK(settle(am, frame, [&] { return am.materials()[ti].resident_level == 0; }, 100, touch));
    for (const auto& t : {grass, rock, splat}) {
        auto* e = am.texture(t, 0);
        CHECK(e && e->state == LoadState::Ready);
    }
    am.release_material(ti);
    for (int i = 0; i < 4; ++i) {
        touch();
        am.update(++frame, true);
    }
    am.set_revision(nullptr);

    // Refusals: a missing layer, a self reference, a layer that is itself terrain, several layers without a splat.
    auto refused = [&](const std::function<void(RevBuilder&, const std::string&, const std::string&)>& edit, const char* what) {
        RevBuilder bad(store, 0x5000);
        std::string a = bad.material(grass), t = bad.material({});
        bad.materials[t]["textures"]["splat"] = splat;
        bad.materials[t]["terrain"] = {{"layers", {a}}, {"tile_m", {4.0}}};
        edit(bad, a, t);
        bad.place(bad.asset(mesh, {}, t), 1, -1);
        bool threw = false;
        try {
            bad.publish(rs);
        } catch (const std::exception& e) {
            threw = true;
            std::printf("  refused (%s): %s\n", what, e.what());
        }
        CHECK(threw);
    };
    refused([](RevBuilder& b, const std::string&, const std::string& t) {
        b.materials[t]["terrain"]["layers"] = {uuid(0x5999)};
    }, "missing layer");
    refused([](RevBuilder& b, const std::string&, const std::string& t) {
        b.materials[t]["terrain"]["layers"] = {t};
    }, "self");
    refused([](RevBuilder& b, const std::string& a, const std::string& t) {
        b.materials[a]["terrain"] = {{"layers", {t}}, {"tile_m", {1.0}}};
    }, "terrain layer");
    refused([&grass](RevBuilder& b, const std::string& a, const std::string& t) {
        std::string c = b.material(grass);
        b.materials[t]["textures"].erase("splat");
        b.materials[t]["terrain"] = {{"layers", {a, c}}, {"tile_m", {4.0, 4.0}}};
    }, "no splat");
    refused([](RevBuilder& b, const std::string& a, const std::string& t) {
        b.materials[t]["terrain"] = {{"layers", {a}}, {"tile_m", {4.0, 2.0}}};
    }, "tile count");
}

// ---------------------------------------------------------------- B02: failed collision

struct FailWorld {
    PhysicsWorld phys;
    TestStore store;
    RevisionStore rs;
    std::unique_ptr<Gate> gate;
    std::unique_ptr<AssetManager> am;
    std::unique_ptr<World> world;
    std::uint64_t frame = 0;
    explicit FailWorld(const std::string& name) : store(name), rs(store.root) {
        phys.init(4096, 1);
        gate = std::make_unique<Gate>();
        am = std::make_unique<AssetManager>(rs, nullptr, 2);
        gate->attach(*am);
        world = std::make_unique<World>(*am, phys);
    }
    ~FailWorld() {
        world->set_revision(nullptr);
        gate->open();
        world.reset();
        am.reset();
    }
    void step(const DVec3& focus, int frames = 1) {
        for (int i = 0; i < frames; ++i) {
            world->update(focus, {}, ++frame);
            am->wait_idle(1.0);
            am->update(frame, true);
        }
        world->update(focus, {}, frame);
    }
};

static void test_collision_failures() {
    DVec3 here{20, 0, -20};
    // Missing payload file: transient -> 2 retries with backoff -> Failed; keeps blocking.
    {
        FailWorld w("fail_missing");
        RevBuilder rb(w.store, 0x4000);
        std::string mesh = w.store.put(geo1(1, 4));
        std::string bad = w.store.missing(1);
        rb.place(rb.asset(mesh, bad), 20, -20);
        w.world->set_revision(rb.publish(w.rs));
        w.step(here, 5);
        auto* e = w.am->collision(bad);
        CHECK(e && e->state == LoadState::Queued && e->attempts == 1);  // waiting for retry backoff
        CHECK(!w.world->collision_ready(here, 4.f));
        CollisionBlocker b;
        std::string reason;
        CHECK(w.world->collision_blocker(here, 4.f, b, reason) && !b.permanent && b.placement == 0);
        w.step(here, 120);
        e = w.am->collision(bad);
        CHECK(e && e->state == LoadState::Failed && e->attempts == 3 && e->transient_error);
        CHECK(w.am->stats().retries == 2);
        CHECK(!w.world->collision_ready(here, 4.f));
        CHECK(w.world->collision_blocker(here, 4.f, b, reason) && b.permanent && b.error.find("cannot open") != std::string::npos);
        CHECK(w.world->telemetry().failed_bodies == 1 && w.world->telemetry().pending_bodies == 0);
        std::printf("  missing: %s\n", reason.c_str());
    }
    // Corrupt payload (digest mismatch) and invalid COL1 geometry: semantic -> immediate Failed.
    {
        FailWorld w("fail_semantic");
        RevBuilder rb(w.store, 0x5000);
        std::string mesh = w.store.put(geo1(1, 5));
        std::string corrupt = w.store.corrupt(1), degenerate = w.store.put(col1_degenerate()), good = w.store.put(col1_box({1, 1, 1}));
        rb.place(rb.asset(mesh, corrupt), 20, -20);
        rb.place(rb.asset(mesh, degenerate), 30, -20);
        rb.place(rb.asset(mesh, good), 40, -20);
        w.world->set_revision(rb.publish(w.rs));
        w.step(here, 5);
        auto* ec = w.am->collision(corrupt);
        auto* ed = w.am->collision(degenerate);
        CHECK(ec && ec->state == LoadState::Failed && ec->attempts == 1 && ec->error.find("digest mismatch") != std::string::npos);
        CHECK(ed && ed->state == LoadState::Failed && ed->attempts == 1 && ed->error.find("degenerate") != std::string::npos);
        CHECK(w.am->stats().retries == 0);
        CHECK(w.world->placement_body(2) != kNoBody);
        CHECK(!w.world->collision_ready({20, 0, -20}, 2.f));
        CHECK(!w.world->collision_ready({30, 0, -20}, 2.f));
        CHECK(w.world->telemetry().failed_bodies == 2);
        CollisionBlocker b;
        std::string reason;
        // Readiness is evaluated per overlapping cell, so the first failed member of the cell is reported.
        CHECK(w.world->collision_blocker({30, 0, -20}, 2.f, b, reason) && b.permanent && b.placement == 0);
        std::printf("  semantic: %s\n", reason.c_str());
    }
    // Delayed load: not ready (pending, not permanent) until the held read completes.
    {
        FailWorld w("fail_delay");
        RevBuilder rb(w.store, 0x6000);
        std::string mesh = w.store.put(geo1(1, 6)), col = w.store.put(col1_box({1, 1, 1}));
        rb.place(rb.asset(mesh, col), 20, -20);
        w.world->set_revision(rb.publish(w.rs));
        { std::lock_guard l(w.gate->m); w.gate->held_digests.insert(col); }
        w.world->update(here, {}, ++w.frame);
        w.am->update(w.frame, true);
        CHECK(w.gate->wait_arrivals(1));
        for (int i = 0; i < 10; ++i) {
            w.world->update(here, {}, ++w.frame);
            w.am->update(w.frame, true);
        }
        CHECK(!w.world->collision_ready(here, 4.f));
        CollisionBlocker b;
        std::string reason;
        CHECK(w.world->collision_blocker(here, 4.f, b, reason) && !b.permanent && b.state == LoadState::Queued);
        w.gate->open();
        w.step(here, 3);
        CHECK(w.world->collision_ready(here, 4.f));
        CHECK(!w.world->collision_blocker(here, 4.f, b, reason));
    }
    // Decorative asset without collision never blocks; cell not yet streamed does.
    {
        FailWorld w("fail_decor");
        RevBuilder rb(w.store, 0x7000);
        std::string mesh = w.store.put(geo1(1, 7));
        rb.place(rb.asset(mesh, {}), 20, -20);
        w.world->set_revision(rb.publish(w.rs));
        CollisionBlocker b;
        std::string reason;
        CHECK(!w.world->collision_ready(here, 4.f));  // cell not streamed yet
        CHECK(w.world->collision_blocker(here, 4.f, b, reason) && b.placement == kNoBody);
        w.step(here, 2);
        CHECK(w.world->collision_ready(here, 4.f));
        CHECK(!w.world->collision_blocker(here, 4.f, b, reason));
    }
    // Failure during rapid movement across cells: failed entries are evicted when out of range and
    // retried on re-entry; good placements get exactly one body each.
    {
        FailWorld w("fail_move");
        RevBuilder rb(w.store, 0x8000);
        std::string mesh = w.store.put(geo1(1, 8));
        std::string bad = w.store.put(col1_degenerate()), good = w.store.put(col1_box({1, 1, 1}));
        std::string ab = rb.asset(mesh, bad), ag = rb.asset(mesh, good);
        int goods = 0;
        for (int cx = 0; cx < 6; ++cx) {
            rb.place(ab, cx * 125.0 + 30, -30);
            rb.place(ag, cx * 125.0 + 60, -30);
            ++goods;
        }
        w.world->set_revision(rb.publish(w.rs));
        for (int i = 0; i < 60; ++i) {
            double x = (i % 12 < 6 ? i % 12 : 12 - i % 12) * 125.0 + 40;  // back and forth
            w.step({x, 0, -30}, 1);
        }
        DVec3 end{2.5 * 125, 0, -30};
        w.step(end, 20);
        std::uint32_t bodies = 0, failed_held = 0;
        std::set<std::uint32_t> unique;
        for (std::uint32_t p = 0; p < 12; ++p) {
            auto b = w.world->placement_body(p);
            if (b != kNoBody) { ++bodies; unique.insert(b); }
            if (p % 2 == 0) CHECK(b == kNoBody);  // failed asset never gets a body
        }
        failed_held = w.world->telemetry().failed_bodies;
        CHECK(bodies == w.phys.static_body_count() && unique.size() == bodies && bodies >= 3);
        CHECK(failed_held >= 3);
        CHECK(!w.world->collision_ready({30 + 2 * 125.0, 0, -30}, 2.f));  // failed placement in range blocks
        auto* e = w.am->collision(bad);
        CHECK(e && e->state == LoadState::Failed);
        int bad_reads = 0;
        {
            std::lock_guard l(w.gate->m);
            for (auto& d : w.gate->arrivals) bad_reads += d == bad;
        }
        CHECK(bad_reads == 1);  // semantic failure negative-cached across re-entries
        w.step({50000, 0, -30}, 2);
        CHECK(w.am->collision(bad) && w.am->collision(bad)->refs == 0);  // still cached while idle
        w.frame += 1000;
        w.step({50000, 0, -30}, 1);
        CHECK(w.am->collision(bad) == nullptr && w.phys.static_body_count() == 0 && w.world->telemetry().failed_bodies == 0);
        std::printf("  rapid movement: good=%d bodies=%u failed_held=%u failed_events=%u bad_reads=%d\n", goods, bodies, failed_held,
                    w.world->telemetry().failed_collisions, bad_reads);
    }
    // Failure during revision change: the replacement revision fixes the asset; an in-flight read of
    // the old revision completes after the swap and is ignored.
    {
        FailWorld w("fail_revision");
        std::string mesh = w.store.put(geo1(1, 9));
        std::string bad = w.store.missing(9), good = w.store.put(col1_box({1, 1, 1}));
        RevBuilder ra(w.store, 0x9000), rbld(w.store, 0xa000);
        ra.place(ra.asset(mesh, bad), 20, -20);
        rbld.place(rbld.asset(mesh, good), 20, -20);
        auto rev_a = ra.publish(w.rs), rev_b = rbld.publish(w.rs);
        w.world->set_revision(rev_a);
        { std::lock_guard l(w.gate->m); w.gate->held_digests.insert(bad); }
        w.world->update(here, {}, ++w.frame);
        w.am->update(w.frame, true);
        CHECK(w.gate->wait_arrivals(1));
        w.world->set_revision(rev_b);
        w.gate->open();
        w.step(here, 4);
        CHECK(w.world->collision_ready(here, 4.f));
        CHECK(w.phys.static_body_count() == 1);
        CHECK(w.am->stats().obsolete_results >= 1);
        auto* e = w.am->collision(bad);
        CHECK(!e || e->state != LoadState::Ready);
    }
}

// ---------------------------------------------------------------- B05: bounded queues

static void test_queue_limits() {
    PhysicsWorld phys;
    phys.init(1024, 1);
    TestStore store("queue");
    RevisionStore rs(store.root);
    std::vector<std::string> meshes;
    for (int i = 0; i < 100; ++i) meshes.push_back(store.put(geo1(2, 200.f + i)));
    Gate gate;
    AssetManager am(rs, nullptr, 2);
    gate.attach(am);
    am.budgets().max_queued = 16;
    am.budgets().collision_reserved = 4;
    std::uint64_t frame = 0;
    { std::lock_guard l(gate.m); gate.hold_all = true; }
    for (int i = 0; i < 100; ++i) am.acquire_mesh(meshes[i], float(i));
    auto q = am.queue_snapshot();
    CHECK(q.queued + q.in_flight + q.completed <= 12);  // visual share of max_queued
    CHECK(q.pending == 88);
    am.update(++frame, true);
    CHECK(am.stats().backpressure_frames == 1 && am.stats().pending_requests == 88);
    gate.open();
    std::uint32_t worst = 0;
    bool ok = settle(am, frame, [&] {
        worst = std::max(worst, outstanding(am));
        return am.stats().meshes_ready == 100;
    });
    CHECK(ok);
    CHECK(worst <= 12);
    CHECK(am.queue_snapshot().peak_outstanding <= 12);
    // Priority: the first 12 (closest) were submitted first; the request farthest away loaded last.
    std::printf("  max_queued=16 requests=100 peak_outstanding=%u peak_pending=%u backpressure_frames=%llu\n",
                am.queue_snapshot().peak_outstanding, am.stats().peak_pending, (unsigned long long)am.stats().backpressure_frames);
    for (auto& m : meshes) am.release_mesh(m);

    // Collision progresses while the visual share is saturated and the completed-bytes cap is hit.
    frame += 1000;
    am.update(frame, true);
    std::vector<std::string> more;
    for (int i = 0; i < 40; ++i) more.push_back(store.put(geo1(64, 400.f + i)));
    std::string col = store.put(col1_box({2, 2, 2}));
    am.budgets().max_completed_bytes = 1;  // one decoded visual result blocks further visual work
    for (auto& m : more) am.acquire_mesh(m, 5.f);
    am.wait_idle(2);
    q = am.queue_snapshot();
    CHECK(q.in_flight == 0 && q.completed >= 1 && q.completed <= 2 && q.queued + q.completed == 12);
    am.acquire_collision(col, 50.f);  // farther than every mesh, still served from the reserve
    am.wait_idle(2);
    q = am.queue_snapshot();
    CHECK(q.queued + q.completed == 13);
    am.update(++frame, true);
    CHECK(am.collision(col) && am.collision(col)->state == LoadState::Ready);
    CHECK(am.stats().meshes_pending > 20);
    std::printf("  saturated visuals: collision ready at frame %llu with %u meshes pending, completed=%u\n",
                (unsigned long long)frame, am.stats().meshes_pending, q.completed);
    am.budgets().max_completed_bytes = 192ull << 20;
    CHECK(settle(am, frame, [&] { return am.stats().meshes_pending == 0; }));
    for (auto& m : more) am.release_mesh(m);
    am.release_collision(col);

    // Cancellation releases accounting.
    frame += 1000;
    am.update(frame, true);
    { std::lock_guard l(gate.m); gate.hold_all = true; }
    int t0 = gate.arrived();
    for (int i = 0; i < 100; ++i) am.acquire_mesh(meshes[i], float(i));
    CHECK(gate.wait_arrivals(t0 + 2));
    for (int i = 0; i < 100; ++i) am.release_mesh(meshes[i]);
    q = am.queue_snapshot();
    CHECK(q.queued == 0 && q.pending == 0 && q.in_flight == 2);
    gate.open();
    am.wait_idle(2);
    am.update(++frame, true);
    CHECK(outstanding(am) == 0 && am.stats().pending_requests == 0 && am.stats().completed_bytes == 0);
    std::printf("  cancellation: cancelled=%u obsolete=%u outstanding=%u\n", am.stats().cancelled, am.stats().obsolete_results, outstanding(am));
}

static void test_completed_bytes_cap() {
    TestStore store("bytes");
    RevisionStore rs(store.root);
    std::vector<std::string> big;
    for (int i = 0; i < 24; ++i) big.push_back(store.put(geo1(4096, 600.f + i)));  // 16384 verts: 786432 + 98304 B decoded
    MeshData probe = parse_geo1(geo1(4096, 600.f));
    const std::uint64_t one = probe.vertices.size() * sizeof(MeshVertex) + probe.indices.size() * 4;
    AssetManager am(rs, nullptr, 2);
    am.budgets().max_completed_bytes = 4 * one;
    am.budgets().upload_per_frame = 2 * one;
    std::uint64_t frame = 0;
    for (auto& d : big) am.acquire_mesh(d, 1.f);
    // Slow integration: no update() for a while; workers must stop at the cap.
    for (int i = 0; i < 5; ++i) am.wait_idle(2);
    auto q = am.queue_snapshot();
    const std::uint64_t bound = 4 * one + 2 * one;  // cap + threads x largest object
    CHECK(q.completed_bytes <= bound);
    CHECK(q.completed + q.queued == 24);
    std::uint64_t peak = q.peak_completed_bytes;
    std::printf("  stalled integration: completed=%u completed_bytes=%llu cap=%llu bound=%llu\n", q.completed,
                (unsigned long long)q.completed_bytes, (unsigned long long)(4 * one), (unsigned long long)bound);
    int frames = 0;
    std::uint64_t max_upload = 0;
    while (am.stats().meshes_ready < 24 && frames < 200) {
        am.wait_idle(2);
        am.update(++frame, true);
        ++frames;
        max_upload = std::max(max_upload, am.stats().uploaded_last_frame);
        peak = std::max(peak, am.queue_snapshot().peak_completed_bytes);
    }
    CHECK(am.stats().meshes_ready == 24);
    CHECK(peak <= bound);
    CHECK(max_upload <= 2 * one + one);  // budget may be exceeded by at most one object
    std::printf("  drained in %d frames, peak_completed_bytes=%llu, max upload/frame=%llu\n", frames, (unsigned long long)peak,
                (unsigned long long)max_upload);
}

static void test_world_load() {
    PhysicsWorld phys;
    phys.init(65536, 1);
    TestStore store("world_load");
    RevisionStore rs(store.root);
    RevBuilder rb(store, 0xb000);
    std::vector<std::string> assets;
    for (int i = 0; i < 60; ++i) {
        std::string col = (i % 10 == 9) ? store.corrupt(std::uint8_t(i)) : store.put(col1_box({1.f + i * 0.01f, 1, 1}));
        assets.push_back(rb.asset(store.put(geo1(8, 800.f + i)), col));
    }
    int placements = 0;
    for (int cx = 0; cx < 12; ++cx)
        for (int cz = 0; cz < 4; ++cz)
            for (int k = 0; k < 4; ++k) {
                rb.place(assets[(cx * 7 + cz * 3 + k) % assets.size()], cx * 125.0 + 20 + k * 25, -(cz * 125.0 + 30));
                ++placements;
            }
    auto rev = rb.publish(rs);
    RevBuilder rb2(store, 0xc000);
    std::string a2 = rb2.asset(store.put(geo1(8, 999)), store.put(col1_box({3, 1, 3})));
    for (int i = 0; i < 20; ++i) rb2.place(a2, 200.0 + i * 10.0, -50);
    auto rev2 = rb2.publish(rs);

    AssetManager am(rs, nullptr, 2);
    am.budgets().max_queued = 32;
    am.budgets().collision_reserved = 8;
    am.test_before_read = [](const std::string&) { std::this_thread::sleep_for(std::chrono::microseconds(300)); };  // slow IO
    World world(am, phys);
    world.config().render_radius = 400;
    world.set_revision(rev);
    std::uint64_t frame = 0;
    std::uint32_t worst = 0, worst_pending = 0;
    // Rapid cell transitions with direction changes (no waiting for workers).
    for (int i = 0; i < 300; ++i) {
        double t = i * 0.05;
        double x = 700 + 650 * std::sin(t * 1.7), z = -200 + 150 * std::cos(t * 2.3);
        world.update({x, 0, z}, {float(650 * 1.7 * std::cos(t * 1.7)), 0, 0}, ++frame);
        am.update(frame, true);
        worst = std::max(worst, outstanding(am));
        worst_pending = std::max(worst_pending, am.stats().pending_requests);
        CHECK(outstanding(am) <= 32);
    }
    // Settle at a fixed point; every in-range good placement gets exactly one body.
    DVec3 rest{700, 0, -200};
    bool ok = settle(am, frame, [&] { return world.telemetry().pending_bodies == 0 && am.stats().queue_depth == 0; }, 600,
                     [&] { world.update(rest, {}, frame); });
    world.update(rest, {}, ++frame);
    CHECK(ok);
    std::uint32_t with_body = 0;
    std::set<std::uint32_t> unique;
    for (std::uint32_t p = 0; p < std::uint32_t(placements); ++p) {
        auto b = world.placement_body(p);
        if (b != kNoBody) { ++with_body; unique.insert(b); }
    }
    CHECK(with_body == phys.static_body_count() && unique.size() == with_body);
    CHECK(world.telemetry().failed_bodies > 0);  // corrupt objects reported, not hung
    std::printf("  rapid transitions: frames=300 worst_outstanding=%u (limit 32) worst_pending=%u peak_queued=%u bodies=%u failed_bodies=%u "
                "collisions_failed=%u cancelled=%u obsolete=%u backpressure_frames=%llu\n",
                worst, worst_pending, am.stats().peak_queued, with_body, world.telemetry().failed_bodies, am.stats().collisions_failed,
                am.stats().cancelled, am.stats().obsolete_results, (unsigned long long)am.stats().backpressure_frames);
    // Revision replacement under load.
    world.update({1200, 0, -300}, {}, ++frame);
    am.update(frame, true);
    world.set_revision(rev2);
    ok = settle(am, frame, [&] { return world.telemetry().pending_bodies == 0 && am.stats().queue_depth == 0; }, 600,
                [&] { world.update({300, 0, -50}, {}, frame); });
    world.update({300, 0, -50}, {}, ++frame);
    CHECK(ok);
    CHECK(phys.static_body_count() == 20);
    CHECK(world.collision_ready({300, 0, -50}, 10.f));
    frame += 1000;
    world.update({300, 0, -50}, {}, frame);
    am.update(frame, true);
    std::printf("  revision replacement: bodies=%u settled queue_depth=%u completed_bytes=%llu peak_completed_bytes=%llu\n",
                phys.static_body_count(), am.stats().queue_depth, (unsigned long long)am.stats().completed_bytes,
                (unsigned long long)am.stats().peak_completed_bytes);
    world.set_revision(nullptr);
}

static void test_shutdown_under_load() {
    TestStore store("shutdown");
    RevisionStore rs(store.root);
    std::vector<std::string> objs;
    for (int i = 0; i < 300; ++i) objs.push_back(store.put(geo1(16, 1000.f + i)));
    // Full queue + slow reads, destroyed immediately.
    Stopwatch sw;
    {
        AssetManager am(rs, nullptr, 2);
        am.budgets().max_queued = 128;
        am.test_before_read = [](const std::string&) { std::this_thread::sleep_for(std::chrono::milliseconds(2)); };
        for (auto& d : objs) am.acquire_mesh(d, 1.f);
        CHECK(am.pending_request_count() > 0);
    }
    double t1 = sw.seconds();
    CHECK(t1 < 2.0);
    // In-flight reads held, released from another thread while the destructor waits.
    Gate gate;
    Stopwatch sw2;
    std::thread releaser;
    {
        AssetManager am(rs, nullptr, 2);
        gate.attach(am);
        { std::lock_guard l(gate.m); gate.hold_all = true; }
        for (auto& d : objs) am.acquire_mesh(d, 1.f);
        CHECK(gate.wait_arrivals(2));
        releaser = std::thread([&] {
            std::this_thread::sleep_for(std::chrono::milliseconds(50));  // a slow read finishing during shutdown
            gate.open();
        });
    }  // destructor: drops the queue, joins the two held workers once they finish
    double t2 = sw2.seconds();
    releaser.join();
    CHECK(t2 < 2.0);
    CHECK(gate.arrived() == 2);  // nothing new started after stop
    std::printf("  shutdown: full queue %.3f s, held in-flight %.3f s (arrivals=%d)\n", t1, t2, gate.arrived());
}

static void test_preload_collision() {
    PhysicsWorld phys;
    phys.init(256, 1);
    TestStore store("preload");
    RevisionStore rs(store.root);
    std::string col = store.put(col1_box({1, 1, 1}));
    AssetManager am(rs, nullptr, 1);
    Gate gate;
    gate.attach(am);
    am.preload_collision(col, PhysicsWorld::box_shape({1, 1, 1}), Surface::Concrete, 88);
    auto* e = am.collision(col);
    CHECK(e && e->state == LoadState::Ready && e->refs == 0 && e->bytes == 88);
    am.acquire_collision(col, 1.f);
    CHECK(gate.arrived() == 0);  // served from the preloaded entry, no read
    am.release_collision(col);
    // Preload while a request is in flight: the request is cancelled and its result ignored.
    std::string col2 = store.put(col1_box({2, 1, 1}));
    { std::lock_guard l(gate.m); gate.hold_all = true; }
    am.acquire_collision(col2, 1.f);
    CHECK(gate.wait_arrivals(1));
    auto shape = PhysicsWorld::box_shape({2, 1, 1});
    am.preload_collision(col2, shape, Surface::Concrete, 88);
    gate.open();
    am.wait_idle(2);
    std::uint64_t frame = 1;
    am.update(frame, true);
    CHECK(am.collision(col2)->state == LoadState::Ready && am.collision(col2)->shape.holder.get() == shape.holder.get());
    CHECK(am.collision(col2)->refs == 1);
    CHECK(am.stats().obsolete_results == 1);
    am.release_collision(col2);
}

// ---------------------------------------------------------------- V1.4 Phase T.7: surface variation

static void test_surface_variation() {
    TestStore store("variation");
    RevisionStore rs(store.root);
    std::string tex = store.put(dds_rgba(7));
    std::string mesh = store.put(geo1(1, 3));
    RevBuilder rb(store, 0x6000);
    std::string plain = rb.material(tex), varied = rb.material(tex);
    rb.materials[varied]["variation"] = {{"macro", 0.5}, {"wear", 0.25}, {"damp", 0.0}, {"detail", 1.0},
                                         {"scale_m", 8.0}, {"seed", 4242}};
    rb.place(rb.asset(mesh, {}, varied), 1, -1);
    rb.place(rb.asset(mesh, {}, plain), 2, -1);
    auto rev = rb.publish(rs);
    int seen = 0;
    for (const auto& d : rev->materials) {
        if (d.varied()) {
            ++seen;
            CHECK(d.variation[0][0] == 0.5f && d.variation[0][1] == 0.25f && d.variation[0][2] == 0.f &&
                  d.variation[0][3] == 1.f);
            CHECK(d.variation[1][0] == 0.125f && d.variation[1][1] == 4242.f);
        } else {
            for (int r = 0; r < 2; ++r)
                for (int c = 0; c < 4; ++c) CHECK(d.variation[r][c] == 0.f);   // absent: all zero, shader skips
        }
    }
    CHECK(seen == 1 && rev->materials.size() == 2);
    auto refused = [&](const json& v, const char* what) {
        RevBuilder bad(store, 0x7000);
        std::string m = bad.material(tex);
        bad.materials[m]["variation"] = v;
        bad.place(bad.asset(mesh, {}, m), 1, -1);
        bool threw = false;
        try {
            bad.publish(rs);
        } catch (const std::exception& e) {
            threw = true;
            std::printf("  refused (%s): %s\n", what, e.what());
        }
        CHECK(threw);
    };
    json ok = {{"macro", 0.5}, {"wear", 0.0}, {"damp", 0.0}, {"detail", 0.0}, {"scale_m", 8.0}, {"seed", 1}};
    json v = ok;
    v["macro"] = 1.5;
    refused(v, "amount above 1");
    v = ok;
    v.erase("seed");
    refused(v, "missing seed");
    v = ok;
    v["scale_m"] = 0.1;
    refused(v, "scale below 0.5 m");
    v = ok;
    v["seed"] = 1.5;
    refused(v, "fractional seed");
}

int main(int argc, char** argv) {
    (void)argc;
    (void)argv;
    struct T { const char* name; std::function<void()> fn; };
    T tests[] = {{"B01 collision lifecycle", [] { test_lifecycle(collision_ops()); }},
                 {"B01 mesh lifecycle", [] { test_lifecycle(mesh_ops()); }},
                 {"B01 world single body per placement", test_world_single_body},
                 {"V1.5 base terrain viewing distance", test_base_terrain_reach},
                 {"V1.5 detailed ground over base terrain", test_detail_ground},
                 {"B01/B04 texture cache (headless bookkeeping)", test_textures},
                 {"B02 collision failures", test_collision_failures},
                 {"B05 queue limits + collision reserve + cancellation accounting", test_queue_limits},
                 {"B05 completed bytes cap + slow integration", test_completed_bytes_cap},
                 {"B05 rapid transitions + corrupt objects + revision replacement", test_world_load},
                 {"B05 shutdown under load", test_shutdown_under_load},
                 {"B03 preload_collision", test_preload_collision},
                 {"V1.3 ADR-024 layered terrain material", test_terrain_material},
                 {"V1.4 T.7 surface variation", test_surface_variation}};
    for (auto& t : tests) {
        int before = g_failures;
        std::printf("[%s]\n", t.name);
        std::fflush(stdout);
        try {
            t.fn();
        } catch (const std::exception& e) {
            ++g_failures;
            std::printf("  EXCEPTION %s\n", e.what());
        }
        std::printf("  %s\n", g_failures == before ? "ok" : "FAILED");
        std::fflush(stdout);
    }
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
