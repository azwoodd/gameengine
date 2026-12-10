// In-engine developer interface (Dear ImGui). Every number shown is measured, not mocked.
#pragma once
#include "gameplay/Game.hpp"

namespace bm {

struct Place {  // a travel destination from <world>/places.json
    std::string name, note;
    double x = 0, z = 0;
    std::optional<double> y;
};

struct WorldInfo {
    double origin_e = 0, origin_n = 0, h0 = 0, chunk_m = 250;
    bool has_origin = false;
    std::string name, crs;
    std::vector<Place> places;
};
WorldInfo load_world_info(const fs::path& world_json);

struct FrameTimes {
    float history[240] = {};
    int head = 0;
    double cpu_ms = 0, frame_ms = 0, sim_ms = 0;
    void push(float ms) {
        history[head] = ms;
        head = (head + 1) % 240;
    }
};

struct DiagnosticsState {
    bool visible = true;
    bool physics_debug = false, portal_debug = false;
    std::uint32_t selected = 0xffffffffu;
    std::string revision_status;
};

void draw_diagnostics(DiagnosticsState& ui, Game& game, World& world, AssetManager& assets, PhysicsWorld& physics, Renderer& renderer,
                      Lighting& lighting, const FrameTimes& times, const WorldInfo& info, const Camera& cam);

}  // namespace bm
