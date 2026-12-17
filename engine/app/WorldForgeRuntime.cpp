#include "app/WorldForgeRuntime.hpp"
#include "app/WorldForgePack.hpp"
#include "app/Vista.hpp"
#include "app/WorldForgeNature.hpp"
#include "app/Expedition.hpp"
#include "app/EarthMesh.hpp"
#include <atomic>

#include "core/Core.hpp"
#include "forge/geo/Geodesy.hpp"
#include "forge/runtime/BrushStroke.hpp"
#include "forge/runtime/EditJournal.hpp"
#include "forge/runtime/TileStreamer.hpp"

#include <SDL3/SDL.h>
#include <imgui.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <sstream>
#include <unordered_map>
#include <utility>

namespace bm {

namespace {

using json = nlohmann::json;
using Clock = std::chrono::steady_clock;
constexpr std::uint64_t kTerrainUserTag = 0x5746ull << 48;  // "WF": never equal to World's placement tag

double ms_between(Clock::time_point a, Clock::time_point b) { return std::chrono::duration<double, std::milli>(b - a).count(); }
forge::DVec3 F(const DVec3& v) { return {v.x, v.y, v.z}; }
DVec3 B(const forge::DVec3& v) { return {v.x, v.y, v.z}; }

// Percentile summary of a sample list (nearest rank).
json summary(std::vector<double> v) {
    if (v.empty()) return json{{"n", 0}};
    std::sort(v.begin(), v.end());
    auto q = [&](double p) { return v[std::min(v.size() - 1, size_t(p * double(v.size() - 1) + 0.5))]; };
    double sum = 0;
    for (double x : v) sum += x;
    return json{{"n", v.size()}, {"mean", sum / double(v.size())}, {"p50", q(0.5)}, {"p95", q(0.95)}, {"max", v.back()}};
}

const char* kind_name(forge::BrushKind k) {
    switch (k) {
        case forge::BrushKind::Raise: return "raise";
        case forge::BrushKind::Lower: return "lower";
        case forge::BrushKind::Flatten: return "flatten";
        case forge::BrushKind::Smooth: return "smooth";
    }
    return "?";
}
bool parse_kind(const std::string& s, forge::BrushKind& k) {
    if (s == "raise") k = forge::BrushKind::Raise;
    else if (s == "lower") k = forge::BrushKind::Lower;
    else if (s == "flatten") k = forge::BrushKind::Flatten;
    else if (s == "smooth") k = forge::BrushKind::Smooth;
    else return false;
    return true;
}

// Worker-side product for one tile: render vertices and collision shape in the anchor's axes, centred on the
// tile (offset = tile centre in the anchor frame), plus the tile's border samples for the seam check.
struct TilePayload {
    MeshData mesh;
    NatureTile nature;
    ShapeRef shape;
    DVec3 offset;
    double shape_ms = 0;
    std::vector<std::pair<std::uint64_t, DVec3>> border;  // canonical sample key -> rendered position (anchor frame)
};

}  // namespace

struct WorldForgeRuntime::Impl {
    fs::path dir;
    Renderer* renderer = nullptr;
    PhysicsWorld* physics = nullptr;
    json world_json;
    std::uint64_t seed = 0;
    double lat_deg = 20.0, lon_deg = 44.995;
    forge::LocalFrame anchor;
    std::unique_ptr<forge::HeightSource> base;  // synthetic (M1b) or a verified production pack (M2)
    std::string template_digest;
    std::string pack_sha256;                    // empty for synthetic worlds
    std::size_t pack_tiles = 0;
    std::vector<std::string> notices;           // provider attribution carried by the pack
    std::unique_ptr<forge::EditJournal> journal;
    std::unique_ptr<WorldForgeNature> nature;
    std::unique_ptr<Vista> vista;
    std::unique_ptr<Expedition> trip;
    std::atomic<std::shared_ptr<const forge::play::EarthMap>> earth;
    uint64_t earthRevision=0;
    std::unique_ptr<forge::TileStreamer> streamer;
    forge::StreamConfig stream_cfg;
    std::shared_ptr<GpuMaterial> material;
    std::vector<const GpuMaterial*> materials;
    std::FILE* journal_log = nullptr;

    struct LoadedTile {
        forge::Tile tile;
        std::uint64_t version = 0;
        std::shared_ptr<GpuMesh> mesh;
        NatureTile nature;
        std::uint32_t body = 0xffffffffu;
        DVec3 offset;
        std::uint32_t slot = 0;
        std::vector<std::uint64_t> border_keys;
    };
    std::unordered_map<std::uint64_t, LoadedTile> tiles;
    std::uint32_t next_slot = 1;
    // Seam check: canonical border sample key -> (tile key, rendered position) for every loaded tile that
    // has it. Checked after each frame's changes; gaps between tiles that are both up to date are seam
    // defects, gaps involving a tile still waiting for its rebuild are transient (counted separately).
    std::unordered_map<std::uint64_t, std::vector<std::pair<std::uint64_t, DVec3>>> border;
    std::vector<std::uint64_t> touched_border;
    double seam_max_gap_m = 0, seam_transient_max_gap_m = 0;
    std::uint64_t seam_pairs = 0;
    // Edit rebuilds of loaded tiles wait here until every tile still being rebuilt is ready, then all are
    // swapped in the same frame (render and collision together, no cracks between tiles). If rebuilds
    // cannot keep up, they are applied after kStageLimitMs anyway (counted as forced).
    std::unordered_map<std::uint64_t, forge::TileResult> staged;
    Clock::time_point staged_since;
    std::uint64_t staged_groups = 0, forced_groups = 0;
    bool applied_this_frame = false;
    // Ground raised under a walking player: the feet are lifted onto it (main loop applies it).
    std::optional<double> lift_y;
    std::uint64_t player_lifts = 0;

    // Brush state.
    bool brush_mode = false;
    forge::BrushKind kind = forge::BrushKind::Raise;
    float radius = 8.f;
    forge::StrokeCoalescer stroke;
    bool have_hit = false;
    DVec3 hit_point;
    bool prev_keys[8] = {};
    struct ScriptStroke {
        forge::BrushKind kind;
        double x0, z0, x1, z1, seconds, radius, t = 0;
    };
    std::optional<ScriptStroke> script_stroke;
    std::int64_t crash_after = -1;

    // Edits waiting to become visible / collidable: seq -> needed tile versions.
    struct PendingEdit {
        std::int64_t seq;
        Clock::time_point submitted;
        std::map<std::uint64_t, std::uint64_t> need;
        bool visible = false;
    };
    std::vector<PendingEdit> pending_edits;

    // Measurements.
    std::vector<double> build_ms, hook_ms, upload_ms, body_ms, frame_ms, visible_ms, collision_ms, durable_ms;
    std::vector<json> track;  // once a second: resource counts
    double track_next = 0, clock_s = 0;
    std::size_t max_tiles = 0, max_waiting = 0, max_results = 0;
    std::uint64_t gpu_bytes = 0, max_gpu_bytes = 0, uploads = 0, replaced = 0, removed = 0;
    std::int64_t opened_ops = 0;
    std::uint64_t opened_hash = 0;
    double open_ms = 0;
    // Ground under the player, sampled every frame once the player's tile has collision.
    DVec3 focus;
    std::uint64_t ground_samples = 0, ground_holes = 0, below_ground = 0;
    double max_penetration_m = 0;
    json first_hole;  // where and when the first missing ground was seen (diagnostics)

    bool locate(const std::string& spec, forge::DVec3& ecef, std::string& err) const;
    double height_at_ecef(const forge::DVec3& e) const;

