#include "app/WorldForgeNature.hpp"
#include "forge/terrain/TileMesh.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <stdexcept>

namespace bm {
namespace {

constexpr int Side = 1025;
constexpr float Span = 4096.f;
constexpr Vec3 Up{0, 1, 0};
enum Species : unsigned { Oak, Birch, Hazel, Sapling, Boulder, Grass, Gold, Flowers, Fern, Reeds };

// No shared RNG, frame or traversal dependency. One stream per lattice stratum.
struct Random {
    std::uint64_t state;
    float operator()() {
        auto x = (state += 0x9e3779b97f4a7c15ULL);
        x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
        x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
        return float((x ^ (x >> 31)) >> 40) / 16777216.f;
    }
    float angle() { return 6.2831853f * (*this)(); }
};

Vec3 radial(float a) { return {std::cos(a), 0, std::sin(a)}; }

struct Geometry {
    MeshData mesh;
    std::uint32_t first = 0;
    std::uint32_t vertex(Vec3 p, Vec3 n, float u, float v) {
        Vec3 t = normalize(cross(std::abs(n.z) > .9f ? Up : Vec3{0,0,1}, n));
        mesh.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,u,v});
        mesh.bounds.add(p);
        mesh.radius = std::max(mesh.radius, length(p));
        return std::uint32_t(mesh.vertices.size()-1);
    }
    void quad(Vec3 a, Vec3 b, Vec3 c, Vec3 d, Vec3 n) {
        auto i = vertex(a,n,0,1);
        vertex(b,n,1,1);
        vertex(c,n,1,0);
        vertex(d,n,0,0);
        mesh.indices.insert(mesh.indices.end(), {i,i+1,i+2,i,i+2,i+3});
    }
    void branch(Vec3 a, Vec3 b, float r, float end, int sides, const BarkScale* trunk=nullptr) {
        Vec3 dir = normalize(b-a), u = normalize(cross(dir, std::abs(dir.z) < .9f ? Vec3{0,0,1} : Up));
        Vec3 v = cross(dir,u);
        for (int j = 0; j <= sides; ++j) {
            float f = float(j) / float(sides), angle = 6.2831853f*f;
            Vec3 n = u*std::cos(angle)+v*std::sin(angle);
            // Keep bark density close to the same on small and broad trunks.
            float repeats=trunk?trunk->repeats:r>.21f?3.f:(r>.11f?2.f:1.f);
            const float v0=trunk?-a.y/trunk->tile():repeats*length(b-a)/std::max(.9f,12.56f*r);
            auto i = vertex(a+n*r,n,f*repeats,v0);
            vertex(b+n*end,n,f*repeats,trunk?-b.y/trunk->tile():0);
            if (j) mesh.indices.insert(mesh.indices.end(), {i-2,i,i+1,i-2,i+1,i-1});
        }
    }
    void lod(float error) { mesh.lods.push_back({error,{}}); }
    void slot(unsigned id) {
        if (mesh.lods.size() == 1) mesh.material_slots.push_back(id);
        auto next = std::uint32_t(mesh.indices.size());
        mesh.lods.back().submeshes.push_back({first,next-first});
        first = next;
    }
};

