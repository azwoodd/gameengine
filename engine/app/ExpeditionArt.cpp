#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
#include "anim/SkinnedMesh.hpp"
#include <algorithm>
#include <array>

namespace bm {
namespace {
enum Finish { Skin, Coat, Dark, Boot, Hair, Scarf, Canvas, Trim, Brass, Bark, Grain, Beam, Slate, Valid, Invalid, Sapwood, Cut, Flake, Rain, Leaf, Grass, Fruit, RockGray, Coal, Fire, Heart, BirchBark };
constexpr Vec3 up{0,1,0};
MeshData primitive(int kind) {
    MeshData m;
    auto vertex = [&](Vec3 p, Vec3 n, float u, float v) {
        Vec3 t = normalize(cross(std::abs(n.z)>.95f ? up : Vec3{0,0,1},n));
        m.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,u,v});
        m.bounds.add(p);
        m.radius = std::max(m.radius,length(p));
    };
    if (!kind) {
        for (Vec3 n : {Vec3{1,0,0},Vec3{-1,0,0},up,-up,Vec3{0,0,1},Vec3{0,0,-1}}) {
            Vec3 x = std::abs(n.x)>.5f ? Vec3{0,0,1} : Vec3{1,0,0}, y = cross(n,x);
            auto i = unsigned(m.vertices.size());
            vertex(n-x-y,n,0,0); vertex(n+x-y,n,0,1); vertex(n+x+y,n,.38f,1); vertex(n-x+y,n,.38f,0);
            m.indices.insert(m.indices.end(),{i,i+1,i+2,i,i+2,i+3});
        }
    } else {
        constexpr unsigned sides=16;
        const unsigned rings = kind==1 ? 12 : 3;
        for (unsigned i=0;i<=rings;++i) {
            float a = kPi*(float(i)/rings-.5f);
            float h = kind==1 ? std::sin(a) : i<2 ? -1.f : 1.f;
            float radius = kind==1 ? std::cos(a) : i==0 || i==3 ? 0.f : 1.f;
            for (unsigned j=0;j<=sides;++j) {
                float t = (kind==3?1.f:kind==4?.5f:2.f)*kPi*j/sides;
                Vec3 dir{std::cos(t),0,std::sin(t)}, p = dir*radius+up*h;
                Vec3 normal = kind==1 ? p : radius==0 ? up*h : dir;
                auto k = unsigned(m.vertices.size());
                vertex(p,normal,kind==2 && radius==0 ? .5f : float(j)/sides,kind==2 && radius==0 ? .5f : float(i)/rings);
                if (i && j) m.indices.insert(m.indices.end(),{k-sides-2,k-1,k,k-sides-2,k,k-sides-1});
            }
        }
    }
    m.material_slots = {0};
    m.lods.push_back({0,{{0,unsigned(m.indices.size())}}});
    return m;
}

// One piece of round, half or quarter timber, tapered, about its middle. Slot 0 bark, 1 split faces, 2 ends.
// Bark is measured from the stump of the tree it came from: `from` metres up the stem, `around` repeats in the
// girth and `tile` metres per repeat along it. Two pieces of one cut meet with the bark still in line.
MeshData boleMesh(forge::play::Shape shape,float ra,float rb,float len,float from,float around,float tile,float arc,float grain) {
    MeshData m;
    const bool half=shape==forge::play::Shape::HalfRound,quarter=shape==forge::play::Shape::QuarterRound;
    const float sweep=quarter?.25f:half?.5f:1.f;
    const int sides=std::max(6,int(24*sweep)),rings=std::clamp(int(len*2.4f),1,40);
    auto vertex=[&](Vec3 p,Vec3 n,float u,float v) {
        Vec3 t=normalize(cross(std::abs(n.y)>.95f?Vec3{0,0,1}:up,n));
        m.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,u,v});
        m.bounds.add(p);
        m.radius=std::max(m.radius,length(p));
        return unsigned(m.vertices.size()-1);
    };
    auto tri=[&](unsigned a,unsigned b,unsigned c) {   // wound to face along the vertex normals
        auto at=[&](unsigned i) {auto& v=m.vertices[i]; return Vec3{v.px,v.py,v.pz};};
        auto& v=m.vertices[a];
        if (dot(cross(at(b)-at(a),at(c)-at(a)),Vec3{v.nx,v.ny,v.nz})<0) std::swap(b,c);
        m.indices.insert(m.indices.end(),{a,b,c});
    };
    auto radius=[&](int i) {return ra+(rb-ra)*i/rings;};
    auto height=[&](int i) {return len*(float(i)/rings-.5f);};
    auto pith=[&](int i) {return Vec3{quarter?-radius(i)*.5f:0,height(i),half||quarter?-radius(i)*.5f:0};};
    auto dir=[&](int j) {const float t=sweep*2*kPi*j/sides; return Vec3{std::cos(t),0,std::sin(t)};};
    unsigned first=0;
    auto slot=[&](std::vector<IndexRange>& list) {list.push_back({first,unsigned(m.indices.size())-first}); first=unsigned(m.indices.size());};
    std::vector<IndexRange> parts;
    // The wood scan runs along U. Sample it in metres, with a different
    // strip of grain for each board. Bevel the four long edges by 1.4 mm.
    if (shape==forge::play::Shape::Sawn) {
        const float bevel=std::min(.0014f,rb*.2f), x=ra-bevel, z=rb-bevel;
        const Vec3 rim[]={{x,0,rb},{-x,0,rb},{-ra,0,z},{-ra,0,-z},
                          {-x,0,-rb},{x,0,-rb},{ra,0,-z},{ra,0,z}};
        for (int j=0;j<8;++j) {
            const auto a=rim[j],b=rim[(j+1)%8];
            const auto n=normalize(cross(b-a,up)*-1.f);
            const float v=grain+.17f*j;
            const auto k=vertex(a-up*(len*.5f),n,from/1.68f,v);
            vertex(b-up*(len*.5f),n,from/1.68f,v+length(b-a)/.68f);
            vertex(b+up*(len*.5f),n,(from+len)/1.68f,v+length(b-a)/.68f);
            vertex(a+up*(len*.5f),n,(from+len)/1.68f,v);
            tri(k,k+1,k+2),tri(k,k+2,k+3);
        }
        slot(parts);
        for (float sign:{-1.f,1.f}) {
            const Vec3 n=up*sign,centre=n*(len*.5f);
            const float v=.47f+.19f*std::sin(grain*28.f);
            const auto root=vertex(centre,n,.5f,v);
            for (int j=0;j<=8;++j) {
                const auto p=rim[j%8];
                const auto k=vertex(centre+p,n,.5f+p.x*2.2f,v+p.z*2.2f);
                if (j) tri(root,k-1,k);
            }
        }
        slot(parts);
        m.material_slots={1,2};
        m.lods.push_back({0,std::move(parts)});
        return m;
    }
    const float lean=(ra-rb)/len;
    auto inner=[&](int i) { return radius(i)-std::min(.007f,.08f*radius(i)); };
    auto barkU=[&](int j) {return around*(arc+sweep*j/sides);};
    for (int i=0;i<=rings;++i) for (int j=0;j<=sides;++j) {
        const auto k=vertex(pith(i)+dir(j)*radius(i),normalize(dir(j)+up*lean),barkU(j),-(from+height(i)+len*.5f)/tile);
        if (i && j) tri(k-sides-2,k-1,k),tri(k-sides-2,k,k-sides-1);
    }
    // A narrow shoulder of bark runs right round each fresh cross-section.
    for (int i:{0,rings}) for (int j=0;j<=sides;++j) {
        const Vec3 n=i?up:-up;
        const float v=-(from+(i?len:0.f))/tile;
        const auto k=vertex(pith(i)+dir(j)*radius(i),n,barkU(j),v);
        vertex(pith(i)+dir(j)*inner(i)-n*.0015f,n,barkU(j),v+.012f);
        if (j) tri(k-2,k-1,k+1),tri(k-2,k+1,k);
    }
    slot(parts);
    auto face=[&](Vec3 across,Vec3 n) {        // from the pith out, or right across it for a half
        for (int i=0;i<=rings;++i) {
            const float u=(from+height(i)+len*.5f)/1.68f;
            const auto k=vertex(pith(i)+across*(half?-radius(i):0.f),n,u,grain-(half?radius(i)/.68f:0.f));
            vertex(pith(i)+across*radius(i),n,u,grain+radius(i)/.68f);
            if (i) tri(k-2,k-1,k+1),tri(k-2,k+1,k);
        }
    };
    if (half || quarter) face({1,0,0},{0,0,-1});
    if (quarter) face({0,0,1},{-1,0,0});
    slot(parts);
    for (int i:{0,rings}) {
        const Vec3 n=i?up:-up;
        const auto centre=pith(i)-n*.0015f;
        const auto c=vertex(centre,n,.5f,.5f);
        const float scale=std::clamp(inner(i)*2.25f,.18f,.48f);
        for (int j=0;j<=sides;++j) {
            const auto k=vertex(centre+dir(j)*inner(i),n,.5f+scale*dir(j).x,.5f+scale*dir(j).z);
            if (j) tri(c,k-1,k);
        }
    }
    slot(parts);
    m.material_slots={0,1,2};
    m.lods.push_back({0,std::move(parts)});
    return m;
}