    double height_at_local(double x, double z) const;
    forge::BrushOp op_at(forge::BrushKind k, double x, double z, double r, double amount) const;
    bool submit(const forge::BrushOp& op);
    void apply_result(forge::TileResult& r);
    void apply_staged(Clock::time_point now);
    void check_seams();
    void release(std::uint64_t key, bool count_removed);
    void edit_progress(std::uint64_t key, std::uint64_t version);
    void brush_input(const Camera& cam, double dt, bool mouse_captured, bool ui_wants_mouse);
    std::shared_ptr<void> build_payload(const forge::TileMesh& m) const;
};

double WorldForgeRuntime::Impl::height_at_local(double x, double z) const { return height_at_ecef(anchor.to_ecef({x, 0, z})); }

// Location specs for route actions: "xz:X,Z" (anchor frame), "geo:LAT,LON" (degrees), "corner:X,Z" (the chunk
// tile corner nearest that point: 4 tiles meet there), "player" (the focus position).
bool WorldForgeRuntime::Impl::locate(const std::string& spec, forge::DVec3& ecef, std::string& err) const {
    double a = 0, b = 0;
    const auto colon = spec.find(':');
    const std::string k = spec.substr(0, colon);
    if (k == "player") {
        ecef = anchor.to_ecef(F(focus));
        return true;
    }
    if (colon == std::string::npos || std::sscanf(spec.c_str() + colon + 1, "%lf,%lf", &a, &b) != 2) {
        err = "bad location " + spec;
        return false;
    }
    if (k == "xz") ecef = anchor.to_ecef({a, 0, b});
    else if (k == "geo") ecef = forge::geodetic_to_ecef({forge::deg2rad(a), forge::deg2rad(b), 0.0});
    else if (k == "corner") {
        const forge::Tile t = forge::tile_at(anchor.to_ecef({a, 0, b}), forge::kChunkLevel);
        double best = 1e300;
        for (int ci = 0; ci < 2; ++ci)
            for (int cj = 0; cj < 2; ++cj) {
                const forge::DVec3 c = forge::lattice_ecef(forge::tile_corner(t, ci, cj, forge::kSampleLevel), 0.0);
                const forge::DVec3 l = anchor.to_local(c);
                const double d = (l.x - a) * (l.x - a) + (l.z - b) * (l.z - b);
                if (d < best) best = d, ecef = c;
            }
    } else {
        err = "bad location " + spec;
        return false;
    }
    return true;
}

double WorldForgeRuntime::Impl::height_at_ecef(const forge::DVec3& e) const {
    // Height of a canonical sample near the point (live edits included), in metres above the ellipsoid. The
    // anchor frame's origin is on the ellipsoid, so this is close to local y (curvature drop ~0.08 m at 1 km).
    const forge::Tile t = forge::tile_at(e, forge::kSampleLevel);
    const forge::CubeInt p = forge::tile_corner(t, 0, 0, forge::kSampleLevel);
    const forge::EditedHeight h(*base, journal->edits());
    return h.height_mm(p) / 1000.0;
}

forge::BrushOp WorldForgeRuntime::Impl::op_at(forge::BrushKind k, double x, double z, double r, double amount) const {
    forge::BrushOp op;
    op.kind = k;
    op.center = anchor.to_ecef({x, 0, z});
    op.radius = r;
    op.amount = amount;
    op.target_h = height_at_local(x, z);
    return op;
}

bool WorldForgeRuntime::Impl::submit(const forge::BrushOp& op) {
    std::vector<forge::Tile> changed;
    const auto t0 = Clock::now();
    const std::int64_t seq = journal->submit(op, &changed);
    if (!seq) return false;
    if (journal_log) {  // expected durable hash per op: used by the crash-recovery check
        std::fprintf(journal_log, "accept %lld %016llx %s r=%.2f a=%.4f\n", (long long)seq, (unsigned long long)journal->live_hash(),
                     kind_name(op.kind), op.radius, op.amount);
        std::fflush(journal_log);
    }
    // Tiles the edit reaches: the changed tiles and any neighbour whose footprint, plus a one-sample halo
    // (normals and shared edge samples), comes within the brush radius. tile_distance is conservative (it
    // uses the tile's half-diagonal), so no affected tile is missed; distant neighbours are not rebuilt.
    const forge::DVec3 c = anchor.to_local(op.center);
    std::vector<forge::Tile> reach;
    std::unordered_map<std::uint64_t, bool> seen;
    for (const auto& t : changed)
        for (int di = -1; di <= 1; ++di)
            for (int dj = -1; dj <= 1; ++dj) {
                forge::Tile n;
                if (!forge::tile_neighbor(t, di, dj, n)) continue;
                const auto key = forge::tile_key(n);
                if (seen.count(key)) continue;
                seen[key] = true;
                if ((di || dj) && streamer->tile_distance(n, c) > op.radius + 3.0) continue;
                reach.push_back(n);
            }
    streamer->invalidate(reach, journal->edits(), false);
    PendingEdit pe{seq, t0, {}, false};
    for (const auto& t : reach) {
        const auto key = forge::tile_key(t);
        if (streamer->wanted(key)) pe.need[key] = streamer->version(key);
    }
    if (!pe.need.empty()) pending_edits.push_back(std::move(pe));
    return true;
}

std::shared_ptr<void> WorldForgeRuntime::Impl::build_payload(const forge::TileMesh& m) const {
    // Tile frame -> anchor frame: local_a = Ra (Rt^T local_t + ot - oa) = M local_t + T.
    const forge::DMat3 M = forge::mul(anchor.rot, forge::transpose(m.frame.rot));
    // Keep the entire ellipsoid height in the double offset on real ground. The mesh's
    // float positions have already rounded this height, so start from canonical doubles.
    const bool baked = !pack_sha256.empty();
    const forge::DVec3 T = baked ? anchor.to_local(m.ecef[m.ecef.size() / 2])
                                 : forge::mul(anchor.rot, m.frame.origin - anchor.origin);
    auto out = std::make_shared<TilePayload>();
    out->offset = B(T);
    const size_t nv = m.positions.size() / 3;
    auto& md = out->mesh;
    md.vertices.resize(nv);
    CollisionData cd;
    cd.kind = CollisionKind::Mesh;
    cd.surface = Surface::Grass;
    cd.vertices.resize(nv);
    float r2 = 0;
    for (size_t i = 0; i < nv; ++i) {
        const forge::DVec3 p = baked ? anchor.to_local(m.ecef[i]) - T
            : forge::mul(M, forge::DVec3{m.positions[3 * i], m.positions[3 * i + 1], m.positions[3 * i + 2]});
        const forge::DVec3 n = forge::mul(M, forge::DVec3{m.normals[3 * i], m.normals[3 * i + 1], m.normals[3 * i + 2]});
        Vec3 pf{float(p.x), float(p.y), float(p.z)}, nf{float(n.x), float(n.y), float(n.z)};
        if (trip) {
            // Mesh and Jolt share this vertex. Leave the source heights (and save keys) intact.
            // Drawdown changes the water column, never the terrain underneath.
            // Worker threads must not read the mutable gameplay ledger here.
            const auto lake=trip->initialBasin(T.x+p.x,T.z+p.z);
            if (lake.depth>0) {
                const double target=lake.surface-lake.depth;
                pf.y-=float(std::clamp(T.y+p.y-target,0.,lake.depth*1.5));
                if (nature && nature->coastDistance(T.x+p.x,T.z+p.z)>0.) {
                    auto bed=[&](double dx,double dz) {
                        const auto q=nature->basin(T.x+p.x+dx,T.z+p.z+dz);
                        return q.surface-q.depth;
                    };
                    nf=normalize(Vec3{float(bed(-.5,0)-bed(.5,0)),1,float(bed(0,-.5)-bed(0,.5))});
                }
            }
        }
        Vec3 tx = normalize(Vec3{1, 0, 0} - nf * nf.x);
        auto& v = md.vertices[i];
        v.px = pf.x; v.py = pf.y; v.pz = pf.z;
        v.nx = nf.x; v.ny = nf.y; v.nz = nf.z;
        v.tx = tx.x; v.ty = tx.y; v.tz = tx.z; v.tw = 1.f;
        v.u = m.uvs[2 * i] * 16.f;
        v.v = m.uvs[2 * i + 1] * 16.f;
        md.bounds.add(pf);
        r2 = std::max(r2, dot(pf, pf));
        cd.vertices[i] = pf;
    }
    md.indices = m.indices;
    md.material_slots = {0};
    md.lods = {MeshLod{0.f, {IndexRange{0, std::uint32_t(m.indices.size())}}}};
    md.radius = std::sqrt(r2);
    if (nature) nature->scatter(out->nature, md, out->offset, forge::tile_key(m.tile));
    if (trip) trip->scatter(out->nature,out->offset,m.tile);
    if (auto snapshot=earth.load()) {
        deformEarth(md,out->offset,*snapshot);
        cd.vertices.resize(md.vertices.size());
        for (size_t i=nv;i<md.vertices.size();++i) {
            const auto& v=md.vertices[i];
            cd.vertices[i]={v.px,v.py,v.pz};
        }
    }
    cd.indices = md.indices;
    cd.bounds = md.bounds;
    const auto t0 = Clock::now();
    out->shape = PhysicsWorld::build_shape(cd);
    out->shape_ms = ms_between(t0, Clock::now());
    // Border samples, as they will be rendered (double offset + float vertex).
    const int n = forge::kChunkSamples;
    for (int j = 0; j < n; ++j)
        for (int i = 0; i < n; ++i) {
            if (i != 0 && j != 0 && i != n - 1 && j != n - 1) continue;
            const size_t k = size_t(j) * n + i;
            const auto& v = md.vertices[k];
            out->border.push_back({m.sample_keys[k], out->offset + DVec3{v.px, v.py, v.pz}});
        }
    return out;
}

void WorldForgeRuntime::Impl::edit_progress(std::uint64_t key, std::uint64_t version) {
    const auto now = Clock::now();
    for (auto it = pending_edits.begin(); it != pending_edits.end();) {
        auto f = it->need.find(key);
        if (f != it->need.end() && version >= f->second) it->need.erase(f);
        else if (f != it->need.end() && !streamer->wanted(key)) it->need.erase(f);
        if (it->need.empty()) {
            // GPU mesh and body of every affected tile are swapped in the same frame step: the edit is
            // visible (from the next presented frame) and collidable (from the next physics step).
            visible_ms.push_back(ms_between(it->submitted, now));
            collision_ms.push_back(ms_between(it->submitted, now));
            it = pending_edits.erase(it);
        } else {
            ++it;
        }
    }
}

void WorldForgeRuntime::Impl::release(std::uint64_t key, bool count_removed) {
    auto it = tiles.find(key);
    if (it == tiles.end()) return;
    if (trip) trip->detach(key);
    if (it->second.body != 0xffffffffu) physics->remove(it->second.body);
    if (it->second.mesh) gpu_bytes -= it->second.mesh->bytes;
    for (auto k : it->second.border_keys) {
        auto b = border.find(k);
        if (b == border.end()) continue;
        auto& v = b->second;
        v.erase(std::remove_if(v.begin(), v.end(), [&](const auto& e) { return e.first == key; }), v.end());
        if (v.empty()) border.erase(b);
    }
    tiles.erase(it);
    if (count_removed) ++removed;
}

void WorldForgeRuntime::Impl::apply_result(forge::TileResult& r) {
    auto* p = static_cast<TilePayload*>(r.payload.get());
    if (!p || !p->shape) return;
    build_ms.push_back(r.build_ms);
    hook_ms.push_back(r.hook_ms);
    LoadedTile nt;
    nt.tile = r.tile;
    nt.version = r.version;
    nt.offset = p->offset;
    nt.nature = std::move(p->nature);
    auto t0 = Clock::now();
    if (renderer) {
        nt.mesh = renderer->create_mesh(p->mesh, format("wf_tile_%llx", (unsigned long long)r.key));
        gpu_bytes += nt.mesh->bytes;
    }
    auto t1 = Clock::now();
    auto old = tiles.find(r.key);
    nt.slot = old != tiles.end() ? old->second.slot : next_slot++;
    // Add the new body before removing the old one: there is never a moment without ground (both happen
    // between physics steps anyway).
    nt.body = physics->add_static(p->shape, p->offset, Quat{}, surface_friction(Surface::Grass), kTerrainUserTag | nt.slot);
    auto t2 = Clock::now();
    upload_ms.push_back(ms_between(t0, t1));
    body_ms.push_back(ms_between(t1, t2));
    if (old != tiles.end()) {
        ++replaced;
        release(r.key, false);
    }
    for (const auto& [k, pos] : p->border) {
        border[k].push_back({r.key, pos});
        nt.border_keys.push_back(k);
        touched_border.push_back(k);
    }
    if (trip) trip->attach(r.key,nt.nature,nt.offset);
    tiles[r.key] = std::move(nt);
    ++uploads;
    applied_this_frame = true;
    max_gpu_bytes = std::max(max_gpu_bytes, gpu_bytes);
    max_tiles = std::max(max_tiles, tiles.size());
    edit_progress(r.key, r.version);
}

// Applies the staged edit rebuilds together once no loaded tile is still waiting for one (or after
// kStageLimitMs, so continuous editing beyond the rebuild rate still shows progress).
void WorldForgeRuntime::Impl::apply_staged(Clock::time_point now) {
    constexpr double kStageLimitMs = 250.0;
    if (staged.empty()) return;
    bool ready = true;
    for (const auto& [k, t] : tiles) {
        const std::uint64_t v = streamer->version(k);
        if (v <= t.version) continue;
        auto s = staged.find(k);
        if (s == staged.end() || s->second.version != v) {
            ready = false;
            break;
        }
    }
    const bool forced = !trip && !ready && ms_between(staged_since, now) > kStageLimitMs;
    if (!ready && !forced) return;
    for (auto& [k, r] : staged) apply_result(r);
    staged.clear();
    ++staged_groups;
    if (forced) ++forced_groups;
}

void WorldForgeRuntime::Impl::check_seams() {
    std::sort(touched_border.begin(), touched_border.end());
    touched_border.erase(std::unique(touched_border.begin(), touched_border.end()), touched_border.end());
    for (auto k : touched_border) {
        auto b = border.find(k);
        if (b == border.end() || b->second.size() < 2) continue;
        const auto& v = b->second;
        bool current = true;
        for (const auto& [tk, pos] : v) {
            auto t = tiles.find(tk);
            current = current && t != tiles.end() && t->second.version == streamer->version(tk);
        }
        double gap = 0;
        for (size_t i = 1; i < v.size(); ++i) gap = std::max(gap, length(v[i].second - v[0].second));
        seam_pairs += v.size() - 1;
        if (current) seam_max_gap_m = std::max(seam_max_gap_m, gap);
        else seam_transient_max_gap_m = std::max(seam_transient_max_gap_m, gap);
    }
    touched_border.clear();
}
void WorldForgeRuntime::Impl::brush_input(const Camera& cam, double dt, bool mouse_captured, bool ui_wants_mouse) {
    // Keys (read directly so the game's input mapping is untouched): B brush on/off, 1-4 kind, [ ] radius.
    const bool* keys = SDL_GetKeyboardState(nullptr);
    const SDL_Scancode sc[7] = {SDL_SCANCODE_B, SDL_SCANCODE_1, SDL_SCANCODE_2, SDL_SCANCODE_3, SDL_SCANCODE_4,
                                SDL_SCANCODE_LEFTBRACKET, SDL_SCANCODE_RIGHTBRACKET};
    bool now[7];
    const bool typing = ImGui::GetCurrentContext() && ImGui::GetIO().WantCaptureKeyboard;
    for (int i = 0; i < 7; ++i) now[i] = keys && !typing && keys[sc[i]];
    auto pressed = [&](int i) { return now[i] && !prev_keys[i]; };
    if (pressed(0)) brush_mode = !brush_mode;
    if (pressed(1)) kind = forge::BrushKind::Raise;
    if (pressed(2)) kind = forge::BrushKind::Lower;
    if (pressed(3)) kind = forge::BrushKind::Flatten;
    if (pressed(4)) kind = forge::BrushKind::Smooth;
    if (now[5]) radius = std::max(2.f, radius - float(dt) * 8.f);
    if (now[6]) radius = std::min(40.f, radius + float(dt) * 8.f);
    for (int i = 0; i < 7; ++i) prev_keys[i] = now[i];

    // Aim: the screen centre while the mouse is captured, else the cursor.
    Vec3 dir = normalize(cam.forward);
    float mx = 0, my = 0;
    const SDL_MouseButtonFlags buttons = SDL_GetMouseState(&mx, &my);
    if (!mouse_captured && renderer && ImGui::GetCurrentContext()) {
        const auto& io = ImGui::GetIO();
        const float w = io.DisplaySize.x, h = io.DisplaySize.y;
        if (w > 0 && h > 0) {
            const Vec3 f = normalize(cam.forward), r = normalize(cross(f, cam.up)), u = cross(r, f);
            const float th = std::tan(cam.fov_y * 0.5f), aspect = w / h;
            const float sx = (2.f * io.MousePos.x / w - 1.f) * th * aspect, sy = (1.f - 2.f * io.MousePos.y / h) * th;
            dir = normalize(f + r * sx + u * sy);
        }
    }
    RayHit hit;
    have_hit = brush_mode && physics->raycast(cam.position, dir * 400.f, hit, false) &&
               (hit.user & ~0xffffffffull) == kTerrainUserTag;
    if (have_hit) hit_point = hit.point;
    const bool held = brush_mode && have_hit && (buttons & SDL_BUTTON_LMASK) && !(ui_wants_mouse && !mouse_captured);

    forge::StrokeInput in;
    in.held = held;
    in.valid = have_hit;
    in.kind = kind;
    in.radius = radius;
    if (have_hit) {
        in.center = anchor.to_ecef(F(hit_point));
        in.surface_h = forge::ecef_to_geodetic(in.center).h;
    }
    if (script_stroke) {  // a scripted stroke drives the same coalescer as the mouse
        auto& s = *script_stroke;
        s.t += dt;
        const double u = std::min(1.0, s.t / s.seconds);
        const double x = s.x0 + (s.x1 - s.x0) * u, z = s.z0 + (s.z1 - s.z0) * u;
        in.held = s.t <= s.seconds;
        in.valid = true;
        in.kind = s.kind;
        in.radius = s.radius;
        in.center = anchor.to_ecef({x, 0, z});
        in.surface_h = height_at_local(x, z);
        if (!in.held && !stroke.active()) script_stroke.reset();
    }
    if (auto op = stroke.update(dt, in, journal->can_accept())) submit(*op);
}

std::unique_ptr<WorldForgeRuntime> WorldForgeRuntime::open(const fs::path& dir, Renderer* renderer, PhysicsWorld& physics,
                                                           std::string& err) {
    std::unique_ptr<WorldForgeRuntime> w(new WorldForgeRuntime());
    w->d_ = std::make_unique<Impl>();
    auto& d = *w->d_;
    d.dir = dir;
    d.renderer = renderer;
    d.physics = &physics;
    std::error_code ec;
    for (const char* sub : {"saves", "cache", "config", "logs"}) fs::create_directories(dir / sub, ec);
    const fs::path wj = dir / "world.json";
    if (!fs::exists(wj)) {  // a new synthetic world (no real geography): fixed seed and anchor near a cube-face edge
        json j = {{"format", "worldforge-world"}, {"version", 1}, {"name", "synthetic-m1b"},
                  {"note", "SYNTHETIC terrain for M1b; not real geography"},
                  {"terrain", {{"generator", forge::SyntheticHeight::kGenerator}, {"major", forge::SyntheticHeight::kMajor},
                               {"minor", forge::SyntheticHeight::kMinor}, {"seed", "0x57414c4b53454544"}}},
                  {"anchor", {{"lat_deg", 20.0}, {"lon_deg", 44.995}}},
                  {"save", "saves/world.wfsave"}};
        std::ofstream(wj, std::ios::binary) << j.dump(2);
        BM_INFO("worldforge: created %s", wj.string().c_str());
    }
    forge::StoreConfig sc;
    try {
        d.world_json = json::parse(read_text(wj, 1 << 20));
        if (d.world_json.value("format", "") != "worldforge-world") throw std::runtime_error("not a worldforge-world file");
        // Synthetic worlds keep their M1b identity exactly. Baked worlds load only a pinned production pack.
        const bool trip = d.world_json.value("expedition",0)==1;
        const bool grid = trip && d.world_json.at("terrain").at("generator")=="terrain.expedition";
        WorldTerrain terrain = grid ? expedition_terrain(d.world_json,dir) : open_world_terrain(d.world_json, dir);
        d.seed = terrain.seed;
        d.base = std::move(terrain.base);
        d.template_digest = terrain.template_digest;
        d.pack_sha256 = terrain.pack_manifest_sha256;
        d.pack_tiles = terrain.pack_tiles;
        d.notices = std::move(terrain.notices);
        sc.template_digest = terrain.template_digest;
        sc.generators = std::move(terrain.generators);
        d.lat_deg = d.world_json.at("anchor").at("lat_deg").get<double>();
        d.lon_deg = d.world_json.at("anchor").at("lon_deg").get<double>();
        if (d.world_json.contains("nature")) {
            d.nature = std::make_unique<WorldForgeNature>(renderer,dir,d.world_json.at("nature").get<std::string>(),
                                                         d.pack_sha256,d.lat_deg,d.lon_deg,grid ? d.base.get() : nullptr);
            BM_INFO("worldforge: nature enabled, CC0 surfaces from Poly Haven");
        }
        if (trip) {
            require(d.nature && !d.pack_sha256.empty() && d.world_json.at("save")=="saves/world.wfsave","missing expedition data");
            auto frame = forge::LocalFrame::at_geodetic(forge::deg2rad(d.lat_deg),forge::deg2rad(d.lon_deg),0);
            auto surveys=std::make_unique<SurveyGrid>(std::move(d.base),frame,dir,d.lat_deg,d.lon_deg,!grid);
            d.nature->surveys=surveys.get();
            d.stream_cfg.source_ready=[s=surveys.get()](const forge::Tile& tile){return s->ready(tile);};
            d.base=std::move(surveys);
            d.vista=std::make_unique<Vista>(renderer,dir,d.lat_deg,d.lon_deg);
            d.trip = std::make_unique<Expedition>(physics,renderer,*d.nature,*d.base,frame,d.seed,dir,d.world_json);
        }
    } catch (const std::exception& e) {
        err = "world.json: " + std::string(e.what());
        return nullptr;
    }
    if (!d.pack_sha256.empty()) {
        BM_INFO("worldforge: terrain pack %s (%zu tiles)", d.pack_sha256.c_str(), d.pack_tiles);
        for (const auto& n : d.notices) BM_INFO("worldforge: notice: %s", n.c_str());
    }
    d.anchor = forge::LocalFrame::at_geodetic(forge::deg2rad(d.lat_deg), forge::deg2rad(d.lon_deg), 0.0);
    sc.world_seed = d.seed;
    const auto t0 = Clock::now();
    d.journal = forge::EditJournal::open(dir / d.world_json.value("save", std::string("saves/world.wfsave")), sc, *d.base, 64, err);
    if (!d.journal) {
        err = "save: " + err;
        return nullptr;
    }
    d.open_ms = ms_between(t0, Clock::now());
    const auto js = d.journal->stats();
    d.opened_ops = js.committed;
    d.opened_hash = d.journal->live_hash();
    d.journal_log = std::fopen((dir / "logs" / "journal.log").string().c_str(), "ab");
    if (d.journal_log) {
        std::fprintf(d.journal_log, "open %lld %016llx\n", (long long)d.opened_ops, (unsigned long long)d.opened_hash);
        std::fflush(d.journal_log);
    }
    BM_INFO("worldforge: save opened in %.1f ms: %lld ops, state %016llx", d.open_ms, (long long)d.opened_ops,
            (unsigned long long)d.opened_hash);
    d.stream_cfg.load_radius = 600;
    d.stream_cfg.collision_radius = 220;
    d.stream_cfg.unload_margin = 80;
    d.stream_cfg.workers = 2;
    d.stream_cfg.max_queued = 8;
    d.stream_cfg.max_results = 8;
    Impl* self = &d;
    d.streamer = std::make_unique<forge::TileStreamer>(*d.base, d.anchor, d.stream_cfg,
                                                       [self](const forge::TileMesh& m) { return self->build_payload(m); });
    if (renderer && d.nature) {
        d.material = d.nature->terrain;
        d.materials = {d.material.get()};
    } else if (renderer) {
        MaterialDef def;
        def.name = "worldforge_terrain";
        def.base_color[0] = 0.36f; def.base_color[1] = 0.42f; def.base_color[2] = 0.25f; def.base_color[3] = 1.f;
        def.roughness = 0.92f;
        def.surface = Surface::Grass;
        def.variation[0][0] = 0.45f;  // macro tone variation so slopes and distances read without textures
        def.variation[0][3] = 0.25f;  // fine detail
        def.variation[1][0] = 1.f / 35.f;
        def.variation[1][1] = 7.f;
        d.material = renderer->create_material(def, nullptr, nullptr, nullptr);
        d.materials = {d.material.get()};
    }
    return w;
}

WorldForgeRuntime::~WorldForgeRuntime() { shutdown(); }

bool WorldForgeRuntime::remember(const DVec3& pos,float yaw) const {
    if (!d_->trip || !collision_ready(pos,5.f) || !d_->nature->surveys->ready(pos.x,pos.z,260)
        || d_->trip->basin(pos.x,pos.z).depth>.15) return false;
    try {
        auto record=json{{"terrain",d_->template_digest},{"x",pos.x},{"z",pos.z},{"yaw",yaw}}.dump();
        write_file_atomic(d_->dir/"saves"/"last-walk.json",ByteSpan(reinterpret_cast<const uint8_t*>(record.data()),record.size()));
        return true;
    } catch(const std::exception& e) { BM_WARN("survey: could not record last walk: %s",e.what()); return false; }
}

std::shared_ptr<Revision> WorldForgeRuntime::make_revision(bool resume) const {
    auto r = std::make_shared<Revision>();
    r->digest = d_->nature ? "worldforge-loweswater-nature" : "worldforge-" + d_->world_json.value("name", std::string("world"));
    r->version = 2;
    r->world = r->digest;
    const double h = d_->height_at_local(0, 0);
    r->spawns.push_back({"worldforge_spawn", DVec3{0, h + 1.0, 0}, d_->nature ? 32.f : 90.f});
    if (resume && d_->trip) try {
        auto path=d_->dir/"saves"/"last-walk.json";
        if (fs::is_regular_file(path)) {
            auto doc=json::parse(read_text(path,2048));
            double x=doc.at("x"),z=doc.at("z"),yaw=doc.at("yaw");
            if(doc.at("terrain")==d_->template_digest && std::hypot(x,z)<1e6 && std::abs(yaw)<1e6 &&
               d_->nature->surveys->ready(x,z,260) && d_->trip->basin(x,z).depth<=.15) {
                auto tile=forge::tile_at(d_->anchor.to_ecef({x,0,z}),forge::kSampleLevel);
                auto corner=forge::tile_corner(tile,0,0,forge::kSampleLevel);
                double y=d_->anchor.to_local(forge::lattice_ecef(corner,d_->height_at_local(x,z))).y;
                r->spawns[0].position={x,y+1,z};
                r->spawns[0].yaw_deg=float(yaw*180/forge::kPi);
                BM_INFO("survey: resuming last walk %.2f %.2f",x,z);
            }
        }
    } catch(const std::exception& e) { BM_WARN("survey: using original pin: %s",e.what()); }
    // A second, unreachable reference point lowers Game's kill plane (lowest spawn - 100 m) well below any
    // terrain in the M1b area, which spans several hundred metres of relief.
    r->spawns.push_back({"worldforge_kill_plane_reference", DVec3{0, d_->trip ? -12000. : h - 2000.0, 0}, 0.f});
    return r;
}

bool WorldForgeRuntime::collision_ready(const DVec3& p, float radius) const {
    const auto& d = *d_;
    const forge::Tile c = forge::tile_at(d.anchor.to_ecef(F(p)), forge::kChunkLevel);
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj) {
            forge::Tile t;
            if (!forge::tile_neighbor(c, di, dj, t)) continue;
            if (!(di == 0 && dj == 0) && d.streamer->tile_distance(t, F(p)) > radius) continue;
            auto it = d.tiles.find(forge::tile_key(t));
            if (it == d.tiles.end() || it->second.body == 0xffffffffu) return false;
        }
    return true;
}

