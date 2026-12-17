#include "app/Expedition.hpp"
#include "app/LogCabin.hpp"
#include "forge/gameplay/WaterPatch.hpp"
#include "forge/gameplay/LandingCabin.hpp"
#include "app/BowArt.hpp"
#include "gameplay/Game.hpp"
#include "anim/SkinnedMesh.hpp"
#include <algorithm>
#include <array>

namespace bm {
namespace {
// Frames of the fx-v1 atlas (scripts/worldforge/fx_pack.py, Unity Labs CC0 footage): where each flipbook sheet
// sits in the atlas (u, v, width, height) and its columns and rows.
struct FxSheet { float u,v,w,h; int cols,rows; };
constexpr FxSheet kCampFlame{0,0,1,.5f,16,4},kSmokeSheet{0,.5f,.5f,.5f,8,8},kTorchFlame{.5f,.5f,.5f,.25f,16,4};
void fxCell(const FxSheet& s,int frame,float cell[4]) {
    const int n=s.cols*s.rows;
    frame=((frame%n)+n)%n;
    const float w=s.w/s.cols,h=s.h/s.rows,inset=.5f/2048;
    cell[0]=s.u+(frame%s.cols)*w+inset;
    cell[1]=s.v+(frame/s.cols)*h+inset;
    cell[2]=w-2*inset;
    cell[3]=h-2*inset;
}
enum Finish { Skin, Coat, Dark, Boot, Hair, Scarf, Canvas, Trim, Brass, Bark, Grain, Beam, Slate, Valid, Invalid, Sapwood, Cut, Flake, Rain, Leaf, Grass, Fruit, RockGray, Coal, Fire, Heart, BirchBark, Chalk, Blocked, Linen };
constexpr Vec3 up{0,1,0};
// The same cut of cloth before and after staking. Each corner is a fixed tie point.
// Sag across the bias and tension creases radiate from the four eyelets.
Vec3 clothPoint(float side,float u,float v,bool taut) {
    float ridge=1.99f-(1-v*v)*.034f;
    float x=taut?1.30f:.85f;
    float fold=std::sin(14*v+3*u)+.43f*std::sin(32*v-7*u)+.27f*std::sin(41*v+2*u);
    float draw=(1-v*v)*u, sag=std::sin(kPi*u);
    float ripple=fold*(taut?.012f:.049f)*(sag+.55f*draw);
    float y=ridge*(1-u)+.16f*u-sag*(taut?.041f:.22f)-draw*(taut?.03f:.16f);
    return {side*(x*u+.03f-ripple-draw*(taut?.065f:.13f)),y-ripple,v*(1.46f-.08f*sag)};
}
MeshData clothMesh(bool taut) {
    MeshData m;
    constexpr int rows=28, cols=64;
    for (float side:{-1.f,1.f}) for (float face:{-1.f,1.f}) {
        for (int i=0;i<=rows;++i) for (int j=0;j<=cols;++j) {
            float u=float(i)/rows,v=float(j)*2/cols-1;
            auto at=[&](float a,float b){return clothPoint(side,a,b,taut);};
            auto p=at(u,v);
            auto t=normalize(at(u+.001f,v)-at(u-.001f,v));
            auto n=normalize(cross(at(u,v+.001f)-at(u,v-.001f),t))*(face*side);
            unsigned k=unsigned(m.vertices.size());
            m.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,u*6,v*4});
            m.bounds.add(p);
            m.radius=std::max(m.radius,length(p));
            if (i && j) {
                auto a=k-cols-2,b=k-1,c=k-cols-1;
                if (side*face>0) std::swap(b,c);
                m.indices.insert(m.indices.end(),{a,b,k,a,k,c});
            }
        }
    }
    m.material_slots={0};
    m.lods.push_back({0,{{0,unsigned(m.indices.size())}}});
    return m;
}

// A soft cushion: a rounded rim and a near-flat top, `top` high over a bottom `bottom` deep, `hx` by `hz` across.
// With `quilt`, stitched across every `quilt` metres so the top puffs between the seams. The bedroll's pad, its
// sleeping bag and its pillow are three of these.
// A 3 m sheet of cloth pitched as a lean-to (Aaron, 16 December: cloth with rope and pegs along its edges). `u`
// across it (-1 to 1), `v` from the ridge line at the open front (0) to the back edge pegged to the ground (1).
Vec3 tarpPoint(float u,float v) {
    const float ridge=1.95f-.06f*(1-u*u);                 // the ridge rope dips between its poles
    const float sag=.12f*std::sin(kPi*v)*(1-.45f*u*u);    // the cloth bellies down between ridge and pegs
    const float pull=.05f*v*v*std::cos(kPi*u*1.5f);      // and draws in towards the back pegs
    const float fold=.008f*std::sin(19*u+5*v)*std::sin(kPi*v);
    return {u*(1.47f-pull),ridge*(1-v)+.05f*v-sag+fold,-1.30f+2.62f*v};
}
MeshData tarpMesh() {
    MeshData m;
    constexpr int rows=24, cols=36;
    for (float face:{-1.f,1.f}) {
        for (int i=0;i<=rows;++i) for (int j=0;j<=cols;++j) {
            const float v=float(i)/rows,u=float(j)*2/cols-1;
            const auto p=tarpPoint(u,v);
            const auto t=normalize(tarpPoint(u+.001f,v)-tarpPoint(u-.001f,v));
            const auto n=normalize(cross(tarpPoint(u,v+.001f)-tarpPoint(u,v-.001f),t))*face;
            const unsigned k=unsigned(m.vertices.size());
            m.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,(u+1)*3,v*6});
            m.bounds.add(p);
            m.radius=std::max(m.radius,length(p));
            if (i && j) {
                auto a=k-cols-2,b=k-1,c=k-cols-1;
                if (face>0) std::swap(b,c);
                m.indices.insert(m.indices.end(),{a,b,k,a,k,c});
            }
        }
    }
    m.material_slots={0};
    m.lods.push_back({0,{{0,unsigned(m.indices.size())}}});
    return m;
}

MeshData cushionMesh(float hx,float hz,float top,float bottom,float quilt,float sharp) {
    MeshData m;
    constexpr int rows=36, cols=72;
    auto shape=[&](float u,float v,float face) {
        auto rim=[&](float t){return std::pow(std::max(0.f,1-std::pow(std::abs(t),sharp)),1/3.f);};
        float h=rim(u)*rim(v);
        if (face>0 && quilt>0) h*=1-.16f*std::pow(std::abs(std::cos(kPi*v*hz/quilt)),6.f)*rim(u*1.15f);
        return Vec3{u*hx,face>0?top*h:-bottom*h,v*hz};
    };
    for (float face:{1.f,-1.f}) {
        for (int i=0;i<=rows;++i) for (int j=0;j<=cols;++j) {
            const float u=float(i)*2/rows-1,v=float(j)*2/cols-1,e=.002f;
            const auto p=shape(u,v,face);
            auto t=normalize(shape(std::min(1.f,u+e),v,face)-shape(std::max(-1.f,u-e),v,face));
            auto n=normalize(cross(shape(u,std::min(1.f,v+e),face)-shape(u,std::max(-1.f,v-e),face),t))*face;
            if (!std::isfinite(n.x) || length(n)<.5f) n={0,face,0};
            const unsigned k=unsigned(m.vertices.size());
            m.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,u*hx*3,v*hz*3});
            m.bounds.add(p);
            m.radius=std::max(m.radius,length(p));
            if (i && j) {
                unsigned a=k-cols-2,b=k-1,c=k-cols-1;
                if (face<0) std::swap(b,c);
                m.indices.insert(m.indices.end(),{a,b,k,a,k,c});
            }
        }
    }
    m.material_slots={0};
    m.lods.push_back({0,{{0,unsigned(m.indices.size())}}});
    return m;
}

DdsImage wovenCanvas() {
    DdsImage img;
    img.width=img.height=256;
    img.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
    for (unsigned size=256;size;size/=2) {
        const auto offset=img.data.size();
        img.mips.push_back({size,size,offset,4*size*size,4*size});
        for (unsigned i=0;i<size*size;++i) {
            int x=i%size,y=i/size;
            float f=size<32?1.f:1.f+.008f*std::sin(25.133f*(x+y)/size)+.012f*std::sin(94.248f*y/size);
            if (size>=128) f+=.056f*std::sin(402.f*x/size)*std::sin(402.f*y/size);
            for (int c:{215,185,134}) img.data.push_back(uint8_t(c*f));
            img.data.push_back(255);
        }
    }
    return img;
}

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
    std::array<std::shared_ptr<GpuMesh>,5> cabinParts;
    std::vector<const GpuMaterial*> cabinWood;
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

int Expedition::clothFinish(forge::play::ItemId cloth) const {
    namespace item=forge::play::item;
    return dyeSlots && cloth>=item::RedCloth && cloth<=item::GreenCloth ? dyeSlots+int(cloth-item::RedCloth) : int(Linen);
}

void Expedition::art(Renderer& r, const fs::path& dir) {
    loadField(r);
    loadRope(r);
    flysheet=r.create_mesh(clothMesh(true),"Staked canvas");
    looseSheet=r.create_mesh(clothMesh(false),"Loose canvas");
    bedPad=r.create_mesh(cushionMesh(.40f,.99f,.034f,.004f,0,8),"Bedroll pad");
    tarpSheet=r.create_mesh(tarpMesh(),"Pitched tarp");
    bedBag=r.create_mesh(cushionMesh(.35f,.84f,.105f,.012f,.17f,5),"Quilted sleeping bag");
    bedPillow=r.create_mesh(cushionMesh(.25f,.15f,.075f,.035f,0,3.5f),"Bedroll pillow");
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
    if(bowArt) bowArt->timberFinish(r,joinery[0]);
    // Real fire and smoke footage for flipbook sprites. Without it fires keep their plain glowing sprites.
    if (const fs::path fx="D:/WorldForge/assets/fx-v1/fx.rgba"; fs::exists(fx)) {
        DdsImage img;
        img.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
        img.width=img.height=2048;
        size_t size=0;
        for (unsigned n=2048;n;n/=2) {
            img.mips.push_back({n,n,size,4*n*n,4*n});
            size+=4*n*n;
        }
        img.data=read_file(fx,size);
        if (img.data.size()==size) r.set_fx_atlas(r.create_texture(img,"fire and smoke",0));
    }
    const Vec3 colors[] = {{.62f,.34f,.20f},{.067f,.105f,.084f},{.046f,.044f,.039f},{.085f,.034f,.015f},
        {.046f,.027f,.015f},{.385f,.081f,.025f},{.253f,.119f,.046f},{.46f,.31f,.145f},{.91f,.55f,.13f},
        {.63f,.47f,.34f},{1.f,.88f,.74f},{.45f,.31f,.19f},{.50f,.41f,.35f},{.22f,.85f,.58f},{.85f,.16f,.10f},
        {.98f,.82f,.6f},{.94f,.83f,.62f},{.88f,.94f,1.f},{.36f,.47f,.57f},
        {.062f,.18f,.019f},{.28f,.39f,.06f},{.67f,.016f,.009f},{.31f,.28f,.23f},{.035f,.022f,.014f},{4.f,.34f,.012f},{6.f,2.5f,.17f},
        {1.46f,1.36f,1.26f},{.07f,.89f,1.f},{1.f,.105f,.04f},{1.f,1.f,1.f}};
    const auto canvas=r.create_texture(wovenCanvas(),"Woven canvas",0);
    for (auto c : colors) {
        MaterialDef m;
        for (int i=0;i<3;++i) m.base_color[i]=c[i];
        int id=int(mats.size());
        m.roughness=id==Boot ? .53f : id==Brass ? .35f : .78f;
        if (id==Brass) m.metallic=.65f;
        if (id==Fire || id==Heart) m.emissive=2.f;
        if (id==Chalk || id==Blocked) m.emissive=.85f;
        if (id==Valid || id==Invalid) m.emissive=.42f;
        auto tex=id==Bark || id==BirchBark ? nature.timber : id==Grain||id==Sapwood||id==Beam ? joinery[0] :
                 id==Slate ? joinery[1] : id==Cut ? joinery[2] : nullptr;
        if (id==Linen) tex=canvas;
        mats.push_back(r.create_material(m,tex,nullptr,nullptr));
        // Renderer::submit retains the slot vector through the shadow and colour passes.
        // A preview paints bark, exposed grain and end grain the same colour.
        slots.emplace_back(id==Valid || id==Invalid ? 3 : 1,mats.back().get());
        traveller->materials.push_back(mats.back().get());
    }
    // Dyed cloth (Aaron, 16 December): the same woven canvas tinted, in item order from RedCloth.
    dyeSlots=int(slots.size());
    for (Vec3 c:{Vec3{.80f,.19f,.14f},Vec3{.92f,.58f,.22f},Vec3{.26f,.26f,.28f},Vec3{.50f,.33f,.21f},Vec3{.37f,.51f,.25f}}) {
        MaterialDef m;
        for (int i=0;i<3;++i) m.base_color[i]=c[i];
        m.roughness=.8f;
        mats.push_back(r.create_material(m,canvas,nullptr,nullptr));
        slots.emplace_back(1,mats.back().get());
    }
    // A continuous range of weathered boards, all cut from the joinery scan.
    traveller->cabinWood={mats[Bark].get()};
    for (Vec3 c:{Vec3{.70f,.60f,.51f},Vec3{.84f,.71f,.55f},Vec3{.55f,.45f,.39f},Vec3{.83f,.72f,.61f}}) {
        MaterialDef finish;
        for (int i=0;i<3;++i) finish.base_color[i]=c[i];
        finish.roughness=.87f;
        mats.push_back(r.create_material(finish,joinery[traveller->cabinWood.size()==2?2:0],nullptr,nullptr));
        traveller->cabinWood.push_back(mats.back().get());
    }
    woodSlots={mats[Bark].get(),mats[Grain].get(),mats[Cut].get()};
    birchSlots={mats[BirchBark].get(),mats[Grain].get(),mats[Cut].get()};
    {   // Charred bark for logs from a burned tree, matching the standing tree's (WorldForgeNature).
        MaterialDef m;
        m.base_color[0]=.075f; m.base_color[1]=.062f; m.base_color[2]=.055f;
        m.roughness=.9f;
        mats.push_back(r.create_material(m,nature.timber,nullptr,nullptr));
        charSlots={mats.back().get(),mats[Grain].get(),mats[Cut].get()};
    }
    woodWinch(traveller->cabinWood);
}

