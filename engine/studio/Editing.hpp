// V1.5 Studio transform editing: staged edits, viewport gizmos and the WorldBuilder hand-off.
// Own code (no third-party gizmo library). Edits never publish: they are previewed with World::set_preview,
// bound to the revision they started from and handed to WorldBuilder as store/studio_edits.json, where the
// author applies them to the source objects and publishes them with the existing Publish Selected (Delta).
#pragma once
#include "studio/Catalogue.hpp"
#include "render/Renderer.hpp"
#include "world/World.hpp"
#include <imgui.h>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <cmath>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace bm::studio {

struct Xform {
    DVec3 position;
    Quat rotation;
    float scale = 1.f;
};

inline bool quat_close(const Quat& a, const Quat& b, float tol) {
    const float same = std::max({std::fabs(a.x - b.x), std::fabs(a.y - b.y), std::fabs(a.z - b.z), std::fabs(a.w - b.w)});
    const float flip = std::max({std::fabs(a.x + b.x), std::fabs(a.y + b.y), std::fabs(a.z + b.z), std::fabs(a.w + b.w)});
    return std::min(same, flip) <= tol;
}
// Same scale as WorldBuilder's change detection (manifest.py tolerances, loosened for float32 Blender matrices).
inline bool xform_close(const Xform& a, const Xform& b) {
    return std::fabs(a.position.x - b.position.x) <= 1e-3 && std::fabs(a.position.y - b.position.y) <= 1e-3 &&
           std::fabs(a.position.z - b.position.z) <= 1e-3 && quat_close(a.rotation, b.rotation, 1e-4f) &&
           std::fabs(a.scale - b.scale) <= 1e-5f;
}
inline Xform published_xform(const Revision& r, std::uint32_t i) {
    const auto& p = r.placements[i];
    return {p.position, p.rotation, p.scale};
}
inline nlohmann::json xform_json(const Xform& x) {
    return {{"runtime_m", {x.position.x, x.position.y, x.position.z}},
            {"rotation_xyzw", {x.rotation.x, x.rotation.y, x.rotation.z, x.rotation.w}}, {"scale", x.scale}};
}
// Heading / pitch / roll in degrees for runtime axes (Y up): q = Ry(h) * Rx(p) * Rz(r).
inline Vec3 to_hpr_deg(const Quat& q) {
    const float m02 = 2 * (q.x * q.z + q.w * q.y), m22 = 1 - 2 * (q.x * q.x + q.y * q.y);
    const float m12 = 2 * (q.y * q.z - q.w * q.x), m10 = 2 * (q.x * q.y + q.w * q.z), m11 = 1 - 2 * (q.x * q.x + q.z * q.z);
    const float d = 180.f / kPi;
    return {std::atan2(m02, m22) * d, std::asin(std::clamp(-m12, -1.f, 1.f)) * d, std::atan2(m10, m11) * d};
}
inline Quat from_hpr_deg(const Vec3& hpr) {
    const float r = kPi / 180.f;
    return (Quat::axis_angle({0, 1, 0}, hpr.x * r) * Quat::axis_angle({1, 0, 0}, hpr.y * r) *
            Quat::axis_angle({0, 0, 1}, hpr.z * r)).normalized();
}

// ---- Staged edits ------------------------------------------------------------------------------------------
struct StagedEdit {
    std::string placement, asset;
    Xform before, after;   // before = published transform in `EditSession::revision`
    bool conflict = false; // the published transform changed under the edit: not previewed, not sent
};

struct EditSession {
    std::string revision;  // revision every `before` was read from
    std::map<std::string, StagedEdit> edits;
    struct Step { std::string placement; std::optional<Xform> from, to; std::vector<Step> group; };  // nullopt = published (not staged)
    std::vector<Step> undo_stack, redo_stack;
    std::string status;

