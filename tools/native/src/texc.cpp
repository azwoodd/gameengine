// bobbin_texc: PNG/JPEG -> DDS (DX10 header) runtime textures using DirectXTex on the CPU.
//
//   bobbin_texc --role base   --base IMG [--alpha opaque|mask|blend] [--alpha-cutoff C] [--format bc7|bc3|bc1]
//   bobbin_texc --role normal --normal IMG                (OpenGL/glTF +Y normal map -> BC5_UNORM)
//   bobbin_texc --role orm    (--orm IMG | [--ao IMG] [--roughness IMG] [--metallic IMG])
//                             [--ao-const A] [--roughness-const R] [--metallic-const M]   -> BC7_UNORM
//                             [--ao-channel C] [--roughness-channel C] [--metallic-channel C]  (V1.3: 0..3 = R,G,B,A of
//                             that separate map; default 0. A glTF metallicRoughness image is G = roughness, B = metallic)
//   normal only: [--normal-strength S]   (V1.3: Blender Normal Map Strength, XY scaled by S before renormalising)
//   common: --out OUT.dds [--max-size N (default 1024)] [--quality default|quick] [--threads N] [--no-wrap]
//           [--decode-check]
//   bobbin_texc --version
//
// Prints one JSON object on stdout. Exit codes: 0 ok, 2 invalid input, 6 IO/compression failure.
//
// Colour space: base colour input is sRGB. It is decoded to linear float once, resized/mip-filtered in
// linear float, and the BC7/BC3/BC1 _SRGB encoder re-encodes to sRGB once (DirectXTex applies
// linear->sRGB when the source is float and the target format is _SRGB). Normal and ORM data stay linear.
#include "common.hpp"

#include <DirectXTex.h>
#include "stb_image.h"

#include <algorithm>
#include <atomic>
#include <map>
#include <thread>

using namespace bobbin;
using namespace DirectX;

