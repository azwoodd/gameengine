// Native runtime tests (no GPU): payload contracts, SHA-256, minimal Jolt shape from the golden
// fixture (G1), character physics at several tick rates (AC-04/AC-05), vehicle validation (AC-07/08),
// save recovery (AC-12/13), water triangulation and animation sanity.
#include "anim/CharacterAnim.hpp"
#include "gameplay/Character.hpp"
#include "gameplay/Interiors.hpp"
#include "gameplay/Save.hpp"
#include "core/Settings.hpp"
#include "gameplay/Vehicle.hpp"
#include "gameplay/Water.hpp"
#include "physics/Physics.hpp"
#include "world/Revision.hpp"

#include <Jolt/Jolt.h>

#include <Jolt/Physics/Collision/Shape/Shape.h>

#include <cstdio>
#include <fstream>
#include <functional>
#include <string>
#include <vector>

using namespace bm;

static int g_failures = 0, g_checks = 0;
#define CHECK(cond)                                                                    \
    do {                                                                               \
        ++g_checks;                                                                    \
        if (!(cond)) {                                                                 \
            ++g_failures;                                                              \
            std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);              \
        }                                                                              \
    } while (0)

template <class F>
static bool throws(F f) {
    try {
        f();
    } catch (const std::exception&) {
        return true;
    }
    return false;
}

