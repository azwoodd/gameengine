#include "app/Expedition.hpp"
#include "app/BowArt.hpp"
#include "app/FieldGlove.hpp"
#include "app/PalmRig.hpp"
#include "anim/SkinnedMesh.hpp"
#include "gameplay/Game.hpp"
#include "forge/geo/Hash.hpp"
#include "forge/gameplay/LandingCabin.hpp"
#include <algorithm>
#include <cmath>

namespace bm {
void Wardrobe::loadLooks() {
    for(auto& list:looks) list.clear();
    const auto book=catalogue()/"collection.json";
    if(!fs::exists(book)) { loadSurvival(); return; }
    try {
        auto data=TripJson::parse(read_file(book,262144));
        require(data.at("version")==1,"Outfit collection version");
        std::set<std::string> verified;
        auto check=[&](const std::string& hash) {
            require(hash.size()==64 && hash.find_first_not_of("0123456789abcdef")==std::string::npos,"Garment ID");
            if(verified.insert(hash).second) {
                auto bytes=read_file(catalogue()/(hash+".skm"),8000000);
                require(to_hex(sha256(bytes))==hash,"Garment digest");
                auto skin=parse_skm1(bytes);
                require(skin.joint_names.size()==17 && skin.base.material_slots.size()<=2,"Garment rig");
            }
        };
        for(int sex=0;sex<2;++sex) {
            const auto& entries=data.at(sex?"female":"male");
            require(entries.is_array() && entries.size()<=253,"Outfit count");
            for(const auto& row:entries) {
                Look l{row.at("name").get<std::string>(),row.at("upper").get<std::string>(),
                       row.at("skirt").get<std::string>(),row.at("suit").get<int>(),row.at("coat").get<int>(),
                       row.at("lower").get<int>(),row.at("weave").get<int>(),row.at("hat").get<int>()};
                require(row.at("slot")==3+looks[sex].size() && !l.title.empty() && l.title.size()<48 &&
                        unsigned(l.suit)<3 && unsigned(l.coat)<10 && unsigned(l.lower)<10 &&
                        unsigned(l.weave)<5 && unsigned(l.hat)<2,"Outfit row");
                check(l.upper);
                if(sex && l.suit!=1) check(l.skirt);
                else require(l.skirt.empty(),"Unexpected skirt");
                looks[sex].push_back(std::move(l));
            }
        }
    } catch(const std::exception& e) {
        BM_INFO("Skipping optional wardrobe: %s",e.what());
        for(auto& list:looks) list.clear();
    }
    loadSurvival();
}

// Survival looks follow the 72 pattern looks, so saved slots of those never move.
void Wardrobe::loadSurvival() {
    const auto book=catalogue()/"survival.json";
    if(!fs::exists(book)) return;
    std::vector<Look> found[2];
    try {
        auto data=TripJson::parse(read_file(book,262144));
        require(data.at("version")==1,"Survival wardrobe version");
        std::set<std::string> verified;
        auto check=[&](const std::string& hash,const char* ext) {
            require(hash.size()==64 && hash.find_first_not_of("0123456789abcdef")==std::string::npos,"Survival file ID");
            if(verified.insert(hash).second)
                require(to_hex(sha256(read_file(catalogue()/(hash+ext),8000000)))==hash,"Survival file digest");
        };
        for(int sex=0;sex<2;++sex) {
            const char* key=sex?"female":"male";
            if(!data.contains(key)) continue;
            for(const auto& row:data.at(key)) {
                Look l{row.at("name").get<std::string>(),"","",0,row.at("coat").get<int>(),row.at("lower").get<int>(),
                       row.at("weave").get<int>(),row.at("hat").get<int>()};
                l.starter=row.value("starter",false);
                for(const auto& g:row.at("garments")) {
                    Garment p{g.at("mesh").get<std::string>(),g.at("base").get<std::string>(),g.at("detail").get<std::string>(),
                              g.at("kind").get<int>(),g.value("loose",0)!=0};
                    require(unsigned(p.kind)<10,"Fabric kind");
                    check(p.mesh,".skm"); check(p.base,".rgba"); check(p.detail,".rgba");
                    l.garments.push_back(std::move(p));
                }
                require(!l.title.empty() && l.title.size()<48 && !l.garments.empty() && l.garments.size()<=8 &&
                        unsigned(l.coat)<10 && unsigned(l.lower)<10 && unsigned(l.weave)<5 && unsigned(l.hat)<2,"Survival row");
                found[sex].push_back(std::move(l));
            }
        }
        for(int sex=0;sex<2;++sex) for(auto& l:found[sex]) if(looks[sex].size()<250) looks[sex].push_back(std::move(l));
    } catch(const std::exception& e) {
        BM_INFO("Skipping survival wardrobe: %s",e.what());
    }
}

namespace {
Quat pitch(float a) { return Quat::axis_angle({1,0,0},a); }
Quat bank(float a) { return Quat::axis_angle({0,0,1},a); }
Mat4 bend(Vec3 p, Quat q) { return Mat4::translation(-p)*Mat4::trs(p,q,1); }
// The turn that takes a bone hanging straight down in the bind pose to point along `d`.
Quat hangAlong(Vec3 d) {
    d=normalize(d);
    const Vec3 down{0,-1,0};
    const Vec3 axis=cross(down,d);
    const float s=length(axis),c=dot(down,d);
    if (s<1e-5f) return c>0?Quat{}:Quat::axis_angle({1,0,0},kPi);
    return Quat::axis_angle(axis/s,std::atan2(s,c));
}

struct Figure {
    SkinnedMesh skin;
    PalmRig palms;
    std::shared_ptr<GpuMesh> mesh;
    std::shared_ptr<GpuMaterial> material;
    std::vector<const GpuMaterial*> slots;
    std::vector<MeshVertex> posed;
    std::vector<Mat4> pose;
    std::vector<Limb> limbs;
    float surface=0;
    // Loose cloth: per-vertex freedom (0 = follows the skin) and this frame's swing in model space.
    std::vector<float> loose;
    Vec3 swing{};
    float flutter=0,clock=0;