namespace {

constexpr int kVersion = 3;  // V1.3: channel selection, normal strength. V1.4: DDS sources, normal layouts,
                             // green flip, channel invert/scale
constexpr size_t kMaxInputBytes = size_t(256) << 20;
constexpr size_t kMaxSide = 4096;

struct Args {
    std::string role, out, alpha = "opaque", format, quality = "default";
    std::map<std::string, std::string> maps;  // base, normal, orm, ao, roughness, metallic
    float ao_const = 1.f, rough_const = 1.f, metal_const = 0.f, cutoff = 0.5f;
    std::map<std::string, int> channel;  // ao, roughness, metallic -> 0..3 (default 0 = R)
    float normal_strength = 1.f;
    size_t max_size = 1024;
    unsigned threads = 1;
    bool wrap = true, decode_check = false;
    // V1.4: per-channel operations for ORM sources (gloss -> roughness = invert), normal-map layout / convention.
    std::map<std::string, bool> invert;    // ao, roughness, metallic
    std::map<std::string, float> scale;    // ao, roughness, metallic
    bool normal_flip_green = false;        // DirectX (Y down) normal map -> OpenGL/glTF (Y up)
    std::string normal_layout = "auto";    // auto (2-channel sources rebuild Z), rgb, rg (rebuild Z), ag (DXT5nm)
};

struct Picture {  // float RGBA, values in [0,1] as stored in the file
    size_t w = 0, h = 0;
    int bits = 8, channels = 0;
    std::string path, sha256, format = "png/jpeg";
    std::vector<float> px;
};

void check(HRESULT hr, const char* what) {
    if (FAILED(hr)) {
        char b[160];
        std::snprintf(b, sizeof b, "%s failed (HRESULT 0x%08x)", what, static_cast<unsigned>(hr));
        throw ToolError(kExitIO, b);
    }
}

float parse_float(const std::string& s, const char* name) {
    char* end = nullptr;
    const float v = std::strtof(s.c_str(), &end);
    if (s.empty() || *end || !std::isfinite(v)) throw ToolError(kExitInvalid, std::string("invalid number for ") + name);
    return v;
}

const char* dxgi_name(DXGI_FORMAT f) {
    switch (f) {
        case DXGI_FORMAT_BC1_UNORM: return "BC1"; case DXGI_FORMAT_BC1_UNORM_SRGB: return "BC1_SRGB";
        case DXGI_FORMAT_BC2_UNORM: return "BC2"; case DXGI_FORMAT_BC2_UNORM_SRGB: return "BC2_SRGB";
        case DXGI_FORMAT_BC3_UNORM: return "BC3"; case DXGI_FORMAT_BC3_UNORM_SRGB: return "BC3_SRGB";
        case DXGI_FORMAT_BC4_UNORM: return "BC4"; case DXGI_FORMAT_BC4_SNORM: return "BC4_SNORM";
        case DXGI_FORMAT_BC5_UNORM: return "BC5"; case DXGI_FORMAT_BC5_SNORM: return "BC5_SNORM";
        case DXGI_FORMAT_BC6H_UF16: return "BC6H_UF16"; case DXGI_FORMAT_BC6H_SF16: return "BC6H_SF16";
        case DXGI_FORMAT_BC7_UNORM: return "BC7"; case DXGI_FORMAT_BC7_UNORM_SRGB: return "BC7_SRGB";
        case DXGI_FORMAT_R8G8B8A8_UNORM: return "RGBA8"; case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB: return "RGBA8_SRGB";
        case DXGI_FORMAT_B8G8R8A8_UNORM: return "BGRA8"; case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB: return "BGRA8_SRGB";
        case DXGI_FORMAT_B8G8R8X8_UNORM: return "BGRX8"; case DXGI_FORMAT_R8G8_UNORM: return "RG8";
        case DXGI_FORMAT_R8_UNORM: return "R8"; case DXGI_FORMAT_A8_UNORM: return "A8";
        case DXGI_FORMAT_B5G6R5_UNORM: return "B5G6R5"; case DXGI_FORMAT_R16G16B16A16_UNORM: return "RGBA16";
        default: return nullptr;
    }
}

// V1.4: DDS source textures (BC1-BC5, BC7, uncompressed 8/16-bit; legacy DXT1/3/5, ATI1/ATI2 FourCCs are read by
// DirectXTex). The top mip is decoded to float with the values AS STORED: sRGB formats are reinterpreted as their
// linear twins so the base-colour path decodes sRGB itself, exactly as for PNG/JPEG. HDR (BC6H) and unlisted formats
// are refused with their name - never silently converted.
Picture load_dds(const std::vector<uint8_t>& file, Picture& p) {
    TexMetadata md{};
    ScratchImage loaded;
    check(LoadFromDDSMemory(file.data(), file.size(), DDS_FLAGS_NONE, &md, loaded), "LoadFromDDSMemory");
    if (md.dimension != TEX_DIMENSION_TEXTURE2D || md.arraySize != 1 || md.depth != 1 || md.IsCubemap())
        throw ToolError(kExitInvalid, "DDS cube maps, volumes and arrays are not supported as material textures: " + p.path);
    const char* name = dxgi_name(md.format);
    if (!name || md.format == DXGI_FORMAT_BC6H_UF16 || md.format == DXGI_FORMAT_BC6H_SF16)
        throw ToolError(kExitInvalid, std::string("DDS format ") + (name ? name : std::to_string(int(md.format)).c_str()) +
                                          " is not supported for material textures (use BC1-BC5, BC7 or 8-bit RGBA): " + p.path);
    p.format = std::string("DDS ") + name;
    const Image* top = loaded.GetImage(0, 0, 0);
    Image src = *top;
    src.format = MakeLinear(src.format);   // same bytes, no sRGB decode: values as stored
    ScratchImage flt;
    if (IsCompressed(src.format)) check(Decompress(src, DXGI_FORMAT_R32G32B32A32_FLOAT, flt), "Decompress");
    else check(Convert(src, DXGI_FORMAT_R32G32B32A32_FLOAT, TEX_FILTER_DEFAULT, TEX_THRESHOLD_DEFAULT, flt), "Convert");
    const Image* f = flt.GetImage(0, 0, 0);
    p.w = f->width;
    p.h = f->height;
    if (p.w > kMaxSide * 4 || p.h > kMaxSide * 4) throw ToolError(kExitInvalid, "DDS too large: " + p.path);
    const bool snorm = md.format == DXGI_FORMAT_BC4_SNORM || md.format == DXGI_FORMAT_BC5_SNORM;
    switch (md.format) {
        case DXGI_FORMAT_BC4_UNORM: case DXGI_FORMAT_BC4_SNORM: case DXGI_FORMAT_R8_UNORM: p.channels = 1; break;
        case DXGI_FORMAT_BC5_UNORM: case DXGI_FORMAT_BC5_SNORM: case DXGI_FORMAT_R8G8_UNORM: p.channels = 2; break;
        default: p.channels = HasAlpha(md.format) ? 4 : 3;
    }
    p.bits = md.format == DXGI_FORMAT_R16G16B16A16_UNORM ? 16 : 8;
    p.px.resize(p.w * p.h * 4);
    for (size_t y = 0; y < p.h; ++y) {
        const float* r = reinterpret_cast<const float*>(f->pixels + y * f->rowPitch);
        for (size_t x = 0; x < p.w * 4; ++x) {
            float v = r[x];
            if (snorm && (x % 4) < 2) v = v * 0.5f + 0.5f;
            p.px[y * p.w * 4 + x] = std::isfinite(v) ? std::min(std::max(v, 0.f), 1.f) : 0.f;
        }
    }
    return p;
}

Picture load(const std::string& path) {
    Picture p;
    p.path = path;
    const std::vector<uint8_t> file = read_file(path, kMaxInputBytes);
    p.sha256 = sha256_hex(file.data(), file.size());
    if (file.size() > size_t(INT32_MAX)) throw ToolError(kExitInvalid, "input too large");
    if (file.size() >= 4 && std::memcmp(file.data(), "DDS ", 4) == 0) return load_dds(file, p);
    const int n = static_cast<int>(file.size());
    int w = 0, h = 0, c = 0;
    if (!stbi_info_from_memory(file.data(), n, &w, &h, &c))
        throw ToolError(kExitInvalid, "unsupported or corrupt image (PNG/JPEG/DDS): " + path);
    p.w = size_t(w);
    p.h = size_t(h);
    p.channels = c;
    p.px.resize(p.w * p.h * 4);
    if (stbi_is_16_bit_from_memory(file.data(), n)) {
        p.bits = 16;
        stbi_us* d = stbi_load_16_from_memory(file.data(), n, &w, &h, &c, 4);
        if (!d) throw ToolError(kExitInvalid, std::string("decode failed: ") + stbi_failure_reason());
        for (size_t i = 0; i < p.px.size(); ++i) p.px[i] = d[i] / 65535.f;
        stbi_image_free(d);
    } else {
        stbi_uc* d = stbi_load_from_memory(file.data(), n, &w, &h, &c, 4);
        if (!d) throw ToolError(kExitInvalid, std::string("decode failed: ") + stbi_failure_reason());
        for (size_t i = 0; i < p.px.size(); ++i) p.px[i] = d[i] / 255.f;
        stbi_image_free(d);
    }
    return p;
}

const char* kOrmNames[3] = {"ao", "roughness", "metallic"};

// V1.4: invert (e.g. a gloss map used as roughness) then scale, clamped to [0, 1].
float channel_op(const Args& a, const std::string& name, float v) {
    auto inv = a.invert.find(name);
    if (inv != a.invert.end() && inv->second) v = 1.f - v;
    auto sc = a.scale.find(name);
    if (sc != a.scale.end()) v *= sc->second;
    return std::min(std::max(v, 0.f), 1.f);
}

float srgb_to_linear(float c) { return c <= 0.04045f ? c / 12.92f : std::pow((c + 0.055f) / 1.055f, 2.4f); }
float linear_to_srgb(float c) {
    c = std::clamp(c, 0.f, 1.f);
    return c <= 0.0031308f ? c * 12.92f : 1.055f * std::pow(c, 1.f / 2.4f) - 0.055f;
}

ScratchImage to_scratch(const std::vector<float>& px, size_t w, size_t h) {
    ScratchImage s;
    check(s.Initialize2D(DXGI_FORMAT_R32G32B32A32_FLOAT, w, h, 1, 1), "Initialize2D");
    const Image* img = s.GetImage(0, 0, 0);
    for (size_t y = 0; y < h; ++y) std::memcpy(img->pixels + y * img->rowPitch, &px[y * w * 4], w * 16);
    return s;
}

float* row(const Image& img, size_t y) { return reinterpret_cast<float*>(img.pixels + y * img.rowPitch); }

TEX_FILTER_FLAGS wrap_flags(const Args& a) { return a.wrap ? TEX_FILTER_WRAP : TEX_FILTER_DEFAULT; }

ScratchImage resize_to(ScratchImage src, size_t w, size_t h, const Args& a) {
    const Image* img = src.GetImage(0, 0, 0);
    if (img->width == w && img->height == h) return src;
    ScratchImage out;
    check(Resize(*img, w, h, TEX_FILTER_TRIANGLE | TEX_FILTER_FORCE_NON_WIC | wrap_flags(a), out), "Resize");
    return out;
}

bool is_pow2(size_t v) { return v && !(v & (v - 1)); }

// Compress every image of a mip chain; large images are split into horizontal bands (multiples of
// 4 rows) compressed on up to `threads` worker threads. Block results do not depend on the split.
ScratchImage compress_chain(const ScratchImage& chain, DXGI_FORMAT fmt, TEX_COMPRESS_FLAGS flags, unsigned threads) {
    const TexMetadata& md = chain.GetMetadata();
    ScratchImage out;
    check(out.Initialize2D(fmt, md.width, md.height, 1, md.mipLevels), "Initialize2D(compressed)");
    struct Task { size_t mip, y0, rows; };
    std::vector<Task> tasks;
    const size_t band = 64;
    for (size_t m = 0; m < md.mipLevels; ++m) {
        const Image* src = chain.GetImage(m, 0, 0);
        for (size_t y = 0; y < src->height; y += band) tasks.push_back({m, y, std::min(band, src->height - y)});
    }
    std::atomic<size_t> next{0};
    std::atomic<HRESULT> failure{S_OK};
    auto worker = [&] {
        for (size_t t; (t = next.fetch_add(1)) < tasks.size() && SUCCEEDED(failure.load());) {
            const Task& k = tasks[t];
            const Image* src = chain.GetImage(k.mip, 0, 0);
            const Image* dst = out.GetImage(k.mip, 0, 0);
            Image part = *src;
            part.height = k.rows;
            part.pixels = src->pixels + k.y0 * src->rowPitch;
            part.slicePitch = src->rowPitch * k.rows;
            ScratchImage piece;
            const HRESULT hr = Compress(part, fmt, flags, TEX_THRESHOLD_DEFAULT, piece);
            if (FAILED(hr)) { failure = hr; return; }
            const Image* c = piece.GetImage(0, 0, 0);
            const size_t block_rows = (k.rows + 3) / 4;
            if (c->rowPitch != dst->rowPitch) { failure = E_FAIL; return; }
            std::memcpy(dst->pixels + (k.y0 / 4) * dst->rowPitch, c->pixels, block_rows * c->rowPitch);
        }
    };
    const unsigned n = std::max(1u, std::min<unsigned>(threads, 16));
    std::vector<std::thread> pool;
    for (unsigned i = 1; i < n; ++i) pool.emplace_back(worker);
    worker();
    for (auto& t : pool) t.join();
    check(failure.load(), "Compress");
    return out;
}

double psnr(double mse) { return mse <= 0 ? 99.0 : 10.0 * std::log10(255.0 * 255.0 / mse); }

int run(const Args& a) {
    const auto need = [&](const char* k) -> const std::string& {
        auto it = a.maps.find(k);
        if (it == a.maps.end()) throw ToolError(kExitInvalid, std::string("missing --") + k);
        return it->second;
    };
    if (a.out.empty()) throw ToolError(kExitInvalid, "missing --out");
    if (a.max_size < 1 || a.max_size > kMaxSide) throw ToolError(kExitInvalid, "--max-size must be 1..4096");
    std::vector<Picture> inputs;
    std::vector<std::string> names;
    auto add = [&](const char* k) {
        inputs.push_back(load(need(k)));
        names.push_back(k);
    };
    DXGI_FORMAT fmt = DXGI_FORMAT_UNKNOWN;
    if (a.role == "base") {
        for (const auto& [k, v] : a.maps)
            if (k != "base") throw ToolError(kExitInvalid, "role base takes only --base");
        add("base");
        const std::string f = a.format.empty() ? "bc7" : a.format;
        if (f == "bc7") fmt = DXGI_FORMAT_BC7_UNORM_SRGB;
        else if (f == "bc3") fmt = DXGI_FORMAT_BC3_UNORM_SRGB;
        else if (f == "bc1" && a.alpha == "opaque") fmt = DXGI_FORMAT_BC1_UNORM_SRGB;
        else throw ToolError(kExitInvalid, "base format must be bc7, bc3 or (opaque only) bc1");
        if (a.alpha != "opaque" && a.alpha != "mask" && a.alpha != "blend") throw ToolError(kExitInvalid, "--alpha");
    } else if (a.role == "normal") {
        for (const auto& [k, v] : a.maps)
            if (k != "normal") throw ToolError(kExitInvalid, "role normal takes only --normal");
        if (!a.format.empty() && a.format != "bc5") throw ToolError(kExitInvalid, "normal format must be bc5");
        add("normal");
        fmt = DXGI_FORMAT_BC5_UNORM;
    } else if (a.role == "orm") {
        if (!a.format.empty() && a.format != "bc7") throw ToolError(kExitInvalid, "orm format must be bc7");
        if (a.maps.count("orm")) {
            if (a.maps.size() != 1) throw ToolError(kExitInvalid, "--orm excludes --ao/--roughness/--metallic");
            add("orm");
        } else {
            for (const auto& [k, v] : a.maps)
                if (k != "ao" && k != "roughness" && k != "metallic") throw ToolError(kExitInvalid, "unexpected map for role orm");
            for (const char* k : {"ao", "roughness", "metallic"})
                if (a.maps.count(k)) add(k);
        }
        fmt = DXGI_FORMAT_BC7_UNORM;
    } else {
        throw ToolError(kExitInvalid, "--role must be base, normal or orm");
    }
    for (float v : {a.ao_const, a.rough_const, a.metal_const, a.cutoff})
        if (v < 0 || v > 1) throw ToolError(kExitInvalid, "constants must lie in [0,1]");
    for (const auto& [k, c] : a.channel) {
        if (c < 0 || c > 3) throw ToolError(kExitInvalid, "channels must be 0..3");
        if (a.role != "orm" || !a.maps.count(k)) throw ToolError(kExitInvalid, "--" + k + "-channel needs --" + k + " (role orm)");
    }
    if (!(a.normal_strength >= 0.f && a.normal_strength <= 10.f)) throw ToolError(kExitInvalid, "--normal-strength must be 0..10");
    if (a.normal_strength != 1.f && a.role != "normal") throw ToolError(kExitInvalid, "--normal-strength is for role normal");

    // Target size: the largest input, scaled so its longer side is at most max_size (aspect preserved).
    size_t sw = 1, sh = 1;
    for (const auto& p : inputs) { sw = std::max(sw, p.w); sh = std::max(sh, p.h); }
    size_t tw = sw, th = sh;
    if (std::max(sw, sh) > a.max_size) {
        const double s = double(a.max_size) / double(std::max(sw, sh));
        tw = std::max<size_t>(1, size_t(std::llround(sw * s)));
        th = std::max<size_t>(1, size_t(std::llround(sh * s)));
    }
    // Direct3D requires block-compressed top levels to be whole 4x4 blocks: round down to a multiple of 4.
    if (tw >= 4) tw -= tw % 4;
    if (th >= 4) th -= th % 4;

    // Build the linear float base level.
    std::vector<float> base(tw * th * 4);
    if (a.role == "base") {
        Picture& p = inputs[0];
        for (size_t i = 0; i < p.w * p.h; ++i) {
            for (int c = 0; c < 3; ++c) p.px[i * 4 + c] = srgb_to_linear(p.px[i * 4 + c]);
            if (a.alpha == "opaque") p.px[i * 4 + 3] = 1.f;
        }
        ScratchImage s = resize_to(to_scratch(p.px, p.w, p.h), tw, th, a);
        const Image* img = s.GetImage(0, 0, 0);
        for (size_t y = 0; y < th; ++y) std::memcpy(&base[y * tw * 4], row(*img, y), tw * 16);
    } else if (a.role == "normal") {
        Picture& p = inputs[0];
        for (size_t i = 0; i < p.w * p.h; ++i) {
            float* v = &p.px[i * 4];
            // V1.4 layouts: AG (DXT5nm: X in alpha, Y in green); RG / two-channel sources (BC5, RG8) rebuild Z.
            const bool ag = a.normal_layout == "ag";
            float x = (ag ? v[3] : v[0]) * 2 - 1, y = v[1] * 2 - 1, z = v[2] * 2 - 1;
            if (a.normal_flip_green) y = -y;   // DirectX (Y down) -> OpenGL/glTF (Y up)
            if (ag || a.normal_layout == "rg" || (a.normal_layout == "auto" && p.channels == 2))
                z = std::sqrt(std::max(0.f, 1.f - x * x - y * y));
            x *= a.normal_strength;
            y *= a.normal_strength;
            const float len = std::sqrt(x * x + y * y + z * z);
            if (len < 1e-6f) { x = 0; y = 0; z = 1; } else { x /= len; y /= len; z /= len; }
            v[0] = x; v[1] = y; v[2] = z; v[3] = 1;
        }
        ScratchImage s = resize_to(to_scratch(p.px, p.w, p.h), tw, th, a);
        const Image* img = s.GetImage(0, 0, 0);
        for (size_t y = 0; y < th; ++y) std::memcpy(&base[y * tw * 4], row(*img, y), tw * 16);
    } else {
        for (size_t i = 0; i < tw * th; ++i) {
            base[i * 4 + 0] = a.ao_const; base[i * 4 + 1] = a.rough_const;
            base[i * 4 + 2] = a.metal_const; base[i * 4 + 3] = 1.f;
        }
        for (size_t k = 0; k < inputs.size(); ++k) {
            ScratchImage s = resize_to(to_scratch(inputs[k].px, inputs[k].w, inputs[k].h), tw, th, a);
            const Image* img = s.GetImage(0, 0, 0);
            for (size_t y = 0; y < th; ++y) {
                const float* r = row(*img, y);
                for (size_t x = 0; x < tw; ++x) {
                    float* d = &base[(y * tw + x) * 4];
                    if (names[k] == "orm") {
                        for (int c = 0; c < 3; ++c) d[c] = channel_op(a, kOrmNames[c], r[x * 4 + c]);
                    } else {  // one channel of a separate map (default R: greyscale maps)
                        auto ch = a.channel.find(names[k]);
                        d[names[k] == "ao" ? 0 : names[k] == "roughness" ? 1 : 2] =
                            channel_op(a, names[k], r[x * 4 + (ch == a.channel.end() ? 0 : ch->second)]);
                    }
                }
            }
        }
    }
    for (float& v : base) v = std::isfinite(v) ? v : 0.f;

    // Full mip chain in linear float.
    ScratchImage level0 = to_scratch(base, tw, th);
    const TEX_FILTER_FLAGS mipf = (is_pow2(tw) && is_pow2(th) ? TEX_FILTER_BOX : TEX_FILTER_TRIANGLE) |
                                  TEX_FILTER_FORCE_NON_WIC | wrap_flags(a);
    ScratchImage chain;
    check(GenerateMipMaps(*level0.GetImage(0, 0, 0), mipf, 0, chain), "GenerateMipMaps");
    if (a.role == "base" && a.alpha == "mask") {
        ScratchImage covered;
        check(covered.Initialize(chain.GetMetadata()), "Initialize(coverage)");
        check(ScaleMipMapsAlphaForCoverage(chain.GetImages(), chain.GetImageCount(), chain.GetMetadata(), 0, a.cutoff, covered),
              "ScaleMipMapsAlphaForCoverage");
        chain = std::move(covered);
    }
    std::vector<float> ref_normal;  // renormalised mip 0 vectors, for the decode check
    if (a.role == "normal") {
        for (size_t m = 0; m < chain.GetMetadata().mipLevels; ++m) {
            const Image* img = chain.GetImage(m, 0, 0);
            for (size_t y = 0; y < img->height; ++y) {
                float* r = row(*img, y);
                for (size_t x = 0; x < img->width; ++x) {
                    float* v = &r[x * 4];
                    float len = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
                    float nx = 0, ny = 0, nz = 1;
                    if (len > 1e-6f) { nx = v[0] / len; ny = v[1] / len; nz = v[2] / len; }
                    if (nz < 0) {  // tangent-space normals face +Z; fold and renormalise
                        nz = 0;
                        len = std::sqrt(nx * nx + ny * ny);
                        if (len > 1e-6f) { nx /= len; ny /= len; } else { nx = 0; ny = 0; nz = 1; }
                    }
                    if (m == 0) ref_normal.insert(ref_normal.end(), {nx, ny, nz});
                    v[0] = nx * 0.5f + 0.5f; v[1] = ny * 0.5f + 0.5f; v[2] = nz * 0.5f + 0.5f; v[3] = 1.f;
                }
            }
        }
    }

    TEX_COMPRESS_FLAGS cflags = TEX_COMPRESS_DEFAULT;
    if (a.quality == "quick") cflags = TEX_COMPRESS_BC7_QUICK;
    else if (a.quality != "default") throw ToolError(kExitInvalid, "--quality must be default or quick");
    ScratchImage compressed = compress_chain(chain, fmt, cflags, a.threads);

    Blob blob;
    check(SaveToDDSMemory(compressed.GetImages(), compressed.GetImageCount(), compressed.GetMetadata(),
                          DDS_FLAGS_FORCE_DX10_EXT, blob), "SaveToDDSMemory");
    write_file(a.out, blob.GetBufferPointer(), blob.GetBufferSize());
    const TexMetadata& md = compressed.GetMetadata();

    std::string check_json = "null";
    if (a.decode_check) {
        // Round trip the written file: parse it with DirectXTex, decompress mip 0, compare with the
        // uncompressed mip 0 that was handed to the encoder.
        const std::vector<uint8_t> back = read_file(a.out, size_t(512) << 20);
        TexMetadata bm;
        ScratchImage loaded;
        check(LoadFromDDSMemory(back.data(), back.size(), DDS_FLAGS_NONE, &bm, loaded), "LoadFromDDSMemory");
        if (bm.format != fmt || bm.width != tw || bm.height != th || bm.mipLevels != md.mipLevels)
            throw ToolError(kExitIO, "decode check: DDS metadata differs from what was written");
        const DXGI_FORMAT dfmt = fmt == DXGI_FORMAT_BC5_UNORM ? DXGI_FORMAT_R8G8_UNORM
                               : fmt == DXGI_FORMAT_BC7_UNORM ? DXGI_FORMAT_R8G8B8A8_UNORM
                                                              : DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
        ScratchImage dec;
        check(Decompress(loaded.GetImages(), loaded.GetImageCount(), loaded.GetMetadata(), dfmt, dec), "Decompress");
        const Image* d = dec.GetImage(0, 0, 0);
        // Per-mip decoded means (8-bit units) and alpha-test coverage, from the file's own mip chain.
        std::string levels = "[";
        const size_t bpp = dfmt == DXGI_FORMAT_R8G8_UNORM ? 2 : 4;
        for (size_t m = 0; m < bm.mipLevels; ++m) {
            const Image* li = dec.GetImage(m, 0, 0);
            double sum[4] = {0, 0, 0, 0};
            size_t covered = 0;
            for (size_t y = 0; y < li->height; ++y)
                for (size_t x = 0; x < li->width; ++x) {
                    const uint8_t* q = li->pixels + y * li->rowPitch + x * bpp;
                    for (size_t c = 0; c < bpp; ++c) sum[c] += q[c];
                    if (bpp == 4 && q[3] >= a.cutoff * 255.f) ++covered;
                }
            const double count = double(li->width * li->height);
            char lb[256];
            std::snprintf(lb, sizeof lb, "%s{\"level\":%zu,\"width\":%zu,\"height\":%zu,\"mean\":[%.3f,%.3f,%.3f,%.3f],"
                          "\"coverage\":%.5f}", m ? "," : "", m, li->width, li->height, sum[0] / count, sum[1] / count,
                          sum[2] / count, sum[3] / count, bpp == 4 ? double(covered) / count : 1.0);
            levels += lb;
        }
        levels += "]";
        const Image* ref = chain.GetImage(0, 0, 0);
        const size_t n = tw * th;
        char buf[512];
        if (a.role == "normal") {
            double sum = 0, worst = 0;
            std::vector<float> angles(n);
            for (size_t y = 0; y < th; ++y)
                for (size_t x = 0; x < tw; ++x) {
                    const uint8_t* p = d->pixels + y * d->rowPitch + x * 2;
                    const float nx = p[0] / 255.f * 2 - 1, ny = p[1] / 255.f * 2 - 1;
                    const float nz = std::sqrt(std::max(0.f, 1 - nx * nx - ny * ny));
                    const float len = std::sqrt(nx * nx + ny * ny + nz * nz);
                    const float* r = &ref_normal[(y * tw + x) * 3];
                    const double dot = std::clamp((nx * r[0] + ny * r[1] + nz * r[2]) / std::max(len, 1e-6f), -1.f, 1.f);
                    const double deg = std::acos(dot) * 180.0 / 3.14159265358979323846;
                    angles[y * tw + x] = float(deg);
                    sum += deg;
                    worst = std::max(worst, deg);
                }
            std::nth_element(angles.begin(), angles.begin() + (n * 99) / 100, angles.end());
            std::snprintf(buf, sizeof buf, "{\"mip\":0,\"mean_angle_deg\":%.4f,\"p99_angle_deg\":%.4f,\"max_angle_deg\":%.4f}",
                          sum / double(n), double(angles[(n * 99) / 100]), worst);
        } else {
            double se[4] = {0, 0, 0, 0}, ae[4] = {0, 0, 0, 0};
            for (size_t y = 0; y < th; ++y) {
                const float* r = row(*ref, y);
                for (size_t x = 0; x < tw; ++x) {
                    const uint8_t* p = d->pixels + y * d->rowPitch + x * 4;
                    for (int c = 0; c < 4; ++c) {
                        float v = std::clamp(r[x * 4 + c], 0.f, 1.f);
                        if (a.role == "base" && c < 3) v = linear_to_srgb(v);
                        const double e = double(p[c]) - double(std::lround(v * 255.f));
                        se[c] += e * e;
                        ae[c] += std::abs(e);
                    }
                }
            }
            const double rgb_mse = (se[0] + se[1] + se[2]) / (3.0 * double(n));
            std::snprintf(buf, sizeof buf,
                          "{\"mip\":0,\"space\":\"%s\",\"psnr_rgb_db\":%.3f,\"psnr_db\":[%.3f,%.3f,%.3f,%.3f],"
                          "\"mean_abs_error\":[%.4f,%.4f,%.4f,%.4f]}",
                          a.role == "base" ? "srgb8" : "linear8", psnr(rgb_mse), psnr(se[0] / n), psnr(se[1] / n),
                          psnr(se[2] / n), psnr(se[3] / n), ae[0] / n, ae[1] / n, ae[2] / n, ae[3] / n);
        }
        check_json = std::string(buf);
        check_json.pop_back();
        check_json += ",\"levels\":" + levels + "}";
    }

    std::string sources = "[", sources_fmt;
    for (size_t k = 0; k < inputs.size(); ++k) {
        char b[96];
        std::snprintf(b, sizeof b, ",\"width\":%zu,\"height\":%zu,\"bits\":%d,\"channels\":%d,\"sha256\":", inputs[k].w,
                      inputs[k].h, inputs[k].bits, inputs[k].channels);
        sources_fmt += (k ? "," : "") + json_string(inputs[k].format);
        sources += (k ? ",{" : "{") + std::string("\"map\":") + json_string(names[k]) + ",\"path\":" +
                   json_string(inputs[k].path) + b + json_string(inputs[k].sha256) + "}";
    }
    sources += "]";
    std::printf("{\"tool\":\"bobbin_texc\",\"version\":%d,\"role\":%s,\"format\":%d,\"width\":%zu,\"height\":%zu,"
                "\"mips\":%zu,\"bytes\":%zu,\"sha256\":%s,\"alpha\":%s,\"sources\":%s,\"source_formats\":[%s],\"decode_check\":%s}\n",
                kVersion, json_string(a.role).c_str(), int(fmt), md.width, md.height, md.mipLevels, blob.GetBufferSize(),
                json_string(sha256_hex(blob.GetBufferPointer(), blob.GetBufferSize())).c_str(),
                json_string(a.role == "base" ? a.alpha : "none").c_str(), sources.c_str(), sources_fmt.c_str(),
                check_json.c_str());
    return 0;
}

Args parse(int argc, char** argv) {
    Args a;
    for (int i = 1; i < argc; ++i) {
        const std::string k = argv[i];
        auto value = [&]() -> std::string {
            if (i + 1 >= argc) throw ToolError(kExitInvalid, "missing value for " + k);
            return argv[++i];
        };
        if (k == "--role") a.role = value();
        else if (k == "--out") a.out = value();
        else if (k == "--alpha") a.alpha = value();
        else if (k == "--format") a.format = value();
        else if (k == "--quality") a.quality = value();
        else if (k == "--alpha-cutoff") a.cutoff = parse_float(value(), "--alpha-cutoff");
        else if (k == "--ao-const") a.ao_const = parse_float(value(), "--ao-const");
        else if (k == "--roughness-const") a.rough_const = parse_float(value(), "--roughness-const");
        else if (k == "--metallic-const") a.metal_const = parse_float(value(), "--metallic-const");
        else if (k == "--ao-channel" || k == "--roughness-channel" || k == "--metallic-channel") {
            const std::string name = k.substr(2, k.size() - 2 - 8);
            if (a.channel.count(name)) throw ToolError(kExitInvalid, "duplicate " + k);
            a.channel[name] = int(parse_float(value(), k.c_str()));
        } else if (k == "--normal-strength") a.normal_strength = parse_float(value(), "--normal-strength");
        else if (k == "--ao-invert" || k == "--roughness-invert" || k == "--metallic-invert")
            a.invert[k.substr(2, k.size() - 2 - 7)] = true;
        else if (k == "--ao-scale" || k == "--roughness-scale" || k == "--metallic-scale")
            a.scale[k.substr(2, k.size() - 2 - 6)] = parse_float(value(), k.c_str());
        else if (k == "--normal-flip-green") a.normal_flip_green = true;
        else if (k == "--normal-layout") {
            a.normal_layout = value();
            if (a.normal_layout != "auto" && a.normal_layout != "rgb" && a.normal_layout != "rg" && a.normal_layout != "ag")
                throw ToolError(kExitInvalid, "--normal-layout must be auto, rgb, rg or ag");
        }
        else if (k == "--max-size") a.max_size = size_t(parse_float(value(), "--max-size"));
        else if (k == "--threads") a.threads = unsigned(parse_float(value(), "--threads"));
        else if (k == "--no-wrap") a.wrap = false;
        else if (k == "--decode-check") a.decode_check = true;
        else if (k == "--base" || k == "--normal" || k == "--orm" || k == "--ao" || k == "--roughness" || k == "--metallic") {
            const std::string name = k.substr(2);
            if (a.maps.count(name)) throw ToolError(kExitInvalid, "duplicate " + k);
            a.maps[name] = value();
        } else throw ToolError(kExitInvalid, "unknown argument " + k);
    }
    return a;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--version") {
            std::printf("{\"tool\":\"bobbin_texc\",\"version\":%d,\"directxtex\":%d,\"stb_image\":\"2.34\"}\n", kVersion,
                        DIRECTX_TEX_VERSION);
            return 0;
        }
        return run(parse(argc, argv));
    } catch (const ToolError& e) {
        print_error("bobbin_texc", e.code, e.what());
        return e.code;
    } catch (const std::exception& e) {
        print_error("bobbin_texc", kExitIO, e.what());
        return kExitIO;
    }
}