static void test_sha256() {
    const char* abc = "abc";
    CHECK(to_hex(sha256(ByteSpan(reinterpret_cast<const std::uint8_t*>(abc), 3))) ==
          "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    CHECK(to_hex(sha256({})) == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    std::string m(1000, 'a');
    CHECK(to_hex(sha256(ByteSpan(reinterpret_cast<const std::uint8_t*>(m.data()), m.size()))) ==
          "41edece42d63e8d9bf515a9ba6932e1c20cbc9f5a5d134645adb5db1b9737ea3");
}

static void test_golden(const fs::path& root) {
    Bytes env = read_file(root / "fixtures/golden/wedge.mesh", 1 << 20);
    auto mesh = parse_mesh(unwrap_owpk(env));
    CHECK(mesh.vertices.size() == 4 && mesh.indices.size() == 12);
    // Corrupting any byte of the envelope or payload must be rejected.
    for (size_t off : {0u, 4u, 8u, 16u, 24u, 40u, 64u, 70u, 80u}) {
        Bytes bad = env;
        bad[off] ^= 1;
        CHECK(throws([&] { parse_mesh(unwrap_owpk(bad)); }));
    }
    for (const char* name : {"base.dds", "normal.dds", "orm.dds"}) {
        Bytes dds = read_file(root / "fixtures/golden/maps" / name, 1 << 20);
        auto img = parse_dds(dds);
        CHECK(img.width == 4 && img.height == 4 && img.mips.size() == 3);
        Bytes truncated(dds.begin(), dds.end() - 1);
        CHECK(throws([&] { parse_dds(truncated); }));
    }
    // G1: minimal Jolt shape from the golden geometry; bounds and support points agree with the mesh.
    CollisionData c;
    c.kind = CollisionKind::Mesh;
    for (auto& v : mesh.vertices) { c.vertices.push_back({v.px, v.py, v.pz}); c.bounds.add({v.px, v.py, v.pz}); }
    c.indices = mesh.indices;
    auto shape = PhysicsWorld::build_shape(c);
    JPH::AABox box = shape.get()->GetLocalBounds();
    CHECK(std::fabs(box.mMin.GetX() - c.bounds.min.x) < 1e-4f && std::fabs(box.mMax.GetY() - c.bounds.max.y) < 1e-4f &&
          std::fabs(box.mMax.GetZ() - c.bounds.max.z) < 1e-4f);
    CollisionData hull = c;
    hull.kind = CollisionKind::Convex;
    hull.indices.clear();
    auto convex = PhysicsWorld::build_shape(hull);
    // Convex hulls are re-centred on their centre of mass; compare in the original mesh frame.
    JPH::AABox hb = convex.get()->GetLocalBounds();
    hb.Translate(convex.get()->GetCenterOfMass());
    CHECK(std::fabs(hb.mMax.GetX() - c.bounds.max.x) < 0.03f && std::fabs(hb.mMin.GetZ() - c.bounds.min.z) < 0.03f);
}

static void test_triangulation() {
    std::vector<std::array<double, 2>> square = {{0, 0}, {10, 0}, {10, 10}, {0, 10}};
    CHECK(triangulate_polygon(square).size() == 6);
    std::vector<std::array<double, 2>> l = {{0, 0}, {4, 0}, {4, 1}, {1, 1}, {1, 4}, {0, 4}};  // concave
    CHECK(triangulate_polygon(l).size() == 12);
    WaterBody w;
    w.polygon = l;
    w.min_x = 0; w.max_x = 4; w.min_z = 0; w.max_z = 4;
    CHECK(w.contains(0.5, 3.0) && !w.contains(3.0, 3.0));
}

static void test_vehicle_defs(const fs::path& root) {
    std::string good = read_text(root / "data/vehicles/hatchback.json", 1 << 20);
    auto d = parse_vehicle(good);
    CHECK(d.wheels.size() == 4 && d.mass_kg == 1250);
    auto bad = [&](const std::string& from, const std::string& to) {
        std::string t = good;
        auto p = t.find(from);
        if (p == std::string::npos) return false;
        t.replace(p, from.size(), to);
        return throws([&] { parse_vehicle(t); });
    };
    CHECK(bad("\"mass_kg\": 1250", "\"mass_kg\": -5"));
    CHECK(bad("\"mass_kg\": 1250", "\"mass_kg\": 0"));
    CHECK(bad("\"max_torque_nm\": 260", "\"max_torque_nm\": 1e999"));
    CHECK(bad("\"min_length\": 0.25, \"max_length\": 0.45", "\"min_length\": 0.5, \"max_length\": 0.45"));
    CHECK(bad("{\"position\": [-0.78, 0.35, 1.25], \"handbrake\": true},", ""));  // odd wheel count
    CHECK(throws([] { parse_vehicle("{not json"); }));
}

// Flat ground + a 0.3 m step + a ledge for character tests.
static void build_test_ground(PhysicsWorld& phys) {
    phys.add_static(PhysicsWorld::box_shape({50, 0.5f, 50}), {0, -0.5, 0}, {}, 0.8f, 0);
    phys.add_static(PhysicsWorld::box_shape({2, 0.15f, 2}), {0, 0.15, -10}, {}, 0.8f, 0);   // step 0.3 m
    phys.add_static(PhysicsWorld::box_shape({3, 1.0f, 3}), {20, 1.0, 0}, {}, 0.8f, 0);      // 2 m ledge
    phys.optimize_broadphase();
}

struct RunResult {
    int land_tick = -1, fall_tick = -1;
    double max_y = 0, final_y = 0, final_z = 0;
};

static RunResult run_jump(double render_fps) {
    PhysicsWorld phys;
    phys.init(1024, 1);
    build_test_ground(phys);
    Character ch(phys);
    ch.spawn({0, 0.02, 0}, 0);
    WaterSystem water;
    RunResult r;
    const double tick = 1.0 / 60.0;
    double acc = 0, t = 0;
    int ticks = 0;
    bool jumped = false;
    while (ticks < 240) {
        acc += 1.0 / render_fps;
        while (acc >= tick) {
            InputState in;
            if (!jumped && ticks == 30) { in.jump = true; jumped = true; }
            ch.tick(float(tick), in, 0, water, true);
            phys.step(float(tick));
            acc -= tick;
            t += tick;
            ++ticks;
            r.max_y = std::max(r.max_y, ch.position().y);
            if (r.fall_tick < 0 && ch.state() == MoveState::Fall) r.fall_tick = ticks;
            if (r.land_tick < 0 && ch.state() == MoveState::Land) r.land_tick = ticks;
        }
    }
    r.final_y = ch.position().y;
    return r;
}

static void test_character() {
    // AC-05: identical fixed-tick behaviour at 30/60/144 rendered FPS.
    RunResult a = run_jump(30), b = run_jump(60), c = run_jump(144);
    std::printf("  jump: max %.3f m, fall tick %d, land tick %d (30/60/144: %d %d %d)\n", b.max_y, b.fall_tick, b.land_tick, a.land_tick,
                b.land_tick, c.land_tick);
    CHECK(b.max_y > 1.0 && b.max_y < 1.6);
    CHECK(b.land_tick > 30 && b.fall_tick > 30);
    CHECK(std::abs(a.land_tick - b.land_tick) <= 1 && std::abs(c.land_tick - b.land_tick) <= 1);
    CHECK(std::fabs(b.final_y) < 0.05);

    // Walk forward onto the 0.3 m step (stairs) and off the 2 m ledge (AC-04).
    PhysicsWorld phys;
    phys.init(1024, 1);
    build_test_ground(phys);
    Character ch(phys);
    ch.spawn({0, 0.02, -5}, 0);
    WaterSystem water;
    double top = 0;
    for (int i = 0; i < 180; ++i) {
        InputState in;
        in.move_y = 1;  // north (-Z) with camera yaw 0
        ch.tick(1.f / 60, in, 0, water, true);
        phys.step(1.f / 60);
        top = std::max(top, ch.position().y);
    }
    CHECK(top > 0.25);  // stepped up
    ch.teleport({20, 2.02, 2.0});
    bool fell = false, landed = false;
    for (int i = 0; i < 240; ++i) {
        InputState in;
        in.move_y = -1;  // walk south off the ledge
        ch.tick(1.f / 60, in, 0, water, true);
        phys.step(1.f / 60);
        fell |= ch.state() == MoveState::Fall;
        landed |= fell && ch.state() == MoveState::Land;
    }
    CHECK(fell && landed && ch.position().y < 0.1);

    // AC-06: with collision not ready the character neither falls nor moves horizontally.
    ch.teleport({0, 5, 0});
    DVec3 before = ch.position();
    for (int i = 0; i < 60; ++i) {
        InputState in;
        in.move_y = 1;
        ch.tick(1.f / 60, in, 0, water, false);
        phys.step(1.f / 60);
    }
    CHECK(length(ch.position() - before) < 0.01);
}

static void test_vehicle(const fs::path& root) {
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({200, 0.5f, 200}), {0, -0.5, 0}, {}, 1.0f, 0);
    phys.optimize_broadphase();
    auto run = [&](float mass, float torque) {
        std::string t = read_text(root / "data/vehicles/hatchback.json", 1 << 20);
        auto d = parse_vehicle(t);
        d.mass_kg = mass;
        d.max_torque_nm = torque;
        Vehicle v(phys);
        v.create(d, {0, 0.6, 0}, 0);
        for (int i = 0; i < 60; ++i) phys.step(1.f / 60);  // settle
        for (int i = 0; i < 300; ++i) {
            v.drive(1, 0, 0, false);
            phys.step(1.f / 60);
        }
        float speed = v.forward_speed();
        DVec3 p;
        Quat q;
        v.transform(p, q);
        return std::pair<float, double>(speed, p.z);
    };
    auto base = run(1250, 260);
    auto heavy = run(2500, 260);
    std::printf("  car: 5 s full throttle %.1f km/h (heavy %.1f km/h), moved z %.1f m\n", base.first * 3.6f, heavy.first * 3.6f, base.second);
    CHECK(base.first > 8.f);         // accelerates forward
    CHECK(base.second < -10.0);      // forward is north (-Z)
    CHECK(heavy.first < base.first); // AC-07: data-driven mass changes behaviour without recompilation
}