MeshData tree(unsigned species,bool cut=false) {
    Geometry g;
    const bool slender = species == Birch || species == Sapling;
    const auto bark=stemScale(slender);
    const float height = bark.height;
    const float width = slender ? 2.4f : 3.6f;
    for (int lod = 0; lod < 3; ++lod) {
        g.lod(float(lod));
        Random rand{9937 + species*177ull};
        const Vec3 fork = radial(rand.angle())*.32f + Up*(slender ? 4.7f : 2.9f);
        const Vec3 tip = Up*(height-.6f) + radial(rand.angle())*.82f;
        float r = bark.radius;
        g.branch(cut?Vec3{}:-Up*.58f, fork, cut?r:r*1.4f, r*.8f, lod ? 5 : 10,&bark);
        if (!lod && !cut)
            for (int j = 0; j < 6; ++j) {
                Vec3 out = radial(float(j)*1.0472f+.29f*species);
                g.branch(Up*(r*1.8f), out*(r*2.65f)-Up*.28f, r*.91f,.048f,5);
            }
        g.branch(fork, tip, r*.82f, .03f, lod ? 4 : 7,&bark);
        std::vector<Vec3> heads;
        for (int j = 0; j < 15; ++j) {
            float t = float(j)/15.f;
            Vec3 out = radial(2.39996f*j+rand()*.7f);
            Vec3 start = lerp(fork,tip,t*.83f);
            Vec3 end = lerp(fork,tip,.24f+.73f*t) + out*(width*(.76f+.38f*rand())*std::sqrt(1.f-t));
            Vec3 elbow = lerp(start,end,.54f)-Up*.38f;
            if (lod < 2) {
                g.branch(start,elbow,r*.49f,r*.27f,lod ? 3 : 5);
                g.branch(elbow,end,r*.29f,.035f,lod ? 3 : 5);
                if (!lod) g.branch(elbow,end+cross(Up,out)*1.2f-Up*.41f,.056f,.012f,4);
            }
            heads.push_back(end);
        }
        g.slot(0);
        // Each spray is attached to a branch tip, facing out and up. Keep the same
        // branch layout at all distances, reducing card count before shrinking the crown.
        for (Vec3 head : heads) {
            int count = lod == 0 ? 16 : lod == 1 ? 8 : 3;
            for (int j = 0; j < count; ++j) {
                float a = rand.angle();
                Vec3 out = radial(a), right = cross(Up,out);
                float size = (1.25f+rand()*1.05f)*(slender ? .87f : 1.f)*(1.f+.31f*lod);
                Vec3 rise = normalize(out*(.22f+rand()) + Up*(rand()*1.6f-.43f))*size;
                Vec3 half = normalize(right+Up*(rand()-.5f))*(size*.61f);
                Vec3 p = head-rise*.22f;
                Vec3 n = normalize(out + Up*(.58f+rand()));
                g.quad(p-half,p+half,p+half+rise,p-half+rise,n);
            }
        }
        g.slot(1);
    }
    return std::move(g.mesh);
}

