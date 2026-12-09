// V1.5 Studio command script: repeatable, evidence-producing Studio sessions.
//   BobbinMill --studio --world DIR --studio-script STEPS.json --studio-results OUT.json
// Steps run sequentially, each `delay` seconds (default 0.5) after the previous one completed; the first
// step waits for the initial revision acknowledgement. Every action calls the same Panel functions as the
// UI, so scripted runs exercise the human workflow rather than a parallel implementation. Read-only except
// for the documented Studio outputs: screenshots, the results file and store/studio_selection.json.
#pragma once
#include "studio/Panel.hpp"
#include <nlohmann/json.hpp>
#include <cmath>
#include <fstream>

namespace bm::studio {
struct Automation {
    using json = nlohmann::json;
    json steps = json::array();
    json results = json::array();
    std::size_t next = 0;
    double ready_at = -1;      // wall time the current step may run
    double wait_started = -1;  // for blocking steps
    bool failed = false, finished = false;
    bool continue_on_failure = false;  // default: a failed step ends the run (no window left open)
    fs::path results_path, base_dir;
    fs::path pending_shot;     // set by "screenshot"; main captures it at the end of this frame

    bool active() const { return !steps.empty() && !finished; }
    void load(const fs::path& script, const fs::path& out) {
        auto j = json::parse(read_text(script, 1 << 20));
        steps = j.at("steps");
        require(steps.is_array() && !steps.empty(), "studio script needs a non-empty steps array");
        continue_on_failure = j.value("continue_on_failure", false);
        results_path = out;
        base_dir = fs::absolute(out).parent_path();
    }
    void record(const json& step, bool ok, json detail, double wall) {
        results.push_back({{"t", wall}, {"do", step.value("do", "")}, {"pass", ok}, {"detail", std::move(detail)}});
        if (!ok) failed = true;
        BM_INFO("studio step %s: %s", step.value("do", "").c_str(), ok ? "PASS" : "FAIL");
    }
    void write() const {
        json doc = {{"failed", failed}, {"completed", finished}, {"steps", results}};
        std::ofstream f(results_path, std::ios::binary);
        f << doc.dump(2);
    }
    fs::path resolve(const std::string& p) const {
        fs::path q(p);
        return q.is_absolute() ? q : base_dir / q;
    }
    // Returns true when the script asks the application to quit.
    bool update(double wall, bool acknowledged, Panel& panel, World& world, Game& game, Camera& cam, Lighting& lighting,
                DiagnosticsState& diagnostics, const RevisionStore& store, const AssetManager& assets,
                const std::string& current_revision, float display_w, float display_h) {
        if (!active() || !acknowledged) return false;
        if (next >= steps.size()) { finished = true; write(); return true; }
        const json& s = steps[next];
        if (ready_at < 0) ready_at = wall + s.value("delay", 0.5);
        if (wall < ready_at) return false;
        const auto* r = world.revision();
        const std::string what = s.value("do", "");
        bool done = true;
        try {
            if (!r) throw std::runtime_error("no active revision");
            if (what == "select") {
                const auto id = s.at("placement").get<std::string>();
                bool ok = panel.select_placement(*r, id, "studio script");
                record(s, ok, {{"placement", id}}, wall);
            } else if (what == "select_first_instance") {  // first placement using an asset (by asset UUID)
                const auto id = s.at("asset").get<std::string>();
                auto ai = r->asset_index.find(id);
                std::uint32_t found = none;
                if (ai != r->asset_index.end())
                    for (std::uint32_t i = 0; i < r->placements.size(); ++i)
                        if (r->placements[i].asset == ai->second) { found = i; break; }
                if (found != none) panel.pick(*r, found, "studio script");
                record(s, found != none, {{"asset", id}, {"placement", panel.selected}}, wall);
            } else if (what == "pick_screen") {  // normalised viewport coordinates, same ray as a mouse click
                float x = s.value("x", 0.5f) * display_w, y = s.value("y", 0.5f) * display_h;
                auto p = panel.pick_screen(world, *r, cam, x, y, display_w, display_h, "studio script viewport pick");
                json d = {{"x", x}, {"y", y}, {"placement", panel.selected}};
                if (s.contains("expect")) d["expected"] = s["expect"];
                record(s, p != none && (!s.contains("expect") || s["expect"].get<std::string>() == panel.selected), d, wall);
            } else if (what == "camera") {
                const auto& pos = s.at("pos");
                game.camera_rig().set_free_position({pos[0].get<double>(), pos[1].get<double>(), pos[2].get<double>()});
                game.camera_rig().set_yaw(s.value("yaw", 0.f) * kPi / 180.f);
                game.camera_rig().set_pitch(s.value("pitch", 0.f) * kPi / 180.f);
                record(s, true, {{"pos", pos}}, wall);
            } else if (what == "frame") {
                // {"yaw": deg, "pitch": deg, "margin": 1.2, "screen_x": 0.35} all optional
                std::optional<float> yaw, pitch;
                if (s.contains("yaw")) yaw = s["yaw"].get<float>() * kPi / 180.f;
                if (s.contains("pitch")) pitch = s["pitch"].get<float>() * kPi / 180.f;
                bool ok = panel.frame_selection(*r, game, cam, display_w / std::max(1.f, display_h), yaw, pitch,
                                                s.value("margin", 1.2f), s.value("screen_x", 0.f));
                record(s, ok, {{"placement", panel.selected}}, wall);
            } else if (what == "map_cell") {
                const auto& c = s.at("cell");
                panel.navigate_cell(*r, game, cam, c[0].get<int>(), c[1].get<int>(), "studio script");
                record(s, true, {{"cell", c}}, wall);
            } else if (what == "inspect") {
                json d = panel.inspect_json(*r, &store);
                bool ok = d.contains("placement") || d.contains("asset");
                if (s.contains("out")) {
                    std::ofstream f(resolve(s["out"].get<std::string>()), std::ios::binary);
                    f << d.dump(2);
                }
                record(s, ok, d, wall);
            } else if (what == "send_to_blender") {
                auto msg = panel.send_selection(*r, store.root());
                record(s, true, {{"status", msg}, {"placement", panel.selected}}, wall);
            } else if (what == "view") {  // independent visualisation toggles
                if (s.contains("debug_view")) lighting.debug_view = s["debug_view"].get<int>();
                if (s.contains("bounds")) panel.bounds = s["bounds"].get<bool>();
                if (s.contains("grid")) panel.grid = s["grid"].get<bool>();
                if (s.contains("collision")) diagnostics.physics_debug = s["collision"].get<bool>();
                if (s.contains("map")) panel.show_map = s["map"].get<bool>();
                if (s.contains("diagnostics")) diagnostics.visible = s["diagnostics"].get<bool>();
                record(s, true, s, wall);
            } else if (what == "play") {
                panel.play = s.value("value", true);
                record(s, true, {{"play", panel.play}}, wall);
            } else if (what == "screenshot") {
                pending_shot = resolve(s.at("path").get<std::string>());
                record(s, true, {{"path", pending_shot.string()}}, wall);
            } else if (what == "wait_streaming") {  // blocks until queued meshes/bodies settle or timeout
                if (wait_started < 0) wait_started = wall;
                const auto& t = world.telemetry();
                bool idle = assets.stats().queue_depth == 0 && t.pending_meshes == 0 && t.pending_bodies == 0;
                double limit = s.value("timeout", 30.0);
                if (idle || wall - wait_started > limit) {
                    record(s, idle, {{"waited_s", wall - wait_started}, {"pending_meshes", t.pending_meshes},
                                     {"queue_depth", assets.stats().queue_depth}}, wall);
                } else done = false;
            } else if (what == "wait_revision") {  // hot reload: {"not": old} or {"is": digest} acknowledged active
                if (wait_started < 0) wait_started = wall;
                const auto from = s.value("not", std::string());
                const auto target = s.value("is", std::string());
                bool changed = acknowledged && !current_revision.empty() &&
                               (target.empty() ? current_revision != from : current_revision == target);
                double limit = s.value("timeout", 120.0);
                if (changed || wall - wait_started > limit)
                    record(s, changed, {{"revision", current_revision}, {"waited_s", wall - wait_started}}, wall);
                else done = false;
            } else if (what == "status") {
                const auto& t = world.telemetry();
                const auto& a = assets.stats();
                record(s, true, {{"revision", r->digest}, {"camera", {cam.position.x, cam.position.y, cam.position.z}},
                                 {"render_cells", t.render_cells}, {"visible", t.visible_instances}, {"culled", t.culled},
                                 {"pending_meshes", t.pending_meshes}, {"static_bodies", t.static_bodies},
                                 {"focus_cell", {t.focus_cell_x, t.focus_cell_z}}, {"meshes_ready", a.meshes_ready},
                                 {"geometry_bytes", a.geometry_bytes}, {"texture_bytes", a.texture_bytes},
                                 {"play", panel.play}, {"free_camera", game.free_camera()}}, wall);
            } else if (what == "quit") {
                record(s, true, {}, wall);
                finished = true;
                write();
                return true;
            } else {
                record(s, false, {{"error", "unknown step"}}, wall);
            }
        } catch (const std::exception& e) {
            record(s, false, {{"error", e.what()}}, wall);
        }
        if (done) {
            ++next;
            ready_at = -1;
            wait_started = -1;
            write();  // keep partial evidence if the process is stopped
        }
        if (failed && !continue_on_failure) {
            BM_INFO("studio script stopped at a failed step (set continue_on_failure to run on)");
            write();
            return true;
        }
        return false;
    }
};
}  // namespace bm::studio
