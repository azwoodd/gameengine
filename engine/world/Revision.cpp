#include "Revision.hpp"

#include <nlohmann/json.hpp>
#include <unordered_set>

namespace bm {

using json = nlohmann::json;

namespace {

constexpr std::uint64_t kIndexLimitV12 = 8ull << 20;
constexpr std::uint64_t kIndexLimitV3 = 64ull << 20;

bool is_uuid(const std::string& s) {
    if (s.size() != 36) return false;
    for (size_t i = 0; i < 36; ++i) {
        char c = s[i];
        if (i == 8 || i == 13 || i == 18 || i == 23) {
            if (c != '-') return false;
        } else if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
            return false;
        }
    }
    return true;
}
std::string uuid_of(const json& j, const char* what) {
    require(j.is_string() && is_uuid(j.get<std::string>()), std::string("invalid UUID: ") + what);
    return j.get<std::string>();
}
double number(const json& j, const char* what, double lo = -2e9, double hi = 2e9) {
    require(j.is_number(), std::string("expected number: ") + what);
    double v = j.get<double>();
    require(std::isfinite(v) && v >= lo && v <= hi, std::string("number out of range: ") + what);
    return v;
}
DVec3 dvec3(const json& j, const char* what) {
    require(j.is_array() && j.size() == 3, std::string("expected 3-vector: ") + what);
    return {number(j[0], what), number(j[1], what), number(j[2], what)};
}
Vec3 vec3(const json& j, const char* what) {
    DVec3 d = dvec3(j, what);
    return Vec3(d);
}
std::string digest_or_empty(const json& j, const char* what) {
    if (j.is_null()) return {};
    require(j.is_string() && is_hex_digest(j.get<std::string>()), std::string("invalid digest: ") + what);
    return j.get<std::string>();
}
// Optional text field: absent or null -> default.
std::string text_or(const json& o, const char* key, const std::string& def = {}) {
    auto it = o.find(key);
    if (it == o.end() || it->is_null()) return def;
    require(it->is_string(), std::string("expected string: ") + key);
    return it->get<std::string>();
}
const json& field(const json& o, const char* key) {
    auto it = o.find(key);
    require(it != o.end(), std::string("missing field: ") + key);
    return *it;
}

}  // namespace

bool WaterBody::contains(double x, double z) const {
    if (x < min_x || x > max_x || z < min_z || z > max_z) return false;
    bool inside = false;
    for (size_t i = 0, j = polygon.size() - 1; i < polygon.size(); j = i++) {
        auto [xi, zi] = polygon[i];
        auto [xj, zj] = polygon[j];
        if (((zi > z) != (zj > z)) && (x < (xj - xi) * (z - zi) / (zj - zi) + xi)) inside = !inside;
    }
    return inside;
}

std::optional<std::string> RevisionStore::active() const {
    fs::path p = root_ / "active";
    std::error_code ec;
    if (!fs::exists(p, ec)) return std::nullopt;
    std::string s = read_text(p, 256);
    while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) s.pop_back();
    require(is_hex_digest(s), "invalid active pointer");
    return s;
}

fs::path RevisionStore::object_path(const std::string& digest) const {
    require(is_hex_digest(digest), "invalid object digest");
    return root_ / "objects" / digest;
}

Bytes RevisionStore::read_object(const std::string& digest) const {
    Bytes data = read_file(object_path(digest), kMaxObjectBytes);
    require(to_hex(sha256(data)) == digest, "object digest mismatch");
    ByteSpan payload = unwrap_owpk(data);
    return Bytes(payload.begin(), payload.end());
}

void RevisionStore::write_ack(const std::string& digest, bool ok, const std::string& reason, const std::string& telemetry_json) const {
    json j = {{"revision", digest}, {"state", ok ? "active" : "rejected"}, {"reason", reason}};
    if (!telemetry_json.empty()) j["telemetry"] = json::parse(telemetry_json);
    std::string s = j.dump(2);
    write_file_atomic(root_ / "runtime_ack.json", ByteSpan(reinterpret_cast<const std::uint8_t*>(s.data()), s.size()));
}

