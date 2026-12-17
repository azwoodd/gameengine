#include "Renderer.hpp"

#include "Shaders.hpp"

#include <SDL3/SDL.h>
#include <imgui.h>

#include <algorithm>
#include <cstring>
#include <unordered_map>

#include "DeviceContext.h"
#include "RefCntAutoPtr.hpp"
#include "RenderDevice.h"
#include "SwapChain.h"
#include "MapHelper.hpp"
#include "DurationQueryHelper.hpp"
// The native D3D headers must precede Diligent's D3D interface headers: RenderDeviceD3D11.h/D3D12.h use
// ID3D11Device/ID3D12Device etc. without including them (MSVC build failure found on the development PC).
#if D3D11_SUPPORTED
#    include <d3d11.h>
#    include "EngineFactoryD3D11.h"
#    include "RenderDeviceD3D11.h"
#endif
#if D3D12_SUPPORTED
#    include <d3d12.h>
#    include "EngineFactoryD3D12.h"
#    include "RenderDeviceD3D12.h"
#endif
#if VULKAN_SUPPORTED
#    include <volk.h>
#    include "EngineFactoryVk.h"
#    include "RenderDeviceVk.h"
#endif
#if defined(_WIN32)
#    include <dxgi1_4.h>
#endif

namespace bm {

using namespace Diligent;

const char* backend_name(Backend b) {
    switch (b) {
        case Backend::D3D11: return "d3d11";
        case Backend::D3D12: return "d3d12";
        case Backend::Vulkan: return "vulkan";
    }
    return "?";
}

struct GpuMeshImpl {
    RefCntAutoPtr<IBuffer> vb, ib;
    std::size_t vertex_count = 0;
    bool dynamic = false;
};
struct GpuTextureImpl {
    RefCntAutoPtr<ITexture> tex;
    ITextureView* srv = nullptr;
};
struct GpuMaterialImpl {
    RefCntAutoPtr<IBuffer> cb;
    RefCntAutoPtr<IShaderResourceBinding> srb;         // main pass (pipeline chosen by alpha mode)
    RefCntAutoPtr<IShaderResourceBinding> shadow_srb;  // alpha-mask shadow pass
    bool water = false;
    IPipelineState* pso = nullptr;  // V1.3: a material with its own main-pass pipeline (layered terrain)
};
GpuMesh::~GpuMesh() = default;
GpuTexture::~GpuTexture() = default;
GpuMaterial::~GpuMaterial() = default;

namespace {

struct InstanceData {
    float rows[12];
    float extra[4];
};
static_assert(sizeof(InstanceData) == 64);
constexpr Uint32 kInstanceBlock = 16384;  // instances per dynamic map (1 MiB)
constexpr Uint32 kLineBlock = 65536;      // line vertices per dynamic map

struct LineVertex {
    float x, y, z;
    std::uint32_t color;
};

struct FrameCB {
    float view_proj[16];
    float shadow_view_proj[3][16];
    float cascade_end[4];
    float sun_dir[4];
    float sun_color[4];
    float sky_zenith[4];
    float sky_horizon[4];
    float ground[4];
    float params[4];
    float view_forward[4];
    float params2[4];
    float light_count[4];             // V1.2: x = number of point lights
    float light_pos[kMaxPointLights][4];    // xyz camera-relative, w radius
    float light_color[kMaxPointLights][4];  // rgb (intensity included)
    float light_dir[kMaxPointLights][4];    // xyz spot direction, w cos outer angle (-2 = point light)
    float camera_pos[4];                    // V1.3: camera world position (terrain world-space tiling)
    float snow[4];
    Vec4 snow_marks[32];
    float weather[4];                       // V1.4: x wetness 0..1, y shadow cascade blend band (0 = off)
    Renderer::WaterMask water_mask;
};
struct MaterialCB {
    float base_color[4];
    float material[4];
    float uv[3][2][4] = {{{1, 0, 0, 0}, {0, 1, 0, 0}}, {{1, 0, 0, 0}, {0, 1, 0, 0}}, {{1, 0, 0, 0}, {0, 1, 0, 0}}};
    float variation[2][4] = {{0, 0, 0, 0}, {0, 0, 0, 0}};  // V1.4 Phase T.7 (all zero: no variation)
    float window[3][4] = {{0, 0, 0, 0}, {0, 0, 0, 0}, {0, 0, 0, 0}};  // V1.5 Window material (WINDOW pipeline only)
};
struct TerrainCB {  // V1.3 ADR-024: MaterialCB followed by the layer factors (shader cbMaterial with TERRAIN=1)
    float base_color[4];
    float material[4];
    float layer_tint[4][4];  // rgb base-colour factor, a roughness factor
    float layer_tile[4];     // 1 / tile metres
    float layer_metal[4];    // metallic factor per layer
    float layer_info[4];     // x = layer count
};
static const char* kTerrainLayerVars[12] = {"g_L0Base", "g_L0Normal", "g_L0ORM", "g_L1Base", "g_L1Normal", "g_L1ORM",
                                            "g_L2Base", "g_L2Normal", "g_L2ORM", "g_L3Base", "g_L3Normal", "g_L3ORM"};

TEXTURE_FORMAT to_diligent(DxgiFormat f) {
    switch (f) {
        case DxgiFormat::R8G8B8A8_UNORM: return TEX_FORMAT_RGBA8_UNORM;
        case DxgiFormat::R8G8B8A8_UNORM_SRGB: return TEX_FORMAT_RGBA8_UNORM_SRGB;
        case DxgiFormat::BC1_UNORM: return TEX_FORMAT_BC1_UNORM;
        case DxgiFormat::BC1_UNORM_SRGB: return TEX_FORMAT_BC1_UNORM_SRGB;
        case DxgiFormat::BC3_UNORM: return TEX_FORMAT_BC3_UNORM;
        case DxgiFormat::BC3_UNORM_SRGB: return TEX_FORMAT_BC3_UNORM_SRGB;
        case DxgiFormat::BC4_UNORM: return TEX_FORMAT_BC4_UNORM;
        case DxgiFormat::BC5_UNORM: return TEX_FORMAT_BC5_UNORM;
        case DxgiFormat::BC6H_UF16: return TEX_FORMAT_BC6H_UF16;
        case DxgiFormat::BC7_UNORM: return TEX_FORMAT_BC7_UNORM;
        case DxgiFormat::BC7_UNORM_SRGB: return TEX_FORMAT_BC7_UNORM_SRGB;
    }
    return TEX_FORMAT_UNKNOWN;
}

// HLSL cbuffer matrices are column-major by default; our matrices are row-major with row vectors
// (mul(v, M)), so upload the transpose (as Diligent's samples do).
void store(float* dst, const Mat4& m) {
    Mat4 t = m.transposed();
    std::memcpy(dst, &t.m[0][0], 64);
}
void store4(float* dst, Vec3 v, float w) { dst[0] = v.x; dst[1] = v.y; dst[2] = v.z; dst[3] = w; }

enum class Pass { Opaque, Mask, Blend };

struct UiTexture {
    RefCntAutoPtr<ITexture> tex;
    RefCntAutoPtr<IShaderResourceBinding> srb;
    RefCntAutoPtr<IPipelineState> pipeline; // optional editor preview pipeline; null uses normal ImGui
};

}  // namespace

struct GpuUiImageImpl {
    UiTexture ui;
    RefCntAutoPtr<IBuffer> constants;
};
GpuUiImage::~GpuUiImage() = default;
std::uintptr_t GpuUiImage::texture_id() const { return reinterpret_cast<std::uintptr_t>(&impl->ui); }

struct Renderer::Impl {
    RefCntAutoPtr<IPipelineState> pso_ui_preview;
    RenderSettings settings;
    SDL_Window* window = nullptr;
    RefCntAutoPtr<IRenderDevice> device;
    RefCntAutoPtr<IDeviceContext> ctx;
    RefCntAutoPtr<ISwapChain> swap;
    RefCntAutoPtr<IEngineFactory> factory;
    TEXTURE_FORMAT color_format = TEX_FORMAT_RGBA8_UNORM_SRGB, depth_format = TEX_FORMAT_D32_FLOAT;
    Uint8 samples = 1;                                   // V1.3 MSAA: scene passes render here, then resolve
    RefCntAutoPtr<ITexture> msaa_color, msaa_depth;
    void ensure_msaa_targets();
    // V1.5 ambient occlusion: half-resolution occlusion from the MSAA depth, multiplied into the opaque scene
    RefCntAutoPtr<IPipelineState> pso_ao, pso_ao_apply;
    RefCntAutoPtr<IShaderResourceBinding> srb_ao, srb_ao_apply;
    RefCntAutoPtr<IBuffer> cb_ao;
    RefCntAutoPtr<ITexture> ao_target;
    void ambient_occlusion(ITextureView* rtv, ITextureView* dsv, const Viewport& vp);

    RefCntAutoPtr<IPipelineState> pso[3];        // opaque, mask, blend
    RefCntAutoPtr<IPipelineState> pso_shadow, pso_shadow_mask, pso_water, pso_sea, pso_sky, pso_lines, pso_ui;
    RefCntAutoPtr<IPipelineState> pso_terrain;  // V1.3 ADR-024 (opaque, layered)
    RefCntAutoPtr<IPipelineState> pso_window;   // V1.5 native interior-mapped Window material (opaque)
    RefCntAutoPtr<IShaderResourceBinding> srb_shadow, srb_sky, srb_lines;
    RefCntAutoPtr<IBuffer> cb_frame, cb_shadow, cb_sky, cb_ui;
    RefCntAutoPtr<ITexture> ground_map;  // worked ground, see set_ground_map
    RefCntAutoPtr<IBuffer> instances, line_vb, ui_vb, ui_ib;
    Uint64 ui_vb_size = 0, ui_ib_size = 0;
    RefCntAutoPtr<ITexture> shadow_map;
    RefCntAutoPtr<ITexture> white, flat_normal, black;
    std::unique_ptr<DurationQueryHelper> gpu_timer;
    std::unique_ptr<DurationQueryHelper> pass_timer[3];  // V1.3: shadow, scene, transparent + UI
    GpuStats stats;

    Camera* camera = nullptr;
    Lighting lighting;
    double time_s = 0;
    Mat4 cascade_vp[3];
    float cascade_radius[3]{};
    Vec3 cascade_center_ls[3];
    float cascade_end[3]{};
    std::vector<DrawInstance> draws;
    struct WaterDraw {
        const GpuMesh* mesh;
        const GpuMaterial* material;
        InstanceData inst;
    };
    std::vector<WaterDraw> water;
    Renderer::WaterMask water_mask;
    struct ParticleVertex { Vec3 p; float u,v; Vec3 rgb; float alpha; };
    static_assert(sizeof(ParticleVertex)==9*sizeof(float));
    std::vector<ParticleVertex> sprites[4];  // vapour, glow, flipbook blended, flipbook glowing
    RefCntAutoPtr<IPipelineState> fx[4];
    RefCntAutoPtr<IShaderResourceBinding> fxBinding[4];
    std::shared_ptr<GpuTexture> fxAtlas;
    size_t spriteCount() const { return sprites[0].size()+sprites[1].size()+sprites[2].size()+sprites[3].size(); }
    RefCntAutoPtr<IBuffer> fxBuffer;
    void drawParticles();
    std::vector<LineVertex> lines;
    bool capture_requested = false;
    RefCntAutoPtr<ITexture> capture_staging;
    bool capture_ready = false;
    std::vector<UiTexture*> ui_textures;
    std::uint64_t frame = 0;

