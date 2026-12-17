// Asye runtime entry point.
//   FreeWorld [--world DIR] [--backend d3d11|d3d12|vulkan] [--width W --height H] [--no-vsync]
//              [--headless] [--script ROUTE.json] [--virtual-fps N] [--duration S]
//              [--screenshot OUT.png --screenshot-at S] [--report STEM] [--log FILE] [--validation]
#include "app/Benchmark.hpp"
#include "app/Diagnostics.hpp"
#include "app/WorldForgeRuntime.hpp"
#include "app/Expedition.hpp"
#include "studio/Panel.hpp"
#include "studio/Automation.hpp"
#include "studio/StudioInbox.hpp"
#include "gameplay/Game.hpp"
#include "core/Settings.hpp"
#include "world/CandidatePrep.hpp"
#include "script/ScriptHost.hpp"

#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <imgui.h>
#include <imgui_impl_sdl3.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cstdlib>
#include <atomic>
#include <cstdint>
#include <fstream>
#include <sstream>
#include <future>
#include <thread>

#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"

// The game's own committed memory and the whole machine's free memory, in MiB (0 where unknown). Defined at the end
// of this file, away from the Windows headers.
static void memory_mib(double& game, double& machine_free);

using namespace bm;
using json = nlohmann::json;

namespace {

UserSettings g_settings;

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
    bool atlas_loading = false;
    float terrain_radius = StreamingConfig{}.terrain_radius;  // how far base terrain is drawn
    bool vsync_from_cli = false;
    bool studio = false; // opt-in: normal runtime path remains unchanged
    int msaa = 4;  // V1.3: --no-vsync wins over the saved setting for this run (not persisted)
    float wetness = 0.0f;       // V1.4: --wetness 0..1 (rain-soaked surfaces and puddles)
    bool shadow_blend = true;   // V1.4: --shadow-blend 0|1 (cascade transition blending; comparison runs)
    bool clouds = true;         // V1.5 county sky; --clouds 0 disables the volume pass
    int ao = -1;                // V1.5 ambient occlusion: --ao 0|1; by default on in county worlds
    double virtual_fps = 0, duration = 0, screenshot_at = 3.0;
    fs::path camera_trace;  // V1.3: per-frame camera CSV (motion smoothness, defect E03)
    float lod_pixel_error = 1.0f;
    std::string benchmark = "manual";
    fs::path settings_path;
    bool reset_settings = false, backend_from_cli = false;
    bool fixed_camera = false;
    double cam_x = 0, cam_y = 0, cam_z = 0, cam_yaw = 0, cam_pitch = 0;
    bool cull_none = false;
    int traffic = 0;                // ambient AI cars (V1.2); 0 = off
    int pedestrians = 0;            // ambient walkers (V1.2); 0 = off
    std::uint64_t traffic_seed = 1;
    int debug_view = 0;
    float time_of_day = -1;
    fs::path camera_route, film;
    float film_fov = 60;
    double warmup = -1;
    fs::path studio_script, studio_results;  // V1.5: repeatable Studio command steps (requires --studio)
    bool studio_inbox = false;               // V1.5: accept MCP bridge requests (store/studio_inbox, whitelisted steps)
    bool studio_inbox_allow_quit = false;    // tests only: the inbox may close Studio
    fs::path geo_preview; // optional derived geography, Studio only
    fs::path worldforge_dir;  // WorldForge M1b (opt-in): canonical planet terrain world folder; unset = unchanged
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
        if (a == "--studio") o.studio = true;
        else if (a == "--studio-script") o.studio_script = next();
        else if (a == "--studio-results") o.studio_results = next();
        else if (a == "--studio-inbox") o.studio_inbox = true;
        else if (a == "--studio-inbox-allow-quit") o.studio_inbox_allow_quit = true;
        else if (a == "--geo-preview") o.geo_preview = next();
        else if (a == "--world") o.world_dir = next();
        else if (a == "--worldforge") o.worldforge_dir = next();
        else if (a == "--atlas-loading") o.atlas_loading = true;
        else if (a == "--data") o.data_dir = next();
        else if (a == "--settings") o.settings_path = next();
        else if (a == "--reset-settings") o.reset_settings = true;
        else if (a == "--backend") {
            o.backend_from_cli = true;
            std::string b = next();
            if (b == "d3d11") o.backend = Backend::D3D11;
            else if (b == "d3d12") o.backend = Backend::D3D12;
            else if (b == "vulkan") o.backend = Backend::Vulkan;
            else throw std::runtime_error("unknown backend " + b);
        } else if (a == "--width") o.width = std::stoi(next());
        else if (a == "--height") o.height = std::stoi(next());
        else if (a == "--fullscreen") o.fullscreen = true;
        else if (a == "--terrain-radius") o.terrain_radius = std::clamp(std::stof(next()), 1000.f, 30000.f);
        else if (a == "--msaa") o.msaa = std::max(1, std::min(8, std::stoi(next())));  // V1.3: 1 = off
        else if (a == "--wetness") o.wetness = std::max(0.f, std::min(1.f, std::stof(next())));  // V1.4
        else if (a == "--shadow-blend") o.shadow_blend = std::stoi(next()) != 0;               // V1.4
        else if (a == "--clouds") o.clouds = std::stoi(next()) != 0;
        else if (a == "--ao") o.ao = std::stoi(next()) != 0 ? 1 : 0;
        else if (a == "--no-vsync") {
            o.vsync = false;
            o.vsync_from_cli = true;
        }
        else if (a == "--headless") o.headless = true;
        else if (a == "--validation") o.validation = true;
        else if (a == "--script") o.script = next();
        else if (a == "--virtual-fps") o.virtual_fps = std::stod(next());
        else if (a == "--traffic") o.traffic = std::clamp(std::stoi(next()), 0, 64);
        else if (a == "--traffic-seed") o.traffic_seed = std::stoull(next());
        else if (a == "--pedestrians") o.pedestrians = std::clamp(std::stoi(next()), 0, 128);
        else if (a == "--duration") o.duration = std::stod(next());
        else if (a == "--screenshot") o.screenshot = next();
        else if (a == "--screenshot-at") o.screenshot_at = std::stod(next());
        else if (a == "--report") o.report = next();
        else if (a == "--camera-trace") o.camera_trace = next();
        else if (a == "--benchmark") o.benchmark = next();
        else if (a == "--log") o.log = next();
        else if (a == "--save") o.save_path = next();
        else if (a == "--lod-error") o.lod_pixel_error = std::stof(next());
        else if (a == "--debug-view") o.debug_view = std::stoi(next());
        else if (a == "--film") o.film = next();
        else if (a == "--film-fov") o.film_fov = std::clamp(std::stof(next()), 10.f, 100.f);
        else if (a == "--camera-route") o.camera_route = next();
        else if (a == "--warmup") o.warmup = std::stod(next());
        else if (a == "--time") o.time_of_day = std::stof(next());
        else if (a == "--camera") {  // fixed inspection camera: X Y Z YAW_DEG PITCH_DEG (runtime axes)
            o.fixed_camera = true;
            o.cam_x = std::stod(next()); o.cam_y = std::stod(next()); o.cam_z = std::stod(next());
            o.cam_yaw = std::stod(next()); o.cam_pitch = std::stod(next());
        }
        else if (a == "--help" || a == "-h") {
            std::printf("FreeWorld [--world DIR] [--backend d3d11|d3d12|vulkan] [--width W] [--height H] [--fullscreen] [--no-vsync]\n"
                        "           [--studio] (native development workspace) [--studio-script STEPS.json --studio-results OUT.json]\n"
                        "           [--headless] [--script ROUTE.json] [--virtual-fps N] [--duration S]\n"
                        "           [--screenshot OUT.png] [--screenshot-at S] [--report STEM] [--benchmark NAME] [--log FILE] [--msaa 1|2|4|8]\n"
                        "           [--camera-trace OUT.csv]  (per-frame camera position/direction/boom for smoothness analysis)\n"
                        "           [--traffic N] [--traffic-seed S] [--pedestrians N]\n"
                        "           [--wetness 0..1] [--shadow-blend 0|1]  (V1.4: wet surfaces; shadow cascade blending)\n"
                        "           [--worldforge DIR]  (WorldForge M1b: synthetic planet terrain world folder; not with --world/--studio)\n");
            return false;
        } else {
            throw std::runtime_error("unknown argument " + a);
        }
    }
    if (o.studio && (o.headless || !o.script.empty() || o.fixed_camera || !o.camera_route.empty()))
        throw std::runtime_error("--studio requires an interactive world, not headless/script/fixed camera");
    if (!o.studio_script.empty() && (!o.studio || o.studio_results.empty()))
        throw std::runtime_error("--studio-script requires --studio and --studio-results");
    if (!o.geo_preview.empty() && !o.studio) throw std::runtime_error("--geo-preview requires --studio");
    if ((o.studio_inbox || o.studio_inbox_allow_quit) && !o.studio) throw std::runtime_error("--studio-inbox requires --studio");
    if (o.atlas_loading && (o.worldforge_dir.empty() || o.headless))
        throw std::runtime_error("--atlas-loading requires a graphical --worldforge visit");
    if (!o.worldforge_dir.empty() && (!o.world_dir.empty() || o.studio))
        throw std::runtime_error("--worldforge cannot be combined with --world or --studio");
    return true;
}