void Expedition::updateDrawdown(Renderer& r,const Camera& cam) {
    namespace water=forge::play;
    const auto& state=session->state();
    const auto atEye=basin(cam.position.x,cam.position.z);
    const int depthMm=atEye.depth>0 ? int(std::clamp((atEye.surface-cam.position.y)*1000.,0.,1000000.)) : 0;
    if (state.sources.empty()) {
        if (depthMm) {
            Renderer::WaterMask clear{};
            clear.cameraDepthMm=depthMm;
            r.set_water_mask(clear);
        }
        return;
    }
    // Move the window in 4 m steps. Only rebuild on a volume change or
    // a window crossing. Empty cells cut the underlying mesh but draw nothing.
    const int left=int(std::floor(cam.position.x/4))*16-24;
    const int top=int(std::floor(cam.position.z/4))*16-24;
    if (drawnSourceRevision!=state.source_revision || waterMask.x!=left || waterMask.z!=top) {
        waterMask={};
        waterMask.x=left;
        waterMask.z=top;
        MeshData lake,channel;
        const auto& cells=state.sources;
        auto offset=[&](int x,int z) {
            const auto it=cells.find({x,z});
            return water::bed_shift(state.earth,{x,z})+(it==cells.end()?0.:water::water_depth(it->second.ml-it->second.initial));
        };
        auto it=cells.lower_bound({left,INT32_MIN});
        for (;it!=cells.end() && it->first.first<left+64;++it) {
            const auto [x,z]=it->first;
            const auto v=it->second;
            if (z<top || z>=top+64 || (v.ml==v.initial && !water::bed_shift(state.earth,{x,z}))) continue;
            const int bit=(z-top)*64+x-left;
            waterMask.bits[bit/32]|=1u<<(bit%32);
            waterMask.active=1;
            if (v.ml<=0) continue;
            const auto centre=water::water_centre(it->first);
            const bool stream=v.initial && nature.basin(centre.x,centre.z).depth<=0;
            auto& mesh=stream?channel:lake;
            const unsigned start=unsigned(mesh.vertices.size());
            auto vertex=[&](double u,double w,double dy) {
                auto b=initialBasin(u,w);
                if (!v.initial) {
                    b.depth=water::water_depth(v.ml);
                    b.surface=terrain.ground(centre.x,centre.z)+b.depth;
                    dy=0;
                }
                const Vec3 p{float(u),float(b.surface+(v.initial?dy:0.)),float(w)};
                const float depth=float(std::max(0.,b.depth+dy));
                // Match the original channel's bank fade even for millimetre withdrawals.
                const float shade=!v.initial?.75f:stream?std::clamp(.16f-.64f*float(streamBank(u,w)),.16f,.74f):std::min(1.f,depth/3.5f);
                mesh.vertices.push_back({p.x,p.y,p.z,0,1,0,1,0,0,1,shade,0});
                mesh.bounds.add(p);
                mesh.radius=std::max(mesh.radius,length(p));
            };
            vertex(centre.x,centre.z,offset(x,z));
            for (auto [dx,dz]:{water::WaterCell{0,0},{0,1},{1,1},{1,0}}) {
                const int i=x+dx,j=z+dz;
                const double dy=.25*(offset(i,j)+offset(i-1,j)+offset(i,j-1)+offset(i-1,j-1));
                vertex(i*.25,j*.25,dy);
            }
            for (unsigned i=0;i<4;++i)
                mesh.indices.insert(mesh.indices.end(),{start,start+i+1,start+(i+1)%4+1});
        }
        auto upload=[&](MeshData& mesh,std::shared_ptr<GpuMesh>& target) {
            target.reset();
            if (mesh.indices.empty()) return;
            mesh.material_slots={0};
            mesh.lods.push_back({0,{{0,unsigned(mesh.indices.size())}}});
            target=r.create_mesh(mesh,"Local water level");
            if (!liquid) {
                const float rgba[4]={.018f,.081f,.101f,.94f};
                liquid=r.create_water_material(rgba);
            }
        };
        upload(lake,changedLake);
        upload(channel,changedStream);
        drawnSourceRevision=state.source_revision;
    }
    waterMask.cameraDepthMm=depthMm;
    if (waterMask.active || depthMm) r.set_water_mask(waterMask);
}