    bool create_device(SDL_Window* win);
    bool create_pipelines();
    RefCntAutoPtr<IShader> shader(SHADER_TYPE type, const char* name, const std::string& src, bool alpha_mask = false,
                                  bool terrain = false, bool window = false);
    RefCntAutoPtr<ITexture> solid_texture(std::uint8_t r, std::uint8_t g, std::uint8_t b, std::uint8_t a, const char* name);
    void compute_cascades();
    void draw_mesh_pass(Pass pass, const std::vector<std::pair<std::uint32_t, std::uint32_t>>& items);
    void shadow_pass();
    void draw_lines();
    void draw_ui();
    void query_vram();
    void query_driver();
    bool vk_budget_supported = false, vk_checked = false;
};

Renderer::Renderer() : d_(std::make_unique<Impl>()) {}
Renderer::~Renderer() { shutdown(); }
const GpuStats& Renderer::stats() const { return d_->stats; }
const RenderSettings& Renderer::settings() const { return d_->settings; }
RenderSettings& Renderer::settings() { return d_->settings; }
int Renderer::width() const { return d_->swap ? int(d_->swap->GetDesc().Width) : 0; }
int Renderer::height() const { return d_->swap ? int(d_->swap->GetDesc().Height) : 0; }
bool Renderer::imgui_ready() const { return d_->pso_ui != nullptr; }

float Renderer::lod_distance(float error_m) const {
    float h = float(std::max(1, height()));
    float k = h / (2.f * std::tan(d_->settings.fov_y_deg * kPi / 360.f));
    return error_m * k / std::max(0.05f, d_->settings.lod_pixel_error);
}

bool Renderer::init(SDL_Window* window, const RenderSettings& settings) {
    d_->settings = settings;
    d_->window = window;
    if (!d_->create_device(window)) return false;
    d_->color_format = d_->swap->GetDesc().ColorBufferFormat;
    {   // V1.3 MSAA: the largest supported count <= the setting, for both the colour and the depth format
        const auto& ci = d_->device->GetTextureFormatInfoExt(d_->color_format);
        const auto& di = d_->device->GetTextureFormatInfoExt(d_->depth_format);
        Uint32 supported = Uint32(ci.SampleCounts) & Uint32(di.SampleCounts);
        Uint8 want = Uint8(std::max(1, std::min(8, settings.msaa)));
        while (want > 1 && !(supported & want)) want >>= 1;
        d_->samples = want;
        d_->stats.msaa = want;
        if (want != settings.msaa && settings.msaa > 1)
            BM_INFO("MSAA %dx requested, %ux used (device support)", settings.msaa, unsigned(want));
    }
    d_->depth_format = d_->swap->GetDesc().DepthBufferFormat;
    if (!d_->create_pipelines()) return false;
    const auto& ai = d_->device->GetAdapterInfo();
    d_->stats.adapter = ai.Description;
    d_->stats.api = backend_name(settings.backend);
    d_->stats.driver = format("vendor 0x%04x device 0x%04x, adapter-reported local %llu MiB", unsigned(ai.VendorId), unsigned(ai.DeviceId),
                              (unsigned long long)(ai.Memory.LocalMemory >> 20));
    d_->stats.driver_version = "unavailable";
    {
        const auto& f = d_->device->GetDeviceInfo().Features;
        d_->stats.capabilities = format("duration_queries=%d timestamp_queries=%d bc_compression=%d", int(f.DurationQueries),
                                        int(f.TimestampQueries), int(f.TextureCompressionBC));
    }
    d_->query_driver();
    BM_INFO("renderer: %s on %s (%s)", backend_name(settings.backend), d_->stats.adapter.c_str(), d_->stats.driver.c_str());
    if (d_->device->GetDeviceInfo().Features.DurationQueries)
    {
        d_->gpu_timer = std::make_unique<DurationQueryHelper>(d_->device, 4);
        for (auto& t : d_->pass_timer) t = std::make_unique<DurationQueryHelper>(d_->device, 4);
    }
    else
        BM_WARN("GPU duration queries unsupported; GPU frame time will not be reported");
    return true;
}

void Renderer::shutdown() {
    if (!d_->device) return;
    if (d_->ctx) d_->ctx->WaitForIdle();
    for (auto* t : d_->ui_textures) delete t;
    d_->ui_textures.clear();
    if (ImGui::GetCurrentContext()) {
        for (ImTextureData* tex : ImGui::GetPlatformIO().Textures) {
            tex->SetTexID(ImTextureID_Invalid);
            tex->SetStatus(ImTextureStatus_Destroyed);
        }
    }
    d_->gpu_timer.reset();
    d_->swap.Release();
    d_->ctx.Release();
    d_->device.Release();
}

bool Renderer::Impl::create_device(SDL_Window* win) {
    SDL_PropertiesID props = SDL_GetWindowProperties(win);
    SwapChainDesc scd;
    scd.ColorBufferFormat = TEX_FORMAT_RGBA8_UNORM_SRGB;
    scd.DepthBufferFormat = TEX_FORMAT_D32_FLOAT;
    scd.BufferCount = 3;
    DeviceFeatures features;
    features.TimestampQueries = DEVICE_FEATURE_STATE_OPTIONAL;
    features.DurationQueries = DEVICE_FEATURE_STATE_OPTIONAL;
    features.TextureCompressionBC = DEVICE_FEATURE_STATE_ENABLED;
#if defined(_WIN32)
    Win32NativeWindow native{SDL_GetPointerProperty(props, SDL_PROP_WINDOW_WIN32_HWND_POINTER, nullptr)};
#else
    LinuxNativeWindow native;
    native.WindowId = Uint32(SDL_GetNumberProperty(props, SDL_PROP_WINDOW_X11_WINDOW_NUMBER, 0));
    native.pDisplay = SDL_GetPointerProperty(props, SDL_PROP_WINDOW_X11_DISPLAY_POINTER, nullptr);
    if (!native.WindowId || !native.pDisplay) {
        BM_ERROR("SDL window is not an X11 window (set SDL_VIDEO_DRIVER=x11)");
        return false;
    }
#endif
    switch (settings.backend) {
#if D3D11_SUPPORTED
        case Backend::D3D11: {
            auto* f = GetEngineFactoryD3D11();
            factory = f;
            EngineD3D11CreateInfo ci;
            ci.Features = features;
            ci.EnableValidation = settings.validation;
            f->CreateDeviceAndContextsD3D11(ci, &device, &ctx);
            if (!device) return false;
            f->CreateSwapChainD3D11(device, ctx, scd, FullScreenModeDesc{}, native, &swap);
            break;
        }
#endif
#if D3D12_SUPPORTED
        case Backend::D3D12: {
            auto* f = GetEngineFactoryD3D12();
            factory = f;
            if (!f->LoadD3D12()) {
                BM_ERROR("failed to load d3d12.dll");
                return false;
            }
            EngineD3D12CreateInfo ci;
            ci.Features = features;
            ci.EnableValidation = settings.validation;
            ci.DynamicHeapPageSize = 4 << 20;
            f->CreateDeviceAndContextsD3D12(ci, &device, &ctx);
            if (!device) return false;
            f->CreateSwapChainD3D12(device, ctx, scd, FullScreenModeDesc{}, native, &swap);
            break;
        }
#endif
#if VULKAN_SUPPORTED
        case Backend::Vulkan: {
            auto* f = GetEngineFactoryVk();
            factory = f;
            EngineVkCreateInfo ci;
            ci.Features = features;
            ci.EnableValidation = settings.validation;
            ci.DynamicHeapSize = 64 << 20;
            ci.DynamicHeapPageSize = 1 << 20;
            f->CreateDeviceAndContextsVk(ci, &device, &ctx);
            if (!device) return false;
            f->CreateSwapChainVk(device, ctx, scd, native, &swap);
            break;
        }
#endif
        default:
            BM_ERROR("backend %s is not compiled into this build", backend_name(settings.backend));
            return false;
    }
    if (!swap) {
        BM_ERROR("swap chain creation failed");
        return false;
    }
    swap->SetMaximumFrameLatency(2);
    return true;
}

RefCntAutoPtr<IShader> Renderer::Impl::shader(SHADER_TYPE type, const char* name, const std::string& src, bool alpha_mask,
                                              bool terrain, bool window) {
    ShaderCreateInfo ci;
    ci.SourceLanguage = SHADER_SOURCE_LANGUAGE_HLSL;
    ci.Desc.ShaderType = type;
    ci.Desc.Name = name;
    ci.Desc.UseCombinedTextureSamplers = true;
    ci.EntryPoint = "main";
    ci.Source = src.c_str();
    ci.SourceLength = src.size();
    ShaderMacro macros[] = {{"ALPHA_MASK", alpha_mask ? "1" : "0"}, {"TERRAIN", terrain ? "1" : "0"},
                            {"WINDOW", window ? "1" : "0"}};
    ci.Macros = {macros, 3};
    RefCntAutoPtr<IShader> s;
    RefCntAutoPtr<IDataBlob> errors;
    device->CreateShader(ci, &s, &errors);
    if (!s) {
        BM_ERROR("shader %s failed: %s", name, errors ? static_cast<const char*>(errors->GetConstDataPtr()) : "?");
    }
    return s;
}

RefCntAutoPtr<ITexture> Renderer::Impl::solid_texture(std::uint8_t r, std::uint8_t g, std::uint8_t b, std::uint8_t a, const char* name) {
    std::uint32_t px[16];
    for (auto& p : px) p = std::uint32_t(r) | std::uint32_t(g) << 8 | std::uint32_t(b) << 16 | std::uint32_t(a) << 24;
    TextureDesc td;
    td.Name = name;
    td.Type = RESOURCE_DIM_TEX_2D;
    td.Width = td.Height = 4;
    td.Format = TEX_FORMAT_RGBA8_UNORM;
    td.Usage = USAGE_IMMUTABLE;
    td.BindFlags = BIND_SHADER_RESOURCE;
    TextureSubResData sub{px, 16};
    TextureData data{&sub, 1};
    RefCntAutoPtr<ITexture> t;
    device->CreateTexture(td, &data, &t);
    return t;
}

bool Renderer::Impl::create_pipelines() {
    auto dyn_cb = [&](const char* name, Uint64 size) {
        BufferDesc bd;
        bd.Name = name;
        bd.Size = size;
        bd.Usage = USAGE_DYNAMIC;
        bd.BindFlags = BIND_UNIFORM_BUFFER;
        bd.CPUAccessFlags = CPU_ACCESS_WRITE;
        RefCntAutoPtr<IBuffer> b;
        device->CreateBuffer(bd, nullptr, &b);
        return b;
    };
    cb_frame = dyn_cb("cbFrame", sizeof(FrameCB));
    cb_shadow = dyn_cb("cbShadowPass", 80);
    cb_sky = dyn_cb("cbSky", 64);
    cb_ao = dyn_cb("cbAO", 176);
    cb_ui = dyn_cb("cbUI", 64);
    {
        BufferDesc bd;
        bd.Name = "instances";
        bd.Size = Uint64(kInstanceBlock) * sizeof(InstanceData);
        bd.Usage = USAGE_DYNAMIC;
        bd.BindFlags = BIND_VERTEX_BUFFER;
        bd.CPUAccessFlags = CPU_ACCESS_WRITE;
        device->CreateBuffer(bd, nullptr, &instances);
        bd.Name = "debug lines";
        bd.Size = Uint64(kLineBlock) * sizeof(LineVertex);
        device->CreateBuffer(bd, nullptr, &line_vb);
        bd.Name="field particles";
        bd.Size=4096*6*sizeof(ParticleVertex);
        device->CreateBuffer(bd,nullptr,&fxBuffer);
        if (!fxBuffer) return false;
    }
    white = solid_texture(255, 255, 255, 255, "white");
    black = solid_texture(0, 0, 0, 255, "black");
    flat_normal = solid_texture(128, 128, 255, 255, "flat normal");
    {
        TextureDesc td;
        td.Name = "shadow cascades";
        td.Type = RESOURCE_DIM_TEX_2D;
        td.Width = Uint32(settings.shadow_resolution * 3);
        td.Height = Uint32(settings.shadow_resolution);
        td.Format = TEX_FORMAT_D32_FLOAT;
        td.BindFlags = BIND_DEPTH_STENCIL | BIND_SHADER_RESOURCE;
        td.ClearValue.Format = TEX_FORMAT_D32_FLOAT;
        td.ClearValue.DepthStencil.Depth = 1.f;
        device->CreateTexture(td, nullptr, &shadow_map);
        stats.other_bytes += Uint64(td.Width) * td.Height * 4;
    }

    std::string common = shaders::kCommon;
    auto vs_mesh = shader(SHADER_TYPE_VERTEX, "mesh VS", common + shaders::kWind + shaders::kMeshVS);
    auto ps_mesh = shader(SHADER_TYPE_PIXEL, "mesh PS", common + shaders::kMeshPS, false);
    auto ps_mask = shader(SHADER_TYPE_PIXEL, "mesh mask PS", common + shaders::kMeshPS, true);
    auto ps_terrain = shader(SHADER_TYPE_PIXEL, "terrain PS", common + shaders::kMeshPS, false, true);
    auto ps_window = shader(SHADER_TYPE_PIXEL, "window PS", common + shaders::kMeshPS, false, false, true);
    auto vs_shadow = shader(SHADER_TYPE_VERTEX, "shadow VS", std::string(shaders::kWind) + shaders::kShadowVS);
    auto ps_shadow_mask = shader(SHADER_TYPE_PIXEL, "shadow mask PS", shaders::kShadowMaskPS);
    auto vs_sky = shader(SHADER_TYPE_VERTEX, "sky VS", shaders::kSkyVS);
    auto ps_sky = shader(SHADER_TYPE_PIXEL, "sky PS", common + shaders::kSkyPS);
    auto vs_water = shader(SHADER_TYPE_VERTEX, "water VS", common + "\n#define WATER_VERTEX 1\n" + shaders::kMeshVS);
    auto ps_water = shader(SHADER_TYPE_PIXEL, "water PS", common + shaders::kWaterPS);
    auto vs_line = shader(SHADER_TYPE_VERTEX, "line VS", common + shaders::kLineVS);
    auto ps_line = shader(SHADER_TYPE_PIXEL, "line PS", shaders::kLinePS);
    auto vs_ui = shader(SHADER_TYPE_VERTEX, "ui VS", shaders::kImGuiVS);
    auto ps_ui = shader(SHADER_TYPE_PIXEL, "ui PS", shaders::kImGuiPS);
    for (auto* s : {vs_mesh.RawPtr(), ps_mesh.RawPtr(), ps_mask.RawPtr(), vs_shadow.RawPtr(), ps_shadow_mask.RawPtr(), vs_sky.RawPtr(),
                    ps_sky.RawPtr(), vs_water.RawPtr(), ps_water.RawPtr(), vs_line.RawPtr(), ps_line.RawPtr(), vs_ui.RawPtr(), ps_ui.RawPtr()})
        if (!s) return false;

    LayoutElement mesh_layout[] = {
        LayoutElement{0, 0, 3, VT_FLOAT32, False},
        LayoutElement{1, 0, 3, VT_FLOAT32, False},
        LayoutElement{2, 0, 4, VT_FLOAT32, False},
        LayoutElement{3, 0, 2, VT_FLOAT32, False},
        LayoutElement{4, 1, 4, VT_FLOAT32, False, INPUT_ELEMENT_FREQUENCY_PER_INSTANCE},
        LayoutElement{5, 1, 4, VT_FLOAT32, False, INPUT_ELEMENT_FREQUENCY_PER_INSTANCE},
        LayoutElement{6, 1, 4, VT_FLOAT32, False, INPUT_ELEMENT_FREQUENCY_PER_INSTANCE},
        LayoutElement{7, 1, 4, VT_FLOAT32, False, INPUT_ELEMENT_FREQUENCY_PER_INSTANCE},
    };
    SamplerDesc aniso;
    aniso.MinFilter = aniso.MagFilter = aniso.MipFilter = FILTER_TYPE_ANISOTROPIC;
    aniso.AddressU = aniso.AddressV = aniso.AddressW = TEXTURE_ADDRESS_WRAP;
    aniso.MaxAnisotropy = 8;
    SamplerDesc cmp;
    cmp.MinFilter = cmp.MagFilter = cmp.MipFilter = FILTER_TYPE_COMPARISON_LINEAR;
    cmp.AddressU = cmp.AddressV = cmp.AddressW = TEXTURE_ADDRESS_CLAMP;
    cmp.ComparisonFunc = COMPARISON_FUNC_LESS_EQUAL;
    SamplerDesc linear_clamp;
    linear_clamp.MinFilter = linear_clamp.MagFilter = linear_clamp.MipFilter = FILTER_TYPE_LINEAR;
    linear_clamp.AddressU = linear_clamp.AddressV = linear_clamp.AddressW = TEXTURE_ADDRESS_CLAMP;

    {
        TextureDesc td;
        td.Name = "worked ground";
        td.Type = RESOURCE_DIM_TEX_2D;
        td.Width = td.Height = Renderer::kGroundMap;
        td.MipLevels = 1;
        td.Format = TEX_FORMAT_RGBA8_UNORM;
        td.Usage = USAGE_DEFAULT;
        td.BindFlags = BIND_SHADER_RESOURCE;
        std::vector<std::uint32_t> none(std::size_t(td.Width) * td.Height, 0xff000000u);  // alpha 1: there is no map
        TextureSubResData sub{none.data(), Uint64(4) * td.Width};
        TextureData data{&sub, 1};
        device->CreateTexture(td, &data, &ground_map);
        if (!ground_map) return false;
        StateTransitionDesc ready{ground_map, RESOURCE_STATE_UNKNOWN, RESOURCE_STATE_SHADER_RESOURCE, STATE_TRANSITION_FLAG_UPDATE_STATE};
        ctx->TransitionResourceStates(1, &ready);
    }
    auto bind_ground = [&](IPipelineState* p) {
        for (auto stage : {SHADER_TYPE_VERTEX, SHADER_TYPE_PIXEL})
            if (auto* v = p->GetStaticVariableByName(stage, "g_GroundMap")) v->Set(ground_map->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
    };

    auto base_pipeline = [&](GraphicsPipelineStateCreateInfo& ci, const char* name) {
        ci.PSODesc.Name = name;
        ci.PSODesc.PipelineType = PIPELINE_TYPE_GRAPHICS;
        ci.GraphicsPipeline.NumRenderTargets = 1;
        ci.GraphicsPipeline.RTVFormats[0] = color_format;
        ci.GraphicsPipeline.DSVFormat = depth_format;
        ci.GraphicsPipeline.PrimitiveTopology = PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
        ci.GraphicsPipeline.DepthStencilDesc.DepthEnable = True;
        ci.GraphicsPipeline.DepthStencilDesc.DepthFunc = COMPARISON_FUNC_GREATER_EQUAL;  // reversed Z
        ci.PSODesc.ResourceLayout.DefaultVariableType = SHADER_RESOURCE_VARIABLE_TYPE_STATIC;
        // glTF/Blender front faces are counter-clockwise as seen by the viewer; D3D's default would
        // treat them as back faces. (Facing is visual orientation, independent of axis conventions.)
        ci.GraphicsPipeline.RasterizerDesc.FrontCounterClockwise = True;
        ci.GraphicsPipeline.SmplDesc.Count = samples;  // V1.3: scene passes (shadow and UI reset it to 1)
    };

    // Lit mesh pipelines.
    ShaderResourceVariableDesc mesh_vars[] = {
        {SHADER_TYPE_PIXEL, "cbMaterial", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE},
        {SHADER_TYPE_PIXEL, "g_Base", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE},
        {SHADER_TYPE_PIXEL, "g_Normal", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE},
        {SHADER_TYPE_PIXEL, "g_ORM", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE},
    };
    ImmutableSamplerDesc mesh_samplers[] = {
        {SHADER_TYPE_PIXEL, "g_Base", aniso}, {SHADER_TYPE_PIXEL, "g_Normal", aniso},
        {SHADER_TYPE_PIXEL, "g_ORM", aniso}, {SHADER_TYPE_PIXEL, "g_Shadow", cmp}};
    const char* names[3] = {"mesh opaque", "mesh mask", "mesh blend"};
    for (int p = 0; p < 3; ++p) {
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, names[p]);
        ci.GraphicsPipeline.InputLayout = {mesh_layout, 8};
        // BOBBIN_CULL_NONE=1 disables back-face culling (diagnosing winding issues in imported content).
        static const bool cull_none = std::getenv("BOBBIN_CULL_NONE") != nullptr;
        ci.GraphicsPipeline.RasterizerDesc.CullMode = p == 0 && !cull_none ? CULL_MODE_BACK : CULL_MODE_NONE;
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = p != 2;
        if (p == 2) {
            auto& rt = ci.GraphicsPipeline.BlendDesc.RenderTargets[0];
            rt.BlendEnable = True;
            rt.SrcBlend = BLEND_FACTOR_SRC_ALPHA;
            rt.DestBlend = BLEND_FACTOR_INV_SRC_ALPHA;
            rt.SrcBlendAlpha = BLEND_FACTOR_ONE;
            rt.DestBlendAlpha = BLEND_FACTOR_INV_SRC_ALPHA;
        }
        ci.pVS = vs_mesh;
        ci.pPS = p == 1 ? ps_mask : ps_mesh;
        ci.PSODesc.ResourceLayout.Variables = mesh_vars;
        ci.PSODesc.ResourceLayout.NumVariables = 4;
        ci.PSODesc.ResourceLayout.ImmutableSamplers = mesh_samplers;
        ci.PSODesc.ResourceLayout.NumImmutableSamplers = 4;
        device->CreateGraphicsPipelineState(ci, &pso[p]);
        if (!pso[p]) return false;
        pso[p]->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbFrame")->Set(cb_frame);
        bind_ground(pso[p]);
        pso[p]->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbFrame")->Set(cb_frame);
        pso[p]->GetStaticVariableByName(SHADER_TYPE_PIXEL, "g_Shadow")->Set(shadow_map->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
    }
    // V1.5 Window material: the opaque mesh pipeline (same layout, variables and samplers) with the WINDOW shader.
    if (ps_window) {
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, "mesh window");
        ci.GraphicsPipeline.InputLayout = {mesh_layout, 8};
        // both sides: a hand-placed window plane works whichever way it was stood up (the shader turns it to the viewer)
        ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = True;
        ci.pVS = vs_mesh;
        ci.pPS = ps_window;
        ci.PSODesc.ResourceLayout.Variables = mesh_vars;
        ci.PSODesc.ResourceLayout.NumVariables = 4;
        ci.PSODesc.ResourceLayout.ImmutableSamplers = mesh_samplers;
        ci.PSODesc.ResourceLayout.NumImmutableSamplers = 4;
        device->CreateGraphicsPipelineState(ci, &pso_window);
        if (pso_window) {
            pso_window->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbFrame")->Set(cb_frame);
            bind_ground(pso_window);
            pso_window->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbFrame")->Set(cb_frame);
            if (auto* v = pso_window->GetStaticVariableByName(SHADER_TYPE_PIXEL, "g_Shadow"))
                v->Set(shadow_map->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
        }
    }
    if (!pso_window) BM_WARN("window pipeline unavailable: Window materials draw as ordinary glass");
    // V1.3 layered terrain: the opaque mesh pipeline with the TERRAIN pixel shader (splat + 4 world-tiled layers).
    if (ps_terrain) {
        std::vector<ShaderResourceVariableDesc> tvars(mesh_vars, mesh_vars + 4);
        // g_Base holds the splat (clamped, mip 0); g_Normal and g_ORM are never read, so they have no samplers.
        SamplerDesc linear_wrap = linear_clamp;  // the map of worked ground repeats
        linear_wrap.AddressU = linear_wrap.AddressV = linear_wrap.AddressW = TEXTURE_ADDRESS_WRAP;
        std::vector<ImmutableSamplerDesc> tsamp{{SHADER_TYPE_PIXEL, "g_Base", linear_clamp}, {SHADER_TYPE_PIXEL, "g_GroundMap", linear_wrap}, {SHADER_TYPE_PIXEL, "g_Shadow", cmp}};
        for (const char* n : kTerrainLayerVars) {
            tvars.push_back({SHADER_TYPE_PIXEL, n, SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE});
            tsamp.push_back({SHADER_TYPE_PIXEL, n, aniso});
        }
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, "terrain layered");
        ci.GraphicsPipeline.InputLayout = {mesh_layout, 8};
        ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_BACK;
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = True;
        ci.pVS = vs_mesh;
        ci.pPS = ps_terrain;
        ci.PSODesc.ResourceLayout.Variables = tvars.data();
        ci.PSODesc.ResourceLayout.NumVariables = Uint32(tvars.size());
        ci.PSODesc.ResourceLayout.ImmutableSamplers = tsamp.data();
        ci.PSODesc.ResourceLayout.NumImmutableSamplers = Uint32(tsamp.size());
        device->CreateGraphicsPipelineState(ci, &pso_terrain);
        if (pso_terrain) {
            pso_terrain->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbFrame")->Set(cb_frame);
            bind_ground(pso_terrain);
            pso_terrain->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbFrame")->Set(cb_frame);
            pso_terrain->GetStaticVariableByName(SHADER_TYPE_PIXEL, "g_Shadow")->Set(shadow_map->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
        } else {
            BM_WARN("terrain pipeline unavailable: layered terrain materials draw with their first layer");
        }
    }
    // Water: same vertex path, analytic surface shading.
    {
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, "water");
        ci.GraphicsPipeline.InputLayout = {mesh_layout, 8};
        ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = False;
        auto& rt = ci.GraphicsPipeline.BlendDesc.RenderTargets[0];
        rt.BlendEnable = True;
        rt.SrcBlend = BLEND_FACTOR_SRC_ALPHA;
        rt.DestBlend = BLEND_FACTOR_INV_SRC_ALPHA;
        rt.SrcBlendAlpha = BLEND_FACTOR_ONE;
        rt.DestBlendAlpha = BLEND_FACTOR_INV_SRC_ALPHA;
        ci.pVS = vs_water;
        ci.pPS = ps_water;
        ShaderResourceVariableDesc vars[] = {{SHADER_TYPE_PIXEL, "cbMaterial", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE}};
        ci.PSODesc.ResourceLayout.Variables = vars;
        ci.PSODesc.ResourceLayout.NumVariables = 1;
        device->CreateGraphicsPipelineState(ci, &pso_water);
        if (!pso_water) return false;
        pso_water->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbFrame")->Set(cb_frame);
        pso_water->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbFrame")->Set(cb_frame);
        // Steep swells overlap at eye level. Preserve the nearest crossing
        // regardless of triangle order. Keep thin films and jets composited.
        ci.PSODesc.Name="ocean";
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable=True;
        device->CreateGraphicsPipelineState(ci,&pso_sea);
        if (!pso_sea) return false;
        pso_sea->GetStaticVariableByName(SHADER_TYPE_VERTEX,"cbFrame")->Set(cb_frame);
        pso_sea->GetStaticVariableByName(SHADER_TYPE_PIXEL,"cbFrame")->Set(cb_frame);
    }
    // Shadow depth pipelines (standard Z, slope-scaled bias).
    for (int mask = 0; mask < 2; ++mask) {
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, mask ? "shadow mask" : "shadow");
        ci.GraphicsPipeline.SmplDesc.Count = 1;
        ci.GraphicsPipeline.NumRenderTargets = 0;
        ci.GraphicsPipeline.RTVFormats[0] = TEX_FORMAT_UNKNOWN;
        ci.GraphicsPipeline.DSVFormat = TEX_FORMAT_D32_FLOAT;
        ci.GraphicsPipeline.InputLayout = {mesh_layout, 8};
        ci.GraphicsPipeline.DepthStencilDesc.DepthFunc = COMPARISON_FUNC_LESS_EQUAL;
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = True;
        ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
        ci.GraphicsPipeline.RasterizerDesc.DepthBias = 1;
        ci.GraphicsPipeline.RasterizerDesc.SlopeScaledDepthBias = 1.5f;
        ci.pVS = vs_shadow;
        ci.pPS = mask ? ps_shadow_mask.RawPtr() : nullptr;
        ShaderResourceVariableDesc vars[] = {
            {SHADER_TYPE_PIXEL, "cbMaterial", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE},
            {SHADER_TYPE_PIXEL, "g_Base", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE}};
        ImmutableSamplerDesc samplers[] = {{SHADER_TYPE_PIXEL, "g_Base", aniso}};
        if (mask) {
            ci.PSODesc.ResourceLayout.Variables = vars;
            ci.PSODesc.ResourceLayout.NumVariables = 2;
            ci.PSODesc.ResourceLayout.ImmutableSamplers = samplers;
            ci.PSODesc.ResourceLayout.NumImmutableSamplers = 1;
        }
        auto& target = mask ? pso_shadow_mask : pso_shadow;
        device->CreateGraphicsPipelineState(ci, &target);
        if (!target) return false;
        target->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbShadowPass")->Set(cb_shadow);
        bind_ground(target);
    }
    pso_shadow->CreateShaderResourceBinding(&srb_shadow, true);
    // Sky.
    {
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, "sky");
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = False;
        ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
        ci.pVS = vs_sky;
        ci.pPS = ps_sky;
        device->CreateGraphicsPipelineState(ci, &pso_sky);
        if (!pso_sky) return false;
        pso_sky->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbFrame")->Set(cb_frame);
        pso_sky->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbSky")->Set(cb_sky);
        pso_sky->CreateShaderResourceBinding(&srb_sky, true);
    }
    // V1.5 ambient occlusion (only with MSAA, whose depth target can be read).
    if (samples > 1) {
        std::string cb = shaders::kAoCB;
        auto ps_ao = shader(SHADER_TYPE_PIXEL, "ao PS", cb + shaders::kAoPS);
        auto ps_apply = shader(SHADER_TYPE_PIXEL, "ao apply PS", cb + shaders::kAoApplyPS);
        if (ps_ao && ps_apply) {
            GraphicsPipelineStateCreateInfo ci;
            base_pipeline(ci, "ambient occlusion");
            ci.GraphicsPipeline.RTVFormats[0] = TEX_FORMAT_R8_UNORM;
            ci.GraphicsPipeline.DSVFormat = TEX_FORMAT_UNKNOWN;
            ci.GraphicsPipeline.SmplDesc.Count = 1;
            ci.GraphicsPipeline.DepthStencilDesc.DepthEnable = False;
            ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = False;
            ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
            ci.pVS = vs_sky;
            ci.pPS = ps_ao;
            ShaderResourceVariableDesc vars[] = {{SHADER_TYPE_PIXEL, "g_Depth", SHADER_RESOURCE_VARIABLE_TYPE_DYNAMIC}};
            ci.PSODesc.ResourceLayout.Variables = vars;
            ci.PSODesc.ResourceLayout.NumVariables = 1;
            device->CreateGraphicsPipelineState(ci, &pso_ao);
            GraphicsPipelineStateCreateInfo ca;
            base_pipeline(ca, "ambient occlusion apply");
            ca.GraphicsPipeline.DepthStencilDesc.DepthEnable = False;
            ca.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = False;
            ca.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
            auto& rt = ca.GraphicsPipeline.BlendDesc.RenderTargets[0];
            rt.BlendEnable = True;  // scene * occlusion
            rt.SrcBlend = BLEND_FACTOR_ZERO;
            rt.DestBlend = BLEND_FACTOR_SRC_COLOR;
            rt.SrcBlendAlpha = BLEND_FACTOR_ZERO;
            rt.DestBlendAlpha = BLEND_FACTOR_ONE;
            ca.pVS = vs_sky;
            ca.pPS = ps_apply;
            ShaderResourceVariableDesc avars[] = {{SHADER_TYPE_PIXEL, "g_AO", SHADER_RESOURCE_VARIABLE_TYPE_DYNAMIC}};
            ImmutableSamplerDesc asamplers[] = {{SHADER_TYPE_PIXEL, "g_AO", linear_clamp}};
            ca.PSODesc.ResourceLayout.Variables = avars;
            ca.PSODesc.ResourceLayout.NumVariables = 1;
            ca.PSODesc.ResourceLayout.ImmutableSamplers = asamplers;
            ca.PSODesc.ResourceLayout.NumImmutableSamplers = 1;
            device->CreateGraphicsPipelineState(ca, &pso_ao_apply);
            if (pso_ao && pso_ao_apply) {
                pso_ao->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbAO")->Set(cb_ao);
                pso_ao_apply->GetStaticVariableByName(SHADER_TYPE_PIXEL, "cbAO")->Set(cb_ao);
                pso_ao->CreateShaderResourceBinding(&srb_ao, true);
                pso_ao_apply->CreateShaderResourceBinding(&srb_ao_apply, true);
            } else {
                pso_ao.Release();
                pso_ao_apply.Release();
                BM_INFO("ambient occlusion unavailable on this device");
            }
        }
    }
    // Two blend modes share one camera-facing stream and the opaque depth buffer.
    {
        auto vs=shader(SHADER_TYPE_VERTEX,"field particle VS",common+R"(
struct PSIn {float4 p:SV_POSITION; float2 uv:TEXCOORD; float4 col:COLOR;};
void main(in float3 p:ATTRIB0,in float2 uv:ATTRIB1,in float4 col:ATTRIB2,out PSIn o) {
    o.p=mul(float4(p,1),g_ViewProj); o.uv=uv; o.col=col;
})");
        auto ps=shader(SHADER_TYPE_PIXEL,"field particle PS",R"(
float4 main(float4 p:SV_POSITION,float2 uv:TEXCOORD,float4 col:COLOR):SV_TARGET {
    float t=saturate(1-dot(uv,uv));
    return float4(col.rgb,col.a*t*t);
})");
        if (!vs || !ps) return false;
        for (int i=0;i<2;++i) {
            GraphicsPipelineStateCreateInfo ci;
            base_pipeline(ci,i?"field glow":"field vapour");
            LayoutElement layout[]={LayoutElement{0,0,3,VT_FLOAT32,False},LayoutElement{1,0,2,VT_FLOAT32,False},LayoutElement{2,0,4,VT_FLOAT32,False}};
            ci.GraphicsPipeline.InputLayout={layout,3};
            ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable=False;
            ci.GraphicsPipeline.RasterizerDesc.CullMode=CULL_MODE_NONE;
            auto& rt=ci.GraphicsPipeline.BlendDesc.RenderTargets[0];
            rt.BlendEnable=True;
            rt.SrcBlend=BLEND_FACTOR_SRC_ALPHA;
            rt.DestBlend=i?BLEND_FACTOR_ONE:BLEND_FACTOR_INV_SRC_ALPHA;
            rt.SrcBlendAlpha=BLEND_FACTOR_ZERO;
            rt.DestBlendAlpha=BLEND_FACTOR_ONE;
            ci.pVS=vs;
            ci.pPS=ps;
            device->CreateGraphicsPipelineState(ci,&fx[i]);
            if (!fx[i]) return false;
            fx[i]->GetStaticVariableByName(SHADER_TYPE_VERTEX,"cbFrame")->Set(cb_frame);
            fx[i]->CreateShaderResourceBinding(&fxBinding[i],true);
        }
        // Flipbook frames from one atlas: real fire and smoke footage (Unity Labs CC0, assets/fx-v1).
        auto tps=shader(SHADER_TYPE_PIXEL,"flipbook particle PS",R"(
Texture2D g_Atlas; SamplerState g_Atlas_sampler;
float4 main(float4 p:SV_POSITION,float2 uv:TEXCOORD,float4 col:COLOR):SV_TARGET {
    float4 c=g_Atlas.Sample(g_Atlas_sampler,uv);
    return float4(col.rgb*c.rgb,col.a*c.a);
})");
        if (tps) for (int i=2;i<4;++i) {
            GraphicsPipelineStateCreateInfo ci;
            base_pipeline(ci,i==3?"flipbook glow":"flipbook vapour");
            LayoutElement layout[]={LayoutElement{0,0,3,VT_FLOAT32,False},LayoutElement{1,0,2,VT_FLOAT32,False},LayoutElement{2,0,4,VT_FLOAT32,False}};
            ci.GraphicsPipeline.InputLayout={layout,3};
            ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable=False;
            ci.GraphicsPipeline.RasterizerDesc.CullMode=CULL_MODE_NONE;
            auto& rt=ci.GraphicsPipeline.BlendDesc.RenderTargets[0];
            rt.BlendEnable=True;
            rt.SrcBlend=BLEND_FACTOR_SRC_ALPHA;
            rt.DestBlend=i==3?BLEND_FACTOR_ONE:BLEND_FACTOR_INV_SRC_ALPHA;
            rt.SrcBlendAlpha=BLEND_FACTOR_ZERO;
            rt.DestBlendAlpha=BLEND_FACTOR_ONE;
            ShaderResourceVariableDesc tvars[]={{SHADER_TYPE_PIXEL,"g_Atlas",SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE}};
            ImmutableSamplerDesc tsamp[]={{SHADER_TYPE_PIXEL,"g_Atlas",linear_clamp}};
            ci.PSODesc.ResourceLayout.Variables=tvars;
            ci.PSODesc.ResourceLayout.NumVariables=1;
            ci.PSODesc.ResourceLayout.ImmutableSamplers=tsamp;
            ci.PSODesc.ResourceLayout.NumImmutableSamplers=1;
            ci.pVS=vs;
            ci.pPS=tps;
            device->CreateGraphicsPipelineState(ci,&fx[i]);
            if (!fx[i]) { BM_INFO("flipbook particles unavailable on this device"); continue; }
            fx[i]->GetStaticVariableByName(SHADER_TYPE_VERTEX,"cbFrame")->Set(cb_frame);
            fx[i]->CreateShaderResourceBinding(&fxBinding[i],true);
        }
    }
    // Debug lines.
    {
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, "lines");
        LayoutElement layout[] = {LayoutElement{0, 0, 3, VT_FLOAT32, False}, LayoutElement{1, 0, 4, VT_UINT8, True}};
        ci.GraphicsPipeline.InputLayout = {layout, 2};
        ci.GraphicsPipeline.PrimitiveTopology = PRIMITIVE_TOPOLOGY_LINE_LIST;
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = False;
        ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
        ci.pVS = vs_line;
        ci.pPS = ps_line;
        device->CreateGraphicsPipelineState(ci, &pso_lines);
        if (!pso_lines) return false;
        pso_lines->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbFrame")->Set(cb_frame);
        pso_lines->CreateShaderResourceBinding(&srb_lines, true);
    }
    // Dear ImGui.
    {
        GraphicsPipelineStateCreateInfo ci;
        base_pipeline(ci, "imgui");
        ci.GraphicsPipeline.SmplDesc.Count = 1;   // drawn on the resolved back buffer
        LayoutElement layout[] = {LayoutElement{0, 0, 2, VT_FLOAT32, False}, LayoutElement{1, 0, 2, VT_FLOAT32, False},
                                  LayoutElement{2, 0, 4, VT_UINT8, True}};
        ci.GraphicsPipeline.InputLayout = {layout, 3};
        ci.GraphicsPipeline.DepthStencilDesc.DepthEnable = False;
        ci.GraphicsPipeline.DepthStencilDesc.DepthWriteEnable = False;
        ci.GraphicsPipeline.RasterizerDesc.CullMode = CULL_MODE_NONE;
        ci.GraphicsPipeline.RasterizerDesc.ScissorEnable = True;
        auto& rt = ci.GraphicsPipeline.BlendDesc.RenderTargets[0];
        rt.BlendEnable = True;
        rt.SrcBlend = BLEND_FACTOR_SRC_ALPHA;
        rt.DestBlend = BLEND_FACTOR_INV_SRC_ALPHA;
        rt.SrcBlendAlpha = BLEND_FACTOR_ONE;
        rt.DestBlendAlpha = BLEND_FACTOR_INV_SRC_ALPHA;
        ci.pVS = vs_ui;
        ci.pPS = ps_ui;
        ShaderResourceVariableDesc vars[] = {{SHADER_TYPE_PIXEL, "g_Texture", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE}};
        ImmutableSamplerDesc samplers[] = {{SHADER_TYPE_PIXEL, "g_Texture", linear_clamp}};
        ci.PSODesc.ResourceLayout.Variables = vars;
        ci.PSODesc.ResourceLayout.NumVariables = 1;
        ci.PSODesc.ResourceLayout.ImmutableSamplers = samplers;
        ci.PSODesc.ResourceLayout.NumImmutableSamplers = 1;
        device->CreateGraphicsPipelineState(ci, &pso_ui);
        if (!pso_ui) return false;
        pso_ui->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbUI")->Set(cb_ui);
    }
    return true;
}