static void test_save(const fs::path& tmp) {
    fs::create_directories(tmp);
    fs::path slot = tmp / "slot.json";
    fs::remove(slot);
    fs::remove(fs::path(slot.string() + ".bak"));
    SaveGame s;
    s.world = "b0682fd8-4ac7-4461-a097-a3cda8af455f";
    s.world_revision = std::string(64, 'a');
    s.player = "5b0b6d3e-7a52-4c55-9a0f-000000000001";
    s.position = {1, 2, 3};
    s.spawn = {0, 0, 0};
    s.time_seconds = 100;
    s.doors = {{"c3f17fdb-d51c-4dd2-8500-000000000016", true}};
    std::string err;
    CHECK(write_save(slot, s, err));
    SaveGame s2 = s;
    s2.position = {9, 9, 9};
    CHECK(!write_save(slot, s2, err, SaveFault::ShortWrite));  // AC-12
    CHECK(!write_save(slot, s2, err, SaveFault::FailBeforeReplace));
    auto back = read_save(slot, err);
    CHECK(back && back->position.x == 1 && back->doors.size() == 1 && back->doors[0].second);
    CHECK(write_save(slot, s2, err));
    // Corrupt the primary: the previous complete slot is recovered from the backup (AC-12).
    { std::ofstream(slot, std::ios::binary) << "{\"version\": 1, garbage"; }
    bool used_backup = false;
    back = read_save(slot, err, &used_backup);
    CHECK(back && used_backup && back->position.x == 1);
    // AC-13: incompatible major version and malformed records are rejected before use.
    std::string text = save_to_json(s);
    std::string v2 = text;
    v2.replace(v2.find("\"version\": 1"), 12, "\"version\": 2");
    CHECK(!save_from_json(v2, err) && err.find("incompatible") != std::string::npos);
    std::string extra = text;
    extra.insert(1, "\"cheat\": true, ");
    CHECK(!save_from_json(extra, err));
    std::string nan = text;
    nan.replace(nan.find("\"time_seconds\": 100"), 19, "\"time_seconds\": -1");
    CHECK(!save_from_json(nan, err));
}