    void draw(Renderer& renderer, Mat4 m, bool shadow=true, GpuMesh* alternate=nullptr, bool animate=true) {
        auto* target=alternate?alternate:mesh.get();
        if (!pose.empty() && animate) {
            skin_vertices(skin,pose,posed);
            if (loose.size()==posed.size()) {
                // The hem trails the body and rides up a little as it swings, like a pendulum.
                const float lift=.8f*(swing.x*swing.x+swing.z*swing.z);
                for (size_t i=0;i<posed.size();++i) if (loose[i]>0) {
                    auto& v=posed[i];
                    const float a=loose[i];
                    const float f=flutter*std::sin(clock*8.3f+v.px*11.f+v.py*6.f+v.pz*9.f);
                    v.px+=a*(swing.x+f);
                    v.pz+=a*(swing.z+.7f*f);
                    v.py+=a*a*lift;
                }
            }
            renderer.update_mesh_vertices(*target,posed.data(),posed.size());
        }
        DrawInstance di;
        di.extra[3]=surface;
        di.mesh=target;
        di.materials=&slots;
        di.center=m.transform_point(skin.base.bounds.center());
        di.radius=skin.base.radius;
        di.visible=true;
        di.cast_shadow=shadow && length(di.center)<55.f;
        for (int i=0;i<3;++i) for (int j=0;j<4;++j) di.rows[4*i+j]=m.m[j][i];
        renderer.submit(di);
    }
};
} // namespace

namespace {
#include "app/People.inl"
}
struct Expedition::FieldArt {
    People people;
    FieldGlove glove;
    std::shared_ptr<GpuMesh> cropped;
    Figure survivor, gear[8], hawk, torch;
    bool hasTorch=false, hasHolder=false;
    // One per species, in order. Pivots are metres from the ground between the feet.
    std::vector<Figure> wildlife=std::vector<Figure>(forge::play::all_species().size());
    struct Rig {
        Vec3 neck,head,tail,hip[4],knee[4];
        float graze=.82f,dip=.37f,sway=.3f;  // how far the neck and then the face bend to feed
        float size=1,centre=.55f,lying=.16f;  // middle of the body standing, and lying on its side
        float probe=.32f,width=.14f;          // reach of its feet from the middle
        bool hop=false;
    };
    std::vector<Rig> rigs=std::vector<Rig>(forge::play::all_species().size());
    static Rig fieldRig(float scale) {
        Rig g;
        g.size=scale;
        g.neck=Vec3{0,.55f,-.19f}*scale; g.head=Vec3{0,.79f,-.31f}*scale; g.tail=Vec3{0,.48f,.31f}*scale;
        for (int j=0;j<4;++j) {
            const float side=j%2==0?-1.f:1.f;
            g.hip[j]=Vec3{side*.068f,.48f,j<2?-.18f:.25f}*scale;
            g.knee[j]=Vec3{side*.068f,.235f,j<2?-.18f:.31f}*scale;
        }
        return g;
    }
    std::vector<Mat4> gaits;
    // One halter point on the head's surface, skinned with the mesh around it.
    struct StrapPoint { Vec3 p; std::array<uint16_t,4> joints; std::array<float,4> weights; };
    std::vector<std::vector<StrapPoint>> halter;
    StrapPoint chin{};
    void fitHalter();
    // The saddle: the top of the back over the horse's centre, skinned with the coat there (fitSeat).
    StrapPoint seat{};
    bool seated=false;
    void fitSeat();
    struct Steed {
        std::vector<Mat4> pose,from;
        int gait=-1;
        double phase=0,seen=-1,changed=-1;
        float graze=0;
        Mat4 world;
        float yaw=0,slope=0,roll=0;   // as drawn this frame (the rider sits with them)
    };
    std::map<uint64_t,Steed> steeds;
    static Vec3 worn(const StrapPoint& s,const Steed& h) {
        Vec3 p{};
        for (int k=0;k<4;++k) if (s.weights[k]>0) p+=h.pose[s.joints[k]].transform_point(s.p)*s.weights[k];
        return h.world.transform_point(p);
    }
    struct Flight { DVec3 centre; float radius, speed, phase; };
    std::vector<Flight> flights;
    size_t originalFlights=0;
    int east=INT_MAX,south=INT_MAX;
    unsigned survey=0;
    std::array<std::shared_ptr<GpuMesh>,4> wingMeshes;
    std::array<std::shared_ptr<GpuMesh>,forge::play::Wildlife::capacity> poses;
    std::array<int,forge::play::Wildlife::capacity> kinds{};
    std::vector<std::shared_ptr<GpuMesh>> fallen=std::vector<std::shared_ptr<GpuMesh>>(forge::play::all_species().size());
    std::map<std::string,Figure> props; // stable slot addresses for deferred draws
};

// A rope halter cut from the horse's own head: a noseband above the nostrils, a strap behind the ears and
// under the throat, and a cheekpiece either side. Measured on the supplied mesh, so it fits whatever the
// converter scaled it to.
void Expedition::FieldArt::fitSeat() {
    // The highest coat vertex on the spine line within 0.2 m of the body's centre, mane excluded (as the halter).
    const auto& skin=wildlife[3].skin;
    const auto& v=skin.base.vertices;
    float best=-1e9f;
    uint32_t top=0;
    for (uint32_t i=0;i<v.size();++i)
        if (v[i].u<.75f && std::fabs(v[i].px)<.06f && std::fabs(v[i].pz)<.2f && v[i].py>best) best=v[i].py,top=i;
    seated=best>.5f;
    if (seated) seat=StrapPoint{Vec3{0,v[top].py,v[top].pz},skin.joints[top],skin.weights[top]};
}

void Expedition::FieldArt::fitHalter() {
    const auto& skin=wildlife[3].skin;
    const auto& v=skin.base.vertices;
    const auto& ix=skin.base.indices;
    auto at=[&](uint32_t i){return Vec3{v[i].px,v[i].py,v[i].pz};};
    std::vector<uint32_t> head;  // triangles of the coat about the head, without the mane
    for (size_t i=0;i+2<ix.size();i+=3) {
        bool keep=true;
        for (int j=0;j<3;++j) keep&=v[ix[i+j]].u<.75f && v[ix[i+j]].pz<-.95f && v[ix[i+j]].py>1.25f &&
            (skin.joints[ix[i+j]][0]<44 || skin.joints[ix[i+j]][0]>67);  // ears
        if (keep) head.push_back(uint32_t(i));
    }
    auto bind=[&](Vec3 p) {
        uint32_t near=0;
        float best=1e9f;
        for (auto t:head) for (int j=0;j<3;++j) {
            const auto d=at(ix[t+j])-p;
            if (dot(d,d)<best) best=dot(d,d),near=ix[t+j];
        }
        return StrapPoint{p,skin.joints[near],skin.weights[near]};
    };
    // The taut outline of the head where a plane cuts it.
    auto girdle=[&](Vec3 centre,Vec3 normal,float lift) {
        normal=normalize(normal);
        const Vec3 x{1,0,0},y=normalize(cross(normal,x));
        std::vector<std::pair<float,float>> cut,hull;
        for (auto t:head) for (int j=0;j<3;++j) {
            const auto a=at(ix[t+j])-centre,b=at(ix[t+(j+1)%3])-centre;
            const float da=dot(a,normal),db=dot(b,normal);
            if (da*db>=0) continue;
            const auto p=a+(b-a)*(da/(da-db));
            if (length(p)<.5f) cut.push_back({dot(p,x),dot(p,y)});
        }
        std::sort(cut.begin(),cut.end());
        for (int pass=0;pass<2;++pass) {
            const size_t base=hull.size();
            for (auto p:cut) {
                while (hull.size()>=base+2) {
                    auto a=hull[hull.size()-2],b=hull.back();
                    if ((b.first-a.first)*(p.second-a.second)-(b.second-a.second)*(p.first-a.first)>1e-9f) break;
                    hull.pop_back();
                }
                hull.push_back(p);
            }
            if (!hull.empty()) hull.pop_back();
            std::reverse(cut.begin(),cut.end());
        }
        std::vector<Vec3> ring;
        if (hull.size()<3) return ring;
        for (auto [a,b]:hull) {
            auto out=x*a+y*b;
            ring.push_back(centre+out+normalize(out)*lift);
        }
        ring.push_back(ring.front());
        float total=0;
        for (size_t i=1;i<ring.size();++i) total+=length(ring[i]-ring[i-1]);
        std::vector<Vec3> even{ring.front()};
        constexpr int count=26;
        float walked=0;
        size_t k=1;
        for (int i=1;i<count;++i) {
            const float want=total*i/count;
            while (k<ring.size() && walked+length(ring[k]-ring[k-1])<want) walked+=length(ring[k]-ring[k-1]),++k;
            if (k>=ring.size()) break;
            even.push_back(ring[k-1]+normalize(ring[k]-ring[k-1])*(want-walked));
        }
        even.push_back(ring.front());
        return even;
    };
    const auto nose=girdle({0,1.60f,-1.515f},{0,-1,-1},.007f);
    const auto crown=girdle({0,1.83f,-1.205f},{0,-.17f,-1},.007f);
    if (nose.empty() || crown.empty()) return;
    auto strap=[&](const std::vector<Vec3>& line) {
        auto& out=halter.emplace_back();
        for (auto p:line) out.push_back(bind(p));
    };
    strap(nose);
    strap(crown);
    auto level=[](const std::vector<Vec3>& ring,float side,float y) {
        Vec3 best=ring.front();
        float gap=1e9f;
        for (auto p:ring) if (p.x*side>.03f && std::abs(p.y-y)<gap) gap=std::abs(p.y-y),best=p;
        return best;
    };
    for (float side:{-1.f,1.f}) {
        const auto a=level(nose,side,1.60f),b=level(crown,side,1.86f);
        std::vector<Vec3> line;
        for (int i=0;i<=9;++i) {
            auto p=a+(b-a)*(i/9.f);
            // Over the cheekbone rather than through it.
            float out=p.x*side;
            if (i && i<9) for (auto t:head) {
                const auto q=at(ix[t]),r=at(ix[t+1]),s=at(ix[t+2]);
                const float d=(r.y-q.y)*(s.z-q.z)-(r.z-q.z)*(s.y-q.y);
                if (std::abs(d)<1e-9f) continue;
                const float u=((p.y-q.y)*(s.z-q.z)-(p.z-q.z)*(s.y-q.y))/d,w=((r.y-q.y)*(p.z-q.z)-(r.z-q.z)*(p.y-q.y))/d;
                if (u<0 || w<0 || u+w>1) continue;
                out=std::max(out,(q.x+(r.x-q.x)*u+(s.x-q.x)*w)*side+.006f);
            }
            p.x=out*side;
            line.push_back(p);
        }
        strap(line);
    }
    // The lead hangs from the lowest point of the noseband, under the chin.
    Vec3 low=nose.front();
    for (auto p:nose) if (p.y<low.y) low=p;
    chin=bind(low+Vec3{0,-.012f,0});
    BM_INFO("field: halter fitted, chin %.3f %.3f %.3f",low.x,low.y,low.z);
}

// The pack says how its picture of rope lies on one: see scripts/worldforge/rope_pack.py.
void Expedition::loadRope(Renderer& r) {
    const fs::path root="D:/WorldForge/assets/rope-v1";
    if (!fs::exists(root/"index.json")) return;
    const auto index=TripJson::parse(read_file(root/"index.json",8192));
    const auto file=read_file(root/"rope.asy",24000000);
    require(index.at("rope.asy")==to_hex(sha256(file)),"rope asset hash");
    uint32_t size[2];
    float lie[8];
    constexpr size_t head=8+sizeof(size)+sizeof(lie);
    require(file.size()>head && !std::memcmp(file.data(),"ASYROPE1",8),"rope header");
    std::memcpy(size,file.data()+8,sizeof(size));
    std::memcpy(lie,file.data()+8+sizeof(size),sizeof(lie));
    for (auto n:size) require(n>=64 && n<=2048 && !(n&(n-1)),"rope picture size");
    for (auto f:lie) require(std::isfinite(f) && std::abs(f)<=32,"rope lie");
    require(lie[0]>=3,"rope lay");
    DdsImage map;
    map.width=size[0]; map.height=size[1];
    size_t count=0;
    for (uint32_t w=size[0],h=size[1];;w=std::max(1u,w/2),h=std::max(1u,h/2)) {
        map.mips.push_back({w,h,count,size_t(4)*w*h,size_t(4)*w});
        count+=size_t(4)*w*h;
        if (w==1 && h==1) break;
    }
    require(file.size()==head+count*3,"rope picture chain");
    std::shared_ptr<GpuTexture> maps[3];
    for (int i=0;i<3;++i) {
        map.format=i?DxgiFormat::R8G8B8A8_UNORM:DxgiFormat::R8G8B8A8_UNORM_SRGB;
        map.data.assign(file.begin()+std::ptrdiff_t(head+count*i),file.begin()+std::ptrdiff_t(head+count*(i+1)));
        maps[i]=r.create_texture(map,"laid rope",0);
    }
    auto& c=cordage.cloth;
    c.lay=lie[0];
    for (int i=0;i<2;++i) c.origin[i]=lie[1+i],c.across[i]=lie[3+i],c.along[i]=lie[5+i];
    c.upright=lie[7]>.5f;
    MaterialDef mat;
    mat.roughness=1;
    ropeCloth=r.create_material(mat,maps[0],maps[1],maps[2]);
    ropeSlots={ropeCloth.get()};
    BM_INFO("field: laid rope loaded, %u x %u, lay %.1f",size[0],size[1],c.lay);
}

void Expedition::loadField(Renderer& r) {
    // The local pack never enters a landing's identity or its save journal.
    fs::path root="D:/WorldForge/assets/field-v1";
    if (!fs::exists(root/"index.json")) return;
    auto pack=std::make_shared<FieldArt>();
    auto index=TripJson::parse(read_file(root/"index.json",8192));
    auto bytes=[&](const std::string& path,size_t limit) {
        auto b=read_file(root/path,limit);
        require(index.at(path)==to_hex(sha256(b)),"field asset hash: "+path);
        return b;
    };
    auto load=[&](Figure& fig,const std::string& name,unsigned size,unsigned joints) {
        fig.skin=parse_skm1(bytes(name+".skm",12000000));
        require(fig.skin.joint_names.size()==joints && fig.skin.base.material_slots.size()==1,"field mesh layout");
        if (joints!=1) fig.pose.resize(joints),fig.limbs=fit_limbs(fig.skin);
        // The scanned haft swells to 68 mm. Fit the grip section to the glove
        // in local space, blending back into the original shoulders.
        if (name=="axe") for (auto& v:fig.skin.base.vertices) {
            float fit=.76f+.24f*std::clamp((v.py-.135f)*9.f,0.f,1.f);
            v.px=.013f+(v.px-.013f)*fit;
            v.pz=.008f+(v.pz-.008f)*fit;
        }
        fig.mesh=r.create_mesh(fig.skin.base,name.c_str(),joints!=1);
        DdsImage img;
        img.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
        img.width=img.height=size;
        size_t count=0;
        for (unsigned n=size;n;n/=2) {
            img.mips.push_back({n,n,count,4*n*n,4*n});
            count+=4*n*n;
        }
        img.data=bytes(name+".rgba",count);
        require(img.data.size()==count,"field mip chain");
        MaterialDef mat;
        mat.roughness=joints==1 ? .56f : .83f;
        fig.material=r.create_material(mat,r.create_texture(img,name.c_str(),0),nullptr,nullptr);
        fig.slots={fig.material.get()};
    };
    auto& people=pack->people;
    if(fs::exists(people.dir/"index.json")) {
        people.index=TripJson::parse(read_file(people.dir/"index.json",65536));
        people.loadDetails();
        pack->survivor.pose.resize(17);
        wardrobe.available=true;
    } else {
        load(pack->survivor,"survivor",2048,17);

        // Keep the intact bind mesh for bare hands. The second index buffer ends
        // inside the cuff and shares the survivor's gait and forearm skinning.
        auto& source=pack->survivor.skin;
        MeshData body=source.base;
        body.indices.clear();
        const auto& ix=source.base.indices;
        for (size_t i=0;i<ix.size();i+=3) {
            bool trim=false;
            for (int j=0;j<3;++j) {
                auto v=ix[i+j];
                auto bone=source.joints[v][0];
                if ((bone==10 || bone==9) && source.base.vertices[v].py<1.009f) trim=true;
            }
            if (!trim) body.indices.insert(body.indices.end(),{ix[i],ix[i+1],ix[i+2]});
        }
        body.lods[0].submeshes[0].count=unsigned(body.indices.size());
        pack->cropped=r.create_mesh(body,"Traveller in work gloves",true);
    }
    if(!wardrobe.available) pack->glove.make(r);
    bowArt=std::make_shared<BowArt>();
    bowArt->make(r,forge::play::arrows().front());
    if(people.details.contains("wood094.rgba")) {
        bowArt->grainColour=people.texture(r,"wood094",1024);
        bowArt->grainNormal=people.texture(r,"wood094_n",1024,true);
        bowArt->grainRough=people.texture(r,"wood094_orm",1024,true);
    }
    const char* names[]={"axe","saw","hammer","pick","knife","hoe","rake","chisel"};
    for (int i=0;i<8;++i) load(pack->gear[i],names[i],i==0?1024:512,1);
    load(pack->wildlife[0],"hind",1024,12);
    load(pack->wildlife[1],"fox",1024,12);
    DdsImage sheet;
    sheet.width=640; sheet.height=320;
    sheet.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
    sheet.data=bytes("gear.rgba",640*320*4);
    require(sheet.data.size()==640*320*4,"field icons");
    sheet.mips.push_back({640,320,0,640*320*4,640*4});
    gearIcons=r.create_ui_image(sheet,0,0);
    // Aaron's Tripo torch, converted by prop_pack.py. Without it a lit torch still lights and burns, undrawn.
    // props-v2 adds Aaron's forged torch holder beside the same torch.
    root=fs::exists("D:/WorldForge/assets/props-v2/index.json")?"D:/WorldForge/assets/props-v2":"D:/WorldForge/assets/props-v1";
    if (fs::exists(root/"index.json") && fs::exists(root/"torch.skm")) {
        index=TripJson::parse(read_file(root/"index.json",8192));
        load(pack->torch,"torch",512,1);
        pack->hasTorch=true;
        if (fs::exists(root/"holder.skm")) {
            load(pack->props["holder"],"holder",512,1);
            pack->hasHolder=true;
        }
    }
    root="D:/WorldForge/assets/wildlife-v1";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",8192));
        load(pack->wildlife[2],"wolf",1024,12);
    }
    root="D:/WorldForge/assets/range-v1";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",8192));
        load(pack->wildlife[3],"horse",1024,116);
        load(pack->wildlife[4],"bear",1024,12);
        pack->gaits.resize(440*116);
        auto data=bytes("horse.anim",pack->gaits.size()*sizeof(Mat4));
        require(data.size()==pack->gaits.size()*sizeof(Mat4),"horse gait data");
        std::memcpy(pack->gaits.data(),data.data(),data.size());
        fauna.range_pack=true;
        pack->fitHalter();
        pack->fitSeat();
    }
    for (auto [kind,scale]:{std::pair{0,1.51f},{1,.60f},{2,1.06f},{4,1.31f}}) pack->rigs[kind]=FieldArt::fieldRig(scale);
    auto& hind=pack->rigs[0];
    hind.graze=1.18f; hind.sway=.15f; hind.centre=.78f; hind.lying=.19f;
    pack->rigs[1].centre=.29f; pack->rigs[1].lying=.085f;
    // Only what lives around here is read: see scripts/worldforge/fauna_pack.py.
    root="D:/WorldForge/assets/fauna-v1";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",16384));
        const auto text=bytes("rig.json",65536);
        const auto rigs=TripJson::parse(text.begin(),text.end());
        auto point=[](const TripJson& v) { return Vec3{v.at(0).get<float>(),v.at(1).get<float>(),v.at(2).get<float>()}; };
        for (auto kind:fauna.natives) {
            const auto& s=forge::play::species(kind);
            if (int(kind)<5 || !rigs.contains(s.id)) continue;
            const auto& from=rigs.at(s.id);
            load(pack->wildlife[int(kind)],s.id,from.at("texture").get<unsigned>(),12);
            auto& g=pack->rigs[int(kind)];
            g.neck=point(from.at("neck")); g.head=point(from.at("head")); g.tail=point(from.at("tail"));
            for (int j=0;j<4;++j) g.hip[j]=point(from.at("hip").at(j)),g.knee[j]=point(from.at("knee").at(j));
            const float back=from.at("back"),belly=from.at("belly"),wide=float(s.rules.radius);
            g.graze=from.at("graze"); g.dip=from.at("dip"); g.hop=from.at("hop").get<int>()!=0;
            g.size=back*1.35f; g.centre=(back+belly)*.5f; g.lying=.42f*wide; g.sway=.2f;
            g.probe=std::clamp(.3f*from.at("length").get<float>(),.06f,.6f);
            g.width=std::clamp(.36f*wide,.03f,.25f);
        }
    }
    std::erase_if(fauna.natives,[&](auto kind){return !pack->wildlife[int(kind)].mesh;});
    for (size_t i=0;i<pack->wildlife.size();++i) if (i!=3 && pack->wildlife[i].mesh)
        pack->fallen[i]=r.create_mesh(pack->wildlife[i].skin.base,"Carcass");
    // Visual-only raptors use fixed territories, independent of the camera and
    // mammal census. Only use broad water with room to bank clear of the shore.
    root=northAmerica && fs::exists("D:/WorldForge/assets/eagle-v1/index.json")?
        "D:/WorldForge/assets/eagle-v1":"D:/WorldForge/assets/flight-v1";
    if (!coldLanding && std::abs(latitude)<62 && fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",8192));
        load(pack->hawk,"hawk",512,5);
        const size_t start=weatherSeed%std::max<size_t>(1,waterSources.size());
        double best=1e9;
        for (size_t i=0;i<waterSources.size();++i) {
            auto p=waterSources[(start+i)%waterSources.size()];
            const double distance=std::hypot(p.x,p.z);
            if (distance>=best || nature.basin(p.x,p.z).depth<1) continue;
            if (nature.basin(p.x+12,p.z).depth<1 || nature.basin(p.x-12,p.z).depth<1 ||
                nature.basin(p.x,p.z-12).depth<1 || nature.basin(p.x,p.z+12).depth<1) continue;
            best=distance;
            if (pack->flights.empty()) pack->flights.emplace_back();
            pack->flights.front().centre={p.x,0,p.z};
        }
        for (size_t i=0;i<waterSources.size() && pack->flights.size()<12;i+=37) {
            auto p=waterSources[(start+i)%waterSources.size()];
            if (nature.basin(p.x,p.z).depth<1) continue;
            bool clear=true;
            for (auto& f:pack->flights)
                if (std::hypot(f.centre.x-p.x,f.centre.z-p.z)<275) clear=false;
            if (clear) pack->flights.push_back({{p.x,0,p.z},0,0,0});
        }
        size_t id=0;
        for (auto& f:pack->flights) {
            auto hash=forge::mix64(weatherSeed+id++);
            f.radius=26.f+float(hash%20);
            f.speed=8.f+.01f*float((hash>>8)%380);
            f.phase=.001f*float((hash>>24)%6283);
            auto& p=f.centre;
            p.y=nature.basin(p.x,p.z).surface+10;
            for (int j=0;j<32;++j) {
                const double a=j*2.*kPi/32.;
                const double x=p.x+f.radius*std::cos(a), z=p.z+f.radius*std::sin(a);
                p.y=std::max(p.y,groundY(x,z)+(nature.basin(x,z).depth>0?8.:22.));
            }
            BM_INFO("flight centre %.2f %.2f %.2f radius %.2f speed %.2f phase %.3f",p.x,p.y,p.z,f.radius,f.speed,f.phase);
        }
    }
    root="D:/WorldForge/assets/food-v1";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",8192));
        load(pack->props["potato"],"potato",512,1);
        BM_INFO("field: textured potato cluster loaded");
    }
    root="D:/WorldForge/assets/camp-v1";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",16384));
        for (const auto& key:{"pebble","stone","iron","copper","coal","clay","lead","limestone","quartz",
                             "salt","sulphur","tin","zinc","coil","chest","door","wrap","flake","block","drill"}) {
            const std::string set=key;
            const int count=set=="pebble"?10:(set=="coil" || set=="chest" || set=="door" || set=="wrap" ||
                set=="block" || set=="drill" || set=="flake")?1:5;
            if (count==1) { load(pack->props[set],set,(set=="door" || set=="chest")?1024:512,1); continue; }
            // One shared texture per generation, one mesh per stone.
            std::shared_ptr<GpuMaterial> shared;
            for (int i=0;i<count;++i) {
                const auto name=set+std::to_string(i);
                auto& fig=pack->props[name];
                fig.skin=parse_skm1(bytes(name+".skm",2000000));
                require(fig.skin.joint_names.size()==1 && fig.skin.base.material_slots.size()==1,"stone layout");
                fig.mesh=r.create_mesh(fig.skin.base,name.c_str());
                if (!shared) {
                    DdsImage img;
                    img.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
                    img.width=img.height=1024;
                    size_t total=0;
                    for (unsigned n=1024;n;n/=2) {
                        img.mips.push_back({n,n,total,4*n*n,4*n}); total+=4*n*n;
                    }
                    img.data=bytes(set+".rgba",total);
                    require(img.data.size()==total,"stone atlas");
                    MaterialDef mat;
                    mat.roughness=.81f;
                    shared=r.create_material(mat,r.create_texture(img,key,0),nullptr,nullptr);
                }
                fig.material=shared;
                fig.slots={shared.get()};
            }
        }
        nature.campRocks=true;
        BM_INFO("field: %d camp meshes loaded",int(pack->props.size()));
    }
    root="D:/WorldForge/assets/shovel-v1";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",4096));
        load(pack->props["shovel"],"shovel",1024,1);
    }
    // Aaron's medium and large buckets (16 December), handles upright. The first bucket model stays as the fallback.
    root="D:/WorldForge/assets/buckets-v2";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",4096));
        load(pack->props["bucket"],"medium",1024,1);
        load(pack->props["bucket_large"],"large",1024,1);
        BM_INFO("field: medium and large buckets loaded");
    } else if (root="D:/WorldForge/assets/bucket-v1";fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",4096));
        load(pack->props["bucket"],"bucket",1024,1);
    }
    // Aaron's saw bench (15 December): the frame, and the sash that carries the blade up and down.
    root="D:/WorldForge/assets/bench-v1";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",4096));
        load(pack->props["bench"],"bench",2048,1);
        load(pack->props["bench-sash"],"bench-sash",1024,1);
        BM_INFO("field: saw bench loaded");
    }
    // Aaron's winch (16 December): frame, drum with its gear and crank, pinion and pawl, cut apart by
    // winch_split.py and packed by winch_pack.py in the cabin's axes. No texture: it takes the cabin's wood.
    root="D:/WorldForge/assets/winch-v2";
    if (fs::exists(root/"index.json")) {
        index=TripJson::parse(read_file(root/"index.json",4096));
        for (const char* name:{"winch-frame","winch-drum","winch-pinion","winch-pawl"}) {
            auto& fig=pack->props[name];
            fig.skin=parse_skm1(bytes(std::string(name)+".skm",6000000));
            require(fig.skin.joint_names.size()==1 && fig.skin.base.material_slots.size()<=2,"winch mesh layout");
            fig.mesh=r.create_mesh(fig.skin.base,name,false);
        }
        BM_INFO("field: winch loaded");
    }
    field=std::move(pack);
    BM_INFO("field: skinned survivor, 8 hand tools, hind and fox loaded");
}

// Side grain then end grain: the frame and pawl in the dark heartwood, the drum and pinion in the boards.
void Expedition::woodWinch(const std::vector<const GpuMaterial*>& wood) {
    if (!field || wood.size()<5) return;
    for (auto& [name,fig]:field->props) if (name.starts_with("winch-")) {
        const bool dark=name=="winch-frame" || name=="winch-pawl";
        fig.slots={wood[dark?3:1],wood[2]};
    }
}