MeshData groundcover(unsigned kind) {
    Geometry g;
    Random rand{474241+kind};
    std::vector<Vec3> roots;  // where every vertex is rooted
    g.lod(0);
    if (kind == Boulder) {
        for (int i = 0; i < 8; ++i) {
            float a = i*.78539816f, b = (i+1)*.78539816f;
            Vec3 u = radial(a), v = radial(b);
            auto point = [](Vec3 p) { return Vec3{p.x, .55f+.13f*p.z-.09f*p.x, .72f*p.z}; };
            Vec3 p = point(u), q = point(v);
            g.quad(q-Up*.95f,p-Up*.95f,p*.74f,q*.74f,normalize(u+v+Up*.4f));
            g.quad(q*.74f,p*.74f,{.04f,.52f,.11f},{.04f,.52f,.11f},normalize(Up+(u+v)*.18f));
        }
        g.slot(0);
    } else if (kind == Fern) {
        for (int i = 0; i < 13; ++i) {
            Vec3 d = radial(2.39996f*i+rand()*.64f), side = cross(d,Up);
            float reach = .36f+rand()*.56f, height = .32f+.36f*rand();
            auto at = [&](float t) { return d*(t*reach) + Up*(height*t*(2.f-1.42f*reach*t)-.05f); };
            for (int j = 0; j < 13; ++j) {
                float t = j/13.f;
                Vec3 a = at(t), b = at(t+1.f/13);
                Vec3 n = normalize(Up-d*(1.f-1.62f*t));
                g.quad(a-side*.006f,a+side*.006f,b+side*.006f,b-side*.006f,n);
                if (j < 2) continue;
                for (float s : {-1.f,1.f}) {
                    Vec3 tip = a+side*(s*.18f*(1-t*t))+(b-a)*1.65f;
                    g.quad(a,b,tip+Up*.015f,tip,n);
                }
            }
        }
        g.slot(0);
    } else {
        int tufts = kind == Reeds ? 20 : 58;
        std::vector<Vec3> buds,feet;
        for (int i = 0; i < tufts; ++i) {
            Vec3 centre = radial(rand.angle())*(1.53f*std::sqrt(rand()));
            float h = kind == Reeds ? .72f+.72f*rand() : .14f+.28f*rand();
            for (int j = 0; j < 8; ++j) {
                Vec3 out = radial(rand.angle()), side = cross(Up,out)*(.008f+rand()*.013f);
                Vec3 foot = centre+out*(.24f*rand())-Up*.08f;
                Vec3 tip = foot+Up*(.11f+h*(.51f+.61f*rand()))+out*(.05f+.16f*rand())+Vec3{.08f,0,0};
                Vec3 n = normalize(Up+out*.48f);
                Vec3 mid = lerp(foot,tip,.48f)+Up*.052f-out*.043f;
                roots.resize(g.mesh.vertices.size()+5,foot);
                auto k = g.vertex(foot-side,n,0,1);
                g.vertex(foot+side,n,1,1);
                g.vertex(mid-side*.67f,n,0,.5f);
                g.vertex(mid+side*.67f,n,1,.5f);
                g.vertex(tip,n,.5f,0);
                g.mesh.indices.insert(g.mesh.indices.end(), {k,k+1,k+2,k+1,k+3,k+2,k+2,k+3,k+4});
                if (kind == Flowers && j < 2) buds.push_back(tip),feet.push_back(foot);
            }
        }
        g.slot(0);
        for (size_t bud = 0; bud < buds.size(); ++bud) {
            const auto tip = buds[bud];
            roots.resize(g.mesh.vertices.size()+20,feet[bud]);
            float phase = rand.angle(), size = .023f+.019f*rand();
            for (int i = 0; i < 5; ++i) {
                Vec3 d = radial(phase+i*1.256637f)*size, side = cross(Up,d)*.43f;
                Vec3 end = tip+d+Up*(.45f*size);
                g.quad(tip,lerp(tip,end,.56f)-side,end,lerp(tip,end,.56f)+side,Up);
            }
        }
        if (!buds.empty()) g.slot(1);
        for (size_t bud = 0; bud < buds.size(); ++bud) {
            auto tip = buds[bud];
            roots.resize(g.mesh.vertices.size()+4,feet[bud]);
            tip.y += .008f;
            Vec3 a{.012f,0,0}, b{0,0,.012f};
            g.quad(tip-a,tip+b,tip+a,tip-b,Up);
        }
        if (!buds.empty()) g.slot(2);
    }
    if (kind != Boulder) {  // the shaders read the foot of a blade from here. A fern has one, in the middle.
        roots.resize(g.mesh.vertices.size());
        for (size_t i = 0; i < roots.size(); ++i) {
            auto& v = g.mesh.vertices[i];
            v.tx = roots[i].x, v.ty = roots[i].z, v.tz = 0;
        }
    }
    return std::move(g.mesh);
}

void require(bool valid) {
    if (!valid) throw std::runtime_error("invalid Loweswater nature pack or digest");
}

}  // namespace

