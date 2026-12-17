// Forward PBR renderer on Diligent Core. One render submission owner (the main thread), bounded
// per-frame dynamic uploads, GPU resources released through Diligent's deferred release queues.
#pragma once
#include <array>
#include "assets/Payloads.hpp"
#include "core/Math.hpp"
#include "world/Revision.hpp"

#include <memory>
#include <string>
#include <vector>

struct SDL_Window;

namespace bm {

enum class Backend { D3D11, D3D12, Vulkan };
const char* backend_name(Backend b);

struct RenderSettings {
    Backend backend = Backend::D3D11;
    bool vsync = true;
    int sync_interval = 1;  // with vsync, refreshes per frame (1-4): even pacing on fast displays
    int shadow_resolution = 1536;  // per cascade
    float shadow_distance = 220.f;
    float lod_pixel_error = 1.0f;  // projected geometric error threshold for LOD choice
    float fov_y_deg = 60.f;
    bool validation = false;
    int msaa = 4;                  // V1.3: scene MSAA samples (1 = off); reduced to what the device supports
    bool shadow_blend = true;      // V1.4: blend between shadow cascades (no line where the resolution changes)
};

struct GpuStats {
    std::uint64_t mesh_bytes = 0, texture_bytes = 0, other_bytes = 0;
    std::uint32_t meshes = 0, textures = 0, materials = 0;
    std::uint32_t draw_calls = 0, instances = 0, triangles = 0, shadow_draws = 0;
    double gpu_frame_ms = 0;          // GPU duration of the last completed frame (V1.3: from the first GPU command of
                                      // the frame - after the CPU built it - to the end of the UI, before Present)
    double gpu_pass_ms[3] = {0, 0, 0};  // V1.3: shadow maps, scene (opaque/mask/sky/water), transparent + lines + UI
    std::uint32_t material_changes = 0, pipeline_changes = 0, mesh_binds = 0;  // V1.3: main-pass state changes
    bool vsync = true;                // V1.3: presentation waits for the display (FPS is capped/quantised)
    std::uint32_t msaa = 1;           // V1.3: MSAA samples in use
    // OS/driver-reported device memory. Only meaningful when vram_valid is true (DXGI on D3D,
    // VK_EXT_memory_budget on Vulkan); otherwise the values are 0 and vram_source says why.
    std::uint64_t vram_local_usage = 0, vram_local_budget = 0, vram_shared_usage = 0, vram_shared_budget = 0;
    bool vram_valid = false;
    std::string vram_source = "not queried";
    std::string api, adapter, driver, driver_version, capabilities;
};

struct GpuMeshImpl;
struct GpuTextureImpl;
struct GpuMaterialImpl;

struct GpuMesh {
    std::unique_ptr<GpuMeshImpl> impl;
    std::vector<std::uint32_t> material_slots;
    std::vector<MeshLod> lods;
    AABB bounds;
    float radius = 0;
    std::uint64_t bytes = 0;
    ~GpuMesh();
};
struct GpuTexture {
    std::unique_ptr<GpuTextureImpl> impl;
    std::uint32_t width = 0, height = 0, mips = 0;
    std::uint32_t first_mip = 0;  // source mip level this resource starts at (0 = full resolution)
    std::uint64_t bytes = 0;
    ~GpuTexture();
};
struct GpuMaterial {
    std::unique_ptr<GpuMaterialImpl> impl;
    AlphaMode alpha = AlphaMode::Opaque;
    std::shared_ptr<GpuTexture> base, normal, orm;  // keep alive while bound
    std::vector<std::shared_ptr<GpuTexture>> extra;  // V1.3: layered terrain layer maps (keep alive while bound)
    ~GpuMaterial();
};

// One editor image; owns its GPU binding until the caller releases it. No world/simulation state.
struct GpuUiImageImpl;
struct GpuUiImage {
    std::unique_ptr<GpuUiImageImpl> impl;
    std::uint32_t width = 0, height = 0;
    std::uint64_t bytes = 0;
    std::uintptr_t texture_id() const;
    ~GpuUiImage();
};

struct Camera {
    DVec3 position;      // world
    Vec3 forward{0, 0, -1};
    Vec3 up{0, 1, 0};
    float fov_y = 60.f * kPi / 180.f;
    float near_m = 0.1f, far_m = 3000.f;
    // Derived each frame by the renderer:
    Mat4 view, proj, view_proj;
    Frustum frustum;
};

// V1.2: a local light (street lamp). Position in world space; colour already scaled by intensity.
struct PointLight {
    DVec3 position;
    Vec3 color;
    float radius = 20.f;
    Vec3 direction{0, 0, 0};  // spot lights (headlights): unit beam direction; zero = point light
    float cos_outer = -2.f;    // cosine of the beam's outer half angle (spot only)
};
constexpr int kMaxPointLights = 32;

struct SnowSurface {
    float cover=0,tint=0,aurora=0;
    unsigned count=0;
    Vec4 marks[32]{};   // world XZ, direction XZ (double length for rake passes)
};

struct Lighting {
    Vec3 sun_dir = normalize(Vec3{0.45f, 0.75f, 0.35f});  // towards the sun
    Vec3 sun_color{1.0f, 0.95f, 0.86f};
    float sun_intensity = 3.2f;
    Vec3 sky_zenith{0.22f, 0.42f, 0.78f}, sky_horizon{0.66f, 0.76f, 0.88f}, ground{0.28f, 0.26f, 0.23f};
    float exposure = 1.0f, fog_density = 0.0012f, ambient = 1.0f, shadow_strength = 1.0f;
    float lights_on = 0.0f;  // V1.2: 0 by day .. 1 at night; scales emissive materials (lamps, lit windows)
    std::vector<PointLight> lights;  // V1.2: up to kMaxPointLights, nearest the camera (Game::fill_lights)
    int debug_view = 0;  // 0 lit, 1 normals, 2 albedo
    bool far_terrain = false;  // V1.5: the world has base terrain; haze thins with distance
    bool volumetric_clouds = false;  // V1.5 county sky; bounded sky-only volume integration
    bool ambient_occlusion = false;  // V1.5 county worlds: screen-space occlusion of the opaque scene (needs MSAA)
    SnowSurface snow;
    bool expedition = false;  // pin-local fog, shore shading and weather
    float wetness = 0.0f;  // V1.4: 0 dry .. 1 soaked (darker porous materials, glossier surfaces, puddles)
};

// One instance of one mesh LOD. `materials` holds one material per mesh material slot.
struct DrawInstance {
    const GpuMesh* mesh = nullptr;
    std::uint32_t lod = 0;
    const std::vector<const GpuMaterial*>* materials = nullptr;
    float rows[12];        // 3x4 affine (camera-relative world), rows: x, y, z
    float extra[4] = {0, 0, 0, 0};
    Vec3 center;           // camera-relative bounding sphere for shadow culling
    float radius = 0;
    bool cast_shadow = true;
    bool visible = true;   // in the camera view (shadow-only casters have visible = false)
};

class Renderer {
public:
    Renderer();
    ~Renderer();
    bool init(SDL_Window* window, const RenderSettings& settings);
    void shutdown();
    void resize(int width, int height);
    int width() const;
    int height() const;
    const RenderSettings& settings() const;
    RenderSettings& settings();