// AC-10 / AC-18: rooms A [0,8] and B [8,16] (shell-local x), entrance outside->A at x=0, door portal A<->B
// at x=8 bound to a door, window B->outside at x=16 (see, no walk) closing a cycle outside->A->B->outside.
static Revision make_interior_revision() {
    Revision rev;
    rev.version = 3;
    rev.cell_m = 125;
    rev.materials.push_back({});
    AssetDef a;
    a.id = "00000000-0000-0000-0000-0000000000a1";
    a.mesh = std::string(64, '0');
    a.materials = {0};
    rev.assets.push_back(a);
    Placement shell, door, prop_a, prop_b;
    door.position = {8, 0, -4};
    prop_a.position = {4, 0.5, -4};
    prop_b.position = {12, 0.5, -4};
    rev.placements = {shell, door, prop_a, prop_b};
    Interior in;
    in.id = "i";
    in.shell = 0;
    in.rooms = {{"A", AABB{{0, 0, -8}, {8, 3, 0}}}, {"B", AABB{{8, 0, -8}, {16, 3, 0}}}};
    auto quad = [](float x, float z0, float z1, float y0, float y1) {
        return std::vector<Vec3>{{x, y0, z0}, {x, y0, z1}, {x, y1, z1}, {x, y1, z0}};
    };
    in.portals.push_back({"entrance", -1, 0, quad(0, -5, -3, 0, 2.2f), true, true, ""});
    in.portals.push_back({"door", 0, 1, quad(8, -5, -3, 0, 2.2f), true, true, "d"});
    in.portals.push_back({"window", 1, -1, quad(16, -6, -2, 1, 2.5f), true, false, ""});
    rev.interiors.push_back(in);
    DoorDef d;
    d.id = "d";
    d.placement = 1;
    d.portal = "door";
    rev.doors.push_back(d);
    return rev;
}

static Camera look(const DVec3& pos, const Vec3& fwd) {
    Camera c;
    c.position = pos;
    c.forward = normalize(fwd);
    c.view = Mat4::look_to({0, 0, 0}, c.forward, {0, 1, 0});
    c.proj = Mat4::perspective_reversed(c.fov_y, 16.f / 9.f, c.near_m, c.far_m);
    c.view_proj = c.view * c.proj;
    c.frustum = Frustum::from(c.view_proj, true);
    return c;
}

static void test_portals() {
    Revision rev = make_interior_revision();
    Interiors in;
    in.set_revision(&rev, nullptr);
    CHECK(in.classify({4, 1.5, -4}) == std::make_pair(0, 0));
    CHECK(in.classify({12, 1.5, -4}) == std::make_pair(0, 1));
    CHECK(in.classify({-5, 1.5, -4}).first == -1);
    CHECK(in.room_member_count(0, 0) == 1 && in.room_member_count(0, 1) == 1);  // door panel excluded
    // Inside A looking at the closed door: B hidden; exterior behind the camera is not visible.
    in.update_visibility(look({4, 1.5, -4}, {1, 0, 0}));
    CHECK(in.room_visible(0, 0) && !in.room_visible(0, 1));
    CHECK(!in.exterior_visible());
    // Opening the door changes only that visibility edge.
    in.toggle_door("d");
    in.door("d")->angle = 90;  // as if animated
    in.update_visibility(look({4, 1.5, -4}, {1, 0, 0}));
    CHECK(in.room_visible(0, 1));
    CHECK(in.exterior_visible());  // through the door and B's window (cycle reaches outside)
    CHECK(in.room_member_count(0, 1) == 1);  // contents untouched
    // Outside looking at B's window with the door closed: B visible (window), A visible only via the
    // entrance route, which is in view (conservative, multiple routes).
    in.toggle_door("d");
    in.door("d")->angle = 0;
    in.update_visibility(look({24, 1.8, -4}, {-1, 0, 0}));
    CHECK(in.room_visible(0, 1));
    // Looking away from the building: nothing inside is visible.
    in.update_visibility(look({24, 1.8, -4}, {1, 0, 0}));
    CHECK(!in.room_visible(0, 0) && !in.room_visible(0, 1));
    // Windows never allow traversal; the door portal does only when open.
    CHECK(!in.portal_walkable(0, 2) && in.portal_see_through(0, 2));
    CHECK(!in.portal_walkable(0, 1));
    // Camera between rooms (inside the shell, in no room): conservative, everything visible.
    rev.interiors[0].rooms[1].bounds.min.x = 8.5f;
    Interiors gap;
    gap.set_revision(&rev, nullptr);
    gap.update_visibility(look({8.2, 1.5, -4}, {1, 0, 0}));
    CHECK(gap.room_visible(0, 0) && gap.room_visible(0, 1) && gap.exterior_visible());
}