WorldForgeNature::WorldForgeNature(Renderer* renderer, const fs::path& world, const std::string& pin,
                                   const std::string& pack, double lat, double lon, const forge::HeightSource* grid) {
    auto base = fs::canonical(world)/"nature";
    auto read = [&](const std::string& file, const std::string& digest, std::size_t cap) {
        auto p = base/file;
        require(fs::canonical(p) == p && fs::is_regular_file(p));
        auto bytes = read_file(p, cap);
        require(to_hex(sha256(bytes)) == digest);
        return bytes;
    };
    auto manifest = nlohmann::json::parse(read("manifest.json",pin,65536));
    require((grid ? manifest.at("version") == 3 :
            (pack == "c11b4e53095d02b6ddc0a379f0ee4a8e685e0b81ed10b6c4f7fd91f5cd5c73bd" &&
             manifest.at("version") == 2)) && manifest.at("pack") == pack &&
            manifest.at("anchor") == nlohmann::json::array({lat,lon}));
    auto load = [&](const std::string& name, size_t size) {
        auto bytes = read(name,manifest.at("sha256").at(name).get<std::string>(),size);
        require(bytes.size() == size);
        return bytes;
    };
    habitat_ = load("habitat.rgba",Side*Side*4);
    std::array<std::shared_ptr<GpuTexture>,12> maps;
    std::array<std::shared_ptr<GpuTexture>,3> plant;
    for (int i = 0; i < 15; ++i) {
        DdsImage img;
        bool color = i%3 == 0 || i == 13;
        img.format = color ? DxgiFormat::R8G8B8A8_UNORM_SRGB : DxgiFormat::R8G8B8A8_UNORM;
        img.width = img.height = 512;
        size_t bytes = 0;
        for (unsigned n = 512; n; n /= 2) {
            img.mips.push_back({n,n,bytes,4*n*n,4*n});
            bytes += 4*n*n;
        }
        std::string name = std::to_string(i)+".rgba";
        img.data = load(name,bytes);
        if (renderer) (i < 12 ? maps[i] : plant[i-12]) = renderer->create_texture(img,name,0);
    }
    if (!renderer) return;
    DdsImage splat;
    splat.format = DxgiFormat::R8G8B8A8_UNORM;
    splat.width = splat.height = Side;
    splat.data = habitat_;
    splat.mips.push_back({Side, Side, 0, habitat_.size(), 4*Side});
    MaterialDef def, layers[4];
    def.terrain_tile_m = {3.1f, 3.8f, 6.7f, 3.3f};
    const Vec3 tint[] = {{.59f,1.06f,.51f},{.54f,.62f,.48f},{.83f,.90f,.88f},{.91f,.98f,1.f}};
    for (int i = 0; i < 4; ++i)
        for (int j = 0; j < 3; ++j) layers[i].base_color[j] = tint[i][j];
    terrain = renderer->create_terrain_material(def,{layers,layers+1,layers+2,layers+3});
    renderer->update_terrain_textures(*terrain,renderer->create_texture(splat,"habitat",0),maps);
    auto material = [&](Vec3 color, std::shared_ptr<GpuTexture> tex = nullptr, bool mask = true) {
        MaterialDef m;
        m.alpha = mask ? AlphaMode::Mask : AlphaMode::Opaque;
        m.alpha_cutoff = .31f;
        m.roughness = .87f;
        for (int i = 0; i < 3; ++i) m.base_color[i] = color[i];
        materials_.push_back(renderer->create_material(m,tex,tex == plant[1] ? plant[2] : nullptr,nullptr));
        return materials_.back().get();
    };
    auto leaf = plant[0];
    timber = plant[1];
    auto bark = material({.63f,.47f,.34f},plant[1],false);
    auto stem = material({.13f,.24f,.036f});
    auto add = [&](MeshData mesh, std::vector<const GpuMaterial*> slots) {
        models_.push_back({renderer->create_mesh(mesh,"Loweswater vegetation"),std::move(slots),{}});
    };
    add(tree(Oak),{bark,material({.63f,.85f,.56f},leaf)});
    add(tree(Birch),{material({1.46f,1.36f,1.26f},plant[1],false),material({1.1f,1.16f,.82f},leaf)});
    add(tree(Hazel),{bark,material({.88f,1.02f,.68f},leaf)});
    add(tree(Sapling),{bark,material({.71f,.98f,.83f},leaf)});
    for (unsigned i=0;i<Boulder;++i)
        models_[i].cut=renderer->create_mesh(tree(i,true),"Fallen crown and stem");
    add(groundcover(Boulder),{material({.88f,.92f,.89f},maps[6])});
    add(groundcover(Grass),{stem});
    add(groundcover(Gold),{material({.31f,.34f,.072f})});
    add(groundcover(Flowers),{stem,material({.74f,.31f,.95f}),material({1.f,.62f,.043f})});
    add(groundcover(Fern),{material({.09f,.21f,.029f})});
    add(groundcover(Reeds),{material({.28f,.32f,.065f})});

    Bytes elevation;
    if (grid) {
        elevation = read_file(world/"ground.i32",513*513*4);
        require(elevation.size() == 513*513*4 && to_hex(sha256(elevation)) == pack);
    }
    Geometry lake;
    lake.lod(0);
    // Clip the shoreline triangles to a continuous contour of the lake mask.
    // The underlying pack has no bathymetry. A small bias separates coplanar
    // surfaces. Follow curvature instead of putting the distant bank in mid-air.
    auto waterTriangle = [&](Vec3 a, Vec3 b, Vec3 c) {
        Vec3 src[3] = {a,b,c}, dst[4];
        int n = 0;
        for (int i = 0; i < 3; ++i) {
            Vec3 p = src[i], q = src[(i+1)%3];
            if (p.y >= 0) dst[n++] = p;
            if ((p.y >= 0) != (q.y >= 0)) dst[n++] = lerp(p,q,p.y/(p.y-q.y));
        }
        if (n < 3) return;
        auto first = std::uint32_t(lake.mesh.vertices.size());
        for (int i = 0; i < n; ++i) {
            auto p = dst[i];
            // Preserve the interpolated shoreline weight before replacing Y with lake height.
            float inland=std::clamp(p.y/164.f,0.f,1.f);
            p.y = -(p.x*p.x + p.z*p.z)/12742000.f;
            if (grid) {
                double fx = 256+p.x/8., fz = 256+p.z/8.;
                int x = std::min(511,int(fx)), z = std::min(511,int(fz));
                auto h = [&](int k) {
                    std::int32_t mm;
                    std::memcpy(&mm, elevation.data()+4*k,4);
                    return float(mm)*.001f;
                };
                int k = x+513*z;
                float u = float(fx-x), v = float(fz-z);
                p.y += (1-v)*((1-u)*h(k)+u*h(k+1))+v*((1-u)*h(k+513)+u*h(k+514))+.14f-174.448f;
            }
            lake.vertex(p,Up,inland,0);
        }
        lake.mesh.indices.insert(lake.mesh.indices.end(), {first,first+1,first+2});
        if (n == 4) lake.mesh.indices.insert(lake.mesh.indices.end(), {first,first+2,first+3});
    };
    int step = grid ? 4 : 1;
    for (int z = 0; z < Side-1; z+=step)
        for (int x = 0; x < Side-1; x+=step) {
            int i = (z*Side+x)*4+3;
            int dx = 4*step, dz = Side*dx;
            if (habitat_[i]+habitat_[i+dx]+habitat_[i+dz]+habitat_[i+dz+dx] < 91) continue;
            float u = float(4*x)-Span*.5f, v = float(4*z)-Span*.5f;
            Vec3 a{u,habitat_[i]-91.f,v}, b{u,habitat_[i+dz]-91.f,v+dx};
            Vec3 c{u+dx,habitat_[i+dz+dx]-91.f,v+dx}, d{u+dx,habitat_[i+dx]-91.f,v};
            waterTriangle(a,b,c);
            waterTriangle(a,c,d);
            require(lake.mesh.vertices.size() < (grid ? 530000u : 500000u));
        }
    if (grid && lake.mesh.indices.empty()) return;
    require(!lake.mesh.indices.empty());
    lake.slot(0);
    lake_ = renderer->create_mesh(lake.mesh,"Loweswater surface");
    const float color[4] = {.018f,.081f,.101f,.94f};
    water_ = renderer->create_water_material(color);
}