void WorldForgeRuntime::update(const DVec3& focus, const Camera& cam, double frame_dt, bool mouse_captured, bool ui_wants_mouse,
                               std::optional<DVec3> feet_on_foot) {
    auto& d = *d_;
    const auto t0 = Clock::now();
    d.clock_s += frame_dt;
    if (d.trip && d.earthRevision!=d.trip->terrainState().earth_revision) {
        const auto& state=d.trip->terrainState();
        auto previous=d.earth.exchange(std::make_shared<const forge::play::EarthMap>(state.earth));
        d.earthRevision=state.earth_revision;
        std::map<uint64_t,forge::Tile> dirty;
        for (const auto& [key,col]:state.earth) {
            if (previous && forge::play::earth_steps(*previous,key.first,key.second)==col.steps()) continue;
            forge::DVec3 pt{key.first*.25,0,key.second*.25};
            auto tile=forge::tile_at(d.anchor.to_ecef(pt),forge::kChunkLevel);
            for (int i=-1;i<=1;++i) for (int j=-1;j<=1;++j) {
                forge::Tile t;
                if (forge::tile_neighbor(tile,i,j,t) && d.streamer->tile_distance(t,pt)<3.)
                    dirty[forge::tile_key(t)]=t;
            }
        }
        std::vector<forge::Tile> reach;
        for (auto& [_,t]:dirty) reach.push_back(t);
        if (!reach.empty()) {
            d.streamer->invalidate(reach,d.journal->edits(),false);
            Impl::PendingEdit pending{0,t0,{},false};
            for (auto& [k,t]:dirty) if (d.streamer->wanted(k)) {
                d.staged.erase(k);
                pending.need[k]=d.streamer->version(k);
            }
            if (!pending.need.empty()) d.pending_edits.push_back(std::move(pending));
        }
    }
    if (!d.trip) d.brush_input(cam, frame_dt, mouse_captured, ui_wants_mouse);
    if (d.vista) d.vista->update(focus);
    if (d.trip) d.nature->surveys->predict(F(d.trip->surveyTarget(focus)),frame_dt);
    d.streamer->update(F(focus), d.journal->edits(),d.trip?d.nature->surveys->lead():forge::DVec3{});
    for (auto key : d.streamer->take_unloads()) {
        d.staged.erase(key);
        d.release(key, true);
    }
    // Upload budget: a few tiles per frame; more while the player has no ground yet. New tiles are applied
    // at once; rebuilds of loaded tiles (edits) are staged and swapped in groups.
    d.applied_this_frame = false;
    const bool urgent = !collision_ready(focus, 6.f);
    auto results = d.streamer->take_results(urgent ? 16 : 4);
    const auto now = Clock::now();
    for (auto& r : results) {
        if (!d.tiles.count(r.key)) {
            d.apply_result(r);
            continue;
        }
        if (d.staged.empty()) d.staged_since = now;
        auto s = d.staged.find(r.key);
        if (s == d.staged.end() || s->second.version < r.version) d.staged[r.key] = std::move(r);
    }
    d.apply_staged(now);
    d.check_seams();
    // Unloaded tiles cannot finish an edit; drop them from the waiting list.
    for (auto& pe : d.pending_edits)
        for (auto it = pe.need.begin(); it != pe.need.end();)
            it = d.streamer->wanted(it->first) ? std::next(it) : pe.need.erase(it);
    for (auto it = d.pending_edits.begin(); it != d.pending_edits.end();)
        it = it->need.empty() ? d.pending_edits.erase(it) : std::next(it);
    for (double v : d.journal->take_durable_latencies()) d.durable_ms.push_back(v);
    // Terrain never disappears under the player: once the tile under the focus has collision, there must
    // always be ground below it, and the player's feet must not be below it.
    d.focus = feet_on_foot ? *feet_on_foot : focus;
    // Ground raised under the walking player by an edit applied this frame: lift the feet onto it (the
    // character controller does not push itself out of static geometry that changes underneath it).
    if (feet_on_foot && d.applied_this_frame) {
        RayHit h;
        const DVec3 f = *feet_on_foot;
        if (d.physics->raycast(f + DVec3{0, 30.0, 0}, {0, -60.f, 0}, h, false) && (h.user & ~0xffffffffull) == kTerrainUserTag &&
            h.point.y > f.y + 0.01) {
            d.lift_y = h.point.y + 0.02;
            if (++d.player_lifts <= 40)
                BM_INFO("worldforge: lift %llu at t=%.2f (%.2f, %.2f): feet %.3f -> ground %.3f (+%.3f m)",
                        (unsigned long long)d.player_lifts, d.clock_s, f.x, f.z, f.y, h.point.y, h.point.y - f.y);
        }
    }
    if (feet_on_foot && !d.lift_y && collision_ready(*feet_on_foot, 1.f)) {
        const DVec3 f = *feet_on_foot;
        RayHit h;
        ++d.ground_samples;
        if (!d.physics->raycast(f + DVec3{0, 2.0, 0}, {0, -600.f, 0}, h, false)) {
            if (!d.ground_holes) d.first_hole = {{"t", d.clock_s}, {"feet", {f.x, f.y, f.z}}, {"tiles", d.tiles.size()}};
            ++d.ground_holes;
        }
        else if (f.y < h.point.y - 0.01) {
            ++d.below_ground;
            d.max_penetration_m = std::max(d.max_penetration_m, h.point.y - f.y);
        }
    }
    const auto st = d.streamer->stats();
    d.max_waiting = std::max(d.max_waiting, st.waiting);
    d.max_results = std::max(d.max_results, st.results);
    const auto js = d.journal->stats();
    if (d.crash_after >= 0 && js.committed >= d.crash_after) {
        BM_WARN("worldforge: simulated crash after %lld durable ops (%zu pending)", (long long)js.committed, js.queued);
        std::fflush(nullptr);
        std::_Exit(77);  // test hook: no flush, no destructors (pending ops are lost, by design)
    }
    if (d.clock_s >= d.track_next) {
        d.track_next = d.clock_s + 1.0;
        d.track.push_back({{"t", d.clock_s}, {"tiles", d.tiles.size()}, {"wanted", st.wanted}, {"waiting", st.waiting},
                           {"queued", st.queued}, {"in_flight", st.in_flight}, {"results", st.results},
                           {"gpu_bytes", d.gpu_bytes}, {"bodies", d.physics->body_count()},
                           {"journal_queued", js.queued}, {"focus", {focus.x, focus.y, focus.z}}});
    }
    d.frame_ms.push_back(ms_between(t0, Clock::now()));
}