// Bind points of CharacterAnim's built-in rig, in metres. Its public model
// matrices are in semantic order, even when ozz reorders the animation tracks.
constexpr Vec3 bind[]={
    {0,.98f,0},{0,1.10f,0},{0,1.34f,0},{0,1.56f,0},{0,1.64f,0},
    {-.2f,1.51f,0},{-.2f,1.22f,0},{-.2f,.96f,0},
    {.2f,1.51f,0},{.2f,1.22f,0},{.2f,.96f,0},
    {-.1f,.92f,0},{-.1f,.48f,0},{-.1f,.06f,0},
    {.1f,.92f,0},{.1f,.48f,0},{.1f,.06f,0}
};

struct Section {
    float y, width, depth;
    int joint;
    float z=0, blend=0; // blend towards next joint
    float offset=0;
};

SkinnedMesh outfitter() {
    SkinnedMesh body;
    auto& mesh=body.base;
    std::array<std::vector<unsigned>,Brass+1> groups;
    // Connected cross sections, with soft rectangular profiles on the leatherwork.
    auto loft=[&](int material,float x,std::initializer_list<Section> sections,float exponent=1.f,float fold=0.f){
        constexpr int sides=24;
        auto profile=[&](const Section& row,int i) {
            float theta=(i%sides)*2*kPi/sides;
            auto curve=[&](float v){return std::copysign(std::pow(std::abs(v),exponent),v);};
            float wrinkle=fold*(.6f*std::sin(theta*6+row.y*16)+.4f*std::sin(theta*9-row.y*29));
            return Vec3{x+row.offset+curve(std::cos(theta))*(row.width+wrinkle),row.y,
                        row.z+curve(std::sin(theta))*(row.depth+wrinkle)};
        };
        for (auto it=sections.begin();it!=sections.end();++it) {
            const auto& row=*it;
            auto base=unsigned(mesh.vertices.size());
            for (int i=0;i<=sides;++i) {
                Vec3 p=profile(row,i);
                Vec3 across=normalize(profile(row,i+1)-profile(row,i-1));
                Vec3 along=profile(it+1!=sections.end()?it[1]:row,i)-profile(it!=sections.begin()?it[-1]:row,i);
                Vec3 n=normalize(cross(along,across));
                mesh.bounds.add(p);
                mesh.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,across.x,across.y,across.z,1.f,i/24.f,row.y});
                body.joints.push_back({std::uint16_t(row.joint),std::uint16_t(row.joint+1),0,0});
                body.weights.push_back({1-row.blend,row.blend,0,0});
                if (it==sections.begin() || i==sides) continue;
                auto a=base+i,b=a+1;
                constexpr int stride=sides+1;
                groups[material].insert(groups[material].end(),{a-stride,a,b,a-stride,b,b-stride});
            }
        }
    };
    // Storm coat, vented hem, gathered waist and high collar.
    loft(Coat,0,{{.852f,.18f,.114f,0},{.86f,.222f,.155f,0},{.885f,.222f,.153f,0},
        {.965f,.207f,.141f,0},{1.035f,.185f,.132f,0,0,.35f},{1.082f,.174f,.12f,1},
        {1.103f,.183f,.128f,1},{1.126f,.187f,.13f,1},{1.14f,.178f,.127f,1},
        {1.24f,.183f,.126f,1,0,.48f},{1.35f,.204f,.134f,2,-.006f},
        {1.432f,.215f,.14f,2,-.007f},{1.49f,.229f,.12f,2},{1.525f,.212f,.104f,2},
        {1.553f,.119f,.09f,2},{1.57f,.083f,.07f,3}},.86f,.006f);
    loft(Boot,0,{{1.032f,.193f,.137f,0,0,.35f},{1.04f,.195f,.139f,0,0,.4f},
                 {1.083f,.183f,.128f,1},{1.09f,.18f,.124f,1}},.83f);
    loft(Scarf,0,{{1.484f,.112f,.136f,2,-.01f},{1.52f,.142f,.15f,2,-.006f},
        {1.56f,.117f,.114f,3},{1.581f,.128f,.117f,3},{1.62f,.106f,.106f,3},
        {1.652f,.099f,.098f,3}},1.f,.005f);
    // Jaw, cheeks, brow and weatherproof hood. The back edge hangs over the scarf.
    loft(Skin,0,{{1.616f,.037f,.049f,4,-.045f},{1.635f,.063f,.082f,4,-.028f},
        {1.68f,.081f,.094f,4,-.017f},{1.71f,.087f,.096f,4,-.019f},
        {1.731f,.084f,.09f,4,-.018f},{1.746f,.088f,.096f,4,-.018f},
        {1.78f,.091f,.093f,4,-.017f},{1.818f,.067f,.072f,4},{1.84f,.01f,.02f,4}});
    loft(Hair,0,{{1.608f,.033f,.04f,4,-.065f},{1.622f,.061f,.063f,4,-.054f},
        {1.655f,.08f,.08f,4,-.033f},{1.68f,.085f,.088f,4,-.018f}},1,.002f);
    loft(Coat,0,{{1.543f,.125f,.09f,3,.056f},{1.568f,.15f,.115f,3,.06f,.26f},
        {1.60f,.126f,.103f,3,.047f,.55f},{1.64f,.109f,.095f,4,.044f},
        {1.714f,.109f,.112f,4,.023f},{1.77f,.112f,.132f,4,.002f},
        {1.815f,.098f,.111f,4},{1.846f,.069f,.084f,4,.004f},{1.858f,.035f,.05f,4},
        {1.862f,.001f,.001f,4}},.9f,.003f);
    for (int side:{-1,1}) {
        int arm=side<0?5:8, elbow=arm+1,hand=arm+2;
        float a=side*.209f;
        loft(Coat,a,{{.972f,.051f,.049f,elbow},{1.017f,.056f,.055f,elbow},
            {1.031f,.067f,.071f,elbow},{1.055f,.061f,.064f,elbow},{1.136f,.073f,.073f,elbow},
            {1.181f,.066f,.066f,arm,0,.84f},{1.21f,.074f,.075f,arm,0,.6f},
            {1.24f,.073f,.073f,arm,0,.31f},{1.263f,.069f,.071f,arm,0,.12f},
            {1.32f,.077f,.08f,arm},{1.416f,.084f,.086f,arm},{1.47f,.083f,.092f,arm},
            {1.51f,.078f,.087f,arm,0,0,-side*.011f},{1.54f,.052f,.06f,arm,0,0,-side*.022f},
            {1.55f,.015f,.018f,arm,0,0,-side*.04f}},1,.0035f);
        loft(Boot,a,{{.84f,.013f,.025f,hand,-.015f},{.856f,.034f,.049f,hand,-.01f},
            {.908f,.041f,.055f,hand},{.949f,.037f,.044f,elbow,0,.65f},
            {.989f,.058f,.058f,elbow},{1.017f,.061f,.063f,elbow},{1.023f,.057f,.054f,elbow}},.85f);
        loft(Trim,a,{{.99f,.059f,.061f,elbow},{1.f,.061f,.062f,elbow}});
        int hip=side<0?11:14,knee=hip+1,foot=hip+2;
        float x=side*.10f;
        loft(Dark,x,{{.235f,.058f,.061f,knee},{.286f,.067f,.064f,knee},
            {.303f,.076f,.08f,knee},{.321f,.069f,.069f,knee},{.369f,.071f,.078f,knee},
            {.416f,.066f,.066f,hip,0,.91f},{.446f,.075f,.073f,hip,-.005f,.76f},
            {.48f,.079f,.081f,hip,-.009f,.5f},{.51f,.078f,.078f,hip,-.009f,.27f},
            {.556f,.084f,.088f,hip,-.004f,.06f},{.64f,.088f,.097f,hip},{.763f,.097f,.115f,hip},
            {.864f,.105f,.12f,hip},{.948f,.091f,.1f,hip}},.92f,.005f);
        loft(Boot,x,{{.016f,.066f,.139f,foot,-.056f},{.04f,.068f,.139f,foot,-.056f},
            {.074f,.067f,.129f,foot,-.047f},{.086f,.064f,.092f,knee,-.017f,.78f},
            {.115f,.058f,.068f,knee,-.004f,.3f},{.137f,.064f,.072f,knee},
            {.15f,.059f,.068f,knee},{.24f,.072f,.078f,knee},{.267f,.078f,.083f,knee},
            {.279f,.082f,.085f,knee},{.293f,.081f,.084f,knee},{.298f,.067f,.065f,knee}},.8f);
        loft(Hair,x,{{.001f,.001f,.001f,foot},{.002f,.07f,.143f,foot,-.056f},
            {.025f,.071f,.144f,foot,-.056f},{.031f,.066f,.14f,foot,-.056f}},.72f);
        for (float y:{.139f,.239f}) {
            float w=y>.2f?.076f:.067f;
            loft(Canvas,x,{{y,w,w+.006f,knee},{y+.017f,w+.002f,w+.008f,knee}},.8f);
        }
        // Shoulder harness and side pockets.
        loft(Boot,side*.133f,{{1.087f,.016f,.104f,1},{1.19f,.021f,.12f,1,0,.33f},
            {1.36f,.023f,.14f,2},{1.47f,.023f,.13f,2},{1.532f,.023f,.088f,2},
            {1.552f,.018f,.047f,2},{1.554f,.004f,.004f,2}},.7f);
        loft(Boot,side*.162f,{{1.081f,.03f,.045f,2,.196f},{1.097f,.045f,.069f,2,.196f},
            {1.246f,.045f,.068f,2,.196f},{1.259f,.034f,.056f,2,.196f},
            {1.26f,.001f,.001f,2,.196f}},.48f);
    }
    loft(Canvas,0,{{1.029f,.01f,.01f,2,.198f},{1.043f,.131f,.08f,2,.198f},
        {1.078f,.16f,.10f,2,.2f},{1.256f,.16f,.104f,2,.194f},
        {1.357f,.15f,.089f,2,.187f},{1.387f,.128f,.073f,2,.193f},
        {1.39f,.01f,.01f,2,.2f}},.51f,.003f);
    loft(Boot,0,{{1.232f,.144f,.099f,2,.203f},{1.247f,.168f,.11f,2,.204f},
        {1.329f,.16f,.116f,2,.196f},{1.377f,.154f,.10f,2,.189f},
        {1.407f,.105f,.071f,2,.178f},{1.41f,.01f,.01f,2,.18f}},.46f);
    mesh.lods.push_back({0,{}});
    for (unsigned i=0;i<groups.size();++i) if (!groups[i].empty()) {
        mesh.material_slots.push_back(i);
        mesh.lods.front().submeshes.push_back({unsigned(mesh.indices.size()),unsigned(groups[i].size())});
        mesh.indices.insert(mesh.indices.end(),groups[i].begin(),groups[i].end());
    }
    mesh.radius=1.5f;
    return body;
}