const std::uint8_t* WorldForgeNature::field(double x, double z) const {
    int i = std::clamp(int(std::round(x/4))+512,0,1024), j = std::clamp(int(std::round(z/4))+512,0,1024);
    return &habitat_[4*(i+Side*j)];
}

void WorldForgeNature::show_ground(Renderer& r, const forge::play::FieldState& field, const forge::play::FieldWorld& world, DVec3 centre) {
    namespace play = forge::play;
    constexpr int side = int(Renderer::kGroundMap);
    if (field.ground.empty() && field.planted.empty() && field.fires.empty() && field.logs.empty() && ground_.empty()) return;
    ground_.assign(std::size_t(4)*side*side,0);
    const auto mid = play::ground_at(centre.x,centre.z);
    auto texel = [&](const play::GroundAt& c) -> std::uint8_t* {
        if (std::abs(c.x-mid.x) >= side/2 || std::abs(c.z-mid.z) >= side/2) return nullptr;
        return &ground_[4*(std::size_t(c.x&(side-1))+side*std::size_t(c.z&(side-1)))];
    };
    for (const auto& [at,cell] : field.ground) if (auto* p = texel(at)) {
        p[0] = cell.soil, p[1] = cell.path, p[2] = cell.clear;
        if (cell.path || cell.soil) {
            const auto q=metres(play::ground_centre(at,0));
            p[3]=std::uint8_t(play::surface_at(world.habitat(q.x,q.z)));
        }
    }
    auto ring = [&](const forge::DVec3& foot, double radius, bool soil) {
        const auto c = play::ground_at(foot.x,foot.z);
        for (int z = -5; z <= 5; ++z) for (int x = -5; x <= 5; ++x) {
            const play::GroundAt q{c.x+x,c.z+z};
            auto* p = texel(q);
            if (!p) continue;
            const double far = play::flat_length(metres(play::ground_centre(q,0))-play::flattened(foot));
            const auto v = std::uint8_t(255*std::clamp((radius-far)/.28,0.,1.));
            if (soil) p[0] = std::max(p[0],v), p[1] = std::min<std::uint8_t>(p[1],255-p[0]);
            p[2] = std::max(p[2],v);
        }
    };
    for (const auto& tree : field.planted) ring(metres(tree.at),.56,true);
    for (const auto& [_,fire] : field.fires) ring(metres(fire.at),1.05,false);
    // Temporary suppression only. No weed or terrain change is written to
    // the camp and lifting a log exposes the original surface again.
    for (const auto& [_,piece]:field.logs) {
        if (piece.where!=play::Where::Ground) continue;
        const auto a=metres(piece.a), b=metres(piece.b);
        const auto& t=piece.timber;
        if (std::hypot(a.x-centre.x,a.z-centre.z)>60+t.length_mm*.001) continue;
        const int steps=std::max(1,(t.length_mm+199)/200);
        for (int i=0;i<=steps;++i) {
            const double u=double(i)/steps;
            const double diameter=t.shape==play::Shape::Sawn?t.a_mm:t.a_mm+(t.b_mm-t.a_mm)*u;
            ring(a+(b-a)*u,diameter*(t.shape==play::Shape::QuarterRound?.00025:.0005)+.51,false);
        }
    }
    r.set_ground_map(ground_.data());
}