std::optional<double> WorldForgeRuntime::take_player_lift() { return std::exchange(d_->lift_y, std::nullopt); }

float WorldForgeRuntime::far_view() const { return d_->vista && d_->vista->ready() ? Vista::kReach : 0.f; }
bool WorldForgeRuntime::nature_active() const { return d_->nature != nullptr; }
Expedition* WorldForgeRuntime::expedition() const { return d_->trip.get(); }
bool WorldForgeRuntime::brush_active() const { return d_->brush_mode; }

void WorldForgeRuntime::render(Renderer& r, const Camera& cam) {
    auto& d = *d_;
    for (auto& [key, t] : d.tiles) {
        if (!t.mesh) continue;
        DrawInstance di;
        di.mesh = t.mesh.get();
        di.materials = &d.materials;
        if (d.nature) di.extra[3] = -1.f;  // local landscape atmosphere
        DVec3 rel = t.offset - cam.position;
        if (d.trip) {
            if (std::max(std::abs(t.offset.x),std::abs(t.offset.z))>1800) di.extra[2]=1;
            if (auto depth=d.trip->blanket();depth>0) {
                rel.y+=depth;
                auto centre=d.trip->snowCentre();
                di.extra[0]=float(centre.x); di.extra[1]=float(centre.z);
                di.extra[2]+=2;
            }
        }
        const float rows[12] = {1, 0, 0, float(rel.x), 0, 1, 0, float(rel.y), 0, 0, 1, float(rel.z)};
        std::copy(rows, rows + 12, di.rows);
        di.center = Vec3(rel) + t.mesh->bounds.center();
        di.radius = length(t.mesh->bounds.extent());
        di.cast_shadow = true;
        di.visible = cam.frustum.sphere_visible(di.center, di.radius);
        r.submit(di);
        if (d.nature) d.nature->draw(t.nature, r, cam, t.offset);
    }
    if (d.vista) d.vista->draw(r, cam, d.materials);
    if (d.nature) d.nature->lake(r, cam);
    if (d.brush_mode && d.have_hit) {  // brush outline, following the ground
        const std::uint32_t col = d.kind == forge::BrushKind::Raise ? 0xff40ff40u : d.kind == forge::BrushKind::Lower ? 0xff4040ffu
                                : d.kind == forge::BrushKind::Flatten ? 0xffffc040u : 0xffffffffu;
        Vec3 prev{};
        for (int i = 0; i <= 48; ++i) {
            const double a = i * 2.0 * 3.14159265358979 / 48;
            DVec3 p = d.hit_point + DVec3{std::cos(a) * d.radius, 0, std::sin(a) * d.radius};
            RayHit h;
            if (d.physics->raycast(p + DVec3{0, 30, 0}, {0, -80, 0}, h, false)) p.y = h.point.y;
            const Vec3 cur = Vec3(p - cam.position) + Vec3{0, 0.08f, 0};
            if (i) r.line(prev, cur, col);
            prev = cur;
        }
    }
}