void Renderer::Impl::ensure_msaa_targets() {
    const auto& sd = swap->GetDesc();
    if (msaa_color && msaa_color->GetDesc().Width == sd.Width && msaa_color->GetDesc().Height == sd.Height) return;
    msaa_color.Release();
    msaa_depth.Release();
    TextureDesc td;
    td.Type = RESOURCE_DIM_TEX_2D;
    td.Width = sd.Width;
    td.Height = sd.Height;
    td.SampleCount = samples;
    td.MipLevels = 1;
    td.Name = "msaa colour";
    td.Format = color_format;
    td.BindFlags = BIND_RENDER_TARGET;
    td.ClearValue.Format = color_format;
    device->CreateTexture(td, nullptr, &msaa_color);
    td.Name = "msaa depth";
    td.Format = depth_format;
    td.BindFlags = BIND_DEPTH_STENCIL | BIND_SHADER_RESOURCE;  // V1.5: read by ambient occlusion
    td.ClearValue.Format = depth_format;
    td.ClearValue.DepthStencil.Depth = 0.f;
    device->CreateTexture(td, nullptr, &msaa_depth);
    ao_target.Release();
    TextureDesc ao;
    ao.Name = "ambient occlusion";
    ao.Type = RESOURCE_DIM_TEX_2D;
    ao.Width = (sd.Width + 1) / 2;
    ao.Height = (sd.Height + 1) / 2;
    ao.MipLevels = 1;
    ao.Format = TEX_FORMAT_R8_UNORM;
    ao.BindFlags = BIND_RENDER_TARGET | BIND_SHADER_RESOURCE;
    device->CreateTexture(ao, nullptr, &ao_target);
}