    std::optional<Xform> staged(const std::string& id) const {
        auto it = edits.find(id);
        if (it == edits.end() || it->second.conflict) return std::nullopt;
        return it->second.after;
    }
    std::optional<Xform> current(const Revision& r, const std::string& id) const {
        auto i = resolve_placement(r, id);
        if (i == none) return std::nullopt;
        if (auto s = staged(id)) return s;
        return published_xform(r, i);
    }
    std::size_t sendable() const {
        return std::size_t(std::count_if(edits.begin(), edits.end(), [](const auto& e) { return !e.second.conflict; }));
    }
    // Put a placement in a state: a staged transform, or nullopt for its published one. No undo record.
    bool set_state(World& world, const Revision& r, const std::string& id, const std::optional<Xform>& to,
                   bool rebuild_collision) {
        auto i = resolve_placement(r, id);
        if (i == none) return false;
        const Xform pub = published_xform(r, i);
        if (!to || xform_close(*to, pub)) {
            edits.erase(id);
            world.clear_preview(i);
        } else {
            if (edits.empty()) revision = r.digest;
            if (revision != r.digest) throw std::runtime_error("staged edits belong to another revision");
            edits[id] = {id, r.assets[r.placements[i].asset].id, pub, *to, false};
            world.set_preview(i, to->position, to->rotation, to->scale, rebuild_collision);
        }
        if (edits.empty()) revision.clear();
        return true;
    }
    void record(const std::string& id, const std::optional<Xform>& from, const std::optional<Xform>& to) {
        undo_stack.push_back({id, from, to});
        redo_stack.clear();
    }
    void record_group(std::vector<Step> steps) {
        if(steps.empty())return;
        if(steps.size()==1){record(steps[0].placement,steps[0].from,steps[0].to);return;}
        Step batch;batch.group=std::move(steps);undo_stack.push_back(std::move(batch));redo_stack.clear();
    }
    // One user action (inspector field, script step, finished gizmo drag): stage and record one undo step.
    bool stage(World& world, const Revision& r, const std::string& id, const Xform& to) {
        auto from = staged(id);
        if (!set_state(world, r, id, to, true)) return false;
        record(id, from, staged(id));
        return true;
    }
    bool undo(World& world, const Revision& r) {
        if (undo_stack.empty()) return false;
        auto step = undo_stack.back();
        undo_stack.pop_back();
        if(step.group.empty())set_state(world,r,step.placement,step.from,true);
        else for(const auto& e:step.group)set_state(world,r,e.placement,e.from,true);
        redo_stack.push_back(step);
        return true;
    }
    bool redo(World& world, const Revision& r) {
        if (redo_stack.empty()) return false;
        auto step = redo_stack.back();
        redo_stack.pop_back();
        if(step.group.empty())set_state(world,r,step.placement,step.to,true);
        else for(const auto& e:step.group)set_state(world,r,e.placement,e.to,true);
        undo_stack.push_back(step);
        return true;
    }
    void revert(World& world, const Revision& r, const std::string& id) {
        auto from = staged(id);
        if (!edits.count(id)) return;
        if (auto i = resolve_placement(r, id); i != none) world.clear_preview(i);
        edits.erase(id);
        if (edits.empty()) revision.clear();
        if (from) record(id, from, std::nullopt);
    }
    void revert_all(World& world, const Revision& r) {
        std::vector<std::string> ids;
        for (const auto& [id, e] : edits) ids.push_back(id);
        for (const auto& id : ids) revert(world, r, id);
        undo_stack.clear();
        redo_stack.clear();
        revision.clear();
    }
    // A new revision became active (World cleared every preview). Edits the revision now publishes are done;
    // edits whose published transform is unchanged are re-based and previewed again; others are conflicts.
    void rebase(World& world, const Revision& r) {
        if (edits.empty()) { revision.clear(); return; }
        if (revision == r.digest) {  // same revision reloaded: just restore the previews
            for (const auto& [id, e] : edits)
                if (auto i = resolve_placement(r, id); i != none && !e.conflict)
                    world.set_preview(i, e.after.position, e.after.rotation, e.after.scale, true);
            return;
        }
        int done = 0, kept = 0, conflicts = 0;
        for (auto it = edits.begin(); it != edits.end();) {
            auto& e = it->second;
            auto i = resolve_placement(r, e.placement);
            if (i == none) { e.conflict = true; ++conflicts; ++it; continue; }
            const Xform pub = published_xform(r, i);
            if (xform_close(pub, e.after)) { it = edits.erase(it); ++done; continue; }
            if (!e.conflict && xform_close(pub, e.before)) {
                world.set_preview(i, e.after.position, e.after.rotation, e.after.scale, true);
                ++kept;
            } else {
                e.conflict = true;
                ++conflicts;
            }
            ++it;
        }
        undo_stack.clear();
        redo_stack.clear();
        revision = edits.empty() ? std::string() : r.digest;
        status = "Revision " + r.digest.substr(0, 12) + ": " + std::to_string(done) + " edit(s) now published, " +
                 std::to_string(kept) + " still staged, " + std::to_string(conflicts) + " conflict(s)";
        BM_INFO("studio: %s", status.c_str());
    }
    nlohmann::json packet(const Revision& r) const {
        nlohmann::json list = nlohmann::json::array();
        for (const auto& [id, e] : edits)
            if (!e.conflict)
                list.push_back({{"placement", e.placement}, {"asset", e.asset}, {"before", xform_json(e.before)},
                                {"after", xform_json(e.after)}});
        return {{"version", 1}, {"kind", "studio_transform_edits"}, {"world", r.world}, {"revision", r.digest},
                {"edits", list}};
    }
    // Explicit hand-off (writes store/studio_edits.json only). Refuses stale or conflicting state.
    std::string send(const Revision& r, const fs::path& store_root) {
        if (!sendable()) throw std::runtime_error("No staged edits to send");
        if (sendable() > 256) throw std::runtime_error("Send at most 256 edits at a time");
        if (revision != r.digest) throw std::runtime_error("Staged edits belong to another revision");
        RevisionStore store(store_root);
        if (store.active().value_or("") != r.digest)
            throw std::runtime_error("Active revision changed; wait for runtime acknowledgement");
        auto data = packet(r).dump(2);
        write_file_atomic(store_root / "studio_edits.json",
                          ByteSpan(reinterpret_cast<const std::uint8_t*>(data.data()), data.size()));
        BM_INFO("studio: %zu transform edit(s) sent to WorldBuilder (revision %.12s)", sendable(), r.digest.c_str());
        return std::to_string(sendable()) + " edit(s) sent. In Blender choose WorldBuilder > Apply Studio edits, "
               "review, then Publish Selected (Delta).";
    }
};