void WorldForgeRuntime::draw_ui() {
    auto& d = *d_;
    const auto js = d.journal->stats();
    const auto st = d.streamer->stats();
    ImGui::SetNextWindowPos({12, 44}, ImGuiCond_FirstUseEver);  // below the HUD line
    ImGui::SetNextWindowBgAlpha(0.78f);
    const char* title = d.nature ? "Loweswater | Nature pilot" : d.pack_sha256.empty() ? "WorldForge (M1b)" : "WorldForge (M2)";
    if (ImGui::Begin(title, nullptr, ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoSavedSettings)) {
        ImGui::Checkbox("Terrain brush  [B]", &d.brush_mode);
        int k = int(d.kind) - 1;
        ImGui::RadioButton("Raise [1]", &k, 0); ImGui::SameLine();
        ImGui::RadioButton("Lower [2]", &k, 1); ImGui::SameLine();
        ImGui::RadioButton("Flatten [3]", &k, 2); ImGui::SameLine();
        ImGui::RadioButton("Smooth [4]", &k, 3);
        d.kind = forge::BrushKind(k + 1);
        ImGui::SliderFloat("Radius m  [ ]", &d.radius, 2.f, 40.f, "%.1f");
        ImGui::TextDisabled("Hold the left mouse button on the ground to edit (Tab frees the cursor).");
        ImGui::Separator();
        if (js.failed) ImGui::TextColored({1.f, 0.35f, 0.3f, 1.f}, "SAVE FAILED: %s", js.error.c_str());
        else if (js.queued || d.stroke.active()) ImGui::TextColored({1.f, 0.85f, 0.3f, 1.f}, "Saving: %zu edit(s) pending", js.queued);
        else ImGui::TextColored({0.5f, 1.f, 0.5f, 1.f}, "All edits saved (%lld)", (long long)js.committed);
        ImGui::Text("Edits: accepted %lld, saved %lld, refused %lld", (long long)js.accepted, (long long)js.committed, (long long)js.refused);
        ImGui::Text("Tiles: %zu loaded / %zu wanted, %zu waiting, %zu building", d.tiles.size(), st.wanted, st.waiting, st.queued + st.in_flight);
        ImGui::Text("Terrain GPU %.1f MB, seam gap %.3f mm", d.gpu_bytes / 1048576.0, d.seam_max_gap_m * 1000.0);
        if (!d.visible_ms.empty()) ImGui::Text("Last edit: visible %.0f ms, saved %.0f ms", d.visible_ms.back(), d.durable_ms.empty() ? 0.0 : d.durable_ms.back());
    }
    ImGui::End();
}

