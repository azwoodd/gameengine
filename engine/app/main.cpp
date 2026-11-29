// Bobbin Mill runtime entry point.
//   BobbinMill [--world DIR] [--backend d3d11|d3d12|vulkan] [--width W --height H] [--no-vsync]
//              [--headless] [--script ROUTE.json] [--virtual-fps N] [--duration S]
//              [--screenshot OUT.png --screenshot-at S] [--report STEM] [--log FILE] [--validation]
#include "app/Benchmark.hpp"
#include "app/Diagnostics.hpp"
#include "gameplay/Game.hpp"

#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <imgui.h>
#include <imgui_impl_sdl3.h>
#include <nlohmann/json.hpp>

#include <atomic>
#include <fstream>
#include <sstream>
#include <future>
#include <thread>

#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"

using namespace bm;
using json = nlohmann::json;

namespace {

struct Options {
    fs::path world_dir, data_dir, script, screenshot, report, log, save_path;
    Backend backend =
#if D3D11_SUPPORTED
        Backend::D3D11;
#else
        Backend::Vulkan;
#endif
    int width = 1600, height = 900;
    bool headless = false, vsync = true, validation = false, fullscreen = false;
    double virtual_fps = 0, duration = 0, screenshot_at = 3.0;
    float lod_pixel_error = 1.0f;
    std::string benchmark = "manual";
    bool fixed_camera = false;
    double cam_x = 0, cam_y = 0, cam_z = 0, cam_yaw = 0, cam_pitch = 0;
    bool cull_none = false;
    int debug_view = 0;
    float time_of_day = -1;
    fs::path camera_route;
    double warmup = -1;
};

// Timed camera waypoints for repeatable benchmarks (benchmarks/routes/*.json).
struct CameraRoute {
    struct Point { double t; DVec3 pos; float yaw, pitch; };
    std::vector<Point> points;
    bool loop = true;
    void load(const fs::path& p) {
        auto j = json::parse(read_text(p, 1 << 20));
        loop = j.value("loop", true);
        for (const auto& q : j.at("points")) {
            Point pt{q.at("t").get<double>(), {q["pos"][0].get<double>(), q["pos"][1].get<double>(), q["pos"][2].get<double>()},
                     q.value("yaw", 0.f), q.value("pitch", 0.f)};
            require(points.empty() || pt.t > points.back().t, "camera route times must increase");
            points.push_back(pt);
        }
        require(points.size() >= 2, "camera route needs two points");
    }
    void sample(double t, DVec3& pos, float& yaw, float& pitch) const {
        double span = points.back().t;
        if (loop) t = std::fmod(t, span);
        t = std::min(t, span);
        size_t i = 1;
        while (i + 1 < points.size() && points[i].t < t) ++i;
        const auto &a = points[i - 1], &b = points[i];
        double u = (t - a.t) / (b.t - a.t);
        pos = a.pos + (b.pos - a.pos) * u;
        yaw = a.yaw + float(u) * wrap_angle((b.yaw - a.yaw) * kPi / 180.f) * 180.f / kPi;
        pitch = a.pitch + (b.pitch - a.pitch) * float(u);
    }
};

fs::path exe_dir(const char* argv0) {
    const char* base = SDL_GetBasePath();
    if (base) return fs::path(base);
    return fs::absolute(fs::path(argv0)).parent_path();
}

fs::path find_dir(const fs::path& exe, const char* name) {
    for (fs::path p : {exe / name, exe / ".." / name, exe / ".." / ".." / name, exe / ".." / ".." / ".." / name, fs::current_path() / name}) {
        std::error_code ec;
        if (fs::is_directory(p, ec)) return fs::weakly_canonical(p);
    }
    return {};
}

bool parse_args(int argc, char** argv, Options& o) {
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) throw std::runtime_error("missing value for " + a);
            return argv[++i];
        };
        if (a == "--world") o.world_dir = next();
        else if (a == "--data") o.data_dir = next();
        else if (a == "--backend") {
            std::string b = next();
            if (b == "d3d11") o.backend = Backend::D3D11;
            else if (b == "d3d12") o.backend = Backend::D3D12;
            else if (b == "vulkan") o.backend = Backend::Vulkan;
            else throw std::runtime_error("unknown backend " + b);
        } else if (a == "--width") o.width = std::stoi(next());
        else if (a == "--height") o.height = std::stoi(next());
        else if (a == "--fullscreen") o.fullscreen = true;
        else if (a == "--no-vsync") o.vsync = false;
        else if (a == "--headless") o.headless = true;
        else if (a == "--validation") o.validation = true;
        else if (a == "--script") o.script = next();
        else if (a == "--virtual-fps") o.virtual_fps = std::stod(next());
        else if (a == "--duration") o.duration = std::stod(next());
        else if (a == "--screenshot") o.screenshot = next();
        else if (a == "--screenshot-at") o.screenshot_at = std::stod(next());
        else if (a == "--report") o.report = next();
        else if (a == "--benchmark") o.benchmark = next();
        else if (a == "--log") o.log = next();
        else if (a == "--save") o.save_path = next();
        else if (a == "--lod-error") o.lod_pixel_error = std::stof(next());
        else if (a == "--debug-view") o.debug_view = std::stoi(next());
        else if (a == "--camera-route") o.camera_route = next();
        else if (a == "--warmup") o.warmup = std::stod(next());
        else if (a == "--time") o.time_of_day = std::stof(next());
        else if (a == "--camera") {  // fixed inspection camera: X Y Z YAW_DEG PITCH_DEG (runtime axes)
            o.fixed_camera = true;
            o.cam_x = std::stod(next()); o.cam_y = std::stod(next()); o.cam_z = std::stod(next());
            o.cam_yaw = std::stod(next()); o.cam_pitch = std::stod(next());
        }
        else if (a == "--help" || a == "-h") {
            std::printf("BobbinMill [--world DIR] [--backend d3d11|d3d12|vulkan] [--width W] [--height H] [--fullscreen] [--no-vsync]\n"
                        "           [--headless] [--script ROUTE.json] [--virtual-fps N] [--duration S]\n"
                        "           [--screenshot OUT.png] [--screenshot-at S] [--report STEM] [--benchmark NAME] [--log FILE]\n");
            return false;
        } else {
            throw std::runtime_error("unknown argument " + a);
        }
    }
    return true;
}