std::shared_ptr<Revision> RevisionStore::load(const std::string& digest) const {
    require(is_hex_digest(digest), "invalid revision digest");
    Bytes raw = read_file(root_ / "revisions" / digest, kIndexLimitV3);
    require(to_hex(sha256(raw)) == digest, "revision digest mismatch");
    json j = json::parse(raw.begin(), raw.end());
    require(j.is_object(), "revision is not an object");
    auto rev = std::make_shared<Revision>();
    rev->digest = digest;
    rev->version = field(j, "version").get<int>();
    require(rev->version >= 1 && rev->version <= 3, "unsupported revision version");
    require(rev->version == 3 || raw.size() <= kIndexLimitV12, "revision index limit");
    std::unordered_set<std::string> ids;
    auto unique = [&](const std::string& id) { require(ids.insert(id).second, "duplicate ID " + id); };
    if (rev->version >= 2) {
        rev->world = uuid_of(field(j, "world"), "world");
        unique(rev->world);
        rev->cell_m = number(field(j, "cell_m"), "cell_m", 1, 10000);
    }

    // Materials (v3). v1/v2 assets use one default material.
    std::unordered_map<std::string, std::uint32_t> material_index;
    std::vector<std::pair<std::uint32_t, std::vector<std::string>>> pending_layers;  // V1.3 terrain references
    if (rev->version == 3) {
        const json& mats = field(j, "materials");
        require(mats.is_object() && mats.size() <= 16384, "materials");
        for (auto& [key, m] : mats.items()) {
            MaterialDef d;
            d.id = uuid_of(json(key), "material");
            unique(d.id);
            d.name = text_or(m, "name");
            const json& bc = field(m, "base_color");
            require(bc.is_array() && bc.size() == 4, "base_color");
            for (int i = 0; i < 4; ++i) d.base_color[i] = float(number(bc[i], "base_color", 0, 1));
            d.metallic = float(number(field(m, "metallic"), "metallic", 0, 1));
            d.roughness = float(number(field(m, "roughness"), "roughness", 0, 1));
            std::string alpha = field(m, "alpha").get<std::string>();
            require(alpha == "opaque" || alpha == "mask" || alpha == "blend", "alpha mode");
            d.alpha = alpha == "opaque" ? AlphaMode::Opaque : alpha == "mask" ? AlphaMode::Mask : AlphaMode::Blend;
            d.alpha_cutoff = float(number(m.value("alpha_cutoff", json(0.5)), "alpha_cutoff", 0, 1));
            d.emissive = float(number(m.value("emissive", json(0)), "emissive", 0, 20));
            d.surface = surface_from_name(text_or(m, "surface", "default"));
            const json& t = field(m, "textures");
            d.tex_base = digest_or_empty(field(t, "base"), "texture");
            d.tex_normal = digest_or_empty(field(t, "normal"), "texture");
            d.tex_orm = digest_or_empty(field(t, "orm"), "texture");
            if (t.contains("splat")) d.tex_splat = digest_or_empty(t["splat"], "texture");
            if (m.contains("uv_transforms")) {  // V1.4: per-texture UV transforms (base, normal, orm)
                const json& ux = m["uv_transforms"];
                require(ux.is_object() && ux.size() <= 3, "uv_transforms");
                const char* roles[3] = {"base", "normal", "orm"};
                for (const auto& [role, mat] : ux.items()) {
                    int slot = -1;
                    for (int r = 0; r < 3; ++r)
                        if (role == roles[r]) slot = r;
                    require(slot >= 0, "uv_transforms: unknown texture role");
                    require(mat.is_array() && mat.size() == 2 && mat[0].is_array() && mat[0].size() == 3 &&
                                mat[1].is_array() && mat[1].size() == 3,
                            "uv_transforms: 2x3 matrix expected");
                    for (int r = 0; r < 2; ++r)
                        for (int c = 0; c < 3; ++c)
                            d.uv_xform[slot][r * 3 + c] = float(number(mat[r][c], "uv_transforms value", -1e4, 1e4));
                }
            }
            if (m.contains("variation")) {  // V1.4 Phase T.7
                const json& v = m["variation"];
                require(v.is_object() && v.size() == 6, "variation: macro, wear, damp, detail, scale_m, seed");
                const char* amounts[4] = {"macro", "wear", "damp", "detail"};
                for (int k = 0; k < 4; ++k)
                    d.variation[0][k] = float(number(field(v, amounts[k]), "variation amount", 0, 1));
                d.variation[1][0] = float(1.0 / number(field(v, "scale_m"), "variation scale_m", 0.5, 500));
                d.variation[1][1] = float(number(field(v, "seed"), "variation seed", 0, 65535));
                require(d.variation[1][1] == float(int(d.variation[1][1])), "variation seed: integer");
            }
            if (m.contains("window")) {  // V1.5 native interior-mapped Window material
                const json& w = m["window"];
                require(w.is_object() && (w.size() == 7 || (w.size() == 8 && w.contains("picture"))),
                        "window: type, room_depth_m, room_width_m, room_height_m, lit_fraction, seed, mapping (and picture)");
                static const char* kTypes[8] = {"residential", "living", "bedroom", "kitchen", "office", "shop", "cafe", "commercial"};
                const json& type = field(w, "type");
                require(type.is_string(), "window type: string");
                int ti = -1;
                for (int k = 0; k < 8; ++k)
                    if (type.get<std::string>() == kTypes[k]) ti = k;
                require(ti >= 0, "window type: residential, living, bedroom, kitchen, office, shop, cafe or commercial");
                const json& mapping = field(w, "mapping");
                require(mapping == "uv" || mapping == "world", "window mapping: uv or world");
                d.window[0][0] = 1;
                d.window[0][1] = float(number(field(w, "room_depth_m"), "window room_depth_m", 1, 20));
                d.window[0][2] = float(number(field(w, "room_width_m"), "window room_width_m", 1, 20));
                d.window[0][3] = float(number(field(w, "room_height_m"), "window room_height_m", 2, 8));
                d.window[1][0] = float(ti);
                d.window[1][1] = float(number(field(w, "lit_fraction"), "window lit_fraction", 0, 1));
                d.window[1][2] = float(number(field(w, "seed"), "window seed", 0, 65535));
                require(d.window[1][2] == float(int(d.window[1][2])), "window seed: integer");
                d.window[1][3] = mapping == "world" ? 1.f : 0.f;
                require(d.alpha == AlphaMode::Opaque, "window materials are opaque (the glass is shaded, not blended)");
                if (w.contains("picture")) {  // the base texture is an interior picture on a half-sphere
                    const json& p = w["picture"];
                    require(p.is_object() && p.size() == 3, "window picture: columns, rows, depth");
                    d.window[2][0] = float(number(field(p, "columns"), "window picture columns", 1, 8));
                    d.window[2][1] = float(number(field(p, "rows"), "window picture rows", 1, 8));
                    d.window[2][2] = float(number(field(p, "depth"), "window picture depth", 0.1, 1.5));
                    require(d.window[2][0] == float(int(d.window[2][0])) && d.window[2][1] == float(int(d.window[2][1])),
                            "window picture columns and rows: integers");
                    require(!d.tex_base.empty(), "window picture needs a base colour texture");
                }
            }
            if (m.contains("terrain")) {  // V1.3 ADR-024
                const json& tr = m["terrain"];
                require(tr.is_object() && tr.contains("layers") && tr.contains("tile_m"), "terrain");
                const json& ls = tr["layers"];
                const json& ts = tr["tile_m"];
                require(ls.is_array() && ts.is_array() && !ls.empty() && ls.size() <= 4 && ls.size() == ts.size(),
                        "terrain: 1-4 layers, one tile size each");
                std::vector<std::string> ids;
                for (const auto& l : ls) ids.push_back(uuid_of(l, "terrain layer"));
                for (const auto& tv : ts) d.terrain_tile_m.push_back(float(number(tv, "terrain tile_m", 0.05, 1000)));
                require(ids.size() == 1 || !d.tex_splat.empty(), "terrain: several layers need a splat texture");
                pending_layers.push_back({std::uint32_t(rev->materials.size()), std::move(ids)});
            }
            material_index[d.id] = std::uint32_t(rev->materials.size());
            rev->materials.push_back(std::move(d));
        }
    }
    for (auto& [index, ids] : pending_layers) {
        auto& d = rev->materials[index];
        for (const auto& id : ids) {
            auto it = material_index.find(id);
            require(it != material_index.end() && it->second != index, "terrain layer is missing or the material itself");
            d.terrain_layers.push_back(it->second);
        }
    }
    for (const auto& d : rev->materials)
        for (auto l : d.terrain_layers) require(!rev->materials[l].terrain(), "terrain layer is itself a terrain material");
    if (rev->materials.empty() || rev->version < 3) {
        MaterialDef fallback;
        fallback.id = "00000000-0000-0000-0000-000000000000";
        fallback.name = "default";
        fallback.base_color[0] = 0.7f; fallback.base_color[1] = 0.68f; fallback.base_color[2] = 0.64f;
        fallback.roughness = 0.8f;
        rev->materials.push_back(fallback);
    }
    std::uint32_t default_material = std::uint32_t(rev->materials.size() - 1);

    const json& assets = field(j, "assets");
    require(assets.is_object() && assets.size() <= 16384, "assets");
    for (auto& [key, a] : assets.items()) {
        AssetDef d;
        d.id = uuid_of(json(key), "asset");
        unique(d.id);
        if (a.is_string()) {  // version 1/2: mesh digest only
            d.mesh = digest_or_empty(a, "mesh");
            d.materials = {default_material};
        } else {
            require(rev->version == 3 && a.is_object(), "asset record");
            d.mesh = digest_or_empty(field(a, "mesh"), "mesh");
            d.collision = digest_or_empty(a.value("collision", json(nullptr)), "collision");
            const json& ms = field(a, "materials");
            require(ms.is_array() && ms.size() <= 64, "asset materials");
            for (const auto& m : ms) {
                auto it = material_index.find(uuid_of(m, "asset material"));
                require(it != material_index.end(), "asset references unknown material");
                d.materials.push_back(it->second);
            }
            if (d.materials.empty()) d.materials.push_back(default_material);
            d.cast_shadow = a.value("cast_shadow", true);
            if (a.contains("bounds")) {
                const json& b = a["bounds"];
                require(b.is_array() && b.size() == 6, "asset bounds");
                for (int i = 0; i < 3; ++i) {
                    d.bounds.min[i] = float(number(b[i], "bounds"));
                    d.bounds.max[i] = float(number(b[i + 3], "bounds"));
                    require(d.bounds.min[i] <= d.bounds.max[i], "asset bounds order");
                }
                d.has_bounds = true;
            }
            std::string streaming = a.value("streaming", std::string("cell"));
            require(streaming == "cell" || streaming == "always", "asset streaming policy");
            d.always_resident = streaming == "always";
            d.base_terrain = a.value("base_terrain", false);
            d.water_surface = a.value("water_surface", false);
            d.covers = a.value("covers", std::string());
        }
        require(!d.mesh.empty(), "asset without mesh");
        rev->asset_index[d.id] = std::uint32_t(rev->assets.size());
        rev->assets.push_back(std::move(d));
    }

    const json& places = field(j, "placements");
    require(places.is_array() && places.size() <= 262144, "placements");
    rev->placements.reserve(places.size());
    for (const auto& p : places) {
        std::string id = uuid_of(field(p, "id"), "placement");
        unique(id);
        auto it = rev->asset_index.find(uuid_of(field(p, "asset"), "placement asset"));
        require(it != rev->asset_index.end(), "placement references unknown asset");
        Placement pl;
        pl.asset = it->second;
        pl.position = dvec3(field(p, "runtime_m"), "runtime_m");
        const json& q = field(p, "rotation_xyzw");
        require(q.is_array() && q.size() == 4, "rotation");
        pl.rotation = {float(number(q[0], "q")), float(number(q[1], "q")), float(number(q[2], "q")), float(number(q[3], "q"))};
        float n = pl.rotation.x * pl.rotation.x + pl.rotation.y * pl.rotation.y + pl.rotation.z * pl.rotation.z + pl.rotation.w * pl.rotation.w;
        require(std::fabs(n - 1.f) < 1e-4f, "rotation not unit");
        pl.scale = float(number(field(p, "scale"), "scale", 1e-6, 1e4));
        const json& oc = field(p, "owner_cell");
        require(oc.is_array() && oc.size() == 2, "owner_cell");
        pl.cell_x = oc[0].get<std::int32_t>();
        pl.cell_z = oc[1].get<std::int32_t>();
        if (rev->version >= 2) {
            require(pl.cell_x == std::int32_t(std::floor(pl.position.x / rev->cell_m)) &&
                        pl.cell_z == std::int32_t(std::floor(-pl.position.z / rev->cell_m)),
                    "incorrect owner cell");
        }
        rev->placement_index[id] = std::uint32_t(rev->placements.size());
        rev->placement_ids.push_back(id);
        rev->placements.push_back(pl);
    }
    auto placement_ref = [&](const json& v, const char* what) {
        auto it = rev->placement_index.find(uuid_of(v, what));
        require(it != rev->placement_index.end(), std::string("unknown placement: ") + what);
        return it->second;
    };
    for (const auto& a : rev->assets) {  // detailed ground may only stand in for base terrain that exists
        if (a.covers.empty()) continue;
        const auto under = placement_ref(json(a.covers), "covers");
        require(rev->assets[rev->placements[under].asset].base_terrain, "covers must name a base-terrain placement");
    }

    if (j.contains("collections")) {
        for (auto& [key, members] : j["collections"].items()) {
            std::string id = uuid_of(json(key), "collection");
            unique(id);
            auto& list = rev->collections[id];
            for (const auto& m : members) list.push_back(placement_ref(m, "collection member"));
        }
    }

    if (rev->version == 3 && j.contains("features")) {
        const json& f = j["features"];
        require(f.is_object(), "features");
        auto list = [&](const char* name) -> const json& {
            static const json empty = json::array();
            auto it = f.find(name);
            if (it == f.end()) return empty;
            require(it->is_array() && it->size() <= 4096, std::string("feature list: ") + name);
            return *it;
        };
        for (const auto& s : list("spawns")) {
            SpawnPoint sp{uuid_of(field(s, "id"), "spawn"), dvec3(field(s, "position_m"), "spawn"),
                          float(number(s.value("yaw_deg", json(0)), "yaw", -720, 720))};
            unique(sp.id);
            rev->spawns.push_back(sp);
        }
        for (const auto& w : list("water")) {
            WaterBody b;
            b.id = uuid_of(field(w, "id"), "water");
            unique(b.id);
            const json& poly = field(w, "polygon_m");
            require(poly.is_array() && poly.size() >= 3 && poly.size() <= 4096, "water polygon");
            b.min_x = b.min_z = 1e300;
            b.max_x = b.max_z = -1e300;
            for (const auto& pt : poly) {
                require(pt.is_array() && pt.size() == 2, "water point");
                double x = number(pt[0], "water"), z = number(pt[1], "water");
                b.polygon.push_back({x, z});
                b.min_x = std::min(b.min_x, x); b.max_x = std::max(b.max_x, x);
                b.min_z = std::min(b.min_z, z); b.max_z = std::max(b.max_z, z);
            }
            b.surface_y = number(field(w, "surface_y_m"), "surface_y_m");
            b.bottom_y = number(field(w, "bottom_y_m"), "bottom_y_m");
            require(b.bottom_y < b.surface_y, "water bottom above surface");
            if (w.contains("exits_m")) {
                require(w["exits_m"].is_array() && w["exits_m"].size() <= 64, "water exits");
                for (const auto& e : w["exits_m"]) b.exits.push_back(dvec3(e, "water exit"));
            }
            rev->water.push_back(std::move(b));
        }
        for (const auto& d : list("doors")) {
            DoorDef door;
            door.id = uuid_of(field(d, "id"), "door");
            unique(door.id);
            door.placement = placement_ref(field(d, "placement"), "door placement");
            door.hinge_local = vec3(field(d, "hinge_local_m"), "hinge");
            door.open_deg = float(number(d.value("open_deg", json(90)), "open_deg", -180, 180));
            door.portal = d.value("portal", json(nullptr)).is_string() ? d["portal"].get<std::string>() : std::string{};
            door.open = d.value("open", false);
            rev->doors.push_back(std::move(door));
        }
        for (const auto& in : list("interiors")) {
            Interior it;
            it.id = uuid_of(field(in, "id"), "interior");
            unique(it.id);
            it.shell = placement_ref(field(in, "shell"), "interior shell");
            std::unordered_map<std::string, int> room_index;
            for (const auto& r : field(in, "rooms")) {
                InteriorRoom room;
                room.id = uuid_of(field(r, "id"), "room");
                unique(room.id);
                const json& b = field(r, "bounds");
                require(b.is_array() && b.size() == 2, "room bounds");
                room.bounds.min = vec3(b[0], "room min");
                room.bounds.max = vec3(b[1], "room max");
                require(room.bounds.min.x < room.bounds.max.x && room.bounds.min.y < room.bounds.max.y &&
                            room.bounds.min.z < room.bounds.max.z, "room bounds order");
                room_index[room.id] = int(it.rooms.size());
                it.rooms.push_back(room);
            }
            require(!it.rooms.empty(), "interior without rooms");
            auto room_ref = [&](const json& v) {
                std::string s = v.get<std::string>();
                if (s == "outside") return -1;
                auto r = room_index.find(s);
                require(r != room_index.end(), "portal references unknown room");
                return r->second;
            };
            for (const auto& p : field(in, "portals")) {
                InteriorPortal portal;
                portal.id = uuid_of(field(p, "id"), "portal");
                unique(portal.id);
                portal.a = room_ref(field(p, "a"));
                portal.b = room_ref(field(p, "b"));
                require(portal.a != portal.b, "portal connects a room to itself");
                for (const auto& v : field(p, "polygon")) portal.polygon.push_back(vec3(v, "portal point"));
                require(portal.polygon.size() >= 3 && portal.polygon.size() <= 16, "portal polygon");
                portal.see = field(p, "see").get<bool>();
                portal.walk = field(p, "walk").get<bool>();
                const json& door = field(p, "door");
                if (door.is_string()) portal.door = uuid_of(door, "portal door");
                it.portals.push_back(std::move(portal));
            }
            rev->interiors.push_back(std::move(it));
        }
        for (const auto& v : list("vehicles")) {
            VehicleSpawn vs;
            vs.id = uuid_of(field(v, "id"), "vehicle");
            unique(vs.id);
            vs.definition_json = field(v, "definition").dump();
            vs.position = dvec3(field(v, "position_m"), "vehicle");
            vs.yaw_deg = float(number(v.value("yaw_deg", json(0)), "yaw", -720, 720));
            rev->vehicles.push_back(std::move(vs));
        }
        for (const auto& r : list("roads")) {
            RoadRecord rd;
            rd.id = uuid_of(field(r, "id"), "road");
            unique(rd.id);
            rd.kind = text_or(r, "kind");
            rd.name = text_or(r, "name");
            rd.lanes = r.contains("lanes") && r["lanes"].is_number() ? r["lanes"].get<int>() : 1;
            rd.oneway = r.contains("oneway") && r["oneway"].is_boolean() && r["oneway"].get<bool>();
            rd.width_m = float(number(r.value("width_m", json(6)), "width", 0.5, 100));
            for (const auto& pt : field(r, "points_m")) rd.points.push_back(dvec3(pt, "road point"));
            rev->roads.push_back(std::move(rd));
        }
        // Cross-references among features.
        std::unordered_set<std::string> door_ids, portal_ids;
        for (const auto& d : rev->doors) door_ids.insert(d.id);
        for (const auto& in : rev->interiors)
            for (const auto& p : in.portals) {
                portal_ids.insert(p.id);
                require(p.door.empty() || door_ids.count(p.door), "portal references unknown door");
            }
        for (const auto& d : rev->doors) require(d.portal.empty() || portal_ids.count(d.portal), "door references unknown portal");
    }
    return rev;
}

}  // namespace bm