// ---- Gizmo --------------------------------------------------------------------------------------------------
enum class Tool { Select = 0, Move, Rotate, Scale };
inline const char* tool_name(Tool t) {
    static const char* names[] = {"select", "move", "rotate", "scale"};
    return names[int(t)];
}
enum Handle : int { kNoHandle = -1, kAxisX = 0, kAxisY = 1, kAxisZ = 2, kCentre = 3 };

// The scene camera projected onto the logical display (same convention as Panel::screen_ray).
struct View {
    DVec3 eye;
    Vec3 f, r, u;
    float tan_half = 0.5f, w = 1, h = 1;
    static View of(const Camera& cam, float w, float h) {
        View v;
        v.eye = cam.position;
        v.f = normalize(cam.forward);
        v.r = normalize(cross(v.f, cam.up));
        v.u = cross(v.r, v.f);
        v.tan_half = std::tan(cam.fov_y * .5f);
        v.w = std::max(1.f, w);
        v.h = std::max(1.f, h);
        return v;
    }
    bool project(const DVec3& p, ImVec2& out) const {
        const Vec3 d = Vec3(p - eye);
        const float z = dot(d, f);
        if (z < 0.05f) return false;
        const float nx = dot(d, r) / (z * tan_half * w / h), ny = dot(d, u) / (z * tan_half);
        out = {(nx + 1.f) * .5f * w, (1.f - ny) * .5f * h};
        return true;
    }
    Vec3 ray(ImVec2 m) const {
        const float nx = 2.f * m.x / w - 1.f, ny = 1.f - 2.f * m.y / h;
        return normalize(f + r * (nx * tan_half * w / h) + u * (ny * tan_half));
    }
    float metres_per_pixel(const DVec3& p) const {
        return std::max(0.05f, dot(Vec3(p - eye), f)) * 2.f * tan_half / h;
    }
};