// Scripted route execution with expectations (repeatable input replay).
struct ScriptRunner {
    std::vector<ScriptStep> steps;
    std::vector<bool> fired;
    json results = json::array();
    bool failed = false;
    std::string last_label;
    // WorldForge (opt-in): handles "wf ..." actions; unset outside WorldForge mode.
    std::function<bool(const std::string&, double, json&, bool&)> extra;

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
            in.dash |= si.dash;
            in.crouch |= si.crouch;
            in.prone |= si.prone;
            in.throttle += si.throttle;
            in.brake += si.brake;
            in.steer += si.steer;
            in.handbrake |= si.handbrake;
            if (si.device != "script") in.device = si.device;
            if (s.has_target && game.possession() == Possession::Driving) {  // keep the car heading for the target
                if (auto* v = game.vehicle()) {
                    const DVec3 pos = game.focus();
                    const DVec3 ahead = v->to_world({0, 0, -1}) - pos;
                    const double dx = s.target_x - pos.x, dz = s.target_z - pos.z, d = std::hypot(dx, dz);
                    const double f = std::hypot(ahead.x, ahead.z);
                    if (d > 1.0 && f > 1e-3) {
                        const double side = (dx * -ahead.z + dz * ahead.x) / (d * f);   // right of the car
                        const double front = (dx * ahead.x + dz * ahead.z) / (d * f);
                        in.steer += clampf(float(front < 0 ? (side < 0 ? -1.0 : 1.0) : side * 2.0), -1.f, 1.f);
                    }
                }
            } else if (s.has_target) {  // steer towards the target in the camera frame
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
        if (extra && extra(action, t, results, failed)) return;
        std::istringstream ss(action);
        std::string cmd;
        ss >> cmd;
        auto& c = game.character();
        if (cmd == "travel") {  // as the diagnostics Travel list does: x z [expected ground height]
            double x, z, y;
            ss >> x >> z;
            std::optional<double> height;
            if (ss >> y) height = y;
            if (!game.travel(x, z, height)) expect(false, action, {{"error", "cannot travel yet"}}, t);
        } else if (cmd == "teleport") {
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
        } else if (cmd == "setting") {  // change a user setting as the UI would
            std::string key;
            double v;
            ss >> key >> v;
            if (key == "mouse_sensitivity") g_settings.mouse_sensitivity = float(v);
            else if (key == "invert_y") g_settings.invert_y = v != 0;
            else if (key == "fov_deg") g_settings.fov_deg = float(v);
            else if (key == "lod_pixel_error") g_settings.lod_pixel_error = float(v);
            else if (key == "volume") g_settings.volume = float(v);
            else expect(false, action, {{"error", "unknown setting"}}, t);
            game.settings_changed = true;
        } else if (cmd == "yaw") {  // camera heading in degrees (0 = north, CCW positive)
            float deg;
            ss >> deg;
            game.camera_rig().set_yaw(deg * kPi / 180.f);
        } else if (cmd == "to_vehicle") {  // stand beside the driver's door
            if (auto* v = game.vehicle()) {
                // The first exit marker is the driver's side door (feet height); V1.1 derived it from the
                // seat height, which put the player underground once the seat moved to a real H-point.
                Vec3 local = v->def().exits.empty() ? v->def().seat + Vec3{1.3f, -0.9f, 0} : v->def().exits[0];
                game.teleport(v->to_world(local) + DVec3{0, 0.2, 0});
            }
        } else if (cmd == "place_vehicle") {  // test setup: move the car (and any driver) to x y z yaw_deg
            double x, y, z;
            float deg = 0;
            ss >> x >> y >> z >> deg;
            if (auto* v = game.vehicle()) v->place({x, y, z}, deg * kPi / 180.f);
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
            } else if (what == "arrived") {  // travel finished within r metres (plan) of x z
                double x, z, r;
                ss >> x >> z >> r;
                const double d = std::hypot(p.x - x, p.z - z);
                expect(!game.travelling() && d <= r, action, {{"distance", d}, {"position", {p.x, p.y, p.z}}}, t);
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
            } else if (what == "setting") {
                std::string key;
                double v;
                ss >> key >> v;
                double actual = key == "mouse_sensitivity" ? g_settings.mouse_sensitivity : key == "invert_y" ? double(g_settings.invert_y)
                              : key == "fov_deg" ? g_settings.fov_deg : key == "lod_pixel_error" ? g_settings.lod_pixel_error
                              : key == "volume" ? g_settings.volume : -1e9;
                expect(std::fabs(actual - v) < 1e-5, action, {{"actual", actual}}, t);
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
            } else if (what == "vehicle_flooded") {
                auto* v = game.vehicle();
                expect(v && v->engine_flooded(), action, {{"depth", game.vehicle_water_depth()}}, t);
            } else if (what == "camera_above_water") {  // V1.3 E03: the follow camera never dips into the water
                DVec3 cp = game.camera_rig().position();
                auto w = game.water().query(cp.x, cp.z);
                double gap = w ? cp.y - w.surface_y : 1e9;
                expect(!w || gap > 0.25, action, {{"camera_y", cp.y}, {"above_surface", gap}}, t);
            } else if (what == "message_empty") {  // V1.3 H01: no stale HUD notice
                expect(game.last_message().empty(), action, {{"message", game.last_message()}}, t);
            } else if (what == "message_contains") {
                std::string needle;
                std::getline(ss, needle);
                needle.erase(0, needle.find_first_not_of(' '));
                expect(game.last_message().find(needle) != std::string::npos, action, {{"message", game.last_message()}}, t);
            } else if (what == "vehicle_visuals_loaded") {
                auto [refd, loaded] = game.vehicle_visual_status();
                expect(refd > 0 && loaded == refd, action, {{"referenced", refd}, {"loaded", loaded}}, t);
            } else if (what == "traffic_gt" || what == "traffic_moving_gt") {
                std::size_t n;
                ss >> n;
                auto st = game.traffic_stats();
                std::size_t have = what == "traffic_gt" ? st.cars : st.moving;
                expect(have > n, action, {{"cars", st.cars}, {"moving", st.moving}, {"lanes", game.traffic_lanes()}}, t);
            } else if (what == "pedestrians_gt" || what == "pedestrians_moving_gt") {
                std::size_t n;
                ss >> n;
                auto st = game.pedestrian_stats();
                std::size_t have = what == "pedestrians_gt" ? st.walkers : st.moving;
                expect(have > n, action, {{"walkers", st.walkers}, {"moving", st.moving}, {"lines", st.lines},
                                          {"max_ground_gap", st.max_ground_gap}}, t);
            } else if (what == "traffic_on_lanes") {  // every AI car within 3 m of its lane, none overturned
                auto st = game.traffic_stats();
                expect(st.cars > 0 && st.max_lane_error < 3.0 && st.overturned == 0, action,
                       {{"cars", st.cars}, {"max_lane_error", st.max_lane_error}, {"overturned", st.overturned}}, t);
            } else if (what == "vehicles") {
                std::size_t n;
                ss >> n;
                expect(game.vehicle_count() == n, action, {{"count", game.vehicle_count()}}, t);
            } else if (what == "vehicle_speed_lt") {
                float lim;
                ss >> lim;
                auto* v = game.vehicle();
                expect(v && std::fabs(v->forward_speed()) < lim, action, {{"speed", v ? v->forward_speed() : 0.f}}, t);
            } else if (what == "vehicle_upright_gt") {
                float u;
                ss >> u;
                auto* v = game.vehicle();
                expect(v && v->uprightness() > u, action, {{"uprightness", v ? v->uprightness() : -2.f}}, t);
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

}  // namespace

int main(int argc, char** argv) {
    Options opt;
    try {
        // Settings precedence: defaults < settings file < command line. Pre-scan for the settings path.
        for (int i = 1; i + 1 < argc; ++i)
            if (std::string(argv[i]) == "--settings") opt.settings_path = argv[i + 1];
        // WorldForge keeps its own settings in its world folder (config/), never the shared user settings.
        for (int i = 1; i + 1 < argc; ++i)
            if (std::string(argv[i]) == "--worldforge" && opt.settings_path.empty())
                opt.settings_path = fs::path(argv[i + 1]) / "config" / "settings.json";
        for (int i = 1; i < argc; ++i)
            if (std::string(argv[i]) == "--reset-settings") opt.reset_settings = true;
        if (opt.settings_path.empty()) {
            if (char* pref = SDL_GetPrefPath("BobbinMill", "BobbinMill")) {
                opt.settings_path = fs::path(pref) / "settings.json";
                SDL_free(pref);
            }
        }
        std::string warn;
        if (!opt.reset_settings && !opt.settings_path.empty()) load_settings(opt.settings_path, g_settings, warn);
        if (!warn.empty()) std::fprintf(stderr, "%s\n", warn.c_str());
        opt.width = g_settings.width;
        opt.height = g_settings.height;
        opt.vsync = g_settings.vsync;
        opt.msaa = g_settings.msaa;
        opt.fullscreen = g_settings.fullscreen;
        opt.lod_pixel_error = g_settings.lod_pixel_error;
        if (g_settings.backend == "d3d11") opt.backend = Backend::D3D11;
        else if (g_settings.backend == "d3d12") opt.backend = Backend::D3D12;
        else if (g_settings.backend == "vulkan") opt.backend = Backend::Vulkan;
        if (!parse_args(argc, argv, opt)) return 0;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "%s\n", e.what());
        return 2;
    }
    if (!opt.log.empty()) set_log_file(opt.log);
    fs::path exe = exe_dir(argv[0]);
    // Crash dumps next to the log (WorldBuilder: the world folder), else under the executable's folder.
    install_crash_handler(!opt.log.empty() ? fs::absolute(opt.log).parent_path() : exe / "crashdumps");
    if (opt.data_dir.empty()) opt.data_dir = find_dir(exe, "data");
    if (!opt.worldforge_dir.empty()) opt.world_dir = fs::absolute(opt.worldforge_dir);  // saves, characters, logs live there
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
    BM_INFO("Asye | Free World | world %s | data %s", opt.world_dir.string().c_str(), opt.data_dir.string().c_str());

    if (!SDL_Init(opt.headless ? SDL_INIT_EVENTS : (SDL_INIT_VIDEO | SDL_INIT_GAMEPAD | SDL_INIT_EVENTS))) {
        BM_ERROR("SDL_Init failed: %s", SDL_GetError());
        return 4;
    }
    SDL_Window* window = nullptr;
    std::unique_ptr<Renderer> renderer;
    if (!opt.headless) {
        SDL_WindowFlags flags = SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY;
        if (opt.atlas_loading) flags |= SDL_WINDOW_HIDDEN;
        if (opt.fullscreen) flags |= SDL_WINDOW_FULLSCREEN;
        window = SDL_CreateWindow(opt.studio ? "Asye Studio (development preview)" : opt.worldforge_dir.empty() ? "Asye" : "Free World", opt.width, opt.height, flags);
        if (!window) {
            BM_ERROR("window creation failed: %s", SDL_GetError());
            return 4;
        }
        renderer = std::make_unique<Renderer>();
        RenderSettings rs;
        rs.backend = opt.backend;
        rs.vsync = opt.vsync;
        rs.msaa = opt.msaa;
        rs.shadow_blend = opt.shadow_blend;
        rs.validation = opt.validation;
        rs.lod_pixel_error = opt.lod_pixel_error;
        rs.fov_y_deg = g_settings.fov_deg;
        if (!renderer->init(window, rs)) {
            BM_ERROR("renderer initialisation failed (%s)", backend_name(opt.backend));
            // Recovery: a backend persisted in settings (not forced on the command line) falls back to
            // the build default so a bad preference cannot stop the engine from starting.
            Backend fallback =
#if D3D11_SUPPORTED
                Backend::D3D11;
#else
                Backend::Vulkan;
#endif
            if (opt.backend_from_cli || g_settings.backend.empty() || opt.backend == fallback) return 5;
            BM_WARN("falling back to %s and clearing the persisted backend", backend_name(fallback));
            renderer = std::make_unique<Renderer>();
            rs.backend = opt.backend = fallback;
            g_settings.backend.clear();
            if (!renderer->init(window, rs)) return 5;
        }
        if (opt.atlas_loading) BM_INFO("atlas: renderer ready");
        IMGUI_CHECKVERSION();
        ImGui::CreateContext();
        ImGuiIO& io = ImGui::GetIO();
        io.IniFilename = nullptr;
        io.BackendRendererName = "asye_diligent";
        io.BackendFlags |= ImGuiBackendFlags_RendererHasVtxOffset | ImGuiBackendFlags_RendererHasTextures;
        ImGui::StyleColorsDark();
        ImGui_ImplSDL3_InitForOther(window);
    }

    PhysicsWorld physics;
    physics.init(65536, 2);
    RevisionStore store(opt.world_dir / "store");
    auto assets_ptr = std::make_unique<AssetManager>(store, renderer.get(), 2);
    auto world_ptr = std::make_unique<World>(*assets_ptr, physics);
    world_ptr->config().terrain_radius = opt.terrain_radius;
    auto game_ptr = std::make_unique<Game>(renderer.get(), physics, *assets_ptr, *world_ptr, opt.data_dir);
    game_ptr->load_character({opt.world_dir / "characters" / "player", opt.data_dir / "characters" / "player"});
    AssetManager& assets = *assets_ptr;
    World& world = *world_ptr;
    Game& game = *game_ptr;
    {
        const char* base = SDL_GetBasePath();  // the built-in window rooms are copied next to the executable
        world.window_pictures.open(opt.world_dir, fs::path(base ? base : ".") / "window_pictures");
    }
    // V1.5 gameplay scripts: <world>/scripts/*.lua (game, and Studio while playing). F7 reloads them.
    struct LiveScriptWorld : ScriptWorld {
        World* world = nullptr;
        fs::path names_file;
        std::map<std::string, std::string> names;  // readable name -> placement id
        void read_names() {
            names.clear();
            std::ifstream in(names_file, std::ios::binary);
            if (!in) return;
            try {
                const auto doc = nlohmann::json::parse(in);  // must outlive the loop
                for (const auto& [id, entry] : doc.at("placements").items())
                    names.emplace(entry.at("name").get<std::string>(), id);
            } catch (const std::exception&) {
            }
        }
        std::string find(const std::string& name) const override {
            const auto it = names.find(name);
            return it == names.end() ? std::string() : it->second;
        }
        bool position(const std::string& id, std::array<double, 3>& out) const override {
            const auto r = world->revision();
            if (!r) return false;
            const auto it = r->placement_index.find(id);
            if (it == r->placement_index.end()) return false;
            const auto& p = r->placements[it->second].position;
            out = {p.x, p.y, p.z};
            return true;
        }
        bool set_window_picture(const std::string& id, const std::string& picture) override {
            const auto r = world->revision();
            if (!r) return false;
            const auto it = r->placement_index.find(id);
            if (it == r->placement_index.end()) return false;
            const auto& asset = r->assets[r->placements[it->second].asset];
            bool any = false;
            for (std::uint32_t slot = 0; slot < asset.materials.size(); ++slot)
                if (r->materials[asset.materials[slot]].window_material())
                    any = world->window_pictures.show(id, slot, picture) || any;
            return any;
        }
    } script_world;
    script_world.world = &world;
    script_world.names_file = opt.world_dir / "source" / "worldbuilder" / "names.json";
    ScriptHost scripts(script_world, [](const std::string& line) { log_message(LogLevel::Info, "script " + line); });
    bool scripts_loaded = false, reload_key = false;
    WorldInfo info = load_world_info(opt.world_dir / "world.json");
    DiagnosticsState ui;
    ui.visible = false;
    studio::Panel studio_panel;
    studio_panel.geography.path = opt.geo_preview;
    studio_panel.persist = opt.studio_script.empty();  // scripts never touch the saved layout
    studio::Automation automation;
    studio::StudioInbox inbox;
    if (opt.studio_inbox) {
        inbox.allow_quit = opt.studio_inbox_allow_quit;
        inbox.start(store.root().parent_path());
    }
    if (!opt.studio_script.empty()) {
        try {
            automation.load(opt.studio_script, opt.studio_results);
        } catch (const std::exception& e) {
            BM_ERROR("studio script: %s", e.what());
            return 2;
        }
    }

    // Revision activation (audit B03): a candidate is validated (index, every payload's digest and
    // semantic type, collision around the player) before it may replace the active world, and it is
    // acknowledged only once the runtime has collision for the player's surroundings.
    ValidationCache validation_cache;
    std::string initial_digest;
    // WorldForge M1b (opt-in): terrain comes from canonical planet tiles, not from a revision store.
    std::unique_ptr<WorldForgeRuntime> wf;
    if (!opt.worldforge_dir.empty()) {
        std::string err;
        wf = WorldForgeRuntime::open(opt.world_dir, renderer.get(), physics, err);
        if (!wf) {
            BM_ERROR("worldforge: cannot open %s: %s", opt.world_dir.string().c_str(), err.c_str());
            return 6;
        }
    }
    if (!wf) {
        try {
            initial_digest = store.active().value_or("");
        } catch (const std::exception& e) {
            BM_ERROR("cannot read active revision pointer: %s", e.what());
            return 6;
        }
        if (initial_digest.empty()) {
            BM_ERROR("cannot activate world: store has no active revision");
            return 6;
        }
    }
    std::shared_ptr<const Revision> active_rev, previous_rev;
    if (wf) {
        auto rev = wf->make_revision(opt.atlas_loading);
        world.external_collision_ready = [w = wf.get()](const DVec3& p, float r) { return w->collision_ready(p, r); };
        game.set_traffic(0, opt.traffic_seed);
        game.set_pedestrians(0, opt.traffic_seed);
        game.activate(rev);
        active_rev = rev;
        initial_digest = rev->digest;
    } else {
        std::atomic<bool> no_cancel{false};
        auto first = store.load(initial_digest);  // spawn position for collision preparation
        DVec3 focus = first->spawns.empty() ? (first->placements.empty() ? DVec3{} : first->placements[0].position) : first->spawns[0].position;
        CandidateResult c = prepare_candidate(store, initial_digest, &focus, 24.f, validation_cache, no_cancel);
        if (!c.ok) {
            store.write_ack(initial_digest, false, "initial activation rejected: " + c.reason);
            BM_ERROR("cannot activate world: %s", c.reason.c_str());
            return 6;
        }
        for (auto& pc : c.collisions) assets.preload_collision(pc.digest, pc.shape, pc.surface, pc.bytes);
        BM_INFO("revision %s validated: %u objects checked in %.2f s", initial_digest.substr(0, 12).c_str(), c.objects_checked, c.seconds);
        game.set_traffic(opt.traffic, opt.traffic_seed);
        game.set_pedestrians(opt.pedestrians, opt.traffic_seed);
        game.activate(c.revision);
        active_rev = c.revision;
    }
    std::string current = initial_digest, rejected, activating = wf ? std::string() : initial_digest;
    double activating_since = 0;
    ui.revision_status = "activating " + current.substr(0, 12);
    std::future<CandidateResult> pending;
    std::string pending_digest;
    std::atomic<bool> pending_cancel{false};
    double next_poll = 0.5, next_status = 0.0;
    auto runtime_telemetry = [&]() {
        const auto& as = assets.stats();
        json t = {{"textures_ready", as.textures_ready}, {"texture_bytes", as.texture_bytes},
                  {"texture_retiring_bytes", as.texture_retiring_bytes}, {"geometry_bytes", as.geometry_bytes},
                  {"meshes_ready", as.meshes_ready}, {"collisions_ready", as.collisions_ready}};
        return t.dump();
    };

    ScriptRunner script;
    Expedition* trip = wf ? wf->expedition() : nullptr;
    // Explicit opt-in: the package path doubles as the switch. No save or asset edits.
    if (trip) {
        game.animator().use_expedition_gaits();
        if (const char* dir=std::getenv("AYSE_PLAYER_MOTION"); dir && *dir) {
            std::string why;
            if (game.animator().load_locomotion(dir,why)) BM_INFO("Expedition: 17-joint locomotion enabled");
            else BM_WARN("Expedition: procedural fallback (%s)",why.c_str());
        }
    }
    if (trip) game.water().landscape=[trip](double x,double z) {
        const auto w=trip->basin(x,z);
        return WaterSample{nullptr,w.surface,w.surface-w.depth,trip->surfaceCurrent(x,z)};
    };
    if (wf) script.extra = [w = wf.get(),trip,&game](const std::string& a, double t, json& results, bool& failed) {
        if (trip && trip->action(game,a,t,results,failed)) return true;
        return w->script_action(a, t, results, failed);
    };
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
    if (opt.studio) input.set_mouse_captured(false);
    game.settings = &g_settings;
    auto persist_settings = [&]() {
        std::string err;
        if (!opt.settings_path.empty() && !save_settings(opt.settings_path, g_settings, err)) BM_WARN("settings not saved: %s", err.c_str());
    };
    BenchmarkRecorder bench;
    bench.start(opt.warmup >= 0 ? opt.warmup : (opt.duration > 20 ? 5.0 : 0.0));
    std::ofstream frames, track;
    const bool filming = !opt.film.empty();
    if (filming) {
        require(trip && renderer && opt.virtual_fps >= 15 && opt.duration > 0 && opt.screenshot.empty(),
                "--film needs a rendered expedition with virtual fps, duration and no screenshot");
        require(fs::create_directory(opt.film), "film directory must be new");
        frames.open(opt.film / "frames.rgba", std::ios::binary);
        track.open(opt.film / "sound.f32", std::ios::binary);
        require(frames && track, "cannot open film output");
        trip->filmAudio = &track;
    }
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
    ui_light.wetness = opt.wetness;
    if (opt.time_of_day >= 0) {
        game.set_time_of_day(opt.time_of_day);
        if (trip) trip->setHour(opt.time_of_day);
    }
    Camera cam;
    std::FILE* camera_trace = nullptr;
    if (!opt.camera_trace.empty()) {
        camera_trace = std::fopen(opt.camera_trace.string().c_str(), "wb");
        if (camera_trace)
            std::fputs("frame,sim_t,frame_dt,alpha,ticks,cam_x,cam_y,cam_z,fwd_x,fwd_y,fwd_z,yaw,pitch,boom,obstructed,state,"
                       "char_x,char_y,char_z,possession\n", camera_trace);
    }
    const double tick = 1.0 / 60.0;
    double acc = 0, wall = 0, sim_t = 0;
    std::uint64_t frame = 0;
    bool running = true, screenshot_done = opt.screenshot.empty();
    bool waiting_for_landing = opt.atlas_loading;
    double nextWalkMark=30.;
    double nextMemoryLine=30.;
    std::optional<DVec3> lastWalkMark;
    if (waiting_for_landing) BM_INFO("atlas: waiting for landing");
    InputState pending_edges;
    std::uint64_t state_hash = 1469598103934665603ull, sim_hash = 1469598103934665603ull;
    Stopwatch clock;
    double last = clock.seconds();

    while (running) {
        Stopwatch cpu;
        double now = clock.seconds();
        // Interactive expedition pacing. Keep benchmarks and scripted virtual time independent.
        if (trip && window && opt.virtual_fps<=0 && !opt.vsync_from_cli && !waiting_for_landing) {
            const auto flags=SDL_GetWindowFlags(window);
            const double hz=(flags&SDL_WINDOW_MINIMIZED)?5.:!(flags&SDL_WINDOW_INPUT_FOCUS)?15.:trip->paused()?24.:60.;
            // With vsync the display paces a game in front. Sleeping to 60 as well made a frame miss a refresh now
            // and then, which shows as judder. The sleep stays for a window behind others, minimised or paused.
            const bool display=renderer && renderer->settings().vsync && hz>=60.;
            if (renderer) {
                // Every Nth refresh, so frames stay evenly spaced at 57 Hz or above: 165 Hz shows 82, 144 shows 72.
                const SDL_DisplayMode* mode=SDL_GetCurrentDisplayMode(SDL_GetDisplayForWindow(window));
                const float refresh=mode && mode->refresh_rate>0?mode->refresh_rate:60.f;
                renderer->settings().sync_interval=display?std::clamp(int(refresh/57.f),1,4):1;
            }
            const double wait=display?0.:1./hz-(now-last);
            if (wait>0) SDL_DelayNS(Uint64(wait*1e9));
            now=clock.seconds();
        }
        Stopwatch work;  // the frame's own work, without the pacing sleep above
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
                // In Studio's edit mode mouse buttons belong to the viewport (select, look, gizmos): they never
                // capture the pointer (Tab still does).
                const bool studio_pick = opt.studio && !studio_panel.play && !input.mouse_captured() &&
                    e.type == SDL_EVENT_MOUSE_BUTTON_DOWN;
                if (trip && script.steps.empty()) trip->event(e,input.mouse_captured());
                if (!studio_pick) input.handle_event(e, io.WantCaptureKeyboard, io.WantCaptureMouse);
            }
        }
        // Apply user settings to the live systems (settings are the single source of truth).
        input.mouse_sensitivity = g_settings.mouse_sensitivity;
        input.stick_look_rate = g_settings.stick_look_rate;
        input.invert_y = g_settings.invert_y;
        if (renderer) {
            renderer->settings().lod_pixel_error = g_settings.lod_pixel_error;
            // V1.2 copied the saved setting every frame, silently undoing --no-vsync after the first frame
            // (benchmarks meant to be uncapped were display-paced; V1.3 defect P02).
            renderer->settings().vsync = opt.vsync_from_cli ? opt.vsync : g_settings.vsync;
            renderer->settings().fov_y_deg = g_settings.fov_deg;
        }
        if (game.settings_changed) {
            game.settings_changed = false;
            persist_settings();
        }
        InputState in = script.steps.empty() ? input.sample(float(frame_dt)) : script.input(sim_t, game, physics, assets, world, opt.world_dir / "saves");
        if (!script.steps.empty() && window) {  // still allow quitting a scripted run
            InputState live = input.sample(float(frame_dt));
            in.quit |= live.quit;
            in.toggle_debug |= live.toggle_debug;
        }
        if (in.quit) running = false;
        if (in.toggle_debug) ui.visible = !ui.visible;
        const bool inspecting = opt.studio && !studio_panel.play;
        if (opt.studio && game.free_camera() != inspecting) {
            game.toggle_free_camera();
            if (inspecting && frame == 0) {  // elevated overview behind the spawn, clear of nearby buildings
                game.camera_rig().set_free_position(game.focus() + DVec3{0, 35, 45});
                game.camera_rig().set_pitch(-0.55f);
            }
        }
        if (opt.studio) in.toggle_free_camera = false;
        if (trip) {
            in.quick_save = in.quick_load = in.toggle_free_camera = in.interact_pressed = false;
            trip->input(in,input.mouse_captured() && !ui.visible && SDL_GetKeyboardFocus()==window, !script.steps.empty());
        }
        if (trip && trip->paused()) {
            game.set_time_of_day(trip->localHour());
            pending_edges={};
            if (trip->returnToAtlas()) running=false;
        }
        if (inspecting) { in.quick_save = false; in.quick_load = false; }
        // Studio's editor: Escape clears the selection instead of grabbing the mouse (it still releases it).
        if (in.toggle_cursor && window && !(inspecting && in.escape && !input.mouse_captured()))
            input.set_mouse_captured(!input.mouse_captured());
        if (in.quick_save) {
            std::string err;
            game.save(opt.save_path, err);
        }
        if (in.quick_load) {
            std::string err;
            game.load(opt.save_path, err);
        }
        if (inspecting) pending_edges = InputState{};
        else {
            pending_edges.jump |= in.jump;
            pending_edges.interact_pressed |= in.interact_pressed;
            pending_edges.reset_vehicle |= in.reset_vehicle;
        }  // edges survive frames without a fixed tick