Quat point(Vec3 dir) {
    return Quat::axis_angle(cross(up,dir),std::acos(std::clamp(dir.y,-1.f,1.f)));
}
}

struct Expedition::Traveller {
    SkinnedMesh skin=outfitter();
    std::shared_ptr<GpuMesh> mesh;
    std::vector<const GpuMaterial*> materials;
    std::vector<Mat4> pose;
    std::vector<MeshVertex> posed;
};

// The mesh of a piece, made once and kept while the piece stays as it is.
const GpuMesh* Expedition::bole(Renderer& r,uint32_t id,const forge::play::Timber& t) {
    auto& kept=boles[id];
    if (kept.second && kept.first==t) return kept.second.get();
    if (boles.size()>session->state().logs.size()+session->state().members.size()+32)
        std::erase_if(boles,[&](auto& b) {
            return b.first!=id && !session->state().logs.contains(b.first) && !session->state().members.contains(b.first);
        });
    const auto* site=sim.site(t.tree);
    const auto bark=stemScale(t.species==forge::eco::Species::Birch);
    const float scale=site?(site->dims.height_mm*.001f-.30f)/bark.height:1.f;
    const auto start=grainOrigins.contains(id)?grainOrigins.at(id):GrainOrigin{};
    const float grain=float((t.tree+(t.shape==forge::play::Shape::Sawn?id*71u:start.quadrant*29u))%101)*.01f;
    kept={t,r.create_mesh(boleMesh(t.shape,t.a_mm*.0005f,t.b_mm*.0005f,t.length_mm*.001f,
            start.fromMM*.001f,bark.repeats,bark.tile()*scale,start.quadrant*.25f,grain),"Timber")};
    return kept.second.get();
}

void Expedition::art(Renderer& r, const fs::path& dir) {
    loadField(r);
    traveller=std::make_shared<Traveller>();
    traveller->mesh=r.create_mesh(traveller->skin.base,"Traveller coat and gear",true);
    cube = r.create_mesh(primitive(0),"hewn wood");
    ball = r.create_mesh(primitive(1),"traveller");
    log = r.create_mesh(primitive(2),"cut stem");
    halfLog = r.create_mesh(primitive(3),"half round");
    quarterLog = r.create_mesh(primitive(4),"quarter round");
    std::shared_ptr<GpuTexture> joinery[3];
    if (fs::exists(dir/"joinery")) {
        const char* pins[] = {"b118942ae7dd66eec594f9617f02731b11724a903c6de90e540da507d0bb09de",
            "d4be8898711000b1301fed75c9631273f6c86aee1ce46ff53821e283ddea546f",
            "c49b57e7d164d84bb78b7873a6b307e5e4bcbdf3a34dc579b9d518991b8a19af"};
        for (int i=0;i<3;++i) {
            DdsImage img;
            img.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
            img.width=img.height=512;
            size_t size=0;
            for (unsigned n=512;n;n/=2) {
                img.mips.push_back({n,n,size,4*n*n,4*n});
                size+=4*n*n;
            }
            auto path=dir/"joinery"/(std::to_string(i)+".rgba");
            img.data=read_file(path,size);
            require(img.data.size()==size && to_hex(sha256(img.data))==pins[i],"joinery texture mismatch");
            joinery[i]=r.create_texture(img,"expedition timber",0);
        }
    }
    const Vec3 colors[] = {{.62f,.34f,.20f},{.067f,.105f,.084f},{.046f,.044f,.039f},{.085f,.034f,.015f},
        {.046f,.027f,.015f},{.385f,.081f,.025f},{.253f,.119f,.046f},{.46f,.31f,.145f},{.91f,.55f,.13f},
        {.63f,.47f,.34f},{1.f,.88f,.74f},{.45f,.31f,.19f},{.50f,.41f,.35f},{.22f,.85f,.58f},{.85f,.16f,.10f},
        {.98f,.82f,.6f},{.94f,.83f,.62f},{.88f,.94f,1.f},{.36f,.47f,.57f},
        {.062f,.18f,.019f},{.28f,.39f,.06f},{.67f,.016f,.009f},{.31f,.28f,.23f},{.035f,.022f,.014f},{4.f,.34f,.012f},{6.f,2.5f,.17f},
        {1.46f,1.36f,1.26f}};
    for (auto c : colors) {
        MaterialDef m;
        for (int i=0;i<3;++i) m.base_color[i]=c[i];
        int id=int(mats.size());
        m.roughness=id==Boot ? .53f : id==Brass ? .35f : .78f;
        if (id==Brass) m.metallic=.65f;
        if (id==Fire || id==Heart) m.emissive=2.f;
        auto tex=id==Bark || id==BirchBark ? nature.timber : id==Grain||id==Sapwood||id==Beam ? joinery[0] :
                 id==Slate ? joinery[1] : id==Cut ? joinery[2] : nullptr;
        mats.push_back(r.create_material(m,tex,nullptr,nullptr));
        // Renderer::submit retains the slot vector through the shadow and colour passes.
        // A preview paints bark, exposed grain and end grain the same colour.
        slots.emplace_back(id==Valid || id==Invalid ? 3 : 1,mats.back().get());
        traveller->materials.push_back(mats.back().get());
    }
    woodSlots={mats[Bark].get(),mats[Grain].get(),mats[Cut].get()};
    birchSlots={mats[BirchBark].get(),mats[Grain].get(),mats[Cut].get()};
}