bool Expedition::winch() const {
    if (!field) return false;
    const auto it=field->props.find("winch-drum");
    return it!=field->props.end() && !it->second.slots.empty();
}

// A torch fixed up stands in Aaron's forged holder (props-v2 holder.json): the back plate flat on the side of
// the tree, beam or log that faced the player, upright, its two rings holding the torch leaning a little out.
std::optional<Expedition::FixedTorch> Expedition::fixedTorch(const forge::play::Fixture& f) const {
    namespace play=forge::play;
    const auto t=session->tether(f.on);
    if (!t) return {};
    forge::DVec3 out=play::metres(f.on.at)-t->p;
    out=out-t->axis*forge::dot(out,t->axis);
    out.y=0;
    if (forge::length(out)<1e-3) out=play::flattened(forge::cross(t->axis,forge::DVec3{0,1,0}));
    if (forge::length(out)<1e-3) out={1,0,0};
    out=forge::normalize(out);
    auto plate=t->p+out*t->radius;
    if (f.on.on==play::HitchOn::Tree) {
        if (const auto point=session->fixture_point(f)) plate=*point-out*.12;
    } else if (f.on.on==play::HitchOn::Camp) {
        // Prior saves stored the flat collider hit. Keep their height and
        // move the backing out to the crown where it bridges two courses.
        const auto& plan=session->state().camps.at(uint32_t(f.on.id)).plan;
        const double signedDistance=forge::dot(plate-play::metres(plan.at),out);
        plate=plate+out*((signedDistance<0?-1.5:1.5)+.132-signedDistance);
    }
    FixedTorch ft;
    ft.holder=Quat::yaw(std::atan2(-float(out.z),float(out.x)));  // +X out from the wall
    ft.torch=ft.holder*Quat::axis_angle({0,0,1},-.1189f);         // the rings' line, 6.8 degrees out from upright
    const Vec3 axis=ft.torch.rotate({0,1,0});
    ft.plate=DVec3{plate.x,plate.y,plate.z};
    const auto foot=ft.plate+DVec3(ft.holder.rotate(Vec3{.1202f,-.1132f,-.0009f}));
    ft.grip=foot+DVec3(axis*.18f);
    ft.head=foot+DVec3(axis*.54f);
    return ft;
}

void Expedition::fixtureArt(Renderer& r,const Camera& cam) {
    if (!field || !session) return;
    for (const auto& [id,f]:session->state().fixtures) if (f.item==forge::play::item::Torch) {
        const auto t=fixedTorch(f);
        if (!t || length(t->plate-cam.position)>90) continue;
        prop(r,"holder",Vec3(t->plate-cam.position),t->holder);
        if (field->hasTorch) field->torch.draw(r,Mat4::trs(Vec3(t->grip-cam.position),t->torch,1));
    }
}

bool Expedition::prop(Renderer& r,const std::string& name,Vec3 p,Quat q,float scale) {
    if (!field) return false;
    auto it=field->props.find(name);
    if (it==field->props.end()) return false;
    it->second.draw(r,Mat4::trs(p,q,scale));
    return true;
}

// Follows the simulation: contact is drawn on the tick the stroke lands, whatever its length. Between two
// strokes the tool is drawn back from where it struck.
float Expedition::swingPhase(float alpha) const {
    const float since=float(now-landedTick)+alpha;
    const float recover=std::max(0.f,1.f-since/13.f);
    if (!view.job.strokes) return recover*recover;
    const float u=std::clamp(float(view.job.progress),0.f,1.f), back=.56f;
    if (u<back) {
        const float k=u/back;
        return recover*recover-(1-recover)*std::sin(k*kPi*.5f)*.55f;
    }
    const float k=(u-back)/(1-back);
    return -.55f+1.55f*k*k;
}

void Expedition::camera(Camera& cam,Game& game,float alpha) const {
    struct Look {  // whichever view is drawn is the one the player aims with
        const Expedition& e; Camera& c;
        ~Look() { e.eye=c.position; e.gaze=c.forward; }
    } look{*this,cam};
    if (status.collapsed && game.spawned()) {
        float k=std::min(1.f,downTicks/76.f);
        cam.position=feet+DVec3{0,1.63-1.36*k*k,0};
        cam.forward=(Quat::yaw(facing)*pitch(-.6f*k)).rotate({0,0,-1});
        return;
    }
    if (!firstPerson || !game.spawned() || game.possession()!=Possession::OnFoot) return;
    auto& c=game.character();
    const auto& rig=game.camera_rig();
    cam.position=lerp(c.previous_position(),c.position(),double(alpha))+DVec3{0,c.eye_height(),0};
    cam.forward=(Quat::yaw(rig.yaw())*pitch(rig.pitch())).rotate({0,0,-1});
}

double Expedition::floorAt(DVec3 p,double guess) const {
    RayHit hit;
    if (physics.raycast({p.x,guess+1.5,p.z},{0,-3.f,0},hit,false) && hit.normal.y>.50f &&
        hit.user!=treeTag && hit.user!=stumpTag && hit.user!=(0x4855ull<<48)) return hit.point.y;
    return guess;
}

void Expedition::surveyFarms() {
    namespace play=forge::play;
    if (biome=="Ice" || biome=="Desert") return;
    // One stable identity per 144 m square. Probe a few candidate clearings at
    // a time, always in the same order. Never clear a tree to fit a building.
    int budget=8;
    // The one furnished clearing is local to the Niagara pin. Look north first
    // so the front steps face the landing. Never move an existing discovery.
    if (play::niagara_landing(frame) && !session->state().camps.contains(play::kLandingCabin) &&
        std::hypot(feet.x,feet.z)<64 && terrain.ready(0,0,46)) {
        int& cursor=surveyed[uint64_t(play::kLandingCabin)<<3];
        for (int i=0;i<4 && cursor<360;++i) {
            const int n=cursor++;
            const double angle=(n%2?1:-1)*((n%36+1)/2)*forge::kPi/18.;
            const double radius=10+3*(n/36);
            const double x=std::round(std::sin(angle)*radius*4)*.25;
            const double z=-std::round(std::cos(angle)*radius*4)*.25;
            if (std::hypot(x-bench.x,z-bench.z)<6) continue;
            --budget;
            if (session->discover({x,0,z},play::kLandingCabin,false)) {
                syncCamp();
                BM_INFO("Niagara log cabin at %.2f, %.2f",x,z);
                return;
            }
        }
    }
    const int x0=int(std::round(feet.x/144)), z0=int(std::round(feet.z/144));
    for (int i=x0-1;i<=x0+1;++i) for (int j=z0-1;j<=z0+1;++j) {
        if (std::abs(i)>8 || std::abs(j)>8) continue;
        const uint32_t cell=uint32_t((i+8)*17+j+8);
        auto seed=forge::hash_combine(weatherSeed,cell+0x4641524d);
        const uint32_t id=0x80000000u | uint32_t(seed&0x7ffff800u) | (cell<<2);
        if (session->state().camps.contains(id)) continue;
        // Keep one landing-area clearing. Thin outlying cells without
        // relocating settlements already discovered in older saves.
        if (!(i==1 && j==0) && (i*i+j*j<16 || forge::mix64(seed)%91!=0)) continue;
        const double cx=i*144.+(i||j?0.:66.),cz=j*144.;
        if (std::hypot(cx-feet.x,cz-feet.z)>156 || !terrain.ready(cx,cz,40)) continue;
        int& index=surveyed[uint64_t(id)<<3];
        while (index<96 && budget>0) {
            auto key=forge::hash_combine(seed,index);
            const double x=std::round((cx+54*forge::hash01(key)-27)*4)*.25;
            const double z=std::round((cz+54*forge::hash01(forge::mix64(key))-27)*4)*.25;
            if (std::hypot(x-feet.x,z-feet.z)<32) { ++index; continue; }
            ++index;
            --budget;
            if (std::hypot(x,z)>boundary-12) continue;
            if (session->discover({x,0,z},id,index<=18 && seed%3!=0)) {
                syncCamp();
                return;
            }
        }
    }
    // Farther out, one to a square at most: something like a quarter of an hour's walk from one to the next in
    // good country, farther in poor. Each square has a few places it could be, and keeps the first that will do.
    constexpr double kApart=1150;
    const int fi=int(std::floor(feet.x/kApart)), fj=int(std::floor(feet.z/kApart));
    for (int i=fi-1;i<=fi+1;++i) for (int j=fj-1;j<=fj+1;++j) {
        const auto seed=forge::hash_combine(weatherSeed^0x5354454144ULL,(uint64_t(uint32_t(i))<<32)|uint32_t(j));
        const uint32_t id=0x80000000u|uint32_t(seed&0x7ffffffcu);
        if (session->state().camps.contains(id)) continue;
        for (int site=0;site<5;++site) {
            const auto place=forge::hash_combine(seed,site+1);
            const double cx=(i+.5+.64*(forge::hash01(place)-.5))*kApart;
            const double cz=(j+.5+.64*(forge::hash01(forge::mix64(place))-.5))*kApart;
            const double out=std::hypot(cx,cz),away=std::hypot(cx-feet.x,cz-feet.z);
            if (out<boundary+320 || out>play::kTravel-200 || away>190 || !terrain.ready(cx,cz,46)) continue;
            if (forge::hash01(forge::mix64(seed))>settled({cx,groundY(cx,cz),cz})) break;
            int& index=surveyed[(uint64_t(id)<<3)|unsigned(site)];
            while (index<72 && budget>0) {
                const auto key=forge::hash_combine(place,++index);
                --budget;
                const double x=std::round((cx+80*forge::hash01(key)-40)*4)*.25;
                const double z=std::round((cz+80*forge::hash01(forge::mix64(key))-40)*4)*.25;
                if (std::hypot(x-feet.x,z-feet.z)<42 || !session->discover({x,0,z},id,index<=24 && seed%3!=0)) continue;
                syncCamp();
                BM_INFO("settlement %08x at %.0f %.0f, %.0f m from the landing",id,x,z,std::hypot(x,z));
                return;
            }
        }
    }
}

// How likely people are to have settled here: the climate, and the height above the sea.
double Expedition::settled(DVec3 p) const {
    const double green=biome=="Temperate forest"?.95:biome=="Grassland"?.85:biome=="Savanna"?.75:biome=="Tundra"?.3:.65;
    const auto at=forge::ecef_to_geodetic(global({p.x,p.y,p.z}));
    const double high=at.h/std::max(900.,2600.-28*std::abs(at.lat)*180/forge::kPi);   // 1 is about the last farm below the tree line
    return green*std::clamp(1.5-high,.12,1.);
}

std::optional<forge::play::HitchKnot> Expedition::hitchPoint(forge::DVec3 horse,forge::DVec3 from) const {
    namespace play=forge::play;
    std::optional<play::HitchKnot> result;
    const auto chest=horse+forge::DVec3{0,1.15,0},hand=from+forge::DVec3{0,1.05,0};
    double best=2.9;
    auto consider=[&](play::HitchOn on,uint64_t id,double along,forge::DVec3 at,double radius) {
        const double gap=length(at-hand)-radius;
        if (gap<best && length(at-chest)<play::kLeadLength-.2)
            best=gap,result=play::HitchKnot{on,id,int32_t(std::lround(along*1000)),play::spot(at)};
    };
    for (auto& t:terrain.trunks(from.x,from.z,3.6))
        consider(play::HitchOn::Tree,t.key,1.15,t.foot+forge::DVec3{0,1.15,0},t.radius_at(1.15));
    auto piece=[&](play::HitchOn on,uint32_t id,const auto& l) {
        double u;
        const auto a=metres(l.a),b=metres(l.b);
        play::point_gap(hand,a,b,u);
        const double len=length(b-a);
        if (len<.3) return;
        u=std::clamp(u,.08/len,1-.08/len);
        const auto at=a+(b-a)*u;
        if (on==play::HitchOn::Log || at.y>from.y+.35)
            consider(on,id,std::min(u*len,l.timber.length_mm*.001),at,play::half_thickness(l.timber));
    };
    for (auto& [id,m]:session->state().members) if (!session->state().unsecured.contains(id)) piece(play::HitchOn::Member,id,m);
    for (auto& [id,l]:session->state().logs) if (l.where==play::Where::Ground && l.timber.length_mm>=900) piece(play::HitchOn::Log,id,l);
    return result;
}

void Expedition::landBlow(Game& game) {
    namespace play=forge::play;
    if (!blow.lands || now<blow.lands) return;
    const auto b=blow;
    blow={};
    const forge::DVec3 from{feet.x,feet.y,feet.z};
    const auto look=Quat::yaw(game.camera_rig().yaw()).rotate({0,0,-1});
    const bool axe=b.tool==Axe || b.tool==play::item::StoneAxe;
    for (const auto& a:fauna.animals()) if (a.key==b.target && a.health) {
        const auto to=a.p-from;
        if (length(to)>(axe?3.:2.4) || dot(to,forge::DVec3{look.x,0,look.z})<.3*play::flat_length(to)) { notify("It got clear"); return; }
        if (!fauna.hit(*session,b.target,b.tool,now,from)) return;
        hitTick=now;
        const auto nature=play::species(a.kind).nature;
        if (!a.health) {
            fallAnimations[a.key]={now,float(a.yaw)};
            notify("E   Gather meat with a knife");
        } else notify(nature==play::Nature::Hunter || nature==play::Nature::Bear?"Predator staggered":"Wounded    /    It will tire");
        return;
    }
}

// The lead in hand goes round whatever it meets, and it is as long as it is: past that the hand stays back.
void Expedition::followLead() {
    namespace play=forge::play;
    leadOver=-9;
    const play::Animal* horse=nullptr;
    for (const auto& a:fauna.animals()) if (a.key==fauna.led) horse=&a;
    if (!fauna.led || !horse) { leadLine.forget(); leadShown.forget(); return; }
    const auto chin=horse->p+forge::DVec3{-std::sin(horse->yaw)*1.1,1.2,-std::cos(horse->yaw)*1.1};
    leadLine.follow(terrain,chin,{feet.x,feet.y+1.04,feet.z},.35,.2);
    leadOver=leadLine.length()-play::kLeadLength;
    if (leadOver>1.6) {
        fauna.led=0;
        leadLine.forget();
        notify("The lead was pulled out of your hand");
    }
}

void Expedition::wildlife(Game& game) {
    namespace play=forge::play;
    landBlow(game);
    if (!fauna.water_depth) fauna.water_depth=[this](double x,double z){return basin(x,z).depth;};
    if (status.collapsed || swimming || (fauna.mounted && basin(feet.x,feet.z).depth>.95)) fauna.mounted=0;
    if (status.collapsed || fauna.mounted || selection.held!=forge::play::item::Rope) fauna.led=0;
    followLead();
    if (fauna.mounted) fauna.ride({feet.x,feet.y,feet.z},game.character().yaw(),game.character().horizontal_speed());
    if (!game.character().grounded() && fauna.animals().empty()) return;
    if (now%12==0) surveyFarms();
    if ((fauna.natives.empty() && session->state().companions.empty()) || now%6 || (field && !field->wildlife[2].mesh)) return;
    fauna.daylight=localHour()>6.2f && localHour()<19.8f;
    play::Disturbance d;
    d.person={feet.x,feet.y,feet.z};
    d.speed=game.character().horizontal_speed();
    d.crouched=game.character().posture()>.5f;
    d.blow=now-lastSwing<15 || now-lastHunt<15;
    d.strikes.swap(archer.strikes);
    if (selection.held==Hands && d.crouched && !d.blow && d.speed<.45 && !fauna.mounted &&
        !view.job.request && !view.shoulder && !selection.open && !book && !mapOpen &&
        session->state().companions.size()<2 && count(play::item::Meat)) {
        const auto facing=Quat::yaw(game.camera_rig().yaw()).rotate({0,0,-1});
        const forge::DVec3 forward{facing.x,0,facing.z};
        double best=7;
        for (const auto& a:fauna.animals()) {
            const auto offset=a.p-d.person;
            if (play::species(a.kind).nature!=play::Nature::Hunter || !a.health || session->state().companions.contains(a.key) ||
                length(offset)>=best || dot(offset,forward)<.75*play::flat_length(offset) ||
                terrain.blocked(d.person+forge::DVec3{0,.65,0},a.p+forge::DVec3{0,.65,0})) continue;
            d.offer=a.key;
            best=length(offset);
        }
    }
    for (const auto& [_,f]:session->state().fires) if (f.lit) d.fires.push_back(metres(f.at));
    if (torchLit>=0 && selection.held==forge::play::item::Torch) d.fires.push_back(d.person);  // a lit torch keeps them off too
    if (fauna.led) d.lead=leadLine.path();
    if (now%60==0) {
        const auto look=Quat::yaw(game.camera_rig().yaw()).rotate({0,0,-1});
        fauna.populate(terrain,session->state(),weatherSeed,d.person,{look.x,0,look.z},wildlifeRadius);
    }
    const auto friendsBefore=session->state().companions.size();
    if (fauna.advance(terrain,*session,now,d,status.collapsed)) {
        const auto& by=play::species(fauna.biter);
        const bool hunts=by.nature==play::Nature::Hunter || by.nature==play::Nature::Bear;
        injury=hunts?"Predator bite":format("%s attack",by.name);
        hurtTick=now;
        hurtFrom=fauna.biter_at;
        notify(injury+(hunts?"    /    Retreat to a lit fire":"    /    Back away and give it room"));
    }
    if (session->state().companions.size()<friendsBefore) notify("Your wolf was killed");
    for (auto& a:fauna.animals()) {
        if (!a.health) fallAnimations.try_emplace(a.key,now,float(a.yaw));
        else if (a.speed>2.5 && !session->state().unsecured.empty())
            session->nudge_frame(a.p+forge::DVec3{0,.65,0},.42);
    }
    std::erase_if(fallAnimations,[&](auto& p){return now-p.second.first>65;});
}