        // Fixed-tick simulation with bounded catch-up.
        Stopwatch sim_clock;
        double game_ms = 0, trip_ms = 0, physics_ms = 0;  // for the slow-frame line below
        if (trip) {
            trip->fieldMs = 0;
            for (double& part : trip->tickMs) part = 0;
        }
        if (!trip || !trip->paused()) acc += frame_dt;
        int steps = 0;
        while (acc >= tick && steps < 5) {
            InputState tick_in = inspecting ? InputState{} : in;
            tick_in.jump = in.noclip ? in.jump : pending_edges.jump;
            tick_in.interact_pressed = pending_edges.interact_pressed;
            tick_in.reset_vehicle = pending_edges.reset_vehicle;
            pending_edges.jump = pending_edges.interact_pressed = pending_edges.reset_vehicle = false;
            Stopwatch part;
            game.fixed_tick(float(tick), tick_in);
            game_ms += part.ms();
            part.reset();
            if (trip) trip->tick(game);
            trip_ms += part.ms();
            if (world.revision() && (!opt.studio || studio_panel.play)) {
                const bool* keys = SDL_GetKeyboardState(nullptr);
                if (!scripts_loaded || (keys[SDL_SCANCODE_F7] && !reload_key)) {
                    script_world.read_names();
                    const auto running = scripts.load(opt.world_dir / "scripts");
                    if (running || !scripts.errors().empty())
                        log_message(LogLevel::Info, "scripts running: " + std::to_string(running));
                    scripts_loaded = true;
                }
                reload_key = keys[SDL_SCANCODE_F7];
                scripts.update(tick, game.time_of_day_hours());
                if (tick_in.interact_pressed) {
                    const DVec3 at = game.focus();
                    scripts.interact({at.x, at.y, at.z});
                }
            }
            part.reset();
            physics.step(float(tick));
            physics_ms += part.ms();
            acc -= tick;
            sim_t += tick;
            ++steps;
            DVec3 f = game.focus();
            auto mix = [](std::uint64_t& h, double v, double scale) {
                std::int64_t q = std::int64_t(std::llround(v * scale));
                h = (h ^ std::uint64_t(q)) * 1099511628211ull;
            };
            for (double v : {f.x, f.y, f.z}) mix(state_hash, v, 1000.0);  // focus position (mm), kept for continuity
            // Fuller simulation summary: character pose/velocity/state, possession, vehicle pose/velocity, doors.
            const auto& ch = game.character();
            DVec3 cp = ch.position();
            Vec3 cv = ch.velocity();
            for (double v : {cp.x, cp.y, cp.z}) mix(sim_hash, v, 1000.0);
            for (double v : {double(cv.x), double(cv.y), double(cv.z)}) mix(sim_hash, v, 100.0);
            mix(sim_hash, double(ch.grounded()), 1);
            mix(sim_hash, double(int(ch.state())), 1);
            mix(sim_hash, double(int(game.possession())), 1);
            if (auto* v = game.vehicle()) {
                DVec3 vp;
                Quat vq;
                v->transform(vp, vq);
                for (double x : {vp.x, vp.y, vp.z}) mix(sim_hash, x, 1000.0);
                for (double x : {double(vq.x), double(vq.y), double(vq.z), double(vq.w)}) mix(sim_hash, x, 10000.0);
                DVec3 lv = (vp - v->prev_pos) * 60.0;  // implied linear velocity over the tick
                for (double x : {lv.x, lv.y, lv.z}) mix(sim_hash, x, 100.0);
                mix(sim_hash, double(v->forward_speed()), 100.0);
            }
            for (const auto& d : game.interiors().doors()) {
                mix(sim_hash, double(d.open), 1);
                mix(sim_hash, double(d.angle), 10.0);
            }
        }
        if (steps == 5 && acc >= tick) acc = 0;  // drop time rather than spiral
        times.sim_ms = sim_clock.ms();
        float alpha = float(acc / tick);

