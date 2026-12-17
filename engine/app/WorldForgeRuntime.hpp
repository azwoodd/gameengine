// WorldForge runtime adapter (M1b, opt-in with --worldforge DIR). Connects the engine-independent forge
// library (canonical cube-sphere tiles, edit journal) to the existing engine: tiles are drawn through the
// existing Renderer and collide through the existing PhysicsWorld (one static Jolt MeshShape per tile); the
// existing character, camera and vehicle play on them. Nothing here runs unless the mode is selected.
//
// Threads: tile meshes, render vertex data and collision shapes are built on the streamer's worker threads
// (PhysicsWorld::build_shape is thread-safe); GPU buffers and physics bodies are created and destroyed only on
// the frame thread (update()). Terrain edits are applied on the frame thread and saved by the journal's
// writer thread, which alone owns the SQLite connection.
#pragma once

#include "assets/Payloads.hpp"
#include "core/Math.hpp"
#include "physics/Physics.hpp"
#include "render/Renderer.hpp"
#include "world/Revision.hpp"

#include <nlohmann/json.hpp>

#include <cstdio>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>

namespace bm {
class Expedition;

class WorldForgeRuntime {
public:
    // Opens (or creates) the WorldForge world folder: world.json, saves/, cache/, config/, logs/.
    static std::unique_ptr<WorldForgeRuntime> open(const fs::path& dir, Renderer* renderer, PhysicsWorld& physics,
                                                   std::string& err);
    ~WorldForgeRuntime();

    // In-memory revision for Game/World: no placements; a spawn on the terrain at the anchor.
    std::shared_ptr<Revision> make_revision(bool resume=false) const;
    bool remember(const DVec3& pos,float yaw) const;
    // World::external_collision_ready: every tile within `radius` of p has its collision body.
    bool collision_ready(const DVec3& p, float radius) const;
    // Frame thread, once per frame after the fixed ticks: streaming, edit strokes, GPU and body changes.
    // feet_on_foot: the player's feet when walking (not travelling, not driving); checked against the ground.
    void update(const DVec3& focus, const Camera& cam, double frame_dt, bool mouse_captured, bool ui_wants_mouse,
                std::optional<DVec3> feet_on_foot = std::nullopt);
    // Set by update() when an edit raised the ground above the walking player's feet: the feet height to
    // move the player to (once).
    std::optional<double> take_player_lift();
    void render(Renderer& r, const Camera& cam);
    bool nature_active() const;
    float far_view() const;  // how far the land beyond the loaded tiles reaches, 0 while there is none
    Expedition* expedition() const;
    bool brush_active() const;
    void draw_ui();  // ImGui window (inside NewFrame/Render)
    // Route actions starting with "wf". Returns false if the action is not a WorldForge action.
    bool script_action(const std::string& action, double t, nlohmann::json& results, bool& failed);
    nlohmann::json report() const;
    // Flushes the journal (bounded wait), removes bodies, releases GPU meshes. Called before the renderer
    // and physics are destroyed.
    void shutdown();

    struct Impl;

private:
    std::unique_ptr<Impl> d_;
};

}  // namespace bm