void Renderer::Impl::ambient_occlusion(ITextureView* rtv, ITextureView* dsv, const Viewport& vp) {
    if (!pso_ao || !ao_target || !msaa_depth) return;
    const auto& ad = ao_target->GetDesc();
    {
        MapHelper<float> m(ctx, cb_ao, MAP_WRITE, MAP_FLAG_DISCARD);
        store(m, inverse(camera->view_proj));
        store(m + 16, camera->view_proj);
        const Vec3 f = normalize(camera->forward);
        const float values[12] = {f.x, f.y, f.z, 0.f, 1.3f, 1.8f, 90.f, 260.f,  // radius m, strength, fade m
                                  vp.Width, vp.Height, float(ad.Width), float(ad.Height)};
        std::memcpy(m + 32, values, sizeof(values));
    }
    auto* target = ao_target->GetDefaultView(TEXTURE_VIEW_RENDER_TARGET);
    ctx->SetRenderTargets(1, &target, nullptr, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    Viewport half;
    half.Width = float(ad.Width);
    half.Height = float(ad.Height);
    ctx->SetViewports(1, &half, ad.Width, ad.Height);
    ctx->SetPipelineState(pso_ao);
    srb_ao->GetVariableByName(SHADER_TYPE_PIXEL, "g_Depth")->Set(msaa_depth->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
    ctx->CommitShaderResources(srb_ao, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    DrawAttribs tri;
    tri.NumVertices = 3;
    ctx->Draw(tri);
    ctx->SetRenderTargets(1, &rtv, dsv, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    ctx->SetViewports(1, &vp, Uint32(vp.Width), Uint32(vp.Height));
    ctx->SetPipelineState(pso_ao_apply);
    srb_ao_apply->GetVariableByName(SHADER_TYPE_PIXEL, "g_AO")->Set(ao_target->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
    ctx->CommitShaderResources(srb_ao_apply, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    ctx->Draw(tri);
}

void Renderer::resize(int w, int h) {
    if (d_->swap && w > 0 && h > 0) d_->swap->Resize(Uint32(w), Uint32(h));
}

std::shared_ptr<GpuMesh> Renderer::create_mesh(const MeshData& m, const std::string& name, bool dynamic) {
    auto out = std::make_shared<GpuMesh>();
    out->impl = std::make_unique<GpuMeshImpl>();
    BufferDesc bd;
    std::string vbname = name + " VB", ibname = name + " IB";
    bd.Name = vbname.c_str();
    bd.Usage = dynamic ? USAGE_DEFAULT : USAGE_IMMUTABLE;
    bd.BindFlags = BIND_VERTEX_BUFFER;
    bd.Size = m.vertices.size() * sizeof(MeshVertex);
    BufferData vd{m.vertices.data(), bd.Size};
    d_->device->CreateBuffer(bd, &vd, &out->impl->vb);
    bd.Name = ibname.c_str();
    bd.Usage = USAGE_IMMUTABLE;
    bd.BindFlags = BIND_INDEX_BUFFER;
    bd.Size = m.indices.size() * 4;
    BufferData id{m.indices.data(), bd.Size};
    d_->device->CreateBuffer(bd, &id, &out->impl->ib);
    if (!out->impl->vb || !out->impl->ib) throw DataError("GPU mesh allocation failed: " + name);
    out->material_slots = m.material_slots;
    out->lods = m.lods;
    out->bounds = m.bounds;
    out->radius = m.radius;
    out->bytes = m.vertices.size() * sizeof(MeshVertex) + m.indices.size() * 4;
    out->impl->vertex_count = m.vertices.size();
    out->impl->dynamic = dynamic;
    return out;
}

void Renderer::update_mesh_vertices(GpuMesh& mesh, const MeshVertex* vertices, std::size_t count) {
    if (!mesh.impl || !mesh.impl->dynamic || count != mesh.impl->vertex_count || count == 0) return;
    d_->ctx->UpdateBuffer(mesh.impl->vb, 0, Uint64(count * sizeof(MeshVertex)), vertices, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
}

std::shared_ptr<GpuTexture> Renderer::create_texture(const DdsImage& img, const std::string& name, std::uint32_t source_first_mip) {
    auto out = std::make_shared<GpuTexture>();
    out->impl = std::make_unique<GpuTextureImpl>();
    TextureDesc td;
    td.Name = name.c_str();
    td.Type = RESOURCE_DIM_TEX_2D;
    td.Width = img.width;
    td.Height = img.height;
    td.MipLevels = Uint32(img.mips.size());
    td.Format = to_diligent(img.format);
    td.Usage = USAGE_IMMUTABLE;
    td.BindFlags = BIND_SHADER_RESOURCE;
    std::vector<TextureSubResData> subs;
    for (const auto& m : img.mips) subs.push_back(TextureSubResData{img.data.data() + m.offset, Uint64(m.row_pitch)});
    TextureData data{subs.data(), Uint32(subs.size())};
    d_->device->CreateTexture(td, &data, &out->impl->tex);
    if (!out->impl->tex) throw DataError("GPU texture allocation failed: " + name);
    out->impl->srv = out->impl->tex->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE);
    out->width = img.width;
    out->height = img.height;
    out->mips = td.MipLevels;
    out->first_mip = source_first_mip;
    out->bytes = img.data.size();
    return out;
}

std::shared_ptr<GpuUiImage> Renderer::create_ui_image(const DdsImage& img, std::uint32_t mip, int channel, bool wrap) {
    require(mip < img.mips.size() && channel >= 0 && channel <= 2, "Invalid editor texture view");
    const auto& m = img.mips[mip];
    require(m.size <= (64u << 20) && m.offset <= img.data.size() && m.size <= img.data.size() - m.offset,
            "Editor texture exceeds payload budget");
    if (!d_->pso_ui_preview) {
        auto vs = d_->shader(SHADER_TYPE_VERTEX, "preview UI VS", shaders::kImGuiVS);
        auto ps = d_->shader(SHADER_TYPE_PIXEL, "preview UI PS", R"(
Texture2D g_Texture; SamplerState g_Texture_sampler;
cbuffer cbPreview { float4 g_Channel; };
float4 main(float4 pos : SV_POSITION, float4 color : COLOR, float2 uv : TEXCOORD) : SV_TARGET {
    if (g_Channel.y > 0.5) uv = frac(uv);  // one mip, sampled at level 0: no derivative seams
    float4 c = g_Texture.SampleLevel(g_Texture_sampler, uv, 0);
    if (g_Channel.x > 1.5) c = float4(c.aaa, 1);
    else if (g_Channel.x > 0.5) c.a = 1;
    return c * color;
})");
        require(vs && ps, "Editor image shader failed");
        GraphicsPipelineStateCreateInfo ci;
        ci.PSODesc.Name = "editor image";
        ci.PSODesc.PipelineType = PIPELINE_TYPE_GRAPHICS;
        ci.GraphicsPipeline = d_->pso_ui->GetGraphicsPipelineDesc();
        ci.pVS = vs; ci.pPS = ps;
        ShaderResourceVariableDesc vars[] = {
            {SHADER_TYPE_PIXEL, "g_Texture", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE},
            {SHADER_TYPE_PIXEL, "cbPreview", SHADER_RESOURCE_VARIABLE_TYPE_MUTABLE}};
        SamplerDesc sample{FILTER_TYPE_LINEAR, FILTER_TYPE_LINEAR, FILTER_TYPE_POINT,
                           TEXTURE_ADDRESS_CLAMP, TEXTURE_ADDRESS_CLAMP, TEXTURE_ADDRESS_CLAMP};
        ImmutableSamplerDesc samplers[] = {{SHADER_TYPE_PIXEL, "g_Texture", sample}};
        ci.PSODesc.ResourceLayout.Variables = vars;
        ci.PSODesc.ResourceLayout.NumVariables = 2;
        ci.PSODesc.ResourceLayout.ImmutableSamplers = samplers;
        ci.PSODesc.ResourceLayout.NumImmutableSamplers = 1;
        d_->device->CreateGraphicsPipelineState(ci, &d_->pso_ui_preview);
        require(bool(d_->pso_ui_preview), "Editor image pipeline failed");
        d_->pso_ui_preview->GetStaticVariableByName(SHADER_TYPE_VERTEX, "cbUI")->Set(d_->cb_ui);
    }
    auto out = std::make_shared<GpuUiImage>();
    out->impl = std::make_unique<GpuUiImageImpl>();
    auto& ui = out->impl->ui;
    TextureDesc td;
    td.Name = "editor DDS mip"; td.Type = RESOURCE_DIM_TEX_2D;
    td.Width = m.width; td.Height = m.height; td.MipLevels = 1;
    td.Format = to_diligent(img.format); td.Usage = USAGE_IMMUTABLE; td.BindFlags = BIND_SHADER_RESOURCE;
    TextureSubResData sub{img.data.data() + m.offset, Uint64(m.row_pitch)};
    TextureData data{&sub, 1};
    d_->device->CreateTexture(td, &data, &ui.tex);
    require(bool(ui.tex), "Editor DDS upload failed");
    float flags[4] = {float(channel), wrap ? 1.f : 0.f, 0, 0};
    BufferDesc bd;
    bd.Name = "cbPreview"; bd.Size = sizeof(flags); bd.Usage = USAGE_IMMUTABLE; bd.BindFlags = BIND_UNIFORM_BUFFER;
    BufferData cb{flags, sizeof(flags)};
    d_->device->CreateBuffer(bd, &cb, &out->impl->constants);
    ui.pipeline = d_->pso_ui_preview;
    ui.pipeline->CreateShaderResourceBinding(&ui.srb, true);
    ui.srb->GetVariableByName(SHADER_TYPE_PIXEL, "g_Texture")->Set(ui.tex->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
    ui.srb->GetVariableByName(SHADER_TYPE_PIXEL, "cbPreview")->Set(out->impl->constants);
    out->width = m.width; out->height = m.height; out->bytes = m.size;
    return out;
}

static void bind_material_textures(IShaderResourceBinding* srb, ITextureView* base, ITextureView* normal, ITextureView* orm) {
    if (auto* v = srb->GetVariableByName(SHADER_TYPE_PIXEL, "g_Base")) v->Set(base, SET_SHADER_RESOURCE_FLAG_ALLOW_OVERWRITE);
    if (auto* v = srb->GetVariableByName(SHADER_TYPE_PIXEL, "g_Normal")) v->Set(normal, SET_SHADER_RESOURCE_FLAG_ALLOW_OVERWRITE);
    if (auto* v = srb->GetVariableByName(SHADER_TYPE_PIXEL, "g_ORM")) v->Set(orm, SET_SHADER_RESOURCE_FLAG_ALLOW_OVERWRITE);
}

std::shared_ptr<GpuMaterial> Renderer::create_material(const MaterialDef& def, std::shared_ptr<GpuTexture> base,
                                                       std::shared_ptr<GpuTexture> normal, std::shared_ptr<GpuTexture> orm) {
    auto out = std::make_shared<GpuMaterial>();
    out->impl = std::make_unique<GpuMaterialImpl>();
    out->alpha = def.alpha;
    MaterialCB cb{{def.base_color[0], def.base_color[1], def.base_color[2], def.base_color[3]},
                  {def.metallic, def.roughness, def.alpha_cutoff, def.emissive}};
    for (int t = 0; t < 3; ++t)          // V1.4: base, normal, orm UV transforms (identity by default)
        for (int r = 0; r < 2; ++r)
            for (int c = 0; c < 3; ++c) cb.uv[t][r][c] = def.uv_xform[t][r * 3 + c];
    for (int r = 0; r < 2; ++r)          // V1.4 Phase T.7: world-space surface variation
        for (int c = 0; c < 4; ++c) cb.variation[r][c] = def.variation[r][c];
    const bool window = def.window_material() && def.alpha == AlphaMode::Opaque && d_->pso_window;
    if (window)                          // V1.5 Window material
        for (int r = 0; r < 3; ++r)
            for (int c = 0; c < 4; ++c) cb.window[r][c] = def.window[r][c];
    BufferDesc bd;
    bd.Name = "cbMaterial";
    bd.Size = sizeof(MaterialCB);
    bd.Usage = USAGE_IMMUTABLE;
    bd.BindFlags = BIND_UNIFORM_BUFFER;
    BufferData data{&cb, sizeof(cb)};
    d_->device->CreateBuffer(bd, &data, &out->impl->cb);
    auto& pso = window ? d_->pso_window : d_->pso[def.alpha == AlphaMode::Opaque ? 0 : def.alpha == AlphaMode::Mask ? 1 : 2];
    if (window) out->impl->pso = d_->pso_window;
    pso->CreateShaderResourceBinding(&out->impl->srb, true);
    out->impl->srb->GetVariableByName(SHADER_TYPE_PIXEL, "cbMaterial")->Set(out->impl->cb);
    if (def.alpha == AlphaMode::Mask) {
        d_->pso_shadow_mask->CreateShaderResourceBinding(&out->impl->shadow_srb, true);
        out->impl->shadow_srb->GetVariableByName(SHADER_TYPE_PIXEL, "cbMaterial")->Set(out->impl->cb);
    }
    update_material_textures(*out, std::move(base), std::move(normal), std::move(orm));
    return out;
}

void Renderer::update_material_textures(GpuMaterial& m, std::shared_ptr<GpuTexture> base, std::shared_ptr<GpuTexture> normal,
                                        std::shared_ptr<GpuTexture> orm) {
    auto srv = [&](const std::shared_ptr<GpuTexture>& t, ITexture* fallback) {
        return t ? t->impl->srv : fallback->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE);
    };
    bind_material_textures(m.impl->srb, srv(base, d_->white), srv(normal, d_->flat_normal), srv(orm, d_->white));
    if (m.impl->shadow_srb) bind_material_textures(m.impl->shadow_srb, srv(base, d_->white), nullptr, nullptr);
    m.base = std::move(base);
    m.normal = std::move(normal);
    m.orm = std::move(orm);
}

std::shared_ptr<GpuMaterial> Renderer::create_terrain_material(const MaterialDef& def, const std::vector<const MaterialDef*>& layers) {
    if (!d_->pso_terrain || layers.empty() || layers.size() > 4)
        return create_material(layers.empty() ? def : *layers[0], nullptr, nullptr, nullptr);  // fallback: first layer
    auto out = std::make_shared<GpuMaterial>();
    out->impl = std::make_unique<GpuMaterialImpl>();
    out->alpha = AlphaMode::Opaque;
    out->impl->pso = d_->pso_terrain;
    TerrainCB cb{};
    for (int k = 0; k < 4; ++k) cb.base_color[k] = def.base_color[k];
    cb.material[0] = def.metallic;
    cb.material[1] = def.roughness;
    for (std::size_t k = 0; k < layers.size(); ++k) {
        const auto& l = *layers[k];
        for (int c = 0; c < 3; ++c) cb.layer_tint[k][c] = l.base_color[c];
        cb.layer_tint[k][3] = l.roughness;
        cb.layer_tile[k] = 1.f / std::max(0.05f, k < def.terrain_tile_m.size() ? def.terrain_tile_m[k] : 1.f);
        cb.layer_metal[k] = l.metallic;
    }
    cb.layer_info[0] = float(layers.size());
    BufferDesc bd;
    bd.Name = "cbTerrain";
    bd.Size = sizeof(TerrainCB);
    bd.Usage = USAGE_IMMUTABLE;
    bd.BindFlags = BIND_UNIFORM_BUFFER;
    BufferData data{&cb, sizeof(cb)};
    d_->device->CreateBuffer(bd, &data, &out->impl->cb);
    d_->pso_terrain->CreateShaderResourceBinding(&out->impl->srb, true);
    out->impl->srb->GetVariableByName(SHADER_TYPE_PIXEL, "cbMaterial")->Set(out->impl->cb);
    update_terrain_textures(*out, nullptr, {});
    return out;
}

void Renderer::update_terrain_textures(GpuMaterial& m, std::shared_ptr<GpuTexture> splat,
                                       const std::array<std::shared_ptr<GpuTexture>, 12>& layers) {
    if (!m.impl->pso) {  // fallback material (no terrain pipeline): first layer's maps
        update_material_textures(m, layers[0], layers[1], layers[2]);
        return;
    }
    auto srv = [&](const std::shared_ptr<GpuTexture>& t, ITexture* fallback) {
        return t ? t->impl->srv : fallback->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE);
    };
    // No splat yet: weight 1 on layer 1 (a black splat) rather than white (equal weights everywhere).
    bind_material_textures(m.impl->srb, splat ? splat->impl->srv : d_->black->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE),
                           d_->flat_normal->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE),
                           d_->white->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
    for (int k = 0; k < 12; ++k) {
        ITexture* fallback = k % 3 == 1 ? d_->flat_normal.RawPtr() : d_->white.RawPtr();
        if (auto* v = m.impl->srb->GetVariableByName(SHADER_TYPE_PIXEL, kTerrainLayerVars[k]))
            v->Set(srv(layers[size_t(k)], fallback), SET_SHADER_RESOURCE_FLAG_ALLOW_OVERWRITE);
    }
    m.base = std::move(splat);
    m.extra.assign(layers.begin(), layers.end());
}

void Renderer::set_ground_map(const std::uint8_t* rgba) {
    Box whole{0, kGroundMap, 0, kGroundMap};
    TextureSubResData data{rgba, Uint64(4) * kGroundMap};
    d_->ctx->UpdateTexture(d_->ground_map, 0, 0, whole, data, RESOURCE_STATE_TRANSITION_MODE_TRANSITION, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    // It is a static resource of the pipelines, which do not transition it themselves.
    StateTransitionDesc ready{d_->ground_map, RESOURCE_STATE_UNKNOWN, RESOURCE_STATE_SHADER_RESOURCE, STATE_TRANSITION_FLAG_UPDATE_STATE};
    d_->ctx->TransitionResourceStates(1, &ready);
}

std::shared_ptr<GpuMaterial> Renderer::create_water_material(const float rgba[4]) {
    auto out = std::make_shared<GpuMaterial>();
    out->impl = std::make_unique<GpuMaterialImpl>();
    out->impl->water = true;
    out->alpha = AlphaMode::Blend;
    MaterialCB cb{{rgba[0], rgba[1], rgba[2], rgba[3]}, {0, 0.05f, 0, 0}};
    BufferDesc bd;
    bd.Name = "cbWater";
    bd.Size = sizeof(MaterialCB);
    bd.Usage = USAGE_IMMUTABLE;
    bd.BindFlags = BIND_UNIFORM_BUFFER;
    BufferData data{&cb, sizeof(cb)};
    d_->device->CreateBuffer(bd, &data, &out->impl->cb);
    d_->pso_water->CreateShaderResourceBinding(&out->impl->srb, true);
    out->impl->srb->GetVariableByName(SHADER_TYPE_PIXEL, "cbMaterial")->Set(out->impl->cb);
    return out;
}

void Renderer::begin_frame(Camera& cam, const Lighting& lighting, double time_s) {
    auto& d = *d_;
    d.camera = &cam;
    d.lighting = lighting;
    d.time_s = time_s;
    d.draws.clear();
    d.water.clear();
    d.water_mask.active=0;
    d.water_mask.cameraDepthMm=0;
    d.lines.clear();
    for (auto& batch:d.sprites) batch.clear();
    float aspect = float(std::max(1, width())) / float(std::max(1, height()));
    cam.fov_y = d.settings.fov_y_deg * kPi / 180.f;
    cam.view = Mat4::look_to({0, 0, 0}, cam.forward, cam.up);
    cam.proj = Mat4::perspective_reversed(cam.fov_y, aspect, cam.near_m, cam.far_m);
    cam.view_proj = cam.view * cam.proj;
    cam.frustum = Frustum::from(cam.view_proj, true);
    d.compute_cascades();
}

void Renderer::submit(const DrawInstance& inst) {
    if (inst.mesh && inst.materials && inst.lod < inst.mesh->lods.size()) d_->draws.push_back(inst);
}

void Renderer::set_water_mask(const WaterMask& mask) { d_->water_mask=mask; }

void Renderer::submit_water(const GpuMesh* mesh, const GpuMaterial* material, const float rows[12], const float extra[4]) {
    Impl::WaterDraw w{mesh, material, {}};
    std::memcpy(w.inst.rows, rows, sizeof(w.inst.rows));
    std::memcpy(w.inst.extra, extra, sizeof(w.inst.extra));
    d_->water.push_back(w);
}

void Renderer::particle(Vec3 p,float width,float height,Vec3 rgb,float opacity,bool glow,float tilt) {
    if (opacity<=0 || width<=0 || height<=0 || d_->spriteCount()>=4096*6) return;
    auto& cam=*d_->camera;
    if (!cam.frustum.sphere_visible(p,width+height)) return;
    auto right=normalize(cross(cam.forward,cam.up));
    auto up=cross(right,cam.forward);
    const float c=std::cos(tilt),s=std::sin(tilt);
    const auto x=(right*c-up*s)*width,y=(right*s+up*c)*height;
    auto& batch=d_->sprites[glow?1:0];
    auto vertex=[&](float u,float v) {batch.push_back({p+x*u+y*v,u,v,rgb,opacity});};
    vertex(-1,-1);vertex(1,-1);vertex(1,1);
    vertex(-1,-1);vertex(1,1);vertex(-1,1);
}

void Renderer::set_fx_atlas(std::shared_ptr<GpuTexture> atlas) {
    d_->fxAtlas=std::move(atlas);
    for (int i=2;i<4;++i) if (d_->fxBinding[i] && d_->fxAtlas && d_->fxAtlas->impl)
        d_->fxBinding[i]->GetVariableByName(SHADER_TYPE_PIXEL,"g_Atlas")->Set(d_->fxAtlas->impl->srv);
}

bool Renderer::has_fx_atlas() const { return d_->fxAtlas && d_->fx[2] && d_->fx[3]; }

void Renderer::flipbook(Vec3 p,float width,float height,const float cell[4],Vec3 rgb,float opacity,bool glow,float tilt) {
    if (!has_fx_atlas() || opacity<=0 || width<=0 || height<=0 || d_->spriteCount()>=4096*6) return;
    auto& cam=*d_->camera;
    if (!cam.frustum.sphere_visible(p,width+height)) return;
    auto right=normalize(cross(cam.forward,cam.up));
    auto up=cross(right,cam.forward);
    const float c=std::cos(tilt),s=std::sin(tilt);
    const auto x=(right*c-up*s)*width,y=(right*s+up*c)*height;
    auto& batch=d_->sprites[glow?3:2];
    auto vertex=[&](float u,float v) {
        batch.push_back({p+x*u+y*v,cell[0]+cell[2]*(u*.5f+.5f),cell[1]+cell[3]*(.5f-v*.5f),rgb,opacity});
    };
    vertex(-1,-1);vertex(1,-1);vertex(1,1);
    vertex(-1,-1);vertex(1,1);vertex(-1,1);
}

void Renderer::Impl::drawParticles() {
    if (!spriteCount()) return;
    // Blended first, then what glows: vapour, flipbook smoke, glow, flipbook fire.
    constexpr int order[4]={0,2,1,3};
    Uint32 start[4]{};
    {
        MapHelper<ParticleVertex> data(ctx,fxBuffer,MAP_WRITE,MAP_FLAG_DISCARD);
        auto dest=static_cast<ParticleVertex*>(data);
        Uint32 at=0;
        for (int i:order) {
            start[i]=at;
            dest=std::copy(sprites[i].begin(),sprites[i].end(),dest);
            at+=Uint32(sprites[i].size());
        }
    }
    IBuffer* buffers[]={fxBuffer};
    Uint64 offset=0;
    ctx->SetVertexBuffers(0,1,buffers,&offset,RESOURCE_STATE_TRANSITION_MODE_TRANSITION,SET_VERTEX_BUFFERS_FLAG_RESET);
    for (int i:order) if (!sprites[i].empty() && fx[i]) {
        ctx->SetPipelineState(fx[i]);
        ctx->CommitShaderResources(fxBinding[i],RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
        DrawAttribs args;
        args.NumVertices=Uint32(sprites[i].size());
        args.StartVertexLocation=start[i];
        ctx->Draw(args);
        ++stats.draw_calls;
    }
}

void Renderer::line(const Vec3& a, const Vec3& b, std::uint32_t abgr) {
    if (d_->lines.size() + 2 > 4 * kLineBlock) return;  // bounded per frame
    d_->lines.push_back({a.x, a.y, a.z, abgr});
    d_->lines.push_back({b.x, b.y, b.z, abgr});
}

void Renderer::box(const AABB& b, const Mat4& m, std::uint32_t abgr) {
    Vec3 c[8];
    for (int i = 0; i < 8; ++i)
        c[i] = m.transform_point({i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z});
    static const int e[12][2] = {{0, 1}, {2, 3}, {4, 5}, {6, 7}, {0, 2}, {1, 3}, {4, 6}, {5, 7}, {0, 4}, {1, 5}, {2, 6}, {3, 7}};
    for (auto& k : e) line(c[k[0]], c[k[1]], abgr);
}

void Renderer::Impl::compute_cascades() {
    const float splits[4] = {camera->near_m, settings.shadow_distance * 0.08f, settings.shadow_distance * 0.3f,
                             settings.shadow_distance};
    float aspect = float(std::max(1u, swap->GetDesc().Width)) / float(std::max(1u, swap->GetDesc().Height));
    float th = std::tan(camera->fov_y * 0.5f), tw = th * aspect;
    Vec3 f = normalize(camera->forward);
    Vec3 r = normalize(cross(f, camera->up)), u = cross(r, f);
    Vec3 L = normalize(lighting.sun_dir);
    Vec3 up = std::fabs(L.y) > 0.99f ? Vec3{0, 0, 1} : Vec3{0, 1, 0};
    for (int c = 0; c < 3; ++c) {
        float n = splits[c], fz = splits[c + 1];
        // Bounding sphere of the frustum slice (stable under rotation).
        Vec3 corners[8];
        int k = 0;
        for (float z : {n, fz})
            for (float sx : {-1.f, 1.f})
                for (float sy : {-1.f, 1.f}) corners[k++] = f * z + r * (sx * tw * z) + u * (sy * th * z);
        Vec3 center{};
        for (auto& p : corners) center += p;
        center = center / 8.f;
        float radius = 0;
        for (auto& p : corners) radius = std::max(radius, length(p - center));
        radius = std::ceil(radius * 16.f) / 16.f;
        float texel = 2.f * radius / float(settings.shadow_resolution);
        // Snap the centre to shadow texels in light space; camera-relative rendering means we snap the
        // absolute world position so the pattern does not swim as the camera moves.
        Mat4 light_view = Mat4::look_to({0, 0, 0}, -L, up);
        Vec3 world_center = Vec3(DVec3(center.x, center.y, center.z) + camera->position);  // precision ok for snapping
        Vec3 ls = light_view.transform_point(world_center);
        ls.x = std::floor(ls.x / texel) * texel;
        ls.y = std::floor(ls.y / texel) * texel;
        Mat4 inv = inverse(light_view);
        Vec3 snapped_world = inv.transform_point(ls);
        Vec3 snapped = Vec3(DVec3(snapped_world.x, snapped_world.y, snapped_world.z) - camera->position);
        const float back = 400.f;  // casters behind the slice (tall buildings towards the sun)
        Mat4 view = Mat4::look_to(snapped + L * (radius + back), -L, up);
        Mat4 proj = Mat4::ortho(2 * radius, 2 * radius, 0.f, 2 * radius + back);
        cascade_vp[c] = view * proj;
        cascade_radius[c] = radius;
        cascade_center_ls[c] = view.transform_point(snapped);
        cascade_end[c] = fz;
    }
}

void Renderer::Impl::shadow_pass() {
    auto* dsv = shadow_map->GetDefaultView(TEXTURE_VIEW_DEPTH_STENCIL);
    ctx->SetRenderTargets(0, nullptr, dsv, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    ctx->ClearDepthStencil(dsv, CLEAR_DEPTH_FLAG, 1.f, 0, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    if (lighting.sun_dir.y <= 0.02f) {
        {
        StateTransitionDesc barrier{shadow_map, RESOURCE_STATE_UNKNOWN, RESOURCE_STATE_SHADER_RESOURCE, STATE_TRANSITION_FLAG_UPDATE_STATE};
        ctx->TransitionResourceStates(1, &barrier);
    }
        return;
    }
    std::vector<InstanceData> data;
    for (int c = 0; c < 3; ++c) {
        {
            MapHelper<float> m(ctx, cb_shadow, MAP_WRITE, MAP_FLAG_DISCARD);
            store(m, cascade_vp[c]);
            m[16] = float(camera->position.x), m[17] = float(camera->position.y), m[18] = float(camera->position.z), m[19] = 0;
        }
        Viewport vp;
        vp.TopLeftX = float(c * settings.shadow_resolution);
        vp.Width = vp.Height = float(settings.shadow_resolution);
        ctx->SetViewports(1, &vp, Uint32(settings.shadow_resolution * 3), Uint32(settings.shadow_resolution));
        // Collect casters intersecting this cascade's light-space box, batched by (mesh, lod, submesh, material).
        struct Key {
            const GpuMesh* mesh; std::uint32_t lod, sub; const GpuMaterial* mat;
            bool operator==(const Key& o) const { return mesh == o.mesh && lod == o.lod && sub == o.sub && mat == o.mat; }
        };
        struct KeyHash {
            size_t operator()(const Key& k) const {
                return std::hash<const void*>()(k.mesh) ^ (std::hash<const void*>()(k.mat) << 1) ^ (k.lod * 131u + k.sub * 7919u);
            }
        };
        std::unordered_map<Key, std::vector<std::uint32_t>, KeyHash> batches;
        Mat4 view = Mat4::look_to({0, 0, 0}, -normalize(lighting.sun_dir), std::fabs(lighting.sun_dir.y) > 0.99f ? Vec3{0, 0, 1} : Vec3{0, 1, 0});
        for (std::uint32_t i = 0; i < draws.size(); ++i) {
            const auto& di = draws[i];
            if (!di.cast_shadow) continue;
            Vec4 clip = cascade_vp[c].transform4(di.center);
            float rr = di.radius / cascade_radius[c];
            if (std::fabs(clip.x) > 1.f + rr || std::fabs(clip.y) > 1.f + rr || clip.z > 1.f + di.radius / (2 * cascade_radius[c] + 400.f)) continue;
            // Small casters far away from the camera do not need high-detail cascades.
            if (c == 2 && di.radius < 0.25f) continue;
            std::uint32_t lod = std::min<std::uint32_t>(di.lod + (c == 2 ? 1u : 0u), std::uint32_t(di.mesh->lods.size() - 1));
            for (std::uint32_t s = 0; s < di.mesh->material_slots.size(); ++s) {
                if (!di.mesh->lods[lod].submeshes[s].count) continue;
                std::uint32_t slot = di.mesh->material_slots[s];
                const GpuMaterial* mat = slot < di.materials->size() ? (*di.materials)[slot] : nullptr;
                if (!mat || mat->alpha == AlphaMode::Blend) continue;
                batches[{di.mesh, lod, s, mat->alpha == AlphaMode::Mask ? mat : nullptr}].push_back(i);
            }
        }
        (void)view;
        std::vector<std::pair<Key, std::vector<std::uint32_t>*>> ordered;
        for (auto& [k, v] : batches) ordered.push_back({k, &v});
        std::sort(ordered.begin(), ordered.end(), [](auto& a, auto& b) {
            return a.first.mat != b.first.mat ? a.first.mat < b.first.mat : a.first.mesh < b.first.mesh;
        });
        size_t oi = 0, consumed = 0;
        while (oi < ordered.size()) {
            Uint32 filled = 0;
            struct Pending { Key key; Uint32 first, count; };
            std::vector<Pending> pending;
            {
                MapHelper<InstanceData> m(ctx, instances, MAP_WRITE, MAP_FLAG_DISCARD);
                while (oi < ordered.size() && filled < kInstanceBlock) {
                    auto& list = *ordered[oi].second;
                    Uint32 n = Uint32(std::min<size_t>(list.size() - consumed, kInstanceBlock - filled));
                    for (Uint32 j = 0; j < n; ++j) {
                        const auto& di = draws[list[consumed + j]];
                        std::memcpy(m[filled + j].rows, di.rows, sizeof(di.rows));
                        std::memcpy(m[filled + j].extra, di.extra, sizeof(di.extra));
                    }
                    pending.push_back({ordered[oi].first, filled, n});
                    filled += n;
                    consumed += n;
                    if (consumed == list.size()) { ++oi; consumed = 0; }
                }
            }
            const GpuMaterial* bound_mat = reinterpret_cast<const GpuMaterial*>(1);
            for (auto& p : pending) {
                if (p.key.mat != bound_mat) {
                    if (p.key.mat) {
                        ctx->SetPipelineState(pso_shadow_mask);
                        ctx->CommitShaderResources(p.key.mat->impl->shadow_srb, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                    } else {
                        ctx->SetPipelineState(pso_shadow);
                        ctx->CommitShaderResources(srb_shadow, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                    }
                    bound_mat = p.key.mat;
                }
                IBuffer* vbs[] = {p.key.mesh->impl->vb, instances};
                Uint64 offs[] = {0, 0};
                ctx->SetVertexBuffers(0, 2, vbs, offs, RESOURCE_STATE_TRANSITION_MODE_TRANSITION, SET_VERTEX_BUFFERS_FLAG_RESET);
                ctx->SetIndexBuffer(p.key.mesh->impl->ib, 0, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                const auto& range = p.key.mesh->lods[p.key.lod].submeshes[p.key.sub];
                DrawIndexedAttribs da;
                da.IndexType = VT_UINT32;
                da.NumIndices = range.count;
                da.FirstIndexLocation = range.first;
                da.NumInstances = p.count;
                da.FirstInstanceLocation = p.first;
                ctx->DrawIndexed(da);
                stats.shadow_draws++;
            }
        }
    }
    {
        StateTransitionDesc barrier{shadow_map, RESOURCE_STATE_UNKNOWN, RESOURCE_STATE_SHADER_RESOURCE, STATE_TRANSITION_FLAG_UPDATE_STATE};
        ctx->TransitionResourceStates(1, &barrier);
    }
}

void Renderer::Impl::draw_mesh_pass(Pass pass, const std::vector<std::pair<std::uint32_t, std::uint32_t>>& items) {
    // items: (draw index, submesh) already filtered for this pass, sorted by material then mesh.
    if (items.empty()) return;
    IPipelineState* p = pso[int(pass)];
    ctx->SetPipelineState(p);
    size_t i = 0;
    while (i < items.size()) {
        struct Pending { std::uint32_t draw, sub, first, count; };
        std::vector<Pending> pending;
        Uint32 filled = 0;
        {
            MapHelper<InstanceData> m(ctx, instances, MAP_WRITE, MAP_FLAG_DISCARD);
            while (i < items.size() && filled < kInstanceBlock) {
                // Run of identical (mesh, lod, submesh, material).
                const auto& a = draws[items[i].first];
                std::uint32_t sub = items[i].second;
                const GpuMaterial* mat = (*a.materials)[std::min<size_t>(a.mesh->material_slots[sub], a.materials->size() - 1)];
                size_t j = i;
                Uint32 first = filled;
                while (j < items.size() && filled < kInstanceBlock) {
                    const auto& b = draws[items[j].first];
                    std::uint32_t sb = items[j].second;
                    const GpuMaterial* mb = (*b.materials)[std::min<size_t>(b.mesh->material_slots[sb], b.materials->size() - 1)];
                    if (b.mesh != a.mesh || b.lod != a.lod || sb != sub || mb != mat) break;
                    std::memcpy(m[filled].rows, b.rows, sizeof(b.rows));
                    std::memcpy(m[filled].extra, b.extra, sizeof(b.extra));
                    ++filled;
                    ++j;
                }
                pending.push_back({items[i].first, sub, first, filled - first});
                i = j;
            }
        }
        const GpuMaterial* bound = nullptr;
        const GpuMesh* bound_mesh = nullptr;
        IPipelineState* current = p;
        for (auto& pd : pending) {
            const auto& di = draws[pd.draw];
            const GpuMaterial* mat = (*di.materials)[std::min<size_t>(di.mesh->material_slots[pd.sub], di.materials->size() - 1)];
            if (mat != bound) {
                IPipelineState* want = mat->impl->pso ? mat->impl->pso : p;  // V1.3: layered terrain pipeline
                if (want != current) {
                    ctx->SetPipelineState(want);
                    current = want;
                    ++stats.pipeline_changes;
                }
                ctx->CommitShaderResources(mat->impl->srb, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                bound = mat;
                ++stats.material_changes;
            }
            if (di.mesh != bound_mesh) {
                IBuffer* vbs[] = {di.mesh->impl->vb, instances};
                Uint64 offs[] = {0, 0};
                ctx->SetVertexBuffers(0, 2, vbs, offs, RESOURCE_STATE_TRANSITION_MODE_TRANSITION, SET_VERTEX_BUFFERS_FLAG_RESET);
                ctx->SetIndexBuffer(di.mesh->impl->ib, 0, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                bound_mesh = di.mesh;
                ++stats.mesh_binds;
            }
            const auto& range = di.mesh->lods[di.lod].submeshes[pd.sub];
            DrawIndexedAttribs da;
            da.IndexType = VT_UINT32;
            da.NumIndices = range.count;
            da.FirstIndexLocation = range.first;
            da.NumInstances = pd.count;
            da.FirstInstanceLocation = pd.first;
            ctx->DrawIndexed(da);
            stats.draw_calls++;
            stats.instances += pd.count;
            stats.triangles += range.count / 3 * pd.count;
        }
    }
}

void Renderer::Impl::draw_lines() {
    if (lines.empty()) return;
    ctx->SetPipelineState(pso_lines);
    ctx->CommitShaderResources(srb_lines, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    for (size_t start = 0; start < lines.size(); start += kLineBlock) {
        Uint32 n = Uint32(std::min<size_t>(kLineBlock, lines.size() - start));
        {
            MapHelper<LineVertex> m(ctx, line_vb, MAP_WRITE, MAP_FLAG_DISCARD);
            std::memcpy(m, lines.data() + start, n * sizeof(LineVertex));
        }
        IBuffer* vbs[] = {line_vb};
        Uint64 offs[] = {0};
        ctx->SetVertexBuffers(0, 1, vbs, offs, RESOURCE_STATE_TRANSITION_MODE_TRANSITION, SET_VERTEX_BUFFERS_FLAG_RESET);
        DrawAttribs da;
        da.NumVertices = n;
        ctx->Draw(da);
    }
}

void Renderer::Impl::draw_ui() {
    if (!ImGui::GetCurrentContext()) return;
    ImDrawData* dd = ImGui::GetDrawData();
    if (!dd) return;
    // Texture requests (ImGuiBackendFlags_RendererHasTextures).
    if (dd->Textures) {
        for (ImTextureData* tex : *dd->Textures) {
            if (tex->Status == ImTextureStatus_WantCreate || tex->Status == ImTextureStatus_WantUpdates) {
                std::vector<std::uint32_t> rgba(size_t(tex->Width) * tex->Height);
                const unsigned char* px = static_cast<const unsigned char*>(tex->GetPixels());
                for (size_t k = 0; k < rgba.size(); ++k)
                    rgba[k] = tex->Format == ImTextureFormat_Alpha8 ? (0x00ffffffu | std::uint32_t(px[k]) << 24)
                                                                    : reinterpret_cast<const std::uint32_t*>(px)[k];
                auto* ui = tex->Status == ImTextureStatus_WantUpdates && tex->TexID != ImTextureID_Invalid
                               ? reinterpret_cast<UiTexture*>(tex->TexID) : new UiTexture();
                TextureDesc td;
                td.Name = "imgui texture";
                td.Type = RESOURCE_DIM_TEX_2D;
                td.Width = Uint32(tex->Width);
                td.Height = Uint32(tex->Height);
                td.Format = TEX_FORMAT_RGBA8_UNORM;
                td.Usage = USAGE_IMMUTABLE;
                td.BindFlags = BIND_SHADER_RESOURCE;
                TextureSubResData sub{rgba.data(), Uint64(tex->Width) * 4};
                TextureData data{&sub, 1};
                ui->tex.Release();
                device->CreateTexture(td, &data, &ui->tex);
                ui->srb.Release();
                pso_ui->CreateShaderResourceBinding(&ui->srb, true);
                ui->srb->GetVariableByName(SHADER_TYPE_PIXEL, "g_Texture")->Set(ui->tex->GetDefaultView(TEXTURE_VIEW_SHADER_RESOURCE));
                if (tex->Status == ImTextureStatus_WantCreate) ui_textures.push_back(ui);
                tex->SetTexID(reinterpret_cast<ImTextureID>(ui));
                tex->SetStatus(ImTextureStatus_OK);
            } else if (tex->Status == ImTextureStatus_WantDestroy && tex->UnusedFrames > 0) {
                auto* ui = reinterpret_cast<UiTexture*>(tex->TexID);
                ui_textures.erase(std::remove(ui_textures.begin(), ui_textures.end(), ui), ui_textures.end());
                delete ui;
                tex->SetTexID(ImTextureID_Invalid);
                tex->SetStatus(ImTextureStatus_Destroyed);
            }
        }
    }
    if (dd->TotalVtxCount == 0) return;
    auto ensure = [&](RefCntAutoPtr<IBuffer>& buf, Uint64& size, Uint64 need, Diligent::BIND_FLAGS bind) {
        if (buf && size >= need) return;
        size = std::max<Uint64>(need * 2, 64 << 10);
        BufferDesc bd;
        bd.Name = "imgui buffer";
        bd.Size = size;
        bd.Usage = USAGE_DYNAMIC;
        bd.BindFlags = bind;
        bd.CPUAccessFlags = CPU_ACCESS_WRITE;
        buf.Release();
        device->CreateBuffer(bd, nullptr, &buf);
    };
    ensure(ui_vb, ui_vb_size, Uint64(dd->TotalVtxCount) * sizeof(ImDrawVert), BIND_VERTEX_BUFFER);
    ensure(ui_ib, ui_ib_size, Uint64(dd->TotalIdxCount) * sizeof(ImDrawIdx), BIND_INDEX_BUFFER);
    {
        MapHelper<ImDrawVert> v(ctx, ui_vb, MAP_WRITE, MAP_FLAG_DISCARD);
        MapHelper<ImDrawIdx> ix(ctx, ui_ib, MAP_WRITE, MAP_FLAG_DISCARD);
        ImDrawVert* vp = v;
        ImDrawIdx* ip = ix;
        for (const ImDrawList* list : dd->CmdLists) {
            std::memcpy(vp, list->VtxBuffer.Data, list->VtxBuffer.Size * sizeof(ImDrawVert));
            std::memcpy(ip, list->IdxBuffer.Data, list->IdxBuffer.Size * sizeof(ImDrawIdx));
            vp += list->VtxBuffer.Size;
            ip += list->IdxBuffer.Size;
        }
    }
    {
        float L = dd->DisplayPos.x, R = dd->DisplayPos.x + dd->DisplaySize.x;
        float T = dd->DisplayPos.y, B = dd->DisplayPos.y + dd->DisplaySize.y;
        Mat4 proj;
        proj.m[0][0] = 2.f / (R - L); proj.m[1][1] = 2.f / (T - B); proj.m[2][2] = 0.5f;
        proj.m[3][0] = (R + L) / (L - R); proj.m[3][1] = (T + B) / (B - T); proj.m[3][2] = 0.5f;
        MapHelper<float> m(ctx, cb_ui, MAP_WRITE, MAP_FLAG_DISCARD);
        store(m, proj);
    }
    Uint32 W = swap->GetDesc().Width, H = swap->GetDesc().Height;
    Viewport vpt;
    vpt.Width = float(W);
    vpt.Height = float(H);
    ctx->SetViewports(1, &vpt, W, H);
    ctx->SetPipelineState(pso_ui);
    IBuffer* vbs[] = {ui_vb};
    Uint64 offs[] = {0};
    ctx->SetVertexBuffers(0, 1, vbs, offs, RESOURCE_STATE_TRANSITION_MODE_TRANSITION, SET_VERTEX_BUFFERS_FLAG_RESET);
    ctx->SetIndexBuffer(ui_ib, 0, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    Uint32 vtx_base = 0, idx_base = 0;
    UiTexture* bound = nullptr;
    for (const ImDrawList* list : dd->CmdLists) {
        for (const ImDrawCmd& cmd : list->CmdBuffer) {
            if (cmd.UserCallback) continue;
            Rect r{Int32(std::max(0.f, cmd.ClipRect.x - dd->DisplayPos.x)), Int32(std::max(0.f, cmd.ClipRect.y - dd->DisplayPos.y)),
                   Int32(std::min(float(W), cmd.ClipRect.z - dd->DisplayPos.x)), Int32(std::min(float(H), cmd.ClipRect.w - dd->DisplayPos.y))};
            if (r.right <= r.left || r.bottom <= r.top) continue;
            ctx->SetScissorRects(1, &r, W, H);
            auto* ui = reinterpret_cast<UiTexture*>(cmd.GetTexID());
            if (!ui) continue;
            if (ui != bound) {
                ctx->SetPipelineState(ui->pipeline ? ui->pipeline.RawPtr() : pso_ui.RawPtr());
                ctx->CommitShaderResources(ui->srb, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                bound = ui;
            }
            DrawIndexedAttribs da;
            da.IndexType = sizeof(ImDrawIdx) == 2 ? VT_UINT16 : VT_UINT32;
            da.NumIndices = cmd.ElemCount;
            da.FirstIndexLocation = idx_base + cmd.IdxOffset;
            da.BaseVertex = vtx_base + cmd.VtxOffset;
            ctx->DrawIndexed(da);
        }
        vtx_base += Uint32(list->VtxBuffer.Size);
        idx_base += Uint32(list->IdxBuffer.Size);
    }
}

void Renderer::Impl::query_driver() {
#if VULKAN_SUPPORTED
    if (settings.backend == Backend::Vulkan) {
        RefCntAutoPtr<IRenderDeviceVk> vk(device, IID_RenderDeviceVk);
        if (!vk || !vkGetPhysicalDeviceProperties2) return;
        VkPhysicalDeviceDriverProperties drv{};
        drv.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES;
        VkPhysicalDeviceProperties2 props{};
        props.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2;
        props.pNext = &drv;
        vkGetPhysicalDeviceProperties2(vk->GetVkPhysicalDevice(), &props);
        std::uint32_t api = props.properties.apiVersion, dv = props.properties.driverVersion;
        std::string raw = props.properties.vendorID == 0x10DE
                              ? format("%u.%u.%u.%u", (dv >> 22) & 0x3ff, (dv >> 14) & 0xff, (dv >> 6) & 0xff, dv & 0x3f)  // NVIDIA packing
                              : format("%u.%u.%u", VK_VERSION_MAJOR(dv), VK_VERSION_MINOR(dv), VK_VERSION_PATCH(dv));
        stats.driver_version = format("%s %s (%s; raw 0x%08x; Vulkan %u.%u.%u)", drv.driverName, drv.driverInfo, raw.c_str(), dv,
                                      VK_VERSION_MAJOR(api), VK_VERSION_MINOR(api), VK_VERSION_PATCH(api));
        std::uint32_t n = 0;
        vkEnumerateDeviceExtensionProperties(vk->GetVkPhysicalDevice(), nullptr, &n, nullptr);
        std::vector<VkExtensionProperties> ext(n);
        vkEnumerateDeviceExtensionProperties(vk->GetVkPhysicalDevice(), nullptr, &n, ext.data());
        for (const auto& e : ext)
            if (std::string(e.extensionName) == VK_EXT_MEMORY_BUDGET_EXTENSION_NAME) vk_budget_supported = true;
        stats.capabilities += vk_budget_supported ? " VK_EXT_memory_budget=1" : " VK_EXT_memory_budget=0";
        vk_checked = true;
    }
#endif
}

void Renderer::Impl::query_vram() {
#if VULKAN_SUPPORTED
    if (settings.backend == Backend::Vulkan) {
        RefCntAutoPtr<IRenderDeviceVk> vk(device, IID_RenderDeviceVk);
        if (!vk || !vk_budget_supported || !vkGetPhysicalDeviceMemoryProperties2) {
            stats.vram_valid = false;
            stats.vram_source = "unavailable: VK_EXT_memory_budget not supported by this device/driver";
            return;
        }
        VkPhysicalDeviceMemoryBudgetPropertiesEXT budget{};
        budget.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_BUDGET_PROPERTIES_EXT;
        VkPhysicalDeviceMemoryProperties2 props{};
        props.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_PROPERTIES_2;
        props.pNext = &budget;
        vkGetPhysicalDeviceMemoryProperties2(vk->GetVkPhysicalDevice(), &props);
        std::uint64_t lu = 0, lb = 0, su = 0, sb = 0;
        for (std::uint32_t h = 0; h < props.memoryProperties.memoryHeapCount; ++h) {
            bool local = props.memoryProperties.memoryHeaps[h].flags & VK_MEMORY_HEAP_DEVICE_LOCAL_BIT;
            (local ? lu : su) += budget.heapUsage[h];
            (local ? lb : sb) += budget.heapBudget[h];
        }
        stats.vram_local_usage = lu;
        stats.vram_local_budget = lb;
        stats.vram_shared_usage = su;
        stats.vram_shared_budget = sb;
        stats.vram_valid = true;
        stats.vram_source = "VK_EXT_memory_budget (process-wide heap usage/budget; device-local vs other heaps)";
        return;
    }
#endif
#if defined(_WIN32)
    LUID luid{};
    bool have = false;
#    if D3D12_SUPPORTED
    if (settings.backend == Backend::D3D12) {
        RefCntAutoPtr<IRenderDeviceD3D12> d12(device, IID_RenderDeviceD3D12);
        if (d12) { luid = d12->GetD3D12Device()->GetAdapterLuid(); have = true; }
    }
#    endif
#    if D3D11_SUPPORTED
    if (settings.backend == Backend::D3D11) {
        RefCntAutoPtr<IRenderDeviceD3D11> d11(device, IID_RenderDeviceD3D11);
        IDXGIDevice* dxgi = nullptr;
        if (d11 && SUCCEEDED(d11->GetD3D11Device()->QueryInterface(__uuidof(IDXGIDevice), reinterpret_cast<void**>(&dxgi)))) {
            IDXGIAdapter* ad = nullptr;
            if (SUCCEEDED(dxgi->GetAdapter(&ad))) {
                DXGI_ADAPTER_DESC desc{};
                ad->GetDesc(&desc);
                luid = desc.AdapterLuid;
                have = true;
                ad->Release();
            }
            dxgi->Release();
        }
    }
#    endif
    if (!have) return;
    IDXGIFactory4* fac = nullptr;
    if (FAILED(CreateDXGIFactory1(__uuidof(IDXGIFactory4), reinterpret_cast<void**>(&fac)))) return;
    IDXGIAdapter3* a3 = nullptr;
    if (SUCCEEDED(fac->EnumAdapterByLuid(luid, __uuidof(IDXGIAdapter3), reinterpret_cast<void**>(&a3)))) {
        DXGI_QUERY_VIDEO_MEMORY_INFO local{}, shared{};
        a3->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &local);
        a3->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_NON_LOCAL, &shared);
        stats.vram_local_usage = local.CurrentUsage;
        stats.vram_local_budget = local.Budget;
        stats.vram_shared_usage = shared.CurrentUsage;
        stats.vram_shared_budget = shared.Budget;
        stats.vram_valid = true;
        stats.vram_source = "DXGI QueryVideoMemoryInfo";
        LARGE_INTEGER umd{};
        if (stats.driver_version == "unavailable" && SUCCEEDED(a3->CheckInterfaceSupport(__uuidof(IDXGIDevice), &umd)))
            stats.driver_version = format("%u.%u.%u.%u (DXGI user-mode driver)", unsigned(HIWORD(umd.HighPart)), unsigned(LOWORD(umd.HighPart)),
                                          unsigned(HIWORD(umd.LowPart)), unsigned(LOWORD(umd.LowPart)));
        a3->Release();
    }
    fac->Release();
#endif
}

void Renderer::end_frame() {
    auto& d = *d_;
    Camera& cam = *d.camera;
    d.stats.draw_calls = d.stats.instances = d.stats.triangles = d.stats.shadow_draws = 0;
    d.stats.material_changes = d.stats.pipeline_changes = d.stats.mesh_binds = 0;
    d.stats.vsync = d.settings.vsync;
    // V1.3: the GPU timer starts here, with the frame's first GPU command. V1.2 started it in begin_frame, before
    // the CPU had built the frame: on D3D11 (and any backend that executes commands as they are recorded) the
    // measured span then included GPU idle time waiting for the CPU, so "GPU ms" tracked the frame time.
    if (d.gpu_timer) d.gpu_timer->Begin(d.ctx);
    {
        MapHelper<FrameCB> cb(d.ctx, d.cb_frame, MAP_WRITE, MAP_FLAG_DISCARD);
        store(cb->view_proj, cam.view_proj);
        for (int c = 0; c < 3; ++c) store(cb->shadow_view_proj[c], d.cascade_vp[c]);
        cb->cascade_end[0] = d.cascade_end[0];
        cb->cascade_end[1] = d.cascade_end[1];
        cb->cascade_end[2] = d.cascade_end[2];
        cb->cascade_end[3] = 0;
        const auto& L = d.lighting;
        store4(cb->sun_dir, normalize(L.sun_dir), L.sun_intensity);
        store4(cb->sun_color, L.sun_color, L.lights_on);  // w: night lights factor (emissive)
        store4(cb->sky_zenith, L.sky_zenith, 1);
        store4(cb->sky_horizon, L.sky_horizon, 1);
        store4(cb->ground, L.ground, 1);
        cb->params[0] = float(std::fmod(d.time_s, 3600.0));
        cb->params[1] = L.exposure;
        cb->params[2] = 1.f / float(d.settings.shadow_resolution);
        cb->params[3] = L.fog_density;
        store4(cb->view_forward, normalize(cam.forward), float(cam.position.y));
        cb->camera_pos[0] = float(cam.position.x);
        cb->camera_pos[1] = float(cam.position.y);
        cb->camera_pos[2] = float(cam.position.z);
        cb->camera_pos[3] = L.expedition ? 0.f : 1.f;
        cb->weather[0] = std::max(0.f, std::min(1.f, L.wetness));
        cb->weather[1] = d.settings.shadow_blend ? 0.15f : 0.f;
        cb->weather[2] = L.far_terrain ? 1.f : 0.f;
        cb->weather[3] = L.volumetric_clouds ? 1.f : 0.f;
        cb->water_mask=d.water_mask;
        cb->snow[0] = L.expedition ? L.snow.cover : 0.f;
        const unsigned markCount=std::min(32u,L.snow.count);
        cb->snow[1] = float(markCount);
        cb->snow[2] = L.expedition ? L.snow.tint : 0.f;
        cb->snow[3] = L.expedition?L.snow.aurora:0;
        for (unsigned i=0;i<markCount;++i) cb->snow_marks[i]=L.snow.marks[i];
        cb->params2[0] = L.ambient;
        cb->params2[1] = float(L.debug_view);
        cb->params2[2] = float(std::fmod(d.time_s, 1000.0));
        cb->params2[3] = L.shadow_strength;
        int n = std::min<int>(kMaxPointLights, int(L.lights.size()));
        cb->light_count[0] = float(n);
        cb->light_count[1] = cb->light_count[2] = cb->light_count[3] = 0;
        for (int k = 0; k < kMaxPointLights; ++k) {
            if (k < n) {
                const auto& pl = L.lights[size_t(k)];
                store4(cb->light_pos[k], Vec3(pl.position - cam.position), pl.radius);
                store4(cb->light_color[k], pl.color, 0);
                store4(cb->light_dir[k], pl.direction, pl.cos_outer);
            } else {
                store4(cb->light_pos[k], Vec3{0, 0, 0}, 1);
                store4(cb->light_color[k], Vec3{0, 0, 0}, 0);
                store4(cb->light_dir[k], Vec3{0, 0, 0}, -2);
            }
        }
    }
    {
        MapHelper<float> m(d.ctx, d.cb_sky, MAP_WRITE, MAP_FLAG_DISCARD);
        store(m, inverse(cam.view_proj));
    }
    if (d.pass_timer[0]) d.pass_timer[0]->Begin(d.ctx);
    d.shadow_pass();
    if (d.pass_timer[0]) {
        double sec = 0;
        if (d.pass_timer[0]->End(d.ctx, sec)) d.stats.gpu_pass_ms[0] = sec * 1000.0;
    }
    if (d.pass_timer[1]) d.pass_timer[1]->Begin(d.ctx);

    auto* back_rtv = d.swap->GetCurrentBackBufferRTV();
    auto* rtv = back_rtv;
    auto* dsv = d.swap->GetDepthBufferDSV();
    if (d.samples > 1) {   // V1.3 MSAA: scene into multisampled targets, resolved before the UI
        d.ensure_msaa_targets();
        rtv = d.msaa_color->GetDefaultView(TEXTURE_VIEW_RENDER_TARGET);
        dsv = d.msaa_depth->GetDefaultView(TEXTURE_VIEW_DEPTH_STENCIL);
    }
    d.ctx->SetRenderTargets(1, &rtv, dsv, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    const float clear[4] = {0, 0, 0, 1};
    d.ctx->ClearRenderTarget(rtv, clear, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    d.ctx->ClearDepthStencil(dsv, CLEAR_DEPTH_FLAG, 0.f, 0, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    Viewport vp;
    vp.Width = float(d.swap->GetDesc().Width);
    vp.Height = float(d.swap->GetDesc().Height);
    d.ctx->SetViewports(1, &vp, d.swap->GetDesc().Width, d.swap->GetDesc().Height);

    // Split visible draws by pass, sort for state coherence (material, mesh, LOD, submesh).
    std::vector<std::pair<std::uint32_t, std::uint32_t>> per_pass[3];
    std::vector<float> blend_depth;
    for (std::uint32_t i = 0; i < d.draws.size(); ++i) {
        const auto& di = d.draws[i];
        if (!di.visible) continue;
        for (std::uint32_t s = 0; s < di.mesh->material_slots.size(); ++s) {
            if (!di.mesh->lods[di.lod].submeshes[s].count) continue;
            const GpuMaterial* mat = (*di.materials)[std::min<size_t>(di.mesh->material_slots[s], di.materials->size() - 1)];
            per_pass[int(mat->alpha == AlphaMode::Opaque ? Pass::Opaque : mat->alpha == AlphaMode::Mask ? Pass::Mask : Pass::Blend)]
                .push_back({i, s});
        }
    }
    auto mat_of = [&](const std::pair<std::uint32_t, std::uint32_t>& it) {
        const auto& di = d.draws[it.first];
        return (*di.materials)[std::min<size_t>(di.mesh->material_slots[it.second], di.materials->size() - 1)];
    };
    for (int p = 0; p < 2; ++p)
        std::sort(per_pass[p].begin(), per_pass[p].end(), [&](const auto& a, const auto& b) {
            const auto *ma = mat_of(a), *mb = mat_of(b);
            if (ma != mb) return ma < mb;
            const auto &da = d.draws[a.first], &db = d.draws[b.first];
            if (da.mesh != db.mesh) return da.mesh < db.mesh;
            if (da.lod != db.lod) return da.lod < db.lod;
            return a.second < b.second;
        });
    // Transparent: back to front.
    std::sort(per_pass[2].begin(), per_pass[2].end(), [&](const auto& a, const auto& b) {
        return dot(d.draws[a.first].center, cam.forward) > dot(d.draws[b.first].center, cam.forward);
    });
    d.draw_mesh_pass(Pass::Opaque, per_pass[0]);
    d.draw_mesh_pass(Pass::Mask, per_pass[1]);
    if (d.lighting.ambient_occlusion && d.samples > 1) d.ambient_occlusion(rtv, dsv, vp);

    // Sky fills pixels still at the far plane (reversed Z: depth 0).
    d.ctx->SetPipelineState(d.pso_sky);
    d.ctx->CommitShaderResources(d.srb_sky, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    DrawAttribs sky;
    sky.NumVertices = 3;
    d.ctx->Draw(sky);

    // Water surfaces, then other transparent geometry.
    if (!d.water.empty()) {
        d.ctx->SetPipelineState(d.pso_water);
        for (size_t start = 0; start < d.water.size(); start += kInstanceBlock) {
            size_t n = std::min<size_t>(kInstanceBlock, d.water.size() - start);
            {
                MapHelper<InstanceData> m(d.ctx, d.instances, MAP_WRITE, MAP_FLAG_DISCARD);
                for (size_t k = 0; k < n; ++k) m[k] = d.water[start + k].inst;
            }
            for (size_t k = 0; k < n; ++k) {
                const auto& w = d.water[start + k];
                d.ctx->SetPipelineState(w.inst.extra[3]<-4.5f?d.pso_sea.RawPtr():d.pso_water.RawPtr());
                d.ctx->CommitShaderResources(w.material->impl->srb, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                IBuffer* vbs[] = {w.mesh->impl->vb, d.instances};
                Uint64 offs[] = {0, 0};
                d.ctx->SetVertexBuffers(0, 2, vbs, offs, RESOURCE_STATE_TRANSITION_MODE_TRANSITION, SET_VERTEX_BUFFERS_FLAG_RESET);
                d.ctx->SetIndexBuffer(w.mesh->impl->ib, 0, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
                for (const auto& range : w.mesh->lods[0].submeshes) {  // large county water has several parts
                    DrawIndexedAttribs da;
                    da.IndexType = VT_UINT32;
                    da.NumIndices = range.count;
                    da.FirstIndexLocation = range.first;
                    da.NumInstances = 1;
                    da.FirstInstanceLocation = Uint32(k);
                    d.ctx->DrawIndexed(da);
                    d.stats.draw_calls++;
                }
            }
        }
    }
    if (d.pass_timer[1]) {
        double sec = 0;
        if (d.pass_timer[1]->End(d.ctx, sec)) d.stats.gpu_pass_ms[1] = sec * 1000.0;
    }
    if (d.pass_timer[2]) d.pass_timer[2]->Begin(d.ctx);
    d.draw_mesh_pass(Pass::Blend, per_pass[2]);
    d.drawParticles();
    d.draw_lines();
    if (d.samples > 1) {
        ResolveTextureSubresourceAttribs ra;
        ra.SrcTextureTransitionMode = RESOURCE_STATE_TRANSITION_MODE_TRANSITION;
        ra.DstTextureTransitionMode = RESOURCE_STATE_TRANSITION_MODE_TRANSITION;
        d.ctx->ResolveTextureSubresource(d.msaa_color, back_rtv->GetTexture(), ra);
        d.ctx->SetRenderTargets(1, &back_rtv, nullptr, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
    }
    d.draw_ui();
    if (d.pass_timer[2]) {
        double sec = 0;
        if (d.pass_timer[2]->End(d.ctx, sec)) d.stats.gpu_pass_ms[2] = sec * 1000.0;
    }

    if (d.gpu_timer) {
        double seconds = 0;
        if (d.gpu_timer->End(d.ctx, seconds)) d.stats.gpu_frame_ms = seconds * 1000.0;
    }
    if (d.capture_requested) {
        auto* back = d.swap->GetCurrentBackBufferRTV()->GetTexture();
        TextureDesc td = back->GetDesc();
        td.Name = "capture staging";
        td.Usage = USAGE_STAGING;
        td.CPUAccessFlags = CPU_ACCESS_READ;
        td.BindFlags = BIND_NONE;
        td.MipLevels = 1;
        d.capture_staging.Release();
        d.device->CreateTexture(td, nullptr, &d.capture_staging);
        CopyTextureAttribs copy(back, RESOURCE_STATE_TRANSITION_MODE_TRANSITION, d.capture_staging, RESOURCE_STATE_TRANSITION_MODE_TRANSITION);
        d.ctx->CopyTexture(copy);
        d.capture_requested = false;
        d.capture_ready = true;
    }
    d.swap->Present(d.settings.vsync ? Uint32(std::clamp(d.settings.sync_interval, 1, 4)) : 0u);
    if (++d.frame % 30 == 1) d.query_vram();
}

void Renderer::request_capture() { d_->capture_requested = true; }

bool Renderer::take_capture(std::vector<std::uint8_t>& rgba, int& w, int& h) {
    auto& d = *d_;
    if (!d.capture_ready || !d.capture_staging) return false;
    d.ctx->WaitForIdle();
    const auto& desc = d.capture_staging->GetDesc();
    MappedTextureSubresource mapped;
    d.ctx->MapTextureSubresource(d.capture_staging, 0, 0, MAP_READ, MAP_FLAG_NONE, nullptr, mapped);
    w = int(desc.Width);
    h = int(desc.Height);
    rgba.resize(size_t(w) * h * 4);
    bool bgra = desc.Format == TEX_FORMAT_BGRA8_UNORM || desc.Format == TEX_FORMAT_BGRA8_UNORM_SRGB;
    for (int y = 0; y < h; ++y) {
        const auto* src = static_cast<const std::uint8_t*>(mapped.pData) + size_t(y) * mapped.Stride;
        auto* dst = rgba.data() + size_t(y) * w * 4;
        std::memcpy(dst, src, size_t(w) * 4);
        if (bgra)
            for (int x = 0; x < w; ++x) std::swap(dst[4 * x], dst[4 * x + 2]);
    }
    d.ctx->UnmapTextureSubresource(d.capture_staging, 0, 0);
    d.capture_ready = false;
    return true;
}

}  // namespace bm