    // dynamic = true: the vertex buffer can be rewritten with update_mesh_vertices (CPU-skinned characters,
    // ADR-018); same vertex layout and pipelines as static meshes.
    std::shared_ptr<GpuMesh> create_mesh(const MeshData& data, const std::string& name, bool dynamic = false);
    // Replaces all vertices of a dynamic mesh (count must equal the mesh's vertex count).
    void update_mesh_vertices(GpuMesh& mesh, const MeshVertex* vertices, std::size_t count);
    std::shared_ptr<GpuTexture> create_texture(const DdsImage& image, const std::string& name, std::uint32_t source_first_mip);
    // Upload exactly one selected mip. channel: 0 RGBA, 1 opaque RGB, 2 alpha as greyscale.
    // channel 0 RGBA, 1 RGB, 2 alpha; wrap repeats UVs outside 0..1 (model previews of tiling textures).
    std::shared_ptr<GpuUiImage> create_ui_image(const DdsImage& image, std::uint32_t mip, int channel, bool wrap = false);
    std::shared_ptr<GpuMaterial> create_material(const MaterialDef& def, std::shared_ptr<GpuTexture> base,
                                                 std::shared_ptr<GpuTexture> normal, std::shared_ptr<GpuTexture> orm);
    // Rebinds textures of an existing material (texture residency change). Old textures are released
    // after the GPU has finished with them (Diligent deferred release).
    void update_material_textures(GpuMaterial& m, std::shared_ptr<GpuTexture> base,
                                  std::shared_ptr<GpuTexture> normal, std::shared_ptr<GpuTexture> orm);
    std::shared_ptr<GpuMaterial> create_water_material(const float rgba[4]);
    // V1.3 ADR-024: layered terrain (splat + up to 4 layer materials tiled in world metres). Without the terrain
    // pipeline it falls back to an ordinary material of the first layer.
    std::shared_ptr<GpuMaterial> create_terrain_material(const MaterialDef& def, const std::vector<const MaterialDef*>& layers);
    // layers: base, normal, orm of layer 0..3 (nullptr = flat default)
    // R soil, G path, B cleared, A play::Surface (255 if absent). 25 cm texels, repeating every 128 m.
    // The terrain is shaded by it and groundcover does not stand on it. Call before the scene is drawn.
    static constexpr std::uint32_t kGroundMap = 512;
    void set_ground_map(const std::uint8_t* rgba);
    void update_terrain_textures(GpuMaterial& m, std::shared_ptr<GpuTexture> splat,
                                 const std::array<std::shared_ptr<GpuTexture>, 12>& layers);

