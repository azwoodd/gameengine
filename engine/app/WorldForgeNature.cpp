#include "app/SeaState.hpp"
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

constexpr float FootFlare=1.4f;  // a standing trunk widens below ground
Vec3 firstFork(unsigned species,Random& rand) {
    return radial(rand.angle())*.32f + Up*(species==Birch || species==Sapling ? 4.7f : 2.9f);
}
MeshData tree(unsigned species,bool cut=false) {
    Geometry g;
    const bool slender = species == Birch || species == Sapling;
    const auto bark=stemScale(slender);
    const float height = bark.height;
    const float width = slender ? 2.4f : 3.6f;
    for (int lod = 0; lod < 3; ++lod) {
        g.lod(float(lod));
        Random rand{9937 + species*177ull};
        const Vec3 fork = firstFork(species,rand);
        const Vec3 tip = Up*(height-.6f) + radial(rand.angle())*.82f;
        float r = bark.radius;
        g.branch(cut?Vec3{}:-Up*.58f, fork, cut?r:r*FootFlare, r*.8f, lod ? 5 : 10,&bark);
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

Vec3 trunkFace(const forge::eco::TreeSite& site,float height,float azimuth) {
    // The physics trunk is cylindrical. Match a horizontal slice through the
    // tapered, leaning decagon used by the renderer for the visible contact.
    const unsigned species=unsigned(site.species)-1;
    Random rand{9937 + species*177ull};
    const auto bark=stemScale(species==Birch);
    const float scale=site.dims.height_mm*.001f/bark.height;
    const float xz=scale*std::clamp(site.dims.base_diameter_mm*.0005f/(scale*bark.radius),.48f,1.12f);
    const float yaw=float(site.key()%6283)*.001f;
    const Vec3 base=-Up*.58f, fork=firstFork(species,rand), dir=normalize(fork-base);
    const Vec3 u=normalize(cross(dir,Vec3{0,0,1})),v=cross(dir,u);
    const float index=(yaw-azimuth)*(5/kPi);
    auto edge=[&](float i) {
        auto n=(u*std::cos(i*kPi/5)+v*std::sin(i*kPi/5))*bark.radius;
        const auto a=base+n*FootFlare,b=fork+n*.8f;
        auto p=lerp(a,b,(height/scale-a.y)/(b.y-a.y));
        return radial(yaw)*(xz*p.x)+cross(radial(yaw),Up)*(xz*p.z)+Up*height;
    };
    return lerp(edge(std::floor(index)),edge(std::floor(index)+1),index-std::floor(index));
}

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
    if (grid && manifest.at("sha256").contains("coast.i16")) {
        auto bytes=load("coast.i16",513*513*2);
        coast_.resize(513*513);
        std::memcpy(coast_.data(),bytes.data(),bytes.size());
    }
    // Pick the finest common lattice that fits, even on a headless visit.
    // Count the exact output of the two clipped triangles per cell.
    lakeStep_=1;
    if (grid) {
        auto fits=[&](int step) {
            size_t count=0;
            const int dx=4*step,dz=Side*dx;
            constexpr int verts[]={0,3,4,3};
            for (int z=0;z<Side-1;z+=step) for (int x=0;x<Side-1;x+=step) {
                int i=(z*Side+x)*4+3;
                int shared=(habitat_[i]>=91)+(habitat_[i+dx+dz]>=91);
                count+=verts[shared+(habitat_[i+dx]>=91)]+verts[shared+(habitat_[i+dz]>=91)];
                if (count>=530000) return false;
            }
            return true;
        };
        while (lakeStep_<4 && !fits(lakeStep_)) lakeStep_*=2;
    }
    if (grid) {
        auto bytes=read_file(world/"ground.i32",513*513*4);
        require(bytes.size()==513*513*4 && to_hex(sha256(bytes))==pack);
        elevations_.resize(513*513);
        std::memcpy(elevations_.data(),bytes.data(),bytes.size());
        shelf.build(lat,lon,coast_,elevations_,[&](double x,double z){
            const auto b=basin(x,z);
            return b.surface-b.depth;
        });
    }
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
    {   // After a fire: the same bark charred near black, the crown's leaves scorched brown.
        const auto char_bark=material({.075f,.062f,.055f},plant[1],false);
        const auto scorched=material({.22f,.12f,.055f},leaf);
        for (unsigned i=0;i<Boulder;++i) charredSlots_.push_back({char_bark,scorched});
    }
    add(groundcover(Boulder),{material({.88f,.92f,.89f},maps[6])});
    add(groundcover(Grass),{stem});
    add(groundcover(Gold),{material({.31f,.34f,.072f})});
    add(groundcover(Flowers),{stem,material({.74f,.31f,.95f}),material({1.f,.62f,.043f})});
    add(groundcover(Fern),{material({.09f,.21f,.029f})});
    add(groundcover(Reeds),{material({.28f,.32f,.065f})});

    Geometry lake;
    lake.lod(0);
    if (shelf.available()) {
        // Shared marine posts. Expand beyond the mean contour so high tide
        // can flood the beach. The shader clips to bed and connected spill level.
        Geometry sea;
        sea.lod(0);
        std::vector<uint32_t> index(Side*Side,UINT32_MAX);
        auto post=[&](int k) {
            if (index[k]!=UINT32_MAX) return index[k];
            const float x=float((k%Side-512)*4),z=float((k/Side-512)*4);
            const auto c=shelf.sample(x,z,coastDistance(x,z));
            const auto id=sea.vertex({x,c.mean,z},Up,c.bed,c.sill);
            const auto grad=Vec3{float(coastDistance(x+4,z)-coastDistance(x-4,z)),0,
                                 float(coastDistance(x,z+4)-coastDistance(x,z-4))};
            if (length(grad)>.01f) {
                const auto dir=normalize(grad);
                sea.mesh.vertices[id].tx=dir.x;
                sea.mesh.vertices[id].tz=dir.z;
            }
            sea.mesh.vertices[id].tw=c.distance;
            return index[k]=id;
        };
        for (int j=0;j<512;++j) for (int i=0;i<512;++i) {
            const int k=j*513+i;
            if (std::min({coast_[k],coast_[k+1],coast_[k+513],coast_[k+514]})<-800) continue;
            for (int dz:{0,1}) for (int dx:{0,1}) {
                const int m=(2*j+dz)*Side+2*i+dx;
                const auto a=post(m),b=post(m+Side),c=post(m+Side+1),d=post(m+1);
                sea.mesh.indices.insert(sea.mesh.indices.end(),{a,b,c,a,c,d});
            }
        }
        if (!sea.mesh.indices.empty()) {
            sea.slot(0);
            sea_=renderer->create_mesh(sea.mesh,"Connected coastal shelf");
        }
    }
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
            const auto water=basin(p.x,p.z);
            const float inland=float(std::min(water.depth/3.5,1.));
            p.y=float(water.surface-174.448);
            lake.vertex(p,Up,inland,0);
        }
        lake.mesh.indices.insert(lake.mesh.indices.end(), {first,first+1,first+2});
        if (n == 4) lake.mesh.indices.insert(lake.mesh.indices.end(), {first,first+2,first+3});
    };
    const int step=lakeStep_;
    for (int z = 0; z < Side-1; z+=step)
        for (int x = 0; x < Side-1; x+=step) {
            int i = (z*Side+x)*4+3;
            int dx = 4*step, dz = Side*dx;
            if (habitat_[i]+habitat_[i+dx]+habitat_[i+dz]+habitat_[i+dz+dx] < 91) continue;
            float u = float(4*x)-Span*.5f, v = float(4*z)-Span*.5f;
            if (sea_ && coastDistance(u+dx*.5,v+dx*.5)>-12.) continue;
            Vec3 a{u,shoreSample(i),v}, b{u,shoreSample(i+dz),v+dx};
            Vec3 c{u+dx,shoreSample(i+dz+dx),v+dx}, d{u+dx,shoreSample(i+dx),v};
            waterTriangle(a,b,c);
            waterTriangle(a,c,d);
            require(lake.mesh.vertices.size() < (grid ? 530000u : 500000u));
        }
    const float color[4] = {.018f,.081f,.101f,.94f};
    water_ = renderer->create_water_material(color);
    if (grid && lake.mesh.indices.empty()) return;
    require(!lake.mesh.indices.empty());
    lake.slot(0);
    lake_ = renderer->create_mesh(lake.mesh,"Loweswater surface");
}