bool WorldForgeRuntime::script_action(const std::string& action, double t, json& results, bool& failed) {
    std::istringstream ss(action);
    std::string cmd, what;
    ss >> cmd;
    if (cmd != "wf") return false;
    if (d_->trip) return false;
    ss >> what;
    auto& d = *d_;
    auto expect = [&](bool ok, const json& detail) {
        results.push_back({{"t", t}, {"check", action}, {"pass", ok}, {"detail", detail}});
        if (!ok) failed = true;
        BM_INFO("expect %s: %s %s", action.c_str(), ok ? "PASS" : "FAIL", detail.dump().c_str());
    };
    // Exact canonical sample near a location, in the anchor frame (the vertex both mesh and collision use).
    auto sample_local = [&](const forge::DVec3& e) {
        const forge::CubeInt p = forge::tile_corner(forge::tile_at(e, forge::kSampleLevel), 0, 0, forge::kSampleLevel);
        const forge::EditedHeight eh(*d.base, d.journal->edits());
        return d.anchor.to_local(forge::lattice_ecef(p, eh.height_mm(p) / 1000.0));
    };
    std::string err;
    forge::BrushKind k = forge::BrushKind::Raise;
    forge::DVec3 e;
    if (what == "brush") {  // wf brush KIND LOC RADIUS AMOUNT : one op, as a single click would
        std::string ks, loc;
        double r = 0, a = 0;
        ss >> ks >> loc >> r >> a;
        bool ok = parse_kind(ks, k) && d.locate(loc, e, err) && d.journal->can_accept();
        if (ok) {
            forge::BrushOp op;
            op.kind = k;
            op.center = e;
            op.radius = r;
            op.amount = a;
            op.target_h = d.height_at_ecef(e);
            ok = d.submit(op);
        }
        const auto l = d.anchor.to_local(e);
        expect(ok, {{"accepted", d.journal->stats().accepted}, {"local", {l.x, l.z}}, {"face", forge::tile_at(e, 16).face}, {"error", err}});
    } else if (what == "stroke") {  // wf stroke KIND X0 Z0 X1 Z1 SECONDS RADIUS : held brush moved along a line
        Impl::ScriptStroke s{};
        std::string ks;
        ss >> ks >> s.x0 >> s.z0 >> s.x1 >> s.z1 >> s.seconds >> s.radius;
        if (!parse_kind(ks, s.kind)) expect(false, {{"error", "unknown brush"}});
        else d.script_stroke = s;
    } else if (what == "expect_ground") {  // wf expect_ground LOC TOL : collision surface = canonical sample height
        std::string loc;
        double tol = 0.02;
        ss >> loc >> tol;
        if (!d.locate(loc, e, err)) return expect(false, {{"error", err}}), true;
        const forge::DVec3 l = sample_local(e);
        // The collision surface is probed a few millimetres from the vertex: a vertical ray exactly through a
        // vertex shared by six triangles is not guaranteed to hit in Jolt's ray test (not watertight). The
        // offset changes the expected height by < 1 cm on slopes up to 45 degrees. The exact-vertex ray is
        // reported too.
        RayHit h, hv;
        const bool hit = d.physics->raycast(DVec3{l.x + 0.006, l.y + 50, l.z + 0.004}, {0, -100, 0}, h, false) &&
                         (h.user & ~0xffffffffull) == kTerrainUserTag;
        const bool vhit = d.physics->raycast(DVec3{l.x, l.y + 50, l.z}, {0, -100, 0}, hv, false);
        const double er = hit ? std::abs(h.point.y - l.y) : 1e9;
        const auto tk = forge::tile_key(forge::tile_at(e, forge::kChunkLevel));
        auto lt = d.tiles.find(tk);
        expect(hit && er <= tol, {{"sample", {l.x, l.y, l.z}}, {"hit_y", hit ? h.point.y : 0.0}, {"error_m", er},
                                  {"face", forge::tile_at(e, 16).face}, {"vertex_ray_hit", vhit},
                                  {"vertex_ray_terrain", vhit && (hv.user & ~0xffffffffull) == kTerrainUserTag},
                                  {"vertex_ray_y", vhit ? hv.point.y : 0.0},
                                  {"tile_loaded", lt != d.tiles.end()},
                                  {"tile_version", lt != d.tiles.end() ? lt->second.version : 0},
                                  {"tile_wanted_version", d.streamer->version(tk)}});
    } else if (what == "expect_height_gt") {  // wf expect_height_gt LOC H : the canonical ground there is above H
        std::string loc;
        double hmin = 0;
        ss >> loc >> hmin;
        if (!d.locate(loc, e, err)) return expect(false, {{"error", err}}), true;
        const forge::DVec3 l = sample_local(e);
        expect(l.y > hmin, {{"ground_y", l.y}});
    } else if (what == "expect_player_on_ground") {  // feet within TOL of the ground below them
        double tol = 0.1;
        ss >> tol;
        RayHit h;
        const bool hit = d.physics->raycast(d.focus + DVec3{0, 2.0, 0}, {0, -50.f, 0}, h, false);
        const double gap = hit ? d.focus.y - h.point.y : 1e9;
        expect(hit && gap > -0.01 && gap <= tol, {{"feet_y", d.focus.y}, {"ground_y", hit ? h.point.y : 0.0}, {"gap_m", gap}});
    } else if (what == "expect_face") {  // wf expect_face LOC FACE : the location is on that cube face
        std::string loc;
        int face = -1;
        ss >> loc >> face;
        if (!d.locate(loc, e, err)) return expect(false, {{"error", err}}), true;
        expect(forge::tile_at(e, 16).face == face, {{"face", forge::tile_at(e, 16).face}});
    } else if (what == "expect_saved") {  // wf expect_saved : flush; every accepted op is durable
        const bool ok = d.journal->flush(30, err);
        const auto js = d.journal->stats();
        expect(ok && js.committed == js.accepted && !js.failed,
               {{"accepted", js.accepted}, {"committed", js.committed}, {"error", err},
                {"hash", format("%016llx", (unsigned long long)js.committed_hash)}});
    } else if (what == "expect_ops_ge") {
        std::int64_t n = 0;
        ss >> n;
        expect(d.journal->stats().committed >= n, {{"committed", d.journal->stats().committed}});
    } else if (what == "expect_consistent") {  // loaded tiles have mesh + body; seams closed; ground never missing
        std::size_t missing = 0;
        for (auto& [key, tl] : d.tiles)
            if ((!tl.mesh && d.renderer) || tl.body == 0xffffffffu) ++missing;
        expect(missing == 0 && d.seam_max_gap_m < 1e-4 && d.ground_holes == 0 && d.below_ground == 0,
               {{"tiles", d.tiles.size()}, {"missing", missing}, {"seam_max_gap_m", d.seam_max_gap_m}, {"seam_pairs", d.seam_pairs},
                {"seam_transient_max_gap_m", d.seam_transient_max_gap_m}, {"forced_groups", d.forced_groups},
                {"ground_samples", d.ground_samples}, {"ground_holes", d.ground_holes}, {"below_ground", d.below_ground}});
    } else if (what == "brush_mode") {  // wf brush_mode KIND RADIUS : show the brush (outline at the aim point)
        std::string ks;
        double r = 8;
        ss >> ks >> r;
        d.brush_mode = parse_kind(ks, k);
        if (d.brush_mode) d.kind = k, d.radius = float(r);
    } else if (what == "crash_after") {  // wf crash_after N : exit abruptly once N more ops are durable (test only)
        std::int64_t n = 0;
        ss >> n;
        d.crash_after = d.journal->stats().committed + n;
    } else {
        expect(false, {{"error", "unknown worldforge action"}});
    }
    return true;
}