    // Frame: begin -> submit -> end. The caller performs visibility and LOD selection.
    void begin_frame(Camera& camera, const Lighting& lighting, double time_s);
    void submit(const DrawInstance& instance);
    void submit_water(const GpuMesh* mesh, const GpuMaterial* material, const float rows[12], const float extra[4]);
    // One bit per 25 cm cell in a 16 m square. Replaced cells are omitted
    // from the coarse surface, including cells that have completely dried.
    struct WaterMask {
        int32_t x=0,z=0,active=0,cameraDepthMm=0;
        std::array<uint32_t,128> bits{};
    };
    void set_water_mask(const WaterMask& mask);
    void particle(Vec3 p,float width,float height,Vec3 rgb,float opacity,bool glow=false,float tilt=0);
    // A camera-facing sprite showing one frame of a flipbook atlas (set_fx_atlas): `cell` is the frame's
    // rectangle in the atlas as u, v, width, height (0..1). Glowing frames add light; the others blend.
    void set_fx_atlas(std::shared_ptr<GpuTexture> atlas);
    bool has_fx_atlas() const;
    void flipbook(Vec3 p,float width,float height,const float cell[4],Vec3 rgb,float opacity,bool glow,float tilt=0);
    void line(const Vec3& a, const Vec3& b, std::uint32_t abgr);
    void box(const AABB& local, const Mat4& to_camera_relative, std::uint32_t abgr);
    void end_frame();  // shadows, opaque, mask, sky, water, blend, lines, UI, present
    // Copy the next presented frame to the CPU (RGBA8). Used by automated visual checks.
    void request_capture();
    bool take_capture(std::vector<std::uint8_t>& rgba, int& w, int& h);

    const GpuStats& stats() const;
    bool imgui_ready() const;
    // Converts a projected LOD error threshold into the farthest distance at which a given error is ok.
    float lod_distance(float error_m) const;

    struct Impl;
private:
    std::unique_ptr<Impl> d_;
};

}  // namespace bm
