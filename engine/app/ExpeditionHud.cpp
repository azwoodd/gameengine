#include "app/Expedition.hpp"
#include "forge/gameplay/MapView.hpp"
#include <SDL3/SDL.h>
#include <imgui.h>
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdlib>

#define STB_IMAGE_STATIC
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#include "stb_image.h"

namespace bm {
namespace {
namespace play = forge::play;
using Color = ImU32;
constexpr Color ink=IM_COL32(4,3,2,231), black=IM_COL32(1,1,1,237), paper=IM_COL32(255,241,211,255),
    brass=IM_COL32(125,78,37,255), muted=IM_COL32(213,195,166,255), gold=IM_COL32(255,138,19,255),
    green=IM_COL32(195,229,145,255), red=IM_COL32(255,138,105,255);

DdsImage surface(unsigned side) {
    DdsImage im;
    im.width=im.height=side;
    im.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
    im.data.resize(4*side*side);
    im.mips.push_back({side,side,0,im.data.size(),side*4});
    return im;
}

ImTextureRef id(const std::shared_ptr<GpuUiImage>& im) {
    return ImTextureRef(static_cast<ImTextureID>(im->texture_id()));
}
}

std::string Expedition::climateZone(double lat,double lon,int elev) const {
    constexpr auto atlas="D:/WorldForge/downloads/atlas/bluemarble-2048.png";
    const double a=std::abs(lat);
    if (region=="HOLME WOOD") return "Temperate forest";
    int light=70,sand=15;
    if (fs::exists(atlas)) {
        auto data=read_file(atlas,1511379);
        require(to_hex(sha256(data))=="ae6214b078ed0864c96f74bcb10ae3021f6eb116f8059797efe0fa9ea8b89d35","Globe texture mismatch");
        int w,h,c;
        std::unique_ptr<unsigned char,decltype(&stbi_image_free)> png(
            stbi_load_from_memory(data.data(),int(data.size()),&w,&h,&c,3),stbi_image_free);
        require(png && w==2048 && h==1024,"Globe decode failed");
        std::vector<int> rgb[3];
        const int x=int((lon+180)*w/360),y=int((90-lat)*h/180);
        for (int j=-1;j<=1;++j) for (int i=-1;i<=1;++i) {
            auto p=png.get()+3*((x+i+w)%w+std::clamp(y+j,0,h-1)*w);
            if (p[2]>p[0]+20 && p[2]>p[1]+10) continue;
            for (int k=0;k<3;++k) rgb[k].push_back(p[k]);
        }
        if (!rgb[0].empty()) {
            for (auto& v:rgb) std::sort(v.begin(),v.end());
            auto mid=rgb[0].size()/2;
            light=(rgb[0][mid]+rgb[1][mid]+rgb[2][mid])/3;
            sand=rgb[0][mid]-rgb[2][mid];
        }
    }
    if ((light>150 && std::abs(sand)<35) || (a>74 && light>120)) return "Ice";
    if (a>68 || elev>std::clamp(5200-a*75,0.,4000.)+250) return "Tundra";
    if (light>92 && sand>48 && a<48) return "Desert";
    if (light>80 && sand>30) return a>=24?"Grassland":"Savanna";
    if (a<24) return light<50?"Tropical forest":"Savanna";
    if (a>=50 && (a>=56 || lon>35 || lon< -60)) return "Boreal forest";
    return light<75?"Temperate forest":"Grassland";
}

void Expedition::prepareHud(Renderer& r) {
    const auto data=read_file(fs::path(SDL_GetBasePath())/"expedition-items.png",2000000);
    require(to_hex(sha256(data))=="4ea8c257c2a556c7d28ea6816e53f3d4c3d5aa4e66e852f1cb727c63f0853685","Unexpected expedition icons");
    int w,h,n;
    std::unique_ptr<unsigned char,decltype(&stbi_image_free)> png(
        stbi_load_from_memory(data.data(),int(data.size()),&w,&h,&n,4),stbi_image_free);
    require(png && w==1254 && h==w,"Expedition atlas decode failed");
    // The UI pipeline samples one mip. Prefilter the source in premultiplied alpha.
    auto sheet=surface(320);
    for (int y=0;y<320;++y) for (int x=0;x<320;++x) {
        auto dst=sheet.data.data()+4*(x+y*320);
        int a=0, rgb[3]={};
        for (int j=0;j<4;++j) for (int i=0;i<4;++i) {
            auto p=png.get()+4*((x*4+i)*w/1280+((y*4+j)*h/1280)*w);
            for (int c=0;c<3;++c) rgb[c]+=p[c]*p[3];
            a+=p[3];
        }
        for (int c=0;c<3;++c) dst[c]=std::uint8_t(rgb[c]/std::max(a,1));
        dst[3]=std::uint8_t(a/16);
    }
    icons=r.create_ui_image(sheet,0,0);
    auto* fonts=ImGui::GetIO().Fonts;
    if (fonts->Fonts.empty()) fonts->AddFontDefault();
    if (auto win=std::getenv("WINDIR")) {
        auto load=[&](const char* name) -> ImFont* {
            auto path=fs::path(win)/"Fonts"/name;
            return fs::exists(path) ? fonts->AddFontFromFileTTF(path.string().c_str(),18) : nullptr;
        };
        bodyFont=load("seguisb.ttf");
        titleFont=load("georgia.ttf");
    }
    // Match the habitat grid at 4 m and keep the drainage lines as vectors.
    // Relief and contour *crossings* are independent of habitat tile edges.
    constexpr int side=1025;
    auto im=surface(side);
    std::vector<float> height(side*side);
    for (int z=0;z<side;++z) for (int x=0;x<side;++x)
        height[x+z*side]=float(groundY((x-512)*4,(z-512)*4));
    for (int z=0;z<side;++z) for (int x=0;x<side;++x) {
        int k=x+z*side;
        auto h=nature.field((x-512)*4,(z-512)*4);
        float west=height[k-int(x>0)],north=height[k-(z>0?side:0)];
        float dx=(height[k+int(x<side-1)]-west)/8, dz=(height[k+(z<side-1?side:0)]-north)/8;
        float shade=std::clamp(.99f+1.32f*dx+.84f*dz,.56f,1.28f);
        auto land=lerp(Vec3{176,158,103},Vec3{59,91,54},h[0]/255.f);
        land=lerp(land,Vec3{145,136,120},h[1]/255.f);
        land=lerp(land,Vec3{195,169,116},h[2]/255.f);
        auto crosses=[&](float step) {
            return std::floor(height[k]/step)!=std::floor(west/step) || std::floor(height[k]/step)!=std::floor(north/step);
        };
        if (crosses(50)) shade*=.65f;
        else if (crosses(10)) shade*=.82f;
        float water=biome=="Ice"?0.f:h[3]/255.f;
        auto color=lerp(land*shade,Vec3{36,87,112},water);
        for (int c=0;c<3;++c) im.data[k*4+c]=std::uint8_t(std::clamp(color[c],0.f,255.f));
        im.data[k*4+3]=255;
    }
    chart=r.create_ui_image(im,0,0);
}

void Expedition::hud() const {
    auto* d=ImGui::GetForegroundDrawList();
    auto size=ImGui::GetIO().DisplaySize;
    float s=std::min(size.x/1600.f,size.y/900.f)*.84f;
    if (s<=0) return;
    const float W=size.x/s,H=size.y/s,X=W*.5f;
    auto pt=[&](float x,float y){return ImVec2{x*s,y*s};};
    auto line=[&](float x,float y,float u,float v,Color c,float t=1.f){d->AddLine(pt(x,y),pt(u,v),c,t*s);};
    auto fill=[&](float x,float y,float w,float h,Color c,float r=0.f){d->AddRectFilled(pt(x,y),pt(x+w,y+h),c,r*s);};
    auto label=[&](float x,float y,std::string text,float px=17,Color color=paper,float align=.5f,bool title=false){
        auto* f=title ? titleFont : bodyFont;
        if (!f) f=ImGui::GetFont();
        float scale=std::round(px*s);
        auto box=f->CalcTextSizeA(scale,10000,0,text.c_str());
        ImVec2 p{std::round(x*s-box.x*align),std::round(y*s-box.y*.5f)};
        d->AddText(f,scale,{p.x+1,p.y+2},black,text.c_str());
        d->AddText(f,scale,p,color,text.c_str());
    };
    auto ring=[&](float x,float y,float r,Color color,float t=1.f){d->AddCircle(pt(x,y),r*s,color,72,t*s);};
    auto circle=[&](float x,float y,float r,Color c){d->AddCircleFilled(pt(x,y),r*s,c,72);};
    auto panel=[&](float x,float y,float w,float h,bool hot=false){
        if (hot) for (int i=6;i>0;--i) fill(x-i,y-i,w+2*i,h+2*i,IM_COL32(255,139,30,20),6);
        fill(x-2,y-2,w+4,h+5,black,7);
        fill(x,y,w,h,hot?IM_COL32(46,19,4,245):ink,5);
        d->AddRectFilledMultiColor(pt(x+2,y+2),pt(x+w-2,y+h-2),0x0c355c94,0x07273a53,0x41040200,0x20040200);
        d->AddRect(pt(x,y),pt(x+w,y+h),hot?gold:brass,5,0,(hot?2.f:1.f)*s);
        d->AddRect(pt(x+3,y+3),pt(x+w-3,y+h-3),hot?0x773ea4ff:0x493e7093,4);
        line(x+7,y,x+w-7,y,hot?paper:0xa6bde1fc);
    };
    auto icon=[&](int index,float x,float y,float width,bool ready=true) {
        float u=(index%4)*.25f, v=(index/4)*.25f, r=width*.5f;
        if (index==7) {
            for (int j=0;j<4;++j) {
                float h=r*(.78f-j*.117f);
                ring(x,y,h,0xff1e1720,4*s);
                ring(x,y,h,ready?(j%2?0xff6595be:0xff87b9e1):muted,2*s);
            }
            line(x-r*.1f,y+r*.28f,x+r*.76f,y+r*.61f,ready?gold:muted,3);
            return;
        }
        if (index>=16 && gearIcons) {
            v=((index-16)/4)*.5f;
            d->AddImage(id(gearIcons),pt(x-r,y-r),pt(x+r,y+r),{u+.002f,v+.004f},{u+.248f,v+.496f},
                        ready?0xffffffff:0x968f969e);
            return;
        }
        d->AddImage(id(icons),pt(x-r,y-r),pt(x+r,y+r),{u+.002f,v+.002f},{u+.248f,v+.248f},ready?0xffffffff:0x968f969e);
    };
    // Vignette under the compass, clock and hotbar, clear in the centre.
    d->AddRectFilledMultiColor(pt(0,0),pt(W,114),0xb905070a,0xb905070a,0,0);
    d->AddRectFilledMultiColor(pt(0,H-170),pt(W,H),0,0,0x9705070a,0x9705070a);
    auto weather=sky();
    const auto& clock=status.clock;
    constexpr const char* months[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
    constexpr const char* skies[]={"Clear","Cloudy","Rain","Fog"};
    if (pauseOpen) {
        constexpr const char* modes[]={"Local simulation","Clear","Overcast","Rain","Fog","Snow"};
        const float top=H*.5f-228;
        fill(0,0,W,H,IM_COL32(5,9,13,131));
        panel(X-318,top,636,456);
        icon(8,X-250,top+63,75);
        label(X-188,top+46,"Expedition paused",36,paper,0,true);
        label(X-188,top+85,region,17,muted,0);
        line(X-284,top+120,X+284,top+120,brass);
        label(X-275,top+164,"Local time",22,paper,0);
        label(X+275,top+164,format("Left    %02d:%02d    Right",clock.hour,clock.minute),22,gold,1);
        label(X-275,top+214,"Weather",22,paper,0);
        label(X+275,top+214,std::string("Down    ")+modes[forecast]+"    Up",22,gold,1);
        line(X-284,top+257,X+284,top+257,brass);
        label(X-275,top+294,store.failed?"Camp save failed":store.pending()?"Saving camp...":"Camp saved",19,store.failed?red:green,0);
        label(X+275,top+294,"G    Return to globe",22,store.failed||store.pending()?muted:gold,1);
        const auto gate=departure();
        label(X,top+340,leave.wanted()?play::LeaveGate::text(gate):"Camp, pack, fires and survival progress are saved here.",18,store.failed?red:muted);
        label(X,top+369,std::abs(latitude)>=60?(winterLight?"K    Winter light preview on":"K    Preview winter light"):"Timber and frames are saved. Unfinished hauls are set down.",18,muted);
        label(X,top+415,"Esc   /   Tab   /   P    Resume",23,paper,.5f,true);
        return;
    }
    const bool night=clock.hour<6 || clock.hour>=19;
    if (night) {
        circle(50,38,17,paper);
        circle(57,32,15,ink);
    } else {
        for (int i=0;i<12;++i) {
            float a=i*kPi/6, x=std::cos(a),y=std::sin(a);
            line(46+18*x,37+18*y,46+23*x,37+23*y,gold,2);
        }
        circle(46,37,14,gold);
    }
    if (weather.sky!=play::Sky::Clear) {
        for (int i=0;i<3;++i) circle(43+i*12,47-(i==1?6:0),i==1?14.f:10.f,0xffc5c7c4);
        if (weather.rain_pct) for(int i=0;i<4;++i) line(44+i*8,59,41+i*8,65,0xffffcd8e,2);
        if (weather.sky==play::Sky::Fog) for(int i=0;i<2;++i) line(33,60+i*4,76,60+i*4,paper,2);
    }
    label(88,29,format("%.1f\xc2\xb0""C",weather.temperature*.1),24,paper,0);
    label(88,56,snow.cover>.01f?format("%.0f cm snow",100*snowDepth(feet.x,feet.z)):skies[int(weather.sky)],16,muted,0);
    line(183,17,183,66,brass);
    label(207,28,format("%02d:%02d",clock.hour,clock.minute),28,paper,0,true);
    label(207,57,format("%d %s   /   Day %lld",clock.day_of_month,months[clock.month-1],(long long)clock.day),16,paper,0);
    constexpr const char* dirs[]={"N","NE","E","SE","S","SW","W","NW"};
    line(X-313,36,X+313,36,brass);
    for (int a=0;a<360;a+=5) {
        auto tick=play::tape_mark(a,bearing,66);
        if (!tick.visible) continue;
        float x=X+float(tick.x)*313;
        bool major=a%45==0;
        line(x,32,x,major?44.f:39.f,major?paper:muted,major?2.f:1.f);
        if (major) label(x,19,dirs[a/45],20,a==0?gold:paper);
        if (a%15==0 && std::abs(x-X)>27) label(x,55,std::to_string(a),14,muted);
    }
    d->AddTriangleFilled(pt(X-6,30),pt(X+6,30),pt(X,40),gold);
    label(X,56,format("%03d\xc2\xb0",int(std::lround(bearing))%360),17,gold);
    icon(9,W-224,43,52);
    label(W-27,28,format("I    Pack     %.1f kg",view.pack.mass_g*.001),19,paper,1);
    label(W-27,55,store.failed?"Save error":store.pending()?"Saving camp...":"Camp v2   /   Autosave",16,store.failed?red:green,1);
    // Vitals use the real fractional levels. Only the adjacent number is rounded.
    const play::Meter meters[]={status.health,status.hunger,status.thirst,status.energy};
    constexpr Color colors[]={0xff1618bd,0xff1854c5,0xffc67012,0xff237655};
    for (int i=0;i<4;++i) {
        auto m=meters[i];
        float y=H-179+44*i;
        fill(45,y-11,190,22,ink,7);
        d->AddRect(pt(45,y-11),pt(235,y+11),brass,6);
        for (int j=0;j<8;++j) {
            float x=61+21*j,w=19*std::clamp(8.f*m.value/m.max-j,0.f,1.f);
            fill(x,y-6,19,12,0x9b23221e);
            if (w>0) { fill(x,y-6,w,12,colors[i]); line(x,y-5,x+w,y-5,0x98ffffff); }
        }
        circle(40,y,22,black);
        ring(40,y,20,colors[i],2);
        icon(12+i,40,y,30);
        label(248,y,format("%d / %d",m.shown(),m.max/1000),16,paper,0);
    }
    label(25,H-262,format("Warmth   %.0f%%      Feels %.1f C",view.warmth*100,view.felt*.1),17,view.warmth<.35?red:paper,0);
    fill(25,H-242,204,7,ink);
    fill(25,H-242,204*float(view.warmth),7,view.warmth<.35?red:gold);
    if (view.warmth<.35) label(25,H-292,view.warmth<=0?"Freezing! Losing health":"Cold   /   Find fire or shelter",18,red,0);
    // North-up relief. Use a textured disc with camera, camp and hut marks in the same frame.
    const float mx=mapOpen?X:W-132,my=mapOpen?H*.47f:H-149,r=mapOpen?H*.338f:102;
    if (mapOpen) {
        fill(0,0,W,H,0x97050201);
        label(X,my-r-46,"Expedition map",31,paper,.5f,true);
    }
    const double span=mapOpen?boundary/(1<<mapZoom):wideMap?800.:320.;
    circle(mx,my,r+6,black);
    d->PushTexture(id(chart));
    int start=d->VtxBuffer.Size;
    circle(mx,my,r,0xffffffff);
    for (int i=start;i<d->VtxBuffer.Size;++i) {
        auto& v=d->VtxBuffer[i];
        v.uv={.5f+float((feet.x+(v.pos.x/s-mx)*span/r)/4100),.5f+float((feet.z+(v.pos.y/s-my)*span/r)/4100)};
    }
    d->PopTexture();
    // Ink the streamed trees over the relief. Cull by squared distance before
    // consulting the simulation. A felled tree vanishes from the chart too.
    if (mapOpen) {
        auto river=[&](int key) {
            return Vec3{float(((key%513-256)*8.-feet.x)*r/span),float(((key/513-256)*8.-feet.z)*r/span),0};
        };
        for (auto& [a,b]:streamBeds) {
            auto p=river(a),q=river(b);
            if (dot(p,p)>r*r || dot(q,q)>r*r) continue;
            d->AddLine(pt(mx+p.x,my+p.y),pt(mx+q.x,my+q.y),IM_COL32(83,179,206,225),s*1.7f);
        }
    }
    if (!wideMap || mapOpen) {
        const float scale=r/float(span);
        for (const auto& [key,cluster]:clusters) {
            auto delta=cluster.center-feet;
            if (delta.x*delta.x+delta.z*delta.z>(span+200)*(span+200)) continue;
            for (const auto& tree:cluster.sites) {
                auto q=local(tree.anchor.ecef)-feet;
                if (q.x*q.x+q.z*q.z>(span-6)*(span-6)) continue;
                if (sim.state_of(tree.key())!=play::TreeState::Standing) continue;
                float x=mx+float(q.x)*scale,y=my+float(q.z)*scale;
                float h=std::clamp(tree.dims.height_mm*.00017f,1.2f,3.5f);
                if (mapOpen && !mapZoom) {
                    d->AddRectFilled(pt(x-.52f,y-.52f),pt(x+.52f,y+.52f),IM_COL32(20,45,15,139));
                    continue;
                }
                d->AddTriangleFilled(pt(x,y-h),pt(x-h*.54f,y),pt(x+h*.54f,y),IM_COL32(2,7,2,170));
            }
        }
    }
    ring(mx,my,r+1,brass,2);
    ring(mx,my,r+4,0x97879fb3);
    for (int i=0;i<4;++i) {
        float a=i*.5f*kPi;
        label(mx+std::sin(a)*(r-15),my-std::cos(a)*(r-15),dirs[i*2],16,i?paper:gold);
    }
    auto mark=[&](DVec3 pos,int art){
        auto p=play::map_mark(feet.x,feet.z,pos.x,pos.z,span);
        if (!p.visible || (!p.inside && art==10) || (art==8 && p.distance_m<.13*span)) return;
        float x=mx+float(p.x)*r,y=my+float(p.y)*r;
        circle(x,y,11,ink);
        icon(art,x,y,19);
    };
    mark({},8);
    if (mapOpen) {
        for (auto& [_,camp]:session->state().fires) {
            auto p=metres(camp.at);
            mark({p.x,p.y,p.z},camp.lit?15:10);
        }
        if (destination) mark({destination->x,destination->y,destination->z},11);
    }
    for (const auto& hut:huts) mark(hut.p,10);
    float angle=float(bearing)*kPi/180;
    auto arrow=[&](float dx,float dy){return pt(mx+dx*std::cos(angle)-dy*std::sin(angle),my+dy*std::cos(angle)+dx*std::sin(angle));};
    d->AddTriangleFilled(arrow(0,-13),arrow(-9,9),arrow(9,9),black);
    d->AddTriangleFilled(arrow(0,-10),arrow(-6,6),arrow(6,6),gold);
    if (mapOpen) {
        label(X,my+r+43,format("%s     /     %d m radius     /     Wheel   Zoom     M   Close",region.c_str(),int(span)),19);
        return;
    }
    label(mx,H-23,format("%s   /   %d m",region.c_str(),int(span)),15,paper);

    if (!book && !selection.open) {
        label(28,84,biome+"    /    "+difficulty,17,paper,0);
        panel(24,98,470,task.empty()?81:113);
        label(43,119,format("FIRST NIGHT     %d / 6",int(std::popcount(goals))),16,gold,0);
        label(43,151,objective,18,paper,0);
        if (!task.empty()) label(43,184,task+(track?"    N   Change":"    N   Track"),16,green,0);
        if (destination) {
            const auto a=play::bearing_to(feet.x,feet.z,destination->x,destination->z);
            const auto tick=play::tape_mark(a,bearing,66);
            if (tick.visible) {
                float x=X+float(tick.x)*313;
                d->AddTriangleFilled(pt(x-5,73),pt(x+5,73),pt(x,65),green);
            }
        }
    }
    auto carried=hotbar();
    panel(X-423,H-118,846,98);
    for (int i=0;i<10;++i) {
        float x=X+(i-4.5f)*83;
        const auto& slot=belt[i];
        bool chosen=carried[i]>0 && selection.held_slot==i;
        panel(x-39,H-111,78,84,chosen);
        if (carried[i]>0) {
            if (slot.id>=Axe || slot.id==play::item::Rope) icon(slot.art,x,H-68,61);
            else {
                std::string name=slot.name;
                if (name.size()>9) name=name.substr(0,name.find(' '));
                label(x,H-68,name,15,paper);
                label(x,H-44,std::to_string(carried[i]),17,gold);
            }
        }
        label(x-31,H-100,std::to_string((i+1)%10),16,chosen?gold:muted,0);
    }
    if (selection.open) {
        const float x=W-245,y=307;
        const Slot* page=toolsPage?tools:belt;
        label(x,y+245,toolsPage?"Field tools    /    T":"Actions    /    Q",19,paper,.5f,true);
        circle(x,y,219,black);
        circle(x,y,215,ink);
        ring(x,y,216,brass,2);
        ring(x,y,211,brass);
        for (int i=0;i<10;++i) {
            const auto& slot=page[i];
            float a=i*kPi/5,dx=std::sin(a),dy=-std::cos(a);
            bool hot=selection.hover==i;
            if (hot) {
                auto flags=d->Flags;
                d->Flags &= ~ImDrawListFlags_AntiAliasedFill;
                for (int j=-18;j<18;++j) {
                    float p=a+j*kPi/180, q=p+kPi/180;
                    auto point=[&](float b,float radius){return pt(x+radius*std::sin(b),y-radius*std::cos(b));};
                    d->AddQuadFilled(point(p,104),point(p,214),point(q,214),point(q,104),0xdf072151);
                }
                d->Flags=flags;
                d->PathArcTo(pt(x,y),214*s,a-.6f*kPi,a-.4f*kPi,18);
                d->PathStroke(gold,0,3*s);
            }
            float b=a-kPi/10;
            line(x+std::sin(b)*104,y-std::cos(b)*104,x+std::sin(b)*213,y-std::cos(b)*213,brass);
            icon(slot.art,x+dx*154,y+dy*154,65,slot.id==Hands || count(slot.id)>0);
            label(x+dx*194,y+dy*194,std::to_string((i+1)%10),16,hot?gold:paper);
        }
        circle(x,y,104,black);
        ring(x,y,105,brass,2);
        int i=selection.hover;
        icon(i<0?belt[selection.held_slot].art:page[i].art,x,y-29,64,i<0 || selection.hover_ready);
        label(x,y+22,i<0?"Select item":page[i].name,21,paper,.5f,true);
        label(x,y+51,i<0?"Move mouse":selection.hover_ready?(toolsPage?"Release T":"Release Q"):"Out of stock",16,selection.hover_ready?gold:muted);
        circle(x+float(selection.pointer_x)*104,y+float(selection.pointer_y)*104,5,gold);
    } else if (book && cookbook) {
        // Q keeps its silhouette. The outer ring changes with the pack and nearby station.
        const float x=W-376,y=415;
        auto token=[&](play::ItemId id,float a,float b,float width) {
            using namespace forge::play;
            if (id==item::Stone || id==item::Flake) {
                d->AddQuadFilled(pt(a-.36f*width,b+.08f*width),pt(a-.2f*width,b-.24f*width),
                    pt(a+.2f*width,b-.28f*width),pt(a+.35f*width,b+.18f*width),0xff8a8e94);
                d->AddTriangleFilled(pt(a-.36f*width,b+.08f*width),pt(a+.2f*width,b-.28f*width),
                    pt(a-.05f*width,b+.06f*width),0xffd1d1cb);
                line(a-.28f*width,b+.13f*width,a+.29f*width,b+.2f*width,brass,3);
            } else if (id==item::Stick || id==item::Fibre || id==item::Tinder) {
                for (int j=-2;j<=2;++j) {
                    float off=j*.056f*width;
                    line(a-.22f*width+off,b+.28f*width,a+.21f*width+1.8f*off,b-.27f*width,
                        id==item::Stick?0xff50749c:id==item::Fibre?0xff72afaf:paper,width*.05f);
                }
                line(a-.1f*width,b-.09f*width,a+.12f*width,b+.09f*width,brass,4);
            } else if (id==item::Cord || id==item::Rope) {
                for (int j=0;j<4;++j) ring(a,b+(j-1.5f)*width*.066f,width*.23f,0xff74adde,2.5f);
            } else icon(artFor(id),a,b,width);
        };
        auto tray=ingredients();
        auto context=contextActions();
        const int n=int(tray.size()+context.size());
        circle(x,y,302,black);
        circle(x,y,297,ink);
        ring(x,y,301,brass,2);
        ring(x,y,293,brass);
        ring(x,y,181,brass,2);
        auto arc=[&](float a,float radius) {return pt(x+std::sin(a)*radius,y-std::cos(a)*radius);};
        if (!n) label(x,y-233,"E    Gather materials first",19,muted);
        for (int i=0;i<n;++i) {
            const float angle=i*2*kPi/n,half=n==1?.46f:kPi/n;
            const bool selected=i==row;
            if (selected) {
                auto previous=d->Flags;
                d->Flags&=~ImDrawListFlags_AntiAliasedFill;
                for (int j=0;j<64;++j) {
                    float p=angle-half+j*half/32,q=p+half/32;
                    d->AddQuadFilled(arc(p,183),arc(p,292),arc(q,292),arc(q,183),0x9624537a);
                }
                d->Flags=previous;
                d->PathArcTo(pt(x,y),294*s,angle-half-kPi*.5f,angle+half-kPi*.5f,64);
                d->PathStroke(gold,0,3*s);
            }
            if (n>1) d->AddLine(arc(angle-half,182),arc(angle-half,293),brass,s);
            const float a=x+237*std::sin(angle),b=y-237*std::cos(angle);
            if (i<int(tray.size())) {
                const auto id=tray[i];
                int left=int(count(id));
                for (auto stack:mat) if (stack.item==id) left-=int(stack.count);
                token(id,a,b-10,48);
                label(a,b+25,format("%s  %d",play::find_item(id)->name,left),15,left?(selected?gold:paper):muted);
            } else {
                auto& action=context[i-tray.size()];
                icon(rackPage?artFor(action.second.item):action.second.what==play::Do::Tie?7:action.second.what==play::Do::Fill?6:action.second.what==play::Do::Pick?artFor(focus->item):2,a,b-10,48);
                label(a,b+25,action.first,16,selected?gold:green);
            }
        }
        if (rackPage) {
            auto& choice=context[std::clamp(row,0,n-1)];
            bool issued=choice.second.what==play::Do::ReturnTool;
            label(x,y-115,"TOOL RACK",20,gold);
            icon(artFor(choice.second.item),x,y-36,94);
            label(x,y+42,choice.first,23,paper);
            label(x,y+87,issued?"E   Return tool":"E   Take tool",19,green);
            label(x,y+342,"W / S or mouse    Select      G    Close",18,paper);
        } else {
        auto* pattern=recipeBook?recipeList()[page].recipe:nullptr;
        label(x,y-146,focus && focus->kind==play::TargetKind::Fire?"AT THE FIRE":"HANDCRAFT",16,gold);
        for (int i=0;i<9;++i) {
            float a=x+72*(i%3-1),b=y+72*(i/3-1)-9;
            panel(a-32,b-32,64,64,i==cell);
            if (!mat[i].item) {
                if (pattern && i<int(pattern->in.size())) {
                    auto part=pattern->in[i];
                    label(a,b-8,play::find_item(part.item)->name,13,muted);
                    label(a,b+11,format("x%d",int(part.count)),16,count(part.item)>=part.count?gold:red);
                }
                continue;
            }
            token(mat[i].item,a,b-3,44);
            label(a,b+21,play::find_item(mat[i].item)->name,11,paper);
            if (mat[i].count>1) label(a+26,b-20,std::to_string(mat[i].count),14,gold,1);
        }
        auto* result=matchPattern();
        if (result) {
            const auto out=result->out.front();
            label(x,y+119,format("%d  %s   /   %.1f s",int(out.count),play::find_item(out.item)->name,result->ticks/60.),17,green);
            label(x,y+145,"Enter   Make",16,gold);
        } else label(x,y+123,pattern?"Any order   /   Z   Fill grid":"B    Recipe book",18,paper);
        if (!craftNote.empty()) label(x,y+327,craftNote,18,red);
        label(x,y+355,"Mouse or wheel   Select      E / LMB   Add      R / RMB   Undo",16,paper);
        label(x,y+383,"A D   Square     F   Stack     X   Clear     B   Book     Q   Close",16,muted);
        if (recipeBook) {
            const auto recipe=recipeList()[page];
            auto& r=*recipe.recipe;
            constexpr const char* groups[]={"Materials","Tools","Fire","Food","Care"};
            const float u=x-697,v=y-151;
            panel(u,v,373,302);
            label(u+186,v+29,format("%s     %02d / %02d",groups[int(r.group)],page+1,int(play::recipes().size())),16,muted);
            label(u+186,v+66,r.name,25,paper,.5f,true);
            for (int j=0;j<int(r.in.size());++j) {
                const auto part=r.in[j];
                float a=u+186+(j-(r.in.size()-1)*.5f)*113;
                token(part.item,a,v+118,45);
                label(a,v+149,play::find_item(part.item)->name,14,paper);
                label(a,v+171,format("%d / %d",int(count(part.item)),int(part.count)),16,count(part.item)>=part.count?green:red);
            }
            label(u+186,v+207,recipe.preview.ok()?format("Makes %d  %s",int(r.out[0].count),play::find_item(r.out[0].item)->name):recipe.preview.text,15,recipe.preview.ok()?green:red);
            line(u+20,v+230,u+353,v+230,brass);
            label(u+186,v+264,"Left / Right   Page     Z   Fill     C   Easy craft",16,gold);
        }
        }
    } else if (book) {
        const float x=W-550,y=95;
        panel(x,y,520,670);
        icon(9,x+55,y+49,60);
        label(x+100,y+35,"Field pack",30,paper,0,true);
        label(x+100,y+70,format("%.1f / %.0f kg      %.1f / %.0f L",view.pack.mass_g*.001,session->rules().pack.max_mass_g*.001,
                view.pack.bulk_cm3*.001,session->rules().pack.max_bulk_cm3*.001),18,muted,0);
        int i=0,first=std::max(0,row-11);
        for (auto [id,n]:session->state().pack) {
            const int j=i++;
            if (j<first || j>=first+12) continue;
            float b=y+126+36*(j-first);
            if (j==row) fill(x+18,b-17,484,34,0x753677b0,4);
            if (artFor(id)) icon(artFor(id),x+46,b,32);
            const auto& def=*play::find_item(id);
            label(x+80,b,def.name,19,row==j?gold:paper,0);
            label(x+480,b,format("%lld    /    %.2f kg",(long long)n,n*def.mass_g*.001),17,muted,1);
        }
        for (auto& [id,l]:session->state().logs) if (l.where==play::Where::Pack) {
            const int j=i++;
            if (j<first || j>=first+12) continue;
            float b=y+126+36*(j-first);
            if (j==row) fill(x+18,b-17,484,34,0x753677b0,4);
            label(x+80,b,format("Quarter log   %.2f m",l.timber.length_mm*.001),19,row==j?gold:paper,0);
            label(x+480,b,format("%.2f kg",play::log_g(l,session->rules())*.001),17,muted,1);
        }
        if (!i) label(x+260,y+164,"Empty pack    /    Gather with E",20,muted);
        label(x+260,y+562,"Untreated water costs 1.5 health. Boil it by a fire.",17,red);
        label(x+260,y+603,"Wheel or W / S   Select     E   Use     R   Drop",17,gold);
        label(x+260,y+636,"Q   Handcraft     I   Close",17,muted);
    }
    if (!selection.open && !book) {
        if (firstPerson || aim || !timberHint.empty() || build || view.job.request) {
            ring(X,H*.5f,16,0x94ffffff,1.5f);
            circle(X,H*.5f,2,paper);
        }
        const auto& slot=belt[selection.held_slot];
        int art=slot.art;
        std::string prompt;
        float progress=-1;
        if (view.job.request) {
            if (view.job.strokes) {  // strokes so far, with the one on its way
                prompt=format("%s    /    %d to go",play::do_name(view.job.what),view.job.left);
                progress=(float(view.job.strokes-view.job.left)+float(view.job.progress))/view.job.strokes;
            } else {
                prompt=format("%s    /    %.1f s    Backspace   Cancel",play::do_name(view.job.what),view.job.ticks_left/60.);
                progress=float(view.job.progress);
            }
            d->PathArcTo(pt(X,H*.5f),22*s,-.5f*kPi,(-.5f+progress*2)*kPi,56);
            d->PathStroke(gold,0,3*s);
        } else if (build || view.rope.tied || view.shoulder) {
            prompt=timberHint;
            art=0;
        } else if (status.using_request) {
            prompt=slot.action;
            progress=float(status.using_progress);
        } else if (now<messageUntil) prompt=message;
        else if (!timberHint.empty()) {prompt=timberHint;art=0;}
        else if (hungNear && !aim) {
            const auto* site=sim.site(hungNear);
            auto p=site?local(site->anchor.ecef):feet;
            prompt=format("Lodged tree    /    Supporting trunk at %03d degrees",int(play::bearing_to(feet.x,feet.z,p.x,p.z))%360);
        } else if (!groundHint.empty()) {prompt=groundHint;art=0;}
        else if (nearKit && !aim) { art=9; prompt="F   Take all tools    /    G   Take or return one"; }
        else if (aim && (selection.held==Hands || selection.held==Axe || selection.held==play::item::StoneAxe)) {
            auto tree=sim.record(aim);
            const int contacts=tree?tree->contacts:0, goal=sim.rules().contacts_to_fell;
            const int scale=play::Rules::punches_per_contact, done=contacts*scale+sim.punches(aim);
            const auto name=forge::eco::species_name(sim.site(aim)->species);
            art=11;
            prompt=selection.held==Hands ?
                format("LMB   Punch %s    %d / %d     Axe is %d times faster",name,done,goal*scale,scale) :
                format("LMB   Fell %s    %d / %d",name,contacts,goal);
            progress=float(done)/(goal*scale);
        } else if (!hint.empty()) {prompt=hint; art=focus?artFor(focus->item):0;}
        else if (slot.id==Hammer) prompt="B   Build with nearby or carried timber";
        else if (usingTool()) prompt=std::string("LMB   ")+slot.action;
        if (!prompt.empty()) {
            panel(X-320,H-238,640,59);
            if (art) icon(art,X-282,H-209,42);
            label(X+12,H-211,prompt,prompt.size()>59?15.f:18.f,paper);
            if (progress>=0) {
                fill(X-140,H-191,326,5,black);
                fill(X-140,H-191,326*progress,5,gold);
            }
        }
        if (view.rope.tied) {
            const auto& rope=view.rope;
            label(X,H-160,rope.hand?std::string("Walk backwards or turn to swing it"):format("%.2f m slack    /    %.0f N    /    Look at a second piece to lash them together",rope.slack_m,rope.tension_n),16,gold);
        } else if (build) label(X,H-160,format("%s    /    %03d degrees    /    R   Post or beam    C or scroll   Rotate",horizontal?"Beam":"Post",(360-turn*15)%360),16,gold);
        else if (view.shoulder) label(X,H-160,stackGhost.id?"Look away from the pile to put down separately":"Aim at nearby timber to stack it",16,gold);
        else if (focus && focus->kind==play::TargetKind::Log && selection.held==play::item::Rope)
            label(X,H-160,"LMB   Tie, then walk to haul     Look at a second piece, C   Lash them together     X   Next",16,gold);
        else if (focus && focus->kind==play::TargetKind::Log && !view.job.request && groundHint.empty()) {
            const bool saw=selection.held==Saw,edge=selection.held==Axe || selection.held==play::item::StoneAxe;
            label(X,H-160,saw && cutMode==CutMode::Across?"C   Next size     R   Change cut     E   Carry, drag or pack     X   Next":
                saw || edge?"R   Change cut     E   Carry, drag or pack     9   Rope     X   Next":
                "1   Axe splits     2   Saw cuts across     B   Lift to build     9   Rope     X   Next",16,gold);
        }
        else label(X,H-160,format("H  Fire ring    L  Add fuel    U  Eat    Y  Drink    Z  Rest %d h    X  Next target",sleepHours()),16,muted);
        label(X,H-137,build?"LMB   Place      B   Cancel      WASD   Move":
              controlsActive?"E  Gather     Q  Craft     I  Pack     N  Track     T  Tools     V  View     M  Map     Esc  Pause":"Click to capture mouse      /      Esc  Pause",16,paper);
    }
    if (fade || status.collapsed) {
        fill(0,0,W,H,IM_COL32(7,5,4,std::min(250,fade*6+downTicks*3)));
        label(X,H*.48f,status.collapsed?"You collapsed":"Resting",36,paper,.5f,true);
        label(X,H*.54f,status.collapsed?(view.job.request?"Recovering...":"E   Recover at the landing"):format("%02d:%02d",clock.hour,clock.minute),21,gold);
    }
}
} // namespace bm
