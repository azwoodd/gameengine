#include "app/Expedition.hpp"
#include "gameplay/Game.hpp"
#include <imgui.h>
#include <algorithm>
#include <array>

namespace bm {
namespace {
enum Finish { Skin, Coat, Dark, Boot, Hair, Scarf, Canvas, Trim, Brass, Bark, Grain, Beam, Slate, Valid, Invalid, Sapwood, Cut };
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
                float t = 2*kPi*j/sides;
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
Quat point(Vec3 dir) {
    return Quat::axis_angle(cross(up,dir),std::acos(std::clamp(dir.y,-1.f,1.f)));
}
}

void Expedition::art(Renderer& r, const fs::path& dir) {
    cube = r.create_mesh(primitive(0),"hewn wood");
    ball = r.create_mesh(primitive(1),"traveller");
    log = r.create_mesh(primitive(2),"cut stem");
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
    const Vec3 colors[] = {{.62f,.34f,.20f},{.045f,.145f,.116f},{.042f,.056f,.075f},{.108f,.051f,.023f},
        {.046f,.027f,.015f},{.67f,.152f,.032f},{.37f,.175f,.061f},{.76f,.51f,.25f},{.91f,.55f,.13f},
        {.84f,.59f,.40f},{.82f,.65f,.43f},{.45f,.31f,.19f},{.50f,.41f,.35f},{.22f,.85f,.58f},{.85f,.16f,.10f},
        {.98f,.82f,.6f},{.94f,.83f,.62f}};
    for (auto c : colors) {
        MaterialDef m;
        for (int i=0;i<3;++i) m.base_color[i]=c[i];
        m.roughness=.78f;
        int id=int(mats.size());
        auto tex=id==Bark ? nature.timber : id==Grain||id==Sapwood||id==Beam ? joinery[0] :
                 id==Slate ? joinery[1] : id==Cut ? joinery[2] : nullptr;
        mats.push_back(r.create_material(m,tex,nullptr,nullptr));
        slots.push_back({mats.back().get()});
    }
}

void Expedition::draw(Renderer& r, const Camera& cam, Game& game, float alpha) {
    auto draw = [&](const std::shared_ptr<GpuMesh>& mesh, int color, Mat4 m, Vec3 size) {
        DrawInstance di;
        di.mesh=mesh.get();
        di.materials=&slots[color];
        di.center=m.transform_point({});
        di.radius=length(size);
        di.visible=cam.frustum.sphere_visible(di.center,di.radius);
        di.cast_shadow=length(di.center)<85;
        if (!di.visible && !di.cast_shadow) return;
        for (int j=0;j<3;++j) for (int k=0;k<4;++k)
            di.rows[4*j+k] = m.m[k][j]*(k==3 ? 1.f : size[k]);
        r.submit(di);
    };
    auto cylinder = [&](Vec3 a, Vec3 b, float rad, int mat) {
        draw(log,mat,Mat4::trs((a+b)*.5f,point(normalize(b-a)),1),{rad,length(b-a)*.5f,rad});
    };
    for (const auto& [id,tree] : sim.records()) {
        using S=forge::play::TreeState;
        if (tree.state==S::Standing) continue;
        Vec3 p(local(tree.fall.pivot)-cam.position);
        if (dot(p,p)>180*180) continue;
        const float radius = tree.dims.base_diameter_mm*.0005f;
        cylinder(p-up*.55f,p,radius,Bark);
        cylinder(p,p+up*.015f,radius*.98f,Cut);
        if (tree.state==S::Cleared) continue;
        const float len = tree.dims.height_mm*.001f-.30f;
        auto pose = tree.state==S::Falling ? rest(tree) : tree.rest;
        auto axis = frame.dir_to_local(pose.axis);
        Vec3 dir{float(axis.x),float(axis.y),float(axis.z)};
        Vec3 a(local(pose.base)-cam.position);
        if (tree.state==S::Falling) {
            float t = std::clamp((float(now-tree.fall.start_tick)+alpha)/duration,0.f,1.f);
            auto q = slerp({},point(dir),t*t*(1.65f-.65f*t));
            dir=q.rotate(up);
            NatureTile fallen;
            auto& site = *sim.site(id);
            const unsigned model = unsigned(tree.species)-1;
            float s = (len+.30f)/(model==1 ? 14.f : 11.f);
            float girth = std::clamp(radius/(s*(model==1 ? .17f : .32f)),.48f,1.12f);
            fallen.plants.push_back({a-dir*.3f,dir,s,float(site.key()%6283)*.001f,model,0,girth});
            nature.draw(fallen,r,cam,cam.position);
        } else {
            for (int i=0;i<8;++i) {
                const float rad = radius*(1-.11f*i);
                cylinder(a+dir*(len*i/8),a+dir*(len*(i+1)/8),rad,Bark);
            }
            cylinder(a-dir*.02f,a,radius*.98f,Cut);
        }
    }
    auto house = [&](const Hut& h,bool preview) {
        Quat rot=Quat::yaw(h.turn*kPi/4);
        Vec3 origin(h.p-cam.position);
        if (length(origin)>325) return;
        auto plank = [&](Vec3 center,Vec3 size,int color,Quat q=Quat{}) {
            draw(cube,preview ? (why.empty()?Valid:Invalid) : color,Mat4::trs(origin+rot.rotate(center),rot*q,1),size);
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
        if (preview) return;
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
    for (auto& h : huts) house(h,false);
    if (build) house(ghost,true);

    if (!game.spawned()) return;
    auto& actor = game.character();
    Vec3 origin(lerp(actor.previous_position(),actor.position(),double(alpha))-cam.position);
    float yaw=actor.previous_yaw()+wrap_angle(actor.yaw()-actor.previous_yaw())*alpha;
    Mat4 world = Mat4::trs(origin,Quat::yaw(yaw),1);
    const auto& anim=game.animator();
    const auto& joints=anim.model_matrices();
    const auto& parts=anim.parts();
    if (parts.size()!=18) return;
    auto joint = [&](int i) {return joints[parts[i].joint]*world;};
    auto oval = [&](int index,Vec3 pos,Vec3 half,int mat) {
        draw(ball,mat,Mat4::translation(pos)*joint(index),half);
    };
    auto strap = [&](Vec3 pos,Vec3 half,int mat) {
        draw(cube,mat,Mat4::translation(pos)*joint(2),half);
    };
    // Fitted layers follow the procedural ozz skeleton and both feet keep its slope IK.
    oval(0,{0,.008f,0},{.186f,.135f,.133f},Dark);
    oval(1,{0,.096f,0},{.205f,.245f,.147f},Coat);
    oval(2,{0,.071f,0},{.241f,.196f,.155f},Coat);
    oval(0,{0,.067f,0},{.207f,.043f,.156f},Boot);
    oval(3,{0,.018f,0},{.164f,.078f,.168f},Scarf);
    oval(4,{0,.105f,-.019f},{.106f,.145f,.112f},Skin);
    oval(4,{0,.14f,.033f},{.119f,.137f,.104f},Hair);
    oval(4,{0,.198f,.008f},{.131f,.101f,.141f},Coat);
    oval(4,{0,.167f,.008f},{.138f,.046f,.147f},Dark);
    oval(4,{0,.083f,-.129f},{.018f,.027f,.017f},Skin);
    oval(4,{0,.026f,-.063f},{.09f,.057f,.074f},Hair);
    for (float s : {-1.f,1.f}) {
        oval(4,{s*.102f,.088f,0},{.023f,.032f,.02f},Skin);
        oval(4,{s*.044f,.113f,-.119f},{.013f,.009f,.008f},Dark);
        oval(2,{s*.143f,.075f,.001f},{.026f,.196f,.158f},Boot);
        oval(2,{s*.142f,.033f,-.122f},{.025f,.035f,.027f},Brass);
    }
    // A canvas rucksack, rolled blanket, fasteners and side pockets.
    oval(2,{0,.006f,.157f},{.184f,.222f,.099f},Boot);
    oval(2,{0,.008f,.172f},{.173f,.212f,.104f},Canvas);
    oval(2,{0,.096f,.218f},{.17f,.111f,.065f},Trim);
    oval(2,{0,.191f,.18f},{.232f,.069f,.066f},Dark);
    for (float s : {-1.f,1.f}) {
        oval(2,{s*.169f,-.044f,.166f},{.042f,.094f,.055f},Canvas);
        strap({s*.09f,.084f,.269f},{.016f,.127f,.011f},Boot);
        strap({s*.09f,.01f,.284f},{.021f,.021f,.007f},Brass);
        oval(2,{s*.11f,.192f,.181f},{.02f,.069f,.065f},Boot);
    }
    for (int i : {12,15}) {
        oval(i,{0,-.19f,0},{.091f,.302f,.094f},Dark);
        oval(i,{0,-.403f,0},{.071f,.10f,.076f},Dark);
        oval(i+1,{0,-.163f,0},{.076f,.258f,.079f},Dark);
        oval(i+1,{0,-.335f,0},{.083f,.121f,.082f},Boot);
        oval(i+2,{0,-.022f,-.049f},{.079f,.078f,.149f},Boot);
        oval(i+2,{0,-.066f,-.053f},{.083f,.035f,.151f},Hair);
    }
    float phase = float(now-lastSwing)+alpha;
    float punch = phase<9 ? phase/9 : std::max(0.f,(25-phase)/16);
    punch=punch*punch*(3-2*punch);
    for (int i : {6,9}) {
        auto a=joint(i).transform_point({}), b=joint(i+1).transform_point({}), c=joint(i+2).transform_point({0,-.05f,0});
        float side = i==6 ? -1.f:1.f;
        bool active = (i==9)==(serial%2==1);
        b=lerp(b,a+world.transform_dir({side*.016f,-.085f,-.31f}),active?punch:.24f*punch);
        c=lerp(c,a+world.transform_dir({-side*.136f,-.055f,-.68f}),active?punch:.29f*punch);
        auto sleeve = [&](Vec3 p,Vec3 q,float width,int mat) {
            draw(ball,mat,Mat4::trs((p+q)*.5f,point(normalize(q-p)),1),{width,length(q-p)*.69f,width});
        };
        sleeve(a,b,.087f,Coat);
        sleeve(b,c,.067f,Coat);
        sleeve(lerp(b,c,.64f),lerp(b,c,.86f),.066f,Boot);
        draw(ball,Skin,Mat4::translation(c),{.06f,.078f,.061f});
    }
}

void Expedition::hud() const {
    auto* d=ImGui::GetForegroundDrawList();
    auto size=ImGui::GetIO().DisplaySize;
    float x=size.x*.5f, y=size.y-84;
    constexpr auto panel=IM_COL32(13,28,31,231), paper=IM_COL32(250,244,221,255), gold=IM_COL32(255,193,119,255);
    constexpr auto good=IM_COL32(148,221,181,255), bad=IM_COL32(255,153,127,255);
    auto label=[&](float u,float v,const std::string& text,ImU32 color,float font=16,bool center=false) {
        float width=ImGui::CalcTextSize(text.c_str()).x*font/ImGui::GetFontSize();
        d->AddText(ImGui::GetFont(),font,{center?u-width/2:u,v},color,text.c_str());
    };
    d->AddRectFilled({25,23},{281,84},panel,8);
    d->AddTriangleFilled({51,37},{39,61},{63,61},good);
    d->AddLine({51,50},{51,69},paper,2);
    label(78,33,region,paper);
    label(78,56,store.failed?"SAVE ERROR":store.pending()?"Saving camp...":"Camp saved",store.failed?bad:good,13);
    if (size.x>860) {
        d->AddRectFilled({size.x-306,23},{size.x-25,84},panel,8);
        label(size.x-290,33,format("%lld L   Timber",(long long)(stock()/1000)),paper);
        label(size.x-290,56,format("%d / 16   Building bundles",kits()),gold,14);
    }
    std::string prompt;
    ImU32 color=paper;
    int contacts=0;
    if (build) {
        prompt=why.empty() ? "LMB   Build shelter    /    16 bundles" : why;
        color=why.empty()?good:bad;
    } else if (gatherSite) {
        prompt="E   Gather fallen timber";
        color=gold;
    } else if (aim) {
        if (auto rec=sim.record(aim)) contacts=rec->contacts;
        prompt=format("Hold LMB    /    %s    /    %d of 8",forge::eco::species_name(sim.site(aim)->species),contacts);
        color=gold;
    } else if (now<messageUntil) prompt=message;
    else if (kits()>=cost) prompt="B   Plan a timber shelter";
    else if (stock()>=unit) prompt="C   Split timber into building bundles";
    else prompt="Walk up to a tree and face the trunk";
    if (now<messageUntil && !build && !aim && !gatherSite) prompt=message;
    d->AddRectFilled({x-239,y-19},{x+239,y+58},panel,10);
    label(x,y-6,prompt,color,17,true);
    if (aim && !build) for (int j=0;j<8;++j)
        d->AddRectFilled({x-100+j*25,y+17},{x-78+j*25,y+20},j<contacts?gold:IM_COL32(77,101,97,255));
    label(x,y+29,build?"R  Rotate     B  Cancel     WASD  Move":"LMB Strike   E Gather   C Split   B Build   I Pack",good,14,true);
    if (book) {
        float left=size.x-368;
        d->AddRectFilled({left,101},{size.x-25,418},panel,9);
        label(left+18,118,"FIELD PACK     /     I  Close",gold,16);
        label(left+18,154,format("%.2f L  unprocessed wood",stock()/1000.),paper);
        label(left+18,181,format("C  Split into %lld bundles",(long long)(stock()/unit)),good);
        label(left+18,210,"1 bundle uses 50 L of timber",paper,14);
        d->AddLine({left+18,242},{size.x-44,242},good);
        label(left+18,258,"STARTER HUT     /     3 x 3 m",gold);
        label(left+18,288,"4 frame + 8 wall + 4 roof bundles",paper,14);
        label(left+18,312,format("%d ready   /   %d more needed",kits(),std::max(0,cost-kits())),good,14);
        label(left+18,345,"Find level, dry ground. Turn the",paper,14);
        label(left+18,366,"entrance uphill. Place when green.",paper,14);
        label(left+18,389,format("Shelters built   %d",int(huts.size())),gold,14);
    }
}
} // namespace bm
