#include "Payloads.hpp"

#include <algorithm>
#include <cstring>
#include <unordered_map>

namespace bm {

namespace {
bool finite3(float a, float b, float c) { return std::isfinite(a) && std::isfinite(b) && std::isfinite(c); }
constexpr std::uint32_t magic(const char (&s)[5]) {
    return std::uint32_t(std::uint8_t(s[0])) | std::uint32_t(std::uint8_t(s[1])) << 8 |
           std::uint32_t(std::uint8_t(s[2])) << 16 | std::uint32_t(std::uint8_t(s[3])) << 24;
}
}  // namespace

ByteSpan unwrap_owpk(ByteSpan d) {
    require(d.size() >= 64 && d.size() <= kMaxObjectBytes, "OWPK size");
    require(le32(d, 0) == magic("OWPK") && le32(d, 4) == 1 && le32(d, 8) == 64 && le32(d, 12) == 0 &&
                le64(d, 16) == 64 && le64(d, 24) == d.size() - 64,
            "OWPK header");
    ByteSpan payload = d.subspan(64);
    Digest digest = sha256(payload);
    require(std::equal(digest.begin(), digest.end(), d.begin() + 32), "OWPK payload digest");
    return payload;
}

static void finalize_tangents(MeshData& m) {
    for (auto& v : m.vertices) {
        Vec3 n{v.nx, v.ny, v.nz};
        Vec3 t = std::fabs(n.y) < 0.9f ? normalize(cross(Vec3{0, 1, 0}, n)) : normalize(cross(Vec3{1, 0, 0}, n));
        v.tx = t.x; v.ty = t.y; v.tz = t.z; v.tw = 1;
    }
}

MeshData parse_geo1(ByteSpan p) {
    require(p.size() >= 12 && le32(p, 0) == magic("GEO1"), "GEO1 magic");
    std::uint32_t points = le32(p, 4), count = le32(p, 8);
    require(points > 0 && points <= 65536 && count > 0 && count <= 65536 && count % 3 == 0, "GEO1 counts");
    require(p.size() == 12 + std::size_t(points) * 12 + std::size_t(count) * 4, "GEO1 length");
    MeshData m;
    m.from_geo1 = true;
    m.vertices.resize(points);
    for (std::uint32_t i = 0; i < points; ++i) {
        auto& v = m.vertices[i];
        v = {};
        v.px = lef32(p, 12 + i * 12);
        v.py = lef32(p, 16 + i * 12);
        v.pz = lef32(p, 20 + i * 12);
        require(finite3(v.px, v.py, v.pz), "GEO1 vertex");
        m.bounds.add({v.px, v.py, v.pz});
    }
    m.indices.resize(count);
    std::size_t base = 12 + std::size_t(points) * 12;
    for (std::uint32_t i = 0; i < count; ++i) {
        m.indices[i] = le32(p, base + std::size_t(i) * 4);
        require(m.indices[i] < points, "GEO1 index");
    }
    for (std::uint32_t i = 0; i < count; i += 3) {
        auto& a = m.vertices[m.indices[i]];
        auto& b = m.vertices[m.indices[i + 1]];
        auto& c = m.vertices[m.indices[i + 2]];
        Vec3 n = cross(Vec3{b.px - a.px, b.py - a.py, b.pz - a.pz}, Vec3{c.px - a.px, c.py - a.py, c.pz - a.pz});
        for (auto* v : {&a, &b, &c}) { v->nx += n.x; v->ny += n.y; v->nz += n.z; }
    }
    for (auto& v : m.vertices) {
        Vec3 n = normalize(Vec3{v.nx, v.ny, v.nz});
        if (length(n) < 0.5f) n = {0, 1, 0};
        v.nx = n.x; v.ny = n.y; v.nz = n.z;
    }
    finalize_tangents(m);
    m.material_slots = {0};
    m.lods = {MeshLod{0.f, {IndexRange{0, count}}}};
    m.radius = length(m.bounds.extent());
    return m;
}

MeshData parse_msh2(ByteSpan p) {
    require(p.size() >= 64 && le32(p, 0) == magic("MSH2") && le32(p, 4) == 1, "MSH2 header");
    std::uint32_t nv = le32(p, 8), ni = le32(p, 12), ns = le32(p, 16), nl = le32(p, 20);
    require(le32(p, 24) == 0 && le32(p, 28) == 0 && le32(p, 60) == 0, "MSH2 reserved fields");
    require(nv >= 1 && nv <= (1u << 20) && ni >= 3 && ni <= (8u << 20) && ns >= 1 && ns <= 64 && nl >= 1 && nl <= 8,
            "MSH2 counts");
    MeshData m;
    for (int i = 0; i < 3; ++i) {
        m.bounds.min[i] = lef32(p, 32 + 4 * i);
        m.bounds.max[i] = lef32(p, 44 + 4 * i);
        require(std::isfinite(m.bounds.min[i]) && std::isfinite(m.bounds.max[i]) && m.bounds.min[i] <= m.bounds.max[i],
                "MSH2 bounds");
    }
    m.radius = lef32(p, 56);
    require(std::isfinite(m.radius) && m.radius >= length(m.bounds.extent()) - 1e-3f, "MSH2 radius");
    std::size_t lod_record = 8 + std::size_t(ns) * 8;
    std::size_t off = 64;
    std::size_t expect = off + std::size_t(ns) * 4 + std::size_t(nl) * lod_record + std::size_t(nv) * 48 + std::size_t(ni) * 4;
    require(p.size() == expect, "MSH2 length");
    m.material_slots.resize(ns);
    for (std::uint32_t s = 0; s < ns; ++s) {
        m.material_slots[s] = le32(p, off + 4 * s);
        require(m.material_slots[s] < 64, "MSH2 material slot");
    }
    off += std::size_t(ns) * 4;
    m.lods.resize(nl);
    float previous = 0;
    for (std::uint32_t l = 0; l < nl; ++l) {
        auto& lod = m.lods[l];
        lod.error_m = lef32(p, off);
        require(std::isfinite(lod.error_m) && le32(p, off + 4) == 0, "MSH2 lod header");
        require(l == 0 ? lod.error_m == 0.f : lod.error_m >= previous, "MSH2 lod error order");
        previous = lod.error_m;
        lod.submeshes.resize(ns);
        for (std::uint32_t s = 0; s < ns; ++s) {
            auto& r = lod.submeshes[s];
            r.first = le32(p, off + 8 + 8 * s);
            r.count = le32(p, off + 12 + 8 * s);
            require(r.first <= ni && r.count <= ni - r.first && r.count % 3 == 0, "MSH2 lod range");
            require(l > 0 || r.count > 0, "MSH2 lod0 empty submesh");
        }
        off += lod_record;
    }
    m.vertices.resize(nv);
    std::memcpy(m.vertices.data(), p.data() + off, std::size_t(nv) * 48);
    off += std::size_t(nv) * 48;
    const float eps = 1e-3f;
    for (const auto& v : m.vertices) {
        require(finite3(v.px, v.py, v.pz) && finite3(v.nx, v.ny, v.nz) && finite3(v.tx, v.ty, v.tz) &&
                    std::isfinite(v.tw) && std::isfinite(v.u) && std::isfinite(v.v),
                "MSH2 nonfinite vertex");
        require(v.px >= m.bounds.min.x - eps && v.px <= m.bounds.max.x + eps && v.py >= m.bounds.min.y - eps &&
                    v.py <= m.bounds.max.y + eps && v.pz >= m.bounds.min.z - eps && v.pz <= m.bounds.max.z + eps,
                "MSH2 vertex outside bounds");
        float nl2 = v.nx * v.nx + v.ny * v.ny + v.nz * v.nz, tl2 = v.tx * v.tx + v.ty * v.ty + v.tz * v.tz;
        require(std::fabs(std::sqrt(nl2) - 1.f) <= 0.01f && std::fabs(std::sqrt(tl2) - 1.f) <= 0.01f, "MSH2 normal/tangent length");
        require(v.tw == 1.f || v.tw == -1.f, "MSH2 tangent handedness");
    }
    m.indices.resize(ni);
    std::memcpy(m.indices.data(), p.data() + off, std::size_t(ni) * 4);
    for (auto i : m.indices) require(i < nv, "MSH2 index range");
    return m;
}

MeshData parse_mesh(ByteSpan payload) {
    require(payload.size() >= 4, "mesh payload");
    std::uint32_t tag = le32(payload, 0);
    if (tag == magic("GEO1")) return parse_geo1(payload);
    if (tag == magic("MSH2")) return parse_msh2(payload);
    throw DataError("unknown mesh payload type");
}

static const char* kSurfaceNames[] = {"default", "asphalt", "concrete", "cobble", "grass", "soil",
                                      "wood", "metal", "brick", "glass", "stone", "water_edge", "window"};
const char* surface_name(Surface s) {
    auto i = std::uint32_t(s);
    return i < std::uint32_t(Surface::Count) ? kSurfaceNames[i] : "default";
}
Surface surface_from_name(const std::string& s) {
    for (std::uint32_t i = 0; i < std::uint32_t(Surface::Count); ++i)
        if (s == kSurfaceNames[i]) return Surface(i);
    return Surface::Default;
}

CollisionData parse_col1(ByteSpan p) {
    require(p.size() >= 64 && le32(p, 0) == magic("COL1") && le32(p, 4) == 1, "COL1 header");
    CollisionData c;
    std::uint32_t kind = le32(p, 8), nv = le32(p, 12), ni = le32(p, 16), surface = le32(p, 20);
    require(kind >= 1 && kind <= 3 && surface < std::uint32_t(Surface::Count), "COL1 kind/surface");
    for (int i = 0; i < 4; ++i) require(le32(p, 48 + 4 * i) == 0, "COL1 reserved");
    c.kind = CollisionKind(kind);
    c.surface = Surface(surface);
    for (int i = 0; i < 3; ++i) {
        c.bounds.min[i] = lef32(p, 24 + 4 * i);
        c.bounds.max[i] = lef32(p, 36 + 4 * i);
        require(std::isfinite(c.bounds.min[i]) && std::isfinite(c.bounds.max[i]) && c.bounds.min[i] <= c.bounds.max[i], "COL1 bounds");
    }
    std::size_t off = 64;
    if (c.kind == CollisionKind::Box) {
        require(nv == 0 && ni == 0 && p.size() == 64 + 24, "COL1 box length");
        for (int i = 0; i < 3; ++i) {
            c.half_extents[i] = lef32(p, 64 + 4 * i);
            c.center[i] = lef32(p, 76 + 4 * i);
            require(std::isfinite(c.half_extents[i]) && c.half_extents[i] > 0 && std::isfinite(c.center[i]), "COL1 box");
        }
        return c;
    }
    if (c.kind == CollisionKind::Convex)
        require(nv >= 4 && nv <= 256 && ni == 0, "COL1 convex counts");
    else
        require(nv >= 3 && nv <= 262144 && ni >= 3 && ni <= 1572864 && ni % 3 == 0, "COL1 mesh counts");
    require(p.size() == off + std::size_t(nv) * 12 + std::size_t(ni) * 4, "COL1 length");
    c.vertices.resize(nv);
    for (std::uint32_t i = 0; i < nv; ++i) {
        Vec3 v{lef32(p, off), lef32(p, off + 4), lef32(p, off + 8)};
        off += 12;
        require(finite3(v.x, v.y, v.z), "COL1 vertex");
        require(v.x >= c.bounds.min.x - 1e-3f && v.x <= c.bounds.max.x + 1e-3f && v.y >= c.bounds.min.y - 1e-3f &&
                    v.y <= c.bounds.max.y + 1e-3f && v.z >= c.bounds.min.z - 1e-3f && v.z <= c.bounds.max.z + 1e-3f,
                "COL1 vertex outside bounds");
        c.vertices[i] = v;
    }
    c.indices.resize(ni);
    for (std::uint32_t i = 0; i < ni; ++i) {
        c.indices[i] = le32(p, off + 4 * std::size_t(i));
        require(c.indices[i] < nv, "COL1 index");
    }
    for (std::uint32_t i = 0; i < ni; i += 3) {
        Vec3 a = c.vertices[c.indices[i]], b = c.vertices[c.indices[i + 1]], d = c.vertices[c.indices[i + 2]];
        require(length(cross(b - a, d - a)) > 1e-12f, "COL1 degenerate triangle");
    }
    return c;
}

bool dxgi_is_block_compressed(DxgiFormat f) {
    return f != DxgiFormat::R8G8B8A8_UNORM && f != DxgiFormat::R8G8B8A8_UNORM_SRGB;
}
std::uint32_t dxgi_block_bytes(DxgiFormat f) {
    switch (f) {
        case DxgiFormat::BC1_UNORM: case DxgiFormat::BC1_UNORM_SRGB: case DxgiFormat::BC4_UNORM: return 8;
        case DxgiFormat::R8G8B8A8_UNORM: case DxgiFormat::R8G8B8A8_UNORM_SRGB: return 4;
        default: return 16;
    }
}

std::size_t DdsImage::bytes_from_mip(std::uint32_t first) const {
    std::size_t total = 0;
    for (std::size_t i = first; i < mips.size(); ++i) total += mips[i].size;
    return total;
}

DdsImage parse_dds(ByteSpan p, std::uint32_t first_mip) {
    require(p.size() >= 148 && le32(p, 0) == magic("DDS ") && le32(p, 4) == 124, "DDS header");
    std::uint32_t height = le32(p, 12), width = le32(p, 16), mips = std::max<std::uint32_t>(1, le32(p, 28));
    require(le32(p, 76) == 32 && le32(p, 84) == magic("DX10"), "DDS requires DX10 header");
    std::uint32_t fmt = le32(p, 128), dim = le32(p, 132), misc = le32(p, 136), array = le32(p, 140);
    require(dim == 3 && array == 1 && (misc & 4) == 0, "DDS must be a single 2D texture");
    static const std::uint32_t allowed[] = {28, 29, 71, 72, 77, 78, 80, 83, 95, 98, 99};
    require(std::find(std::begin(allowed), std::end(allowed), fmt) != std::end(allowed), "DDS format not allowed");
    require(width >= 1 && width <= 4096 && height >= 1 && height <= 4096, "DDS dimensions");
    std::uint32_t max_mips = 1;
    for (std::uint32_t s = std::max(width, height); s > 1; s >>= 1) ++max_mips;
    require(mips <= max_mips, "DDS mip count");
    DdsImage img;
    img.format = DxgiFormat(fmt);
    img.width = width;
    img.height = height;
    bool bc = dxgi_is_block_compressed(img.format);
    std::uint32_t bb = dxgi_block_bytes(img.format);
    std::size_t offset = 0;
    std::vector<DdsMip> all;
    for (std::uint32_t i = 0; i < mips; ++i) {
        std::uint32_t w = std::max(1u, width >> i), h = std::max(1u, height >> i);
        std::size_t pitch = bc ? std::size_t((w + 3) / 4) * bb : std::size_t(w) * bb;
        std::size_t rows = bc ? (h + 3) / 4 : h;
        all.push_back({w, h, offset, pitch * rows, pitch});
        offset += pitch * rows;
    }
    require(p.size() == 148 + offset, "DDS data length");
    first_mip = std::min(first_mip, mips - 1);
    std::size_t skip = all[first_mip].offset;
    img.data.assign(p.begin() + 148 + skip, p.end());
    for (std::uint32_t i = first_mip; i < mips; ++i) {
        DdsMip m = all[i];
        m.offset -= skip;
        img.mips.push_back(m);
    }
    img.width = img.mips[0].width;
    img.height = img.mips[0].height;
    return img;
}

}  // namespace bm