        // Revision watching: validate candidates in the background; the newest candidate wins and an
        // older preparation is cancelled. Swap only at this frame boundary.
        if (!wf && wall >= next_poll) {  // WorldForge has no revision store to watch
            next_poll = wall + 0.5;
            try {
                auto latest = store.active();
                if (latest && *latest != current && *latest != rejected && *latest != pending_digest) {
                    if (pending.valid()) pending_cancel = true;  // superseded: let it finish cancelled
                    else {
                        pending_cancel = false;
                        pending_digest = *latest;
                        DVec3 focus = game.focus();
                        pending = std::async(std::launch::async, [&store, &validation_cache, &pending_cancel, d = *latest, focus] {
                            return prepare_candidate(store, d, &focus, 24.f, validation_cache, pending_cancel);
                        });
                    }
                }
            } catch (const std::exception& e) {
                BM_WARN("revision poll: %s", e.what());
            }
        }
        if (pending.valid() && pending.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
            CandidateResult c = pending.get();
            std::string latest;
            try {
                latest = store.active().value_or("");
            } catch (...) {
            }
            if (c.cancelled || (c.ok && latest != c.digest)) {
                BM_INFO("candidate %s superseded before activation", c.digest.substr(0, 12).c_str());
            } else if (!c.ok) {
                rejected = c.digest;
                store.write_ack(c.digest, false, c.reason, runtime_telemetry());
                ui.revision_status = "rejected " + c.digest.substr(0, 12) + ": " + c.reason;
                game.log_event("revision " + c.digest.substr(0, 12) + " rejected: " + c.reason);
                BM_WARN("revision %s rejected: %s", c.digest.substr(0, 12).c_str(), c.reason.c_str());
            } else if (activating.empty()) {
                for (auto& pc : c.collisions) assets.preload_collision(pc.digest, pc.shape, pc.surface, pc.bytes);
                previous_rev = active_rev;
                game.activate(c.revision);
                active_rev = c.revision;
                current = activating = c.digest;
                activating_since = wall;
                ui.revision_status = "activating " + current.substr(0, 12);
            }
            pending_digest.clear();
        }
        if (!activating.empty()) {
            // Acknowledge only once the runtime has collision around the player (and the player exists).
            bool ready = game.spawned() && world.collision_ready(game.focus(), 6.f);
            if (ready) {
                store.write_ack(activating, true, "activated at frame " + std::to_string(frame), runtime_telemetry());
                ui.revision_status = "active " + activating.substr(0, 12);
                game.log_event("revision " + activating.substr(0, 12) + " acknowledged active");
                activating.clear();
                previous_rev.reset();
            } else if (wall - activating_since > 20.0) {
                std::string why = "collision around the player did not become ready within 20 s";
                store.write_ack(activating, false, why, runtime_telemetry());
                game.log_event("revision " + activating.substr(0, 12) + " rejected after swap: " + why);
                rejected = activating;
                if (previous_rev) {  // restore the last working world
                    game.activate(previous_rev);
                    active_rev = previous_rev;
                    current = previous_rev->digest;
                    activating = current;  // re-acknowledge once its collision is back
                    activating_since = wall;
                } else {
                    activating.clear();
                }
                ui.revision_status = "rejected " + rejected.substr(0, 12) + ": " + why;
            }
        }