inline float seg_distance(ImVec2 p, ImVec2 a, ImVec2 b) {
    const float vx = b.x - a.x, vy = b.y - a.y, wx = p.x - a.x, wy = p.y - a.y;
    const float len = vx * vx + vy * vy;
    const float t = len > 0 ? std::clamp((wx * vx + wy * vy) / len, 0.f, 1.f) : 0.f;
    const float dx = a.x + vx * t - p.x, dy = a.y + vy * t - p.y;
    return std::sqrt(dx * dx + dy * dy);
}

struct Gizmo {
    Vec3 pivot_local{}; // mesh bounds centre; placement identity/origin stays unchanged
    Xform at_pivot(Xform x) const { x.position += DVec3(x.rotation.rotate(pivot_local*x.scale)); return x; }
    Xform at_origin(Xform x) const { x.position -= DVec3(x.rotation.rotate(pivot_local*x.scale)); return x; }
    int hit(const View& v,const Xform& x,ImVec2 m) const { return hit_at(v,at_pivot(x),m); }
    ImVec2 grab_point(const View& v,const Xform& x,int h) const { return grab_point_at(v,at_pivot(x),h); }
    bool begin(const View& v,const Xform& x,int h,ImVec2 m) { return begin_at(v,at_pivot(x),h,m); }
    Xform drag(const View& v,ImVec2 m) { return at_origin(drag_at(v,m)); }
    void draw(ImDrawList* dl,const View& v,const Xform& x) const { draw_at(dl,v,at_pivot(x)); }

    Tool tool = Tool::Move;
    bool local = false, snap = false;
    float move_step = 0.5f, rotate_step_deg = 15.f, scale_step = 0.1f;
    float size_px = 100.f;
    // Drag state.
    int active = kNoHandle, hovered = kNoHandle;
    Xform start;
    float length_m = 1.f;     // handle length at drag start
    double grab_s = 0;        // axis parameter at the grab point
    DVec3 grab_hit;           // plane hit at the grab point (centre move, ring)
    bool ring_plane = true;   // rotate by plane intersection (else by tangent motion)
    ImVec2 grab_mouse{}, ring_tangent{};
    float ring_px_per_rad = 1.f;
    float readout = 0.f;      // metres / degrees / factor of the current drag, for the label