void Expedition::draw(Renderer& r, const Camera& cam, Game& game, float alpha) {
    if (groundStale || std::hypot(feet.x-groundCentre.x,feet.z-groundCentre.z)>6) {
        groundCentre=feet;
        groundStale=false;
        nature.show_ground(r,session->state(),terrain,feet);
    }
    if (snowBody!=~0u && nature.terrain) {
        if (!snowMesh) {
            snowMesh=r.create_mesh(snowData,"Local snow",true);
            snowMaterials={nature.terrain.get()};
        }
        if (uploadSnow) r.update_mesh_vertices(*snowMesh,snowData.vertices.data(),snowData.vertices.size());
        uploadSnow=false;
        DrawInstance patch;
        patch.mesh=snowMesh.get();
        patch.materials=&snowMaterials;
        patch.center=Vec3(snowOrigin-cam.position);
        patch.radius=snowData.radius;
        patch.extra[3]=-1;
        const auto p=patch.center;
        const float rows[]={1,0,0,p.x,0,1,0,p.y,0,0,1,p.z};
        std::copy(rows,rows+12,patch.rows);
        r.submit(patch);
    }
    auto draw = [&](const std::shared_ptr<GpuMesh>& mesh, int color, Mat4 m, Vec3 size) {
        DrawInstance di;
        di.mesh=mesh.get();
        di.materials=&slots[color];
        di.center=m.transform_point({});
        di.radius=length(size);
        di.visible=cam.frustum.sphere_visible(di.center,di.radius);
        di.cast_shadow=color<Flake && length(di.center)<85;
        if (!di.visible && !di.cast_shadow) return;
        for (int j=0;j<3;++j) for (int k=0;k<4;++k)
            di.rows[4*j+k] = m.m[k][j]*(k==3 ? 1.f : size[k]);
        r.submit(di);
    };
    auto place = [&](const GpuMesh* mesh,auto& materials,const Mat4& m,float reach) {
        DrawInstance di;
        di.mesh=mesh;
        di.materials=&materials;
        di.center=m.transform_point({});
        di.radius=reach;
        di.visible=cam.frustum.sphere_visible(di.center,di.radius);
        di.cast_shadow=length(di.center)<85;
        if (!di.visible && !di.cast_shadow) return;
        for (int j=0;j<3;++j) for (int k=0;k<4;++k) di.rows[4*j+k]=m.m[k][j];
        r.submit(di);
    };
    auto cylinder = [&](Vec3 a, Vec3 b, float rad, int mat) {
        draw(log,mat,Mat4::trs((a+b)*.5f,point(normalize(b-a)),1),{rad,length(b-a)*.5f,rad});
    };
    if (streams) {
        const auto& p=cam.position;
        const float rows[12]={1,0,0,float(-p.x),0,1,0,float(-p.y),0,0,1,float(-p.z)};
        const float extra[4]={float(p.x),float(p.z),0,-1};
        r.submit_water(streams.get(),liquid.get(),rows,extra);
    }
    namespace item=forge::play::item;
    if (!plantings.empty()) {
        NatureTile planted;
        for (size_t i=0;i<plantings.size();++i) {
            const auto& site=plantings[i];
            const float age=float(session->state().planted[i].growth(session->tick()));
            const float scale=(.85f+(site.dims.height_mm*.001f-.85f)*age)/14.f;
            const float girth=std::clamp(site.dims.base_diameter_mm*.0005f/(scale*.17f),.48f,1.12f);
            planted.plants.push_back({Vec3(local(site.anchor.ecef)),{0,1,0},scale,
                float(site.key()%6283)*.001f,unsigned(site.species)-1,site.key(),girth});
        }
        nature.draw(planted,r,cam,{});
    }
    for (const auto& t:places) {
        if (t.kind!=forge::play::TargetKind::Place && t.kind!=forge::play::TargetKind::Pile) continue;
        Vec3 p=Vec3(DVec3{t.at.x,t.at.y,t.at.z}-cam.position);
        if (!cam.frustum.sphere_visible(p,1)) continue;
        const float yaw=float(t.id%6283)*.001f;
        auto around=[&](float a){return Quat::yaw(a+yaw);};
        if (t.item==item::Stone) {
            for (int j=0;j<t.count;++j) {
                auto rot=around(2.41f*j);
                draw(ball,RockGray,Mat4::trs(p+rot.rotate({.117f,.067f,0}),rot,1),{.145f,.101f,.085f});
            }
        } else if (t.item==item::Stick || t.item==item::Bark || !t.item) {
            for (int j=0;j<std::min(t.count,8);++j) {
                auto q=around(.55f*std::sin(j*2.45f));
                auto a=p+q.rotate({-.33f,.039f+j*.021f,(j%3-1)*.091f});
                if (t.item==item::Bark) draw(cube,Sapwood,Mat4::trs(a+q.rotate({.26f,0,0}),q,1),{.16f,.018f,.07f});
                else {
                    cylinder(a,a+q.rotate({.67f,0,0}),.028f,Bark);
                    cylinder(a+q.rotate({.34f,0,0}),a+q.rotate({.49f,.09f,-.08f}),.015f,Beam);
                }
            }
        } else if (t.item==item::Berries) {
            // Reuse the landing's bark and textured hazel sprays, with a low
            // branching habit. Fruit grows in small uneven clusters on the tips.
            NatureTile briar;
            for (int j=0;j<4;++j) {
                auto q=around(j*2.4f);
                auto stem=p+q.rotate({.09f,0,0});
                float scale=.054f+.012f*std::sin(yaw+j*1.8f);
                briar.plants.push_back({stem,normalize(q.rotate({.57f,1,0})),scale,yaw+j,2u,0,.96f,false});
                for (int k=0;k<3;++k) {
                    auto tip=stem+q.rotate({scale*(5.6f+.4f*k),scale*(5.5f+k),.085f*(k-1)});
                    for (int f=0;f<4;++f)
                        draw(ball,Fruit,Mat4::translation(tip+q.rotate({.016f*(f%2),-.017f*(f/2),.008f*f})),{.012f,.013f,.012f});
                }
            }
            nature.draw(briar,r,cam,cam.position);
        } else {
            // Herb and reed patches use the same meshes as the nearby ground cover.
            const bool reed=t.item==item::Fibre;
            NatureTile tuft;
            for (int j=0;j<4;++j) {
                auto q=around(2.4f*j);
                auto root=p+q.rotate({.14f,0,0});
                tuft.understory.push_back({root,up,reed?1.06f:.74f,yaw+j,reed?9u:8u});
                if (reed) cylinder(root,root+q.rotate({.04f,.43f+.055f*j,.01f}),.006f,Trim);
            }
            nature.draw(tuft,r,cam,cam.position);
            if (!reed) draw(ball,Scarf,Mat4::translation(p+up*.055f),{.075f,.098f,.077f});
        }
    }
    // Camera-relative quads, authored in metres. Age, drift and gravity are
    // evaluated analytically so pausing freezes every emitter at the same instant.
    const float seconds=(float(now%36000)+alpha)/60.f;
    enum Effect { Flame,Smoke,Spark,Steam,Chips,RockDust,Soil,Leaves,Splash,Breath,Mist,Pollen,Firefly,Powder };
    struct Preset { int count; float life,rad,upward,gravity,spread,wind,opacity; Vec3 rgb; bool glow; };
    static constexpr Preset effects[]={
        {38,.59f,.079f,1.08f,.43f,.275f,.22f,.67f,{1,.243f,.016f},true},
        {32,3.9f,.44f,.85f,0,.15f,.39f,.19f,{.31f,.32f,.34f},false},
        {16,1.6f,.016f,1.55f,.62f,.32f,.26f,.93f,{1,.52f,.09f},true},
        {14,1.8f,.31f,.8f,0,.21f,.33f,.25f,{.84f,.87f,.94f},false},
        {21,.56f,.032f,1.65f,9.81f,1.8f,.12f,1,{.63f,.35f,.14f},false},
        {23,1.f,.13f,.58f,.35f,.81f,.29f,.4f,{.52f,.45f,.36f},false},
        {18,.64f,.059f,1.48f,9.81f,1.4f,0,1,{.24f,.11f,.045f},false},
        {24,2.7f,.067f,.86f,2.2f,1.25f,.4f,.82f,{.37f,.47f,.083f},false},
        {12,.48f,.042f,1.33f,9.81f,1.2f,.1f,.79f,{.69f,.86f,1},false},
        {9,1.36f,.14f,.13f,0,.059f,.1f,.14f,{.84f,.89f,1},false},
        {24,11.f,4.8f,.045f,0,2.2f,.92f,.063f,{.73f,.81f,.84f},false},
        {32,7.f,.004f,.1f,.02f,1.3f,.4f,.58f,{1,.89f,.53f},false},
        {17,9.f,.005f,.22f,.04f,1.45f,.25f,.51f,{1,.86f,.43f},true},
        {14,.81f,.11f,.75f,2.6f,.7f,.4f,.45f,{.79f,.87f,.98f},false}
    };
    auto emit=[&](Effect type,Vec3 p,float power=1.f,float burst=-1.f,Vec3 velocity=Vec3{}) {
        auto& e=effects[type];
        if (length(p)>75 || power<.01f || burst>=e.life) return;
        for (int i=0;i<e.count;++i) {
            const float a=i*2.39996f+int(type)*.7f;
            const float n=.5f+.5f*std::sin(13.73f*i+8.7f);
            float age=burst>=0?burst:std::fmod(seconds+e.life*i/e.count,e.life);
            const float u=age/e.life;
            Vec3 dir{std::sin(a),0,std::cos(a)};
            const float wind=e.wind*(.73f+.24f*std::sin(seconds*1.7f+a));
            Vec3 pos=p+dir*(e.spread*(.3f+.7f*n)*(burst>=0?age:.6f+age))+
                (velocity+Vec3{wind,e.upward*(.65f+.65f*n)-.5f*e.gravity*age,.3f*wind})*age;
            if (type==Flame) {
                pos=lerp(pos,p+up*(pos.y-p.y),u*.66f);
                pos.x+=.036f*u*std::sin(17*seconds+2*a);
                pos.z+=.043f*u*std::cos(12*seconds+a);
            }
            if (type==Firefly || type==Pollen) pos.y+=.34f*std::sin(seconds*2+a);
            const float size=e.rad*(.74f+.52f*n)*(type==Smoke || type==Steam || type==Breath?.25f+1.4f*u:type==Flame?1.2f-u:1);
            float opacity=e.opacity*power*(1-u);
            if (burst<0) opacity*=std::min(1.f,u*9);
            if ((type==Firefly || type==Pollen) && length(pos)<1.6f) continue;
            if (type==Firefly) opacity*=.5f+.5f*std::sin(seconds*3+a);
            r.particle(pos,size,size*(type==Flame?2.78f:type==Mist?.24f:type==Chips?.41f:1.f),
                       e.rgb,opacity,e.glow,type==Chips?a+age*5:0);
        }
    };
    const auto weather=sky();
    const auto from=Vec3(feet-cam.position);
    if (weather.temperature<50 && !status.collapsed) {
        auto f=Quat::yaw(facing).rotate({0,0,-1});
        emit(Breath,from+up*1.56f+f*.27f,.77f,std::fmod(seconds,3.6f),f*.36f);
    }
    if (weather.sky==forge::play::Sky::Fog || (status.clock.hour>=5 && status.clock.hour<8))
        emit(Mist,from+up*.6f,.85f);
    else if (weather.rain_pct<5 && weather.temperature>80)
        emit(status.clock.hour>=19 || status.clock.hour<5?Firefly:Pollen,from+up*.72f);
    if (status.collapsed && downTicks<120) emit(RockDust,from+up*.18f,1,float(downTicks)/60);
    if (impactTick>=0 && now-impactTick<180) {
        Vec3 p(impactAt-cam.position);
        const float age=(float(now-impactTick)+alpha)/60;
        if (impactType==Pick) {emit(RockDust,p,1,age); emit(Spark,p,1,age);}
        else if (impactType==Knife) emit(Leaves,p,1,age);
        else if (impactType==Rake && snow.cover>0) emit(Powder,p,1,age);
        else if (impactType==Axe) {emit(Leaves,p,1,age);emit(RockDust,p,1,age);}
        else emit(Soil,p,1,age);
    }
    if (now-chipTick<33) {
        emit(Chips,Vec3(chipPoint-cam.position),1,(float(now-chipTick)+alpha)/60,Vec3(chipOut));
    }
    if (now-stepTick<60 && stepTick>0) {
        if (terrain.habitat(lastStep.x,lastStep.z).water>=forge::play::kWaterEdge)
            emit(Splash,Vec3(lastStep-cam.position),1,(float(now-stepTick)+alpha)/60);
        else if (snow.cover>.1f) emit(Powder,Vec3(lastStep-cam.position),snow.cover,(float(now-stepTick)+alpha)/60);
    }

    for (const auto& [id,f]:session->state().fires) {
        auto v=metres(f.at);
        auto p=Vec3(DVec3{v.x,v.y,v.z}-cam.position);
        if (length(p)>90) continue;
        for (int i=0;i<f.stones;++i) {
            auto q=Quat::yaw(2*kPi*i/f.stones);
            float k=.95f+.13f*std::sin(i*37.7f+2*i);
            draw(ball,RockGray,Mat4::trs(p+q.rotate({.4f,.067f,0}),q,k),{.119f,.099f,.164f});
        }
        draw(ball,f.embers?Fire:Coal,Mat4::translation(p+up*.04f),{.32f,.055f,.32f});
        for (int i=0;i<6 && f.fuel_mg;++i) {
            auto q=Quat::yaw(kPi*i/3);
            cylinder(p+q.rotate({.32f,.09f,0}),p+q.rotate({-.07f,.27f,.05f}),.043f,f.lit?Coal:Bark);
        }
        for (int i=0;i<3;++i) if (f.cooking[i].recipe) {
            auto q=Quat::yaw(kPi*i*2/3);
            auto a=p+q.rotate({.34f,.224f,0});
            draw(ball,f.cooking[i].recipe==20?Beam:Scarf,Mat4::translation(a),{.094f,.086f,.094f});
        }
        if (f.lit || f.embers) {
            const float fire=f.lit?.43f+.00055f*f.heat:.09f;
            if (f.lit) {
                emit(Flame,p+up*.135f,fire);
                emit(Spark,p+up*.19f,fire);
                r.particle(p+up*.25f,.49f,.58f,{1,.218f,.02f},.18f*fire,true);
            }
            emit(Smoke,p+up*.26f,f.lit?.97f:.5f);
            if (weather.rain_pct>10 || f.cooking[0].recipe) emit(Steam,p+up*.23f);
        }
    }
    // Deterministic, camera-centred wrapping volume. Motion remains in world
    // space, so stationary flakes do not turn with the player's mouse.
    if (weather.sky==forge::play::Sky::Rain) {
        bool flakes=snowing();
        const double t=(double(now)+alpha)/60.;
        auto wrap=[](double v,double period){return float(v-period*std::floor(v/period+.5));};
        const float drift=std::sin(seconds*.47f);
        auto seed=97319u;
        auto random=[&](){seed=1664525u*seed+1013904223u; return float(seed>>8)/16777216.f;};
        for (int i=0;i<weather.rain_pct*14;++i) {
            float a=random(),b=random(),c=random(),k=random();
            double speed=flakes?1.05+.92*k:10+3*k;
            Vec3 p{wrap(a*18-cam.position.x+t*speed*.18,18),
                   wrap(b*11-cam.position.y-t*speed,11),wrap(c*18-cam.position.z,18)};
            if (flakes) {
                p.x+=.25f*std::sin(float(t*1.9)+a*79);
                p.z+=.20f*std::cos(float(t*2.1)+b*27);
            }
            if (dot(p,p)<.55f || !cam.frustum.sphere_visible(p,.16f)) continue;
            auto world=cam.position+DVec3(p);
            bool inside=false;
            for (auto& house:huts) {
                auto delta=world-house.p;
                if (delta.y<3.2 && delta.x*delta.x+delta.z*delta.z<5.3) { inside=true; break; }
            }
            if (inside) continue;
            float size=.004f+.005f*k;
            if (flakes) p.x+=drift*.39f;
            r.particle(p,flakes?size*1.8f:.004f,flakes?size*1.82f:.116f,
                flakes?Vec3{.85f,.9f,.99f}:Vec3{.63f,.73f,.84f},flakes?.87f:.51f,false,-.18f);
            if (!flakes && i%14==0) {
                float u=std::fmod(seconds+c,.82f)/.82f;
                p.y=float(terrain.ground(world.x,world.z)-cam.position.y)+.018f;
                r.particle(p,.07f*u,.015f,{.66f,.74f,.82f},.34f*(1-u));
            }
        }
    }
    if (field && length(bench-cam.position)<60) {
        auto timber=[&](Vec3 p,Vec3 size,int mat) {
            draw(cube,mat,Mat4::translation(Vec3(bench-cam.position)+p),size);
        };
        for (float x:{-.84f,.84f}) {
            timber({x,.39f,0},{.045f,.75f,.05f},Bark);
            timber({x,.07f,0},{.068f,.064f,.33f},Grain);
        }
        for (float y:{.48f,.84f,1.04f}) timber({0,y,.015f},{.94f,.072f,.04f},Beam);
        for (int i=0;i<8;++i) timber({(i-3.5f)*.204f,.78f,.108f},{.04f,.018f,.113f},Boot);
    }
    namespace wood=forge::play;
    auto here=[&](forge::DVec3 p) {return Vec3(DVec3{p.x,p.y,p.z}-cam.position);};
    auto moving=session->moving();
    auto& rope=view.rope;
    Vec3 hitch{};
    bool hitched=false;
    auto cable=[&](Vec3 a,Vec3 b,float rad,int mat) {
        if (length(b-a)>.0001f) cylinder(a,b,rad,mat);
    };
    auto loop=[&](Vec3 mid,Vec3 side,Vec3 high,int mat=Trim,float thick=.012f) {
        Vec3 p=mid+side;
        for (int i=1;i<=16;++i) {
            float t=i*kPi/8;
            auto q=mid+side*std::cos(t)+high*std::sin(t);
            cable(p,q,thick,mat);
            p=q;
        }
    };
    const auto lashes=session->lashings();
    if (field && !session->state().issued.contains(item::Rope) && length(bench-cam.position)<35)
        for (int j=0;j<4;++j) loop(Vec3(bench-cam.position)+Vec3{.86f,.8f,.14f+j*.022f},{.112f,0,0},{0,.174f,0});
    auto timber=[&](const wood::Timber& t,Vec3 a,Vec3 b,uint32_t id,bool branches,int paint) {
        float len=length(b-a);
        if (len<.001f || length(a)>180) return;
        Vec3 dir=(b-a)/len;
        Quat q=Quat::yaw(std::atan2(dir.x,dir.z))*Quat::axis_angle({1,0,0},std::acos(std::clamp(dir.y,-1.f,1.f)));
        float ra=t.a_mm*.0005f,rb=t.b_mm*.0005f;
        const bool plank=t.shape==wood::Shape::Sawn,quarter=t.shape==wood::Shape::QuarterRound;
        const bool split=quarter || t.shape==wood::Shape::HalfRound;
        if (branches) {
            NatureTile fallen;
            const unsigned model=unsigned(t.species)-1;
            const auto& dims=sim.site(t.tree)->dims;
            float scale=(dims.height_mm*.001f-.30f)/(model==1?14.f:11.f);
            float girth=std::clamp(ra/(scale*(model==1?.17f:.32f)),.48f,1.12f);
            fallen.plants.push_back({a,dir,scale,float(t.tree%6283)*.001f,model,0,girth,true});
            nature.draw(fallen,r,cam,cam.position);
            cylinder(a-dir*.018f,a+dir*.012f,ra*.98f,Cut);
        } else {
            const auto* piece=bole(r,id,t);
            auto m=Mat4::trs((a+b)*.5f,q,1);
            auto& materials=t.species==forge::eco::Species::Birch?birchSlots:woodSlots;
            place(piece,paint<0?materials:slots[paint],m,len*.5f+ra);
        }
        // Sheets along the timber, turned about its axis, for splits and boards. `from` and `to` are across
        // the sheet, in radii.
        auto sheet=[&](float turn,float off,float half,float thick,int mat) {
            auto tilt=q*Quat::axis_angle({0,1,0},turn);
            draw(cube,mat,Mat4::trs((a+b)*.5f+tilt.rotate({off,0,0}),tilt,1),{thick,len*.5f+.02f,half});
        };
        if (id && paint<0 && !branches) for (auto& m:session->state().marks) if (m.log==id) {
            const float done=m.done*.001f;
            if (m.cut==wood::Do::Saw) {  // the slot so far, from the top down
                const float u=float(m.at)/t.length_mm,radius=plank?ra:ra+(rb-ra)*u,high=plank?rb:split?radius*.5f:radius;
                const auto mid=a+(b-a)*u;
                if (!plank && !split) {   // as far round as the blade has gone down
                    const float open=std::acos(std::clamp(1.f-2.f*done,-1.f,1.f));
                    auto rim=[&](float w) {return mid+q.rotate(Vec3{std::sin(w),0,-std::cos(w)}*(radius+.001f));};
                    for (int i=0;i<16;++i) cable(rim(open*(i/8.f-1)),rim(open*((i+1)/8.f-1)),.0075f,Dark);
                } else {
                    const float depth=2*high*done;
                    draw(cube,Dark,Mat4::trs(mid+Vec3{0,high-depth*.5f+.002f,0},q,1),
                        {radius*(quarter?.5f:1)+.002f,.005f,depth*.5f+.001f});
                }
            } else if (m.cut==wood::Do::Halve) {  // a crack opening from the butt
                auto tilt=q*Quat::axis_angle({0,1,0},-m.at*kPi/180);
                draw(cube,Dark,Mat4::trs(a+(b-a)*(done*.5f),tilt,1),{.004f,len*done*.5f,(split?ra*.5f:ra)+.003f});
            }
        }
        if (id && id==cutId && !branches && !build && !rope.tied && !book &&
            (selection.held==Axe || selection.held==item::StoneAxe || selection.held==Saw)) {
            const float wide=(quarter?.5f:1)*ra, high=plank?rb:split?ra*.5f:ra;
            if (cutMode==CutMode::Across && cutMm) {  // a ring round the timber, open so that a begun cut shows
                const float u=float(cutMm)/t.length_mm,radius=plank?ra:ra+(rb-ra)*u;
                const auto mid=a+(b-a)*u;
                if (!plank && !split) {
                    Vec3 p=mid+q.rotate({radius+.008f,0,0});
                    for (int i=1;i<=24;++i) {
                        const auto next=mid+q.rotate(Vec3{std::cos(i*kPi/12),0,std::sin(i*kPi/12)}*(radius+.008f));
                        cable(p,next,.007f,Brass);
                        p=next;
                    }
                } else {
                    const float x=radius*(quarter?.5f:1)+.008f,z=(plank?rb:radius*.5f)+.008f;
                    auto p=mid+q.rotate({-x,0,z});
                    for (auto corner:{Vec3{x,0,z},Vec3{x,0,-z},Vec3{-x,0,-z},Vec3{-x,0,z}}) {
                        const auto next=mid+q.rotate(corner);
                        cable(p,next,.007f,Brass);
                        p=next;
                    }
                }
            } else if (cutMode==CutMode::Halves) sheet(split?0:-splitTurn*kPi/180,0,high+.014f,.005f,Brass);  // upper half to the side it leans from
            else if (cutMode==CutMode::Billets) { sheet(0,0,high+.012f,.005f,Brass); sheet(kPi*.5f,0,wide+.012f,.005f,Brass); }
            else if (cutMode==CutMode::Boards) for (int k=-2;k<=2;++k) sheet(kPi*.5f,k*high*.36f,wide+.012f,.003f,Brass);
            else if (cutMode==CutMode::Beam) for (float s:{-1.f,1.f}) { sheet(0,s*.05f,.05f,.004f,Brass); sheet(kPi*.5f,s*.05f,.05f,.004f,Brass); }
        }
        // Rope round the piece at `u`. Returns the top of it, where a knot goes.
        auto wrap=[&](float u,int mat,float thick,size_t stack=1) {
            const float radius=ra+(rb-ra)*u;
            const auto mid=a+(b-a)*u;
            const float high=plank?rb*(2*stack-1):radius*(split?.5f:1);
            if (!plank && !split) {
                for (float shift:{-1.f,1.f}) loop(mid+dir*(shift*thick),q.rotate({radius+thick*1.5f,0,0}),q.rotate({0,0,radius+thick*1.5f}),mat,thick);
            } else {
                const float x=(plank?ra:radius*(quarter?.5f:1))+thick*.6f,z=(plank?rb:radius*.5f)+thick*.6f,top=high+thick*.6f;
                auto p=mid+q.rotate({-x,0,z});
                for (auto corner:{Vec3{x,0,z},Vec3{x,0,-top},Vec3{-x,0,-top},Vec3{-x,0,z}}) {
                    const auto next=mid+q.rotate(corner);
                    cable(p,next,thick*1.15f,mat);
                    p=next;
                }
            }
            return mid+q.rotate({0,0,-high-.016f});
        };
        const float inset=std::min(.2f,.22f/len);
        if (id && paint<0 && !branches) {
            if (id==knotId) wrap(std::clamp(float(knotMm)/t.length_mm,inset*.3f,1-inset*.3f),Valid,.009f);
            if (id==joinId) wrap(std::clamp(float(joinMm)/t.length_mm,inset*.3f,1-inset*.3f),Valid,.009f);
            for (const auto& l:lashes) if (l.piece_a==id || l.piece_b==id)
                wrap(std::clamp(dot(here(l.piece_a==id?l.a:l.b)-a,dir)/len,inset*.3f,1-inset*.3f),Trim,.011f);
        }
        if (rope.tied && rope.log==id && !rope.path.empty()) {
            const float at=std::clamp(float(rope.at),inset,1-inset);
            hitch=wrap(at,Trim,.012f,rope.stack);
            hitched=true;
            if (rope.stack>1) wrap(1-at,Trim,.012f,rope.stack);
            draw(ball,Trim,Mat4::trs(hitch,q,1),{.029f,.046f,.029f});
        }
    };
    for (auto& [id,l]:session->state().logs) {
        if (l.where==wood::Where::Pack) continue;
        Vec3 a=here(metres(l.a)),b=here(metres(l.b));
        if (l.where==wood::Where::Shoulder) {
            // A short piece lies across both arms, a long one on the shoulder.
            auto rot=Quat::yaw(facing);
            const bool across=l.timber.length_mm<1300 && l.timber.shape!=wood::Shape::Sawn;
            auto mid=Vec3(feet-cam.position)+rot.rotate(across?Vec3{0,1.06f,-.30f-l.timber.a_mm*.0005f}:Vec3{.4f,1.47f,0});
            auto arm=rot.rotate(across?Vec3{l.timber.length_mm*.0005f,0,0}:Vec3{0,0,l.timber.length_mm*.0005f});
            a=mid-arm; b=mid+arm;
        }
        for (auto& [i,body]:moving) if (i==id) a=here(body.a),b=here(body.b);
        timber(l.timber,a,b,id,l.branches_cm3>0,-1);
    }
    for (const auto& l:lashes) {  // the turns between two pieces, hanging when there is slack
        const Vec3 from=here(l.a),to=here(l.b);
        const float sag=std::min(.3f,float(std::sqrt(l.slack_m*l.length*.3)));
        for (float y:{-.035f,.035f}) {
            Vec3 p=from+up*y;
            for (int j=1;j<=6;++j) {
                const float u=j/6.f;
                const auto v=from+(to-from)*u+up*(y-4*u*(1-u)*sag);
                cable(p,v,.010f,Trim);
                p=v;
            }
        }
    }
    if (joinId && hitched) if (auto it=session->state().logs.find(joinId);it!=session->state().logs.end()) {
        const auto& l=it->second;
        cable(hitch,here(metres(l.a)+(metres(l.b)-metres(l.a))*(double(joinMm)/l.timber.length_mm)),.005f,Valid);
    }
    for (auto& [id,m]:session->state().members) timber(m.timber,here(metres(m.a)),here(metres(m.b)),id,false,-1);
    if (stackGhost.id && stackGhost.id==view.shoulder && !build && !book && !selection.open)
        timber(stackGhost.timber,here(metres(stackGhost.a)),here(metres(stackGhost.b)),stackGhost.id,false,Valid);
    if (build && !book && !selection.open) {
        auto it=session->state().logs.find(uint32_t(placement.target));
        if (it!=session->state().logs.end())
            timber(it->second.timber,here(metres(ghostWood.a)),here(metres(ghostWood.b)),it->first,false,blocked.empty()?Valid:Invalid);
    }
    auto& rig=game.camera_rig();
    bool atHand=firstPerson && rig.mode()==CameraMode::Follow && (selection.held==item::Rope || rope.tied);
    auto arm=Quat::yaw(rig.yaw())*Quat::axis_angle({1,0,0},rig.pitch());
    auto grip=arm.rotate(Vec3{.315f,-.221f,-.565f}*.43f);
    if (atHand && !rope.tied) for (int j=0;j<4;++j)
        loop(grip+arm.rotate({0,-.043f,(j-1.5f)*.008f}),arm.rotate({.047f,0,0}),arm.rotate({0,.043f,0}));
    for (size_t i=1;i<rope.path.size();++i) {
        Vec3 a=i==1 && atHand?grip:here(rope.path[i-1]),b=here(rope.path[i]),p=a;
        if (i+1==rope.path.size() && hitched) b=hitch;
        float sag=std::min(.88f,float(std::sqrt(rope.slack_m*length(b-a)*.34/(rope.path.size()-1))));
        for (int j=1;j<=10;++j) {
            float u=j*.1f;
            auto v=a+(b-a)*u-up*(4*u*(1-u)*sag);
            if (sag>.01f) v.y=std::max(v.y,float(terrain.ground(v.x+cam.position.x,v.z+cam.position.z)-cam.position.y)+.02f);
            cable(p,v,i==1 && atHand?.005f+u*.006f:.011f,Trim);
            p=v;
        }
    }
    for (const auto& [id,tree] : sim.records()) {
        using S=forge::play::TreeState;
        if (tree.state==S::Standing || stumpGone(id)) continue;
        Vec3 p(local(tree.fall.pivot)-cam.position);
        if (dot(p,p)>180*180) continue;
        const float radius = tree.dims.base_diameter_mm*.0005f;
        cylinder(p-up*.55f,p,radius,Bark);
        cylinder(p,p+up*.015f,radius*.98f,Cut);
        if (tree.state==S::Cleared || session->state().trees.contains(id)) continue;
        const float len = tree.dims.height_mm*.001f-.30f;
        Vec3 dir=up,a=p;
        if (tree.state==S::Downed) {
            auto axis=frame.dir_to_local(tree.rest.axis);
            dir={float(axis.x),float(axis.y),float(axis.z)};
            a=Vec3(local(tree.rest.base)-cam.position);
        } else if (auto it=landing.find(id); it!=landing.end()) {
            const auto& path=it->second;
            const auto& fall=path.fall;
            float t=std::clamp((float(now-path.start)+alpha)/duration,0.f,1.f);
            bool lodged=fall.end==forge::play::FallEnd::Lodged;
            float u=std::min(t/.88f,1.f);
            double sample=u*fall.rest.seconds;
            auto hi=std::lower_bound(fall.track.begin(),fall.track.end(),sample,
                [](auto& pose,double time){ return pose.seconds<time; });
            auto axis=hi==fall.track.end()?fall.rest.axis:hi->axis;
            if (hi!=fall.track.end() && hi!=fall.track.begin()) {
                auto lo=std::prev(hi);
                axis=forge::play::lerp3(lo->axis,axis,(sample-lo->seconds)/std::max(.000001,hi->seconds-lo->seconds));
            }
            if (!lodged) {
                // Ease into the last rocky or timber contact before the rebound.
                const auto end=frame.dir_to_local(path.finalPose.axis);
                const float blend=std::clamp((u-.56f)/.44f,0.f,1.f);
                axis=forge::play::lerp3(axis,end,blend*blend*(3-2*blend));
                // Off the stump: the butt slides out ahead of it, then drops.
                const auto off=Vec3(local(path.finalPose.base)-cam.position-DVec3(p));
                const float ahead=blend*(2-blend);
                a=p+Vec3{off.x*ahead,off.y*blend*blend*blend,off.z*ahead};
            }
            float bounce=std::max(0.f,(t-.88f)/.12f);
            dir=normalize(Vec3{float(axis.x),float(axis.y),float(axis.z)}+
                up*(.043f*std::abs(std::sin(bounce*2*kPi))*(1-bounce)));
        }
        NatureTile fallen;
        const unsigned model=unsigned(tree.species)-1;
        float s=len/(model==1?14.f:11.f);
        float girth=std::clamp(radius/(s*(model==1?.17f:.32f)),.48f,1.12f);
        fallen.plants.push_back({a,dir,s,float(id%6283)*.001f,model,0,girth,true});
        nature.draw(fallen,r,cam,cam.position);
        cylinder(a-dir*.018f,a+dir*.012f,radius*.98f,Cut);
    }
    auto house = [&](const Hut& h) {
        Quat rot=Quat::yaw(h.turn*kPi/4);
        Vec3 origin(h.p-cam.position);
        if (length(origin)>325) return;
        auto plank = [&](Vec3 center,Vec3 size,int color,Quat q=Quat{}) {
            draw(cube,color,Mat4::trs(origin+rot.rotate(center),rot*q,1),size);
        };
        for (float s : {-1.f,1.f}) {
            for (float z : {-1.5f,1.5f}) {
                plank({s*1.5f,.8f,z},{.105f,1.58f,.105f},Bark);
                plank({s*1.5f,2.27f,z},{.13f,.09f,.13f},Beam);
            }
            plank({s*.56f,1,1.5f},{.072f,1,.115f},Beam);
            plank({0,.02f,s*1.54f},{1.64f,.095f,.09f},Beam);
            plank({s*1.5f,2.17f,0},{.105f,.10f,1.83f},Bark);
            for (float z : {-1.72f,1.72f})
                plank({s*.89f,2.73f,z},{1.085f,.085f,.1f},Beam,Quat::axis_angle({0,0,1},-s*.55f));
        }
        plank({0,2.12f,1.5f},{.63f,.105f,.104f},Beam);
        for (float s : {-1.f,1.f}) {
            plank({s*.92f,1.47f,1.594f},{.49f,.057f,.06f},Beam,Quat::axis_angle({0,0,1},s*.86f));
            plank({s*1.05f,.25f,1.572f},{.47f,.054f,.04f},Beam);
            plank({s*1.05f,1.91f,1.572f},{.47f,.054f,.04f},Beam);
            plank({0,2.22f,s*1.57f},{1.52f,.078f,.094f},Beam);
            plank({0,2.7f,s*1.57f},{.063f,.49f,.095f},Beam);
        }
        for (int i=0;i<12;++i) {
            plank({0,-.08f,(i-5.5f)*.27f},{1.58f,.08f,.134f},Grain);
            float y = .095f+i*.18f;
            int tint=(i*13%11)<5?Sapwood:Grain;
            plank({0,y,-1.5f},{1.5f,.088f,.067f},tint);
            for (float s : {-1.f,1.f}) {
                plank({s*1.04f,y,1.5f},{.46f,.088f,.07f},tint);
                if (i<6 || i>9) plank({s*1.5f,y,0},{.063f,.088f,1.49f},tint);
                else for (float z : {-.99f,.99f}) plank({s*1.5f,y,z},{.063f,.089f,.51f},Grain);
            }
        }
        for (float s : {-1.f,1.f}) {
            plank({s*1.5f,1.06f,0},{.132f,.055f,.61f},Beam);
            for (int k=0;k<6;++k) plank({0,2.24f+.16f*k,s*1.50f},{1.5f-.243f*k,.081f,.065f},Grain);
            for (int j=0;j<15;++j)
                plank({s*.9f,2.76f,(j-7)*.244f},{1.10f,.067f,.121f},j%4 ? Slate:Beam,
                      Quat::axis_angle({0,0,1},-s*.55f));
        }
        plank({0,3.35f,0},{.12f,.075f,1.87f},Bark);
    };
    for (auto& h : huts) house(h);

    if (!game.spawned()) return;
    if (field) { drawField(r,cam,game,alpha); return; }
    if (firstPerson) return;
    auto& actor = game.character();
    Vec3 origin(lerp(actor.previous_position(),actor.position(),double(alpha))-cam.position);
    float yaw=actor.previous_yaw()+wrap_angle(actor.yaw()-actor.previous_yaw())*alpha;
    Mat4 world = Mat4::trs(origin,Quat::yaw(yaw),1);
    const auto& anim=game.animator();
    const auto& joints=anim.model_matrices();
    const auto& parts=anim.parts();
    if (parts.size()!=18) return;
    auto joint = [&](int i) {return joints[parts[i].joint]*world;};
    auto& model=*traveller;
    if (joints.size()!=std::size(bind)) return;
    model.pose.resize(joints.size());
    for (size_t i=0;i<joints.size();++i)
        model.pose[i]=Mat4::translation(-bind[i])*joints[i];
    // Keep the rig's gait and foot IK. Reach from the animated shoulder on a strike.
    float phase=float(now-lastSwing)+alpha;
    float punch=phase<9 ? phase/9 : std::max(0.f,(25-phase)/16);
    punch=punch*punch*(3-2*punch);
    for (int arm:{5,8}) {
        bool active=(arm==8)==(serial%2==1);
        float blend=active?punch:.25f*punch;
        if (blend<=0) continue;
        float side=arm==5?-1.f:1.f;
        Vec3 shoulder=joints[arm].transform_point({});
        Quat upper=Quat::axis_angle({1,0,0},1.40f)*Quat::axis_angle(up,side*.13f);
        Quat fore=Quat::axis_angle({1,0,0},1.72f)*Quat::axis_angle(up,side*.24f);
        auto elbow=shoulder+upper.rotate({0,-.29f,0});
        auto hand=elbow+fore.rotate({0,-.26f,0});
        for (int i=arm;i<=arm+2;++i) {
            Mat4 reach=Mat4::translation(-bind[i])*Mat4::trs(i==arm?shoulder:i==arm+1?elbow:hand,i==arm?upper:fore,1);
            for (int j=0;j<4;++j) for (int k=0;k<3;++k) {
                auto& entry=model.pose[i].m[j][k];
                entry+=(reach.m[j][k]-entry)*blend;
            }
        }
    }
    skin_vertices(model.skin,model.pose,model.posed);
    r.update_mesh_vertices(*model.mesh,model.posed.data(),model.posed.size());
    DrawInstance di;
    di.mesh=model.mesh.get();
    di.extra[3]=2.f; // skinned cloth and leather, with bind-space UVs
    di.materials=&model.materials;
    di.center=world.transform_point({0,1,0});
    di.radius=1.5f;
    di.cast_shadow=true;
    di.visible=cam.frustum.sphere_visible(di.center,di.radius);
    for (int j=0;j<3;++j) for (int k=0;k<4;++k) di.rows[4*j+k]=world.m[k][j];
    r.submit(di);

    auto detail=[&](int bone,Vec3 pos,Vec3 size,int mat) {
        draw(cube,mat,Mat4::translation(pos)*joint(bone),size);
    };
    auto roll=[&](float x,float half,float radius,int mat) {
        draw(log,mat,Mat4::trs({x,.12f,.205f},Quat::axis_angle({0,0,1},kPi*.5f),1)*joint(2),{radius,half,radius});
    };
    roll(0,.215f,.067f,Dark);
    for (float s:{-1.f,1.f}) {
        roll(s*.111f,.014f,.07f,Boot);
        roll(s*.194f,.005f,.068f,Canvas);
        detail(2,{s*.094f,-.092f,.31f},{.013f,.121f,.009f},Boot);
        detail(2,{s*.094f,-.134f,.323f},{.021f,.018f,.004f},Brass);
        detail(2,{s*.094f,-.134f,.328f},{.014f,.011f,.003f},Boot);
        detail(2,{s*.094f,-.154f,.332f},{.008f,.032f,.002f},Canvas);
        detail(4,{s*.037f,.091f,-.101f},{.014f,.005f,.005f},Hair);
        detail(4,{s*.038f,.107f,-.109f},{.023f,.005f,.006f},Hair);
    }
    detail(2,{0,-.025f,-.145f},{.01f,.143f,.005f},Boot);
    for (int i=0;i<4;++i) detail(2,{0,-.13f+i*.072f,-.152f},{.006f,.006f,.003f},Brass);
    draw(ball,Skin,Mat4::translation({0,.063f,-.112f})*joint(4),{.012f,.023f,.014f});
    // Stitched binding on the rear flap and a folded seam down the hood.
    for (int i=-6;i<=6;++i)
        detail(2,{i*.018f,-.097f,.314f},{.005f,.0017f,.0018f},Trim);
    for (int i=0;i<12;++i) {
        float t=i/11.f;
        detail(4,{0,.009f+t*.16f,.137f-.029f*t*t},{.003f,.007f,.003f},Dark);
    }
}

} // namespace bm
