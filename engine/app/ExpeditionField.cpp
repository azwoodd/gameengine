#include "app/Expedition.hpp"
#include "app/FieldGlove.hpp"
#include "anim/SkinnedMesh.hpp"
#include "gameplay/Game.hpp"
#include <algorithm>
#include <cmath>

namespace bm {
namespace {
Quat pitch(float a) { return Quat::axis_angle({1,0,0},a); }
Quat bank(float a) { return Quat::axis_angle({0,0,1},a); }
Mat4 bend(Vec3 p, Quat q) { return Mat4::translation(-p)*Mat4::trs(p,q,1); }

struct Figure {
    SkinnedMesh skin;
    std::shared_ptr<GpuMesh> mesh;
    std::shared_ptr<GpuMaterial> material;
    std::vector<const GpuMaterial*> slots;
    std::vector<MeshVertex> posed;
    std::vector<Mat4> pose;

    void draw(Renderer& renderer, Mat4 m, bool shadow=true, GpuMesh* alternate=nullptr) {
        auto* target=alternate?alternate:mesh.get();
        if (!pose.empty()) {
            skin_vertices(skin,pose,posed);
            renderer.update_mesh_vertices(*target,posed.data(),posed.size());
        }
        DrawInstance di;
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

struct Expedition::FieldArt {
    FieldGlove glove;
    std::shared_ptr<GpuMesh> cropped;
    Figure survivor, gear[8], wildlife[2];
};

void Expedition::loadField(Renderer& r) {
    // The local pack never enters a landing's identity or its save journal.
    const fs::path root="D:/WorldForge/assets/field-v1";
    if (!fs::exists(root/"index.json")) return;
    auto pack=std::make_shared<FieldArt>();
    const auto index=TripJson::parse(read_file(root/"index.json",8192));
    auto bytes=[&](const std::string& path,size_t limit) {
        auto b=read_file(root/path,limit);
        require(index.at(path)==to_hex(sha256(b)),"field asset hash: "+path);
        return b;
    };
    auto load=[&](Figure& fig,const std::string& name,unsigned size,unsigned joints) {
        fig.skin=parse_skm1(bytes(name+".skm",12000000));
        require(fig.skin.joint_names.size()==joints && fig.skin.base.material_slots.size()==1,"field mesh layout");
        if (joints!=1) fig.pose.resize(joints);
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
    load(pack->survivor,"survivor",2048,17);
    pack->glove.make(r);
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
    field=std::move(pack);
    BM_INFO("field: skinned survivor, 8 hand tools, hind and fox loaded");
}

void Expedition::camera(Camera& cam,Game& game,float alpha) const {
    if (status.collapsed && game.spawned()) {
        float k=std::min(1.f,downTicks/76.f);
        cam.position=feet+DVec3{0,1.63-1.36*k*k,0};
        cam.forward=(Quat::yaw(facing)*pitch(-.6f*k)).rotate({0,0,-1});
        return;
    }
    if (!firstPerson || !game.spawned() || game.possession()!=Possession::OnFoot) return;
    auto& c=game.character();
    const auto& rig=game.camera_rig();
    cam.position=lerp(c.previous_position(),c.position(),double(alpha))+DVec3{0,1.634,0};
    cam.forward=(Quat::yaw(rig.yaw())*pitch(rig.pitch())).rotate({0,0,-1});
}

double Expedition::floorAt(DVec3 p,double guess) const {
    RayHit hit;
    if (physics.raycast({p.x,guess+1.5,p.z},{0,-3.f,0},hit,false) && hit.normal.y>.50f &&
        hit.user!=treeTag && hit.user!=(0x4855ull<<48)) return hit.point.y;
    return guess;
}

void Expedition::wildlife(Game& game) {
    if (!field || !temperate) return;
    // Short-range residents of the landing. They do not respawn on a tile swap.
    for (int i=0;i<2;++i) {
        auto& a=fauna[i];
        const bool deer=i==0;
        if (!a.spawned) {
            if (!game.character().grounded()) continue;
            for (int j=0;j<24;++j) {
                DVec3 p{(deer?-1:1)*(deer?3.70+.65*(j%6):.65+.65*(j%6)),0,-(deer?7.:5.)-1.25*(j/6)};
                if (nature.field(p.x,p.z)[3]>25) continue;
                p.y=groundY(p.x,p.z);
                bool free=true;
                for (auto [key,_]:trunks)
                    if (length(local(sim.site(key)->anchor.ecef)-p)<1.6) free=false;
                if (!free) continue;
                p.y=floorAt(p,p.y);
                a.home=a.p=a.prev=p;
                a.yaw=deer?-2.14f:2.23f;
                a.pause=deer?540:330;
                a.spawned=true;
                break;
            }
            continue;
        }
        a.prev=a.p;
        auto away=a.p-feet;
        float d=float(length(away));
        if (d>92.f) continue;
        float threshold=now-lastSwing<15 ? 18.f : game.character().state()==MoveState::Run ? 9.f : deer ? 5.35f:3.4f;
        if (d<threshold) a.alarm=deer?182:142;
        else if (a.alarm) --a.alarm;
        float desired=a.yaw, speed=0;
        if (a.alarm) {
            desired=std::atan2(float(-away.x),float(-away.z));
            speed=deer?4.65f:3.2f;
            a.pause=180;
        } else if (a.pause>0) --a.pause;
        else {
            auto delta=a.home-a.p;
            if (length(delta)>6.) desired=std::atan2(float(-delta.x),float(-delta.z));
            else desired+=.45f*std::sin(float(now%3600)*.018f+i);
            speed=deer?.71f:.49f;
            if ((now+93*i)%367==0) a.pause=260;
        }
        float turn=wrap_angle(desired-a.yaw);
        a.yaw+=std::clamp(turn,-.065f,.065f);
        if (std::abs(turn)>1.f) speed*=.21f;
        a.speed+=std::clamp(speed-a.speed,-.13f,.095f);
        auto dir=Quat::yaw(a.yaw);
        DVec3 f(dir.rotate({0,0,-1})), side(dir.rotate({1,0,0}));
        if (a.speed>.005f) {
            auto p=a.p+f*(a.speed/60.);
            RayHit hit;
            auto test=p+f*(deer?.95:.52);
            if (nature.field(test.x,test.z)[3]>42 || std::abs(groundY(test.x,test.z)-p.y)>.92 ||
                physics.raycast(p+DVec3{0,deer?.65:.235,0},Vec3(test-p),hit,false)) {
                a.yaw+=1.7f;
                a.speed=0;
                a.alarm=0;
                a.pause=25;
            } else {
                a.p=p;
                a.stride+=a.speed/60*(deer?4.4f:8.1f)/(1+.20f*a.speed);
            }
        }
        if (a.speed>.005f || now%12==i) {
            double len=deer?.35:.145, width=deer?.116:.057;
            double front=floorAt(a.p+f*len,a.p.y), rear=floorAt(a.p-f*len,a.p.y);
            double l=floorAt(a.p-side*width,a.p.y), rr=floorAt(a.p+side*width,a.p.y);
            a.p.y+=(.5*(front+rear)-a.p.y)*.45;
            a.pitch+=.22f*(std::clamp(float(std::atan2(front-rear,len*2)),-.43f,.43f)-a.pitch);
            a.roll+=.2f*(std::clamp(float(std::atan2(rr-l,width*2)),-.29f,.29f)-a.roll);
        }
    }
}

void Expedition::drawField(Renderer& r,const Camera& cam,Game& game,float alpha) {
    const float time=(float(now%36000)+alpha)/60;
    auto& art=*field;
    if (!hasGear && length(bench-cam.position)<60.) {
        for (int i=0;i<8;++i) {
            Vec3 anchor=Vec3(bench-cam.position)+Vec3{(i-3.5f)*.204f,.78f,.152f};
            art.gear[i].draw(r,Mat4::trs(anchor,Quat::yaw(.87f)*pitch(-.08f),1));
        }
    }
    for (int i=0;i<2;++i) {
        auto& a=fauna[i];
        if (!a.spawned) continue;
        bool deer=i==0;
        Vec3 pos(lerp(a.prev,a.p,double(alpha))-cam.position);
        if (!cam.frustum.sphere_visible(pos,2.3f) || length(pos)>95) continue;
        auto& fig=art.wildlife[i];
        auto& pose=fig.pose;
        const float scale=deer?1.51f:.60f;
        const float walk=std::min(1.f,a.speed*2.1f), run=std::clamp((a.speed-1)*.5f,0.f,1.f);
        float bob=.008f*std::sin(time*2.65f+i)+walk*(.018f+.02f*run)*std::sin(a.stride*2);
        float graze=a.alarm?0:(1-walk)*std::clamp(std::sin(time*.76f+i*2)*2.f,0.f,1.f);
        pose[0]=Mat4::translation({0,bob*scale,0});
        pose[1]=bend(Vec3{0,.55f,-.19f}*scale,
                Quat::yaw(.18f*std::sin(time*1.17f))*pitch((a.alarm?.075f:0)-graze*(deer?1.18f:.82f)))*pose[0];
        pose[2]=bend(Vec3{0,.79f,-.31f}*scale,pitch(-.37f*graze+.052f*std::sin(time*3.1f)))*pose[1];
        pose[3]=bend(Vec3{0,.48f,.31f}*scale,Quat::yaw((deer?.15f:.30f)*std::sin(time*3.1f))*pitch(-.16f*run))*pose[0];
        for (int j=0;j<4;++j) {
            float side=j%2==0 ? -1.f:1.f;
            float angle=a.stride+(j==0||j==3 ? 0.f:kPi)+(j>=2?.22f:0.f);
            float swing=walk*std::sin(angle)*(.32f+.33f*run);
            float lift=walk*std::max(0.f,std::cos(angle))*(.45f+.56f*run);
            auto hip=Vec3{side*.068f,.48f,j<2?-.18f:.25f}*scale;
            auto knee=Vec3{side*.068f,.235f,j<2?-.18f:.31f}*scale;
            pose[4+2*j]=bend(hip,pitch(swing+lift*.46f));
            pose[5+2*j]=bend(knee,pitch(-lift))*pose[4+2*j];
        }
        fig.draw(r,Mat4::trs(pos,Quat::yaw(a.yaw)*pitch(a.pitch)*bank(a.roll),1));
    }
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

    const bool tool=usingTool();
    const float phase=std::clamp((float(now-std::max(lastSwing,lastWork))+alpha)/26.f,0.f,1.f);
    const float hit=std::pow(std::sin(kPi*std::pow(phase,.73f)),2.f);
    const bool low=selection.held==Saw || selection.held==Knife || selection.held==Chisel;
    float yaw=actor.previous_yaw()+wrap_angle(actor.yaw()-actor.previous_yaw())*alpha;
    if (selection.held==Hammer) yaw=facing;
    auto origin=Vec3(lerp(actor.previous_position(),actor.position(),double(alpha))-cam.position);
    auto world=Mat4::trs(origin,Quat::yaw(yaw),1);
    auto& pose=player.pose;
    auto heldMesh=[&](Vec3 grip,Quat q,Mat4 parent,bool shadow){
        // Shaft centres measured at the handle section in each converted FBX.
        constexpr Vec3 centres[]={{.013f,0,.008f},{0,0,.036f},{-.005f,0,.011f},{},
                                  {0,0,-.004f},{-.016f,0,-.004f},{0,0,-.057f},{}};
        auto i=selection.held-Axe;
        float size=i==0?.82f:1.f;
        art.gear[i].draw(r,Mat4::translation(-centres[i])*Mat4::trs(grip,q,size)*parent,shadow);
    };
    // A separate view model stays in front of close bark. Scaling the whole
    // assembly about the eye preserves its projection and all finger contacts.
    if (firstPerson && rig.mode()==CameraMode::Follow) {
        if (!tool && hit<.01f) return;
        auto view=Mat4::trs({},Quat::yaw(rig.yaw())*pitch(rig.pitch()),.43f);
        float sway=.005f*std::sin(time*2)+.009f*std::min(1.f,actor.horizontal_speed())*std::sin(time*9);
        const bool longTool=selection.held==Rake || selection.held==Hoe || selection.held==Pick;
        float roll=longTool?-.09f:.25f;
        Vec3 grip{.315f+.005f*hit,-.221f+sway+.077f*hit-(tool?0.f:.21f*(1-hit)),-.565f-hit*.174f};
        Quat handle=bank(roll+.82f*hit)*pitch((low?-.66f:longTool?-.81f:-.32f)+hit*.13f)*Quat::yaw(.14f*hit);
        auto elbow=view.transform_point({.53f,-.38f,-.022f});
        art.glove.draw(r,Mat4::trs(grip,handle,1)*view,true,elbow);
        if (tool) heldMesh(grip,handle,view,false);
        return;
    }
    if (tool || hit>.001f) {
        int arm=tool || swings%2 ? 8:5;
        float side=arm==8?1.f:-1.f;
        Vec3 shoulder=joints[arm].transform_point({});
        const float swing=std::sin(time*6.8f)*std::min(.15f,actor.horizontal_speed()*.043f);
        Quat upper=bank(.155f*side)*pitch(.095f+swing+1.23f*hit);
        Quat fore=Quat::yaw(.075f*side)*pitch(.50f+swing+1.14f*hit);
        Quat handle=bank(-.105f+.67f*hit)*pitch((low?-1.33f:-1.18f)+swing+.65f*hit);
        Quat hand=fore;
        Vec3 elbow=shoulder+upper.rotate({0,-.29f,0});
        Vec3 wrist=elbow+fore.rotate({0,-.26f,0});
        for (int j=arm;j<arm+3;++j) {
            auto use=Mat4::translation(-bind[j])*Mat4::trs(j==arm?shoulder:j==arm+1?elbow:wrist,j==arm?upper:j==arm+1?fore:hand,1);
            for (int k=0;k<4;++k) for (int c=0;c<3;++c)
                pose[j].m[k][c]+=(use.m[k][c]-pose[j].m[k][c])*(tool?1.f:hit);
        }
        if (tool) {
            auto cuff=pose[9].transform_point({.244f,1.03f,-.022f});
            auto attach=cuff-handle.rotate(FieldGlove::wrist);
            art.glove.draw(r,Mat4::trs(attach,handle,1)*world,false,world.transform_point(elbow));
            heldMesh(attach,handle,world,true);
        }
    }
    player.draw(r,world,true,tool?art.cropped.get():nullptr);
}
} // namespace bm

namespace bm {
void Expedition::studyFrame() {
    const int step=(int(std::round(facing*4/kPi))+8)%8;
    auto front=DVec3(Quat::yaw(facing).rotate({0,0,-1}));
    DVec3 p=feet+front*2.1;
    p.x=std::round(p.x*4)*.25;
    p.z=std::round(p.z*4)*.25;
    p.y=floorAt(p,groundY(p.x,p.z));
    double ground=p.y;
    p.y+=1.16;
    proposal={p,!horizontal,step,~0u};
    blocked.clear();
    if (horizontal) {
        // Joists run from the closest post head along the current 45 degree axis.
        double closest=2.0;
        bool found=false;
        for (const auto& wood:frameWood) if (wood.post) {
            auto delta=wood.pos-p;
            double d=length(delta);
            if (d>=closest) continue;
            closest=d;
            found=true;
            p=wood.pos;
        }
        if (!found) { blocked="Aim at a post to join a beam"; return; }
        proposal.pos=p+DVec3{0,1.32,0}+DVec3(Quat::yaw(step*kPi/4).rotate({0,0,-1.25f}));
    } else {
        // A second upright snaps below a free end without accumulating rounding errors.
        for (const auto& wood:frameWood) if (!wood.post) {
            for (float s:{-1.25f,1.25f}) {
                auto end=wood.pos+DVec3(Quat::yaw(wood.turn*kPi/4).rotate({0,-1.32f,s}));
                if (length(end-p)<.52 && std::abs(end.y-ground-1.16)<.11) proposal.pos=end;
            }
        }
    }
    for (const auto& wood:frameWood)
        if (length(proposal.pos-wood.pos)<.36) { blocked="Joint occupied"; return; }
    if (!kits()) blocked="Process timber first";
    else if (frameWood.size()>=96) blocked="Frame limit reached";
    else if (nature.field(p.x,p.z)[3]>35 || std::abs(ground-feet.y)>1.) blocked="Choose dry, level ground";
    else if (std::hypot(p.x,p.z)>boundary-3 || std::hypot(p.x,p.z)<.9) blocked="Leave the landing clear";
    else {
        RayHit hit;
        if (physics.raycast(feet+DVec3{0,1,0},Vec3(proposal.pos-feet-DVec3{0,1,0}),hit,false) &&
            hit.user!=0x4652) blocked="Obstructed";
    }
}

void Expedition::setMember(Member m) {
    auto size=m.post?Vec3{.07f,1.25f,.07f}:Vec3{.07f,.07f,1.25f};
    m.body=physics.add_static(PhysicsWorld::box_shape(size),m.pos,Quat::yaw(m.turn*kPi/4),.7f,0x4652);
    frameWood.push_back(m);
}

size_t Expedition::nearbyMember() const {
    size_t result=frameWood.size();
    double best=2.;
    auto eye=feet+DVec3{0,1.35,0};
    auto dir=DVec3(Quat::yaw(facing).rotate({0,0,-1}));
    for (size_t i=0;i<frameWood.size();++i) {
        auto delta=frameWood[i].pos-eye;
        double d=length(delta);
        if (d<best && dot(dir,delta)>.35*d) { result=i; best=d; }
    }
    return result;
}

void Expedition::fieldWork() {
    auto reach=DVec3(Quat::yaw(facing).rotate({0,0,-1.28f}));
    auto target=feet+reach;
    auto tool=selection.held;
    if (tool==Hammer) {
        if (!blocked.empty()) return notify(blocked);
        setMember(proposal);
        notify("Frame trial    /    1 bundle reserved");
    } else if (tool==Chisel) {
        size_t j=nearbyMember();
        if (j<frameWood.size()) {
            physics.remove(frameWood[j].body);
            frameWood.erase(frameWood.begin()+j);
            return notify("Joint released    /    Bundle returned");
        }
        for (const auto& [key,tree]:sim.records()) {
            if (tree.state!=forge::play::TreeState::Cleared || removedStumps.contains(key)) continue;
            if (length(target-local(tree.fall.pivot))<1.26) {
                removedStumps.insert(key);
                return notify("Stump cut flush");
            }
        }
        notify("Face a stump or frame joint");
    } else if (tool==Pick) {
        std::vector<Rock>* group=nullptr;
        size_t index=0;
        double best=1.25;
        for (auto& [_,cluster]:clusters) for (size_t j=0;j<cluster.rocks.size();++j) {
            auto& rock=cluster.rocks[j];
            double dist=length(rock.p-target)-rock.scale*.58;
            if (rock.body!=~0u && dist<best && dot(rock.p-feet,reach)>0) {
                group=&cluster.rocks; index=j; best=dist;
            }
        }
        if (!group) return notify("Face a nearby boulder");
        auto& rock=(*group)[index];
        impactAt=rock.p+DVec3{0,.39,0}; impactTick=now; impactType=Pick;
        if (++rock.strikes<4) return notify(format("Breaking stone    /    %d of 4",rock.strikes));
        if (nature.quarried.size()>=96) return notify("Stone trial limit reached");
        nature.quarried.push_back(rock.p);
        physics.remove(rock.body);
        group->erase(group->begin()+index);
        session->support_changed();
        ++stones;
        notify("Stone recovered");
    } else {
        if (nature.patches.size()>=64) return notify("Clearing trial limit reached");
        if (nature.field(target.x,target.z)[3]>35) return notify("Find dry ground");
        target.y=floorAt(target,groundY(target.x,target.z));
        if (std::abs(target.y-feet.y)>.76) return notify("Move closer");
        impactAt=target; impactTick=now; impactType=tool;
        if (tool==Rake && snow.cover>0) {
            markSnow(target,facing,true);
            return notify("Snow cleared");
        }
        for (auto& patch:nature.patches) {
            if (length(target-patch.center)>.68) continue;
            if (tool==Hoe && !patch.soil) { patch.soil=true; return notify("Soil turned"); }
            return notify("Already cleared");
        }
        nature.patches.push_back({target,tool==Rake?1.37:.81,tool==Hoe});
        if (tool==Knife) { ++cuts; notify("Brush trimmed"); }
        else notify(tool==Hoe?"Soil turned":"Ground raked");
    }
}
} // namespace bm
