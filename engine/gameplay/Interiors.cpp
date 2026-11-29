#include "Interiors.hpp"

#include <algorithm>

namespace bm {

namespace {
constexpr float kDoorSpeedDeg = 160.f;
bool rect_empty(const Vec4& r) { return r.x >= r.z || r.y >= r.w; }
Vec4 intersect(const Vec4& a, const Vec4& b) { return {std::max(a.x, b.x), std::max(a.y, b.y), std::min(a.z, b.z), std::min(a.w, b.w)}; }
}  // namespace

Vec3 Interiors::to_local(int i, const DVec3& p) const {
    const auto& s = shells_[size_t(i)];
    return s.rot.conjugate().rotate(Vec3(p - s.pos)) / s.scale;
}
DVec3 Interiors::to_world(int i, const Vec3& l) const {
    const auto& s = shells_[size_t(i)];
    return s.pos + DVec3(s.rot.rotate(l * s.scale));
}

void Interiors::set_revision(const Revision* rev, World* world) {
    rev_ = rev;
    world_ = world;
    shells_.clear();
    members_.clear();
    placement_room_.clear();
    room_visible_.clear();
    doors_.clear();
    door_index_.clear();
    if (!rev) return;
    std::unordered_map<std::uint32_t, int> special;  // shells and door panels are not room members
    for (const auto& in : rev->interiors) {
        const auto& pl = rev->placements[in.shell];
        Shell s{pl.position, pl.rotation, pl.scale, {}};
        for (const auto& r : in.rooms) { s.local_bounds.add(r.bounds.min); s.local_bounds.add(r.bounds.max); }
        shells_.push_back(s);
        members_.emplace_back(in.rooms.size());
        room_visible_.emplace_back(in.rooms.size(), 0);
        special[in.shell] = 1;
    }
    for (const auto& d : rev->doors) special[d.placement] = 2;
    for (std::uint32_t p = 0; p < rev->placements.size(); ++p) {
        if (special.count(p)) continue;
        for (int i = 0; i < int(shells_.size()); ++i) {
            Vec3 l = to_local(i, rev->placements[p].position);
            const auto& b = shells_[size_t(i)].local_bounds;
            if (l.x < b.min.x - 0.05f || l.y < b.min.y - 0.05f || l.z < b.min.z - 0.05f || l.x > b.max.x + 0.05f ||
                l.y > b.max.y + 0.05f || l.z > b.max.z + 0.05f)
                continue;
            const auto& rooms = rev->interiors[size_t(i)].rooms;
            for (int r = 0; r < int(rooms.size()); ++r) {
                const auto& rb = rooms[size_t(r)].bounds;
                if (l.x >= rb.min.x && l.y >= rb.min.y - 0.05f && l.z >= rb.min.z && l.x <= rb.max.x && l.y <= rb.max.y && l.z <= rb.max.z) {
                    members_[size_t(i)][size_t(r)].push_back(p);
                    placement_room_[p] = {i, r};
                    break;
                }
            }
        }
    }
    for (const auto& d : rev->doors) {
        DoorState s;
        s.def = &d;
        s.open = d.open;
        s.angle = d.open ? d.open_deg : 0.f;
        door_index_[d.id] = doors_.size();
        doors_.push_back(s);
        if (world_) world_->set_kinematic(d.placement, true);
    }
    tick(0);
    if (world_) {
        world_->visibility_filter = [this](std::uint32_t p) {
            auto it = placement_room_.find(p);
            if (it == placement_room_.end()) return true;  // exterior placements, shells and doors
            return room_visible_[size_t(it->second.first)][size_t(it->second.second)] != 0;
        };
    }
}

std::pair<int, int> Interiors::classify(const DVec3& p) const {
    if (!rev_) return {-1, -1};
    for (int i = 0; i < int(shells_.size()); ++i) {
        Vec3 l = to_local(i, p);
        const auto& b = shells_[size_t(i)].local_bounds;
        if (l.x < b.min.x || l.y < b.min.y - 0.5f || l.z < b.min.z || l.x > b.max.x || l.y > b.max.y || l.z > b.max.z) continue;
        const auto& rooms = rev_->interiors[size_t(i)].rooms;
        for (int r = 0; r < int(rooms.size()); ++r) {
            const auto& rb = rooms[size_t(r)].bounds;
            if (l.x >= rb.min.x && l.y >= rb.min.y - 0.5f && l.z >= rb.min.z && l.x <= rb.max.x && l.y <= rb.max.y && l.z <= rb.max.z)
                return {i, r};
        }
        return {i, -1};
    }
    return {-1, -1};
}

bool Interiors::room_visible(int i, int r) const {
    return i >= 0 && size_t(i) < room_visible_.size() && r >= 0 && size_t(r) < room_visible_[size_t(i)].size() &&
           room_visible_[size_t(i)][size_t(r)];
}

bool Interiors::portal_see_through(int i, int portal) const {
    const auto& p = rev_->interiors[size_t(i)].portals[size_t(portal)];
    if (!p.see) return false;
    if (p.door.empty()) return true;
    auto it = door_index_.find(p.door);
    return it == door_index_.end() || doors_[it->second].angle > 3.f;  // a closed opaque door blocks sight
}
bool Interiors::portal_walkable(int i, int portal) const {
    const auto& p = rev_->interiors[size_t(i)].portals[size_t(portal)];
    if (!p.walk) return false;  // window portals never grant traversal
    if (p.door.empty()) return true;
    auto it = door_index_.find(p.door);
    return it == door_index_.end() || doors_[it->second].angle > 60.f;
}

void Interiors::traverse(int i, int room, const Vec4& rect, const Camera& cam, int depth, std::vector<int>& path) {
    if (depth > 8) return;
    const auto& portals = rev_->interiors[size_t(i)].portals;
    for (int k = 0; k < int(portals.size()); ++k) {
        const auto& p = portals[size_t(k)];
        if (p.a != room && p.b != room) continue;
        int other = p.a == room ? p.b : p.a;
        if (std::find(path.begin(), path.end(), other) != path.end()) continue;  // cycle on this route
        if (!portal_see_through(i, k)) {
            if (decisions_.size() < 64) decisions_.push_back({p.id, false, p.door.empty() ? "opaque" : "door closed"});
            continue;
        }
        // Project the portal polygon; vertices behind the camera make the test conservative.
        Vec4 pr{1e9f, 1e9f, -1e9f, -1e9f};
        bool behind = false, all_behind = true;
        for (const auto& v : p.polygon) {
            Vec3 rel = Vec3(to_world(i, v) - cam.position);
            Vec4 c = cam.view_proj.transform4(rel);
            if (c.w <= cam.near_m) { behind = true; continue; }
            all_behind = false;
            pr.x = std::min(pr.x, c.x / c.w); pr.y = std::min(pr.y, c.y / c.w);
            pr.z = std::max(pr.z, c.x / c.w); pr.w = std::max(pr.w, c.y / c.w);
        }
        if (all_behind) {  // entirely behind the camera: cannot be seen through
            if (decisions_.size() < 64) decisions_.push_back({p.id, false, "behind camera"});
            continue;
        }
        Vec4 next = behind ? rect : intersect(rect, pr);  // straddling the camera: conservative
        if (rect_empty(next)) {
            if (decisions_.size() < 64) decisions_.push_back({p.id, false, "outside view"});
            continue;
        }
        if (decisions_.size() < 64) decisions_.push_back({p.id, true, behind ? "camera at portal (conservative)" : "visible"});
        if (other < 0) {
            exterior_visible_ = true;
            continue;
        }
        room_visible_[size_t(i)][size_t(other)] = 1;
        path.push_back(other);
        traverse(i, other, next, cam, depth + 1, path);
        path.pop_back();
    }
}

void Interiors::update_visibility(const Camera& cam) {
    if (!rev_) return;
    decisions_.clear();
    for (auto& v : room_visible_) std::fill(v.begin(), v.end(), 0);
    const Vec4 full{-1, -1, 1, 1};
    auto [ci, cr] = classify(cam.position);
    exterior_visible_ = ci < 0;
    std::vector<int> path;
    for (int i = 0; i < int(shells_.size()); ++i) {
        if (i == ci) {
            if (cr < 0) {  // ambiguous membership: draw every room of this interior and the exterior
                std::fill(room_visible_[size_t(i)].begin(), room_visible_[size_t(i)].end(), 1);
                exterior_visible_ = true;
                continue;
            }
            room_visible_[size_t(i)][size_t(cr)] = 1;
            path = {cr};
            traverse(i, cr, full, cam, 0, path);
            continue;
        }
        if (length(shells_[size_t(i)].pos - cam.position) > 600.0) continue;
        path = {-1};
        traverse(i, -1, full, cam, 0, path);
    }
    // If the camera is inside and no exterior portal is visible, exterior placements can be skipped;
    // the filter keeps shells and doors (they are not room members).
    if (world_ && ci >= 0 && !exterior_visible_) {
        world_->visibility_filter = [this](std::uint32_t p) {
            auto it = placement_room_.find(p);
            if (it == placement_room_.end()) {
                for (const auto& in : rev_->interiors)
                    if (in.shell == p) return true;
                for (const auto& d : rev_->doors)
                    if (d.placement == p) return true;
                return false;
            }
            return room_visible_[size_t(it->second.first)][size_t(it->second.second)] != 0;
        };
    } else if (world_) {
        world_->visibility_filter = [this](std::uint32_t p) {
            auto it = placement_room_.find(p);
            if (it == placement_room_.end()) return true;
            return room_visible_[size_t(it->second.first)][size_t(it->second.second)] != 0;
        };
    }
}

DoorState* Interiors::door(const std::string& id) {
    auto it = door_index_.find(id);
    return it == door_index_.end() ? nullptr : &doors_[it->second];
}

bool Interiors::toggle_door(const std::string& id) {
    auto* d = door(id);
    if (!d) return false;
    d->open = !d->open;
    ++d->toggles;
    return true;
}

DoorState* Interiors::nearest_door(const DVec3& p, float reach) {
    DoorState* best = nullptr;
    double bd = reach;
    for (auto& d : doors_) {
        const auto& pl = rev_->placements[d.def->placement];
        DVec3 hinge = pl.position + DVec3(pl.rotation.rotate(d.def->hinge_local * pl.scale));
        DVec3 mid = pl.position;  // panel centre
        double dist = std::min(length(DVec3{mid.x - p.x, 0, mid.z - p.z}), length(DVec3{hinge.x - p.x, 0, hinge.z - p.z}));
        if (dist < bd && std::fabs(mid.y - p.y) < 2.5) {
            bd = dist;
            best = &d;
        }
    }
    return best;
}

void Interiors::tick(float dt) {
    if (!rev_ || !world_) return;
    for (auto& d : doors_) {
        float target = d.open ? d.def->open_deg : 0.f;
        float step = kDoorSpeedDeg * dt;
        if (dt <= 0) d.angle = target;
        else if (std::fabs(target - d.angle) <= step) d.angle = target;
        else d.angle += target > d.angle ? step : -step;
        const auto& pl = rev_->placements[d.def->placement];
        Quat r = Quat::yaw(d.angle * kPi / 180.f);
        Vec3 h = d.def->hinge_local * pl.scale;
        DVec3 pos = pl.position + DVec3(pl.rotation.rotate(h - r.rotate(h)));
        world_->set_override(d.def->placement, pos, pl.rotation * r);
    }
}

std::size_t Interiors::room_member_count(int i, int r) const {
    return i >= 0 && size_t(i) < members_.size() && r >= 0 && size_t(r) < members_[size_t(i)].size() ? members_[size_t(i)][size_t(r)].size() : 0;
}

void Interiors::debug_draw(Renderer& r, const Camera& cam) const {
    if (!rev_) return;
    for (int i = 0; i < int(shells_.size()); ++i) {
        const auto& in = rev_->interiors[size_t(i)];
        for (int k = 0; k < int(in.portals.size()); ++k) {
            const auto& p = in.portals[size_t(k)];
            std::uint32_t col = !p.walk ? 0xffff8040u : portal_see_through(i, k) ? 0xff40ff40u : 0xff4040ffu;
            for (size_t v = 0; v < p.polygon.size(); ++v) {
                Vec3 a = Vec3(to_world(i, p.polygon[v]) - cam.position);
                Vec3 b = Vec3(to_world(i, p.polygon[(v + 1) % p.polygon.size()]) - cam.position);
                r.line(a, b, col);
            }
        }
        for (int k = 0; k < int(in.rooms.size()); ++k) {
            const auto& s = shells_[size_t(i)];
            r.box(in.rooms[size_t(k)].bounds, Mat4::trs(Vec3(s.pos - cam.position), s.rot, s.scale),
                  room_visible(i, k) ? 0xff00ffffu : 0xff404040u);
        }
    }
}

}  // namespace bm