bool Expedition::wildKeys(unsigned& press,unsigned down,Game& game) {
    namespace play=forge::play;
    namespace item=play::item;
    if (fauna.mounted) {
        wildHint="Riding    /    Shift   Gallop    F   Dismount";
        if (press&takeKit) {
            const auto right=Quat::yaw(game.character().yaw()).rotate({1,0,0});
            for (double side:{1.2,-1.2,1.75,-1.75}) {
                auto p=feet+DVec3(right)*side;
                forge::DVec3 dst=play::on_ground(terrain,p.x,p.z);
                if (std::abs(dst.y-feet.y)>.48 || basin(dst.x,dst.z).depth>.4 ||
                    !terrain.trunks(p.x,p.z,.72).empty() ||
                    terrain.blocked({feet.x,feet.y+.8,feet.z},dst+forge::DVec3{0,.8,0})) continue;
                game.character().teleport({dst.x,dst.y+.06,dst.z});
                fauna.mounted=0;
                break;
            }
            if (fauna.mounted) notify("Find clear ground to dismount");
            press&=~takeKit;
        }
        return true;
    }
    if (book || mapOpen || selection.open || view.job.request || view.shoulder || view.rope.tied ||
        build || campMode || status.collapsed || cutting || (press&play::kBuild)) return false;
    const forge::DVec3 from{feet.x,feet.y,feet.z};
    const auto axis=Quat::yaw(game.camera_rig().yaw()).rotate({0,0,-1});
    const forge::DVec3 look{axis.x,0,axis.z};
    const auto tool=selection.held;
    const bool axe=tool==Axe || tool==item::StoneAxe;
    const bool armed=axe || tool==Knife || tool==item::StoneKnife;
    const play::Animal* target=nullptr;
    double best=axe?2.65:tool==Hands || tool==item::Rope?2.95:2.05;
    for (auto& a:fauna.animals()) {
        auto d=a.p-from;
        if (a.health && length(d)<best && (dot(d,look)>.57*play::flat_length(d) || length(d)<.72) &&
            !terrain.blocked(from+forge::DVec3{0,1,0},a.p+forge::DVec3{0,.55,0})) target=&a,best=length(d);
    }
    if (fauna.led && tool==item::Rope) {
        const auto& all=fauna.animals();
        auto horse=std::find_if(all.begin(),all.end(),[&](auto& a){return a.key==fauna.led;});
        if (horse==all.end() || press&(play::kInteract|play::kCraft|takeKit)) {
            fauna.led=0;
            press&=~(play::kInteract|play::kCraft|takeKit);
            notify("Horse lead released");
            return true;
        }
        // Walk the horse up first. The knot needs both ends of the lead in reach.
        const auto post=hitchPoint(horse->p,from);
        const bool close=length(horse->p-from)<=3.4;
        wildHint=!post?"Lead your horse to a tree or timber    E   Release":
            !close?"Let your horse catch up to hitch it    E   Release":
            post->on==play::HitchOn::Tree?"LMB   Hitch to this tree    E   Release":"LMB   Hitch to this timber    E   Release";
        if (press&play::kUse) {
            if (!post) notify("Stand beside a tree, a fence or a heavy log");
            else if (!close) notify("Your horse is too far away to hitch");
            else if (session->hitch(fauna.led,horse->p,*post)) fauna.led=0;
            else notify("Could not save hitch");
            press&=~play::kUse;
        }
        return true;
    }
    // Let a rope undo timber even with a companion standing behind it.
    if (tool==item::Rope && (press&play::kCraft)) return false;
    if (target && target->kind==play::AnimalKind::Horse) {
        const auto id=target->key;
        if (!session->state().horses.contains(id)) {
            wildHint="Empty hands    F   Offer a wild root to tame horse";
            if (tool==Hands && (press&takeKit)) {
                press&=~takeKit;
                if (fauna.feed(*session,id,from)) {
                    refreshPack();
                    markGoals(play::Do::TameHorse,{},status.clock.day);
                    notify("Horse tamed    /    F   Ride");
                } else notify("Bring a wild root    /    Two companions maximum");
            }
            return true;
        }
        const bool tied=session->state().waiting.contains(id);
        if (tool==item::Rope) {
            const auto anchor=tied?std::nullopt:hitchPoint(target->p,from);
            wildHint=tied?"LMB   Untie horse":anchor?"LMB   Hitch here    F   Lead horse":"LMB or F   Lead horse";
            if (!tied && ((press&takeKit) || (!anchor && (press&play::kUse)))) {
                fauna.led=id;
                press&=~takeKit;
            } else if (press&play::kUse) {
                if (tied) {
                    if (session->command_pet(id,target->p)) notify("Untied    /    F   Lead, or leave it to graze");
                    else notify("Could not save that");
                } else if (!session->hitch(id,target->p,*anchor)) notify("Could not save hitch");
            }
        } else {
            wildHint=tied?"9   Rope to untie horse":"F   Ride    /    9   Hitch near a tree or fence";
            if (!tied && (press&takeKit) && game.character().grounded()) {
                if (basin(target->p.x,target->p.z).depth>.95) {
                    notify("Wait for your horse to reach shallow water");
                    press&=~takeKit;
                    return true;
                }
                fauna.led=0;
                fauna.mounted=id;
                firstPerson=false;
                press&=~takeKit;
            }
        }
        return true;
    }
    if (!target && tool==Hands && count(item::Meat) && session->state().companions.size()<2) {
        for (const auto& a:fauna.animals()) {
            if (play::species(a.kind).nature!=play::Nature::Hunter || !a.health || session->state().companions.contains(a.key) ||
                length(a.p-from)>9 || dot(a.p-from,look)<.75*play::flat_length(a.p-from) ||
                terrain.blocked(from+forge::DVec3{0,.65,0},a.p+forge::DVec3{0,.65,0})) continue;
            wildHint=a.offer_until>now?"Stay crouched    /    F when close    /    Watch the pack":
                "Within 7 m    /    Crouch still facing one wolf with raw meat";
            break;
        }
    }
    if (target && play::species(target->kind).nature==play::Nature::Hunter) {
        if (session->state().companions.contains(target->key)) {
            wildHint=session->state().waiting.contains(target->key)?"LMB   Follow me":"LMB   Sit and stay";
            if ((press&play::kUse) && !session->command_pet(target->key,target->p)) notify("Could not save wolf command");
            return true;
        }
        if (tool==Hands && !count(item::Meat)) wildHint="Bring raw meat    /    Empty hands + F   Tame wolf";
        if (tool==Hands && count(item::Meat)) {
            wildHint="F   Offer raw meat to tame wolf";
            if (press&takeKit) {
                press&=~takeKit;
                if (fauna.feed(*session,target->key,from)) {
                    refreshPack();
                    markGoals(play::Do::Befriend,{},status.clock.day);
                    notify("Wolf tamed    /    It will follow you");
                } else notify("Bring raw meat    /    Up to two companions");
            }
            return true;
        }
    }
    if (target && armed && !(press&play::kInteract)) {
        const auto& kin=play::species(target->kind);
        wildHint=format("%s%s    /    LMB   Strike",kin.name,target->health<kin.health?"   wounded":"");
        if ((press|down)&play::kUse) {
            // It lands when the edge gets there, if the animal is still in front of it.
            if (now-lastHunt>=(axe?36:25)) lastWork=lastHunt=now,blow={target->key,now+10,tool};
            press&=~play::kUse;
            return true;
        }
    }
    play::Order order;
    best=2.1;
    auto consider=[&](play::Do what,uint64_t id,play::Spot at) {
        const auto d=metres(at)-from;
        if (length(d)>=best || (length(d)>.8 && dot(d,look)<.35*play::flat_length(d))) return;
        order.what=what;
        order.target=id;
        best=length(d);
    };
    for (auto& [key,v]:session->state().dead) if (!v.taken) consider(play::Do::Dress,key,v.at);
    for (auto& [key,pos]:session->state().crops) consider(play::Do::Harvest,key,pos);
    if (order.target && !target && !targetId) {
        auto check=session->preview(order);
        wildHint=!check.ok()?check.text:order.what==play::Do::Dress?"E   Gather meat    /    Knife":"E   Harvest root";
        if (press&play::kInteract) {
            press&=~play::kInteract;
            orders.push_back(order);
            return true;
        }
    }
    return false;
}

// Bodies and head positions for every horse in view, before anything that is tied to them is drawn.
void Expedition::poseHorses(Game& game,const Camera& cam,float alpha) {
    auto& art=*field;
    if (art.gaits.empty()) return;
    const double clock=(double(now)+alpha)/60.;
    const float between=(now%6+alpha)/6.f;
    for (const auto& a:fauna.animals()) {
        if (a.kind!=forge::play::AnimalKind::Horse || !a.health) continue;
        const bool ridden=a.key==fauna.mounted;
        auto& actor=game.character();
        const auto p=forge::play::lerp3(a.previous,a.p,between);
        const auto base=ridden?lerp(actor.previous_position(),actor.position(),double(alpha)):DVec3{p.x,p.y,p.z};
        if (length(base-cam.position)>100) continue;
        auto& h=art.steeds[a.key];
        const double dt=h.seen<0 || clock<h.seen?0:std::min(.12,clock-h.seen);
        h.seen=clock;
        // Keep a gait through small changes of speed. The clips stand still over the ground, so turn them
        // over at the rate their hooves need to stay planted.
        constexpr float enter[]={.15f,2.3f,5.f,7.5f};
        int gait=0;
        for (int i=0;i<4;++i) if (a.speed>enter[i]*(h.gait>i?.86:1.)) gait=i+1;
        if (gait!=h.gait) {
            if (h.gait>=0 && !h.pose.empty()) h.from=h.pose,h.changed=clock;
            h.gait=gait;
        }
        constexpr int first[]={0,200,260,320,380};
        // Median hoof travel in the lowest 30% of the baked gallop at 30 fps
        // is ~3 m/s. One 60-frame stride thus spans ~6 m, including at 13 m/s.
        constexpr double pace[]={1,1.12,1.74,2.33,3.0};
        const int start=gait?first[gait]:a.key%2?0:100,count=gait?60:100;
        h.phase+=dt*30*(gait?std::clamp(a.speed/pace[gait],.55,gait==4 ? 4.5 : 3.4):1.);
        const double frame=std::fmod(h.phase,double(count));
        const int f0=int(frame),f1=(f0+1)%count;
        const float mix=float(frame-f0);
        h.pose.resize(116);
        const Mat4 *m0=&art.gaits[(start+f0)*116],*m1=&art.gaits[(start+f1)*116];
        const float settle=h.changed<0?1.f:std::clamp(float((clock-h.changed)/.28),0.f,1.f);
        const float ease=settle*settle*(3-2*settle);
        auto blend=[](const Mat4& x,const Mat4& y,float t) {
            Mat4 out;
            for (int i=0;i<4;++i) for (int j=0;j<4;++j) out.m[i][j]=x.m[i][j]+(y.m[i][j]-x.m[i][j])*t;
            return out;
        };
        for (int j=0;j<116;++j) h.pose[j]=blend(m0[j],m1[j],mix);
        const float want=a.mood==forge::play::Mood::Graze && a.speed<.1 && a.key!=fauna.led && !ridden?1.f:0.f;
        h.graze+=std::clamp(want-h.graze,-float(dt)*.95f,float(dt)*.62f);
        if (h.graze>.001f) {  // the pack has no grazing clip: let the neck down joint by joint
            const float g=h.graze*h.graze*(3-2*h.graze),tug=.045f*g*float(std::sin(clock*4.1)*std::sin(clock*.83));
            struct Bend { int joint,last; Vec3 at; float angle; };
            constexpr Bend neck[]={{40,97,{0,1.302f,-.768f},-.95f},{41,97,{0,1.419f,-.943f},-.65f},
                                   {42,83,{0,1.633f,-1.092f},-.40f},{43,67,{0,1.918f,-1.19f},1.f}};
            for (const auto& n:neck) {
                const auto turn=bend(h.pose[n.joint].transform_point(n.at),pitch(n.angle*g+(n.joint==43?tug:0)));
                for (int j=n.joint;j<=n.last;++j) h.pose[j]=h.pose[j]*turn;
                h.pose[115]=h.pose[115]*turn;
            }
        }
        if (ease<1 && h.from.size()==116) for (int j=0;j<116;++j) h.pose[j]=blend(h.from[j],h.pose[j],ease);
        const float yaw=ridden?actor.previous_yaw()+wrap_angle(actor.yaw()-actor.previous_yaw())*alpha:
            float(a.previous_yaw)+wrap_angle(float(a.yaw-a.previous_yaw))*between;
        const auto q=Quat::yaw(yaw);
        const DVec3 f(q.rotate({0,0,-.72f})),s(q.rotate({.2f,0,0}));
        const float slope=std::clamp(float(std::atan2(floorAt(base+f,base.y)-floorAt(base-f,base.y),1.44)),-.43f,.43f);
        const float roll=std::clamp(float(std::atan2(floorAt(base+s,base.y)-floorAt(base-s,base.y),.4)),-.2f,.2f);
        h.world=Mat4::trs(Vec3(base-cam.position),q*pitch(slope)*bank(roll),1);
        h.yaw=yaw,h.slope=slope,h.roll=roll;
        if (length(base-cam.position)<45 || bowOut()) poseLimbs(a.key,art.wildlife[3].limbs,h.pose,h.world,cam.position,clock);
    }
    std::erase_if(art.steeds,[&](const auto& s){return clock-s.second.seen>5 || clock<s.second.seen;});
}

void Expedition::poseLimbs(uint64_t key,const std::vector<Limb>& limbs,const std::vector<Mat4>& pose,const Mat4& world,
                           DVec3 camera,double clock) {
    auto& out=living[key];
    out.limbs.clear();
    out.clock=clock;
    DVec3 lo{1e9,1e9,1e9},hi{-1e9,-1e9,-1e9};
    for (const auto& l:limbs) {
        if (size_t(l.joint)>=pose.size()) continue;
        const auto m=pose[size_t(l.joint)]*world;
        const auto a=camera+DVec3(m.transform_point(l.a)),b=camera+DVec3(m.transform_point(l.b));
        const auto axis=length(l.b-l.a)>1e-4f?normalize(l.b-l.a):Vec3{0,1,0};
        const auto side=normalize(cross(axis,std::abs(axis.x)<.8f?Vec3{1,0,0}:Vec3{0,1,0}));
        out.limbs.push_back({a,b,(a+b)*.5,l.ra,l.rb,length(b-a)*.5+std::max(l.ra,l.rb),
            normalize(m.transform_dir(axis)),normalize(m.transform_dir(side))});
        for (const auto& p:{a,b}) {
            lo={std::min(lo.x,p.x),std::min(lo.y,p.y),std::min(lo.z,p.z)};
            hi={std::max(hi.x,p.x),std::max(hi.y,p.y),std::max(hi.z,p.z)};
        }
    }
    out.centre=(lo+hi)*.5;
    out.reach=length(hi-lo)*.5+.4;
}