void WorldForgeNature::scatter(NatureTile& tile, MeshData& ground, DVec3 offset, std::uint64_t key) const {
    for (auto& v : ground.vertices) {
        v.u = .5f+float(offset.x+v.px)/Span;
        v.v = .5f+float(offset.z+v.pz)/Span;
    }
    constexpr int n = forge::kChunkSamples;
    auto pt = [&](int i) {
        auto& v = ground.vertices[i];
        return Vec3{v.px,v.py,v.pz};
    };
    for (int j = 0; j < n-1; j += 2)
        for (int i = 0; i < n-1; i += 2) {
            Random rand{key ^ (0x923ad27b652a193bULL*std::uint64_t(1+i+j*n))};
            float s = i+.12f+1.76f*rand(), t = j+.12f+1.76f*rand();
            int k = int(s)+int(t)*n;
            s -= int(s); t -= int(t);
            // Interpolate exactly the diagonal used by TileMesh, including after a brush rebuild.
            Vec3 a = pt(k), b = pt(k+1), c = pt(k+n+1), d = pt(k+n);
            Vec3 p = a*(1-std::max(s,t))+c*std::min(s,t)+(s>t ? b*(s-t) : d*(t-s));
            Vec3 normal = normalize(cross(b-d,c-a));
            float x = float(offset.x+p.x), z = float(offset.z+p.z);
            if (std::max(std::abs(x),std::abs(z)) > Span*.5f || normal.y < .48f) continue;
            auto sample = &habitat_[4*(int(std::round((x+2048.f)/4))+Side*int(std::round((z+2048.f)/4)))];
            const float wood = sample[0]/255.f, rock = sample[1]/255.f, beach = sample[2]/255.f;
            if (sample[3] > 90) continue;
            float size = .69f+.58f*rand(), angle = rand.angle();
            bool bank = sample[3] > 28;
            if (!sim && !bank && rock < .47f && normal.y > .78f && x*x+z*z > 64 &&
                rand() < (.009f+.146f*wood*wood)*(1-beach)) {
                float species = rand();
                unsigned id = species < .46f ? Oak : species < .74f ? Birch : species < .88f ? Hazel : Sapling;
                float scale = size*(id == Hazel ? .46f : id == Sapling ? .31f : 1.f);
                tile.plants.push_back({p,Up,scale,angle,id});
            } else if ((!sim || x*x+z*z > 36) && rand() < .018f+.26f*rock+.1f*beach) {
                tile.plants.push_back({p,normal,(.23f+1.92f*rock+.55f*beach)*size,angle,Boulder});
            }
            if (rand() < rock*.94f || normal.y < .68f) continue;
            unsigned species = bank ? Reeds : rand() < wood*.56f ? Fern :
                rand() < .17f ? Flowers : rand() < .24f ? Gold : Grass;
            tile.understory.push_back({p,normal,size,angle,species});
        }
}