// Scripted route execution with expectations (repeatable input replay).
struct ScriptRunner {
    std::vector<ScriptStep> steps;
    std::vector<bool> fired;
    json results = json::array();
    bool failed = false;
    std::string last_label;

    void load(const fs::path& p) {
        steps = load_script(p.string());
        fired.assign(steps.size(), false);
    }
    // Returns the merged input for simulation time t (edges only on a step's first tick).
    InputState input(double t, Game& game, PhysicsWorld& physics, AssetManager& assets, World& world, const fs::path& save_dir) {
        InputState in;
        in.device = "script";
        for (size_t i = 0; i < steps.size(); ++i) {
            const auto& s = steps[i];
            if (t + 1e-9 < s.t0 || t > s.t1 + 1e-9) continue;
            bool first = !fired[i];
            fired[i] = true;
            const auto& si = s.input;
            in.move_x += si.move_x;
            in.move_y += si.move_y;
            in.look_x += si.look_x;
            in.look_y += si.look_y;
            in.sprint |= si.sprint;
            in.throttle += si.throttle;
            in.brake += si.brake;
            in.steer += si.steer;
            in.handbrake |= si.handbrake;
            if (si.device != "script") in.device = si.device;
            if (s.has_target) {  // steer towards the target in the camera frame
                DVec3 pos = game.focus();
                double dx = s.target_x - pos.x, dz = s.target_z - pos.z, d = std::hypot(dx, dz);
                if (d > 0.35) {
                    float yaw = game.camera_rig().yaw();
                    float fx = -std::sin(yaw), fz = -std::cos(yaw), rx = std::cos(yaw), rz = -std::sin(yaw);
                    in.move_y += float((dx * fx + dz * fz) / d);
                    in.move_x += float((dx * rx + dz * rz) / d);
                }
            }
            if (first) {
                in.jump |= si.jump;
                in.interact_pressed |= si.interact_pressed;
                if (!s.action.empty()) {
                    try {
                        act(s.action, t, game, physics, assets, world, save_dir);
                    } catch (const std::exception& e) {
                        expect(false, s.action, {{"error", e.what()}}, t);
                    }
                }
            } else {
                in.jump |= si.jump && s.t1 > s.t0;  // held jump within a step re-triggers only if requested over a span
            }
        }
        return in;
    }
    void expect(bool ok, const std::string& what, const json& detail, double t) {
        results.push_back({{"t", t}, {"check", what}, {"pass", ok}, {"detail", detail}});
        if (!ok) failed = true;
        BM_INFO("expect %s: %s %s", what.c_str(), ok ? "PASS" : "FAIL", detail.dump().c_str());
    }
    void act(const std::string& action, double t, Game& game, PhysicsWorld& physics, AssetManager& assets, World& world,
             const fs::path& save_dir) {
        std::istringstream ss(action);
        std::string cmd;
        ss >> cmd;
        auto& c = game.character();
        if (cmd == "teleport") {
            double x, y, z;
            ss >> x >> y >> z;
            game.teleport({x, y, z});
        } else if (cmd == "save") {
            std::string name, fault;
            ss >> name >> fault;
            std::string err;
            bool ok = game.save(save_dir / name, err, fault == "short" ? SaveFault::ShortWrite : fault == "disk" ? SaveFault::FailBeforeReplace : SaveFault::None);
            results.push_back({{"t", t}, {"action", action}, {"ok", ok}, {"error", err}});
        } else if (cmd == "load") {
            std::string name;
            ss >> name;
            std::string err;
            bool ok = game.load(save_dir / name, err);
            results.push_back({{"t", t}, {"action", action}, {"ok", ok}, {"error", err}});
        } else if (cmd == "corrupt") {  // corrupt a save file in place (AC-13)
            std::string name, how;
            ss >> name >> how;
            fs::path p = save_dir / name;
            std::string text = read_text(p, 1 << 20);
            if (how == "bytes") text[text.size() / 2] = '\x01';
            else if (how == "major") text.replace(text.find("\"version\": 1"), 12, "\"version\": 2");
            else if (how == "door") text.replace(text.find("\"id\": \"") + 7, 8, "deadbeef");
            std::ofstream(p, std::ios::binary) << text;
        } else if (cmd == "yaw") {  // camera heading in degrees (0 = north, CCW positive)
            float deg;
            ss >> deg;
            game.camera_rig().set_yaw(deg * kPi / 180.f);
        } else if (cmd == "to_vehicle") {  // stand beside the driver's door
            if (auto* v = game.vehicle()) {
                DVec3 door = v->to_world(v->def().seat + Vec3{1.3f, -0.9f, 0});
                game.teleport(door + DVec3{0, 0.2, 0});
            }
        } else if (cmd == "time") {
            float h;
            ss >> h;
            game.set_time_of_day(h);
        } else if (cmd == "door") {
            std::string which;
            ss >> which;
            auto* d = which == "nearest" ? game.interiors().nearest_door(c.position(), 50.f) : game.interiors().door(which);
            if (d) game.interiors().toggle_door(d->def->id);
        } else if (cmd == "delay_collision") {
            int ms;
            ss >> ms;
            assets.collision_delay_ms = ms;
        } else if (cmd == "camera_collision") {
            std::string v;
            ss >> v;
            game.camera_rig().collision_enabled = v == "on";
        } else if (cmd == "mark") {
            ss >> last_label;
            DVec3 p = game.focus();
            results.push_back({{"t", t}, {"mark", last_label}, {"position", {p.x, p.y, p.z}}, {"state", move_state_name(c.state())}});
        } else if (cmd == "expect") {
            std::string what;
            ss >> what;
            DVec3 p = game.focus();
            if (what == "state") {
                std::string s;
                ss >> s;
                expect(s == move_state_name(c.state()), action, {{"actual", move_state_name(c.state())}}, t);
            } else if (what == "possession") {
                std::string s;
                ss >> s;
                std::string actual = game.possession() == Possession::Driving ? "driving" : "on_foot";
                expect(s == actual, action, {{"actual", actual}}, t);
            } else if (what == "near") {
                double x, y, z, r;
                ss >> x >> y >> z >> r;
                double d = length(p - DVec3{x, y, z});
                expect(d <= r, action, {{"distance", d}, {"position", {p.x, p.y, p.z}}}, t);
            } else if (what == "moved_from_mark_gt") {
                double r;
                ss >> r;
                double d = 0;
                for (auto& rr : results)
                    if (rr.contains("mark") && rr["mark"] == last_label)
                        d = length(p - DVec3{rr["position"][0].get<double>(), rr["position"][1].get<double>(), rr["position"][2].get<double>()});
                expect(d > r, action, {{"distance", d}}, t);
            } else if (what == "height_gt" || what == "height_lt") {
                double h;
                ss >> h;
                expect(what == "height_gt" ? p.y > h : p.y < h, action, {{"y", p.y}}, t);
            } else if (what == "speed_gt") {
                double v;
                ss >> v;
                double s = game.possession() == Possession::Driving && game.vehicle() ? std::fabs(game.vehicle()->forward_speed()) : c.horizontal_speed();
                expect(s > v, action, {{"speed", s}}, t);
            } else if (what == "room_visible" || what == "room_hidden") {
                int room;
                ss >> room;
                bool vis = game.interiors().room_visible(0, room);
                expect(what == "room_visible" ? vis : !vis, action, {{"visible", vis}}, t);
            } else if (what == "landings_gt") {
                std::uint32_t n;
                ss >> n;
                expect(c.landings() > n, action, {{"landings", c.landings()}}, t);
            } else if (what == "not_state") {
                std::string st;
                ss >> st;
                expect(st != move_state_name(c.state()), action, {{"actual", move_state_name(c.state())}}, t);
            } else if (what == "grounded") {
                expect(c.grounded(), action, {{"state", move_state_name(c.state())}}, t);
            } else if (what == "door") {
                std::string state;
                ss >> state;
                bool any_open = false;
                for (auto& d : game.interiors().doors()) any_open |= d.open;
                expect((state == "open") == any_open, action, {{"open", any_open}}, t);
            } else if (what == "room") {
                int room;
                ss >> room;
                auto [ii, rr] = game.interiors().classify(game.character().position() + DVec3{0, 1.0, 0});
                expect(rr == room, action, {{"interior", ii}, {"room", rr}}, t);
            } else if (what == "event") {
                std::string needle;
                std::getline(ss, needle);
                needle.erase(0, needle.find_first_not_of(' '));
                bool found = false;
                for (const auto& e : game.events()) found |= e.text.find(needle) != std::string::npos;
                expect(found, action, {}, t);
            } else if (what == "bodies_gt") {
                std::uint32_t n;
                ss >> n;
                expect(physics.static_body_count() > n, action, {{"static_bodies", physics.static_body_count()}}, t);
            } else if (what == "no_collision_wait") {
                expect(world.telemetry().collision_not_ready_events == 0, action, {{"waits", world.telemetry().collision_not_ready_events}}, t);
            } else {
                expect(false, action, {{"error", "unknown expectation"}}, t);
            }
        }
    }
};

