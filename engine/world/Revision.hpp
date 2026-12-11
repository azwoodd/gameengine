// Runtime view of a published, immutable world revision (docs/ASSET_CONTRACT_V1.md section 3).
#pragma once
#include "assets/Payloads.hpp"
#include "core/Core.hpp"
#include "core/Math.hpp"

#include <memory>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

namespace bm {

enum class AlphaMode : std::uint8_t { Opaque, Mask, Blend };

struct MaterialDef {
    std::string id, name;
    float base_color[4] = {1, 1, 1, 1};
    float metallic = 0, roughness = 1, alpha_cutoff = 0.5f;
    float emissive = 0;  // V1.2 (ADR-021): glow = base colour x emissive, scaled by the night factor
    AlphaMode alpha = AlphaMode::Opaque;
    Surface surface = Surface::Default;
    std::string tex_base, tex_normal, tex_orm;  // object digests or empty
    // V1.3 ADR-024 layered terrain: splat weights + up to 4 layer materials tiled every terrain_tile_m metres.
    std::string tex_splat;
    std::vector<std::uint32_t> terrain_layers;  // indices into Revision::materials (never terrain themselves)
    std::vector<float> terrain_tile_m;
    bool terrain() const { return !terrain_layers.empty(); }
    // V1.4: per-texture UV transforms (base, normal, orm): rows {a, b, c, d, e, f}: u' = a u + b v + c,
    // v' = d u + e v + f in glTF UV space. Identity unless the revision gives `uv_transforms`.
    float uv_xform[3][6] = {{1, 0, 0, 0, 1, 0}, {1, 0, 0, 0, 1, 0}, {1, 0, 0, 0, 1, 0}};
    // V1.4 Phase T.7: procedural world-space surface variation; all zero = none (the shader skips it).
    // {macro, wear, damp, detail} amounts 0..1, then {1 / scale_m, seed, 0, 0}.
    float variation[2][4] = {{0, 0, 0, 0}, {0, 0, 0, 0}};
    bool varied() const { return variation[0][0] + variation[0][1] + variation[0][2] + variation[0][3] > 0.0f; }
    // V1.5 native Window material (interior mapping): {1, room depth m, room width m, room height m},
    // {interior type 0..7, lit fraction at night, seed, mapping 0 uv / 1 world}. All zero = an ordinary material.
    float window[3][4] = {{0, 0, 0, 0}, {0, 0, 0, 0}, {0, 0, 0, 0}};  // [2]: picture columns, rows, depth
    bool window_material() const { return window[0][0] > 0.0f; }
};

struct AssetDef {
    std::string id;
    std::string mesh;       // object digest (MSH2 or GEO1)
    std::string collision;  // object digest (COL1) or empty
    std::vector<std::uint32_t> materials;  // indices into Revision::materials, per material slot
    bool cast_shadow = true;
    bool has_bounds = false;  // local mesh AABB from the index (v3); used for cell overlap before load
    AABB bounds;
    bool always_resident = false;
    bool base_terrain = false; // optional v3 terrain region; ordinary assets retain their existing radii
    bool water_surface = false;  // drawn with the water shader (county water; no swimming)
    std::string covers;          // base-terrain placement this detailed ground collides and draws in place of
};

struct Placement {
    std::uint32_t asset = 0;
    DVec3 position;   // runtime axes, metres
    Quat rotation;
    float scale = 1;
    std::int32_t cell_x = 0, cell_z = 0;  // owner cell (x, north)
};

struct SpawnPoint {
    std::string id;
    DVec3 position;
    float yaw_deg = 0;
};
struct WaterBody {
    std::string id;
    std::vector<std::array<double, 2>> polygon;  // runtime (x, z)
    double surface_y = 0, bottom_y = -1.5;
    double min_x = 0, max_x = 0, min_z = 0, max_z = 0;
    std::vector<DVec3> exits;  // marked swim exits on the bank (runtime axes)
    bool contains(double x, double z) const;
};
struct InteriorRoom {
    std::string id;
    AABB bounds;  // shell-local runtime frame
};
struct InteriorPortal {
    std::string id;
    int a = -1, b = -1;  // room indices; -1 = outside
    std::vector<Vec3> polygon;  // shell-local
    bool see = true, walk = true;
    std::string door;
};
struct Interior {
    std::string id;
    std::uint32_t shell = 0;  // placement index
    std::vector<InteriorRoom> rooms;
    std::vector<InteriorPortal> portals;
};
struct DoorDef {
    std::string id;
    std::uint32_t placement = 0;
    Vec3 hinge_local{};
    float open_deg = 90;
    std::string portal;
    bool open = false;
};
struct VehicleSpawn {
    std::string id;
    std::string definition_json;  // validated by gameplay/Vehicle on creation
    DVec3 position;
    float yaw_deg = 0;
};
struct RoadRecord {
    std::string id, kind, name;
    int lanes = 1;
    bool oneway = false;
    float width_m = 6;
    std::vector<DVec3> points;
};

struct Revision {
    std::string digest;
    int version = 0;
    std::string world;
    double cell_m = 125;
    std::vector<MaterialDef> materials;
    std::vector<AssetDef> assets;
    std::unordered_map<std::string, std::uint32_t> asset_index;
    std::vector<Placement> placements;
    std::vector<std::string> placement_ids;
    std::unordered_map<std::string, std::uint32_t> placement_index;
    std::unordered_map<std::string, std::vector<std::uint32_t>> collections;
    std::vector<SpawnPoint> spawns;
    std::vector<WaterBody> water;
    std::vector<Interior> interiors;
    std::vector<DoorDef> doors;
    std::vector<VehicleSpawn> vehicles;
    std::vector<RoadRecord> roads;
};

// A local, private revision store (tools/assetc/revision.py layout).
class RevisionStore {
public:
    explicit RevisionStore(fs::path root) : root_(std::move(root)) {}
    const fs::path& root() const { return root_; }
    std::optional<std::string> active() const;  // digest in <root>/active
    std::shared_ptr<Revision> load(const std::string& digest) const;  // full structural validation
    fs::path object_path(const std::string& digest) const;
    // Reads, unwraps and returns the payload of a stored object, verifying the file name digest.
    Bytes read_object(const std::string& digest) const;
    void write_ack(const std::string& digest, bool active, const std::string& reason, const std::string& telemetry_json = {}) const;
private:
    fs::path root_;
};

}  // namespace bm