        // Live runtime status for tools and tests (once per second, atomic write next to the store).
        // WorldForge mode has no revision store for tools to watch and keeps its own report; the status file's
        // flushed write (FlushFileBuffers on this thread) stalls a frame for 50-85 ms each second, so it is skipped.
        if (!wf && wall >= next_status) {
            next_status = wall + 1.0;
            try {
                json st = json::parse(runtime_telemetry());
                st["active_revision"] = current;
                st["activating"] = activating;
                st["rejected"] = rejected;
                st["spawned"] = game.spawned();
                DVec3 f = game.focus();
                st["focus"] = {f.x, f.y, f.z};
                st["collision_hold"] = game.collision_hold();
                st["sim_time"] = sim_t;
                std::string text = st.dump(2);
                write_file_atomic(store.root() / "runtime_status.json", ByteSpan(reinterpret_cast<const std::uint8_t*>(text.data()), text.size()));
            } catch (const std::exception& e) {
                BM_WARN("runtime status: %s", e.what());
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
        // Candidate acknowledgement requires collision around the player. Keep that horizon until activation.
        if (inspecting && frame>0 && activating.empty()) { stream_focus = cam.position; stream_velocity = {}; }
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
        if (inspecting) {  // Studio moves the inspection camera itself (WASD/QE, speed); mouse-look stays the rig's
            in.move_x = in.move_y = 0;
            in.jump = in.sprint = false;
        }
        game.frame(float(frame_dt), alpha, in, cam);
        if (trip) trip->camera(cam,game,alpha);
        if (wf && wf->far_view()>0) cam.far_m=std::max(cam.far_m,wf->far_view()*1.5f);  // to the corners of the last page
        if (filming) cam.fov_y = opt.film_fov * kPi / 180.f;
        if (camera_trace) {
            const auto& rig = game.camera_rig();
            const auto& ch = game.character();
            DVec3 cp = lerp(ch.previous_position(), ch.position(), double(alpha));
            std::fprintf(camera_trace, "%llu,%.6f,%.6f,%.4f,%d,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.5f,%.5f,%.4f,%d,%s,%.6f,%.6f,%.6f,%d\n",
                         (unsigned long long)frame, sim_t, frame_dt, alpha, steps, cam.position.x, cam.position.y, cam.position.z,
                         cam.forward.x, cam.forward.y, cam.forward.z, rig.yaw(), rig.pitch(), rig.current_distance(),
                         int(rig.obstructed()), move_state_name(ch.state()), cp.x, cp.y, cp.z, int(game.possession()));
        }
        if (opt.fixed_camera) {
            float yaw = float(opt.cam_yaw) * kPi / 180.f, pitch = float(opt.cam_pitch) * kPi / 180.f;
            cam.position = {opt.cam_x, opt.cam_y, opt.cam_z};
            cam.forward = {-std::sin(yaw) * std::cos(pitch), std::sin(pitch), -std::cos(yaw) * std::cos(pitch)};
        }
        if (wf) {
            std::optional<DVec3> feet;
            if (game.spawned() && !game.travelling() && game.possession() == Possession::OnFoot) feet = game.character().position();
            wf->update(stream_focus, cam, frame_dt, input.mouse_captured() || !script.steps.empty(),
                       ImGui::GetCurrentContext() && ImGui::GetIO().WantCaptureMouse, feet);
            // Preserve travel progress separately from the field journal. Calling
            // Field::save during movement would release carried and hauled timber.
            if (opt.atlas_loading && feet && trip && game.character().grounded() && trip->canMarkWalk()) {
                if (!lastWalkMark) lastWalkMark=*feet;
                if (sim_t>=nextWalkMark && std::hypot(feet->x-lastWalkMark->x,feet->z-lastWalkMark->z)>=25.) {
                    nextWalkMark=sim_t+5.;
                    if (wf->remember(*feet,game.character().yaw())) {
                        lastWalkMark=*feet;
                        nextWalkMark=sim_t+30.;
                        BM_INFO("survey: marked walk at %.2f %.2f",feet->x,feet->z);
                    }
                }
            }
            // Every 30 s, so a session the guard stops for memory shows whether the game grew (Aaron, 16 December).
            if (sim_t>=nextMemoryLine) {
                nextMemoryLine=sim_t+30.;
                double mine=0,spare=0;
                memory_mib(mine,spare);
                if (feet) BM_INFO("memory: game %.0f MiB, machine free %.0f MiB, at %.1f %.1f",mine,spare,feet->x,feet->z);
                else BM_INFO("memory: game %.0f MiB, machine free %.0f MiB",mine,spare);
            }
            if (const auto y = wf->take_player_lift()) {  // an edit raised the ground under the player
                const DVec3 p = game.character().position();
                game.character().teleport({p.x, *y, p.z});
            }
        }
        if (renderer) {
            Lighting L = game.lighting();
            game.fill_lights(L, cam.position);
            L.far_terrain = world.has_base_terrain();
            L.volumetric_clouds = L.far_terrain && opt.clouds;
            L.ambient_occlusion = opt.ao < 0 ? L.far_terrain : opt.ao == 1;
            if (L.far_terrain) {
                const float daylight = 1.f - L.lights_on;
                L.sky_zenith = lerp(Vec3{0.01f, 0.015f, 0.04f}, Vec3{0.08f, 0.24f, 0.60f}, daylight);
                L.sky_horizon = lerp(Vec3{0.03f, 0.04f, 0.08f}, Vec3{0.46f, 0.63f, 0.83f}, daylight);
            }
            L.debug_view = ui_light.debug_view;
            L.fog_density = ui_light.fog_density;
            L.exposure *= ui_light.exposure;
            L.wetness = ui_light.wetness;
            if (wf && wf->nature_active()) {
                float day = 1.f - L.lights_on;
                L.volumetric_clouds = opt.clouds;
                L.ambient_occlusion = opt.ao != 0;
                L.sky_zenith = lerp(L.sky_zenith, Vec3{.048f,.18f,.49f}, day);
                L.sky_horizon = lerp(L.sky_horizon, Vec3{.59f,.72f,.86f}, day);
                L.ground = lerp(L.ground, Vec3{.12f,.135f,.08f}, day);
                L.sun_color = lerp(L.sun_color, Vec3{1.f,.88f,.67f}, day);
                L.sun_intensity *= 1.f + day*.38f;
                L.ambient *= 1.f - day*.06f;
                L.exposure *= 1.f - day*.08f;
            }
            if (opt.studio) {
                if (const auto* r = world.revision()) {
                    studio_panel.refresh(*r, world);
                    world.highlight = inspecting ? studio::resolve_placement(*r, studio_panel.selected) : studio::none;
                }
                // A script owns the viewport, except while it injects input on purpose (click, drag_gizmo, ...).
                inbox.update(wall, automation, current);  // starts a waiting MCP request when idle (opt-in)
                studio_panel.scripted = automation.active() && !automation.live_input();
                if (automation.active()) {
                    const auto& io = ImGui::GetIO();
                    if (automation.update(wall, activating.empty(), studio_panel, world, game, cam, ui_light, ui, store, assets,
                                          current, io.DisplaySize.x, io.DisplaySize.y))
                        running = false;
                }
            }
            if (trip) trip->atmosphere(L);
            if (trip) L.far_terrain=wf->far_view()>0;  // the haze opens once there is land behind it
            renderer->begin_frame(cam, L, sim_t);
            if (inspecting && world.revision())
                studio_panel.geography.render(*renderer,cam,*world.revision(),store.root().parent_path());
            world.render(*renderer, cam);
            if (wf) wf->render(*renderer, cam);
            game.render(*renderer, cam, alpha, trip && game.animator().parts().size()==18 && game.animator().joint_count()==17);
            if (trip) trip->draw(*renderer,cam,game,alpha);
            if (ui.physics_debug)
                physics.debug_draw(inspecting ? cam.position : game.focus(), 60.f,  // Studio: around the inspection camera
                                   [&](const DVec3& a, const DVec3& b, std::uint32_t c) {
                    renderer->line(Vec3(a - cam.position), Vec3(b - cam.position), c);
                });
            if (ui.portal_debug) game.interiors().debug_draw(*renderer, cam);
            ImGui_ImplSDL3_NewFrame();
            if (opt.studio) automation.inject(ImGui::GetIO());  // after the backend, so injected input wins
            ImGui::NewFrame();
            // Studio's status bar replaces the HUD line (the F1 diagnostics window still opens).
            const bool landscape = wf && wf->nature_active();
            if ((!opt.studio && !landscape) || ui.visible)
                draw_diagnostics(ui, game, world, assets, physics, *renderer, ui_light, times, info, cam);
            if (trip && !ui.visible && !filming) trip->hud();
            if (wf && !trip && (!landscape || ui.visible || wf->brush_active())) wf->draw_ui();
            studio_panel.gpu_ms = renderer->stats().gpu_frame_ms;
            if (opt.studio) studio_panel.draw(world, game, ui, ui_light, cam, times, input.mouse_captured(), store.root());
            ImGui::Render();
            const bool record = filming && wall + 1e-6 >= opt.screenshot_at;
            if (record || (!screenshot_done && sim_t >= opt.screenshot_at)) renderer->request_capture();
            const bool studio_shot = !automation.pending_shot.empty();
            if (studio_shot) renderer->request_capture();
            renderer->end_frame();
            // Leave the atlas visible through device creation, asset upload,
            // collision streaming, spawn and the first playable frame.
            if (waiting_for_landing) {
                if (game.spawned() && world.collision_ready(game.focus(), 6.f)) {
                    if (SDL_ShowWindow(window)) {
                        SDL_RaiseWindow(window);
                        BM_INFO("atlas: landing ready");
                        waiting_for_landing = false;
                    } else {
                        BM_ERROR("Cannot show the landing: %s", SDL_GetError());
                        running = false;
                    }
                } else if (now > 90.) {
                    BM_ERROR("Timed out waiting for the landing collision");
                    running = false;
                }
            }
            if (record) {
                std::vector<std::uint8_t> px;
                int w = 0, h = 0;
                require(renderer->take_capture(px, w, h) && w == opt.width && h == opt.height, "lost film frame");
                frames.write(reinterpret_cast<const char*>(px.data()), px.size());
                require(frames.good() && track.good(), "film write failed");
            } else if (!screenshot_done || studio_shot) {
                std::vector<std::uint8_t> px;
                int w = 0, h = 0;
                if (renderer->take_capture(px, w, h)) {
                    for (size_t i = 3; i < px.size(); i += 4) px[i] = 255;
                    const fs::path out = studio_shot ? automation.pending_shot : opt.screenshot;
                    fs::create_directories(fs::absolute(out).parent_path());
                    stbi_write_png(out.string().c_str(), w, h, 4, px.data(), w * 4);
                    BM_INFO("screenshot %s (%dx%d)", out.string().c_str(), w, h);
                    if (studio_shot) automation.pending_shot.clear();
                    else screenshot_done = true;
                }
            }
        }
        times.cpu_ms = cpu.ms();
        // Where a slow frame went, so hitches can be found from a player's own log.
        static double last_slow = -10;  // at most one line a second, so a slow machine is not also flooded with log writes
        if (const double busy = work.ms(); busy > 40 && wall > 5 && wall - last_slow > 1 && (last_slow = wall) > 0)
            BM_INFO("slow frame %.0f ms: game %.0f, expedition %.0f (field rules %.0f; %s), physics %.0f, other %.0f, %d ticks",
                    busy, game_ms, trip_ms, trip ? trip->fieldMs : 0., trip ? trip->slowestParts().c_str() : "-", physics_ms,
                    busy - times.sim_ms, steps);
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
            if (gs.vram_valid) {  // never record unsupported measurements as zero usage
                s.vram_local = gs.vram_local_usage;
                s.vram_shared = gs.vram_shared_usage;
                s.vram_budget = gs.vram_local_budget;
            }
            s.draws = gs.draw_calls;
            for (int k = 0; k < 3; ++k) s.gpu_pass_ms[k] = gs.gpu_pass_ms[k];
            s.triangles = gs.triangles;
            s.material_changes = gs.material_changes;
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
        if (opt.headless && opt.virtual_fps <= 0) SDL_Delay(2);  // real-time headless: do not spin a core
        if (opt.duration > 0 && sim_t >= opt.duration && screenshot_done) running = false;
        if (opt.headless && opt.duration <= 0 && script.steps.empty()) running = false;
    }

    const bool visitSaved=!trip || trip->finishVisit();
    if (visitSaved && opt.atlas_loading && trip && game.spawned() && game.character().grounded() && trip->onLand())
        wf->remember(game.character().position(),game.character().yaw());
    if (!visitSaved) BM_ERROR("Camp writer failed to finish this visit");
    if (camera_trace) std::fclose(camera_trace);
    if (!opt.report.empty()) {
        const auto* r = world.revision();
        json meta = {{"engine", "Asye 1.0"},
                     {"benchmark", opt.benchmark},
                     {"backend", opt.headless ? "headless" : backend_name(opt.backend)},
                     {"adapter", renderer ? renderer->stats().adapter : "none"},
                     {"driver", renderer ? renderer->stats().driver : "none"},
                     {"gpu_telemetry", renderer ? json{{"api", renderer->stats().api}, {"adapter", renderer->stats().adapter},
                                                       {"driver_version", renderer->stats().driver_version},
                                                       {"capabilities", renderer->stats().capabilities},
                                                       {"device_memory_valid", renderer->stats().vram_valid},
                                                       {"device_memory_source", renderer->stats().vram_source}}
                                              : json{{"api", "headless"}, {"device_memory_valid", false},
                                                     {"device_memory_source", "no renderer (headless)"}}},
                     {"world", opt.world_dir.filename().string()},
                     {"asset_revision", r ? r->digest : ""},
                     {"placements", r ? r->placements.size() : 0},
                     {"resolution", {renderer ? renderer->width() : 0, renderer ? renderer->height() : 0}},
                     {"virtual_fps", opt.virtual_fps},
                     {"vsync", renderer ? renderer->stats().vsync : false},  // V1.3: FPS is display-paced when true
                     {"sim_seconds", sim_t},
                     {"state_hash", format("%016llx", (unsigned long long)state_hash)},  // = focus_position_hash (legacy key)
                     {"focus_position_hash", format("%016llx", (unsigned long long)state_hash)},
                     {"simulation_state_hash", format("%016llx", (unsigned long long)sim_hash)},
                     {"script_results", script.results},
                     {"script_failed", script.failed},
                     {"collision_waits", world.telemetry().collision_not_ready_events},
                     {"terrain", {{"regions", world.telemetry().terrain_regions},
                                  {"resident", world.telemetry().terrain_resident},
                                  {"collision", world.telemetry().terrain_collision},
                                  {"view_m", world.config().terrain_radius}}},
                     {"streaming", {{"render_cells", world.telemetry().render_cells}, {"visible", world.telemetry().visible_instances},
                                {"culled", world.telemetry().culled}, {"pending_meshes", world.telemetry().pending_meshes},
                                {"active_placements", world.telemetry().active_placements}, {"static_bodies", world.telemetry().static_bodies}}},
                     {"render", {{"draws", renderer ? renderer->stats().draw_calls : 0}, {"instances", renderer ? renderer->stats().instances : 0},
                                 {"material_changes", renderer ? renderer->stats().material_changes : 0},
                                 {"pipeline_changes", renderer ? renderer->stats().pipeline_changes : 0},
                                 {"mesh_binds", renderer ? renderer->stats().mesh_binds : 0},
                                 {"shadow_draws", renderer ? renderer->stats().shadow_draws : 0},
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
        if (wf) meta["worldforge"] = wf->report();
        meta["final"] = {{"position", {f.x, f.y, f.z}},
                         {"state", move_state_name(game.character().state())},
                         {"possession", game.possession() == Possession::Driving ? "driving" : "on_foot"}};
        if (auto* v = game.vehicle()) {
            DVec3 vp;
            Quat vq;
            v->transform(vp, vq);
            meta["final"]["vehicle"] = {{"position", {vp.x, vp.y, vp.z}}, {"uprightness", v->uprightness()},
                                        {"forward_speed", v->forward_speed()}, {"flooded", v->engine_flooded()},
                                        {"water_depth", game.vehicle_water_depth()}};
            auto [refd, loaded] = game.vehicle_visual_status();
            meta["final"]["vehicle"]["visual_parts"] = refd;
            meta["final"]["vehicle"]["visual_parts_loaded"] = loaded;
            meta["final"]["vehicle"]["name"] = v->def().name;
            meta["final"]["vehicle"]["wheel_radius"] = v->def().wheel_radius;
        }
        if (opt.pedestrians > 0) {
            auto ps = game.pedestrian_stats();
            meta["final"]["pedestrians"] = {{"walkers", ps.walkers}, {"moving", ps.moving}, {"lines", ps.lines},
                                            {"max_ground_gap", ps.max_ground_gap}};
        }
        if (opt.traffic > 0) {
            auto st = game.traffic_stats();
            meta["final"]["traffic"] = {{"cars", st.cars}, {"moving", st.moving}, {"max_lane_error", st.max_lane_error},
                                        {"overturned", st.overturned}, {"lanes", game.traffic_lanes()},
                                        {"distance_m", st.distance}};
            json cars = json::array();
            for (const auto& c : st.detail)
                cars.push_back({{"position", {c.position.x, c.position.y, c.position.z}}, {"lane", c.lane}, {"next", c.next},
                                {"s", c.s}, {"lane_length", c.lane_length}, {"lane_error", c.lane_error}, {"speed", c.speed},
                                {"gap", c.gap < 1e8 ? json(c.gap) : json(nullptr)}, {"blocker", c.blocker},
                                {"vmax", c.vmax}, {"stuck_s", c.stuck}, {"blocked_s", c.blocked}});
            meta["final"]["traffic"]["detail"] = cars;
        }
        bench.write(opt.report, meta.dump());
        BM_INFO("report written: %s.json", opt.report.string().c_str());
    }
    if (window && !opt.headless) {  // remember the window size actually used
        int w = 0, h = 0;
        SDL_GetWindowSize(window, &w, &h);
        if (w > 0 && h > 0 && !opt.fullscreen) { g_settings.width = w; g_settings.height = h; }
    }
    persist_settings();
    if (automation.active()) automation.write();  // window closed before the script finished
    int code = script.failed || (automation.failed && !automation.inbox) ||
               (!opt.studio_script.empty() && !automation.inbox && !automation.finished) ? 10 : 0;
    // Only the expedition launcher consumes this status, after normal teardown.
    if (!visitSaved || waiting_for_landing) code=6;
    if (!code && trip && trip->returnToAtlas()) code=42;
    // Teardown order: gameplay bodies, streamed bodies and GPU objects, then the device.
    if (wf) {  // flush terrain edits to disk, then release tile bodies and GPU meshes
        world.external_collision_ready = nullptr;
        script.extra = nullptr;
        wf->shutdown();
        wf.reset();
    }
    studio_panel.geography.clear();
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

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <psapi.h>
static void memory_mib(double& game, double& machine_free) {
    PROCESS_MEMORY_COUNTERS_EX c{};
    c.cb = sizeof(c);
    game = K32GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&c), sizeof(c))
               ? double(c.PrivateUsage) / 1048576. : 0.;
    MEMORYSTATUSEX m{};
    m.dwLength = sizeof(m);
    machine_free = GlobalMemoryStatusEx(&m) ? double(m.ullAvailPhys) / 1048576. : 0.;
}
#else
static void memory_mib(double& game, double& machine_free) { game = machine_free = 0; }
#endif