json WorldForgeRuntime::report() const {
    const auto& d = *d_;
    const auto js = d.journal->stats();
    const auto st = d.streamer->stats();
    return json{{"world", d.world_json.value("name", std::string())},
                {"expedition", d.trip ? d.trip->report() : json(nullptr)},
                {"nature_manifest_sha256", d.world_json.value("nature", std::string())},
                {"anchor", {{"lat_deg", d.lat_deg}, {"lon_deg", d.lon_deg}}},
                {"terrain", {{"template", d.template_digest}, {"pack_manifest_sha256", d.pack_sha256},
                             {"pack_tiles", d.pack_tiles}, {"notices", d.notices}}},
                {"save", {{"opened_ops", d.opened_ops}, {"opened_hash", format("%016llx", (unsigned long long)d.opened_hash)},
                          {"open_ms", d.open_ms}, {"accepted", js.accepted}, {"committed", js.committed}, {"refused", js.refused},
                          {"queued", js.queued}, {"max_queued", js.max_queued}, {"failed", js.failed}, {"error", js.error},
                          {"committed_hash", format("%016llx", (unsigned long long)js.committed_hash)},
                          {"live_hash", format("%016llx", (unsigned long long)d.journal->live_hash())}}},
                {"stroke", {{"ops", d.stroke.emitted()}, {"blocked_frames", d.stroke.held_frames_blocked()}}},
                {"ground_under_player", {{"samples", d.ground_samples}, {"holes", d.ground_holes}, {"below_ground", d.below_ground},
                                         {"max_penetration_m", d.max_penetration_m}, {"first_hole", d.first_hole},
                                         {"lifts", d.player_lifts}}},
                {"tiles", {{"loaded", d.tiles.size()}, {"max_loaded", d.max_tiles}, {"uploads", d.uploads}, {"replaced", d.replaced},
                           {"unloaded", d.removed}, {"gpu_bytes", d.gpu_bytes}, {"max_gpu_bytes", d.max_gpu_bytes},
                           {"max_waiting", d.max_waiting}, {"max_results", d.max_results}, {"built", st.built},
                           {"dropped_stale", st.dropped_stale}, {"seam_pairs", d.seam_pairs}, {"seam_max_gap_m", d.seam_max_gap_m},
                   {"seam_transient_max_gap_m", d.seam_transient_max_gap_m}, {"edit_groups", d.staged_groups},
                   {"forced_groups", d.forced_groups}}},
                {"timing_ms", {{"tile_mesh_build", summary(d.build_ms)}, {"tile_render_and_shape_build", summary(d.hook_ms)},
                               {"gpu_upload", summary(d.upload_ms)}, {"body_add", summary(d.body_ms)},
                               {"worldforge_frame", summary(d.frame_ms)}, {"edit_to_visible", summary(d.visible_ms)},
                               {"edit_to_collision", summary(d.collision_ms)}, {"edit_to_durable", summary(d.durable_ms)}}},
                {"track", d.track}};
}

void WorldForgeRuntime::shutdown() {
    if (!d_) return;
    auto& d = *d_;
    if (d.journal) {
        std::string err;
        const bool ok = d.journal->flush(30, err);
        const auto js = d.journal->stats();
        BM_INFO("worldforge: shutdown flush %s: %lld of %lld edits saved%s%s", ok ? "ok" : "FAILED", (long long)js.committed,
                (long long)js.accepted, err.empty() ? "" : ": ", err.c_str());
        if (d.journal_log) std::fprintf(d.journal_log, "close %lld %016llx %s\n", (long long)js.committed, (unsigned long long)js.committed_hash, ok ? "ok" : "failed");
        d.journal->close();
    }
    d.streamer.reset();  // joins the workers before bodies and meshes go
    std::vector<std::uint64_t> keys;
    for (auto& [k, t] : d.tiles) keys.push_back(k);
    for (auto k : keys) d.release(k, false);
    d.materials.clear();
    d.material.reset();
    d.trip.reset();
    d.vista.reset();
    d.nature.reset();
    d.journal.reset();
    if (d.journal_log) std::fclose(d.journal_log);
    d.journal_log = nullptr;
    d_.reset();
}

}  // namespace bm