    bool editing() const { return tool != Tool::Select; }
    Vec3 axis(const Xform& x, int k) const {
        const Vec3 a = k == 0 ? Vec3{1, 0, 0} : k == 1 ? Vec3{0, 1, 0} : Vec3{0, 0, 1};
        return (local || tool == Tool::Scale) ? normalize(x.rotation.rotate(a)) : a;
    }
    float length(const View& v, const Xform& x) const { return size_px * v.metres_per_pixel(x.position); }
    // An axis seen end-on cannot be dragged reliably.
    bool axis_usable(const View& v, const Xform& x, int k) const {
        return std::fabs(dot(axis(x, k), normalize(Vec3(x.position - v.eye)))) < 0.985f;
    }
    void ring_points(const View& v, const Xform& x, int k, float len, std::vector<ImVec2>& out, std::vector<bool>& ok) const {
        const Vec3 a = axis(x, k);
        const Vec3 b = normalize(std::fabs(a.y) < 0.9f ? cross(a, Vec3{0, 1, 0}) : cross(a, Vec3{1, 0, 0}));
        const Vec3 c = cross(a, b);
        out.clear(); ok.clear();
        for (int i = 0; i <= 64; ++i) {
            const float t = float(i) / 64.f * 2.f * kPi;
            ImVec2 s{};
            ok.push_back(v.project(x.position + DVec3((b * std::cos(t) + c * std::sin(t)) * len), s));
            out.push_back(s);
        }
    }
    // Closest handle under the mouse (within a few pixels), or kNoHandle.
    int hit_at(const View& v, const Xform& x, ImVec2 m) const {
        if (!editing()) return kNoHandle;
        ImVec2 c;
        if (!v.project(x.position, c)) return kNoHandle;
        const float len = length(v, x);
        int best = kNoHandle;
        float best_d = 8.f;
        if (tool != Tool::Rotate) {
            const float dc = std::hypot(m.x - c.x, m.y - c.y);
            if (dc < 9.f) { best = kCentre; best_d = dc; }
            for (int k = 0; k < 3; ++k) {
                if (!axis_usable(v, x, k)) continue;
                ImVec2 a, b;
                if (!v.project(x.position + DVec3(axis(x, k) * (len * .2f)), a) ||
                    !v.project(x.position + DVec3(axis(x, k) * len), b)) continue;
                const float d = seg_distance(m, a, b);
                if (d < best_d) { best_d = d; best = k; }
            }
        } else {
            std::vector<ImVec2> pts;
            std::vector<bool> ok;
            for (int k = 0; k < 3; ++k) {
                ring_points(v, x, k, len, pts, ok);
                for (std::size_t i = 1; i < pts.size(); ++i)
                    if (ok[i] && ok[i - 1]) {
                        const float d = seg_distance(m, pts[i - 1], pts[i]);
                        if (d < best_d) { best_d = d; best = k; }
                    }
            }
        }
        return best;
    }
    // Where a script grabs a handle: an axis near its tip, a ring at the point farthest from the centre on screen.
    ImVec2 grab_point_at(const View& v, const Xform& x, int handle) const {
        ImVec2 out{};
        const float len = length(v, x);
        if (handle == kCentre || handle == kNoHandle) { v.project(x.position, out); return out; }
        if (tool != Tool::Rotate) {
            v.project(x.position + DVec3(axis(x, handle) * (len * (tool == Tool::Scale ? .95f : .8f))), out);
            return out;
        }
        // Rings cross each other: grab well away from the centre and as far as possible from the other rings.
        ImVec2 c;
        v.project(x.position, c);
        std::vector<ImVec2> pts, other;
        std::vector<bool> ok, other_ok;
        ring_points(v, x, handle, len, pts, ok);
        float far = 0;
        for (std::size_t i = 0; i < pts.size(); ++i)
            if (ok[i]) far = std::max(far, std::hypot(pts[i].x - c.x, pts[i].y - c.y));
        std::vector<float> clear(pts.size(), 1e9f);
        for (int k = 0; k < 3; ++k) {
            if (k == handle) continue;
            ring_points(v, x, k, len, other, other_ok);
            for (std::size_t i = 0; i < pts.size(); ++i)
                for (std::size_t j = 1; j < other.size(); ++j)
                    if (other_ok[j] && other_ok[j - 1]) clear[i] = std::min(clear[i], seg_distance(pts[i], other[j - 1], other[j]));
        }
        float best = -1;
        for (std::size_t i = 0; i < pts.size(); ++i)
            if (ok[i] && std::hypot(pts[i].x - c.x, pts[i].y - c.y) >= 0.6f * far && clear[i] > best) { best = clear[i]; out = pts[i]; }
        return out;
    }
    // Axis-line parameter of the point closest to the mouse ray.
    static std::optional<double> axis_param(const View& v, const DVec3& p0, const Vec3& a, ImVec2 m) {
        const Vec3 d = v.ray(m), w0 = Vec3(p0 - v.eye);
        const float b = dot(a, d), dd = dot(a, w0), e = dot(d, w0);
        const float denom = 1.f - b * b;
        if (denom < 1e-5f) return std::nullopt;
        return double((b * e - dd) / denom);
    }
    static std::optional<DVec3> plane_hit(const View& v, const DVec3& p0, const Vec3& n, ImVec2 m) {
        const Vec3 d = v.ray(m);
        const float dn = dot(d, n);
        if (std::fabs(dn) < 1e-4f) return std::nullopt;
        const float t = dot(Vec3(p0 - v.eye), n) / dn;
        if (t <= 0) return std::nullopt;
        return v.eye + DVec3(d * t);
    }
    bool begin_at(const View& v, const Xform& x, int handle, ImVec2 m) {
        if (handle == kNoHandle) return false;
        start = x;
        length_m = length(v, x);
        grab_mouse = m;
        readout = tool == Tool::Scale ? 1.f : 0.f;
        if (tool == Tool::Move && handle == kCentre) {
            auto h = plane_hit(v, x.position, {0, 1, 0}, m);
            if (!h) return false;
            grab_hit = *h;
        } else if (tool == Tool::Rotate) {
            const Vec3 a = axis(x, handle);
            ring_plane = std::fabs(dot(v.ray(m), a)) > 0.12f;
            auto h = plane_hit(v, x.position, a, m);
            if (ring_plane && h) grab_hit = *h;
            else {  // ring seen edge-on: rotate by mouse travel along the ring's screen tangent at the grab point
                ring_plane = false;
                const Vec3 rel = Vec3(v.eye + DVec3(v.ray(m) * bm::length(Vec3(x.position - v.eye))) - x.position);
                const Vec3 tangent = normalize(cross(a, rel));
                ImVec2 p0, p1;
                if (!v.project(x.position + DVec3(rel), p0) || !v.project(x.position + DVec3(rel + tangent * (length_m * .1f)), p1))
                    return false;
                const float px = std::hypot(p1.x - p0.x, p1.y - p0.y);
                if (px < 1e-3f) return false;
                ring_tangent = {(p1.x - p0.x) / px, (p1.y - p0.y) / px};
                ring_px_per_rad = px / 0.1f;
            }
        } else if (tool == Tool::Scale && handle == kCentre) {
            // uniform: horizontal mouse travel, size_px pixels = x2
        } else {
            auto s = axis_param(v, x.position, axis(x, handle), m);
            if (!s || (tool == Tool::Scale && std::fabs(*s) < 1e-4)) return false;
            grab_s = *s;
        }
        active = handle;
        return true;
    }
    // Transform for the mouse at `m` during the drag started by begin().
    Xform drag_at(const View& v, ImVec2 m) {
        Xform x = start;
        if (active == kNoHandle) return x;
        if (tool == Tool::Move) {
            DVec3 delta;
            if (active == kCentre) {
                auto h = plane_hit(v, start.position, {0, 1, 0}, m);
                if (!h) return x;
                delta = *h - grab_hit;
                delta.y = 0;
                if (snap) { delta.x = std::round(delta.x / move_step) * move_step; delta.z = std::round(delta.z / move_step) * move_step; }
                readout = float(std::sqrt(delta.x * delta.x + delta.z * delta.z));
            } else {
                auto s = axis_param(v, start.position, axis(start, active), m);
                if (!s) return x;
                double ds = *s - grab_s;
                if (snap) ds = std::round(ds / move_step) * move_step;
                delta = DVec3(axis(start, active)) * ds;
                readout = float(ds);
            }
            x.position = start.position + delta;
        } else if (tool == Tool::Rotate) {
            const Vec3 a = axis(start, active);
            float angle = 0;
            if (ring_plane) {
                auto h = plane_hit(v, start.position, a, m);
                if (!h) return x;
                const Vec3 v0 = Vec3(grab_hit - start.position), v1 = Vec3(*h - start.position);
                angle = std::atan2(dot(cross(v0, v1), a), dot(v0, v1));
            } else {
                angle = ((m.x - grab_mouse.x) * ring_tangent.x + (m.y - grab_mouse.y) * ring_tangent.y) / ring_px_per_rad;
            }
            if (snap) { const float step = rotate_step_deg * kPi / 180.f; angle = std::round(angle / step) * step; }
            readout = angle * 180.f / kPi;
            x.rotation = (Quat::axis_angle(a, angle) * start.rotation).normalized();
        } else if (tool == Tool::Scale) {
            float factor = 1.f;
            if (active == kCentre) factor = std::pow(2.f, (m.x - grab_mouse.x) / size_px);
            else {
                auto s = axis_param(v, start.position, axis(start, active), m);
                if (!s) return x;
                factor = float(*s / grab_s);
            }
            float scale = std::clamp(start.scale * factor, 0.01f, 100.f);
            if (snap) scale = std::max(scale_step, std::round(scale / scale_step) * scale_step);
            readout = scale / start.scale;
            x.scale = scale;
        }
        return x;
    }
    void end() { active = kNoHandle; }