// One rope between two hands, knots or halters, hanging round whatever is in the way.
const std::vector<DVec3>& Expedition::hangRope(uint64_t key,double clock,DVec3 from,DVec3 to,double want,double most,double radius,
                                                const std::vector<DVec3>& path) {
    auto& rope=ropes[key];
    std::vector<const PosedLimb*> near;
    const auto middle=(from+to)*.5;
    for (const auto& [_,body]:living) {
        if (std::abs(clock-body.clock)>.4 || length(body.centre-middle)>body.reach+most*.5+.5) continue;
        for (const auto& l:body.limbs) near.push_back(&l);
    }
    // What holds an end is in the way of that end only in name: a hand, or the head inside a halter.
    auto holds=[](const PosedLimb& l,DVec3 p) {
        double s,t;
        const auto d=segment_gap(p,p,l.a,l.b,s,t);
        return length(d)<l.ra+(l.rb-l.ra)*t+.07;
    };
    constexpr uint64_t ground=0x5746ull<<48;  // the terrain has its own quicker test below
    const auto was=watchRopes?rope.drawn:std::vector<DVec3>{};
    const double before=rope.clock;
    rope.step(clock,from,to,want,most,radius,
        [&](double x,double z) {return terrain.ground(x,z);},
        [&](const DVec3& a,const DVec3& b,double r,DVec3& out) {
            bool hit=false;
            out={};
            if (rope.slips) return false;
            const auto mid=(a+b)*.5;
            const double half=length(b-a)*.5+r;
            for (const auto* l:near) {
                if (const auto apart=l->mid-mid;dot(apart,apart)>(l->reach+half)*(l->reach+half)) continue;
                double s,t;
                const auto d=segment_gap(a,b,l->a,l->b,s,t);
                const double size=length(d),thick=l->ra+(l->rb-l->ra)*t+r;
                if (size>=thick) continue;
                const auto at=a+(b-a)*s;
                if ((length(at-from)<.45 && holds(*l,from)) || (length(at-to)<.45 && holds(*l,to))) continue;
                const auto way=size>1e-5?d*(1/size):DVec3{0,1,0};
                const auto push=way*(thick-size);
                if (length(push)>length(out)) out=push;
                hit=true;
            }
            Vec3 solid;
            if (physics.push_out(a,b,float(r),solid,ground) && length(solid)>length(out)) out=DVec3(solid),hit=true;
            return hit;
        },path);
    if (watchRopes && was.size()>1 && clock>before && clock-before<.2 && !rope.laid) {
        // Where the rope is at evenly spaced parts of its length, now and a frame ago.
        auto along=[](const std::vector<DVec3>& line) {
            double total=0;
            for (size_t i=1;i<line.size();++i) total+=length(line[i]-line[i-1]);
            std::vector<DVec3> out;
            size_t k=1;
            double done=0;
            for (int i=0;i<=24;++i) {
                const double at=total*i/24;
                while (k+1<line.size() && done+length(line[k]-line[k-1])<at) done+=length(line[k]-line[k-1]),++k;
                const double size=length(line[k]-line[k-1]);
                out.push_back(line[k-1]+(line[k]-line[k-1])*(size>1e-9?std::clamp((at-done)/size,0.,1.):0));
            }
            return out;
        };
        const auto a=along(was),b=along(rope.drawn);
        for (size_t i=0;i<a.size();++i) rope.fastest=std::max(rope.fastest,length(b[i]-a[i])/(clock-before));
        for (size_t i=1;i<rope.drawn.size();++i) {
            const auto &p=rope.drawn[i-1],&q=rope.drawn[i];
            Vec3 way;
            if (std::min(length(p-from),length(q-to))>.5 && physics.push_out(p,q,.0125f,way,ground))
                rope.deepest=std::max(rope.deepest,double(length(way)));
        }
    }
    return rope.drawn;
}

// For checks: how long every rope in view lies, how deep it is in anything, and what it could meet.
nlohmann::json Expedition::ropeReport() const {
    watchRopes=true;
    auto out=nlohmann::json::object();
    out["trunks"]=nlohmann::json::array();
    for (const auto& t:terrain.trunks(feet.x,feet.z,9)) out["trunks"].push_back({t.foot.x,t.foot.z,t.radius_at(1)});
    out["lines"]=nlohmann::json::array();
    for (const auto& [key,rope]:ropes) {
        double size=0,solid=0,alive=0,ground=0;
        for (size_t i=1;i<rope.drawn.size();++i) {
            const auto &a=rope.drawn[i-1],&b=rope.drawn[i];
            size+=length(b-a);
            ground=std::max(ground,terrain.ground(b.x,b.z)-b.y);
            if (std::min(length(a-rope.p.front()),length(b-rope.p.back()))<.5) continue;
            Vec3 way;
            if (physics.push_out(a,b,.0125f,way,0x5746ull<<48)) solid=std::max(solid,double(length(way)));
            for (const auto& [_,body]:living) for (const auto& l:body.limbs) {
                double s,t;
                alive=std::max(alive,l.ra+(l.rb-l.ra)*t+.0125-length(segment_gap(a,b,l.a,l.b,s,t)));
            }
        }
        auto shape=nlohmann::json::array();
        for (size_t i=0;i<rope.drawn.size();i+=std::max<size_t>(1,rope.drawn.size()/16))
            shape.push_back({rope.drawn[i].x,rope.drawn[i].y,rope.drawn[i].z});
        out["lines"].push_back({{"key",key},{"length",size},{"solid_m",solid},{"alive_m",alive},{"ground_m",ground},
            {"deepest_m",std::exchange(rope.deepest,0.)},{"fastest_mps",std::exchange(rope.fastest,0.)},
            {"turned",rope.turned},{"slips",rope.slips},{"shape",shape},{"want",rope.length_now},{"from",{rope.p.front().x,rope.p.front().y,rope.p.front().z}},{"to",{rope.p.back().x,rope.p.back().y,rope.p.back().z}}});
    }
    return out;
}

void Expedition::leadRope(Renderer&,const Camera& cam,uint64_t horse,Vec3 to,Vec3 axis,float radius,
                          const std::function<void(Vec3,Vec3,float)>& cord) {
    if (!field) return;
    auto it=field->steeds.find(horse);
    if (it==field->steeds.end() || it->second.pose.empty() || field->halter.empty()) return;
    const auto& h=it->second;
    for (const auto& strap:field->halter) {
        auto p=FieldArt::worn(strap.front(),h);
        for (size_t i=1;i<strap.size();++i) {
            const auto q=FieldArt::worn(strap[i],h);
            cord(p,q,.0085f);
            p=q;
        }
    }
    const auto chin=FieldArt::worn(field->chin,h);
    Cordage::knot(cord,chin-Vec3{0,.006f,0},normalize(chin-FieldArt::worn(field->halter.front().front(),h)+Vec3{0,-.02f,.001f}),{0,1,0},.0075f);
    if (radius>0) {  // two turns round the post, leaving from the side that faces the horse
        axis=normalize(axis);
        auto side=chin-to;
        side-=axis*dot(side,axis);
        side=length(side)>.01f?normalize(side):normalize(cross(axis,Vec3{1,0,.3f}));
        const auto high=cross(axis,side);
        for (float shift:{-.013f,.013f}) {
            auto p=to+axis*shift+side*(radius+.012f);
            for (int i=1;i<=18;++i) {
                const float t=i*kPi/9;
                const auto q=to+axis*shift+(side*std::cos(t)+high*std::sin(t))*(radius+.012f);
                cord(p,q,.0125f);
                p=q;
            }
        }
        to+=side*(radius+.024f);
        Cordage::knot(cord,to-side*.004f,side,axis,.0125f);
    }
    // The handler gathers up most of the spare.
    if (length(to)<40 && length(chin)<40) {
        std::vector<DVec3> way{cam.position+DVec3(chin-Vec3{0,.02f,0})};
        const auto hand=cam.position+DVec3(to);
        if (horse==fauna.led && radius<=0) {
            leadShown.follow(terrain,{way[0].x,way[0].y,way[0].z},{hand.x,hand.y,hand.z},.12,.12);
            for (const auto& p:leadShown.pins) way.push_back({p.x,p.y,p.z});
        }
        way.push_back(hand);
        double span=0;
        for (size_t i=1;i<way.size();++i) span+=length(way[i]-way[i-1]);
        const double most=forge::play::kLeadLength+.4;
        const double want=std::max(span+.01,std::min(most,span+std::max(0.,forge::play::kLeadLength-span)*(radius>0?.55:.26)+.03));
        const auto& line=hangRope(horse,it->second.seen,way.front(),way.back(),want,std::max(most,span*1.02),.0125,way);
        for (size_t i=1;i<line.size();++i) cord(Vec3(line[i-1]-cam.position),Vec3(line[i]-cam.position),.0115f);
        return;
    }
    // Far off, the shape of a hanging rope is enough. It hangs lower the closer its ends come.
    const float span=length(to-chin),spare=std::max(0.f,float(forge::play::kLeadLength)-span)*(radius>0?.62f:.30f);
    const float sag=std::sqrt(.375f*std::max(.2f,span)*(spare+.015f));
    const float sway=.035f*std::min(1.f,spare)*std::sin(float(std::fmod(it->second.seen*1.9,2.*kPi)));
    const auto across=normalize(cross(to-chin+Vec3{0,0,.001f},Vec3{0,1,0}));
    auto floor=[&](Vec3 p) {return float(terrain.ground(p.x+cam.position.x,p.z+cam.position.z)-cam.position.y)+.013f;};
    auto prev=chin-Vec3{0,.02f,0};
    for (int i=1;i<=18;++i) {
        const float u=i/18.f,dip=4*u*(1-u);
        auto p=chin+(to-chin)*u-Vec3{0,sag*dip+.02f*(1-u),0}+across*(sway*dip);
        p.y=std::max(p.y,floor(p));
        cord(prev,p,.0115f);
        prev=p;
    }
}