const std::uint8_t* WorldForgeNature::field(double x, double z) const {
    if (surveys && std::max(std::abs(x),std::abs(z))>2048)
        if (auto h=surveys->habitat(x,z)) return h;
    int i = std::clamp(int(std::round(x/4))+512,0,1024), j = std::clamp(int(std::round(z/4))+512,0,1024);
    return &habitat_[4*(i+Side*j)];
}

void WorldForgeNature::show_ground(Renderer& r, const forge::play::FieldState& field, const forge::play::FieldWorld& world, DVec3 centre,
                                   const std::unordered_map<int,float>& streamDistance) {
    namespace play = forge::play;
    constexpr int side = int(Renderer::kGroundMap);
    if (!tracks.size() && field.ground.empty() && field.planted.empty() && field.fires.empty() && field.logs.empty() && field.camps.empty() && ground_.empty() && streamDistance.empty()) return;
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
    tracks.paint(gardenTime,texel);
    // Grass patches span several metres. Mask individual blade roots using
    // the same half-metre lattice as the water, without saving weed edits.
    for (auto [key,d]:streamDistance) if (d<.38f) {
        int x=(key%8192-4096)*2,z=(key/8192-4096)*2;
        if (std::abs(x-mid.x)>side/2+1 || std::abs(z-mid.z)>side/2+1) continue;
        for (int i:{x-1,x}) for (int j:{z-1,z})
            if (auto* p=texel({i,j})) {
                p[2]=255;
                p[3]=uint8_t(207*std::clamp((.38f-d)*1.6f,0.f,1.f));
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
    // Show the actual worked footprint, including the spoil heap.
    for (const auto& [key,col]:field.earth) {
        const forge::DVec3 p{key.first*.25,0,key.second*.25};
        if (std::max(std::abs(p.x-centre.x),std::abs(p.z-centre.z))>side*.125+1.) continue;
        ring(p,.48,true);
    }
    for (const auto& tree : field.planted) ring(metres(tree.at),.56,true);
    // The log brush covers just 1.25 m each way. Cover the entire rotated
    // footprint, including an apron for leaves overhanging from outside.
    for (const auto& [_,site]:field.camps) {
        auto at=metres(site.plan.at);
        auto c=play::ground_at(at.x,at.z);
        if (std::abs(c.x-mid.x)>side/2+13 || std::abs(c.z-mid.z)>side/2+13) continue;
        const int apron=site.plan.kind==play::CampKind::Cabin?21:13;
        for (int z=-apron;z<=apron;++z) for (int x=-13;x<=13;++x) {
            play::GroundAt cell{c.x+x,c.z+z};
            auto* p=texel(cell);
            if (p && play::in_camp(site.plan,metres(play::ground_centre(cell,0)),.47)) p[2]=255;
        }
    }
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
        if(surveys && std::max(std::abs(offset.x),std::abs(offset.z))>1800) {
            const auto* h=field(offset.x+v.px,offset.z+v.pz);
            v.u=h[0]/255.f;v.v=h[1]/255.f;v.tw=1+h[2]/255.f;
            continue;
        }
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
            if ((!surveys && std::max(std::abs(x),std::abs(z)) > Span*.5f) || normal.y < .48f) continue;
            auto sample = field(x,z);
            const float wood = sample[0]/255.f, rock = sample[1]/255.f, beach = sample[2]/255.f;
            if (sample[3] > 90 || (shelf.available() && coastDistance(x,z)>-18.)) continue;
            float size = .69f+.58f*rand(), angle = rand.angle();
            if(polar) {
                // Ice sheets are almost bare. Concentrate outcrops on exposed breaks in slope.
                float exposed=std::clamp((.98f-normal.y)*9.f,0.f,1.f);
                if (rand()<.00045f+.046f*exposed)
                    tile.plants.push_back({p,normal,(.7f+1.16f*exposed)*size,angle,Boulder});
                continue;
            }
            // A cold climate can suppress the canopy without implying a field of rocks.
            const float exposure=subarctic?std::clamp(.12f+(1-normal.y)*5.5f,.12f,1.f):1.f;
            bool bank = sample[3] > 28;
            if (!sim && !bank && rock < .47f && normal.y > .78f && x*x+z*z > 64 &&
                rand() < (.009f+.146f*wood*wood)*(1-beach)) {
                float species = rand();
                unsigned id = species < .46f ? Oak : species < .74f ? Birch : species < .88f ? Hazel : Sapling;
                float scale = size*(id == Hazel ? .46f : id == Sapling ? .31f : 1.f);
                tile.plants.push_back({p,Up,scale,angle,id});
            } else if ((!sim || x*x+z*z > 36) && rand() < exposure*(.018f+.26f*rock+.1f*beach)) {
                float diameter=(.23f+1.92f*rock*exposure+.55f*beach)*size;
                if (sim && size>1.05f && normal.y>.82f) diameter=std::max(.64f*size,diameter);
                tile.plants.push_back({p,normal,diameter,angle,Boulder});
            }
            if (rand() < rock*(subarctic?.65f+.29f*exposure:.94f) || normal.y < .68f) continue;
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
        // With the field pack, the small stones come from actual E pickups.
        // Avoid a second set of decorative rocks that cannot be gathered.
        if (campRocks && s.species==Boulder && s.scale<=.52f) return;
        if (s.species==Boulder && s.scale>.52f && sim) {
            if (campRocks && length(p)<55.f) return;
            const auto world=offset+DVec3(s.local)+DVec3(s.up)*(.06*s.scale);
            if (quarried.contains(forge::play::rock_key(forge::play::spot({world.x,world.y,world.z})))) return;
        }
        if (s.key && sim && sim->state_of(s.key) != forge::play::TreeState::Standing) return;
        const auto& model = models_[s.species];
        const bool tree = s.species < Boulder;
        float dist = length(p);
        float scale = s.scale*((s.key || s.fallen) ? 1.f : std::min(1.f,(limit-dist)/(.19f*limit)));
        if (sim && !tree && s.species!=Boulder) {
            // Stagger emergence and senescence by patch, preserving the original habitat and textures.
            const double days=gardenTime/5184000.;
            const double site=(offset.x+s.local.x)*.041+(offset.z+s.local.z)*.032;
            const double period=s.species==Flowers?9.:s.species==Fern?19.:s.species==Reeds?24.:13.;
            const double cycle=days/period+.36*std::sin(site)+s.yaw*.15915;
            const double age=cycle-std::floor(cycle);
            const float growth=float(std::clamp(std::min(age*3.5,(1-age)*4.),0.,1.));
            const float floor=s.species==Flowers?.16f:.68f;
            scale*=floor+(1-floor)*growth*growth*(3-2*growth);
        }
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
        di.materials = tree && (s.burnt || (s.key && charred && charred->contains(s.key))) && s.species<charredSlots_.size() ?
            &charredSlots_[s.species] : &model.slots;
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
        for (auto& s : tile.understory) {
            draw(s,49.f);
            // A rain of seeds from a living canopy. Reuse known dry, rooted sites.
            // Only knee-high recruits are display data. Player-grown trees remain authoritative.
            if (!sim || s.species!=Fern || s.yaw>1.0f || gardenTime<5184000 ||
                dot(origin+s.local,origin+s.local)>32*32 || ground_.empty()) continue;
            const auto x=offset.x+s.local.x,z=offset.z+s.local.z;
            const auto* habitat=field(x,z);
            if (habitat[0]<108 || habitat[3]>22 || habitat[1]>80) continue;
            auto cell=forge::play::ground_at(x,z);
            const auto* cover=&ground_[4*((cell.x&511)+512*(cell.z&511))];
            if (cover[0] || cover[1] || cover[2]) continue;
            for (const auto& parent:tile.plants) {
                if (!parent.key || parent.species>=Boulder ||
                    sim->state_of(parent.key)!=forge::play::TreeState::Standing) continue;
                auto delta=s.local-parent.local;
                if (dot(delta,delta)>81 || dot(delta,delta)<3 || delta.x<-.6f) continue;
                const double age=gardenTime/5184000.-1.-s.yaw*5.;
                if (age>0) {
                    const double stage=std::fmod(age,18.);
                    const float growth=float(std::clamp(std::min(stage/6.,(18.-stage)/3.),0.,1.));
                    NatureSite recruit{s.local,Up,.082f*growth,s.yaw*6, Sapling};
                    draw(recruit,32.f);
                }
                break;
            }
        }
}

float WorldForgeNature::shoreSample(int index) const {
    // Vary the interpolation inside a crossed edge, never change which
    // surveyed samples are wet. Integer coordinates give identical seams.
    if (habitat_[index]>=91) return habitat_[index]-91.f;
    const float x=float((index/4)%Side), z=float((index/4)/Side);
    const float variation=.26f*std::sin(.78f*x+.64f*z)+.18f*std::sin(1.87f*z-1.31f*x);
    return (habitat_[index]-91.f)*(1.f-1.7f*variation);
}

double WorldForgeNature::coastDistance(double x,double z) const {
    if (coast_.empty() || std::max(std::abs(x),std::abs(z))>2048.) return -4096.;
    const double u=x/8+256,v=z/8+256;
    const int i=std::min(511,int(u)),j=std::min(511,int(v)),k=j*513+i;
    const double a=u-i,b=v-j;
    return .1*((1-b)*((1-a)*coast_[k]+a*coast_[k+1])+b*((1-a)*coast_[k+513]+a*coast_[k+514]));
}

WorldForgeNature::Basin WorldForgeNature::basin(double x,double z) const {
    if (std::abs(x)>2048 || std::abs(z)>2048) {
        if (!surveys || polar) return {};
        const double ax=std::floor(x/4)*4,az=std::floor(z/4)*4;
        const double u=(x-ax)/4,v=(z-az)/4;
        auto wet=[&](double a,double b){return double(field(a,b)[3])-91.;};
        double mask=wet(ax,az)*(1-std::max(u,v))+wet(ax+4,az+4)*std::min(u,v)+
                    (u>v?wet(ax+4,az)*(u-v):wet(ax,az+4)*(v-u));
        double level=surveys->elevation(x,z)+.14-(x*x+z*z)/12742000.;
        auto f=std::clamp(mask/164.,0.,1.);
        return {level,4*f*(.42+.58*f*(3-2*f))};
    }
    const bool grid=!elevations_.empty();
    const int step=lakeStep_;
    const double fx=(x+2048)/(4*step),fz=(z+2048)/(4*step);
    const int i=std::min(int(fx),1024/step-1),j=std::min(int(fz),1024/step-1);
    const double u=fx-i,v=fz-j;
    const int k=(i+j*Side)*step*4+3, dx=4*step,dz=dx*Side;
    // Same diagonal, stride and contour as waterTriangle, including at tile seams.
    const bool wet0=habitat_[k]>=91, wet1=habitat_[k+dx+dz]>=91, wet2=habitat_[k+(u>v?dx:dz)]>=91;
    const bool mixed=wet0!=wet1 || wet1!=wet2;
    auto sample=[&](int idx) {return mixed?shoreSample(idx):habitat_[idx]-91.f;};
    const double mask=sample(k)*(1-std::max(u,v))+sample(k+dx+dz)*std::min(u,v)
                      +(u>v?sample(k+dx)*(u-v):sample(k+dz)*(v-u));
    double level=174.448;
    if (grid) {
        const double a=x/8+256,b=z/8+256;
        const int col=std::min(int(a),511),row=std::min(int(b),511), n=col+row*513;
        const double f=a-col,g=b-row;
        auto& h=elevations_;
        level=.14+.001*((1-g)*((1-f)*h[n]+f*h[n+1])+g*((1-f)*h[n+513]+f*h[n+514]));
    }
    const double coverage=std::clamp(mask/164.,0.,1.);
    const double wet=coverage*(.42+.58*coverage*(3-2*coverage));
    // The mask measures coverage, not surveyed depth. Keep a walkable shelf.
    double depth=wet*(grid?4.0:3.0);
    if (wet>0 && !coast_.empty()) {
        // Estimated seabed, never surveyed bathymetry. Blend back to the
        // legacy coverage profile at the landing boundary and in lakes.
        const double d=coastDistance(x,z);
        if (d>-12.) {
            const double blend=std::clamp((d+12.)/16.,0.,1.)*
                std::clamp((2048.-std::max(std::abs(x),std::abs(z)))/128.,0.,1.);
            const double shelf=std::max(0.,d);
            const double ridge=std::sin(.19*x+.073*z+1.35*std::sin(.065*z));
            const double ledge=std::tanh(3.*(ridge+.44*std::sin(.33*z-.09*x)));
            const double sand=.19*std::sin(.68*x+.28*z)+.12*std::sin(.52*z-.84*x);
            const double relief=std::clamp(shelf/38.,0.,1.)*(1.05*ledge+sand+.62*std::sin(.082*z-.11*x));
            const double bed=.24+5.6*(1.-std::exp(-shelf/42.))+
                14.*(1.-std::exp(-std::max(0.,shelf-66.)/175.))+relief;
            depth+=blend*(std::min(1.,wet*2.)*bed-depth);
        }
    }
    return {level-(x*x+z*z)/12742000.,depth};
}

WorldForgeNature::Basin WorldForgeNature::coastalBasin(double x,double z,int64_t tick) const {
    const auto c=shelf.sample(x,z,coastDistance(x,z));
    if (!c.marine) return {};
    const double tide=shelf.tide(tick+tidePreview);
    const double stage=tide+oceanSwell(c.distance,CoastalShelf::phase(tick),float(x),float(z),float(tide-c.bed));
    return {c.mean+stage,stage>=c.sill?std::max(0.,stage-c.bed):0.};
}

void WorldForgeNature::lake(Renderer& r, const Camera& cam) {
    const auto& p = cam.position;
    // 120.5 m orthometric + 53.868 m median EGM2008 undulation + 8 cm render bias.
    const float rows[12] = {1,0,0,float(-p.x), 0,1,0,float(174.448-p.y), 0,0,1,float(-p.z)};
    const float extra[4] = {float(p.x),float(p.z),0,-1};
    if(lake_) r.submit_water(lake_.get(),water_.get(),rows,extra);
    if (sea_) {
        const float marine[12]={1,0,0,float(-p.x),0,1,0,float(shelf.tide(coastTick+tidePreview)-p.y),0,0,1,float(-p.z)};
        // One local 96 m patch. Collapse its outside ring onto the four metre
        // posts so the far surface meets exactly the same displaced vertices.
        int cx=int(std::floor(p.x/16+.5))*16,cz=int(std::floor(p.z/16+.5))*16;
        if (cx!=seaX_ || cz!=seaZ_) {
            nearSea_.reset();
            seaX_=cx; seaZ_=cz;
            if (std::max(std::abs(cx),std::abs(cz))<=1996 && coastDistance(cx,cz)>-36.) {
                Geometry patch;
                patch.lod(0);
                constexpr int n=192;
                for (int j=0;j<=n;++j) for (int i=0;i<=n;++i) {
                    int ix=(j==0 || j==n)?((i+4)/8)*8:i;
                    int iz=(i==0 || i==n)?((j+4)/8)*8:j;
                    float x=cx-48+ix*.5f,z=cz-48+iz*.5f;
                    auto c=shelf.sample(x,z,coastDistance(x,z));
                    if (!c.marine) {
                        c.mean=float(shelf.mean(x,z));
                        c.bed=c.sill=100;
                        c.distance=-90;
                    }
                    auto id=patch.vertex({x,c.mean,z},Up,c.bed,c.sill);
                    Vec3 grad{float(coastDistance(x+2,z)-coastDistance(x-2,z)),0,
                              float(coastDistance(x,z+2)-coastDistance(x,z-2))};
                    auto& v=patch.mesh.vertices[id];
                    if (length(grad)>.01f) {
                        auto dir=normalize(grad);
                        v.tx=dir.x; v.tz=dir.z;
                    }
                    v.tw=c.distance;
                    if (i && j) {
                        unsigned k=id-n-2;
                        patch.mesh.indices.insert(patch.mesh.indices.end(),{k,id-1,id,k,id,k+1});
                    }
                }
                patch.slot(0);
                nearSea_=r.create_mesh(patch.mesh,"Swimmer wave surface");
            }
        }
        float boundary[4]={float(p.x),float(p.z),CoastalShelf::phase(coastTick),nearSea_?-6.f:-5.f};
        r.submit_water(sea_.get(),water_.get(),marine,boundary);
        if (nearSea_) {
            boundary[3]=-7;
            r.submit_water(nearSea_.get(),water_.get(),marine,boundary);
        }
    }
    if (!surveys || polar) return;
    // Shoreline sectors are local to the camera, independent of the pin's lake mesh.
    int cx=int(std::floor(p.x/256)),cz=int(std::floor(p.z/256));
    std::erase_if(reaches,[&](auto& pair){
        return std::abs(pair.first.first-cx)>3 || std::abs(pair.first.second-cz)>3;
    });
    int budget=1;
    for(int ring=0;ring<=2;++ring) for(int i=cx-ring;i<=cx+ring;++i) for(int j=cz-ring;j<=cz+ring;++j) {
        if (std::max(std::abs(i-cx),std::abs(j-cz))!=ring || (i>=-8 && i<8 && j>=-8 && j<8)) continue;
        auto key=std::pair{i,j};
        if(!reaches.contains(key)) {
            if(!budget || !surveys->ready(256*i+128,256*j+128,132)) continue;
            --budget;
            Geometry reach;
            reach.lod(0);
            auto tri=[&](Vec3 a,Vec3 b,Vec3 c){
                Vec3 src[]={a,b,c};
                auto first=uint32_t(reach.mesh.vertices.size());
                auto put=[&](Vec3 q){
                    auto water=basin(q.x,q.z);
                    q.y=float(water.surface-174.448);
                    reach.vertex(q,Up,float(std::min(1.,water.depth/3.5)),0);
                };
                for(int k=0;k<3;++k){
                    auto m=src[k],n=src[(k+1)%3];
                    if(m.y>=0) put(m);
                    if((m.y>=0)!=(n.y>=0)) put(lerp(m,n,m.y/(m.y-n.y)));
                }
                for(uint32_t k=first+2;k<reach.mesh.vertices.size();++k)
                    reach.mesh.indices.insert(reach.mesh.indices.end(),{first,k-1,k});
            };
            auto point=[&](int x,int z){return Vec3{float(x),field(x,z)[3]-91.f,float(z)};};
            for(int x=i*256;x<(i+1)*256;x+=4) for(int z=j*256;z<(j+1)*256;z+=4) {
                auto a=point(x,z),b=point(x,z+4),c=point(x+4,z+4),d=point(x+4,z);
                if(std::max({a.y,b.y,c.y,d.y})<0) continue;
                tri(a,b,c);tri(a,c,d);
            }
            auto& mesh=reaches[key];
            if(!reach.mesh.indices.empty()) {
                reach.slot(0);
                mesh=r.create_mesh(reach.mesh,"Survey shore");
            }
        }
        if(auto& mesh=reaches.at(key)) r.submit_water(mesh.get(),water_.get(),rows,extra);
    }
}

}  // namespace bm