    // Drawn on the background list so docked panels stay on top.
    void draw_at(ImDrawList* dl, const View& v, const Xform& x) const {
        if (!editing()) return;
        ImVec2 c;
        if (!v.project(x.position, c)) return;
        const float len = active != kNoHandle ? length_m : length(v, x);
        const ImU32 colours[3] = {IM_COL32(232, 72, 72, 255), IM_COL32(96, 205, 96, 255), IM_COL32(82, 140, 245, 255)};
        const ImU32 hot = IM_COL32(255, 214, 64, 255);
        auto colour = [&](int k) { return (active == k || (active == kNoHandle && hovered == k)) ? hot : colours[k]; };
        if (tool == Tool::Rotate) {
            std::vector<ImVec2> pts;
            std::vector<bool> ok;
            for (int k = 0; k < 3; ++k) {
                ring_points(v, x, k, len, pts, ok);
                const float thick = (active == k || hovered == k) ? 3.5f : 2.f;
                for (std::size_t i = 1; i < pts.size(); ++i)
                    if (ok[i] && ok[i - 1]) dl->AddLine(pts[i - 1], pts[i], colour(k), thick);
            }
        } else {
            for (int k = 0; k < 3; ++k) {
                if (!axis_usable(v, x, k)) continue;
                ImVec2 a, b;
                if (!v.project(x.position + DVec3(axis(x, k) * (len * .2f)), a) || !v.project(x.position + DVec3(axis(x, k) * len), b))
                    continue;
                const float thick = (active == k || hovered == k) ? 4.f : 2.5f;
                dl->AddLine(a, b, colour(k), thick);
                const float dx = b.x - a.x, dy = b.y - a.y, l = std::max(1e-3f, std::hypot(dx, dy));
                const ImVec2 n{-dy / l * 6.f, dx / l * 6.f}, back{b.x - dx / l * 14.f, b.y - dy / l * 14.f};
                if (tool == Tool::Move) dl->AddTriangleFilled(b, {back.x + n.x, back.y + n.y}, {back.x - n.x, back.y - n.y}, colour(k));
                else dl->AddRectFilled({b.x - 6, b.y - 6}, {b.x + 6, b.y + 6}, colour(k));
            }
            const ImU32 cc = (active == kCentre || (active == kNoHandle && hovered == kCentre)) ? hot : IM_COL32(240, 240, 240, 230);
            dl->AddRect({c.x - 7, c.y - 7}, {c.x + 7, c.y + 7}, cc, 0, 0, 2.f);
        }
        if (active != kNoHandle) {
            char text[64];
            if (tool == Tool::Move) std::snprintf(text, sizeof text, "%+.2f m", readout);
            else if (tool == Tool::Rotate) std::snprintf(text, sizeof text, "%+.1f deg", readout);
            else std::snprintf(text, sizeof text, "x%.3f", readout);
            const ImVec2 m = ImGui::GetMousePos();
            dl->AddRectFilled({m.x + 14, m.y + 10}, {m.x + 104, m.y + 30}, IM_COL32(15, 18, 24, 220), 3);
            dl->AddText({m.x + 20, m.y + 13}, IM_COL32(255, 255, 255, 255), text);
        }
    }
};

}  // namespace bm::studio