void Expedition::draw(Renderer& r, const Camera& cam, Game& game, float alpha) {
    relief(r);
    auto elapsed=((status.clock.day-1)*86400+status.clock.second_of_day)*60;
    if (nature.tracks.size() && elapsed/(900*60)!=nature.gardenTime/(900*60)) groundStale=true;
    nature.gardenTime=elapsed;
    if (groundStale || std::hypot(feet.x-groundCentre.x,feet.z-groundCentre.z)>6) {
        groundCentre=feet;
        groundStale=false;
        nature.show_ground(r,session->state(),terrain,feet,streamDistance);
        nature.charred=&session->state().charred;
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
        patch.extra[0]=float(snowOrigin.x);
        patch.extra[1]=float(snowOrigin.z);
        patch.extra[2]=std::max(std::abs(snowOrigin.x),std::abs(snowOrigin.z))>1800?5.f:4.f;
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
    // Aaron's medium and large buckets (16 December). Water stands in the bucket in proportion to how full it is.
    auto waterColumn=[&](Vec3 a,Vec3 b,float radius) {
        if (!liquid) {
            const float rgba[4]={.018f,.081f,.101f,.94f};
            liquid=r.create_water_material(rgba);
        }
        const auto m=Mat4::trs((a+b)*.5f,point(normalize(b-a)),1);
        const float scale[4]={radius,length(b-a)*.5f,radius,1.f};
        float rows[12];
        for (int j=0;j<3;++j) for (int k=0;k<4;++k) rows[4*j+k]=m.m[k][j]*scale[k];
        const float extra[4]={float(cam.position.x),float(cam.position.z),0,-4};
        r.submit_water(log.get(),liquid.get(),rows,extra);
    };
    auto drawBucket=[&](const forge::play::WaterBucket& v,Vec3 p,Quat q,bool pouring) {
        const bool large=session->state().large_buckets.contains(v.id);
        const float rim=large?.417f:.305f,base=large?.05f:.04f,radius=large?.155f:.125f;
        if (!prop(r,large?"bucket_large":"bucket",p,q)) cylinder(p,p+q.rotate(up*rim),radius,Grain);
        if (v.units && !pouring) {
            const float fill=float(v.units)/float(session->state().bucket_units(v.id));
            auto surface=p+q.rotate(up*(base+(rim-.035f-base)*fill));
            waterColumn(surface,surface+up*.004f,radius*(.86f+.1f*fill));
        }
        if (pouring) {
            const Vec3 lip{0,rim-.06f,-radius};
            const Vec3 start=p+q.rotate(lip),impact=Vec3(bucketImpact-cam.position);
            auto last=start;
            const float fall=std::max(0.f,start.y-impact.y);
            auto arc=[&](float t) { return lerp(start,impact,t)+up*(fall*t*(1.f-t)); };
            for (int i=1;i<=8;++i) {
                const float t=i*.125f;
                const auto next=arc(t);
                if (length(next-last)>.0001f)
                    waterColumn(last,next,(large?.019f:.016f)*(1.f-.4f*t)+.002f*std::sin(float(now)*.23f-i));
                last=next;
            }
            // Cosmetic spray only. Each committed pour already owns all the water.
            for (int j=0;j<9 && fall>.08f;++j) {
                const float t=std::fmod(float(now%1200)*.075f+j*.618f,1.f);
                const float angle=j*2.4f;
                const Vec3 radial{std::cos(angle),0,std::sin(angle)};
                auto drop=[&](float u) {
                    return impact+radial*(u*(.045f+.015f*j))+up*(.22f*std::min(1.f,fall)*u*(1-u));
                };
                waterColumn(drop(t),drop(t+.06f),.004f);
            }
        }
    };
    const forge::play::WaterBucket* carried=nullptr;
    for (auto& [_,v]:session->state().buckets) {
        const auto at=forge::play::metres(v.at);
        if (v.held) { carried=&v; continue; }  // hangs from the hand, drawn with the person
        auto rot=Quat::yaw(camera_yaw());
        auto p=Vec3(DVec3{at.x,at.y,at.z}-cam.position);
        float tip=0;
        if (v.id==tow.id) p=Vec3(DVec3{tow.at.x,tow.at.y,tow.at.z}-cam.position),rot=Quat::yaw(tow.yaw),tip=tow.tip;
        else if (const auto t=tippedBuckets.find(v.id);t!=tippedBuckets.end()) rot=Quat::yaw(t->second),tip=1;
        else rot=Quat::yaw(float(v.id%23));
        if (length(p)>55) continue;
        if (tip>0) {  // over on its side, mouth to the puller, resting on its staves
            const bool large=session->state().large_buckets.contains(v.id);
            p+=up*((large?.17f:.14f)*std::sin(tip*kPi*.5f));
            drawBucket(v,p,rot*Quat::axis_angle({1,0,0},-tip*kPi*.5f),false);
            continue;
        }
        drawBucket(v,p,rot,false);
    }
    // Refresh only on a changed water ledger. Adjacent cells share corner heights.
    const auto& water=session->state().surface_water;
    if (waterDrawn!=water) {
        MeshData mesh;
        // Reconstruct a continuous film on a half-cell lattice. The radial
        // kernel spreads each column over four quarter-area samples in total.
        // Coverage is a separate field so a deep edge cannot grow a square lip.
        using Cell=forge::play::WaterCell;
        struct Sample { float depth=0,cover=0; unsigned index=UINT32_MAX; };
        std::map<Cell,Sample> samples;
        std::set<Cell> faces;
        auto kernel=[](int x,int z) {
            const float t=std::max(0.f,1.f-(x*x+z*z)/6.25f);
            return t*t*t;
        };
        float sum=0;
        for (int i=-2;i<=2;++i) for (int j=-2;j<=2;++j) sum+=kernel(i,j);
        for (const auto& [k,ml]:water) {
            const float h=float(forge::play::water_depth(ml));
            for (int i=-2;i<=2;++i) for (int j=-2;j<=2;++j) {
                const float weight=4*kernel(i,j)/sum;
                if (weight<=0) continue;
                const int x=k.first*2+1+i,z=k.second*2+1+j;
                auto& s=samples[{x,z}];
                s.depth+=weight*h;
                s.cover+=weight*std::min(1.f,h/.0015f);
            }
        }
        for (const auto& [key,s]:samples) if (s.cover>.025f) {
            for (int i:{-1,0}) for (int j:{-1,0}) faces.emplace(key.first+i,key.second+j);
        }
        auto vertex=[&](int i,int j) {
            auto& s=samples[{i,j}];
            if (s.index!=UINT32_MAX) return s.index;
            s.index=unsigned(mesh.vertices.size());
            const float x=i*.125f,z=j*.125f;
            const Vec3 v{x,float(terrain.ground(x,z))+.005f+s.depth,z};
            mesh.vertices.push_back({x,v.y,z,0,1,0,1,0,0,1,s.depth,s.cover});
            mesh.bounds.add(v);
            mesh.radius=std::max(mesh.radius,length(v));
            return s.index;
        };
        for (auto [x,z]:faces) {
            const auto a=vertex(x,z),b=vertex(x,z+1),c=vertex(x+1,z+1),d=vertex(x+1,z);
            mesh.indices.insert(mesh.indices.end(),{a,b,c,a,c,d});
        }
        puddles.reset();
        if (!mesh.indices.empty()) {
            mesh.material_slots={0};
            mesh.lods.push_back({0,{{0,unsigned(mesh.indices.size())}}});
            puddles=r.create_mesh(mesh,"Poured water");
            if (!liquid) {
                const float rgba[4]={.018f,.081f,.101f,.94f};
                liquid=r.create_water_material(rgba);
            }
        }
        waterDrawn=water;
    }
    updateDrawdown(r,cam);
    if (streams || puddles || changedLake || changedStream) {
        const auto& p=cam.position;
        const float rows[12]={1,0,0,float(-p.x),0,1,0,float(-p.y),0,0,1,float(-p.z)};
        const float extra[4]={float(p.x),float(p.z),1,-1};
        if (streams) r.submit_water(streams.get(),liquid.get(),rows,extra);
        const float river[4]={float(p.x),float(p.z),1,-2};
        const float lake[4]={float(p.x),float(p.z),0,-2};
        const float pool[4]={float(p.x),float(p.z),0,-3};
        if (puddles) r.submit_water(puddles.get(),liquid.get(),rows,pool);
        if (changedStream) r.submit_water(changedStream.get(),liquid.get(),rows,river);
        if (changedLake) r.submit_water(changedLake.get(),liquid.get(),rows,lake);
    }
    namespace item=forge::play::item;
    namespace resources=forge::play;
    const auto oreName=[](resources::ItemId id) {
        static const char* ores[]={"iron","copper","coal","clay","lead","limestone","quartz","salt","sulphur","tin","zinc"};
        return std::string(id>=item::Iron && id<=item::Zinc ? ores[id-item::Iron] : "stone");
    };
    if (nature.campRocks) for (const auto& [_,cl]:clusters) {
        if (length(cl.center-cam.position)>320) continue;
        for (const auto& b:cl.rocks) {
            auto v=Vec3(b.p-cam.position);
            if (length(v)>=55 || !cam.frustum.sphere_visible(v,b.scale*1.5f)) continue;
            auto at=b.centre();
            auto q=Quat{b.up.z,0,-b.up.x,1.f+b.up.y}.normalized();
            auto d=q.conjugate().rotate({std::cos(b.yaw),0,std::sin(b.yaw)});
            auto name=oreName(resources::mineral(at))+std::to_string((resources::rock_key(at)*2654435761ull>>12)%5);
            prop(r,name,v-b.up*(.35f*b.scale),q*Quat::yaw(std::atan2(-d.z,d.x)),b.scale);
        }
    }
    trailMarker={};
    if (destination && !campMode && !mapOpen) {
        const auto p=*destination;
        const Vec3 v=Vec3(DVec3{p.x,terrain.ground(p.x,p.z)+.52,p.z}-cam.position);
        const float z=dot(v,cam.forward);
        if (z>.3f && length(v)<110) {
            auto right=normalize(cross(cam.forward,cam.up));
            const float h=2*z*std::tan(cam.fov_y*.5f);
            trailMarker={dot(v,right)/h,-dot(v,cross(right,cam.forward))/h,length(v)};
        }
    }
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
        auto resource=t.item;
        if (t.kind==resources::TargetKind::Pile) {
            const auto& pile=session->state().piles.at(uint32_t(t.id));
            if (!pile.stock.empty()) resource=pile.stock.begin()->first;
        }
        if ((resource==item::Root || resource==item::RoastRoot) && t.kind==resources::TargetKind::Pile &&
            prop(r,"potato",p,around(0),1.3f)) continue;
        if (resource==item::Rope && prop(r,"coil",p,around(0))) continue;
        if (resource==item::Flake && prop(r,"flake",p,around(0))) continue;
        if ((resource==item::Cloth || resource==item::Bandage) && prop(r,"wrap",p,around(0),resource==item::Cloth?1.7f:1.f)) continue;
        if (resource==item::FireDrill && prop(r,"block",p,around(0))) {
            prop(r,"drill",p+up*.025f,around(0)); continue;
        }
        if (resource>=item::Iron && resource<=item::Zinc && prop(r,oreName(resource)+std::to_string(t.id%5),p,around(0),.20f)) continue;
        if (resource==item::Stone) {
            for (int j=0;j<std::min(t.count,6);++j) {
                auto rot=around(2.41f*j);
                auto base=p+rot.rotate({.162f,-.012f,0});
                if (prop(r,"pebble"+std::to_string((t.id+j*3)%10),base,rot,.94f+.09f*std::sin(yaw+j))) continue;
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
            if (resource==item::Root && !prop(r,"potato",p,around(0),1.4f))
                draw(ball,Grain,Mat4::translation(p+up*.023f),{.054f,.032f,.036f});
        }
    }
    // Camera-relative quads, authored in metres. Age, drift and gravity are
    // evaluated analytically so pausing freezes every emitter at the same instant.
    const float seconds=(float(now%36000)+alpha)/60.f;
    enum Effect { Flame,Smoke,Spark,Steam,Chips,RockDust,Soil,Leaves,Splash,Breath,Mist,Pollen,Firefly,Powder,Sawdust };
    struct Preset { int count; float life,rad,upward,gravity,spread,wind,opacity; Vec3 rgb; bool glow; };
    static constexpr Preset effects[]={
        {38,.59f,.079f,1.08f,.43f,.275f,.22f,.67f,{1,.243f,.016f},true},
        {32,3.9f,.44f,.85f,0,.15f,.39f,.19f,{.31f,.32f,.34f},false},
        {16,1.6f,.016f,1.55f,.62f,.32f,.26f,.93f,{1,.52f,.09f},true},
        {14,1.8f,.31f,.8f,0,.21f,.33f,.25f,{.84f,.87f,.94f},false},
        {17,.53f,.014f,1.26f,9.81f,1.32f,.12f,1,{.74f,.42f,.18f},false},
        {23,1.f,.13f,.58f,.35f,.81f,.29f,.4f,{.52f,.45f,.36f},false},
        {18,.64f,.059f,1.48f,9.81f,1.4f,0,1,{.24f,.11f,.045f},false},
        {24,2.7f,.067f,.86f,2.2f,1.25f,.4f,.82f,{.37f,.47f,.083f},false},
        {12,.48f,.042f,1.33f,9.81f,1.2f,.1f,.79f,{.69f,.86f,1},false},
        {20,1.24f,.109f,.21f,0,.147f,.115f,.068f,{.61f,.68f,.74f},false},
        {24,11.f,4.8f,.045f,0,2.2f,.92f,.063f,{.73f,.81f,.84f},false},
        {32,7.f,.004f,.1f,.02f,1.3f,.4f,.58f,{1,.89f,.53f},false},
        {17,9.f,.005f,.22f,.04f,1.45f,.25f,.51f,{1,.86f,.43f},true},
        {14,.81f,.11f,.75f,2.6f,.7f,.4f,.45f,{.79f,.87f,.98f},false},
        {46,.40f,.006f,.87f,7.3f,.77f,.29f,.92f,{.86f,.57f,.27f},false}
    };
    auto emit=[&](Effect type,Vec3 p,float power=1.f,float burst=-1.f,Vec3 velocity=Vec3{}) {
        auto& e=effects[type];
        if (length(p)>75 || power<.01f || burst>=e.life) return;
        for (int i=0;i<e.count;++i) {
            const float a=i*2.39996f+int(type)*.7f;
            const float n=.5f+.5f*std::sin(13.73f*i+8.7f);
            float age=burst>=0?burst:std::fmod(seconds+e.life*i/e.count,e.life);
            if (type==Breath) {
                age-=.59f*i/e.count;
                if(age<0) continue;
            }
            const float u=age/e.life;
            Vec3 dir{std::sin(a),0,std::cos(a)};
            const float wind=e.wind*(.73f+.24f*std::sin(seconds*1.7f+a));
            Vec3 pos=p+dir*(e.spread*(.3f+.7f*n)*(burst>=0?age:.6f+age))+
                (velocity+Vec3{wind,e.upward*(.65f+.65f*n)-.5f*e.gravity*age,.3f*wind})*age;
            if(type==Breath) {
                pos+=velocity*(age*(n-.5f)*.58f);
                pos-=game.character().velocity()*(age*std::min(.72f,u*1.5f));
                pos.y+=u*.052f*std::sin(7*age+a);
            }
            if (type==Flame) {
                pos=lerp(pos,p+up*(pos.y-p.y),u*.66f);
                pos.x+=.036f*u*std::sin(17*seconds+2*a);
                pos.z+=.043f*u*std::cos(12*seconds+a);
            }
            if (type==Firefly || type==Pollen) pos.y+=.34f*std::sin(seconds*2+a);
            const float size=e.rad*(.74f+.52f*n)*(type==Smoke || type==Steam || type==Breath?.25f+1.4f*u:type==Flame?1.2f-u:1);
            float opacity=e.opacity*power*(1-u);
            if (burst<0 || type==Breath) opacity*=std::min(1.f,u*9);
            if ((type==Firefly || type==Pollen) && length(pos)<1.6f) continue;
            // Soft clouds thin out before they can paper over the view.
            if (type==Smoke || type==Steam || type==Breath || type==RockDust || type==Powder)
                opacity*=std::clamp(length(pos)/(5.5f*size)-.2f,0.f,1.f);
            if (type==Firefly) opacity*=.5f+.5f*std::sin(seconds*3+a);
            // With the footage: smoke is wisps that change as they rise, a fire a few whole flames at its heart.
            if ((type==Smoke || type==Flame) && r.has_fx_atlas()) {
                float cell[4];
                if (type==Smoke) {
                    fxCell(kSmokeSheet,i*9+int(u*63),cell);
                    r.flipbook(pos,size*1.3f,size*1.3f,cell,e.rgb*2.4f,opacity*1.6f,false,a);
                } else if (i<5 && burst<0) {
                    fxCell(kCampFlame,int(seconds*30)+i*13,cell);
                    const float w=e.rad*2.1f*(.8f+.4f*n)*std::sqrt(std::min(power,1.5f));
                    r.flipbook(p+dir*(i?e.spread*.35f:0.f)+up*(w*1.7f),w,w*2,cell,{1,1,1},(i?.55f:.9f)*std::min(1.f,power*1.4f),true);
                }
                continue;
            }
            r.particle(pos,size,size*(type==Breath?.63f:type==Flame?2.78f:type==Mist?.24f:type==Chips?.41f:1.f),
                       e.rgb,opacity,e.glow,type==Chips?a+age*5:type==Breath?a+.45f*age:0);
        }
    };
    const auto weather=sky();
    const auto from=Vec3(feet-cam.position);
    // Breath one sees on others; behind one's own eyes it is not there.
    if (weather.temperature<50 && !status.collapsed && !swimming && !firstPerson) {
        auto f=Quat::yaw(facing).rotate({0,0,-1});
        const double day=winterLight?(latitude>0?355:172):status.clock.day+120;
        const double dec=.4091*std::sin(2*forge::kPi*(day-81)/365.2425);
        const double lat=forge::deg2rad(latitude), hour=forge::deg2rad((status.clock.hours()-12)*15);
        const float light=float(std::clamp(.21+1.1*(std::sin(lat)*std::sin(dec)+std::cos(lat)*std::cos(dec)*std::cos(hour)),.21,.84));
        emit(Breath,from+up*1.56f+f*.19f,light,std::fmod(seconds,3.6f),f*.65f);
    }
    // Distance haze is handled by LandscapeFog. Large nearby mist sprites
    // covered the player, tools and building preview with translucent streaks.
    if (weather.sky!=forge::play::Sky::Fog && weather.rain_pct<5 && weather.temperature>80 && !swimming) {
        const bool night=status.clock.hour>=19 || status.clock.hour<5;
        const auto* habitat=nature.field(feet.x,feet.z);
        const float bloom=std::clamp((habitat[0]+36.f)/190.f,0.f,1.f);
        if (biome!="Desert" && biome!="Ice" && habitat[3]<91)
            emit(night?Firefly:Pollen,from+up*.72f,bloom);
    }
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
    if (now-chipTick<33 && !bareImpact) {
        emit(sawdust?Sawdust:Chips,Vec3(chipPoint-cam.position),1,(float(now-chipTick)+alpha)/60,Vec3(chipOut)*(sawdust?.35f:.64f));
    }
    if (swimming) {
        const auto surface=basin(feet.x,feet.z).surface;
        if (surface-feet.y>1.85) {
            const Vec3 head=Vec3(feet-cam.position)+up*1.55f;
            for (int j=0;j<14;++j) {
                const float age=(float((now+j*17)%84)+alpha)/84;
                const Vec3 p=head+Quat::yaw(facing).rotate({.073f*std::sin(j*8.f+age*4),age*1.4f,.64f*age});
                if (cam.position.y+p.y<surface && length(p)>.19f)
                    r.particle(p,.016f+.016f*age,.019f+.016f*age,{.42f,.81f,.92f},.42f*(1-age));
            }
        } else for (int side:{-1,1}) {
            const float phase=(float((now+(side==1?26:0))%52)+alpha)/52;
            auto p=Vec3(DVec3{feet.x,surface,feet.z}-cam.position);
            emit(Splash,p+Quat::yaw(facing).rotate({side*.4f,0,-.24f+phase*.5f}),.54f,phase);
        }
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
            Vec3 foot=p+q.rotate({.414f+.012f*std::cos(i*17.f),0,0});
            foot.y=float(terrain.ground(cam.position.x+foot.x,cam.position.z+foot.z)-cam.position.y)-.018f;
            if (prop(r,"pebble"+std::to_string((id+i*7)%10),foot,q*Quat::yaw(1.46f+.37f*std::sin(i*31.f)),1.21f*k)) continue;
            draw(ball,RockGray,Mat4::trs(p+q.rotate({.4f,.067f,0}),q,k),{.119f,.099f,.164f});
        }
        draw(ball,Coal,Mat4::translation(p+up*.022f),{.32f,.048f,.32f});
        if (length(p)<20) for (int i=0;i<31;++i) {
            const auto q=Quat::yaw(i*2.39996f);
            const float radius=.046f*std::sqrt(i+1.f);
            const auto pos=p+q.rotate({radius,.07f-.087f*radius,0});
            draw(ball,Coal,Mat4::trs(pos,q,1),{.034f+.014f*std::cos(i*9.f),.022f,.048f});
            if (f.embers || f.lit) {
                const float glow=.47f+.19f*std::sin(1.7f*seconds+i*23.4f);
                // Dim flecks around the edges of the charcoal under the bark.
                auto spark=pos+q.rotate({.023f,.017f,.026f});
                r.particle(spark,.019f,.007f,{1.f,.065f,.004f},glow,true);
                r.particle(spark,.056f,.049f,{.85f,.034f,.003f},glow*.37f,true);
            }
        }
        for (int i=0;i<6 && f.fuel_mg;++i) {
            auto q=Quat::yaw(kPi*i/3+.13f*std::sin(i*3.6f));
            const float width=.036f+.009f*std::cos(i*11.f);
            const auto toe=p+q.rotate({.287f+.023f*std::sin(i*5.f),.076f,0});
            const auto top=p+q.rotate({-.068f,.248f+.042f*std::cos(7.f*i),.046f});
            const auto axis=normalize(top-toe);
            cylinder(toe,toe+axis*.008f,width*.92f,Cut);
            cylinder(toe+axis*.008f,top,width,Bark);
            if (f.lit || f.embers) cylinder(toe+(top-toe)*.38f,top+axis*.006f,width*1.04f,Coal);
        }
        for (int i=0;i<3;++i) if (f.cooking[i].recipe) {
            auto q=Quat::yaw(kPi*i*2/3);
            auto a=p+q.rotate({.34f,.224f,0});
            if (f.cooking[i].recipe==21 && prop(r,"potato",a,Quat::yaw(float(i)),1.f)) continue;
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
    // Things on fire: whole flames along a burning log or built piece, over a camp, round the foot of a tree and
    // through its crown, a low run of them on burning ground; sparks and smoke above, more as it takes hold.
    // The nearest 48 only, so a forest fire leaves room in the frame's sprites for the campfire, torch and rain.
    std::vector<std::pair<double,const forge::play::Blaze*>> nearFires;
    for (const auto& [_,b]:session->state().blazes)
        if (const auto h=session->blaze_point(b)) nearFires.push_back({length(DVec3{h->x,h->y,h->z}-cam.position),&b});
    std::sort(nearFires.begin(),nearFires.end(),[](const auto& a,const auto& e){return a.first<e.first;});
    if (nearFires.size()>48) nearFires.resize(48);
    int detailedFires=0;
    for (const auto& [gap,burning]:nearFires) {
        const auto& b=*burning;
        const uint32_t id=b.id;
        const float heat=float(session->blaze_heat(b));
        const auto heart=session->blaze_point(b);
        if (heat<=.01f || !heart) continue;
        auto rel=[&](const forge::DVec3& q){return Vec3(DVec3{q.x,q.y,q.z}-cam.position);};
        const Vec3 c=rel(*heart);
        if (length(c)>140) continue;
        const float clock=seconds+float(id%97)*1.7f;
        const bool closeFire=gap<42 && detailedFires++<8;
        // Stable variations per attachment. Never reseed from the animation clock.
        auto noise=[id](uint32_t i) {
            uint32_t v=i*0x9e3779b9u+id*0x85ebca6bu;
            v=(v^(v>>16))*0x7feb352du;
            v=(v^(v>>15))*0x846ca68bu;
            return float((v^(v>>16))&65535u)/65535.f;
        };
        std::vector<std::pair<Vec3,float>> flames;
        Vec3 top=c+up*.6f;
        using BurnOn=forge::play::BurnOn;
        if (b.on==BurnOn::Ground) {
            // A continuous burning patch with low, uneven edges.
            const int n=closeFire?23:7;
            const float spread=.16f+.44f*heat;
            for (int k=0;k<n;++k) {
                const float t=std::sqrt(float(k)/n),a=k*2.39996f+float(id%101),d=spread*t;
                const float dx=std::cos(a)*d*(.85f+.5f*noise(k)),dz=std::sin(a)*d*(.64f+.37f*noise(40+k));
                const float dy=closeFire?float(terrain.ground(heart->x+dx,heart->z+dz)-heart->y):0.f;
                flames.push_back({c+Vec3{dx,dy,dz},(.38f+.69f*noise(91+k)-.18f*t+.08f*std::sin(clock*3.2f+k*1.9f))});
            }
        } else if (b.on==BurnOn::Tree) {
            const auto foot=forge::play::metres(b.at);
            double height=12,crown=3,bole=4,radius=.3;
            for (const auto& t:terrain.trunks(foot.x,foot.z,1.5)) if (t.key==b.what) height=t.height,crown=t.crown,bole=t.bole,radius=t.radius;
            const Vec3 f=rel(foot);
            // The flame front climbs the bark before reaching the canopy.
            // Stable roots keep the flame attached as its tip flickers.
            const float peak=float(height)*.92f;
            const float front=std::min(peak,.8f+peak*heat*heat);
            const int count=std::clamp(int(peak*(closeFire?5.6f:1.8f)),8,closeFire?82:28);
            for (int j=0;j<count;++j) {
                const float h=peak*(j+noise(j)*.93f)/count;
                if (h>front) break;
                const float leaf=std::clamp((h-float(bole))/std::max(1.f,peak-float(bole)),0.f,1.f);
                const float fan=std::sin(leaf*kPi);
                const float bark=float(radius)*(1.f-.78f*h/peak)+.055f;
                const float a=j*2.39996f+noise(j+100)*1.53f+float(id%17);
                const float d=bark+fan*std::min(1.35f,float(crown)*.36f)*noise(j+200);
                const float plume=.73f+.28f*std::sin(h*1.8f+clock*.6f+std::sin(h*.71f));
                const float rise=(.56f+1.24f*noise(j+300)+fan*.93f)*plume*(closeFire?1.f:1.48f);
                flames.push_back({f+Vec3{std::cos(a)*d,h,std::sin(a)*d},rise});
            }
            top=f+up*front;
            if (closeFire) emit(Spark,f+up*.7f,heat);
        } else if (b.on==BurnOn::Log || b.on==BurnOn::Member) {
            forge::DVec3 a=*heart,e=*heart;
            double thick=.1;
            const auto& s=session->state();
            if (b.on==BurnOn::Log) {
                if (auto l=s.logs.find(uint32_t(b.what));l!=s.logs.end()) a=forge::play::metres(l->second.a),e=forge::play::metres(l->second.b),thick=l->second.timber.a_mm*.0005;
            } else if (auto m=s.members.find(uint32_t(b.what));m!=s.members.end()) a=forge::play::metres(m->second.a),e=forge::play::metres(m->second.b),thick=forge::play::half_thickness(m->second.timber);
            const Vec3 A=rel(a),E=rel(e);
            const int n=std::clamp(int(length(E-A)/(closeFire?.18f:.35f))+1,2,closeFire?50:18);
            for (int k=0;k<n;++k)
                flames.push_back({lerp(A,E,(k+.5f)/n)+up*float(thick*.6),(.55f+.14f*std::sin(k*2.3f+clock))*(thick>.12?1.25f:1.f)});
        } else if (const auto camp=session->state().camps.find(uint32_t(b.what));camp!=session->state().camps.end()) {
            const auto& plan=camp->second.plan;
            const Vec3 base=rel(forge::play::metres(plan.at));
            const auto turn=Quat::yaw(plan.turn*kPi/12);
            const bool tent=plan.kind==forge::play::CampKind::Tent;
            const float w=tent?.9f:1.5f,d=tent?1.2f:1.5f,tall=tent?1.1f:2.9f;
            for (int i=0;i<3;++i) for (int j=0;j<3;++j)
                flames.push_back({base+turn.rotate({w*(i-1)*.8f,tall*(.15f+.35f*((i+j)%3)),d*(j-1)*.8f}),tent?.95f:1.35f});
            top=base+up*(tall+.4f);
        }
        for (size_t k=0;k<flames.size();++k) {
            const float size=flames[k].second*(.45f+.55f*heat);
            float cell[4];
            const float seed=noise(uint32_t(k)+510);
            const bool tongue=seed>.52f;
            fxCell(tongue?kTorchFlame:kCampFlame,int(clock*(23+seed*9))+int(k)*13,cell);
            const float sway=.18f*std::sin(clock*2.6f+flames[k].first.y+seed*4)+.23f*(seed-.24f);
            const float opacity=(closeFire?.56f:.85f)*std::min(1.f,heat*1.9f)*(.55f+.74f*seed);
            if (r.has_fx_atlas()) r.flipbook(flames[k].first+up*(size*.68f),size*(tongue?.43f:.68f),size,cell,{1,.52f+.22f*seed,.24f},opacity,true,sway);
            else r.particle(flames[k].first+up*(size*.5f),size*.35f,size*.8f,{1,.42f,.08f},.55f*heat,true);
        }
        if (closeFire && r.has_fx_atlas()) {
            // Low smoke drifts off the burning surface before joining the upper plume.
            const bool trunk=b.on==BurnOn::Tree;
            const int n=trunk?17:9;
            for (int i=0;i<n;++i) {
                float cell[4];
                const float seed=noise(721+i);
                const float t=clock*(.23f+.1f*seed)+float(i)/n;
                const float u=t-std::floor(t);
                const auto anchor=trunk?lerp(rel(forge::play::metres(b.at)),top,seed*.86f):c;
                const float width=(trunk?1.55f:.86f)*(.47f+u);
                const auto pos=anchor+Vec3{u*(.45f+nature.windStrength)+seed-.5f,.34f+u*2.65f,.33f*std::sin(19*seed)};
                fxCell(kSmokeSheet,int(u*63),cell);
                r.flipbook(pos,width,width,cell,{.23f,.19f,.16f},.52f*heat*std::sin(kPi*u)*std::clamp(length(pos)-.75f,0.f,1.f),false,seed*5+u);
            }
        }
        emit(Spark,top,heat*1.6f);
        for (int k=0;k<(b.on==BurnOn::Tree?3:1);++k) emit(Smoke,top+up*(1.4f*k),heat*1.8f);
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
        int coverBudget=160;  // rays a frame to learn what is overhead; each cell is relearnt every 1.5 s
        rainUnderCover=0;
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
            for (const auto& [_,site]:session->state().camps)
                if (forge::play::sheltered_by(site,{world.x,world.y,world.z})) {inside=true; break;}
            if (inside) continue;
            if (world.y<coverTop(world.x,world.z,cam.position.y+16,coverBudget)) { ++rainUnderCover; continue; }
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
    cordage.begin();
    auto cable=[&](Vec3 a,Vec3 b,float rad,int mat) {
        if (mat==Trim) cordage.segment(a,b,rad);
        else if (length(b-a)>.0001f) cylinder(a,b,rad,mat);
    };
    auto tie=[&](Vec3 p,Vec3 out,Vec3 axis,float rad) {
        Cordage::knot([&](Vec3 a,Vec3 b,float thick){cordage.segment(a,b,thick);},p,out,axis,rad);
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
    if (field) poseHorses(game,cam,alpha);
    for (const auto& a:fauna.animals()) if (session->state().horses.contains(a.key) && session->state().waiting.contains(a.key)) {
        const auto& ties=session->state().hitched;
        const auto tied=ties.contains(a.key)?std::optional(ties.at(a.key)):hitchPoint(a.p,a.p);  // older records name no anchor
        const auto held=tied?session->tether(*tied):std::nullopt;
        if (held) leadRope(r,cam,a.key,here(held->p),Vec3(float(held->axis.x),float(held->axis.y),float(held->axis.z)),float(held->radius),
            [&](Vec3 p,Vec3 q,float rad){cable(p,q,rad,Trim);});
    }
    // Things fixed up by hand. A block hangs in a strop knotted round its beam or trunk: two cheeks with the
    // sheave between them. A load tied off at one hangs from it on its line. Torches stand in their holders.
    if (field) {
        fixtureArt(r,cam);
        const auto& s=session->state();
        for (const auto& [id,f]:s.fixtures) if (f.item==forge::play::item::Block) {
            const auto at=session->fixture_point(f);
            const auto host=session->tether(f.on);
            if (!at || !host) continue;
            const Vec3 p=here(*at),c=here(host->p);
            if (length(p)>80) continue;
            const Vec3 axis{float(host->axis.x),float(host->axis.y),float(host->axis.z)};
            Vec3 hang=length(p-c)>1e-4f?normalize(p-c):-up;
            Vec3 pin=f.on.on==forge::play::HitchOn::Tree?cross(up,hang):axis;
            pin=Vec3{pin.x,0,pin.z};
            pin=length(pin)>.3f?normalize(pin):Vec3{1,0,0};
            const Vec3 side=normalize(cross(up,pin));
            const Vec3 grip=f.on.on==forge::play::HitchOn::Tree?p-hang*.12f:c+hang*float(host->radius);
            tie(grip,hang,axis,.012f);
            cable(grip,p+up*.11f,.011f,Trim);
            cylinder(p+up*.075f,p+up*.11f,.012f,Boot);
            for (float k:{-1.f,1.f}) {
                Mat4 m;
                const Vec3 rows[4]={side,up,pin,p+pin*(k*.028f)};
                for (int j=0;j<4;++j) m.m[j][0]=rows[j].x,m.m[j][1]=rows[j].y,m.m[j][2]=rows[j].z;
                draw(cube,Beam,m,{.052f,.082f,.009f});
            }
            cylinder(p-pin*.019f,p+pin*.019f,.048f,Grain);
            cylinder(p-pin*.04f,p+pin*.04f,.008f,Boot);
            if (f.line) if (const auto load=s.logs.find(f.line); load!=s.logs.end()) {
                const auto a=metres(load->second.a),b=metres(load->second.b);
                const double len=std::max(.001,double(load->second.timber.length_mm));
                const Vec3 knot=here(a+(b-a)*std::clamp(f.knot_mm/len,0.,1.));
                cable(p+side*.048f,knot,.011f,Trim);
                loop(p+up*.05f,side*.03f,pin*.03f);
            }
        }
    }
    const auto lashes=session->lashings();
    std::map<uint32_t,std::pair<Vec3,Vec3>> knots;
    for (const auto& [id,n]:notches) {
        const auto* site=sim.site(id);
        const auto* tree=sim.record(id);
        if (!site || !tree || tree->state!=wood::TreeState::Standing) continue;
        const auto foot=Vec3(local(site->anchor.ecef)-cam.position);
        if (length(foot)>23.f) continue;
        const float progress=float(tree->contacts)/sim.rules().contacts_to_fell;
        const float width=.21f+.63f*progress;
        // Follow each facet around the stem. Leave an uneven lip of pale
        // sapwood on both sides of the dark opening left by the axe.
        for (int k=-7;k<=7;++k) {
            const float f=k/7.5f,angle=n.angle+width*f;
            const auto out=Vec3{std::cos(angle),0,std::sin(angle)};
            auto bark=[&](float dh){return foot+trunkFace(*site,n.height+dh,angle);};
            auto tangent=trunkFace(*site,n.height,angle+width/15)-trunkFace(*site,n.height,angle-width/15);
            auto turn=Quat::yaw(std::atan2(-tangent.z,tangent.x));
            const float lift=.005f*f+.002f*std::sin(k*23.f);
            const float wide=length(tangent)*.58f;
            const float h=(.015f+.044f*progress)*std::sqrt(1-f*f)*(.95f+.1f*std::cos(21.f*k));
            draw(cube,Sapwood,Mat4::trs(bark(lift)+out*.003f,turn,1),{wide,h,.004f});
            draw(cube,Dark,Mat4::trs(bark(lift-h*.19f)+out*.008f,turn,1),{wide,h*.31f,.003f});
        }
    }
    if (!nature.campRocks && field && !session->state().issued.contains(item::Rope) && length(bench-cam.position)<35)
        for (int j=0;j<4;++j) loop(Vec3(bench-cam.position)+Vec3{.86f,.8f,.14f+j*.022f},{.112f,0,0},{0,.174f,0});
    std::optional<int> turning;  // the twist of a piece that is swinging
    auto timber=[&](const wood::Timber& t,Vec3 a,Vec3 b,uint32_t id,bool branches,int paint) {
        float len=length(b-a);
        if (len<.001f || length(a)>180) return;
        Vec3 dir=(b-a)/len;
        Quat q=Quat::yaw(std::atan2(dir.x,dir.z))*Quat::axis_angle({1,0,0},std::acos(std::clamp(dir.y,-1.f,1.f)));
        if (turning) q=q*Quat::yaw(*turning*kPi/180);
        else if (auto jt=session->state().twists.find(id);jt!=session->state().twists.end())
            q=q*Quat::yaw(jt->second*kPi/180);
        else if ((build || view.job.what==wood::Do::Place) && id==placement.target)
            q=q*Quat::yaw(placement.mm[0]*kPi/180);
        float ra=t.a_mm*.0005f,rb=t.b_mm*.0005f;
        const bool plank=t.shape==wood::Shape::Sawn,quarter=t.shape==wood::Shape::QuarterRound;
        const bool split=quarter || t.shape==wood::Shape::HalfRound;
        if (branches) {
            NatureTile fallen;
            const unsigned model=unsigned(t.species)-1;
            const auto& dims=sim.site(t.tree)->dims;
            float scale=(dims.height_mm*.001f-.30f)/(model==1?14.f:11.f);
            float girth=std::clamp(ra/(scale*(model==1?.17f:.32f)),.48f,1.12f);
            const bool burnt=session->state().charred.contains(t.tree);  // Aaron, 16 December: a burnt tree stays burnt once felled
            fallen.plants.push_back({a,dir,scale,float(t.tree%6283)*.001f,model,0,girth,true,burnt});
            nature.draw(fallen,r,cam,cam.position);
            cylinder(a-dir*.018f,a+dir*.012f,ra*.98f,Cut);
        } else {
            const auto* piece=bole(r,id,t);
            auto m=Mat4::trs((a+b)*.5f,q,1);
            auto& materials=!plank && session->state().charred.contains(t.tree)?charSlots:
                            t.species==forge::eco::Species::Birch?birchSlots:woodSlots;
            place(piece,paint<0?materials:slots[paint],m,len*.5f+ra);
        }
        // Trace the sloping surface. Offset the chalk beside a started
        // slot so it never obliterates the dark edge of the cut.
        auto rail=[&](float turn,float offset,float end,int mat,float thick) {
            auto edge=[&](float u) {
                float radius=ra+(rb-ra)*u;
                float z=split?radius*.5f:std::sqrt(std::max(0.f,radius*radius-offset*offset));
                return a+(b-a)*u+(q*Quat::axis_angle({0,1,0},turn)).rotate({offset,0,-z-.003f});
            };
            cable(edge(0),edge(end),thick,mat);
        };
        bool begun=false;
        if (id && paint<0 && !branches) for (auto& m:session->state().marks) if (m.log==id) {
            const float done=m.done*.001f;
            if (m.cut==wood::Do::Sever || m.cut==wood::Do::Hew) {
                // Across built timber, at any angle. The saw leaves a slot, the axe a notch that narrows inward.
                if (m.at==cutMm) begun=true;
                const float u=float(m.at)/t.length_mm,radius=plank?ra:ra+(rb-ra)*u;
                const float hx=plank?ra:radius*(quarter?.5f:1),hz=plank?rb:split?radius*.5f:radius;
                const Vec3 ex=q.rotate({1,0,0}),ez=q.rotate({0,0,1}),mid=a+(b-a)*u;
                const bool post=std::abs(dir.y)>=.8f,flat=post || std::abs(ez.y)>=std::abs(ex.y);
                Vec3 out=flat?ez:ex;
                if (!post && out.y<0) out=-out;
                // A beam is cut from above, a post from two sides so that it shows wherever one stands.
                const float high=flat?hz:hx,wide=flat?hx:hz,depth=(post?1.f:2.f)*high*done;
                const bool axe=m.cut==wood::Do::Hew;
                const int layers=axe?9:1;
                auto slab=[&](float middle,float along,float half,float proud,int mat) {
                    const auto p=mid+out*(high-middle);
                    float w=wide;
                    if (!plank && !split) w=std::sqrt(std::max(0.f,radius*radius-(high-middle)*(high-middle)));
                    draw(cube,mat,Mat4::trs(p,q,1),flat?Vec3{w+proud,along,half}:Vec3{half,along,w+proud});
                };
                for (int sides=post?2:1;sides--;out=-out) {
                for (int i=0;i<layers;++i) {
                    const float half=depth*.5f/layers,middle=half*(2*i+1),open=axe?.034f*(1-float(i)/layers)+.004f:.0045f;
                    if (axe) slab(middle,open,half,.0025f,Sapwood);
                    slab(middle,axe?open*.42f:open,half,axe?.0035f:.0025f,Dark);
                }
                if (axe) draw(cube,Sapwood,Mat4::trs(mid+out*(high+.0005f),q,1),flat?Vec3{wide*.96f,.036f,.0022f}:Vec3{.0022f,.036f,wide*.96f});
                }
            } else if (m.cut==wood::Do::Saw) {  // the slot so far, from the top down
                if (m.at==cutMm) begun=true;
                const float u=float(m.at)/t.length_mm,radius=plank?ra:ra+(rb-ra)*u,high=plank?rb:split?radius*.5f:radius;
                const auto mid=a+(b-a)*u;
                if (!plank && !split) {   // as far round as the blade has gone down
                    const float open=std::acos(std::clamp(1.f-2.f*done,-1.f,1.f));
                    auto rim=[&](float w) {return mid+q.rotate(Vec3{std::sin(w),0,-std::cos(w)}*(radius+.003f));};
                    for (int i=0;i<16;++i) {
                        const auto p=rim(open*(i/8.f-1)),v=rim(open*((i+1)/8.f-1));
                        cable(p+dir*.006f,v+dir*.006f,.009f,Sapwood);
                        cable(p,v,.0075f,Dark);
                    }
                } else {
                    const float depth=2*high*done;
                    draw(cube,Dark,Mat4::trs(mid+Vec3{0,high-depth*.5f+.002f,0},q,1),
                        {radius*(quarter?.5f:1)+.002f,.005f,depth*.5f+.001f});
                }
            } else if (m.cut==wood::Do::Halve || m.cut==wood::Do::Mill || m.cut==wood::Do::Split) {
                const float turn=m.cut==wood::Do::Halve?-m.at*kPi/180:0;
                rail(turn,0,done,Dark,.006f);
                if (m.cut==wood::Do::Split) rail(kPi*.5f,0,done,Dark,.005f);
            }
        }
        if (id && id==cutId && !branches && !build && !rope.tied && !book &&
            (selection.held==Axe || selection.held==item::StoneAxe || selection.held==Saw)) {
            const int chalk=cutCheck.ok()?Chalk:Blocked;
            if (cutMode==CutMode::Across && cutMm) {  // a ring round the timber, open so that a begun cut shows
                const float u=float(cutMm)/t.length_mm,radius=plank?ra:ra+(rb-ra)*u;
                const auto mid=a+(b-a)*u+dir*(begun?(u>.5f?-.016f:.016f):0);
                if (!plank && !split) {
                    Vec3 p=mid+q.rotate({radius+.008f,0,0});
                    for (int i=1;i<=24;++i) {
                        const auto next=mid+q.rotate(Vec3{std::cos(i*kPi/12),0,std::sin(i*kPi/12)}*(radius+.008f));
                        cable(p,next,.0045f,chalk);
                        p=next;
                    }
                } else {
                    const float x=radius*(quarter?.5f:1)+.008f,z=(plank?rb:radius*.5f)+.008f;
                    auto p=mid+q.rotate({-x,0,z});
                    for (auto corner:{Vec3{x,0,z},Vec3{x,0,-z},Vec3{-x,0,-z},Vec3{-x,0,z}}) {
                        const auto next=mid+q.rotate(corner);
                        cable(p,next,.0045f,chalk);
                        p=next;
                    }
                }
            } else if (cutMode==CutMode::Halves || cutMode==CutMode::Billets) {
                float turn=split || cutMode==CutMode::Billets?0:-splitTurn*kPi/180;
                auto tilt=q*Quat::axis_angle({0,1,0},turn);
                for (float side:{0.f,kPi}) rail(turn+side,.011f,1,chalk,.004f);
                for (auto end:{a-dir*.005f,b+dir*.005f}) {
                    float r=(dot(end-a,dir)<0?ra:rb)*(split?.5f:1);
                    auto high=tilt.rotate({0,0,r});
                    cable(end-high,end+high,.004f,chalk);
                    if (cutMode==CutMode::Billets) {
                        auto wide=q.rotate({quarter?r:r*(split?2:1),0,0});
                        cable(end-wide,end+wide,.004f,chalk);
                    }
                }
                if (cutMode==CutMode::Billets) rail(kPi*.5f,0,1,chalk,.004f);
            } else {
                const bool beam=cutMode==CutMode::Beam;
                const float wide=beam?.05f:std::min(.064f,rb*(quarter?.25f:.48f));
                for (float s:{-1.f,1.f}) rail(0,s*wide,1,chalk,.0035f);
                for (auto end:{a-dir*.005f,b+dir*.005f}) {
                    const auto side=q.rotate({wide,0,0});
                    const auto high=q.rotate({0,0,beam?.05f:std::min(.09f,rb*(split?.37f:.62f))});
                    for (float s:{-1.f,1.f}) cable(end+side*s-high,end+side*s+high,.0035f,chalk);
                    int n=beam?1:std::max(1,int(length(high)*2/.026f));
                    for (int k=0;k<=n;++k) {
                        auto p=end+high*(2.f*k/n-1);
                        cable(p-side,p+side,.0035f,chalk);
                    }
                }
            }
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
                // Two points at each corner keep the sides flat and the bend tight.
                const float bend=std::min({thick*1.3f,x*.4f,(z+top)*.2f});
                const Vec3 corners[]={{-x,0,z},{x,0,z},{x,0,-top},{-x,0,-top}};
                Vec3 points[9];
                for (int k=0;k<4;++k) {
                    const auto c=corners[k],before=corners[(k+3)%4],after=corners[(k+1)%4];
                    points[k*2]=mid+q.rotate(c+normalize(before-c)*bend);
                    points[k*2+1]=mid+q.rotate(c+normalize(after-c)*bend);
                }
                points[8]=points[0];
                for (float shift:{-1.f,1.f}) for (int k=0;k<8;++k)
                    cable(points[k]+dir*(shift*thick),points[k+1]+dir*(shift*thick),thick,mat);
            }
            return mid+q.rotate({0,0,-high-.016f});
        };
        const float inset=std::min(.16f,.072f/len);
        if (id && paint<0 && !branches) {
            if (id==knotId) wrap(std::clamp(float(knotMm)/t.length_mm,inset*.3f,1-inset*.3f),Valid,.009f);
            if (id==joinId) wrap(std::clamp(float(joinMm)/t.length_mm,inset*.3f,1-inset*.3f),Valid,.009f);
            for (const auto& l:lashes) if (l.piece_a==id || l.piece_b==id) {
                auto knot=wrap(std::clamp(dot(here(l.piece_a==id?l.a:l.b)-a,dir)/len,inset,1-inset),Trim,.011f);
                (l.piece_a==id?knots[l.id].first:knots[l.id].second)=knot;
                tie(knot,q.rotate({0,0,-1}),dir,.0115f);
            }
        }
        if (rope.tied && rope.log==id && !rope.path.empty()) {
            const float at=std::clamp(float(rope.at),inset,1-inset);
            hitch=wrap(at,Trim,.012f,rope.stack);
            hitched=true;
            if (rope.stack>1) wrap(1-at,Trim,.012f,rope.stack);
            tie(hitch,q.rotate({0,0,-1}),dir,.013f);
        }
    };
    for (auto& [id,l]:session->state().logs) {
        if (l.where==wood::Where::Pack) continue;
        Vec3 a=here(metres(l.a)),b=here(metres(l.b));
        if (l.where==wood::Where::Shoulder) {
            if ((build && !book && !selection.open || view.job.what==wood::Do::Place) && id==placement.target) continue;
            // A short piece lies across both arms, a long one on the shoulder.
            auto rot=Quat::yaw(facing);
            const bool across=l.timber.length_mm<1300 && l.timber.shape!=wood::Shape::Sawn;
            auto mid=Vec3(feet-cam.position)+rot.rotate(across?Vec3{0,1.06f,-.30f-l.timber.a_mm*.0005f}:Vec3{.4f,1.47f,0});
            auto arm=rot.rotate(across?Vec3{l.timber.length_mm*.0005f,0,0}:Vec3{0,0,l.timber.length_mm*.0005f});
            a=mid-arm; b=mid+arm;
        }
        for (auto& [i,body]:moving) if (i==id) a=here(body.a),b=here(body.b);
        // Fed through the saw bench: the log rides on through the frame as the cut goes on.
        if (view.job.what==wood::Do::Mill && view.job.strokes && stroke.site.id && id==stroke.target)
            if (const auto it=session->state().camps.find(stroke.site.id);it!=session->state().camps.end()) {
                const float done=std::clamp((float(view.job.strokes-view.job.left)+std::clamp(float(view.job.progress),0.f,1.f))/float(view.job.strokes),0.f,1.f);
                const auto travel=Quat::yaw(it->second.plan.turn*kPi/12).rotate({0,0,-1})*(done*(l.timber.length_mm*.001f+.4f));
                a+=travel,b+=travel;
            }
        timber(l.timber,a,b,id,l.branches_cm3>0,-1);
    }
    for (const auto& l:lashes) {  // the turns between two pieces, hanging when there is slack
        const auto [from,to]=knots[l.id];
        const float sag=std::min(.3f,float(std::sqrt(l.slack_m*l.length*.3)));
        for (float y:{-.008f,.008f}) {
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
    for (auto& [id,m]:session->state().members) {
        int twist=0;
        if (const auto way=swinging(id,twist,alpha)) {
            turning=twist;
            timber(m.timber,here(metres(way->first)),here(metres(way->second)),id,false,-1);
            turning.reset();
        } else timber(m.timber,here(metres(m.a)),here(metres(m.b)),id,false,-1);
    }
    // Nails where they were driven, standing out by as much as is left of them.
    auto spike=[&](const wood::Solid& solid,const wood::Spike& k,int shaft,int top) {
        const auto face=here(solid.world({k.x*.001,k.y*.001,k.z*.001}));
        if (length(face)>24) return;
        const auto way=solid.x*(k.dx*.001)+solid.y*(k.dy*.001)+solid.z*(k.dz*.001);
        const Vec3 in=normalize(Vec3(float(way.x),float(way.y),float(way.z)));
        const auto head=face-in*((k.length-k.depth)*.001f+.0008f);
        cylinder(face+in*.004f,head,.0024f,shaft);
        cylinder(head,head-in*.0024f,.0062f,top);
    };
    for (const auto& [key,driven]:session->state().spikes) for (const auto& k:driven) {
        int twist=0;
        const auto& m=session->state().members.at(wood::head_piece(key,k));
        auto solid=standing(m);
        if (const auto way=swinging(m.id,twist,alpha)) solid=wood::solid_of(m.timber,metres(way->first),metres(way->second),twist);
        spike(solid,k,Dark,Dark);
    }
    if (nailOn && !build && !book && !selection.open && !view.job.request && session->state().members.contains(nailOn)) {
        if (nailReady && nailGhost) {
            auto k=*nailGhost;
            k.depth=std::max(0,k.depth-wood::kNailBlow);
            if (!k.depth) spike(standing(session->state().members.at(nailOn)),k,Valid,Valid);
        } else {
            const auto p=here(nailAt);
            const Vec3 out(float(nailNormal.x),float(nailNormal.y),float(nailNormal.z));
            cylinder(p,p+out*.002f,.007f,Invalid);
        }
    }
    // Show each separately paid joint at the closest points of its two member axes.
    const auto& members=session->state().members;
    if (jointPost && !book && !selection.open && members.contains(jointRail) && members.contains(jointPost)) {
        const auto& rail=members.at(jointRail);
        const auto& post=members.at(jointPost);
        auto a=metres(rail.a),b=metres(rail.b);
        double u,v;
        wood::segment_gap(a,b,metres(post.a),metres(post.b),u,v);
        auto p=here(a+(b-a)*u);
        auto axis=normalize(here(b)-here(a));
        auto across=std::abs(axis.y)<.9f?normalize(cross(axis,up)):Vec3{1,0,0};
        float radius=float(std::max(rail.timber.a_mm,rail.timber.b_mm)*.0005+.015);
        loop(p,across*radius,normalize(cross(axis,across))*radius,Valid,.006f);
    }
    for (const auto& [key,pair]:session->state().nails) {
        const auto& rail=members.at(uint32_t(key));
        const auto& post=members.at(uint32_t(key>>32));
        const auto a=metres(rail.a),b=metres(rail.b),c=metres(post.a),d=metres(post.b);
        double u,v;
        wood::segment_gap(a,b,c,d,u,v);
        auto p=here(a+(b-a)*u),q=here(c+(d-c)*v);
        if (length(p)>22) continue;
        const auto axis=normalize(here(b)-here(a));
        const auto normal=cross(axis,normalize(here(d)-here(c)));
        const auto out=length(p-q)>.001f?normalize(p-q):length(normal)>.001f?normalize(normal):up;
        for (int i=0;i<pair.used();++i) {
            const int depth=std::min(3,pair.hits-i*3);
            const auto face=here(a)+axis*(pair.at[i]*.001f)+out*float(wood::half_thickness(rail.timber));
            const auto head=face+out*(.001f+(3-depth)*.019f);
            cylinder(face-out*.006f,head,.0034f,Dark);
            cylinder(head,head+out*.004f,.009f,Dark);
            cylinder(head+out*.004f,head+out*.0048f,.0075f,Trim);
        }
    }
    for (auto& [id,links]:session->state().fastened) for (auto post:links) {
        if (!members.contains(id) || !members.contains(post)) continue;
        auto& m=members.at(id);
        auto& support=members.at(post);
        auto a=metres(m.a),b=metres(m.b),c=metres(support.a),d=metres(support.b);
        double u,v;
        wood::segment_gap(a,b,c,d,u,v);
        auto p=here(a+(b-a)*u),q=here(c+(d-c)*v);
        if (length(p)>22 || length(p-q)<.001f) continue;
        auto it=jointMaterials.find((uint64_t(post)<<32)|id);
        if (it==jointMaterials.end()) continue;
        auto outward=normalize(p-q),axis=normalize(here(b)-here(a));
        auto face=p+outward*float(wood::half_thickness(m.timber)+.003);
        for (float s:{-.022f,.022f}) {
            auto head=face+axis*s;
            if (it->second) cylinder(head-outward*.009f,head+outward*.003f,.009f,Dark);
            else loop((p+q)*.5f+axis*s,outward*(length(face-q)*.5f+.055f),normalize(here(d)-here(c))*.097f,Trim,.008f);
        }
    }
    if (layGhost.id && layGhost.id==view.shoulder && !build && !book && !selection.open)
        timber(layGhost.timber,here(metres(layGhost.a)),here(metres(layGhost.b)),layGhost.id,false,layBlocked?Invalid:Valid);
    if (stackGhost.id && stackGhost.id==view.shoulder && !build && !book && !selection.open)
        timber(stackGhost.timber,here(metres(stackGhost.a)),here(metres(stackGhost.b)),stackGhost.id,false,Valid);
    if ((build && !book && !selection.open) || view.job.what==wood::Do::Place) {
        auto it=session->state().logs.find(uint32_t(placement.target));
        if (it!=session->state().logs.end())
            timber(it->second.timber,here(metres(ghostWood.a)),here(metres(ghostWood.b)),it->first,false,view.job.what==wood::Do::Place?-1:blocked.empty()?Valid:Invalid);
    }
    if (build && railEnd && !book && !selection.open) {
        for (const auto& joint:ghostWood.joints) if (joint.on==wood::Holds::Member) {
            const auto p=here(joint.p);
            draw(ball,blocked.empty()?Brass:Invalid,Mat4::translation(p),{.046f,.046f,.046f});
            cylinder(p+up*.04f,p+up*.15f,.009f,Brass);
        }
    }
    // Draw the actor first so the lead and haul line get this frame's hand,
    // including the scaled first-person view and the final posed limbs.
    std::optional<Vec3> ropePalm;
    if (field && game.spawned()) drawField(r,cam,game,alpha,ropePalm);
    if (tow.id && session->state().buckets.contains(tow.id)) {  // the rope from the hand to the bucket's handle
        const bool large=session->state().large_buckets.contains(tow.id);
        const float lift=(large?.17f:.14f)*std::sin(tow.tip*kPi*.5f);
        const auto q=Quat::yaw(tow.yaw)*Quat::axis_angle({1,0,0},-tow.tip*kPi*.5f);
        const Vec3 handle=Vec3(DVec3{tow.at.x,tow.at.y,tow.at.z}-cam.position)+up*lift+q.rotate(up*(large?.57f:.43f));
        const Vec3 hand=ropePalm?*ropePalm:Vec3(feet-cam.position)+up*.95f;
        const float sag=std::max(0.f,2.4f-length(handle-hand))*.45f;
        Vec3 last=hand;
        for (int i=1;i<=10;++i) {
            const float t=i*.1f;
            const Vec3 next=lerp(hand,handle,t)-up*(sag*4*t*(1-t));
            cylinder(last,next,.006f,Linen);
            last=next;
        }
    }
    if (carried) {  // from the palm drawn just now, handle in the hand; before that frame, by the feet
        const bool large=session->state().large_buckets.contains(carried->id);
        const auto rot=Quat::yaw(bucketGripDrawn==now?bucketYaw:camera_yaw());
        const float pour=bucketMotion(bucketPour),dip=bucketMotion(bucketDip);
        const auto tilt=rot*Quat::axis_angle({1,0,0},-1.44f*pour-.54f*dip);
        // Rotate about the bail grip, keeping it locked to the animated hand.
        const float height=large?.565f:.42f;
        const Vec3 grip=bucketGripDrawn==now?Vec3(bucketGrip-cam.position):
            Vec3(feet-cam.position)+rot.rotate({.36f,.15f+height,-.38f});
        drawBucket(*carried,grip-tilt.rotate(up*height),tilt,pour>.55f);
    }
    // A torch's own fire, made here: the model is unlit. Tongues rise from the resin head, narrowing and
    // reddening as they go. Fire given off a moment ago stays where it was, so a carried torch trails its flame
    // back and up. The light (Expedition.cpp) pulses with the same flicker. Close to the eye (first person) the
    // soft glow round the flame stays small and faint, so it never hides the view (Aaron, third playtest).
    auto torchFlame=[&](Vec3 head,Vec3 drift,float clock) {
        const float flick=torchFlicker(clock);
        if (r.has_fx_atlas()) {  // two layers of real flame, leaning back as the torch moves
            // Aaron, 16 December: the flame left the torch when moving and looked tiny. The base stays on the resin
            // head, with a 38 cm outer flame.
            float cell[4];
            // Renderer::flipbook works about its centre. Translate by the
            // rotated half height so its lower midpoint stays exactly on the wick.
            const auto right=normalize(cross(cam.forward,cam.up));
            const auto vertical=cross(right,cam.forward);
            const float tilt=std::clamp(dot(right,drift)*.065f,-.40f,.40f);
            auto layer=[&](int phase,float width,float height,float angle,Vec3 color,float opacity) {
                fxCell(kTorchFlame,int(clock*30)+phase,cell);
                const auto along=right*std::sin(angle)+vertical*std::cos(angle);
                r.flipbook(head+along*height,width,height,cell,color,opacity,true,angle);
            };
            layer(0,.085f,.19f,tilt,{1,1,1},.95f);
            layer(29,.06f,.13f,tilt*.7f,{1,.8f,.6f},.65f);
        } else for (int i=0;i<26;++i) {
            const float a=i*2.39996f;
            const float n=.5f+.5f*std::sin(13.73f*i+8.7f);
            const float life=.30f+.12f*n;
            const float age=std::fmod(clock+life*i/26.f,life), u=age/life;
            Vec3 pos=head+Vec3{std::sin(a),0,std::cos(a)}*(.034f*(1-u)*(.4f+.6f*n))+
                     Vec3{0,(.50f+.34f*n)*(.78f+.44f*flick)*age,0}+drift*(.9f*age);
            pos.x+=.017f*u*std::sin(19*clock+2*a);
            pos.z+=.019f*u*std::cos(14*clock+a);
            const float size=.032f*(.75f+.5f*n)*(1.25f-u);
            const Vec3 hot=lerp(Vec3{1,.66f,.22f},Vec3{1,.19f,.012f},std::min(1.f,u*1.3f));
            r.particle(pos,size,size*2.5f,hot,.9f*(1-u)*std::min(1.f,u*8),true);
        }
        emit(Spark,head+Vec3{0,.05f,0},.25f,-1,drift);
        emit(Smoke,head+Vec3{0,.20f,0},.32f,-1,drift*.6f);
        const float near=std::clamp((length(head)-.6f)/1.4f,0.f,1.f);
        if (near>0) r.particle(head+Vec3{0,.08f,0},.09f,.11f,{1,.25f,.03f},.05f*near*(.75f+.5f*flick),true);
    };
    if (torchLit>=0 && torchDrawn==now) {  // drawn just above, so the flame sits on this frame's hand
        torchDrift=-Vec3(game.character().velocity());
        torchFlame(Vec3(torchHead-cam.position),torchDrift,seconds);
    }
    if (field) for (const auto& [id,f]:session->state().fixtures) if (f.item==forge::play::item::Torch && f.lit)
        if (const auto t=fixedTorch(f); t && length(t->head-cam.position)<60)
            torchFlame(Vec3(t->head-cam.position),Vec3{.10f,0,.04f}*nature.windStrength,seconds+float(id%97)*.37f);
    auto& rig=game.camera_rig();
    bool atHand=firstPerson && rig.mode()==CameraMode::Follow && (selection.held==item::Rope || rope.tied || fauna.led);
    auto arm=Quat::yaw(rig.yaw())*Quat::axis_angle({1,0,0},rig.pitch());
    auto grip=ropePalm.value_or(arm.rotate(Vec3{.315f,-.221f,-.565f}*.43f));
    if (fauna.led) {
        const auto start=ropePalm || atHand?grip:here({feet.x,feet.y+1.04,feet.z})+Quat::yaw(game.character().yaw()).rotate({.32f,0,-.24f});
        leadRope(r,cam,fauna.led,start,{},0,[&](Vec3 p,Vec3 q,float rad){cable(p,q,atHand?std::min(rad,.005f+.004f*length((p+q)*.5f-start)*4):rad,Trim);});
    }
    if (!field && !nature.campRocks && atHand && !rope.tied && !fauna.led) for (int j=0;j<4;++j)
        loop(grip+arm.rotate({0,-.043f,(j-1.5f)*.008f}),arm.rotate({.047f,0,0}),arm.rotate({0,.043f,0}));
    if (field && rope.path.size()>1) {  // the path the pull takes, then whatever slack there is lies where it can
        std::vector<DVec3> path;
        double size=0;
        for (auto p:rope.path) path.push_back({p.x,p.y,p.z});
        if (ropePalm || atHand) path.front()=cam.position+DVec3(grip);
        if ((pulley || blockLine) && path.size()>=3) {  // a fixed block is drawn with the other fixtures
            const auto block=Vec3(path[1]-cam.position);
            if (pulley) {
                cylinder(block+up*.057f,block+up*.171f,.023f,Beam);
                cylinder(block-Vec3{.06f,0,0},block+Vec3{.06f,0,0},.09f,Grain);
            }
            cable(Vec3(path.front()-cam.position),block,.012f,Trim);
            path.erase(path.begin());
            size=0;
        }
        if (hitched) path.back()=cam.position+DVec3(hitch);
        for (size_t i=1;i<path.size();++i) size+=length(path[i]-path[i-1]);
        const auto& line=hangRope(haulRope,(double(now)+alpha)/60.,path.front(),path.back(),size+std::max(0.,rope.slack_m),
                                  std::max(10.5,size*1.02),.0125,path);
        for (size_t i=1;i<line.size();++i) {
            const Vec3 a(line[i-1]-cam.position),b(line[i]-cam.position);
            cable(a,b,atHand?std::min(.011f,.005f+.004f*length((a+b)*.5f-grip)*4):.011f,Trim);
        }
    } else for (size_t i=1;i<rope.path.size();++i) {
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
            const auto pose=flightPose(tree,it->second,alpha);
            a=Vec3(pose.first-cam.position);
            dir=Vec3(pose.second);
        }
        NatureTile fallen;
        const unsigned model=unsigned(tree.species)-1;
        float s=len/(model==1?14.f:11.f);
        float girth=std::clamp(radius/(s*(model==1?.17f:.32f)),.48f,1.12f);
        fallen.plants.push_back({a,dir,s,float(id%6283)*.001f,model,0,girth,true});
        nature.draw(fallen,r,cam,cam.position);
        cylinder(a-dir*.018f,a+dir*.012f,radius*.98f,Cut);
    }
    auto house = [&](const Hut& h,int stage,Quat rot) {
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
        if (stage<2) return;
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
        if (stage<3) return;
        for (float s : {-1.f,1.f}) {
            plank({s*1.5f,1.06f,0},{.132f,.055f,.61f},Beam);
            for (int k=0;k<6;++k) plank({0,2.24f+.16f*k,s*1.50f},{1.5f-.243f*k,.081f,.065f},Grain);
            for (int j=0;j<15;++j)
                plank({s*.9f,2.76f,(j-7)*.244f},{1.10f,.067f,.121f},j%4 ? Slate:Beam,
                      Quat::axis_angle({0,0,1},-s*.55f));
        }
        plank({0,3.35f,0},{.12f,.075f,1.87f},Bark);
    };
    for (auto& h : huts) house(h,3,Quat::yaw(h.turn*kPi/4));
    auto campsite=[&](const wood::SitePlan& plan,int stage,bool preview,bool open,forge::play::ItemId cloth) {
        using Kind=wood::CampKind;
        const Vec3 base=here(metres(plan.at));
        if (length(base)>135 || !cam.frustum.sphere_visible(base,5)) return;
        const auto rot=Quat::yaw(plan.turn*kPi/12);
        auto at=[&](Vec3 v){return base+rot.rotate(v);};
        auto foot=[&](Vec3 v) {
            auto p=at(v);
            p.y=float(terrain.ground(cam.position.x+p.x,cam.position.z+p.z)-cam.position.y);
            return p;
        };
        const bool tent=plan.kind==Kind::Tent,chest=plan.kind==Kind::Chest,bench=plan.kind==Kind::Bench,tarp=plan.kind==Kind::Tarp;
        float w=tent?1.30f:chest?.50f:bench?.58f:tarp?1.47f:1.5f,d=tent?1.46f:chest?.29f:bench?1.28f:tarp?1.30f:1.5f;
        const int tint=preview?(campBlock.empty()?Valid:Invalid):Trim;
        if (preview || !stage) {
            for (float s:{-1.f,1.f}) {
                for (float z:{-d,d}) {
                    auto p=foot({s*w,0,z});
                    cylinder(p-up*.08f,p+up*.28f,.036f,preview?tint:Grain);
                    draw(ball,tint,Mat4::translation(p+up*.235f),{.043f,.042f,.043f});
                }
                for (auto along:{true,false}) {
                    auto lineAt=[&](float u){return foot(along?Vec3{s*w,0,d*u}:Vec3{w*u,0,s*d})+up*.08f;};
                    for (int i=0;i<10;++i) cable(lineAt(i*.2f-1),lineAt(i*.2f-.8f),.013f,tint);
                }
                if (preview && !tent) {
                    float h=chest?.56f:bench?.62f:tarp?1.95f:2.2f;
                    for (float z:{-d,d}) cylinder(at({s*w,0,z}),at({s*w,h,z}),.022f,tint);
                    cylinder(at({s*w,h,-d}),at({s*w,h,d}),.022f,tint);
                    cylinder(at({-w,h,s*d}),at({w,h,s*d}),.022f,tint);
                    if (bench) cylinder(at({s*.28f,0,-.86f}),at({s*.28f,1.9f,-.86f}),.022f,tint);  // the saw frame
                    if (!chest && !bench && !tarp) for (float z:{-d,d}) cylinder(at({s*w,h,z}),at({0,3.22f,z}),.025f,tint);
                }
                if (preview) cylinder(at({s*.28f,.15f,d}),at({0,.15f,d+.33f}),.028f,tint);
            }
            if (!preview || !tent) return;
        }
        if (tent) {
            const bool taut=stage==3;
            for (float s:{-1.f,1.f}) {
                const float z=s*1.32f;
                for (float x:{-1.f,1.f}) {
                    auto top=at({-.07f*x,2.04f,z+.032f*x});
                    cylinder(foot({x*1.09f,0,z})-up*.04f,top,.042f,preview?tint:Bark);
                    if (!preview) cylinder(top-up*.002f,top+up*.006f,.04f,Cut);
                }
                if (!preview) for (int j=0;j<4;++j)
                    loop(at({0,1.84f+.022f*j,z}),rot.rotate({.092f-j*.008f,0,0}),rot.rotate({0,0,.083f}),Trim,.0125f);
            }
            cylinder(at({0,1.93f,-1.59f}),at({0,1.93f,1.59f}),.051f,preview?tint:Bark);
            if (stage<2) return;
            if (taut) {
                // The bedroll: a canvas pad, a quilted wool bag on it, a linen pillow at the head (-z end).
                place(bedPad.get(),slots[Canvas],Mat4::trs(at({0,.006f,0}),rot,1),1.1f);
                place(bedBag.get(),slots[Scarf],Mat4::trs(at({0,.05f,.12f}),rot*Quat::yaw(.015f),1),.95f);
                place(bedPillow.get(),slots[Linen],Mat4::trs(at({0,.074f,-.79f}),rot*Quat::yaw(-.05f),1),.32f);
            }
            place((taut?flysheet:looseSheet).get(),slots[clothFinish(cloth)],Mat4::trs(base,rot,1),3.3f);
            for (float s:{-1.f,1.f}) {
                auto edge=[&](float u,float v){return at(clothPoint(s,u,v,taut));};
                for (int i=0;i<24;++i) {
                    float a=i/24.f,b=(i+1)/24.f;
                    cable(edge(1,a*2-1),edge(1,b*2-1),.013f,Trim);
                    for (float end:{-1.f,1.f}) cable(edge(a,end),edge(b,end),.015f,Trim);
                }
                for (float z:{-1.f,1.f}) {
                    Vec3 corner=edge(1,z);
                    draw(ball,Brass,Mat4::translation(corner),{.03f,.029f,.03f});
                    if (taut) {
                        Vec3 peg=foot({s*1.68f,0,z*1.71f});
                        auto top=peg+rot.rotate({.045f*s,.16f,.03f*z});
                        cylinder(peg-up*.04f,top,.027f,Grain);
                        auto loop=top-up*.064f;
                        cable(corner,loop,.009f,Trim);
                        for (float s1:{-.014f,0.f,.014f}) for (int k=0;k<8;++k) {
                            const float u=k*kPi/4,v=u+kPi/4;
                            cable(loop+Vec3{.033f*std::cos(u),s1,.033f*std::sin(u)},loop+Vec3{.033f*std::cos(v),s1,.033f*std::sin(v)},.0085f,Trim);
                        }
                    }
                }
            }
        } else if (chest) {
            if (!prop(r,"chest",base,rot)) draw(cube,Grain,Mat4::trs(at({0,.29f,0}),rot,1),{.49f,.29f,.27f});
        } else if (bench) {
            // The sash rides down through the log and back on each stroke of a cut made here.
            const bool sawing=view.job.what==wood::Do::Mill && view.job.strokes && stroke.site.id==plan.id;
            const float drop=sawing?.30f*std::sin(std::clamp(float(view.job.progress),0.f,1.f)*kPi):0.f;
            if (!prop(r,"bench",base,rot)) draw(cube,Grain,Mat4::trs(at({0,.31f,0}),rot,1),{.55f,.31f,1.28f});
            else prop(r,"bench-sash",base-up*drop,rot);
        } else if (tarp) {
            // Two poles carry the ridge rope across the open front. Each pole is guyed out along the ridge to a
            // peg, or tied off round a tree when one stands there. The back edge is pegged to the ground.
            place(tarpSheet.get(),slots[clothFinish(cloth)],Mat4::trs(base,rot,1),2.4f);
            for (int i=0;i<12;++i) cable(at(tarpPoint(i/6.f-1,0))+up*.012f,at(tarpPoint((i+1)/6.f-1,0))+up*.012f,.009f,Trim);
            for (float s:{-1.f,1.f}) {
                const auto top=at({s*1.47f,1.99f,-1.30f});
                cylinder(foot({s*1.47f,0,-1.30f})-up*.05f,top,.03f,Bark);
                cylinder(top-up*.002f,top+up*.006f,.028f,Cut);
                const auto out=at({s*2.45f,0,-1.78f});
                const auto trees=terrain.trunks(cam.position.x+out.x,cam.position.z+out.z,1.5);
                if (!trees.empty()) {
                    const auto& t=trees.front();
                    const float rad=float(t.radius)+.012f;
                    auto ring=here(t.foot)+up*1.62f;
                    auto toward=top-ring;
                    toward.y=0;
                    cable(top-up*.03f,ring+normalize(toward)*rad,.009f,Trim);
                    loop(ring,Vec3{rad,0,0},Vec3{0,0,rad},Trim,.009f);
                    loop(ring-up*.03f,Vec3{rad,0,0},Vec3{0,0,rad},Trim,.009f);
                } else {
                    const auto peg=foot({s*2.45f,0,-1.78f});
                    cylinder(peg-up*.04f,peg+up*.15f,.024f,Grain);
                    cable(top-up*.03f,peg+up*.12f,.009f,Trim);
                }
                for (float v:{0.f,1.f}) draw(ball,Brass,Mat4::translation(at(tarpPoint(s,v))),{.024f,.023f,.024f});
            }
            for (float x:{-1.f,-.33f,.33f,1.f}) {
                const auto edge=at(tarpPoint(x,1));
                const auto peg=foot({x*1.55f,0,1.55f});
                cylinder(peg-up*.04f,peg+up*.13f,.022f,Grain);
                cable(edge,peg+up*.10f,.008f,Trim);
            }
        } else {
            // All camps use the same fitted kit. Only the Niagara clearing
            // reserves extra ground for the covered porch. Cache by stage.
            const bool porch=plan.id==wood::kLandingCabin && stage==3;
            auto& shell=traveller->cabinParts[porch?3:stage-1];
            if (!shell) shell=r.create_mesh(cabin::Builder{}.build(stage,porch),"Log cabin");
            place(shell.get(),traveller->cabinWood,Mat4::trs(at({0,cabinSill,0}),rot,1),5.f);
            if (stage==3) {
                // The cot: four legs, two side rails and a deck of slats, the bedroll laid on it.
                const auto cot=[&](Vec3 v){return at(kCot+Vec3{0,cabinSill,0}+v);};
                for (float x:{-.40f,.40f}) for (float z:{-.98f,.98f}) draw(cube,Beam,Mat4::trs(cot({x,.17f,z}),rot,1),{.035f,.17f,.035f});
                for (float x:{-.41f,.41f}) draw(cube,Grain,Mat4::trs(cot({x,.30f,0}),rot,1),{.028f,.055f,1.02f});
                for (int i=0;i<9;++i) draw(cube,i%2?Sapwood:Grain,Mat4::trs(cot({0,.37f,-.9f+i*.225f}),rot,1),{.42f,.016f,.075f});
                place(bedPad.get(),slots[Canvas],Mat4::trs(cot({0,.39f,0}),rot,1),1.1f);
                place(bedBag.get(),slots[Scarf],Mat4::trs(cot({0,.42f,.10f}),rot*Quat::yaw(-.02f),1),.95f);
                place(bedPillow.get(),slots[Linen],Mat4::trs(cot({0,.445f,-.80f}),rot*Quat::yaw(.04f),1),.32f);
                auto& door=traveller->cabinParts[4];
                if (!door) door=r.create_mesh(cabin::Builder{}.door(),"Braced door");
                const auto hinge=at({-.50f,cabinSill,1.65f});
                const auto q=rot*Quat::yaw(open?-1.62f:0.f);
                place(door.get(),traveller->cabinWood,Mat4::trs(hinge,q,1),2.25f);
                for (float y:{.27f,1.73f}) {
                    const auto pivot=hinge+up*y;
                    cylinder(pivot-up*.101f,pivot+up*.101f,.026f,Beam);
                    draw(cube,Beam,Mat4::trs(pivot+rot.rotate({-.054f,-.034f,.018f}),rot,1),{.028f,.026f,.019f});
                    draw(cube,Beam,Mat4::trs(pivot+q.rotate({.018f,.034f,.012f}),q,1),{.008f,.019f,.019f});
                }
                if (porch && length(base)<58) {
                    auto deck=[&](float x,float y,float z){return at({x,cabinSill+y,z});};
                    // A sawn board for a rung, across the two rails at a and b, its face along the ladder
                    // (`along`, the way the rails run there), lashed to each rail.
                    auto plank=[&](Vec3 a,Vec3 b,Vec3 along,int i) {
                        const auto axis=normalize(b-a);
                        auto rise=normalize(along-axis*dot(along,axis));
                        if (length(rise)<.5f) rise=up;
                        const auto face=cross(axis,rise);
                        Mat4 m;
                        const Vec3 rows[4]={axis,rise,face,(a+b)*.5f};
                        for (int k=0;k<4;++k) m.m[k][0]=rows[k].x,m.m[k][1]=rows[k].y,m.m[k][2]=rows[k].z;
                        draw(cube,i%2?Grain:Sapwood,m,{length(b-a)*.5f+.072f,.045f,.011f});
                        for (int e=0;e<2;++e) {
                            const Vec3 p=e?b:a;
                            loop(p,rise*.052f,face*.017f,Trim,.008f);
                            loop(p+axis*(e?-.018f:.018f),rise*.052f,face*.017f,Trim,.008f);
                        }
                    };
                    if (winch()) {
                        // Aaron's winch hangs under the outrigger arms on two hanger boards. The drum, its gear
                        // and crank turn as one, the pinion against them, and the pawl clicks over the gear while
                        // the ladder winds up and is held clear while it pays out. The two rope rails wind side
                        // by side onto the barrel from their fixed ends, the rungs lying flat across it, and the
                        // free ladder runs over the outer base rail and hangs from there.
                        using L=Ladder;
                        constexpr float cx=L::axisX,cy=L::winchAxle,cz=L::drumZ,full=L::winchLength;
                        const float rolled=full*ladder.wound;
                        const auto turns=[](float along) {  // radians wound from the fixed ends to `along`
                            along=std::max(0.f,along);
                            return (std::sqrt(L::barrel*L::barrel+2*L::layer*along)-L::barrel)/L::layer;
                        };
                        const float spun=turns(rolled),outer=L::barrel+L::layer*spun;
                        const float lipY=L::lipY-cy,lipZ=L::lipZ,reach=std::hypot(lipY,lipZ);
                        const float leave=std::atan2(lipY,-lipZ)+std::acos(std::min(1.f,outer/reach));
                        const float span=std::sqrt(std::max(0.f,reach*reach-outer*outer));
                        const float free=std::max(0.f,full-rolled-span);
                        auto onDrum=[&](float x,float along) {
                            if (along<=rolled) {
                                const float a=leave+spun-turns(along),radius=L::barrel+L::layer*turns(along);
                                return deck(x,cy+radius*std::sin(a),cz-radius*std::cos(a));
                            }
                            const auto from=deck(x,cy+outer*std::sin(leave),cz-outer*std::cos(leave));
                            return lerp(from,deck(x,L::lipY,cz+lipZ),std::min(1.f,(along-rolled)/std::max(span,1e-4f)));
                        };
                        prop(r,"winch-frame",deck(L::winchX,L::frameY,L::frameZ),rot);
                        prop(r,"winch-drum",deck(L::winchX,cy,cz),rot*Quat::axis_angle({1,0,0},spun));
                        prop(r,"winch-pinion",deck(L::winchX,L::pinionY,L::pinionZ),rot*Quat::axis_angle({1,0,0},-spun*18/7));
                        const bool hoisting=ladder.raised && ladder.wound<1,paying=!ladder.raised && ladder.wound>0;
                        const float tooth=spun*18/(2*kPi);
                        const float lift=paying?.16f:hoisting?.10f*(tooth-std::floor(tooth)):0.f;
                        prop(r,"winch-pawl",deck(L::pawlX,L::pawlY,L::pawlZ),rot*Quat::axis_angle({1,0,0},lift));
                        // Hanger boards from the arms down each side frame, clear of the bearing and the crank.
                        draw(cube,Beam,Mat4::trs(deck(.974f,1.6766f,-3.3725f),rot,1),{.023f,.2634f,.0375f});
                        draw(cube,Beam,Mat4::trs(deck(-.2358f,1.6766f,-3.28f),rot,1),{.0222f,.2634f,.035f});
                        std::array<std::vector<Vec3>,2> rails;
                        for (int i=0;i<2;++i) {
                            const float x=cx+(i?.292f:-.292f);
                            Vec3 p=onDrum(x,0);
                            const int steps=std::max(1,int(48*rolled/full));
                            for (int j=1;j<=steps && rolled>.001f;++j) {
                                const auto q=onDrum(x,rolled*j/steps);
                                cable(p,q,.014f,Trim); p=q;
                            }
                            const auto lip=onDrum(x,rolled+span);
                            if (full-rolled>.001f) cable(p,onDrum(x,std::min(full,rolled+span)),.014f,Trim);
                            if (free>.12f) {
                                const auto& line=hangRope(0x4c4144440000ull+i,(double(now)+alpha)/60.,
                                    cam.position+DVec3(lip),cam.position+DVec3(lip-up*free),free+.003,2.,.013);
                                for (auto v:line) rails[i].emplace_back(v-cam.position);
                                for (size_t j=1;j<line.size();++j) cable(rails[i][j-1],rails[i][j],.014f,Trim);
                            } else if (free>.001f) cable(lip,lip-up*free,.014f,Trim);
                        }
                        auto railAt=[&](int side,float d) {
                            const auto& line=rails[side];
                            const float x=cx+(side?.292f:-.292f);
                            if (d<=rolled+span || line.size()<2) return d<=rolled+span?onDrum(x,d):onDrum(x,rolled+span)-up*(d-rolled-span);
                            const float u=(d-rolled-span)/free*float(line.size()-1);
                            const auto j=std::min(size_t(u),line.size()-2);
                            return lerp(line[j],line[j+1],u-float(j));
                        };
                        for (int i=0;i<L::winchRungs;++i) {
                            const float d=.121f+i*L::pitch;
                            plank(railAt(0,d),railAt(1,d),railAt(0,d)-railAt(0,d+.02f),i);
                        }
                    } else {
                    // The two rope rails wind onto opposite sides of one drum.
                    // Each rung stays on the rails, including on the second turn.
                    constexpr float cx=Ladder::axisX,cy=Ladder::axle,cz=Ladder::drumZ;
                    const float rolled=1.91f*ladder.wound;
                    const float angle=rolled/(.186f+.012f*rolled);
                    cylinder(deck(-.121f,cy,cz),deck(.871f,cy,cz),.129f,Beam);
                    for (float s:{-1.f,1.f}) {
                        const float x=cx+s*.47f;
                        cylinder(deck(x-.019f,cy,cz),deck(x+.019f,cy,cz),.277f,Grain);
                        const auto spin=Quat::axis_angle({1,0,0},angle);
                        draw(cube,Beam,Mat4::trs(deck(x+s*.031f,cy,cz),rot*spin,1),{.011f,.235f,.026f});
                    }
                    // Endless operating line, reachable from the ground and deck.
                    const float wheel=-.31f;
                    cylinder(deck(-.39f,cy,cz),deck(-.234f,cy,cz),.045f,Beam);
                    cylinder(deck(wheel-.035f,cy,cz),deck(wheel+.035f,cy,cz),.139f,Grain);
                    Vec3 prior{};
                    for (int j=0;j<=32;++j) {
                        const float t=kPi*j/16;
                        const auto p=deck(wheel,(j<=16?cy:.66f)+.153f*std::sin(t),cz-.153f*std::cos(t));
                        if (j) cable(prior,p,.012f,Trim);
                        if (j==16) {
                            const auto low=deck(wheel,.66f,cz+.153f);
                            cable(p,low,.012f,Trim);
                            prior=low;
                        } else prior=p;
                    }
                    cable(prior,deck(wheel,cy,cz-.153f),.012f,Trim);
                    const float free=std::max(0.f,1.91f-rolled);
                    const auto rail=[&](float x,float along) {
                        const float d=rolled-along;
                        const float a=std::max(0.f,d)/(.186f+.012f*std::max(0.f,d));
                        const float radius=.245f-.010f*a;
                        return deck(x,cy+radius*std::sin(a)+std::min(d,0.f),cz-radius*std::cos(a));
                    };
                    std::array<std::vector<Vec3>,2> rails;
                    for (int i=0;i<2;++i) {
                        const float x=cx+(i?.292f:-.292f);
                        Vec3 p=rail(x,0);
                        for (int j=1;j<=48 && rolled>.001f;++j) {
                            const auto q=rail(x,rolled*j/48);
                            cable(p,q,.014f,Trim); p=q;
                        }
                        if (free>.12f) {
                            const auto end=rail(x,1.91f);
                            const auto& line=hangRope(0x4c4144440000ull+i,(double(now)+alpha)/60.,
                                cam.position+DVec3(p),cam.position+DVec3(end),free+.003,2.,.013);
                            for (auto v:line) rails[i].emplace_back(v-cam.position);
                            for (size_t j=1;j<line.size();++j) cable(rails[i][j-1],rails[i][j],.014f,Trim);
                        } else if (free>.001f) cable(p,rail(x,1.91f),.014f,Trim);
                    }
                    for (int i=0;i<7;++i) {
                        const float d=.121f+i*Ladder::pitch;
                        auto end=[&](int side) {
                            const auto& line=rails[side];
                            if (d<=rolled || line.size()<2) return rail(cx+(side?.292f:-.292f),d);
                            const float u=(d-rolled)/free*float(line.size()-1);
                            const auto j=std::min(size_t(u),line.size()-2);
                            return lerp(line[j],line[j+1],u-float(j));
                        };
                        auto a=end(0),b=end(1);
                        plank(a,b,end(0)-rail(cx-.292f,d+.02f),i);
                    }
                    }
                }
            }
        }
    };
    for (const auto& [key,root]:session->state().crops) {
        const auto p=metres(root);
        if (std::hypot(p.x-feet.x,p.z-feet.z)>58) continue;
        const auto base=here(wood::on_ground(terrain,p.x,p.z));
        const auto yaw=float(key%6283)*.001f;
        NatureTile crop;
        for (int j=0;j<3;++j) {
            const float angle=yaw+2.09f*j;
            const auto rootAt=base+Quat::yaw(angle).rotate({.085f,0,0});
            crop.understory.push_back({rootAt,up,.51f+.064f*j,angle,8u});
        }
        nature.draw(crop,r,cam,cam.position);
        if (length(base)<18 && !prop(r,"potato",base,Quat::yaw(yaw),1.55f))
            draw(ball,Grain,Mat4::translation(base+up*.014f),{.05f,.034f,.043f});
    }
    for (const auto& [_,site]:session->state().camps) campsite(site.plan,site.stage,false,site.open,site.cloth);
    if (campMode && !book && !selection.open) campsite(proposal.site,0,true,false,proposal.item);

    cordage.draw(r,ropeSlots.empty()?slots[Trim]:ropeSlots);
    if (!game.spawned()) return;
    if (field) return;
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