void Expedition::drawField(Renderer& r,const Camera& cam,Game& game,float alpha,std::optional<Vec3>& ropePalm) {
    const float time=(float(now%36000)+alpha)/60;
    auto& art=*field;
    art.people.cloth.windStrength=nature.windStrength;
    art.people.cloth.windTime=nature.windTime;
    if (length(bench-cam.position)<60.) {
        if (!session->state().issued.contains(forge::play::item::Rope))
            prop(r,"coil",Vec3(bench-cam.position)+Vec3{1.04f,0,.21f},{},1.28f);
        // Bow and quiver stand at the end of it.
        const auto& bow=forge::play::bows().front();
        if (bowArt && lent(session->rules(),bow.id) && !session->state().issued.contains(bow.id)) {
            const auto post=Vec3(bench-cam.position)+Vec3{-1.02f,0,.20f};
            bowArt->bow(r,bow,bow.brace_m,Mat4::trs(post+Vec3{0,.875f,0},Quat::yaw(.6f)*bank(.07f),1),true);
            bowArt->quiver(r,Mat4::trs(post+Vec3{.17f,.60f,-.04f},Quat::yaw(.9f)*bank(.05f),1),forge::play::kSheaf,true);
        }
        for (int i=0;i<8;++i) {
            if (session->state().issued.contains(Axe+i)) continue;
            Vec3 anchor=Vec3(bench-cam.position)+Vec3{(i-3.5f)*.204f,.78f,.152f};
            art.gear[i].draw(r,Mat4::trs(anchor,Quat::yaw(.87f)*pitch(-.08f),1));
        }
    }
    for (const auto& [key,c]:session->state().dead) if (!c.taken) {
        const int kind=int(c.kind);
        auto p=metres(c.at);
        if (kind>=int(art.rigs.size())) continue;
        const float high=art.rigs[kind].lying;
        Vec3 pos(DVec3{p.x,p.y+high,p.z}-cam.position);
        if (!art.fallen[kind] || length(pos)>85 || !cam.frustum.sphere_visible(pos,2.f)) continue;
        float t=1, yaw=float(forge::hash01(key)*6.28);
        if (auto it=fallAnimations.find(key);it!=fallAnimations.end()) {
            t=std::min(1.f,(now-it->second.first+alpha)/33.f);
            yaw=it->second.second+wrap_angle(yaw-it->second.second)*t;
        }
        const float ease=t*t*(3-2*t),centre=art.rigs[kind].centre;
        auto q=Quat::yaw(yaw)*bank(kPi*.5f*ease);
        pos.y+=(centre-high)*(1-ease);
        auto m=Mat4::translation({0,-centre,0})*Mat4::trs(pos,q,1);
        art.wildlife[kind].draw(r,m,true,art.fallen[kind].get(),false);
    }
    // Stable territories beyond the landing. Candidate circles follow the survey,
    // with the same bird reappearing on the return trip. Never keep a global list.
    const int east=int(std::floor(feet.x/320)),south=int(std::floor(feet.z/320));
    const auto revision=nature.surveys->revision.load();
    if (art.hawk.mesh && (art.east!=east || art.south!=south || art.survey!=revision)) {
        if (art.east==INT_MAX) art.originalFlights=art.flights.size();
        art.flights.resize(art.originalFlights);
        art.east=east;art.south=south;art.survey=revision;
        for(int i=east-1;i<=east+1;++i) for(int j=south-1;j<=south+1;++j) {
            auto hash=forge::hash_combine(weatherSeed,(uint64_t(uint32_t(i))<<32)|uint32_t(j));
            double x=i*320.+80+double(hash%160),z=j*320.+80+double((hash>>8)%160);
            if(std::hypot(x,z)<boundary+260 || !nature.surveys->ready(x,z,66)) continue;
            auto h=nature.field(x,z);
            if(h[3]<91 && (h[0]<44 || (hash>>16)%3)) continue;
            float radius=30.f+float((hash>>24)%20);
            double y=groundY(x,z)+25;
            for(int k=0;k<24;++k) {
                auto a=k*forge::kPi/12;
                y=std::max(y,groundY(x+radius*std::cos(a),z+radius*std::sin(a))+24);
            }
            art.flights.push_back({{x,y,z},radius,8.f+.01f*float((hash>>32)%380),.001f*float((hash>>42)%6283)});
        }
    }
    if (!art.flights.empty() && localHour()>5.5f && localHour()<20.6f && sky().rain_pct<68) {
        size_t visible=0;
        for (const auto& f:art.flights) {
            // Phase follows simulation time across minute boundaries.
            const double seconds=(double(now)+alpha)/60.;
            const double a=f.phase+seconds*f.speed/f.radius;
            const float beat=float(std::fmod(seconds*2.45+f.phase,1.))*2*kPi;
            const float drift=float(std::sin(seconds*.78+f.phase));
            const float flap=std::clamp((drift-.12f)*2.f,0.f,1.f);
            const float rise=1.65f*float(std::sin(a*3))+.056f*flap*std::cos(beat);
            const auto pos=Vec3(f.centre+DVec3{f.radius*std::cos(a),rise,f.radius*std::sin(a)}-cam.position);
            if (length(pos)>235 || !cam.frustum.sphere_visible(pos,1.5f)) continue;
            if (visible==art.wingMeshes.size()) break;
            auto& mesh=art.wingMeshes[visible++];
            auto& bird=art.hawk;
            if (!mesh) mesh=r.create_mesh(bird.skin.base,"Flight",true);
            bird.pose[0]=Mat4::translation({});
            for (int side:{-1,1}) {
                const int wing=side<0?1:3;
                const float stroke=flap*.53f*std::sin(beat)-.11f;
                bird.pose[wing]=bend({side*.075f,0,0},bank(side*stroke));
                bird.pose[wing+1]=bend({side*.315f,.07f,0},bank(side*(flap*.32f*std::sin(beat-.82f)-.13f)))*bird.pose[wing];
            }
            const auto pose=Quat::yaw(kPi-float(std::fmod(a,2*kPi)))*pitch(-.27f+.11f*float(std::cos(3*a)))*bank(-.28f+.075f*drift);
            bird.draw(r,Mat4::trs(pos,pose,northAmerica?1.57f:1.f),false,mesh.get());
        }
    }
    const double clock=(double(now)+alpha)/60.;
    std::erase_if(living,[&](const auto& body){return std::abs(clock-body.second.clock)>1;});
    std::erase_if(ropes,[&](const auto& rope){return std::abs(clock-rope.second.clock)>1;});
    size_t slot=0;
    for (const auto& a:fauna.animals()) {
        if (!a.health || slot>=art.poses.size()) continue;
        const int i=int(a.kind);
        const auto& rig=art.rigs[i];
        const auto p=forge::play::lerp3(a.previous,a.p,(now%6+alpha)/6.);
        Vec3 pos(DVec3{p.x,p.y,p.z}-cam.position);
        if (!cam.frustum.sphere_visible(pos,2.3f) || length(pos)>(i<5?95.f:std::min(95.f,28.f+90.f*rig.size))) continue;
        auto& fig=art.wildlife[i];
        if (!fig.mesh) continue;
        // Deferred draws retain the vertex buffer. Sharing one would give the
        // whole pack the last animal's pose.
        // Reuse an idle buffer of matching topology when visibility order changes.
        if (art.poses[slot] && art.kinds[slot]!=i) {
            for (size_t j=slot+1;j<art.poses.size();++j) if (art.poses[j] && art.kinds[j]==i) {
                std::swap(art.poses[slot],art.poses[j]);
                std::swap(art.kinds[slot],art.kinds[j]);
                break;
            }
        }
        if (!art.poses[slot] || art.kinds[slot]!=i) {
            art.poses[slot]=r.create_mesh(fig.skin.base,"Wildlife pose",true);
            art.kinds[slot]=i;
        }
        auto& pose=fig.pose;
        const float scale=rig.size;
        // Each to its own beat, or a herd nods together.
        const float own=time+.0137f*float(a.key%4591);
        const auto& kin=forge::play::species(a.kind);
        const float hip=std::max(.02f,float(kin.rules.hip_m));
        const float fr=float(a.speed*a.speed)/(9.81f*hip);
        const float walk=std::min(1.f,std::sqrt(fr)*4.f);
        const float run=std::clamp((std::sqrt(fr)-.42f)/1.55f,0.f,1.f);
        const float stride=float(a.previous_stride+(a.stride-a.previous_stride)*(now%6+alpha)/6.);
        const bool alert=a.mood==forge::play::Mood::Flee || a.mood==forge::play::Mood::Pursue;
        float bob=.008f*std::sin(own*2.65f)+walk*(.018f+.02f*run)*std::sin(stride*2);
        const bool curled=kin.nature==forge::play::Nature::Small && !kin.hops && a.mood==forge::play::Mood::Alert;
        float graze=curled?.9f:(a.mood==forge::play::Mood::Feed || a.mood==forge::play::Mood::Graze)?(1-walk)*(.92f+.08f*std::sin(own*3)):0;
        // A bite or a butt is thrown with the whole neck. A hurt leg is spared, and the head comes down with the other.
        const float lunge=std::sin(kPi*std::clamp((float(now-a.struck)+alpha)/26.f,0.f,1.f));
        const float hurt=1-float(a.health)/kin.health;
        const int lame=int(a.key%4);
        const float recoil=now<a.stagger?std::sin(kPi*std::clamp((float(now-a.stagger+18)+alpha)/18.f,0.f,1.f)):0.f;
        bob-=hurt*walk*.06f*std::max(0.f,std::sin(stride+(lame==0||lame==3?0.f:kPi)));
        if (i==3) {
            auto it=art.steeds.find(a.key);
            if (it==art.steeds.end() || it->second.pose.size()!=116) continue;
            pose=it->second.pose;
            fig.draw(r,it->second.world,true,art.poses[slot++].get());
            continue;
        } else if (rig.hop) {
            // Off both hind feet together, the forefeet meeting the ground first. It covers the ground in the air.
            const float up=walk*std::max(0.f,std::sin(stride)), tilt=walk*.30f*std::cos(stride),tall=scale/1.35f;
            const float surge=-.8f*walk*std::cos(stride)/float(forge::play::steps_per_metre(kin,a.speed));
            const double face=a.previous_yaw+wrap_angle(float(a.yaw-a.previous_yaw))*(now%6+alpha)/6.;
            pos+=Vec3{-float(std::sin(face)),0,-float(std::cos(face))}*surge;
            // A slow hop lifts the body; flat out a hare stretches and gathers low over the ground rather than bouncing.
            // Aaron: hops "not as high". About 11 cm for a hare's slow hop, 4 cm flat out.
            pose[0]=bend({0,.45f*tall,0},pitch(tilt))*Mat4::translation({0,tall*(up*(.30f-.18f*run)+.006f*std::sin(own*4.4f)),0});
            pose[1]=bend(rig.neck,Quat::yaw(.18f*(1-walk)*std::sin(own*1.17f))*pitch(-graze*rig.graze-.5f*tilt))*pose[0];
            pose[2]=bend(rig.head,pitch(-graze*rig.dip-.3f*tilt+.06f*std::sin(own*5.3f)*(1-walk)))*pose[1];
            pose[3]=pose[0];
            for (int j=0;j<2;++j) {
                pose[4+2*j]=bend(rig.hip[j],pitch(-.9f*up+.5f*tilt))*pose[0];
                pose[5+2*j]=bend(rig.knee[j],pitch(-.5f*up))*pose[4+2*j];
            }
            for (int j=2;j<4;++j) pose[4+2*j]=pose[5+2*j]=bend(rig.hip[j],pitch((.5f+.3f*run)*up-tilt))*pose[0];
        } else {
        pose[0]=bend({0,0,rig.hip[2].z},pitch(.10f*recoil))*Mat4::translation({0,(bob-.03f*recoil)*scale,(.10f*recoil-.13f*lunge)*scale});
        pose[1]=bend(rig.neck,Quat::yaw(.18f*(1-lunge)*std::sin(own*1.17f))*pitch((alert?.075f:0)-graze*rig.graze-.34f*lunge+.30f*recoil))*pose[0];
        pose[2]=bend(rig.head,pitch(-graze*rig.dip+.052f*std::sin(own*3.1f)+.30f*lunge))*pose[1];
        pose[3]=bend(rig.tail,Quat::yaw(rig.sway*std::sin(own*3.1f))*pitch(-.16f*run))*pose[0];
        // stride is in radians; the physical distance of one cycle comes from
        // the same species rule as the simulation. During stance, feet travel
        // backwards at ground speed. Shorten contact before exceeding reach.
        const float cycle=2*kPi/float(forge::play::steps_per_metre(kin,a.speed));
        const float gallop=std::clamp((std::sqrt(fr)-1.05f)/1.15f,0.f,1.f);
        for (int j=0;j<4;++j) {
            const float leg=std::max(.02f,rig.hip[j].y);
            const float duty=std::min(.60f-.30f*run,1.28f*leg/cycle);
            const float diagonal=(j==0 || j==3 ? 0.f:.5f)+(j>=2?.035f:0.f);
            // Change from alternating diagonals to paired fore and hind beats.
            const float beat=j==0?0.f:j==1?.13f:j==2?.52f:.65f;
            const float u=stride/(2*kPi)+diagonal+(beat-diagonal)*gallop;
            const float phase=u-std::floor(u);
            const float recover=std::max(0.f,(phase-duty)/(1-duty));
            const float clearance=std::sin(kPi*recover);
            const float travel=cycle*duty*std::min(1.f,std::sqrt(fr)*12.f)*(j==lame?1-.6f*hurt:1.f);
            const float back=phase<duty ? phase/duty-.5f : .5f-recover*recover*(3-2*recover);
            const float swing=std::asin(std::clamp(-travel*back/leg,-.68f,.68f));
            const float lift=walk*clearance*(.48f+.61f*run);
            pose[4+2*j]=bend(rig.hip[j],pitch(swing+lift*.46f));
            auto lower=bend(rig.knee[j],pitch(-lift))*pose[4+2*j];
            // Seat the sole under the knee, leaving the shoulder attached.
            // Cap the correction on very short and unusually proportioned rigs.
            const Vec3 foot{rig.knee[j].x,0,rig.knee[j].z};
            Vec3 correction=foot+Vec3{0,leg*(.105f+.15f*run)*walk*clearance,travel*back}-lower.transform_point(foot);
            const float limit=.23f*leg;
            if (length(correction)>limit) correction=normalize(correction)*limit;
            pose[5+2*j]=lower*Mat4::translation(correction);
        }
        if (session->state().waiting.contains(a.key)) {  // sat
            auto middle=[](Vec3 p) { p.x=0; return p; };
            const Vec3 fore=i==2?Vec3{0,.5f,-.23f}:middle(rig.hip[0]),aft=i==2?Vec3{0,.5f,.26f}:middle(rig.hip[2]);
            const Vec3 hock=i==2?Vec3{0,.25f,.28f}:middle(rig.knee[2]);
            pose[0]=pose[0]*bend(fore,pitch(.49f));
            pose[3]=pose[3]*pose[0];
            for (int j:{8,10}) {
                pose[j]=bend(aft,pitch(1.12f))*pose[0];
                pose[j+1]=bend(hock,pitch(-1.97f))*pose[j];
            }
        }
        }
        const auto q=Quat::yaw(float(a.previous_yaw)+wrap_angle(float(a.yaw-a.previous_yaw))*(now%6+alpha)/6.f);
        const DVec3 f(q.rotate({0,0,-rig.probe})),s(q.rotate({rig.width,0,0})),base{p.x,p.y,p.z};
        const float slope=std::clamp(float(std::atan2(floorAt(base+f,p.y)-floorAt(base-f,p.y),2*rig.probe)),-.43f,.43f);
        const float roll=std::clamp(float(std::atan2(floorAt(base+s,p.y)-floorAt(base-s,p.y),2*rig.width)),-.29f,.29f);
        const auto stands=Mat4::trs(pos,q*pitch(slope)*bank(roll),1);
        if (i!=3 && (length(pos)<25 || bowOut())) poseLimbs(a.key,fig.limbs,pose,stands,cam.position,clock);
        fig.draw(r,stands,true,art.poses[slot++].get());
    }
    drawArrows(r,cam,alpha);
    if (status.collapsed) return;
    auto& actor=game.character();
    auto& player=art.survivor;
    auto& rig=game.camera_rig();
    const auto& joints=game.animator().model_matrices();
    if (joints.size()!=17) return;
    constexpr Vec3 bind[]={
        {0,.98f,0},{0,1.10f,0},{0,1.34f,0},{0,1.56f,0},{0,1.64f,0},
        {-.2f,1.51f,0},{-.2f,1.22f,0},{-.2f,.96f,0},{.2f,1.51f,0},{.2f,1.22f,0},{.2f,.96f,0},
        {-.1f,.92f,0},{-.1f,.48f,0},{-.1f,.06f,0},{.1f,.92f,0},{.1f,.48f,0},{.1f,.06f,0}};
    for (int i=0;i<17;++i) player.pose[i]=Mat4::translation(-bind[i])*joints[i];

    auto drawPerson=[&](Mat4 matrix,int glove,float curl=1.f) {
        if(wardrobe.available) art.people.draw(r,wardrobe,player.pose,matrix,glove,curl);
        else player.draw(r,matrix,true,glove?art.cropped.get():nullptr);
    };
    auto settle=[&](float amount) {
        // Open the chest, settle the shoulders back and let the forearms
        // hang clear of the hips. Fade out with the existing gait.
        if(amount<=0 || !wardrobe.available) return;
        auto chest=bend(bind[1],pitch(.022f*amount));
        for(int i=2;i<=10;++i) player.pose[i]=chest*player.pose[i];
        for(int i:{3,4}) player.pose[i]=bend(bind[3],pitch(-.044f*amount))*player.pose[i];
        for(int j:{5,8}) {
            float side=j==5?-1.f:1.f;
            auto roll=bend(bind[j],bank(-side*.016f*amount)*pitch(-.095f*amount))
                      *Mat4::translation(Vec3{side*.002f,-.012f-side*.003f,.004f+side*.008f}*amount);
            for(int i=j;i<j+3;++i) player.pose[i]=roll*player.pose[i];
            for(int i=j+1;i<j+3;++i) player.pose[i]=bend(bind[j+1],pitch(.108f*amount))*player.pose[i];
        }
    };
    if(wardrobe.open) {
        // Pose a miniature relative to the camera. No gameplay camera or aim changes.
        std::fill(player.pose.begin(),player.pose.end(),Mat4::identity());
        // Relax the elbows and separate the hands from the side seams.
        for(int arm:{5,8}) {
            float sign=arm==5?-1.f:1.f;
            player.pose[arm]=bend(bind[arm],bank(sign*.106f)*pitch(-.09f));
            player.pose[arm+1]=bend(bind[arm+1],pitch(arm==5?.235f:.31f))*player.pose[arm];
            player.pose[arm+2]=player.pose[arm+1];
        }
        settle(.8f);
        player.pose[4]=bend(bind[4],pitch(-.085f)*Quat::yaw(-.09f))*player.pose[4];
        Vec3 forward=normalize(cam.forward),right=normalize(cross(forward,cam.up)),vertical=cross(right,forward);
        float half=.57f*std::tan(cam.fov_y*.5f);
        float scale=half*(wardrobe.closeup?2.7f:.81f);
        Mat4 basis;
        Vec3 axes[]={right,vertical,-forward,forward*.57f-right*(half*.63f)};
        for(int i=0;i<4;++i) {
            basis.m[i][0]=axes[i].x; basis.m[i][1]=axes[i].y; basis.m[i][2]=axes[i].z;
        }
        auto centre=wardrobe.closeup?Vec3{0,1.69f,-.06f}:Vec3{0,.94f,0};
        drawPerson(Mat4::translation(-centre)*Mat4::trs({},Quat::yaw(kPi+wardrobe.turn),scale)*basis,false);
        return;
    }
    auto& body=wardrobe.available?art.people.piece(r,art.people.bodyId(wardrobe)):player;
    auto& limbs=body.limbs;
    if(!body.palms.hands[1].span) body.palms.fit(body.skin);
    const auto& palms=body.palms;
    if(wardrobe.available && firstPerson && rig.mode()==CameraMode::Follow)
        art.people.viewHands(r,wardrobe,art.glove,body);
    // Bend at the hips and knees, keeping the boots planted. Roll forwards onto
    // forearms for prone and alternate the supporting side while crawling.
    const float scoop=bucketMotion(bucketDip), pourAmount=bucketMotion(bucketPour);
    const float crouch=view.rope.hand?.53f:std::max(.95f*scoop,std::min(1.f,actor.posture())), crawl=std::max(0.f,actor.posture()-1.f);
    if(!fauna.mounted && actor.state()!=MoveState::Swim && !view.shoulder)
        settle((1-crouch)*std::max(0.f,1.f-actor.horizontal_speed()*.48f));
    if (crouch>0) {
        const float step=std::sin(time*5.f)*std::min(1.f,actor.horizontal_speed()*2.f);
        const Vec3 hip{0,.98f-.40f*crouch-.36f*crawl,.10f*crouch};
        const auto torso=Mat4::translation(-bind[0])*Mat4::trs(hip,pitch(-.38f*crouch-1.08f*crawl),1);
        for (int j=0;j<11;++j) player.pose[j]=player.pose[j]*torso;
        for (int j:{3,4}) player.pose[j]=bend(bind[3],pitch(.26f*crouch+.70f*crawl))*player.pose[j];
        for (int j:{11,14}) {
            float side=j==11?-1.f:1.f;
            Vec3 root=torso.transform_point(bind[j]);
            Quat leg=pitch(crouch*(.96f+.17f*side*step)-crawl*2.25f);
            Quat shin=pitch(-crouch*(.92f+.13f*side*step)-crawl*.72f);
            Vec3 knee=root+leg.rotate({0,-.44f,0}), foot=knee+shin.rotate({0,-.42f,0});
            // Crouched, the boot stays on the ground: an ankle the bent leg would push below its standing height is
            // lifted back to it and the knee found again for the same thigh and shin, still bending forwards.
            if (crawl<.01f && foot.y<bind[j+2].y) {
                foot.y=bind[j+2].y;
                const Vec3 to=foot-root;
                const float d=std::clamp(length(to),.05f,.855f);
                const Vec3 u=normalize(to),ahead{0,0,-1};
                const Vec3 out=normalize(ahead-u*dot(ahead,u));
                const float a=std::acos(std::clamp((.44f*.44f+d*d-.42f*.42f)/(2*.44f*d),-1.f,1.f));
                foot=root+u*d;
                knee=root+(u*std::cos(a)+out*std::sin(a))*.44f;
                leg=pitch(std::atan2(-(knee-root).z,-(knee-root).y));
                shin=pitch(std::atan2(-(foot-knee).z,-(foot-knee).y));
            }
            for (int i=j;i<j+3;++i) {
                const auto m=Mat4::translation(-bind[i])*Mat4::trs(i==j?root:i==j+1?knee:foot,
                    i==j?leg:i==j+1?shin:pitch(-crawl),1);
                for (int k=0;k<4;++k) for (int c=0;c<3;++c)
                    player.pose[i].m[k][c]+=(m.m[k][c]-player.pose[i].m[k][c])*crouch;
            }
        }
        // Lying down, the body rests on bent elbows: each upper arm drops from the shoulder to an elbow on the ground
        // beside and a little ahead of it, the forearm lies flat ahead, angled in under the chin. Crawling, the elbows
        // reach forward in turn, each with the opposite knee, and pull back.
        if (crawl>0) for (int j:{5,8}) {
            const float side=j==5?-1.f:1.f;
            const float upper=bind[j].y-bind[j+1].y,fore=bind[j+1].y-bind[j+2].y;
            const Vec3 shoulder=torso.transform_point(bind[j]);
            const float reach=.13f-.12f*side*step;
            Vec3 elbow=shoulder+normalize(Vec3{side*.07f,.07f-shoulder.y,-reach})*upper;
            const Vec3 hand=elbow+normalize(Vec3{-side*.34f,std::max(0.f,.06f-elbow.y)*3,-1})*fore;
            const Quat arm=hangAlong(elbow-shoulder),forearm=hangAlong(hand-elbow);
            for (int i=j;i<j+3;++i) {
                const auto m=Mat4::translation(-bind[i])*Mat4::trs(i==j?shoulder:i==j+1?elbow:hand,i==j?arm:forearm,1);
                for (int k=0;k<4;++k) for (int c=0;c<3;++c)
                    player.pose[i].m[k][c]+=(m.m[k][c]-player.pose[i].m[k][c])*crawl;
            }
        }
    }
    const bool rope=!view.shoulder && (view.rope.tied || fauna.led || selection.held==forge::play::item::Rope);
    const bool bowman=!rope && bowArt && forge::play::find_bow(selection.held) && !view.shoulder && !view.rope.tied && !view.job.request &&
        crawl<.1f && actor.state()!=MoveState::Swim;
    const bool stone=selection.held==forge::play::item::StoneAxe;
    const bool tool=(usingTool() || stone) && !rope && !view.shoulder && crawl<.1f && actor.state()!=MoveState::Swim;
    const bool torch=selection.held==forge::play::item::Torch && count(forge::play::item::Torch) && !rope && !view.shoulder &&
        crawl<.1f && actor.state()!=MoveState::Swim;
    const bool carrying=!rope && !view.shoulder && !torch && !tool && !fauna.mounted && crawl<.1f && actor.state()!=MoveState::Swim &&
        std::any_of(session->state().buckets.begin(),session->state().buckets.end(),[](const auto& b){return b.second.held!=0;});
    const float phase=std::clamp((float(now-std::max(lastSwing,lastWork))+alpha)/26.f,0.f,1.f);
    const bool cut=view.job.strokes || now-landedTick<13;
    using Action=forge::play::Do;
    const auto job=view.job.what;
    const bool gathering=job==Action::Dress || job==Action::Harvest || job==Action::Pick || job==Action::Take;
    const float gatherReach=gathering?std::pow(std::sin(kPi*float(view.job.progress)),2.f):0.f;
    const bool nailing=selection.held==Hammer && (view.job.what==forge::play::Do::Raise || view.job.what==forge::play::Do::Drive || view.job.what==forge::play::Do::Nail);
    // Three blows during the 90-tick camp job. Contact matches the sound marker.
    const float beat=nailing?(float((90-view.job.ticks_left)%30)+alpha)/30.f:0;
    const float lift=std::sin(kPi*std::min(1.f,beat/.55f));
    const float impact=std::max(0.f,1.f-std::abs(beat-.6f)*3.6f);
    const float hit=nailing?impact*impact-.46f*lift:cut ? swingPhase(alpha) : std::pow(std::sin(kPi*std::pow(phase,.73f)),2.f);
    const bool low=selection.held==Saw || selection.held==Knife || selection.held==Chisel;
    float yaw=actor.previous_yaw()+wrap_angle(actor.yaw()-actor.previous_yaw())*alpha;
    if (selection.held==Hammer) yaw+=wrap_angle(facing-yaw)*hammerFace;
    if (bowman) yaw+=wrap_angle(rig.yaw()-yaw)*(archer.raisedWas+(archer.raised-archer.raisedWas)*alpha)+archer.aside;
    const float ageTree=float(now-lastSwing)+alpha;
    const bool chopping=tool && atTree && ageTree<30 && !cut && (selection.held==Axe || stone);
    if (chopping || (tool && cut && strokeTool==selection.held && length(workAxis)>.5f)) {
        const auto to=(chopping?swingAt:workAt)-feet;
        if (std::hypot(to.x,to.z)>.08) {
            const float engage=chopping?std::min(ageTree/5.f,(30-ageTree)/7.f):
                std::min((float(now-strokeStart)+alpha)/8.f,view.job.strokes?1.f:(13-float(now-landedTick)-alpha)/10.f);
            yaw+=wrap_angle(float(std::atan2(-to.x,-to.z))-yaw)*std::clamp(engage,0.f,1.f);
        }
    }
    auto origin=Vec3(lerp(actor.previous_position(),actor.position(),double(alpha))-cam.position);
    if (actor.state()==MoveState::Swim) {
        const auto water=basin(actor.position().x,actor.position().z);
        if (water.depth>0) origin.y+=std::min(float(water.surface-actor.position().y),actor.config().height-.35f)+.115f-
            joints[4].transform_point({}).y+.027f*std::sin(time*6.7f);
    }
    if (ladder.direction) {
        // Alternating reaches, mirrored on descent. At the lip the hands
        // transfer from the rope to the two upright rails.
        const float level=float(cam.position.y+origin.y-ladder.landing.y)+2.15f;
        const float step=(level-.211f)/Ladder::pitch;
        const auto smooth=[](float t){t=std::clamp(t,0.f,1.f);return t*t*(3-2*t);};
        const float amount=smooth((2.19f-level)*2.6f)*smooth(level+.32f);
        for (auto& m:player.pose) m=Mat4::identity();
        for (int leg:{11,14}) {
            const bool left=leg==11;
            const float sign=left?-1.f:1.f;
            const float cycle=(step+(left?0.f:1.f))*.5f;
            const float phase=(cycle-std::floor(cycle))*2;
            const float travel=smooth(phase-.5f);
            const float lift=std::sin(kPi*travel);
            const float targetY=.13f+(2*travel-phase+.45f)*Ladder::pitch+.075f*lift;
            Vec3 hip=bind[leg]+Vec3{0,-.07f*amount,.04f*amount};
            const Vec3 foot=lerp(bind[leg+2],Vec3{sign*.145f,std::clamp(targetY,.076f,.50f),-.132f+.095f*lift},amount);
            const auto dir=normalize(foot-hip);
            const Vec3 pole{sign*.65f,0,-1};
            const float gap=length(foot-hip);
            const auto knee=(hip+foot)*.5f+normalize(pole-dir*dot(pole,dir))*std::sqrt(std::max(0.f,.46f*.46f-gap*gap*.25f));
            auto orient=[](Vec3 d){
                auto unit=normalize(d),axis=cross(Vec3{0,-1,0},unit);
                return Quat{axis.x,axis.y,axis.z,1-unit.y}.normalized();
            };
            for (int k=0;k<3;++k) player.pose[leg+k]=Mat4::translation(-bind[leg+k])*
                Mat4::trs(k==0?hip:k==1?knee:foot,k==0?orient(knee-hip):k==1?orient(foot-knee):Quat{},1);
            const float reach=std::min(1.61f+.213f*std::sin(cycle*2*kPi),std::max(1.14f,3.05f-level));
            palms.reach(player.pose,bind,left,Mat4::trs({sign*.29f,reach,-.309f+.07f*lift},pitch(1.44f),1),
                {sign*.64f,-1,.29f},amount);
        }
        const auto climbWorld=Mat4::trs(origin,Quat::yaw(kPi),1);
        drawPerson(climbWorld,wardrobe.available?3:0,.8f);
        return;
    }
    auto drawTorch=[&](const Mat4& held,bool shadow) {
        if (art.hasTorch) art.torch.draw(r,held,shadow);
        torchHead=cam.position+DVec3(held.transform_point({0,.36f,0}));
        torchDrawn=now;
    };
    auto carryTorch=[&](Mat4 parent) {
        auto& bones=player.pose;
        const Vec3 shoulder=bones[8].transform_point(bind[8]);
        const float swing=std::sin(time*6.8f)*std::min(.06f,actor.horizontal_speed()*.02f);
        // Held out to something: the arm reaches and the torch tips to it, to the ground or ahead, and comes back.
        const float dip=std::sin(kPi*std::clamp((float(now-torchDip)+alpha)/36.f,0.f,1.f));
        const Quat upper=bank(fauna.mounted?.56f:.22f)*pitch(.28f+swing+(torchDipLow?.75f:1.05f)*dip);
        const Quat fore=Quat::yaw(.12f)*pitch(1.22f+swing-(torchDipLow?.55f:.95f)*dip);
        const Quat handle=bank(-.08f)*pitch(-.40f+swing-(torchDipLow?1.05f:.55f)*dip);
        const Vec3 elbow=shoulder+upper.rotate({0,-.29f,0});
        const Vec3 wrist=elbow+fore.rotate({0,-.26f,0});
        for (int j=8;j<=10;++j)
            bones[j]=Mat4::translation(-bind[j])*Mat4::trs(j==8?shoulder:j==9?elbow:wrist,j==8?upper:fore,1);
        const auto cuff=bones[9].transform_point(palms.hands[1].cuff);
        const auto attach=cuff-handle.rotate(wardrobe.available?palms.hands[1].heel():art.glove.wrist);
        bones[10]=inverse(palms.hands[1].local)*Mat4::trs(attach,handle,1);
        const auto socket=palms.frame(bones,false);
        if(!wardrobe.available) art.glove.draw(r,socket*parent,false,parent.transform_point(elbow));
        drawTorch(Mat4::trs(socket.transform_point({}),handle,1)*parent,true);
    };
    if (fauna.mounted) {
        // Sit on the seat point fitted to the top of the horse's back and skinned with it, so the seat follows the
        // gait, the turn and the ground's pitch and bank as the horse does. The rider takes the horse's own
        // interpolated yaw and half its tilt about the seat. Aaron: the seat drifted and seemed to change sides in
        // turns, because the horse banked with a side slope and the rider, upright on the ground point, did not.
        yaw=actor.previous_yaw()+wrap_angle(actor.yaw()-actor.previous_yaw())*alpha;
        Mat4 sitting=Mat4::trs(origin+Vec3{0,.62f+.025f*std::sin(time*9),0},Quat::yaw(yaw),1);
        if (field && field->seated)
            if (auto s=field->steeds.find(fauna.mounted); s!=field->steeds.end() && s->second.pose.size()==116) {
                const auto& h=s->second;
                const Vec3 seatAt=FieldArt::worn(field->seat,h);
                const Vec3 under=Vec3{0,.62f,0}-field->seat.p;   // the rider's origin from the seat, as before on level ground
                sitting=Mat4::translation(under)*Mat4::trs(seatAt,Quat::yaw(h.yaw)*pitch(.5f*h.slope)*bank(.5f*h.roll),1);
            }
        for (auto& m:player.pose) m=Mat4::identity();
        for (int j:{11,14}) {
            player.pose[j]=bend(bind[j],bank(j==11?-.43f:.43f)*pitch(.93f));
            player.pose[j+1]=bend(bind[j+1],pitch(-1.17f)*bank(j==11?.38f:-.38f))*player.pose[j];
            player.pose[j+2]=player.pose[j+1];
        }
        for (int j:{5,8}) {
            player.pose[j]=bend(bind[j],pitch(.45f));
            player.pose[j+1]=bend(bind[j+1],pitch(1.1f))*player.pose[j];
            player.pose[j+2]=player.pose[j+1];
        }
        if (torch) carryTorch(sitting);
        drawPerson(sitting,torch);
        return;
    }
    if (view.rope.hand) {
        // Use the live endpoints, not the last settled pose in the save.
        for (const auto& [id,log]:session->moving()) if (id==view.rope.log) {
            const bool tip=view.rope.at>.5;
            const auto end=tip?log.b:log.a;
            const auto axis=normalize((tip?log.a:log.b)-end);
            const float radius=float(log.radius(view.rope.at));
            const auto grip=end+axis*std::min(.12,log.length()*.15);
            const float angle=float(std::atan2(feet.x-grip.x,feet.z-grip.z));
            const auto facingLog=Quat::yaw(angle);
            auto anchor=Quat::yaw(-angle).rotate(Vec3(DVec3{grip.x,grip.y,grip.z}-cam.position)-origin);
            auto& bones=player.pose;
            for (bool left:{true,false}) {
                const float side=left?-1.f:1.f;
                const auto target=anchor+Vec3{side*std::min(.29f,radius+.018f),.018f,0};
                const auto joint=left?5:8;
                const auto reach=target-bones[joint].transform_point(bind[joint]);
                const auto palm=Mat4::trs(target,bank(side*.75f)*pitch(.93f),1);
                palms.reach(bones,bind,left,palm,{side*.7f,-.9f,.36f},std::clamp((.99f-length(reach))*5.f,0.f,1.f));
            }
            if (!(firstPerson && rig.mode()==CameraMode::Follow))
                drawPerson(Mat4::trs(origin,facingLog,1),wardrobe.available?3:0,.85f);
            return;
        }
    }
    const bool hauling=rope && view.rope.tied && view.rope.path.size()>1;
    if(hauling) {
        // Face the first bend, which can be on the opposite side of a tree
        // from the log. Only the rendered actor turns, never the controller.
        const auto& bendAt=view.rope.path[1];
        double dx=bendAt.x-feet.x,dz=bendAt.z-feet.z;
        if(std::hypot(dx,dz)>.025) yaw=float(std::atan2(-dx,-dz))+.58f;
    }
    auto world=Mat4::trs(origin,Quat::yaw(yaw),1);
    auto& pose=player.pose;
    if (gathering) {
        const auto bow=Mat4::translation(-bind[0])*Mat4::trs(bind[0],pitch(-.92f*gatherReach),1);
        for (int j=1;j<=10;++j) pose[j]=pose[j]*bow;
        const auto shoulder=pose[5].transform_point(bind[5]);
        auto lower=Mat4::translation(-shoulder)*Mat4::trs(shoulder,pitch(.84f*gatherReach),1);
        for (int j=5;j<=7;++j) pose[j]=pose[j]*lower;
    }
    if (nailing || chopping || (cut && tool)) {
        const float lean=nailing?.20f+.08f*impact:cut?.32f:.09f+.12f*hit;
        const float twist=nailing?.12f*lift:chopping?.21f*(1-2*hit):.08f*hit;
        auto brace=Mat4::translation(-bind[0])*Mat4::trs(bind[0],Quat::yaw(twist)*pitch(-lean),1);
        for (int j=1;j<=10;++j) pose[j]=pose[j]*brace;
    }
    auto heldMesh=[&](Vec3 grip,Quat q,Mat4 parent,bool shadow){
        // Shaft centres measured at the handle section in each converted FBX.
        constexpr Vec3 centres[]={{.013f,0,.008f},{0,0,.036f},{-.005f,0,.011f},{},
                                  {0,0,-.004f},{-.016f,0,-.004f},{0,0,-.057f},{}};
        if (selection.held==Shovel) {
            if (auto it=art.props.find("shovel");it!=art.props.end())
                it->second.draw(r,Mat4::trs(grip,q,1)*parent,shadow);
            return;
        }
        auto i=stone?0:selection.held-Axe;
        float size=i==0?.82f:1.f;
        art.gear[i].draw(r,Mat4::translation(-centres[i])*Mat4::trs(grip,q,size)*parent,shadow);
    };
    if(rope) {
        const float step=std::sin(time*7.f)*std::min(1.f,actor.horizontal_speed());
        const float load=hauling?std::clamp(1.f-float(view.rope.slack_m)*3.f,0.f,1.f):0;
        const auto hip=pose[0].transform_point(bind[0]);
        auto brace=bend(hip,Quat::yaw(-.12f*load)*pitch(.12f*load));
        for(int i=1;i<=10;++i) pose[i]=pose[i]*brace;
        Vec3 delta=hauling?Vec3{.222f,.124f+.044f*load+.010f*step,-.323f-.036f*load}:
            fauna.led?Vec3{.32f,.06f,-.24f}:Vec3{.367f,-.027f,-.205f+.064f*step};
        auto orientation=bank(-.10f)*pitch(hauling?-.47f:fauna.led?-.79f:-1.31f);
        auto centre=fauna.led || hauling?lerp(bind[0],hip,crouch):hip;
        palms.reach(pose,bind,false,Mat4::trs(centre+delta,orientation,1),{.64f,-.72f,.58f});
    }
    auto holdRope=[&](const Mat4& palm,bool eyes) {
        ropePalm=palm.transform_point({});
        if(view.rope.tied || fauna.led) return;
        // The bundle lies flat on its base. Pin the centre of its outer
        // turn to the grip and let the ring hang below the hand.
        const auto rotation=eyes?pitch(-kPi*.5f):Quat::yaw(yaw+kPi*.5f)*pitch(-kPi*.5f);
        const float size=eyes?.365f:.90f;
        const auto q=eyes?Quat::yaw(rig.yaw())*pitch(rig.pitch())*rotation:rotation;
        prop(r,"coil",*ropePalm-q.rotate(Vec3{0,.05f,.164f}*size),q,size);
    };
    BowHold hold;
    if(bowman) {
        hold=bowHold(alpha);
        poseArcher(pose,bind,hold,rig.pitch(),time,palms,actor.horizontal_speed(),crouch);
    }
    // A separate view model stays in front of close bark. Scaling the whole
    // assembly about the eye preserves its projection and all finger contacts.
    if (firstPerson && rig.mode()==CameraMode::Follow) {
        poseLimbs(0,limbs,pose,world,cam.position,clock);
        if (bowman) { drawArcherView(r,art.glove,rig.yaw(),rig.pitch(),actor.horizontal_speed(),time,alpha); return; }
        if (!tool && !torch && !rope && std::abs(hit)<.01f && !gathering) return;
        const auto look=Quat::yaw(rig.yaw())*pitch(rig.pitch());
        auto viewModel=Mat4::trs({},look,.43f);
        float sway=.005f*std::sin(time*2)+.009f*std::min(1.f,actor.horizontal_speed())*std::sin(time*9);
        const bool longTool=selection.held==Shovel || selection.held==Rake || selection.held==Hoe || selection.held==Pick;
        float roll=longTool?-.09f:.25f;
        Vec3 grip{.315f+.005f*hit,-.221f+sway+.077f*hit-(tool?0.f:.21f*(1-hit)),-.565f-hit*.174f};
        if (rope) grip=fauna.led || hauling?Vec3{.255f,-.135f+sway,-.565f}:Vec3{.285f,-.133f+sway,-.62f};
        if (gathering) grip={.31f-.23f*gatherReach,-.52f+.36f*gatherReach,-.43f-.33f*gatherReach};
        Quat handle=bank(roll+.82f*hit)*pitch((low?-.66f:longTool?-.81f:-.32f)+hit*.13f)*Quat::yaw(.14f*hit);
        if (gathering) handle=bank(.4f+.53f*gatherReach)*pitch(-.45f*gatherReach);
        const float age=float(now-lastSwing)+alpha;
        const bool felling=atTree && age<29 && !cut && (selection.held==Axe || stone);
        const bool working=cut && strokeTool==selection.held && length(workAxis)>.5f;
        float advance=0;
        if (tool && (felling || working)) {
            const auto eyeSpace=look.conjugate();
            Vec3 target=eyeSpace.rotate(Vec3((felling?swingAt:workAt)-cam.position));
            // Project the actual blade edge onto the work, retaining the
            // close view model. Fade off-axis targets instead of turning the wrist backwards.
            auto ease=[](float t) {t=std::clamp(t,0.f,1.f);return t*t*(3-2*t);};
            float visible=ease((-target.z-.05f)/.20f);
            target*= (felling?.89f:1.05f)/std::max(.20f,-target.z);
            visible*=ease((1.05f-std::abs(target.x))/.3f)*ease((.84f-std::abs(target.y))/.26f);
            Vec3 rest{.315f,-.221f+sway,-.565f};
            const float since=float(now-landedTick)+alpha;
            float u=view.job.strokes?float(view.job.progress):1.f;
            const auto idle=bank(.25f)*pitch(low?-.66f:-.32f);
            if (selection.held==Saw) {
                // Local Y runs down the blade, -Z points to its teeth. Draw
                // towards the body and drive forward to the next recorded strike.
                const bool rip=stroke.what==forge::play::Do::Mill;
                auto line=rip?workAxis:cross(Vec3{0,1,0},workAxis);
                auto inView=eyeSpace.rotate(line);
                if (std::abs(inView.z)<.16f ? inView.x>0 : inView.z>0) line=-line;
                float pull=.5f-.5f*std::cos(2*kPi*u);
                auto blade=eyeSpace*Quat::yaw(std::atan2(-line.x,-line.z))*pitch(-kPi*.5f-.18f+.08f*pull+std::asin(std::clamp(line.y,-.6f,.6f)));
                if (!rip) blade=blade*Quat::yaw(-.16f);
                float engage=visible*ease((float(now-strokeStart)+alpha)/10)*(view.job.strokes?1.f:1-ease(since/13));
                auto reach=target-blade.rotate({0,.151f+(rip?.26f:.235f)*pull,-.084f});
                grip=lerp(rest,reach,engage);
                handle=slerp(idle,blade,engage);
                advance=engage*(1-pull);
            } else {
                // Fell from the side. For a split the haft follows the grain
                // and the blade descends from above the chosen split plane.
                float delay=float(sim.rules().contact_delay_ticks);
                const float t=felling?age/delay:u;
                const float after=felling?age-delay:since;
                const float prep=felling?.31f:.54f;
                const float back=ease(t/prep);
                float drive=std::clamp((t-prep)/(1-prep),0.f,1.f);
                drive*=drive;
                float rebound=after>=0 && after<8?std::sin(kPi*after/8):0;
                float release=(felling || !view.job.strokes)?ease((after-2)/(felling?17.f:11.f)):0;
                float land=std::max(drive,!felling && view.job.strokes?1-ease(since/13):0.f);
                auto line=workAxis;
                auto inView=eyeSpace.rotate(line);
                if (std::abs(inView.z)<.17f ? inView.x>0 : inView.z>0) line=-line;
                auto down=eyeSpace*Quat::yaw(std::atan2(-line.x,-line.z))*pitch(-1.78f);
                auto edge=felling?Quat::yaw(.24f)*bank(1.02f+.06f*rebound)*pitch(-.12f-.05f*rebound):down;
                auto wind=felling?bank(-.46f)*pitch(.22f):bank(.05f)*pitch(.14f);
                auto raised=felling?Vec3{.42f,-.065f,-.445f}:Vec3{.245f,.044f,-.48f};
                auto reach=target-edge.rotate(Vec3{0,.445f,-.17f}*.82f);
                reach+=Vec3{-.025f,-.025f,.017f}*rebound;
                advance=land*(1-release)*visible;
                grip=lerp(rest,lerp(lerp(rest,raised,back),reach,land),visible*(1-release));
                handle=slerp(idle,slerp(slerp(idle,wind,back),edge,land),visible*(1-release));
            }
        }
        if (nailing) {
            grip={.31f-.106f*impact,-.15f+.14f*lift-.11f*impact,-.55f+.11f*lift-.21f*impact};
            handle=bank(.14f+.13f*impact)*pitch(-.4f+.48f*lift-.83f*impact);
        }
        if (torch) {
            const float dip=std::sin(kPi*std::clamp((float(now-torchDip)+alpha)/36.f,0.f,1.f));
            grip=Vec3{.32f,-.225f+sway,-.61f}+Vec3{-.07f,torchDipLow?-.24f:-.04f,-.18f}*dip;
            handle=bank(-.12f)*pitch(-.32f-(torchDipLow?.95f:.5f)*dip);
            drawTorch(Mat4::trs(grip,handle,1)*viewModel,false);
        }
        // Keep the sleeve behind the palm. Blend the elbow direction toward the
        // glove's heel instead of forcing a fixed elbow through a rotating wrist.
        // The saw's grip runs across the blade. Its heel must trail the stroke.
        // Cap view-space reach even when a target shifts after the work starts.
        const Vec3 socket{.24f,-.19f,-.05f};
        auto extension=grip-socket;
        if (length(extension)>.76f) grip=socket+normalize(extension)*.76f;
        if(rope && !fauna.led && !hauling) handle=bank(-1.43f)*pitch(-.13f);
        auto palm=selection.held==Saw?handle*pitch(1.23f):handle;
        Vec3 wrist=grip+palm.rotate(art.glove.wrist);
        Vec3 heel=palm.rotate({0,0,1});
        auto natural=normalize(Vec3{.50f,-.41f,-.035f}-wrist);
        float alignment=dot(heel,natural);
        if (working || felling || nailing) {
            const float maxBend=.63f;
            Vec3 lateral=natural-heel*alignment;
            if (alignment<std::cos(maxBend) && length(lateral)>.001f)
                natural=heel*std::cos(maxBend)+normalize(lateral)*std::sin(maxBend);
        }
        // Keep the forearm trailing into the lower right of the view. A
        // fixed-length sleeve would end inside the frustum on a long stroke.
        const Vec3 elbowGuide{.46f,-.365f,-.06f};
        Vec3 trailing=normalize(elbowGuide-wrist);
        if (working && selection.held==Saw) natural=trailing;
        else if (tool) natural=normalize(lerp(natural,trailing,.55f));
        const float reach=tool ? std::clamp(length(elbowGuide-wrist),.36f,.84f) : .48f+.10f*advance;
        auto elbow=viewModel.transform_point(wrist+natural*reach);
        art.glove.draw(r,Mat4::trs(grip,palm,1)*viewModel,true,elbow);
        if (tool && !gathering) heldMesh(grip,handle,viewModel,false);
        if(rope) holdRope(Mat4::trs(grip,palm,1)*viewModel,true);
        return;
    }
    if (bowman) {
        drawBow(r,hold,world,true);
        // The opening follows the shoulder, with the case across the back.
        bowArt->quiver(r,Mat4::trs({.156f,1.535f,.185f},bank(-.53f)*pitch(.045f),1)*pose[2]*world,
            int(count(hold.bow->arrows.front()))-int(hold.arrow),true);
        poseLimbs(0,limbs,pose,world,cam.position,clock);
        float close=hold.hand;
        if(hold.nocking) close*=std::clamp((hold.progress-.31f)*8.f,0.f,1.f);
        if(archer.now.phase==forge::play::BowPhase::Loose) close*=std::max(0.f,1-6*hold.progress);
        drawPerson(world,wardrobe.available?3:0,close);
        return;
    }
    if (view.shoulder && session->state().logs.contains(view.shoulder)) {
        const auto& t=session->state().logs.at(view.shoulder).timber;
        const bool across=t.length_mm<1300 && t.shape!=forge::play::Shape::Sawn;
        for (int arm:{5,8}) {
            const float side=arm==5?-1.f:1.f;
            const Vec3 start=joints[arm].transform_point({});
            const float radius=t.a_mm*.0005f;
            Vec3 grip=across?Vec3{side*std::min(.235f,t.length_mm*.00044f),1.05f-radius*.65f,-.31f-radius*.43f}:
                Vec3{arm==8?.41f:.20f,arm==8?1.38f:1.30f,-.31f};
            Vec3 line=grip-start;
            const auto dir=normalize(line);
            const float half=std::min(.274f,length(line)*.5f);
            grip=start+dir*(2*half);
            Vec3 out{side*.45f,-1,.8f};
            const auto elbow=start+dir*half+normalize(out-dir*dot(out,dir))*std::sqrt(.275f*.275f-half*half);
            auto angle=[](Vec3 d) {d=normalize(d);return Quat{-d.z,0,d.x,1-d.y}.normalized();};
            for (int i=arm;i<arm+3;++i) pose[i]=Mat4::translation(-bind[i])*Mat4::trs(
                i==arm?start:i==arm+1?elbow:grip,angle(i==arm?elbow-start:grip-elbow),1);
        }
    } else if (rope) {
        const auto socket=palms.frame(pose,false)*world;
        holdRope(socket,false);
        if(!wardrobe.available) art.glove.draw(r,socket,false,world.transform_point(pose[9].transform_point(bind[9])));
    } else if (carrying) {
        // Aaron, 16 December: the bucket hangs from the right hand by its upright handle, the arm down at the side
        // and a little out from the leg, swinging gently with the walk. Art draws the bucket from this palm.
        const Vec3 shoulder=pose[8].transform_point(bind[8]);
        const float swing=std::sin(time*6.8f)*std::min(.08f,actor.horizontal_speed()*.025f);
        const Quat upper=bank(.24f)*pitch(.03f+swing+.55f*scoop+.86f*pourAmount);
        const Quat fore=bank(-.06f)*pitch(.05f+swing+.74f*scoop+1.48f*pourAmount);
        const Quat handle=bank(-.05f)*pitch(.04f+swing+.34f*scoop+.26f*pourAmount);
        const Vec3 elbow=shoulder+upper.rotate({0,-.29f,0});
        const Vec3 wrist=elbow+fore.rotate({0,-.26f,0});
        for (int j=8;j<=10;++j)
            pose[j]=Mat4::translation(-bind[j])*Mat4::trs(j==8?shoulder:j==9?elbow:wrist,j==8?upper:fore,1);
        const auto cuff=pose[9].transform_point(palms.hands[1].cuff);
        const auto attach=cuff-handle.rotate(wardrobe.available?palms.hands[1].heel():art.glove.wrist);
        pose[10]=inverse(palms.hands[1].local)*Mat4::trs(attach,handle,1);
        const auto socket=palms.frame(pose,false);
        if(!wardrobe.available) art.glove.draw(r,socket*world,false,world.transform_point(elbow));
        bucketGrip=cam.position+DVec3(world.transform_point(socket.transform_point({})));
        bucketYaw=yaw;
        bucketGripDrawn=now;
    } else if (torch) {
        carryTorch(world);
    } else if (tool || hit>.001f) {
        int arm=tool || swings%2 ? 8:5;
        float side=arm==8?1.f:-1.f;
        Vec3 shoulder=pose[arm].transform_point(bind[arm]);
        const float swing=std::sin(time*6.8f)*std::min(.15f,actor.horizontal_speed()*.043f);
        Quat upper=bank(.155f*side)*pitch(.095f+swing+1.23f*hit);
        Quat fore=Quat::yaw(.075f*side)*pitch(.50f+swing+1.14f*hit);
        Quat handle=bank(-.105f+.67f*hit)*pitch((low?-1.33f:-1.18f)+swing+.65f*hit);
        if (nailing) {
            upper=bank(.18f)*pitch(.56f+.34f*lift+.48f*impact);
            fore=Quat::yaw(.14f)*pitch(1.48f+1.02f*lift+.26f*impact);
            handle=bank(.06f)*pitch(-.63f+1.12f*lift-.72f*impact);
        }
        if (cut && selection.held==Saw) {
            const float pull=.5f-.5f*std::cos(2*kPi*float(view.job.progress));
            upper=bank(.08f)*pitch(.53f-.68f*pull);
            fore=pitch(1.45f+.20f*pull);
            handle=pitch(-1.54f);
        }
        Quat hand=fore;
        Vec3 elbow=shoulder+upper.rotate({0,-.29f,0});
        Vec3 wrist=elbow+fore.rotate({0,-.26f,0});
        for (int j=arm;j<arm+3;++j) {
            auto use=Mat4::translation(-bind[j])*Mat4::trs(j==arm?shoulder:j==arm+1?elbow:wrist,j==arm?upper:j==arm+1?fore:hand,1);
            for (int k=0;k<4;++k) for (int c=0;c<3;++c)
                pose[j].m[k][c]+=(use.m[k][c]-pose[j].m[k][c])*(tool?1.f:hit);
        }
        if (tool) {
            auto cuff=pose[9].transform_point(palms.hands[1].cuff);
            auto palm=selection.held==Saw?handle*pitch(1.23f):handle;
            auto attach=cuff-palm.rotate(wardrobe.available?palms.hands[1].heel():art.glove.wrist);
            pose[10]=inverse(palms.hands[1].local)*Mat4::trs(attach,palm,1);
            const auto socket=palms.frame(pose,false);
            if(!wardrobe.available) art.glove.draw(r,socket*world,false,world.transform_point(elbow));
            heldMesh(socket.transform_point({}),handle,world,true);
        }
    }
    poseLimbs(0,limbs,pose,world,cam.position,clock);
    drawPerson(world,tool || rope || torch);
}
} // namespace bm