std::shared_ptr<const Revision> load_active(const RevisionStore& store, std::string& reason) {
    try {
        auto digest = store.active();
        if (!digest) {
            reason = "store has no active revision";
            return nullptr;
        }
        auto rev = store.load(*digest);
        // Cheap completeness check: every referenced object must exist (payloads are verified on load).
        auto exists = [&](const std::string& d) {
            std::error_code ec;
            return d.empty() || fs::exists(store.object_path(d), ec);
        };
        for (const auto& a : rev->assets)
            if (!exists(a.mesh) || !exists(a.collision)) throw DataError("missing object for asset " + a.id);
        for (const auto& m : rev->materials)
            if (!exists(m.tex_base) || !exists(m.tex_normal) || !exists(m.tex_orm)) throw DataError("missing texture for material " + m.id);
        return rev;
    } catch (const std::exception& e) {
        reason = e.what();
        return nullptr;
    }
}

}  // namespace

int main(int argc, char** argv) {
    Options opt;
    try {
        if (!parse_args(argc, argv, opt)) return 0;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "%s\n", e.what());
        return 2;
    }
    if (!opt.log.empty()) set_log_file(opt.log);
    fs::path exe = exe_dir(argv[0]);
    if (opt.data_dir.empty()) opt.data_dir = find_dir(exe, "data");
    if (opt.world_dir.empty()) {
        fs::path worlds = find_dir(exe, "worlds");
        for (const char* w : {"castlefield", "synthetic", "fixture"}) {
            std::error_code ec;
            if (!worlds.empty() && fs::exists(worlds / w / "store" / "active", ec)) {
                opt.world_dir = worlds / w;
                break;
            }
        }
    }
    if (opt.world_dir.empty()) {
        BM_ERROR("no world found; pass --world DIR (a folder containing store/active)");
        return 3;
    }
    if (opt.save_path.empty()) opt.save_path = opt.world_dir / "saves" / "slot1.json";
    BM_INFO("Bobbin Mill 1.0 | world %s | data %s", opt.world_dir.string().c_str(), opt.data_dir.string().c_str());

    if (!SDL_Init(opt.headless ? SDL_INIT_EVENTS : (SDL_INIT_VIDEO | SDL_INIT_GAMEPAD | SDL_INIT_EVENTS))) {
        BM_ERROR("SDL_Init failed: %s", SDL_GetError());
        return 4;
    }
    SDL_Window* window = nullptr;
    std::unique_ptr<Renderer> renderer;
    if (!opt.headless) {
        SDL_WindowFlags flags = SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY;
        if (opt.fullscreen) flags |= SDL_WINDOW_FULLSCREEN;
        window = SDL_CreateWindow("Bobbin Mill", opt.width, opt.height, flags);
        if (!window) {
            BM_ERROR("window creation failed: %s", SDL_GetError());
            return 4;
        }
        renderer = std::make_unique<Renderer>();
        RenderSettings rs;
        rs.backend = opt.backend;
        rs.vsync = opt.vsync;
        rs.validation = opt.validation;
        rs.lod_pixel_error = opt.lod_pixel_error;
        if (!renderer->init(window, rs)) {
            BM_ERROR("renderer initialisation failed (%s)", backend_name(opt.backend));
            return 5;
        }
        IMGUI_CHECKVERSION();
        ImGui::CreateContext();
        ImGuiIO& io = ImGui::GetIO();
        io.IniFilename = nullptr;
        io.BackendRendererName = "bobbin_diligent";
        io.BackendFlags |= ImGuiBackendFlags_RendererHasVtxOffset | ImGuiBackendFlags_RendererHasTextures;
        ImGui::StyleColorsDark();
        ImGui_ImplSDL3_InitForOther(window);
    }

    PhysicsWorld physics;
    physics.init(65536, 2);
    RevisionStore store(opt.world_dir / "store");
    auto assets_ptr = std::make_unique<AssetManager>(store, renderer.get(), 2);
    auto world_ptr = std::make_unique<World>(*assets_ptr, physics);
    auto game_ptr = std::make_unique<Game>(renderer.get(), physics, *assets_ptr, *world_ptr, opt.data_dir);
    AssetManager& assets = *assets_ptr;
    World& world = *world_ptr;
    Game& game = *game_ptr;
    WorldInfo info = load_world_info(opt.world_dir / "world.json");
    DiagnosticsState ui;
    ui.visible = false;

    std::string reason;
    auto rev = load_active(store, reason);
    if (!rev) {
        BM_ERROR("cannot activate world: %s", reason.c_str());
        return 6;
    }
    game.activate(rev);
    store.write_ack(rev->digest, true, "initial activation");
    ui.revision_status = "active " + rev->digest.substr(0, 12);
    std::string current = rev->digest, rejected;
    std::future<std::shared_ptr<const Revision>> pending;
    std::string pending_digest, pending_reason;
    double next_poll = 0.5;

    ScriptRunner script;
    if (!opt.script.empty()) {
        try {
            script.load(opt.script);
        } catch (const std::exception& e) {
            BM_ERROR("script: %s", e.what());
            return 2;
        }
    }
    InputSystem input;
    input.set_window(window);
    BenchmarkRecorder bench;
    bench.start(opt.warmup >= 0 ? opt.warmup : (opt.duration > 20 ? 5.0 : 0.0));
    CameraRoute route;
    if (!opt.camera_route.empty()) {
        try {
            route.load(opt.camera_route);
            opt.fixed_camera = true;
        } catch (const std::exception& e) {
            BM_ERROR("camera route: %s", e.what());
            return 2;
        }
    }
    DVec3 route_prev;
    FrameTimes times;
    Lighting ui_light;
    ui_light.debug_view = opt.debug_view;
    if (opt.time_of_day >= 0) game.set_time_of_day(opt.time_of_day);
    Camera cam;
    const double tick = 1.0 / 60.0;
    double acc = 0, wall = 0, sim_t = 0;
    std::uint64_t frame = 0;
    bool running = true, screenshot_done = opt.screenshot.empty();
    InputState pending_edges;
    std::uint64_t state_hash = 1469598103934665603ull;
    Stopwatch clock;
    double last = clock.seconds();

    while (running) {
        Stopwatch cpu;
        double now = clock.seconds();
        double frame_dt = opt.virtual_fps > 0 ? 1.0 / opt.virtual_fps : std::min(0.25, now - last);
        last = now;
        wall += frame_dt;
        // Events and input.
        if (window) {
            SDL_Event e;
            while (SDL_PollEvent(&e)) {
                ImGui_ImplSDL3_ProcessEvent(&e);
                if (e.type == SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED) renderer->resize(e.window.data1, e.window.data2);
                const auto& io = ImGui::GetIO();
                input.handle_event(e, io.WantCaptureKeyboard, io.WantCaptureMouse);
            }
        }
        InputState in = script.steps.empty() ? input.sample(float(frame_dt)) : script.input(sim_t, game, physics, assets, world, opt.world_dir / "saves");
        if (!script.steps.empty() && window) {  // still allow quitting a scripted run
            InputState live = input.sample(float(frame_dt));
            in.quit |= live.quit;
            in.toggle_debug |= live.toggle_debug;
        }
        if (in.quit) running = false;
        if (in.toggle_debug) ui.visible = !ui.visible;
        if (in.toggle_cursor && window) input.set_mouse_captured(!input.mouse_captured());
        if (in.quick_save) {
            std::string err;
            game.save(opt.save_path, err);
        }
        if (in.quick_load) {
            std::string err;
            game.load(opt.save_path, err);
        }
        pending_edges.jump |= in.jump;
        pending_edges.interact_pressed |= in.interact_pressed;

        // Fixed-tick simulation with bounded catch-up.
        Stopwatch sim_clock;
        acc += frame_dt;
        int steps = 0;
        while (acc >= tick && steps < 5) {
            InputState tick_in = in;
            tick_in.jump = pending_edges.jump;
            tick_in.interact_pressed = pending_edges.interact_pressed;
            pending_edges.jump = pending_edges.interact_pressed = false;
            game.fixed_tick(float(tick), tick_in);
            physics.step(float(tick));
            acc -= tick;
            sim_t += tick;
            ++steps;
            DVec3 f = game.focus();
            for (double v : {f.x, f.y, f.z}) {
                std::int64_t q = std::int64_t(std::llround(v * 1000.0));
                state_hash = (state_hash ^ std::uint64_t(q)) * 1099511628211ull;
            }
        }
        if (steps == 5 && acc >= tick) acc = 0;  // drop time rather than spiral
        times.sim_ms = sim_clock.ms();
        float alpha = float(acc / tick);

        // Revision watching: prepare in the background, swap at this frame boundary.
        if (wall >= next_poll && !pending.valid()) {
            next_poll = wall + 0.5;
            try {
                auto active = store.active();
                if (active && *active != current && *active != rejected) {
                    pending_digest = *active;
                    pending = std::async(std::launch::async, [&store, d = *active, &pending_reason] {
                        std::string why;
                        auto r = load_active(store, why);
                        if (!r || r->digest != d) pending_reason = why.empty() ? "active pointer changed during preparation" : why;
                        return r;
                    });
                }
            } catch (const std::exception& e) {
                BM_WARN("revision poll: %s", e.what());
            }
        }
        if (pending.valid() && pending.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
            auto next = pending.get();
            if (next && next->digest == pending_digest) {
                game.activate(next);
                current = next->digest;
                store.write_ack(current, true, "activated at frame " + std::to_string(frame));
                ui.revision_status = "active " + current.substr(0, 12) + " (hot swap)";
            } else {
                rejected = pending_digest;
                store.write_ack(pending_digest, false, pending_reason);
                ui.revision_status = "rejected " + pending_digest.substr(0, 12) + ": " + pending_reason;
                BM_WARN("revision %s rejected: %s", pending_digest.substr(0, 12).c_str(), pending_reason.c_str());
            }
        }

        // Streaming and presentation.
        Vec3 stream_velocity = game.focus_velocity();
        if (!route.points.empty()) {
            DVec3 p;
            float yaw, pitch;
            route.sample(wall, p, yaw, pitch);
            stream_velocity = frame_dt > 0 ? Vec3((p - route_prev) / frame_dt) : Vec3{};
            route_prev = p;
            opt.cam_x = p.x; opt.cam_y = p.y; opt.cam_z = p.z;
            opt.cam_yaw = yaw; opt.cam_pitch = pitch;
        }
        DVec3 stream_focus = opt.fixed_camera ? DVec3{opt.cam_x, opt.cam_y, opt.cam_z} : game.focus();
        world.update(stream_focus, stream_velocity, frame);
        assets.update(frame, true);
        if (opt.virtual_fps > 0) {
            // Deterministic replay: simulated time must not outrun IO, so wait (bounded) for queued
            // streaming work and integrate it before the next simulated frame.
            for (int settle = 0; settle < 50 && (assets.stats().queue_depth > 0 || world.telemetry().pending_bodies > 0); ++settle) {
                assets.wait_idle(0.2);
                assets.update(frame, true);
                world.update(stream_focus, stream_velocity, frame);
            }
        }
        game.frame(float(frame_dt), alpha, in, cam);
        if (opt.fixed_camera) {
            float yaw = float(opt.cam_yaw) * kPi / 180.f, pitch = float(opt.cam_pitch) * kPi / 180.f;
            cam.position = {opt.cam_x, opt.cam_y, opt.cam_z};
            cam.forward = {-std::sin(yaw) * std::cos(pitch), std::sin(pitch), -std::cos(yaw) * std::cos(pitch)};
        }
        if (renderer) {
            Lighting L = game.lighting();
            L.debug_view = ui_light.debug_view;
            L.fog_density = ui_light.fog_density;
            L.exposure *= ui_light.exposure;
            renderer->begin_frame(cam, L, sim_t);
            world.render(*renderer, cam);
            game.render(*renderer, cam, alpha);
            if (ui.physics_debug)
                physics.debug_draw(game.focus(), 60.f, [&](const DVec3& a, const DVec3& b, std::uint32_t c) {
                    renderer->line(Vec3(a - cam.position), Vec3(b - cam.position), c);
                });
            if (ui.portal_debug) game.interiors().debug_draw(*renderer, cam);
            ImGui_ImplSDL3_NewFrame();
            ImGui::NewFrame();
            draw_diagnostics(ui, game, world, assets, physics, *renderer, ui_light, times, info, cam);
            ImGui::Render();
            if (!screenshot_done && sim_t >= opt.screenshot_at) renderer->request_capture();
            renderer->end_frame();
            if (!screenshot_done) {
                std::vector<std::uint8_t> px;
                int w = 0, h = 0;
                if (renderer->take_capture(px, w, h)) {
                    for (size_t i = 3; i < px.size(); i += 4) px[i] = 255;
                    fs::create_directories(fs::absolute(opt.screenshot).parent_path());
                    stbi_write_png(opt.screenshot.string().c_str(), w, h, 4, px.data(), w * 4);
                    BM_INFO("screenshot %s (%dx%d)", opt.screenshot.string().c_str(), w, h);
                    screenshot_done = true;
                }
            }
        }
        times.cpu_ms = cpu.ms();
        times.frame_ms = frame_dt * 1000.0;
        times.push(float(times.frame_ms));
        FrameSample s;
        s.t = wall;
        s.interval_ms = frame_dt * 1000.0;
        s.cpu_ms = times.cpu_ms;
        auto pm = query_process_memory();
        s.working_set = pm.working_set;
        s.private_bytes = pm.private_bytes;
        if (renderer) {
            const auto& gs = renderer->stats();
            s.gpu_ms = gs.gpu_frame_ms;
            s.vram_local = gs.vram_local_usage;
            s.vram_shared = gs.vram_shared_usage;
            s.vram_budget = gs.vram_local_budget;
            s.draws = gs.draw_calls;
        }
        s.geometry_bytes = assets.stats().geometry_bytes;
        s.texture_bytes = assets.stats().texture_bytes;
        s.visible = world.telemetry().visible_instances;
        s.pending = assets.stats().queue_depth;
        s.bodies = physics.body_count();
        s.collision_hold = game.collision_hold();
        s.fallback_materials = assets.stats().fallback_materials;
        bench.add(s);
        ++frame;
        if (opt.duration > 0 && sim_t >= opt.duration && screenshot_done) running = false;
        if (opt.headless && opt.duration <= 0 && script.steps.empty()) running = false;
    }

    if (!opt.report.empty()) {
        const auto* r = world.revision();
        json meta = {{"engine", "Bobbin Mill 1.0"},
                     {"benchmark", opt.benchmark},
                     {"backend", opt.headless ? "headless" : backend_name(opt.backend)},
                     {"adapter", renderer ? renderer->stats().adapter : "none"},
                     {"driver", renderer ? renderer->stats().driver : "none"},
                     {"world", opt.world_dir.filename().string()},
                     {"asset_revision", r ? r->digest : ""},
                     {"placements", r ? r->placements.size() : 0},
                     {"resolution", {renderer ? renderer->width() : 0, renderer ? renderer->height() : 0}},
                     {"virtual_fps", opt.virtual_fps},
                     {"sim_seconds", sim_t},
                     {"state_hash", format("%016llx", (unsigned long long)state_hash)},
                     {"script_results", script.results},
                     {"script_failed", script.failed},
                     {"collision_waits", world.telemetry().collision_not_ready_events},
                     {"streaming", {{"render_cells", world.telemetry().render_cells}, {"visible", world.telemetry().visible_instances},
                                {"culled", world.telemetry().culled}, {"pending_meshes", world.telemetry().pending_meshes},
                                {"active_placements", world.telemetry().active_placements}, {"static_bodies", world.telemetry().static_bodies}}},
                     {"render", {{"draws", renderer ? renderer->stats().draw_calls : 0}, {"instances", renderer ? renderer->stats().instances : 0},
                                 {"triangles", renderer ? renderer->stats().triangles : 0}}},
                     {"assets", {{"meshes_ready", assets.stats().meshes_ready}, {"meshes_failed", assets.stats().meshes_failed},
                                 {"collisions_failed", assets.stats().collisions_failed}, {"textures_ready", assets.stats().textures_ready},
                                 {"textures_failed", assets.stats().textures_failed}, {"cancelled", assets.stats().cancelled},
                                 {"evicted", assets.stats().evicted}}}};
        json mats = json::array();
        if (r)
            for (size_t i = 0; i < assets.materials().size(); ++i) {
                const auto& me = assets.materials()[i];
                mats.push_back({{"name", r->materials[i].name}, {"refs", me.refs}, {"resident", me.resident_level},
                                {"desired", me.desired_level}, {"pending", me.pending_level}});
            }
        meta["materials"] = mats;
        json ev = json::array();
        for (const auto& e : game.events()) ev.push_back({{"t", e.t}, {"text", e.text}});
        meta["events"] = ev;
        DVec3 f = game.focus();
        meta["final"] = {{"position", {f.x, f.y, f.z}},
                         {"state", move_state_name(game.character().state())},
                         {"possession", game.possession() == Possession::Driving ? "driving" : "on_foot"}};
        bench.write(opt.report, meta.dump());
        BM_INFO("report written: %s.json", opt.report.string().c_str());
    }
    int code = script.failed ? 10 : 0;
    // Teardown order: gameplay bodies, streamed bodies and GPU objects, then the device.
    game_ptr.reset();
    world_ptr.reset();
    assets_ptr.reset();
    if (renderer) {
        ImGui_ImplSDL3_Shutdown();
        renderer->shutdown();
        ImGui::DestroyContext();
        renderer.reset();
    }
    if (window) SDL_DestroyWindow(window);
    SDL_Quit();
    return code;
}
