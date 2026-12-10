// V1.5 Studio command script: repeatable, evidence-producing Studio sessions.
//   BobbinMill --studio --world DIR --studio-script STEPS.json --studio-results OUT.json
// Steps run sequentially, each `delay` seconds (default 0.5) after the previous one completed; the first
// step waits for the initial revision acknowledgement. Every action calls the same Panel functions as the
// UI, so scripted runs exercise the human workflow rather than a parallel implementation. Read-only except
// for the documented Studio outputs: screenshots, the results file, store/studio_selection.json and
// store/studio_edits.json (staged transform edits are previews until WorldBuilder publishes them).
#pragma once
#include "studio/Panel.hpp"
#include <nlohmann/json.hpp>
#include <cmath>
#include <deque>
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
    bool inbox = false;        // V1.5 MCP inbox request: completion or failure ends the request, never the app
    fs::path results_path, base_dir;
    fs::path pending_shot;     // set by "screenshot"; main captures it at the end of this frame
    // Injected input (click, drag_gizmo, drag_look, keys, wheel): events go into Dear ImGui's input queue after
    // the platform backend, one per frame, so the viewport handles them exactly like a person's mouse and keys.
    struct Injected {
        enum Kind { Pos, Button, Wheel, Key, Wait } kind = Wait;
        ImVec2 pos{};
        int button = 0;
        bool down = false;
        float wheel = 0;
        ImGuiKey key = ImGuiKey_None;
    };
    std::deque<Injected> input_queue;
    ImVec2 held_pos{};
    bool holding = false;     // an input step is running: keep the injected pointer position every frame
    int settle = 0;
    // State captured when an input step starts (for its checks).
    std::optional<Xform> step_xform, step_sim;
    std::size_t step_undo = 0;
    float step_yaw = 0, step_pitch = 0;
    DVec3 step_cam;
    json step_expect;

    bool live_input() const { return holding; }
    void inject(ImGuiIO& io) {
        if (!holding) return;
        io.AddMousePosEvent(held_pos.x, held_pos.y);  // last: wins over the OS cursor's position this frame
        if (input_queue.empty()) return;
        const auto e = input_queue.front();
        input_queue.pop_front();
        if (e.kind == Injected::Pos) { held_pos = e.pos; io.AddMousePosEvent(e.pos.x, e.pos.y); }
        else if (e.kind == Injected::Button) io.AddMouseButtonEvent(e.button, e.down);
        else if (e.kind == Injected::Wheel) io.AddMouseWheelEvent(0.f, e.wheel);
        else if (e.kind == Injected::Key) io.AddKeyEvent(e.key, e.down);
    }
    void queue_pos(ImVec2 p, int frames = 1) { for (int i = 0; i < frames; ++i) input_queue.push_back({Injected::Pos, p}); }
    void queue_button(int b, bool down) { Injected e; e.kind = Injected::Button; e.button = b; e.down = down; input_queue.push_back(e); }
    void queue_wait(int frames) { for (int i = 0; i < frames; ++i) input_queue.push_back({}); }
    static ImGuiKey key_named(const std::string& k) {
        static const std::pair<const char*, ImGuiKey> keys[] = {
            {"W", ImGuiKey_W}, {"A", ImGuiKey_A}, {"S", ImGuiKey_S}, {"D", ImGuiKey_D}, {"Q", ImGuiKey_Q}, {"E", ImGuiKey_E},
            {"F", ImGuiKey_F}, {"L", ImGuiKey_L}, {"Z", ImGuiKey_Z}, {"Y", ImGuiKey_Y}, {"1", ImGuiKey_1}, {"2", ImGuiKey_2},
            {"3", ImGuiKey_3}, {"4", ImGuiKey_4}, {"Ctrl", ImGuiMod_Ctrl}, {"Shift", ImGuiMod_Shift}, {"G", ImGuiKey_G},
            {"Escape", ImGuiKey_Escape}, {"Delete", ImGuiKey_Delete}};
        for (const auto& [name, key] : keys) if (k == name) return key;
        throw std::runtime_error("unknown key " + k);
    }
    static ImVec2 at_normalised(const json& a, float w, float h) { return {a[0].get<float>() * w, a[1].get<float>() * h}; }
    // Selection checks shared by steps: "expect_selection": n, "expect_includes": [ids], "expect_excludes": [ids].
    static bool selection_matches(const json& s, const Panel& panel) {
        const auto has = [&](const std::string& id) {
            return std::find(panel.selection.begin(), panel.selection.end(), id) != panel.selection.end();
        };
        bool ok = !s.contains("expect_selection") || s["expect_selection"].get<std::size_t>() == panel.selection.size();
        if (s.contains("expect_includes")) for (const auto& id : s["expect_includes"]) ok = ok && has(id.get<std::string>());
        if (s.contains("expect_excludes")) for (const auto& id : s["expect_excludes"]) ok = ok && !has(id.get<std::string>());
        return ok;
    }
    // A screen point inside the viewport where picking finds the selection at its current (staged) transform.
    static std::optional<ImVec2> selection_point(Panel& panel, World& world, const Revision& r, const Camera& cam, float w, float h) {
        auto pi = resolve_placement(r, panel.selected);
        auto cur = panel.edits.current(r, panel.selected);
        if (pi == none || !cur) return std::nullopt;
        const auto& a = r.assets[r.placements[pi].asset];
        if (!a.has_bounds) return std::nullopt;
        const View view = View::of(cam, w, h);
        float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
        for (int i = 0; i < 8; ++i) {
            const Vec3 c{i & 1 ? a.bounds.max.x : a.bounds.min.x, i & 2 ? a.bounds.max.y : a.bounds.min.y, i & 4 ? a.bounds.max.z : a.bounds.min.z};
            ImVec2 s;
            if (!view.project(cur->position + DVec3(cur->rotation.rotate(c * cur->scale)), s)) return std::nullopt;
            x0 = std::min(x0, s.x); y0 = std::min(y0, s.y); x1 = std::max(x1, s.x); y1 = std::max(y1, s.y);
        }
        const auto vp = panel.viewport();
        std::optional<ImVec2> best;
        float best_d = 1e9f;
        const ImVec2 mid{(x0 + x1) * .5f, (y0 + y1) * .5f};
        for (int iy = 0; iy <= 12; ++iy) for (int ix = 0; ix <= 12; ++ix) {
            // whole pixels: Dear ImGui reports the mouse position rounded down
            const ImVec2 p{std::floor(x0 + (x1 - x0) * ix / 12.f), std::floor(y0 + (y1 - y0) * iy / 12.f)};
            if (p.x < vp.x + 2 || p.x > vp.z - 2 || p.y < vp.y + 2 || p.y > vp.w - 2) continue;
            if (world.pick(cam.position, view.ray(p), 400.f) != pi) continue;
            const float d = std::hypot(p.x - mid.x, p.y - mid.y);
            if (d < best_d) { best_d = d; best = p; }
        }
        return best;
    }
    // Screen target of a gizmo request (same geometry for gizmo_drag and drag_gizmo).
    static ImVec2 gizmo_target(Gizmo& g, const View& view, const Xform& origin, int h, ImVec2 m0, const json& s, json& expect) {
        const Xform cur=g.at_pivot(origin);
        ImVec2 m1 = m0;
        const float len = g.length(view, cur);
        if (g.tool == Tool::Move && h == kCentre) {
            const auto& o = s.at("offset");
            view.project(cur.position + DVec3{o[0].get<double>(), 0.0, o[1].get<double>()}, m1);
            expect = o;
        } else if (g.tool == Tool::Move) {
            const double d = s.at("distance").get<double>();
            view.project(cur.position + DVec3(g.axis(cur, h) * float(len * .8 + d)), m1);
            expect = d;
        } else if (g.tool == Tool::Rotate) {
            const float a = s.at("deg").get<float>() * kPi / 180.f;
            auto p0 = Gizmo::plane_hit(view, cur.position, g.axis(cur, h), m0);
            if (p0) view.project(cur.position + DVec3(Quat::axis_angle(g.axis(cur, h), a).rotate(Vec3(*p0 - cur.position))), m1);
            expect = s["deg"];
        } else {
            const float f = s.at("factor").get<float>();
            view.project(cur.position + DVec3(g.axis(cur, h) * (len * .95f * f)), m1);
            expect = f;
        }
        return m1;
    }
    // Compare a gizmo result with the request: 1 cm, 0.5 deg, 1 % for exact positions; `pixels` widens that for
    // mouse input, which Dear ImGui rounds to whole pixels (5 cm / 3 %, 1.5 deg, 3 %).
    static bool gizmo_result(const Gizmo& g, int h, const Xform& from, const Xform& x, const json& expect, json& got,
                             bool pixels = false) {
        const double move_tol = pixels ? std::max(0.05, 0.03 * std::fabs(expect.is_number() ? expect.get<double>() : 1.0)) : 0.01;
        const float rot_tol = pixels ? 1.5f : 0.5f, scale_tol = pixels ? 0.03f : 0.01f;
        if (g.tool == Tool::Move) {
            const DVec3 d = x.position - from.position;
            if (h == kCentre) {
                got = {d.x, d.z};
                return std::fabs(d.x - expect[0].get<double>()) < move_tol && std::fabs(d.z - expect[1].get<double>()) < move_tol &&
                       std::fabs(d.y) < 1e-6;
            }
            const double along = dot(Vec3(d), g.axis(from, h));
            got = along;
            return std::fabs(along - expect.get<double>()) < move_tol;
        }
        if (g.tool == Tool::Rotate) {
            if(length(g.at_pivot(x).position-g.at_pivot(from).position)>0.01)return false;
            const Quat dq = x.rotation * from.rotation.conjugate();
            float deg = 2.f * std::acos(std::min(1.f, std::fabs(dq.w))) * 180.f / kPi;
            if (dot(Vec3{dq.x, dq.y, dq.z}, g.axis(from, h)) * dq.w < 0) deg = -deg;
            got = deg;
            return std::fabs(deg - expect.get<float>()) < rot_tol;
        }
        got = x.scale / from.scale;
        if(length(g.at_pivot(x).position-g.at_pivot(from).position)>0.01)return false;
        return std::fabs(x.scale / from.scale - expect.get<float>()) < scale_tol * expect.get<float>();
    }
    static int handle_named(const std::string& hn) {
        return hn == "x" ? kAxisX : hn == "y" ? kAxisY : hn == "z" ? kAxisZ : hn == "centre" ? kCentre : kNoHandle;
    }
    static void set_tool(Gizmo& g, const json& s) {
        const auto t = s.value("tool", std::string(tool_name(g.tool)));
        for (int i = 0; i < 4; ++i) if (t == tool_name(Tool(i))) g.tool = Tool(i);
        g.local = s.value("local", g.local);
    }

    bool active() const { return !steps.empty() && !finished; }
    void load(const fs::path& script, const fs::path& out) {
        auto j = json::parse(read_text(script, 1 << 20));
        steps = j.at("steps");
        require(steps.is_array() && !steps.empty(), "studio script needs a non-empty steps array");
        continue_on_failure = j.value("continue_on_failure", false);
        results_path = out;
        base_dir = fs::absolute(out).parent_path();
    }
    // V1.5 MCP inbox: one validated request's steps (see StudioInbox.hpp); outputs resolve inside `base`.
    void load_inline(const json& request_steps, const fs::path& out, const fs::path& base) {
        steps = request_steps;
        results = json::array();
        next = 0;
        ready_at = wait_started = -1;
        failed = finished = false;
        continue_on_failure = false;
        input_queue.clear();
        holding = false;
        settle = 0;
        inbox = true;
        results_path = out;
        base_dir = base;
    }
    void record(const json& step, bool ok, json detail, double wall) {
        results.push_back({{"t", wall}, {"do", step.value("do", "")}, {"pass", ok}, {"detail", std::move(detail)}});
        if (!ok) failed = true;
        BM_INFO("studio step %s: %s", step.value("do", "").c_str(), ok ? "PASS" : "FAIL");
    }
    void write() const {
        json doc = {{"failed", failed}, {"completed", finished}, {"steps", results}};
        // Written whole then renamed, so a reader (the MCP bridge) never sees a partial file.
        fs::path tmp = results_path;
        tmp += ".tmp";
        {
            std::ofstream f(tmp, std::ios::binary);
            f << doc.dump(2);
        }
        std::error_code ec;
        fs::rename(tmp, results_path, ec);
        if (ec) {
            std::ofstream f(results_path, std::ios::binary);
            f << doc.dump(2);
        }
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
        if (next >= steps.size()) { finished = true; write(); return !inbox; }
        const json& s = steps[next];
        if (ready_at < 0) ready_at = wall + s.value("delay", 0.5);
        if (wall < ready_at) return false;
        const auto* r = world.revision();
        const std::string what = s.value("do", "");
        bool done = true;
        try {
            if (!r) throw std::runtime_error("no active revision");
            if (what == "window_picture") {  // choose the selected windows' picture ("" = as published), or mix
                const std::size_t n = s.value("mix", false) ? panel.mix_window_pictures(world.window_pictures, *r)
                                                            : panel.set_window_picture(world.window_pictures, *r, s.value("picture", ""));
                json chosen = json::array();
                for (const auto& [id, slot] : panel.window_targets(*r))
                    chosen.push_back({{"placement", id}, {"slot", slot}, {"picture", world.window_pictures.chosen(id, slot)}});
                record(s, n > 0 && n == s.value("expect", n), {{"windows", n}, {"chosen", chosen}, {"pictures", world.window_pictures.names()}}, wall);
            } else if (what == "select_windows") {
                const auto n = panel.select_windows_on(*r, "studio script");
                record(s, n > 0 && n == s.value("expect", n), {{"selected", n}}, wall);
            } else if (what == "add_window_picture") {  // scripts only: the engine inbox does not allow it
                const auto name = world.window_pictures.add(resolve(s.at("file").get<std::string>()));
                record(s, world.window_pictures.has(name), {{"name", name}}, wall);
            } else if (what == "select" && s.contains("placements")) {  // a whole group at once
                panel.clear_selection(*r, "studio script");
                std::size_t missing = 0;
                for (const auto& v : s.at("placements")) {
                    const auto id = v.get<std::string>();
                    if (std::find(panel.selection.begin(), panel.selection.end(), id) != panel.selection.end()) continue;
                    if (!panel.select_placement(*r, id, "studio script", true)) ++missing;
                }
                record(s, missing == 0, {{"selected", panel.selection.size()}, {"missing", missing}}, wall);
            } else if (what == "select") {
                const auto id = s.at("placement").get<std::string>();
                bool ok = panel.select_placement(*r, id, "studio script",s.value("extend",false));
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
                // {"yaw": deg, "pitch": deg, "margin": 1.2, "screen_x": 0.35} all optional; without screen_x the
                // target is centred between the docked panels like the Frame button
                std::optional<float> yaw, pitch, screen_x;
                if (s.contains("yaw")) yaw = s["yaw"].get<float>() * kPi / 180.f;
                if (s.contains("pitch")) pitch = s["pitch"].get<float>() * kPi / 180.f;
                if (s.contains("screen_x")) screen_x = s["screen_x"].get<float>();
                bool ok = panel.frame_selection(*r, game, cam, display_w / std::max(1.f, display_h), yaw, pitch,
                                                s.value("margin", 1.2f), screen_x);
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
                if (s.contains("time")) game.set_time_of_day(s["time"].get<float>());  // hours, 0..24
                record(s, true, s, wall);
            } else if (what == "tool") {  // {"tool": "select|move|rotate|scale", "local": bool, "snap": bool}
                const auto t = s.value("tool", std::string(tool_name(panel.gizmo.tool)));
                int found = -1;
                for (int i = 0; i < 4; ++i) if (t == tool_name(Tool(i))) found = i;
                if (found >= 0) panel.gizmo.tool = Tool(found);
                panel.gizmo.local = s.value("local", panel.gizmo.local);
                panel.gizmo.snap = s.value("snap", panel.gizmo.snap);
                if (s.contains("selection_mode")) panel.selection_mode = s["selection_mode"].get<bool>();
                if (s.contains("pivot") && !panel.gizmo.set_pivot(s["pivot"].get<std::string>())) found = -1;
                record(s, found >= 0, {{"tool", t}, {"local", panel.gizmo.local}, {"snap", panel.gizmo.snap}}, wall);
            } else if (what == "transform" && panel.selection.size() > 1) {  // the whole group, about its centre
                panel.update_pivot(*r);
                auto cur = panel.edits.current(*r, panel.selected);
                if (!cur) throw std::runtime_error("nothing selected");
                const DVec3 pivot = panel.gizmo.at_pivot(*cur).position;
                Quat turn;
                if (s.contains("rotate")) {
                    const auto& ax = s["rotate"].at("axis");
                    turn = Quat::axis_angle({ax[0].get<float>(), ax[1].get<float>(), ax[2].get<float>()},
                                            s["rotate"].at("deg").get<float>() * kPi / 180.f);
                }
                const float factor = s.value("scale", 1.f);
                Xform x = *cur;
                x.rotation = (turn * x.rotation).normalized();
                x.scale *= factor;
                x.position = pivot + DVec3(turn.rotate(Vec3(cur->position - pivot) * factor));
                if (s.contains("translate")) { const auto& t = s["translate"]; x.position += DVec3{t[0].get<double>(), t[1].get<double>(), t[2].get<double>()}; }
                panel.begin_selection_drag(*r);
                panel.apply_selection_drag(world, *r, x, true);
                record(s, true, {{"members", panel.selection.size()}, {"staged", panel.edits.sendable()}}, wall);
            } else if (what == "transform") {  // stage an exact edit, like typing in the Inspector
                auto cur = panel.edits.current(*r, panel.selected);
                if (!cur) throw std::runtime_error("nothing selected");
                Xform x = *cur;
                if (s.contains("translate")) { const auto& t = s["translate"]; x.position += DVec3{t[0].get<double>(), t[1].get<double>(), t[2].get<double>()}; }
                if (s.contains("rotate")) {
                    const auto& a = s["rotate"].at("axis");
                    x.rotation = (Quat::axis_angle({a[0].get<float>(), a[1].get<float>(), a[2].get<float>()},
                                                   s["rotate"].at("deg").get<float>() * kPi / 180.f) * x.rotation).normalized();
                }
                if (s.contains("scale")) x.scale *= s["scale"].get<float>();
                bool ok = panel.edits.stage(world, *r, panel.selected, x);
                record(s, ok, {{"placement", panel.selected}, {"staged", xform_json(x)}}, wall);
            } else if (what == "gizmo_drag") {
                // Drives the gizmo functions directly (no mouse): hit-test the handle at its grab point, then drag
                // to the screen position of the requested result. {"tool": "move", "handle": "x|y|z|centre",
                // "distance": m | "offset": [dx, dz] | "deg": a | "factor": f}. drag_gizmo does the same by mouse.
                auto cur = panel.edits.current(*r, panel.selected);
                if (!cur) throw std::runtime_error("nothing selected");
                auto& g = panel.gizmo;
                set_tool(g, s);
                if (!g.editing()) throw std::runtime_error("gizmo_drag needs move, rotate or scale");
                const auto hn = s.value("handle", std::string("x"));
                const int h = handle_named(hn);
                const View view = View::of(cam, display_w, display_h);
                const ImVec2 m0 = g.grab_point(view, *cur, h);
                const int hit = g.hit(view, *cur, m0);
                json expect, got;
                const ImVec2 m1 = gizmo_target(g, view, *cur, h, m0, s, expect);
                bool ok = hit == h && g.begin(view, *cur, h, m0);
                Xform x = *cur;
                if (ok) {
                    panel.begin_selection_drag(*r);
                    x = g.drag(view, m1);
                    g.end();
                    panel.apply_selection_drag(world,*r,x,true);
                }
                ok = gizmo_result(g, h, *cur, x, expect, got) && ok;
                record(s, ok, {{"tool", tool_name(g.tool)}, {"handle", hn}, {"hit", hit}, {"from_px", {m0.x, m0.y}},
                               {"to_px", {m1.x, m1.y}}, {"requested", expect}, {"result", got}, {"staged", xform_json(x)},
                               {"ring_plane", g.ring_plane}}, wall);
            } else if (what == "click" || what == "drag_gizmo" || what == "drag_look" || what == "keys" || what == "wheel" ||
                       what == "drag_box") {
                done = false;
                if (!holding) {  // queue the events and remember the state to compare against
                    const View view = View::of(cam, display_w, display_h);
                    step_xform = panel.edits.current(*r, panel.selected);
                    step_undo = panel.edits.undo_stack.size();
                    step_yaw = game.camera_rig().yaw();
                    step_pitch = game.camera_rig().pitch();
                    step_cam = game.camera_rig().position();
                    step_expect = json();
                    input_queue.clear();
                    held_pos = {display_w * .5f, display_h * .5f};
                    if (what == "click") {
                        ImVec2 at;
                        if (s.value("at", json()).is_string()) {
                            auto p = selection_point(panel, world, *r, cam, display_w, display_h);
                            if (!p) throw std::runtime_error("selection is not visible in the viewport");
                            at = *p;
                        } else at = at_normalised(s.at("at"), display_w, display_h);
                        const int b = s.value("button", std::string("right")) == "left" ? 0 : 1;
                        queue_pos(at, 3);
                        if(s.value("shift",false)){Injected e;e.kind=Injected::Key;e.key=ImGuiMod_Shift;e.down=true;input_queue.push_back(e);}
                        queue_button(b, true);
                        queue_wait(1);
                        queue_button(b, false);
                        if(s.value("shift",false)){Injected e;e.kind=Injected::Key;e.key=ImGuiMod_Shift;e.down=false;input_queue.push_back(e);}
                        step_expect = {{"px", {at.x, at.y}}};
                    } else if (what == "drag_gizmo") {
                        if (!step_xform) throw std::runtime_error("nothing selected");
                        auto& g = panel.gizmo;
                        set_tool(g, s);
                        const int h = handle_named(s.value("handle", std::string("x")));
                        ImVec2 m0 = g.grab_point(view, *step_xform, h);
                        json expect;
                        ImVec2 m1 = gizmo_target(g, view, *step_xform, h, m0, s, expect);
                        m0 = {std::floor(m0.x), std::floor(m0.y)};  // what Dear ImGui will report
                        m1 = {std::floor(m1.x), std::floor(m1.y)};
                        Gizmo sim = g;  // the result the same maths gives for those pixels
                        if (!sim.begin(view, *step_xform, h, m0)) throw std::runtime_error("handle cannot be grabbed");
                        step_sim = sim.drag(view, m1);
                        queue_pos(m0, 3);
                        queue_button(0, true);
                        for (int i = 1; i <= 8; ++i) queue_pos({m0.x + (m1.x - m0.x) * i / 8.f, m0.y + (m1.y - m0.y) * i / 8.f});
                        queue_pos(m1, 2);
                        queue_button(0, false);
                        step_expect = {{"requested", expect}, {"handle", h}, {"from_px", {m0.x, m0.y}}, {"to_px", {m1.x, m1.y}}};
                    } else if (what == "drag_look") {
                        const ImVec2 at = at_normalised(s.value("at", json::array({0.5, 0.5})), display_w, display_h);
                        const auto& by = s.at("by");
                        const int b = s.value("button", std::string("left")) == "left" ? 0 : 1;
                        queue_pos(at, 3);
                        queue_button(b, true);
                        for (int i = 1; i <= 8; ++i) queue_pos({at.x + by[0].get<float>() * i / 8.f, at.y + by[1].get<float>() * i / 8.f});
                        queue_button(b, false);
                        step_expect = {{"by", by}};
                    } else if (what == "keys") {
                        Injected e; e.kind = Injected::Key;
                        std::vector<ImGuiKey> keys;
                        for (const auto& k : s.at("keys")) keys.push_back(key_named(k.get<std::string>()));
                        queue_pos(held_pos, 2);
                        for (auto k : keys) { e.key = k; e.down = true; input_queue.push_back(e); }
                        queue_wait(s.value("frames", 2));
                        for (auto it = keys.rbegin(); it != keys.rend(); ++it) { e.key = *it; e.down = false; input_queue.push_back(e); }
                    } else if (what == "drag_box") {  // Ctrl+drag around the listed placements ("around": [ids])
                        float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
                        for (const auto& id : s.at("around")) {
                            auto i = resolve_placement(*r, id.get<std::string>());
                            auto cur = panel.edits.current(*r, id.get<std::string>());
                            if (i == none || !cur) throw std::runtime_error("unknown placement in around");
                            const auto& b = r->assets[r->placements[i].asset].bounds;
                            for (int k = 0; k < 8; ++k) {
                                const Vec3 c{k & 1 ? b.max.x : b.min.x, k & 2 ? b.max.y : b.min.y, k & 4 ? b.max.z : b.min.z};
                                ImVec2 p;
                                if (!view.project(cur->position + DVec3(cur->rotation.rotate(c * cur->scale)), p))
                                    throw std::runtime_error("placement is behind the camera");
                                x0 = std::min(x0, p.x); y0 = std::min(y0, p.y); x1 = std::max(x1, p.x); y1 = std::max(y1, p.y);
                            }
                        }
                        const ImVec2 m0{std::floor(x0 - 6.f), std::floor(y0 - 6.f)}, m1{std::ceil(x1 + 6.f), std::ceil(y1 + 6.f)};
                        const auto vp = panel.viewport();
                        if (m0.x < vp.x || m0.y < vp.y || m1.x >= vp.z || m1.y >= vp.w)
                            throw std::runtime_error("the box does not fit in the viewport: frame with a larger margin");
                        Injected e; e.kind = Injected::Key;
                        queue_pos(m0, 3);
                        e.key = ImGuiMod_Ctrl; e.down = true; input_queue.push_back(e);
                        queue_wait(1);
                        queue_button(0, true);
                        for (int i = 1; i <= 8; ++i) queue_pos({m0.x + (m1.x - m0.x) * i / 8.f, m0.y + (m1.y - m0.y) * i / 8.f});
                        queue_button(0, false);
                        queue_wait(1);
                        e.down = false; input_queue.push_back(e);
                        step_expect = {{"from_px", {m0.x, m0.y}}, {"to_px", {m1.x, m1.y}}};
                    } else {  // wheel
                        const ImVec2 at = at_normalised(s.value("at", json::array({0.5, 0.5})), display_w, display_h);
                        queue_pos(at, 3);
                        Injected e; e.kind = Injected::Wheel; e.wheel = s.value("delta", 1.f);
                        input_queue.push_back(e);
                    }
                    holding = true;
                    settle = 3;
                } else if (!input_queue.empty() || settle-- > 0) {
                    // events still being delivered / handled
                } else {  // evaluate
                    holding = false;
                    done = true;
                    json d = step_expect;
                    bool ok = true;
                    if (what == "drag_box") {
                        d["selection"] = panel.selection;
                        ok = selection_matches(s, panel);
                    } else if (what == "drag_gizmo" && s.value("expect_cancelled", false)) {
                        // a drag that cannot be completed leaves no staged change and no undo step behind
                        auto now = panel.edits.current(*r, panel.selected);
                        d["staged_edits"] = panel.edits.sendable();
                        d["undo_steps_added"] = panel.edits.undo_stack.size() - step_undo;
                        d["status"] = panel.edits.status;
                        ok = now && step_xform && xform_close(*now, *step_xform) && panel.edits.undo_stack.size() == step_undo &&
                             s.at("expect_staged").get<std::size_t>() == panel.edits.sendable();
                    } else if (what == "click") {
                        d["placement"] = panel.selected;
                        if (s.contains("expect")) ok = panel.selected == s["expect"].get<std::string>();
                        if (s.contains("expect_not")) ok = ok && panel.selected != s["expect_not"].get<std::string>();
                    } else if (what == "drag_gizmo") {
                        auto now = panel.edits.current(*r, panel.selected);
                        json got;
                        ok = now && step_xform && gizmo_result(panel.gizmo, step_expect["handle"].get<int>(), *step_xform, *now,
                                                               step_expect["requested"], got, true);
                        const bool same = now && step_sim && std::fabs(now->position.x - step_sim->position.x) < 1e-4 &&
                                          std::fabs(now->position.y - step_sim->position.y) < 1e-4 &&
                                          std::fabs(now->position.z - step_sim->position.z) < 1e-4 &&
                                          quat_close(now->rotation, step_sim->rotation, 1e-5f) && std::fabs(now->scale - step_sim->scale) < 1e-6f;
                        d["matches_gizmo_maths"] = same;
                        ok = ok && same && panel.edits.undo_stack.size() == step_undo + 1;  // one undo step per drag
                        d["result"] = got;
                        d["undo_steps_added"] = panel.edits.undo_stack.size() - step_undo;
                        if (now) d["staged"] = xform_json(*now);
                    } else if (what == "drag_look") {
                        const float dyaw = game.camera_rig().yaw() - step_yaw, dpitch = game.camera_rig().pitch() - step_pitch;
                        const float want_yaw = -s["by"][0].get<float>() * 0.0035f, want_pitch = -s["by"][1].get<float>() * 0.0035f;
                        ok = std::fabs(dyaw - want_yaw) <= 0.25f * std::fabs(want_yaw) + 1e-3f &&
                             std::fabs(dpitch - want_pitch) <= 0.25f * std::fabs(want_pitch) + 1e-3f;
                        d["yaw_change"] = dyaw; d["pitch_change"] = dpitch;
                        d["expected_yaw_change"] = want_yaw; d["expected_pitch_change"] = want_pitch;
                    } else {
                        const DVec3 mv = game.camera_rig().position() - step_cam;
                        d["camera_moved"] = {mv.x, mv.y, mv.z};
                        if (s.contains("expect_move")) {  // direction in camera terms
                            const Vec3 f = normalize(cam.forward), rt = normalize(cross(f, cam.up));
                            const auto dir = s["expect_move"].get<std::string>();
                            const Vec3 want = dir == "forward" ? f : dir == "back" ? -f : dir == "right" ? rt : dir == "left" ? -rt
                                            : dir == "up" ? Vec3{0, 1, 0} : Vec3{0, -1, 0};
                            const float along = dot(Vec3(mv), want);
                            d["along"] = along;
                            ok = along > 0.1f && along > 0.9f * float(std::sqrt(mv.x * mv.x + mv.y * mv.y + mv.z * mv.z));
                        }
                        if (s.contains("expect_tool")) { d["tool"] = tool_name(panel.gizmo.tool); ok = ok && s["expect_tool"] == tool_name(panel.gizmo.tool); }
                        if (s.contains("expect_staged")) { d["staged"] = panel.edits.sendable(); ok = ok && s["expect_staged"].get<std::size_t>() == panel.edits.sendable(); }
                        if (s.contains("expect_selection")) { d["selection"] = panel.selection.size(); ok = ok && selection_matches(s, panel); }
                    }
                    record(s, ok, d, wall);
                }
            } else if (what == "undo" || what == "redo") {
                bool ok = what == "undo" ? panel.edits.undo(world, *r) : panel.edits.redo(world, *r);
                record(s, ok, {{"staged", panel.edits.sendable()}}, wall);
            } else if (what == "revert_edits") {
                panel.edits.revert_all(world, *r);
                record(s, panel.edits.empty(), {}, wall);
            } else if (what == "stage_delete" || what == "stage_duplicate") {  // the selection
                const auto n = what == "stage_delete" ? panel.delete_now(world, *r) : panel.duplicate_now(world, *r);
                record(s, n == s.value("expect", std::size_t(1)),
                       {{"staged", n}, {"copies", world.ghosts.size()}, {"deletions", panel.edits.deletions.size()}}, wall);
            } else if (what == "edits") {  // report (and optionally expect a count of) staged edits
                json d = panel.edits.packet(*r);
                bool ok = !s.contains("expect") || s["expect"].get<std::size_t>() == panel.edits.sendable();
                record(s, ok, d, wall);
            } else if (what == "send_edits") {
                auto msg = panel.edits.send(*r, store.root());
                panel.edits.status = msg;
                record(s, true, {{"status", msg}, {"packet", panel.edits.packet(*r)}}, wall);
            } else if (what == "drop_to_ground") {  // {"expect": "moved" | "rest"}
                const auto before = panel.selection_bounds(*r);
                const auto undo = panel.edits.undo_stack.size();
                const bool done_ok = panel.drop_to_ground(world, *r);
                const auto after = panel.selection_bounds(*r);
                const double moved = before && after ? after->first.y - before->first.y : 0.0;
                const auto want = s.value("expect", std::string("moved"));
                const bool ok = done_ok && (want == "rest" ? std::fabs(moved) < 0.002 && panel.edits.undo_stack.size() == undo
                                                           : std::fabs(moved) >= 0.002 && panel.edits.undo_stack.size() == undo + 1);
                record(s, ok, {{"moved_y", moved}, {"bottom_y", after ? after->first.y : 0.0}, {"status", panel.edits.status},
                               {"staged", panel.edits.sendable()}}, wall);
            } else if (what == "workspace") {  // {"set": {...}} then {"action": "save" | "load"}; "expect": {...}
                if (s.contains("set")) panel.apply_workspace(s["set"]);
                const auto action = s.value("action", std::string());
                bool ok = true;
                if (action == "save") panel.save_workspace(store.root());
                else if (action == "load") ok = panel.load_workspace(store.root());
                const json now = panel.workspace_json();
                if (s.contains("expect"))
                    for (const auto& [key, value] : s["expect"].items())
                        ok = ok && now.contains(key) &&
                             (value.is_number() ? std::fabs(now[key].get<double>() - value.get<double>()) < 1e-3 : now[key] == value);
                record(s, ok, now, wall);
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
            } else if (what == "geographic_preview") {
                if(s.contains("enabled"))panel.geography.enabled=s.at("enabled").get<bool>();
                if(s.contains("show_blocks"))panel.geography.show_blocks=s.at("show_blocks").get<bool>();
                if(s.contains("show_lines"))panel.geography.show_lines=s.at("show_lines").get<bool>();
                if(s.contains("cull_lines"))panel.geography.cull_lines=s.at("cull_lines").get<bool>(); // A/B profiling switch
                const auto state=panel.geography.status();
                bool ok=state["error"].get<std::string>().empty();
                if(s.contains("min_resident"))ok=ok&&state["resident"].get<int>()>=s.at("min_resident").get<int>();
                if(s.contains("max_resident"))ok=ok&&state["resident"].get<int>()<=s.at("max_resident").get<int>();
                record(s,ok,state,wall);
            } else if (what == "status") {
                const auto& t = world.telemetry();
                const auto& a = assets.stats();
                record(s, selection_matches(s, panel), {{"revision", r->digest}, {"camera", {cam.position.x, cam.position.y, cam.position.z}},
                                 {"gpu_ms",panel.gpu_ms},{"geographic_preview",panel.geography.status()},
                                 {"render_cells", t.render_cells}, {"visible", t.visible_instances}, {"culled", t.culled},
                                 {"pending_meshes", t.pending_meshes}, {"static_bodies", t.static_bodies},
                                 {"focus_cell", {t.focus_cell_x, t.focus_cell_z}}, {"meshes_ready", a.meshes_ready},
                                 {"geometry_bytes", a.geometry_bytes}, {"texture_bytes", a.texture_bytes},
                                 {"selection",panel.selection},{"play", panel.play}, {"free_camera", game.free_camera()}}, wall);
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
            if (inbox) finished = true;   // the request is over; Studio keeps running
            write();
            return !inbox;
        }
        return false;
    }
};
}  // namespace bm::studio
