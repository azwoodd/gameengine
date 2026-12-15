#include "Water.hpp"

#include <algorithm>

namespace bm {

std::vector<std::uint32_t> triangulate_polygon(const std::vector<std::array<double, 2>>& poly) {
    std::vector<std::uint32_t> out;
    size_t n = poly.size();
    if (n < 3) return out;
    double area = 0;
    for (size_t i = 0, j = n - 1; i < n; j = i++) area += poly[j][0] * poly[i][1] - poly[i][0] * poly[j][1];
    std::vector<std::uint32_t> idx(n);
    for (size_t i = 0; i < n; ++i) idx[i] = std::uint32_t(area > 0 ? i : n - 1 - i);  // make counter-clockwise in (x, z)
    auto cross2 = [&](std::uint32_t a, std::uint32_t b, std::uint32_t c) {
        return (poly[b][0] - poly[a][0]) * (poly[c][1] - poly[a][1]) - (poly[b][1] - poly[a][1]) * (poly[c][0] - poly[a][0]);
    };
    auto inside = [&](std::uint32_t a, std::uint32_t b, std::uint32_t c, std::uint32_t p) {
        return cross2(a, b, p) >= 0 && cross2(b, c, p) >= 0 && cross2(c, a, p) >= 0;
    };
    size_t guard = 0;
    while (idx.size() > 3 && guard++ < n * n) {
        bool clipped = false;
        for (size_t i = 0; i < idx.size(); ++i) {
            std::uint32_t a = idx[(i + idx.size() - 1) % idx.size()], b = idx[i], c = idx[(i + 1) % idx.size()];
            if (cross2(a, b, c) <= 1e-12) continue;  // reflex or degenerate
            bool ear = true;
            for (auto p : idx)
                if (p != a && p != b && p != c && inside(a, b, c, p)) { ear = false; break; }
            if (!ear) continue;
            out.insert(out.end(), {a, b, c});
            idx.erase(idx.begin() + std::ptrdiff_t(i));
            clipped = true;
            break;
        }
        if (!clipped) break;  // self-intersecting input: stop rather than loop
    }
    if (idx.size() == 3) out.insert(out.end(), {idx[0], idx[1], idx[2]});
    return out;
}

void WaterSystem::set_revision(const Revision* rev, Renderer* renderer) {
    rev_ = rev;
    meshes_.clear();
    if (!rev || !renderer) return;
    if (!material_) {
        const float color[4] = {0.05f, 0.11f, 0.10f, 0.82f};  // murky canal green
        material_ = renderer->create_water_material(color);
    }
    for (const auto& w : rev->water) {
        MeshData m;
        // Vertices relative to the first polygon point to keep float precision.
        double ox = w.polygon[0][0], oz = w.polygon[0][1];
        for (const auto& p : w.polygon) {
            MeshVertex v{};
            v.px = float(p[0] - ox);
            v.py = 0;
            v.pz = float(p[1] - oz);
            v.ny = 1;
            v.tx = 1;
            v.tw = 1;
            v.u = float(p[0]);
            v.v = float(p[1]);
            m.vertices.push_back(v);
            m.bounds.add({v.px, v.py, v.pz});
        }
        auto tris = triangulate_polygon(w.polygon);
        if (tris.empty()) continue;
        // Triangles are CCW in (x, z); seen from above (+Y) with -Z north they must be CW on screen,
        // which the water pipeline does not cull anyway.
        m.indices = tris;
        m.material_slots = {0};
        m.lods = {MeshLod{0, {IndexRange{0, std::uint32_t(tris.size())}}}};
        m.radius = length(m.bounds.extent());
        meshes_.push_back(renderer->create_mesh(m, "water " + w.id.substr(0, 8)));
    }
}

WaterSample WaterSystem::query(double x, double z) const {
    if (landscape) return landscape(x,z);
    WaterSample s;
    if (!rev_) return s;
    for (const auto& w : rev_->water) {
        if (w.contains(x, z)) {
            s.body = &w;
            s.surface_y = w.surface_y;
            s.bottom_y = w.bottom_y;
            return s;
        }
    }
    return s;
}

double WaterSystem::submersion(const DVec3& p) const {
    auto s = query(p.x, p.z);
    return s ? std::max(0.0, s.surface_y - p.y) : 0.0;
}

const DVec3* WaterSystem::nearest_exit(const DVec3& p, double max_dist) const {
    const DVec3* best = nullptr;
    double bd = max_dist;
    if (!rev_) return nullptr;
    for (const auto& w : rev_->water)
        for (const auto& e : w.exits) {
            double d = std::hypot(e.x - p.x, e.z - p.z);
            if (d < bd) { bd = d; best = &e; }
        }
    return best;
}

void WaterSystem::render(Renderer& r, const Camera& cam) const {
    if (!rev_ || !material_) return;
    size_t mi = 0;
    for (const auto& w : rev_->water) {
        if (mi >= meshes_.size()) break;
        const auto& mesh = meshes_[mi++];
        DVec3 origin{w.polygon[0][0], w.surface_y, w.polygon[0][1]};
        DVec3 t = origin - cam.position;
        float rows[12] = {1, 0, 0, float(t.x), 0, 1, 0, float(t.y), 0, 0, 1, float(t.z)};
        // Ripple coordinates: camera world XZ modulo a large period keeps noise continuous and precise.
        float extra[4] = {float(std::fmod(cam.position.x, 1024.0)), float(std::fmod(cam.position.z, 1024.0)), 0, 0};
        r.submit_water(mesh.get(), material_.get(), rows, extra);
    }
}

}  // namespace bm
