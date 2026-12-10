#include "Diagnostics.hpp"

#include <imgui.h>
#include <nlohmann/json.hpp>

namespace bm {

WorldInfo load_world_info(const fs::path& path) {
    WorldInfo w;
    std::error_code ec;
    if (!fs::exists(path, ec)) return w;
    try {
        auto j = nlohmann::json::parse(read_text(path, 1 << 20));
        w.origin_e = j.value("origin_e", 0.0);
        w.origin_n = j.value("origin_n", 0.0);
        w.h0 = j.value("h0", nlohmann::json(0.0)).is_number() ? j["h0"].get<double>() : 0.0;
        w.chunk_m = j.value("chunk_m", 250.0);
        w.crs = j.value("crs", std::string{});
        w.name = path.parent_path().filename().string();
        w.has_origin = !w.crs.empty();
    } catch (const std::exception& e) {
        BM_WARN("world.json ignored: %s", e.what());
    }
    const fs::path places = path.parent_path() / "places.json";
    if (!fs::exists(places, ec)) return w;
    try {
        auto j = nlohmann::json::parse(read_text(places, 1 << 20));
        for (const auto& item : j.at("places")) {
            Place p;
            p.name = item.at("name").get<std::string>();
            p.note = item.value("note", std::string{});
            p.x = item.at("x").get<double>();
            p.z = item.at("z").get<double>();
            if (item.contains("y")) p.y = item.at("y").get<double>();
            w.places.push_back(std::move(p));
        }
    } catch (const std::exception& e) {
        BM_WARN("places.json ignored: %s", e.what());
        w.places.clear();
    }
    return w;
}

static std::string mib(std::uint64_t b) { return format("%.1f MiB", double(b) / (1024.0 * 1024.0)); }

void draw_diagnostics(DiagnosticsState& ui, Game& game, World& world, AssetManager& assets, PhysicsWorld& physics, Renderer& renderer,
                      Lighting& lighting, const FrameTimes& times, const WorldInfo& info, const Camera& cam) {
    if (!ui.visible) {
        ImGui::SetNextWindowPos({8, 8});
        ImGui::SetNextWindowBgAlpha(0.35f);
        ImGui::Begin("##hud", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoInputs);
        // V1.3: with vsync the FPS is the display's pace (capped at the refresh rate and dropping to refresh/2 as
        // soon as a frame misses one refresh), so the CPU and GPU times are shown beside it.
        const auto& hs = renderer.stats();
        ImGui::Text("%.0f FPS%s  CPU %.1f ms  GPU %.1f ms  |  F1 diagnostics  E interact  F5 save  F9 load",
                    times.frame_ms > 0 ? 1000.0 / times.frame_ms : 0.0, hs.vsync ? " (vsync)" : "", times.cpu_ms, hs.gpu_frame_ms);
        if (!game.last_message().empty()) ImGui::TextColored({1, 0.7f, 0.3f, 1}, "%s", game.last_message().c_str());
        if (game.collision_hold()) ImGui::TextColored({1, 0.4f, 0.4f, 1}, "Waiting for collision data ahead");
        ImGui::End();
        return;
    }
    const auto& gs = renderer.stats();
    const auto& as = assets.stats();
    const auto& wt = world.telemetry();
    ImGui::SetNextWindowPos({8, 8}, ImGuiCond_FirstUseEver);
    ImGui::SetNextWindowSize({430, 640}, ImGuiCond_FirstUseEver);
    ImGui::Begin("Bobbin Mill diagnostics (F1)");
    if (!info.places.empty() && ImGui::CollapsingHeader("Travel", ImGuiTreeNodeFlags_DefaultOpen)) {
        if (game.travelling()) ImGui::TextColored({1, 0.8f, 0.3f, 1}, "Loading the ground there...");
        ImGui::TextWrapped("Moves you and the car. Distances are in a straight line.");
        const DVec3 here = game.focus();
        for (const auto& place : info.places) {
            if (ImGui::Button(place.name.c_str(), {230, 0})) game.travel(place.x, place.z, place.y);
            if (!place.note.empty() && ImGui::IsItemHovered()) ImGui::SetTooltip("%s", place.note.c_str());
            ImGui::SameLine();
            ImGui::TextDisabled("%.1f km", std::hypot(place.x - here.x, place.z - here.z) / 1000.0);
        }
        if (info.has_origin) {
            static int grid[2] = {0, 0};
            if (grid[0] == 0) { grid[0] = int(info.origin_e); grid[1] = int(info.origin_n); }
            ImGui::SetNextItemWidth(200);
            ImGui::InputInt2("grid E, N", grid);
            ImGui::SameLine();
            if (ImGui::Button("Go")) game.travel(grid[0] - info.origin_e, info.origin_n - grid[1]);
        }
    }
    if (ImGui::CollapsingHeader("Performance", ImGuiTreeNodeFlags_DefaultOpen)) {
        ImGui::Text("FPS %.1f   frame %.2f ms   CPU %.2f ms   sim %.2f ms", times.frame_ms > 0 ? 1000.0 / times.frame_ms : 0.0, times.frame_ms,
                    times.cpu_ms, times.sim_ms);
        ImGui::Text("GPU frame %.2f ms: shadows %.2f  scene %.2f  transparent+UI %.2f", gs.gpu_frame_ms, gs.gpu_pass_ms[0],
                    gs.gpu_pass_ms[1], gs.gpu_pass_ms[2]);
        ImGui::Text("material changes %u  pipeline changes %u  mesh binds %u  %s", gs.material_changes, gs.pipeline_changes,
                    gs.mesh_binds, gs.vsync ? "vsync ON: FPS capped/quantised by the display" : "vsync off");
        float ordered[240];
        for (int i = 0; i < 240; ++i) ordered[i] = times.history[(times.head + i) % 240];
        ImGui::PlotLines("##frames", ordered, 240, 0, "frame interval (ms)", 0, 50, {400, 60});
        ImGui::Text("draws %u  instances %u  tris %u  shadow draws %u", gs.draw_calls, gs.instances, gs.triangles, gs.shadow_draws);
        ImGui::Text("streaming %.2f ms  render build %.2f ms", wt.streaming_ms, wt.render_build_ms);
        ImGui::Text("%s | %s", gs.api.c_str(), gs.adapter.c_str());
        ImGui::TextWrapped("driver: %s", gs.driver_version.c_str());
        ImGui::TextWrapped("%s | %s", gs.driver.c_str(), gs.capabilities.c_str());
    }
    if (ImGui::CollapsingHeader("Memory", ImGuiTreeNodeFlags_DefaultOpen)) {
        auto pm = query_process_memory();
        ImGui::Text("private commit %s   working set %s", mib(pm.private_bytes).c_str(), mib(pm.working_set).c_str());
        ImGui::Text("system available %s of %s", mib(pm.system_available).c_str(), mib(pm.system_total).c_str());
        if (gs.vram_valid)
            ImGui::Text("device-local %s / budget %s   other heaps %s / %s", mib(gs.vram_local_usage).c_str(), mib(gs.vram_local_budget).c_str(),
                        mib(gs.vram_shared_usage).c_str(), mib(gs.vram_shared_budget).c_str());
        else
            ImGui::TextDisabled("device memory: %s", gs.vram_source.c_str());
        ImGui::TextWrapped("source: %s", gs.vram_source.c_str());
        ImGui::Text("engine-tracked GPU payloads: geometry %s, textures %s", mib(as.geometry_bytes).c_str(), mib(as.texture_bytes).c_str());
        ImGui::Text("geometry %s / %s%s", mib(as.geometry_bytes).c_str(), mib(assets.budgets().geometry).c_str(), as.geometry_pressure ? "  PRESSURE" : "");
        ImGui::Text("textures %s (+%s retiring) / %s%s", mib(as.texture_bytes).c_str(), mib(as.texture_retiring_bytes).c_str(),
                    mib(assets.budgets().textures).c_str(), as.texture_pressure ? "  PRESSURE" : "");
        ImGui::Text("collision payloads %s   upload last frame %s", mib(as.collision_bytes).c_str(), mib(as.uploaded_last_frame).c_str());
    }
    if (ImGui::CollapsingHeader("World and streaming", ImGuiTreeNodeFlags_DefaultOpen)) {
        const Revision* rev = world.revision();
        ImGui::Text("revision %s (v%d)", rev ? rev->digest.substr(0, 16).c_str() : "none", rev ? rev->version : 0);
        ImGui::TextWrapped("%s", ui.revision_status.c_str());
        DVec3 p = game.focus();
        ImGui::Text("position x %.2f  y %.2f  z %.2f (runtime m)", p.x, p.y, p.z);
        if (info.has_origin)
            ImGui::Text("%s  E %.1f  N %.1f  height %.1f m", info.crs.c_str(), info.origin_e + p.x, info.origin_n - p.z, info.h0 + p.y);
        ImGui::Text("streaming cell [%d, %d] (%.0f m)   development chunk [%d, %d] (%.0f m)", wt.focus_cell_x, wt.focus_cell_z, world.cell_size(),
                    int(std::floor(p.x / info.chunk_m)), int(std::floor(-p.z / info.chunk_m)), info.chunk_m);
        ImGui::Text("cells: render %u  collision %u   placements active %u", wt.render_cells, wt.collision_cells, wt.active_placements);
        ImGui::Text("visible %u  shadow-only %u  culled %u", wt.visible_instances, wt.shadow_instances, wt.culled);
        ImGui::Text("LODs: %u %u %u %u %u", wt.lod_histogram[0], wt.lod_histogram[1], wt.lod_histogram[2], wt.lod_histogram[3], wt.lod_histogram[4]);
        ImGui::Text("meshes ready %u pending %u failed %u", as.meshes_ready, as.meshes_pending, as.meshes_failed);
        ImGui::Text("textures ready %u pending %u failed %u  fallback materials %u", as.textures_ready, as.textures_pending, as.textures_failed,
                    as.fallback_materials);
        ImGui::Text("queue %u  cancelled %u  evicted %u", as.queue_depth, as.cancelled, as.evicted);
        ImGui::Checkbox("cell grid", &world.draw_cell_grid);
        ImGui::SameLine();
        ImGui::Checkbox("bounds", &world.draw_bounds);
        auto& cfg = world.config();
        ImGui::SliderFloat("render radius", &cfg.render_radius, 150, 1500);
        if (game.settings) ImGui::SliderFloat("LOD pixel error", &game.settings->lod_pixel_error, 0.25f, 8.f);
    }
    if (ImGui::CollapsingHeader("Physics")) {
        ImGui::Text("bodies %u (static %u)  pending bodies %u  failed collision %u", physics.body_count(), wt.static_bodies, wt.pending_bodies,
                    wt.failed_collisions);
        ImGui::Text("collision ready here: %s   waits %u", world.collision_ready(game.focus(), 4.f) ? "yes" : "NO", wt.collision_not_ready_events);
        ImGui::Checkbox("physics debug (bounds)", &ui.physics_debug);
    }
    if (ImGui::CollapsingHeader("Player", ImGuiTreeNodeFlags_DefaultOpen)) {
        auto& c = game.character();
        ImGui::Text("player %s", Game::kPlayerId);
        ImGui::Text("possession: %s   state: %s (%.1fs)", game.possession() == Possession::Driving ? "driving" : "on foot",
                    move_state_name(c.state()), c.state_time());
        ImGui::Text("speed %.2f m/s  vy %.2f  grounded %d  landings %u", c.horizontal_speed(), c.velocity().y, int(c.grounded()), c.landings());
        ImGui::Text("anim: %s", game.animator().debug_weights().c_str());
        if (auto* v = game.vehicle())
            ImGui::Text("vehicle %s: %.1f km/h  gear %d  rpm %.0f", v->def().name.c_str(), v->forward_speed() * 3.6f, v->gear(), v->rpm());
        float hours = game.time_of_day_hours();
        if (ImGui::SliderFloat("time of day", &hours, 0, 24)) game.set_time_of_day(hours);
        ImGui::Checkbox("camera collision", &game.camera_rig().collision_enabled);
        ImGui::Text("camera distance %.2f / %.2f %s", game.camera_rig().current_distance(), game.camera_rig().desired_distance(),
                    game.camera_rig().obstructed() ? "(obstructed)" : "");
    }
    if (ImGui::CollapsingHeader("Interiors and portals")) {
        auto [ii, rr] = game.interiors().classify(cam.position);
        ImGui::Text("camera: %s", ii < 0 ? "outside" : rr < 0 ? "inside shell, no room (conservative)" : format("interior %d room %d", ii, rr).c_str());
        ImGui::Text("exterior visible: %s", game.interiors().exterior_visible() ? "yes" : "no");
        for (const auto& d : game.interiors().decisions()) ImGui::Text("portal %.8s: %s (%s)", d.portal.c_str(), d.visible ? "visible" : "hidden", d.reason.c_str());
        for (auto& d : game.interiors().doors()) {
            ImGui::PushID(d.def->id.c_str());
            if (ImGui::Button(d.open ? "close" : "open")) game.interiors().toggle_door(d.def->id);
            ImGui::SameLine();
            ImGui::Text("door %.8s  %.0f deg", d.def->id.c_str(), d.angle);
            ImGui::PopID();
        }
        ImGui::Checkbox("portal debug", &ui.portal_debug);
    }
    if (ImGui::CollapsingHeader("Inspector")) {
        if (ImGui::Button("pick under crosshair")) ui.selected = world.pick(cam.position, normalize(cam.forward), 400.f);
        world.highlight = ui.selected;
        const Revision* rev = world.revision();
        if (rev && ui.selected < rev->placements.size()) {
            const auto& pl = rev->placements[ui.selected];
            const auto& a = rev->assets[pl.asset];
            ImGui::Text("placement %s", rev->placement_ids[ui.selected].c_str());
            ImGui::Text("asset %s", a.id.c_str());
            for (const auto& [cid, members] : rev->collections)
                if (std::find(members.begin(), members.end(), ui.selected) != members.end()) ImGui::Text("collection %s", cid.c_str());
            auto* me = assets.mesh(a.mesh);
            ImGui::Text("mesh %.16s: %s %s", a.mesh.c_str(), me ? load_state_name(me->state) : "not requested", me && !me->error.empty() ? me->error.c_str() : "");
            if (!a.collision.empty()) {
                auto* ce = assets.collision(a.collision);
                ImGui::Text("collision %.16s: %s, body %s", a.collision.c_str(), ce ? load_state_name(ce->state) : "not requested",
                            world.placement_body(ui.selected) != 0xffffffffu ? "present" : "none");
            } else {
                ImGui::Text("collision: none authored");
            }
            for (auto mi : a.materials) {
                const auto& md = rev->materials[mi];
                const auto& me2 = assets.materials()[mi];
                ImGui::Text("material %s: texture level %d (want %d)%s", md.name.c_str(), me2.resident_level, me2.desired_level,
                            me2.resident_level < 0 && !md.tex_base.empty() ? " - using constants until textures arrive" : "");
            }
            ImGui::Text("owner cell [%d, %d]  scale %.2f", pl.cell_x, pl.cell_z, pl.scale);
        }
    }
    if (ImGui::CollapsingHeader("Rendering")) {
        ImGui::SliderInt("view (lit/normals/albedo)", &lighting.debug_view, 0, 2);
        ImGui::SliderFloat("exposure", &lighting.exposure, 0.2f, 4.f);
        ImGui::SliderFloat("fog", &lighting.fog_density, 0.f, 0.01f, "%.4f");
        ImGui::SliderFloat("wetness", &lighting.wetness, 0.f, 1.f, "%.2f");  // V1.4: rain-soaked surfaces, puddles
        if (auto* st = game.settings) {
            ImGui::Checkbox("vsync", &st->vsync);
            ImGui::SliderFloat("field of view", &st->fov_deg, 40.f, 100.f);
            ImGui::SliderFloat("mouse sensitivity", &st->mouse_sensitivity, 0.0005f, 0.01f, "%.4f");
            ImGui::SliderFloat("stick look rate", &st->stick_look_rate, 0.5f, 6.f);
            ImGui::Checkbox("invert Y", &st->invert_y);
            if (ImGui::Button("Save settings")) game.settings_changed = true;
        }
    }
    if (ImGui::CollapsingHeader("Events")) {
        const auto& ev = game.events();
        for (size_t i = ev.size() > 30 ? ev.size() - 30 : 0; i < ev.size(); ++i) ImGui::TextWrapped("%.2f  %s", ev[i].t, ev[i].text.c_str());
    }
    ImGui::End();
}

}  // namespace bm