// B08: settings round trip, malformed input, unsupported version, clamping.
static void test_settings(const fs::path& tmp) {
    fs::create_directories(tmp);
    fs::path f = tmp / "settings.json";
    UserSettings s;
    s.mouse_sensitivity = 0.004f;
    s.invert_y = true;
    s.fov_deg = 72;
    s.backend = "vulkan";
    std::string err, warn;
    CHECK(save_settings(f, s, err));
    UserSettings back;
    CHECK(load_settings(f, back, warn) && warn.empty());
    CHECK(back.mouse_sensitivity == 0.004f && back.invert_y && back.fov_deg == 72 && back.backend == "vulkan");
    bool ok = false;
    warn.clear();
    UserSettings bad = parse_settings_text("{not json", warn, ok);
    CHECK(!ok && !warn.empty() && bad.fov_deg == UserSettings{}.fov_deg);
    warn.clear();
    bad = parse_settings_text("{\"version\": 2, \"invert_y\": true}", warn, ok);
    CHECK(!ok && !bad.invert_y);
    warn.clear();
    bad = parse_settings_text("{\"version\": 1, \"fov_deg\": 1000, \"invert_y\": \"yes\", \"backend\": \"opengl\", \"width\": 10}", warn, ok);
    CHECK(ok && bad.fov_deg == 100.f && !bad.invert_y && bad.backend.empty() && bad.width == 640 && !warn.empty());
    UserSettings missing;
    warn.clear();
    CHECK(!load_settings(tmp / "absent.json", missing, warn));
}

static void test_animation() {
    CharacterAnimator a;
    CHECK(a.joint_count() == 17);
    a.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
    float head_idle = a.model_matrices()[4].m[3][1];
    CHECK(head_idle > 1.5f && head_idle < 1.8f);  // head height in character space
    for (int i = 0; i < 30; ++i) a.update(1.f / 60, MoveState::Run, 5.4f, 0, 1.8f, 5.4f);
    float lfoot_z = a.model_matrices()[13].m[3][2];
    for (int i = 0; i < 20; ++i) a.update(1.f / 60, MoveState::Run, 5.4f, 0, 1.8f, 5.4f);
    float lfoot_z2 = a.model_matrices()[13].m[3][2];
    CHECK(std::fabs(lfoot_z - lfoot_z2) > 0.05f);  // feet actually move while running
    CHECK(a.debug_weights().find("run") != std::string::npos);
    for (int i = 0; i < 30; ++i) a.update(1.f / 60, MoveState::Swim, 1.f, 0, 1.8f, 5.4f);
    CHECK(a.debug_weights().find("swim") != std::string::npos);
}

int main(int argc, char** argv) {
    fs::path root = argc > 1 ? fs::path(argv[1]) : fs::current_path();
    struct T { const char* name; std::function<void()> fn; };
    T tests[] = {{"sha256", test_sha256},
                 {"golden fixture + Jolt shape", [&] { test_golden(root); }},
                 {"triangulation", test_triangulation},
                 {"vehicle definitions", [&] { test_vehicle_defs(root); }},
                 {"character", test_character},
                 {"vehicle dynamics", [&] { test_vehicle(root); }},
                 {"save", [&] { test_save(fs::temp_directory_path() / "bobbin_runtime_tests"); }},
                 {"animation", test_animation},
                 {"portals", test_portals},
                 {"settings", [&] { test_settings(fs::temp_directory_path() / "bobbin_settings_tests"); }}};
    for (auto& t : tests) {
        int before = g_failures;
        std::printf("[%s]\n", t.name);
        try {
            t.fn();
        } catch (const std::exception& e) {
            ++g_failures;
            std::printf("  EXCEPTION %s\n", e.what());
        }
        std::printf("  %s\n", g_failures == before ? "ok" : "FAILED");
    }
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
