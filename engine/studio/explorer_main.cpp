// Standalone RPF-inspired explorer for the BobbinMill store. Read-only, no Game or PhysicsWorld.
#include "studio/Catalogue.hpp"
#include "render/Renderer.hpp"
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <imgui.h>
#include <imgui_impl_sdl3.h>
#include <array>
#include <cstdio>
#include <fstream>
#include <memory>
#include <nlohmann/json.hpp>

#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"

using namespace bm;
namespace {
struct Edge {Vec3 a,b;};
struct Preview {
    std::vector<Edge> edges;
    std::vector<std::string> details;
    AABB bounds;
    std::string error;
    std::string digest;
    std::unique_ptr<DdsImage> dds;
    std::shared_ptr<GpuUiImage> image;
    int mip=0, channel=0, uploaded_mip=-1, uploaded_channel=-1;
    float zoom=1.f; ImVec2 pan{0,0};
    std::array<float,4> image_rect{};
    void clear(){edges.clear();details.clear();bounds=AABB{};error.clear();digest.clear();
        dds.reset();image.reset();mip=0;uploaded_mip=uploaded_channel=-1;zoom=1.f;pan={0,0};}
    void edge(Vec3 a,Vec3 b){edges.push_back({a,b});}
    template<class Point>
    void triangles(const std::vector<std::uint32_t>& indices, std::size_t first, std::size_t count, Point point) {
        // Sample up to ~3000 triangles; inspector does not duplicate full mesh buffers.
        const auto triangles=count/3;
        const auto stride=std::max<std::size_t>(1,(triangles+2999)/3000);
        for(std::size_t t=0;t<triangles;t+=stride){
            auto i=first+t*3;
            if(i+2>=indices.size())break;
            auto a=point(indices[i]),b=point(indices[i+1]),c=point(indices[i+2]);
            edge(a,b);edge(b,c);edge(c,a);
        }
    }
    void box(const AABB& b){
        if(!b.valid())return;
        Vec3 p[8];
        for(int i=0;i<8;++i)p[i]={i&1?b.max.x:b.min.x,i&2?b.max.y:b.min.y,i&4?b.max.z:b.min.z};
        for(int i=0;i<8;++i)for(int bit:{1,2,4})if(!(i&bit))edge(p[i],p[i^bit]);
    }
    void inspect(const RevisionStore& store,const std::string& d,int lod){
        clear();digest=d;
        try{
            auto payload=store.read_object(d);
            auto tag=le32(payload,0);
            char magic[5]={char(tag),char(tag>>8),char(tag>>16),char(tag>>24),0};
            details.push_back(format("%s | %zu bytes (verified payload)",magic,payload.size()));
            const std::string type=magic;
            if(type=="MSH2"||type=="GEO1"){
                auto m=parse_mesh(payload);bounds=m.bounds;
                details.push_back(format("%zu vertices | %zu indices | %zu LODs",m.vertices.size(),m.indices.size(),m.lods.size()));
                if(!m.lods.empty()){
                    auto n=std::min<std::size_t>(static_cast<std::size_t>(std::max(0,lod)),m.lods.size()-1);
                    const auto& level=m.lods[n];
                    details.push_back(format("LOD %zu | error %.4f m",n,level.error_m));
                    // Allocate a global triangle budget across submeshes, not 3000 for every slot.
                    std::size_t total=0;for(const auto& range:level.submeshes)total+=range.count/3;
                    auto stride=std::max<std::size_t>(1,(total+2999)/3000);
                    std::size_t ordinal=0;
                    auto pos=[&](std::uint32_t i){const auto& v=m.vertices.at(i);return Vec3{v.px,v.py,v.pz};};
                    for(const auto& range:level.submeshes)for(std::size_t t=0;t<range.count/3;++t,++ordinal){
                        if(ordinal%stride)continue;
                        std::size_t i=static_cast<std::size_t>(range.first)+t*3;
                        auto a=pos(m.indices.at(i)),b=pos(m.indices.at(i+1)),c=pos(m.indices.at(i+2));
                        edge(a,b);edge(b,c);edge(c,a);
                    }
                }
            }else if(type=="COL1"){
                auto c=parse_col1(payload);bounds=c.bounds;
                details.push_back(format("Collision kind %d | surface %s",int(c.kind),surface_name(c.surface)));
                details.push_back(format("%zu vertices | %zu indices",c.vertices.size(),c.indices.size()));
                if(c.kind==CollisionKind::Mesh)triangles(c.indices,0,c.indices.size(),[&](auto i){return c.vertices.at(i);});
                else{box(c.bounds);details.push_back("Box or convex bounds preview (not hull triangles)");}
            }else if(type=="DDS "){
                auto t=parse_dds(payload);
                details.push_back(format("%u x %u | DXGI %u | %zu mips",t.width,t.height,unsigned(t.format),t.mips.size()));
                for(std::size_t i=0;i<t.mips.size();++i){const auto& m=t.mips[i];details.push_back(format("Mip %zu: %u x %u (%zu bytes)",i,m.width,m.height,m.size));}
                dds=std::make_unique<DdsImage>(std::move(t));
            }else throw DataError("Unsupported payload type");
        }catch(const std::exception& e){error=e.what();edges.clear();}
    }
    bool upload(Renderer& renderer){
        if(!dds)return true;
        if(mip==uploaded_mip&&channel==uploaded_channel)return bool(image);
        image.reset();uploaded_mip=mip;uploaded_channel=channel;
        try{image=renderer.create_ui_image(*dds,static_cast<std::uint32_t>(mip),channel);error.clear();}
        catch(const std::exception& e){error=e.what();}
        return bool(image);
    }
    void draw_texture(Renderer& renderer){
        if(!dds)return;
        bool changed=ImGui::SliderInt("Mip level",&mip,0,int(dds->mips.size())-1);
        const char* channels[]={"RGBA on checkerboard","RGB (ignore alpha)","Alpha (greyscale)"};
        changed|=ImGui::Combo("Channels",&channel,channels,3);
        if(changed){zoom=1;pan={0,0};}
        if(ImGui::Button("Fit texture")){zoom=1;pan={0,0};}
        ImGui::SameLine();ImGui::TextUnformatted("Wheel: zoom | drag: pan");
        if(!upload(renderer))return;
        ImGui::Text("%u x %u | uploaded %llu bytes (one mip)",image->width,image->height,
                    (unsigned long long)image->bytes);
        auto p=ImGui::GetCursorScreenPos(),avail=ImGui::GetContentRegionAvail();
        ImVec2 size{std::max(64.f,avail.x),std::max(64.f,std::min(480.f,avail.y))};
        ImGui::InvisibleButton("##texture",size);
        if(ImGui::IsItemHovered())zoom=std::clamp(zoom*std::pow(1.2f,ImGui::GetIO().MouseWheel),.1f,32.f);
        if(ImGui::IsItemActive()&&ImGui::IsMouseDragging(0)){
            pan.x+=ImGui::GetIO().MouseDelta.x;pan.y+=ImGui::GetIO().MouseDelta.y;
        }
        auto* dl=ImGui::GetWindowDrawList();
        dl->PushClipRect(p,{p.x+size.x,p.y+size.y},true);
        for(int y=0;y<int(size.y);y+=16)for(int x=0;x<int(size.x);x+=16){
            int c=((x/16+y/16)%2)?75:45;
            dl->AddRectFilled({p.x+float(x),p.y+float(y)},{p.x+float(x+16),p.y+float(y+16)},IM_COL32(c,c,c,255));
        }
        float scale=std::min(size.x/image->width,size.y/image->height)*zoom;
        ImVec2 lo{p.x+(size.x-image->width*scale)*.5f+pan.x,p.y+(size.y-image->height*scale)*.5f+pan.y};
        image_rect={lo.x,lo.y,image->width*scale,image->height*scale};
        dl->AddImage(ImTextureRef(static_cast<ImTextureID>(image->texture_id())),lo,
                     {lo.x+image->width*scale,lo.y+image->height*scale});
        dl->PopClipRect();
    }
    void draw(float& yaw,float& pitch){
        if(edges.empty()||!bounds.valid())return;
        auto p=ImGui::GetCursorScreenPos();
        auto avail=ImGui::GetContentRegionAvail();
        ImVec2 size{std::max(60.f,avail.x),std::max(120.f,std::min(380.f,avail.y))};
        auto* dl=ImGui::GetWindowDrawList();
        dl->AddRectFilled(p,{p.x+size.x,p.y+size.y},IM_COL32(23,27,33,255),4);
        dl->PushClipRect(p,{p.x+size.x,p.y+size.y},true);
        const auto center=bounds.center();
        ImGui::InvisibleButton("##model_view",size);
        if(ImGui::IsItemHovered())zoom=std::clamp(zoom*std::pow(1.2f,ImGui::GetIO().MouseWheel),.1f,32.f);
        if(ImGui::IsItemActive()&&ImGui::IsMouseDragging(0)){
            if(ImGui::GetIO().KeyShift){pan.x+=ImGui::GetIO().MouseDelta.x;pan.y+=ImGui::GetIO().MouseDelta.y;}
            else{yaw+=ImGui::GetIO().MouseDelta.x*.01f;pitch=std::clamp(pitch+ImGui::GetIO().MouseDelta.y*.01f,-kPi*.49f,kPi*.49f);}
        }
        float factor=0.42f*std::min(size.x,size.y)*zoom/std::max(0.01f,length(bounds.extent()));
        auto project=[&](Vec3 v){
            v=v-center;v=Quat::yaw(yaw).rotate(v);
            v=Quat::axis_angle({1,0,0},pitch).rotate(v);
            return ImVec2{p.x+size.x*.5f+pan.x+v.x*factor,p.y+size.y*.5f+pan.y-v.y*factor};
        };
        for(const auto& e:edges)dl->AddLine(project(e.a),project(e.b),IM_COL32(118,205,182,175),1.f);
        dl->PopClipRect();
    }
};
struct Explorer {
    Renderer& renderer;
    RevisionStore store;
    std::shared_ptr<Revision> revision;
    studio::Catalogue cat;
    Preview preview;
    std::vector<std::uint32_t> rows;
    int kind=0,lod=0;std::uint32_t selected=studio::none;
    char query[256]{};
    std::string status;
    float yaw=.45f,pitch=.35f;
    explicit Explorer(fs::path root,Renderer& r):renderer(r),store(std::move(root)){}
    void search(){
        if(!revision){rows.clear();return;}
        rows=studio::filter(kind==0?cat.asset_keys:kind==1?cat.material_keys:cat.placement_keys,query);
    }
    void reload(){
        try{
            auto active=store.active();
            if(!active)throw DataError("No active revision");
            auto r=store.load(*active);
            studio::Catalogue next;next.rebuild(*r);
            revision=std::move(r);cat=std::move(next);
            selected=studio::none;preview.clear();search();status="Metadata loaded. Payloads checked only on demand.";
        }catch(const std::exception& e){status=std::string("Reload failed; previous index retained: ")+e.what();}
    }
    // Command-line selection (V1.5 evidence runs); same state the list selection uses.
    bool select(int k,const std::string& id){
        if(!revision)return false;
        const auto& r=*revision;
        kind=k;query[0]=0;search();selected=studio::none;preview.clear();
        if(k==0){auto it=r.asset_index.find(id);if(it!=r.asset_index.end())selected=it->second;}
        else if(k==1){for(std::uint32_t i=0;i<r.materials.size();++i)if(r.materials[i].id==id){selected=i;break;}}
        else{auto it=r.placement_index.find(id);if(it!=r.placement_index.end())selected=it->second;}
        return selected!=studio::none;
    }
    // Inspect one payload of the current selection: mesh|collision (models), base|normal|orm|splat (materials).
    bool inspect_object(const std::string& object){
        if(!revision||selected==studio::none)return false;
        const auto& r=*revision;std::string d;
        if(kind==0){const auto& a=r.assets[selected];d=object=="collision"?a.collision:a.mesh;}
        else if(kind==1){const auto& m=r.materials[selected];
            d=object=="normal"?m.tex_normal:object=="orm"?m.tex_orm:object=="splat"?m.tex_splat:m.tex_base;}
        if(d.empty())return false;
        preview.inspect(store,d,lod);return preview.error.empty();
    }
    void object_button(const char* label,const std::string& digest){
        if(digest.empty())return;
        ImGui::PushID(label);
        if(ImGui::Button(label))preview.inspect(store,digest,lod);
        ImGui::SameLine();ImGui::TextWrapped("%.20s",digest.c_str());
        ImGui::PopID();
    }
    void ui(){
        const auto& io=ImGui::GetIO();
        ImGui::SetNextWindowPos({0,0});ImGui::SetNextWindowSize(io.DisplaySize);
        ImGui::Begin("BobbinMill Asset Explorer",nullptr,ImGuiWindowFlags_NoMove|ImGuiWindowFlags_NoResize|ImGuiWindowFlags_NoCollapse);
        if(ImGui::Button("Reload active revision"))reload();
        ImGui::SameLine();ImGui::TextWrapped("%s",status.c_str());
        if(revision){
            const auto& r=*revision;
            ImGui::Text("World %s | revision %.16s",r.world.c_str(),r.digest.c_str());
            ImGui::Text("%zu assets | %zu materials | %zu placements | %zu owner cells",r.assets.size(),r.materials.size(),r.placements.size(),cat.cells.size());
            const char* kinds[]={"Models / collision","Materials / textures","Placements"};
            if(ImGui::Combo("Type",&kind,kinds,3)){selected=studio::none;preview.clear();search();}
            if(ImGui::InputText("Filter",query,sizeof(query)))search();
            ImGui::Text("%zu matching entries",rows.size());
            ImGui::BeginChild("Entries",{std::max(180.f,io.DisplaySize.x*.42f),0},true);
            ImGuiListClipper clip;clip.Begin(static_cast<int>(rows.size()));
            while(clip.Step())for(int n=clip.DisplayStart;n<clip.DisplayEnd;++n){
                auto i=rows[n];
                const std::string& name=kind==0?r.assets[i].id:kind==1?r.materials[i].name:r.placement_ids[i];
                ImGui::PushID(static_cast<int>(i));
                if(ImGui::Selectable(name.c_str(),selected==i)){selected=i;preview.clear();}
                ImGui::PopID();
            }
            ImGui::EndChild();ImGui::SameLine();ImGui::BeginChild("Details",{0,0},true);
            if(selected!=studio::none){
                if(kind==0){
                    const auto& a=r.assets[selected];
                    ImGui::TextWrapped("Model %s",a.id.c_str());
                    ImGui::Text("Instances %u",cat.uses[selected]);
                    ImGui::SliderInt("Requested LOD",&lod,0,7);
                    object_button("Inspect model / LOD",a.mesh);object_button("Inspect collision",a.collision);
                    for(auto mi:a.materials)if(mi<r.materials.size())ImGui::TextWrapped("Material %s",r.materials[mi].name.c_str());
                }else if(kind==1){
                    const auto& m=r.materials[selected];
                    ImGui::TextWrapped("Material %s (%s)",m.name.c_str(),m.id.c_str());
                    ImGui::Text("Metal %.2f | roughness %.2f",m.metallic,m.roughness);
                    object_button("Base texture",m.tex_base);object_button("Normal texture",m.tex_normal);
                    object_button("ORM texture",m.tex_orm);object_button("Splat texture",m.tex_splat);
                }else{
                    const auto& p=r.placements[selected];
                    ImGui::TextWrapped("%s",r.placement_ids[selected].c_str());
                    ImGui::TextWrapped("Asset %s",r.assets[p.asset].id.c_str());
                    ImGui::Text("X %.2f | Y %.2f | Z %.2f",p.position.x,p.position.y,p.position.z);
                    ImGui::Text("Cell [%d, %d] | scale %.3f",p.cell_x,p.cell_z,p.scale);
                    if(ImGui::Button("Inspect referenced model")){kind=0;selected=p.asset;preview.clear();query[0]=0;search();}
                }
            }
            if(!preview.digest.empty()){
                ImGui::Separator();ImGui::TextWrapped("Object %s",preview.digest.c_str());
                if(!preview.error.empty())ImGui::TextWrapped("Payload error: %s",preview.error.c_str());
                if(preview.dds){
                    if(ImGui::TreeNode("DDS metadata / all mip sizes")){
                        for(const auto& line:preview.details)ImGui::TextUnformatted(line.c_str());
                        ImGui::TreePop();
                    }
                    preview.draw_texture(renderer);
                }else for(const auto& line:preview.details)ImGui::TextUnformatted(line.c_str());
                if(!preview.edges.empty()){
                    ImGui::SliderFloat("Orbit",&yaw,-kPi,kPi);
                    ImGui::SliderFloat("Tilt",&pitch,-kPi*.5f,kPi*.5f);
                    ImGui::TextUnformatted("Sampled wireframe, not full shaded preview");
                    if(ImGui::Button("Frame model")){preview.zoom=1;preview.pan={0,0};}
                    ImGui::TextUnformatted("Drag: orbit | Shift+drag: pan | wheel: zoom");
                    preview.draw(yaw,pitch);
                }
            }
            ImGui::EndChild();
        }else ImGui::TextUnformatted("No index loaded. Check the store path and reload.");
        ImGui::End();
    }
};
}
int main(int argc,char** argv){
    // Usage: BobbinMillExplorer STORE [d3d11|d3d12|vulkan] [--asset|--material|--placement UUID]
    //        [--object mesh|collision|base|normal|orm|splat] [--lod N] [--mip N] [--channel rgba|rgb|alpha]
    //        [--screenshot OUT.png] [--report OUT.json]
    if(argc<2){std::fprintf(stderr,"Usage: BobbinMillExplorer STORE [d3d11|d3d12|vulkan] [--asset|--material|--placement UUID] "
                                   "[--object NAME] [--lod N] [--mip N] [--channel rgba|rgb|alpha] "
                                   "[--screenshot OUT.png] [--report OUT.json]\n");return 2;}
    std::string auto_id,auto_object="mesh";int auto_kind=-1,auto_lod=0;fs::path auto_shot,auto_report;
    std::string backend_arg;int auto_mip=0,auto_channel=0;
    for(int i=2;i<argc;++i){
        std::string a=argv[i];
        auto value=[&]()->std::string{if(i+1>=argc)throw std::runtime_error("missing value for "+a);return argv[++i];};
        try{
            if(a=="--asset"){auto_kind=0;auto_id=value();}
            else if(a=="--material"){auto_kind=1;auto_id=value();}
            else if(a=="--placement"){auto_kind=2;auto_id=value();}
            else if(a=="--object")auto_object=value();
            else if(a=="--lod")auto_lod=std::stoi(value());
            else if(a=="--mip"){auto_mip=std::stoi(value());if(auto_mip<0)throw std::runtime_error("negative mip");}
            else if(a=="--channel"){
                auto c=value();if(c=="rgba")auto_channel=0;else if(c=="rgb")auto_channel=1;
                else if(c=="alpha")auto_channel=2;else throw std::runtime_error("channel must be rgba, rgb or alpha");
            }
            else if(a=="--screenshot")auto_shot=value();
            else if(a=="--report")auto_report=value();
            else if(i==2&&a.rfind("--",0)!=0)backend_arg=a;
            else{std::fprintf(stderr,"unknown argument %s\n",a.c_str());return 2;}
        }catch(const std::exception& e){std::fprintf(stderr,"%s\n",e.what());return 2;}
    }
    RenderSettings settings;
#if D3D11_SUPPORTED
    settings.backend=Backend::D3D11;
#else
    settings.backend=Backend::Vulkan;
#endif
    if(!backend_arg.empty()){
        const std::string& b=backend_arg;
        if(b=="d3d11")settings.backend=Backend::D3D11;
        else if(b=="d3d12")settings.backend=Backend::D3D12;
        else if(b=="vulkan")settings.backend=Backend::Vulkan;
        else return 2;
    }
    settings.msaa=1;settings.shadow_resolution=256;settings.vsync=true;
    if(!SDL_Init(SDL_INIT_VIDEO|SDL_INIT_EVENTS))return 4;
    SDL_Window* window=SDL_CreateWindow("BobbinMill Asset Explorer",1200,800,SDL_WINDOW_RESIZABLE|SDL_WINDOW_HIGH_PIXEL_DENSITY);
    if(!window){SDL_Quit();return 4;}
    int rc=0;
    {
        Renderer renderer;
        if(!renderer.init(window,settings)){rc=5;}
        else{
            IMGUI_CHECKVERSION();ImGui::CreateContext();
            auto& io=ImGui::GetIO();io.IniFilename=nullptr;io.BackendRendererName="bobbin_diligent";
            io.BackendFlags|=ImGuiBackendFlags_RendererHasVtxOffset|ImGuiBackendFlags_RendererHasTextures;
            ImGui::StyleColorsDark();
            ImGui_ImplSDL3_InitForOther(window);
            Explorer explorer{fs::path(argv[1]),renderer};explorer.reload();
            bool running=true;Camera cam;Lighting light;
            int frame=0;nlohmann::json report={{"store",argv[1]},{"selection",auto_id},{"object",auto_object}};
            light.sun_intensity=0.f;light.shadow_strength=0.f;
            while(running){
                SDL_Event e;
                while(SDL_PollEvent(&e)){
                    ImGui_ImplSDL3_ProcessEvent(&e);
                    if(e.type==SDL_EVENT_QUIT||e.type==SDL_EVENT_WINDOW_CLOSE_REQUESTED)running=false;
                    if(e.type==SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED&&e.window.data1>0&&e.window.data2>0)
                        renderer.resize(e.window.data1,e.window.data2);
                }
                if(!running)break;
                if(SDL_GetWindowFlags(window)&SDL_WINDOW_MINIMIZED){SDL_Delay(50);continue;}
                if(frame==2&&auto_kind>=0){
                    explorer.lod=auto_lod;
                    bool selected=explorer.select(auto_kind,auto_id);
                    bool inspected=selected&&(auto_kind==2||explorer.inspect_object(auto_object));
                    if(inspected&&explorer.preview.dds){
                        explorer.preview.mip=auto_mip;explorer.preview.channel=auto_channel;
                        inspected=explorer.preview.upload(renderer);
                        if(auto image=explorer.preview.image)report["texture"]={{"mip",auto_mip},{"channel",auto_channel},
                            {"width",image->width},{"height",image->height},{"gpu_bytes",image->bytes}};
                    }
                    report["selected"]=selected;report["inspected"]=inspected;
                    report["details"]=explorer.preview.details;report["error"]=explorer.preview.error;
                    report["digest"]=explorer.preview.digest;report["edges"]=explorer.preview.edges.size();
                    if(!selected||!inspected)rc=10;
                }
                const bool shoot=!auto_shot.empty()&&frame==12;
                renderer.begin_frame(cam,light,0);
                ImGui_ImplSDL3_NewFrame();ImGui::NewFrame();explorer.ui();ImGui::Render();
                if(shoot)renderer.request_capture();
                renderer.end_frame();
                if(shoot){
                    if(explorer.preview.image)report["texture"]["screen_rect"]=explorer.preview.image_rect;
                    std::vector<std::uint8_t> px;int w=0,h=0;
                    if(renderer.take_capture(px,w,h)){
                        for(std::size_t i=3;i<px.size();i+=4)px[i]=255;
                        if(stbi_write_png(auto_shot.string().c_str(),w,h,4,px.data(),w*4))report["screenshot"]=auto_shot.string();
                        else rc=10;
                    }else rc=10;
                }
                ++frame;
                if((!auto_shot.empty()||!auto_report.empty())&&frame>12){
                    if(!auto_report.empty()){
                        std::ofstream f(auto_report,std::ios::binary);f<<report.dump(2);f.close();
                        if(!f){std::fprintf(stderr,"Could not write report\n");rc=10;}
                    }
                    running=false;
                }
            }
            explorer.preview.clear();
            ImGui_ImplSDL3_Shutdown();renderer.shutdown();ImGui::DestroyContext();
        }
    }
    SDL_DestroyWindow(window);SDL_Quit();return rc;
}