namespace bm {
namespace play = forge::play;

// Where the hoe or rake comes down: the ground in view, as far as the arms reach. Seen from behind, straight ahead.
DVec3 Expedition::groundSpot() const {
    auto way=DVec3(Quat::yaw(facing).rotate({0,0,-1}));
    double far=1.28;
    if (firstPerson && gaze.y<-.05f && std::hypot(gaze.x,gaze.z)>.01f) {
        const double down=(eye.y-feet.y)/-gaze.y;
        const DVec3 hit{eye.x+gaze.x*down-feet.x,0,eye.z+gaze.z*down-feet.z};
        const double ahead=std::hypot(hit.x,hit.z);
        if (ahead>.2 && dot(hit,way)>0) way=hit*(1/ahead),far=std::clamp(ahead,.7,1.9);
    }
    auto p=feet+way*far;
    p.y=groundY(p.x,p.z);
    return p;
}

void Expedition::workGround(unsigned press,bool use,bool hold) {
    using play::Do;
    const auto tool=selection.held;
    groundHint.clear();
    if (!groundTool()) return;
    if (tool==Rake && (press&play::kRotate)) {
        rakePath=!rakePath;
        messageUntil=0;
    }
    const auto at=groundSpot();
    const bool snowy=snowDepth(at.x,at.z)>.02;
    groundHint=tool==Hoe?"LMB   Turn the soil    /    C   Plant birch (1 stick)":tool==Knife?"LMB   Cut the weeds":
        snowy?"LMB   Clear snow":rakePath?"LMB   Make a path    /    R   Clear weeds":"LMB   Clear weeds    /    R   Make a path";
    if (view.job.request || (!use && !hold)) return;
    if (snowy) {
        if (tool!=Rake) { if (use) notify("Rake the snow away first"); return; }
        if (!use && now-impactTick<36) return;
        auto p=at;
        p.y=floorAt(p,p.y);
        impactAt=p; impactTick=now; impactType=Rake;
        markSnow(p,facing,true);
        return;
    }
    if (tool==Hoe && (std::hypot(at.x-bench.x,at.z-bench.z)<1.1 || std::hypot(at.x,at.z)<1.5)) {
        if (use) notify("Leave the landing and the rack clear");
        return;
    }
    groundWork=play::Order{tool==Hoe?Do::Till:tool==Rake && rakePath?Do::Tread:Do::Weed};
    groundWork.item=tool;
    groundWork.at={at.x,at.y,at.z};
    const auto look=Quat::yaw(facing).rotate({0,0,-1});
    groundWork.dir={look.x,0,look.z};
    // Held down, it goes on as soon as there is something left to do in view.
    if (use || session->preview(groundWork).ok()) orders.push_back(groundWork),lastWork=now;
}

// The pick, one blow at a time.
Expedition::Rock* Expedition::facingRock() {
    auto reach=DVec3(Quat::yaw(facing).rotate({0,0,-1.28f}));
    auto target=feet+reach;
    Rock* hit=nullptr;
    double best=1.25;
    for (auto& [_,cluster]:clusters) for (auto& rock:cluster.rocks) {
        if (rock.body==~0u) continue;
        double dist=length(rock.p-target)-rock.scale*.58;
        if (dist<best && dot(rock.p-feet,reach)>0) hit=&rock,best=dist;
    }
    return hit;
}

void Expedition::fieldWork() {
    lastPick=lastWork=now;
    auto* hit=facingRock();
    if (!hit) return notify("Face a nearby boulder");
    auto& rock=*hit;
    impactAt=rock.p+DVec3{0,.39,0}; impactTick=now; impactType=Pick;
    const auto at=rock.centre();
    const auto ore=play::mineral(at);
    if (rock.strikes<3) {
        ++rock.strikes;
        return notify(format("%s    /    %d of 4",play::find_item(ore)->name,rock.strikes));
    }
    // Only remove scenery and collision after the ore has entered the journal.
    play::Order order{play::Do::Quarry};
    order.site.at=at;
    orders.push_back(order);
}
} // namespace bm
