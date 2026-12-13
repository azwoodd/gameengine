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
    // One north-up texture per trip. Sample the same height and four habitat channels as the world.
    constexpr int side=513;
    auto im=surface(side);
    std::vector<float> height(side*side);
    for (int z=0;z<side;++z) for (int x=0;x<side;++x)
        height[x+z*side]=float(groundY((x-256)*8,(z-256)*8));
    for (int z=0;z<side;++z) for (int x=0;x<side;++x) {
        int k=x+z*side;
        auto h=nature.field((x-256)*8,(z-256)*8);
        float slope=(height[k]-height[k-int(x>0)]+height[k]-height[k-(z>0?side:0)])/8;
        float shade=std::clamp(1.f+.64f*slope,.49f,1.4f);
        auto land=lerp(Vec3{163,150,89},Vec3{38,62,31},h[0]/255.f);
        land=lerp(land,Vec3{132,125,105},h[1]/255.f);
        land=lerp(land,Vec3{179,155,111},h[2]/255.f);
        if (std::abs(std::remainder(height[k],25.f))<.83f) shade*=.81f;
        auto color=lerp(land*shade,Vec3{31,86,115},h[3]/255.f);
        for (int c=0;c<3;++c) im.data[k*4+c]=std::uint8_t(color[c]);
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
        const auto gate=leave.update(false,store.pending(),store.failed);
        label(X,top+340,leave.wanted()?play::LeaveGate::text(gate):"Only Camp v1 tree and shelter records persist.",18,store.failed?red:muted);
        label(X,top+369,"Your pack, fires, worked logs and frames reset on leaving.",18,muted);
        label(X,top+415,"P    Resume",23,paper,.5f,true);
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
    label(88,56,snowing()?"Snow":skies[int(weather.sky)],16,muted,0);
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
    label(W-27,55,store.failed?"Save error":store.pending()?"Saving camp...":"Field resets on exit",16,store.failed?red:green,1);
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
    const double span=mapOpen?boundary:wideMap?800.:320.;
    circle(mx,my,r+6,black);
    d->PushTexture(id(chart));
    int start=d->VtxBuffer.Size;
    circle(mx,my,r,0xffffffff);
    for (int i=start;i<d->VtxBuffer.Size;++i) {
        auto& v=d->VtxBuffer[i];
        v.uv={.5f+float((feet.x+(v.pos.x/s-mx)*span/r)/4104),.5f+float((feet.z+(v.pos.y/s-my)*span/r)/4104)};
    }
    d->PopTexture();
    // Ink the streamed trees over the relief. Cull by squared distance before
    // consulting the simulation. A felled tree vanishes from the chart too.
    if (!mapOpen && !wideMap) {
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
                d->AddTriangleFilled(pt(x,y-h),pt(x-h*.54f,y),pt(x+h*.54f,y),IM_COL32(2,7,2,170));
            }
        }
    }
    ring(mx,my,r+1,brass,2);
    ring(mx,my,r+4,0x97879fb3);
    for (int i=0;i<4;++i) {
        float a=i*.5f*kPi;
        label(mx+std::sin(a)*91,my-std::cos(a)*91,dirs[i*2],16,i?paper:gold);
    }
    auto mark=[&](DVec3 pos,int art){
        auto p=play::map_mark(feet.x,feet.z,pos.x,pos.z,span);
        if (!p.visible || (!p.inside && art==10) || (art==8 && p.distance_m<.13*span)) return;
        float x=mx+float(p.x)*r,y=my+float(p.y)*r;
        circle(x,y,11,ink);
        icon(art,x,y,19);
    };
    mark({},8);
    for (const auto& hut:huts) mark(hut.p,10);
    float angle=float(bearing)*kPi/180;
    auto arrow=[&](float dx,float dy){return pt(mx+dx*std::cos(angle)-dy*std::sin(angle),my+dy*std::cos(angle)+dx*std::sin(angle));};
    d->AddTriangleFilled(arrow(0,-13),arrow(-9,9),arrow(9,9),black);
    d->AddTriangleFilled(arrow(0,-10),arrow(-6,6),arrow(6,6),gold);
    if (mapOpen) {
        label(X,my+r+43,format("%s     /     %d m radius     /     M    Close",region.c_str(),int(span)),19);
        return;
    }
    label(mx,H-23,format("%s   /   %d m",region.c_str(),int(span)),15,paper);

    if (!book && !selection.open) {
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
            if (slot.id>=Axe) icon(slot.art,x,H-68,61);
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
        // One work surface, one optional facing page. No materials are spent on a preview.
        const float x=W-760,y=115;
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
        panel(x,y,732,616);
        label(x+28,y+40,"Handcraft",32,paper,0,true);
        label(x+702,y+38,recipeBook?"B    Close book":"B    Recipe book",20,gold,1);
        line(x+24,y+75,x+708,y+75,brass);
        auto tray=ingredients();
        label(x+28,y+105,"FROM YOUR PACK",16,muted,0);
        label(x+272,y+105,"LAY OUT THE MATERIALS",16,muted,0);
        if (tray.empty()) label(x+28,y+158,"Gather with E first",18,muted,0);
        for (int i=0;i<int(tray.size());++i) {
            float v=y+157+42*i;
            const auto id=tray[i];
            int left=int(count(id));
            for (auto stack:mat) if (stack.item==id) left-=int(stack.count);
            if (row==i) fill(x+19,v-20,223,40,0x753677b0,4);
            token(id,x+42,v,36);
            label(x+68,v,play::find_item(id)->name,16,row==i?gold:paper,0);
            label(x+231,v,std::to_string(left),16,left?paper:muted,1);
        }
        for (int i=0;i<9;++i) {
            float a=x+315+96*(i%3),b=y+180+96*(i/3);
            panel(a-45,b-45,90,90,i==cell);
            if (!mat[i].item) continue;
            token(mat[i].item,a,b-8,57);
            label(a,b+29,play::find_item(mat[i].item)->name,13,paper);
            if (mat[i].count>1) label(a+35,b-30,std::to_string(mat[i].count),15,gold,1);
        }
        const auto* result=matchPattern();
        line(x+559,y+276,x+580,y+276,brass,3);
        d->AddTriangleFilled(pt(x+575,y+268),pt(x+586,y+276),pt(x+575,y+284),brass);
        panel(x+594,y+224,105,105,result!=nullptr);
        if (result) {
            auto output=result->out[0];
            token(output.item,x+647,y+275,69);
            label(x+646,y+349,play::find_item(output.item)->name,17,green);
            label(x+682,y+313,format("x%d",int(output.count)),17,paper,1);
            label(x+648,y+373,format("%.1f s",result->ticks/60.),16,muted);
        } else label(x+647,y+276,"Result",17,muted);
        label(x+489,y+458,craftNote.empty()?(result?std::string("Enter    ")+result->name:"Combine ingredients in any order"):craftNote,17,craftNote.empty()?green:red);
        line(x+23,y+504,x+709,y+504,brass);
        label(x+28,y+536,"Wheel or W / S    Select      E or LMB    Add      F    Stack      A / D    Move",17,paper,0);
        label(x+28,y+578,"R or RMB    Undo      X    Clear      Enter    Make      I    Pack      Q    Close",17,muted,0);
        if (recipeBook) {
            const auto recipe=recipeList()[page];
            auto& r=*recipe.recipe;
            constexpr const char* groups[]={"Materials","Tools","Fire","Food","Care"};
            float u=x-431;
            panel(u,y,414,492);
            label(u+25,y+38,format("%s      %02d / %02d",groups[int(r.group)],page+1,int(play::recipes().size())),17,muted,0);
            label(u+207,y+93,r.name,28,paper,.5f,true);
            for (int j=0;j<int(r.in.size());++j) {
                auto part=r.in[j];
                float b=y+155+j*55;
                token(part.item,u+51,b,46);
                label(u+89,b,play::find_item(part.item)->name,19,paper,0);
                label(u+380,b,format("%d / %d",int(count(part.item)),int(part.count)),18,
                    count(part.item)>=part.count?green:red,1);
            }
            label(u+207,y+315,format("Makes %d  %s     /     %.1f s",int(r.out[0].count),play::find_item(r.out[0].item)->name,r.ticks/60.),17,paper);
            label(u+207,y+350,recipe.preview.ok()?"Ready to make":recipe.preview.text,15,recipe.preview.ok()?green:red);
            line(u+25,y+385,u+389,y+385,brass);
            label(u+207,y+422,"Left / Right    Turn page",17,muted);
            label(u+207,y+459,"C    Easy craft",21,recipe.preview.ok()?gold:muted);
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
        if (!i) label(x+260,y+164,"Empty pack    /    Gather with E",20,muted);
        label(x+260,y+562,"Untreated water costs 1.5 health. Boil it by a fire.",17,red);
        label(x+260,y+603,"Wheel or W / S   Select     E   Use     R   Drop",17,gold);
        label(x+260,y+636,"Q   Handcraft     I   Close",17,muted);
    }
    if (!selection.open && !book) {
        if (firstPerson || aim || gatherSite || build || view.job.request) {
            ring(X,H*.5f,16,0x94ffffff,1.5f);
            circle(X,H*.5f,2,paper);
        }
        const auto& slot=belt[selection.held_slot];
        int art=slot.art;
        std::string prompt;
        float progress=-1;
        if (view.job.request) {
            prompt=format("%s    /    %.1f s    Backspace   Cancel",play::do_name(view.job.what),view.job.ticks_left/60.);
            progress=float(view.job.progress);
            d->PathArcTo(pt(X,H*.5f),22*s,-.5f*kPi,(-.5f+progress*2)*kPi,56);
            d->PathStroke(gold,0,3*s);
        } else if (build) {
            prompt=why.empty()?"LMB   Build shelter    /    16 bundles":why;
            art=10;
        } else if (status.using_request) {
            prompt=slot.action;
            progress=float(status.using_progress);
        } else if (now<messageUntil) prompt=message;
        else if (!hint.empty()) {prompt=hint; art=focus?artFor(focus->item):0;}
        else if (gatherSite) { prompt="E   Gather fallen timber"; art=2; }
        else if (slot.id==Rake && snow.cover>0) prompt="LMB   Clear snow";
        else if (slot.id==Hammer) prompt=blocked.empty()?(horizontal?"LMB   Join beam     R   Post":"LMB   Set post     R   Beam"):blocked+"    /    R   Mode";
        else if (nearKit && !aim) { art=9; prompt="F    Collect field tools"; }
        else if (usingTool() && !(aim && slot.id==Axe)) prompt=std::string("LMB   ")+slot.action;
        else if (aim) {
            auto tree=sim.record(aim);
            int contacts=tree?tree->contacts:0;
            art=11;
            prompt=format("Hold LMB    /    %s    %d of 8",forge::eco::species_name(sim.site(aim)->species),contacts);
            progress=contacts/8.f;
        } else if (kits()>=cost) { prompt="B   Plan a timber shelter"; art=10; }
        else if (stock()>=unit) { prompt="C   Split timber into bundles"; art=1; }
        if (!prompt.empty()) {
            panel(X-320,H-238,640,59);
            if (art) icon(art,X-282,H-209,42);
            label(X+12,H-211,prompt,prompt.size()>59?15.f:18.f,paper);
            if (progress>=0) {
                fill(X-140,H-191,326,5,black);
                fill(X-140,H-191,326*progress,5,gold);
            }
        }
        label(X,H-160,format("H  Fire ring    L  Add fuel    U  Eat    Y  Drink    Z  Rest %d h    X  Next target",sleepHours()),16,muted);
        label(X,H-137,build?"R   Rotate      B   Cancel      WASD   Move":
              controlsActive?"E  Gather     Q  Craft     I  Pack     N  Track     T  Tools     V  View     M  Map     P  Pause":"Click to capture mouse      /      Tab to release",16,paper);
    }
    if (fade || status.collapsed) {
        fill(0,0,W,H,IM_COL32(7,5,4,std::min(250,fade*6+downTicks*3)));
        label(X,H*.48f,status.collapsed?"You collapsed":"Resting",36,paper,.5f,true);
        label(X,H*.54f,status.collapsed?(view.job.request?"Recovering...":"E   Recover at the landing"):format("%02d:%02d",clock.hour,clock.minute),21,gold);
    }
}
} // namespace bm