void WorldForgeNature::draw(const NatureTile& tile, Renderer& r, const Camera& cam, DVec3 offset) const {
    Vec3 origin(offset-cam.position);
    auto draw = [&](const NatureSite& s, float limit) {
        Vec3 p = origin+s.local;
        if (dot(p,p) > limit*limit) return;
        if (s.species==Boulder && !quarried.empty()) {
            const auto world=offset+DVec3(s.local);
            for (const auto& hole:quarried) if (length(hole-world)<.02) return;
        }
        if (s.key && sim && sim->state_of(s.key) != forge::play::TreeState::Standing) return;
        const auto& model = models_[s.species];
        const bool tree = s.species < Boulder;
        float dist = length(p);
        float scale = s.scale*((s.key || s.fallen) ? 1.f : std::min(1.f,(limit-dist)/(.19f*limit)));
        if (scale < .025f) return;
        DrawInstance di;
        di.mesh = s.fallen?model.cut.get():model.mesh.get();
        di.extra[3] = s.species == Boulder ? -1.f : tree ? -2.f : -3.f;
        if (sim && s.species!=Boulder && !s.fallen) {
            // Phase stays anchored across streaming rings. Only living plants move.
            float phase=float((offset.x+s.local.x)*.213+(offset.z+s.local.z)*.097);
            float t=windTime*(tree?1.55f:2.45f);
            float gust=.46f+.38f*std::sin(phase-t)+.16f*std::sin(phase*.46f-t*.35f);
            // A long travelling gust drives the crowns. Individual stems
            // flex back at slightly different rates while their roots stay put.
            float flex=std::sin(1.17f*t+phase+s.yaw*.48f)+.32f*std::sin(2.1f*t-.7f*phase);
            float sway=scale*windStrength*(tree?.35f*gust+.47f*flex:gust);
            di.extra[0]=sway*(tree?.50f:.084f);
            di.extra[1]=di.extra[0]*(.39f+.22f*std::sin(t+phase));
        }
        di.materials = &model.slots;
        di.center = p + s.up*(scale*model.mesh->bounds.center().y);
        di.radius = model.mesh->radius*scale+std::abs(di.extra[0])*1.3f;
        di.visible = cam.frustum.sphere_visible(di.center,di.radius);
        di.cast_shadow = dist < (tree ? 113.f : 23.f);
        if (!di.visible && !di.cast_shadow) return;
        di.lod = tree ? unsigned(dist > 39.f) + unsigned(dist > 105.f) : 0;
        Vec3 z{},x{};
        if (s.fallen) {
            // Transport the standing radial basis through the hinge rotation.
            // Reprojecting it can spin the crown as the bole nears horizontal.
            auto hinge=Quat{s.up.z,0,-s.up.x,1.f+s.up.y}.normalized();
            x=hinge.rotate(radial(s.yaw));
            z=cross(x,s.up);
        } else {
            z=normalize(cross(radial(s.yaw),s.up));
            x=cross(s.up,z);
        }
        for (int k = 0; k < 3; ++k) {
            di.rows[4*k] = x[k]*scale*s.girth;
            di.rows[4*k+1] = s.up[k]*scale;
            di.rows[4*k+2] = z[k]*scale*s.girth;
            di.rows[4*k+3] = p[k];
        }
        r.submit(di);
    };
    for (auto& s : tile.plants) draw(s,s.species == Boulder ? 130.f : 433.f);
    if (dot(origin,origin) < 225.f*225.f)
        for (auto& s : tile.understory) draw(s,49.f);
}

void WorldForgeNature::lake(Renderer& r, const Camera& cam) const {
    if (!lake_) return;
    const auto& p = cam.position;
    // 120.5 m orthometric + 53.868 m median EGM2008 undulation + 8 cm render bias.
    const float rows[12] = {1,0,0,float(-p.x), 0,1,0,float(174.448-p.y), 0,0,1,float(-p.z)};
    const float extra[4] = {float(p.x),float(p.z),0,-1};
    r.submit_water(lake_.get(),water_.get(),rows,extra);
}

}  // namespace bm
