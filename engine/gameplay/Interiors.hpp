// Rooms, portals and doors (independent MLO-inspired design). Visibility is decided per room via
// portal traversal with screen-space clipping; collision and gameplay state never depend on it.
#pragma once
#include "render/Renderer.hpp"
#include "world/World.hpp"

#include <unordered_map>

namespace bm {

struct DoorState {
    const DoorDef* def = nullptr;
    bool open = false;
    float angle = 0;  // current hinge angle (degrees)
    std::uint32_t toggles = 0;
};

struct PortalDecision {
    std::string portal;
    bool visible = false;
    std::string reason;
};

class Interiors {
public:
    void set_revision(const Revision* rev, World* world);
    // Animate doors (fixed tick) and keep kinematic door bodies in sync.
    void tick(float dt);
    // Visibility for this frame. Installs World::visibility_filter.
    void update_visibility(const Camera& cam);

    // Room containing p: (interior index, room index); room -1 = inside the shell but in no room
    // (ambiguous, handled conservatively); interior -1 = outside every interior.
    std::pair<int, int> classify(const DVec3& p) const;
    bool room_visible(int interior, int room) const;
    bool exterior_visible() const { return exterior_visible_; }
    const std::vector<PortalDecision>& decisions() const { return decisions_; }

    // Doors.
    DoorState* door(const std::string& id);
    std::vector<DoorState>& doors() { return doors_; }
    bool toggle_door(const std::string& id);
    // Nearest door within reach of a point (for interaction).
    DoorState* nearest_door(const DVec3& p, float reach);
    // Portal passability for movement logic (window portals never allow traversal).
    bool portal_walkable(int interior, int portal) const;
    bool portal_see_through(int interior, int portal) const;
    std::size_t room_member_count(int interior, int room) const;
    void debug_draw(Renderer& r, const Camera& cam) const;

private:
    struct Shell {
        DVec3 pos;
        Quat rot;
        float scale = 1;
        AABB local_bounds;  // union of room bounds
    };
    Vec3 to_local(int interior, const DVec3& p) const;
    DVec3 to_world(int interior, const Vec3& local) const;
    void traverse(int interior, int room, const Vec4& rect, const Camera& cam, int depth, std::vector<int>& path);

    const Revision* rev_ = nullptr;
    World* world_ = nullptr;
    std::vector<Shell> shells_;
    std::vector<std::vector<std::vector<std::uint32_t>>> members_;  // [interior][room] -> placements
    std::unordered_map<std::uint32_t, std::pair<int, int>> placement_room_;
    std::vector<std::vector<char>> room_visible_;
    std::vector<DoorState> doors_;
    std::unordered_map<std::string, std::size_t> door_index_;
    bool exterior_visible_ = true;
    std::vector<PortalDecision> decisions_;
};

}  // namespace bm
