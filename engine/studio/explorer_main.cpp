// Standalone RPF-inspired explorer for the BobbinMill store. Read-only, no Game or PhysicsWorld.
// V1.5: shaded/textured model preview with collision overlay, LOD table, readable names (WorldBuilder's
// source/worldbuilder/names.json), hierarchy, dependencies, source provenance, and explicit hand-offs to Studio
// (Locate: one select+frame request in store/studio_inbox, only when Studio is listening) and WorldBuilder
// (Open in Blender: store/studio_selection.json, the same message Studio's "Send selection to Blender" writes).
#include "studio/Catalogue.hpp"
#include "render/Renderer.hpp"
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <imgui.h>
#include <imgui_impl_sdl3.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <map>
#include <memory>
#include <nlohmann/json.hpp>

#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"

using namespace bm;
using nlohmann::json;
namespace {
constexpr std::size_t kMaxShadedTriangles = 40000;   // CPU-projected, painter-sorted; one preview at a time
constexpr std::uint32_t kPreviewTexturePx = 256;     // largest mip uploaded per material slot for the model view
constexpr std::uintmax_t kMaxSidecar = 64ull << 20;

json read_json_bounded(const fs::path& p) {
    std::error_code ec;
    auto size = fs::file_size(p, ec);
    if (ec || size > kMaxSidecar) return json();
    std::ifstream f(p, std::ios::binary);
    std::string text((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    return json::parse(text, nullptr, false);  // discarded (is_discarded) on any parse error
}
std::string str_at(const json& j, const char* key) {
    return j.is_object() && j.contains(key) && j[key].is_string() ? j[key].get<std::string>() : std::string();
}
double unix_now() {
    return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
}

struct Edge {Vec3 a,b;};
struct Tri {Vec3 p[3]; float uv[6]; std::uint32_t slot;};
struct Slot {std::shared_ptr<GpuUiImage> tex; float tint[4]{1,1,1,1}; std::string name; std::uint32_t tex_px=0;};
struct LodRow {std::size_t triangles=0; float error_m=0;};

struct Preview {
    std::vector<Edge> edges, collision;
    std::vector<Tri> tris;
    std::vector<Slot> slots;
    std::vector<LodRow> lods;
    std::vector<std::string> details;
    AABB bounds;
    std::string error, digest, collision_note;
    std::unique_ptr<DdsImage> dds;
    std::shared_ptr<GpuUiImage> image;
    int mip=0, channel=0, uploaded_mip=-1, uploaded_channel=-1;
    int lod_shown=-1, mode=0;  // 0 shaded, 1 shaded + wire, 2 wire
    bool show_collision=true, cull=true;
    std::size_t source_triangles=0;
    float zoom=1.f; ImVec2 pan{0,0};
    std::array<float,4> image_rect{};
    void clear(){edges.clear();collision.clear();tris.clear();slots.clear();lods.clear();details.clear();bounds=AABB{};
        error.clear();digest.clear();collision_note.clear();dds.reset();image.reset();mip=0;uploaded_mip=uploaded_channel=-1;
        lod_shown=-1;source_triangles=0;zoom=1.f;pan={0,0};}
    void edge(Vec3 a,Vec3 b){edges.push_back({a,b});}
    static void box_edges(std::vector<Edge>& out,const AABB& b){
        if(!b.valid())return;
        Vec3 p[8];
        for(int i=0;i<8;++i)p[i]={i&1?b.max.x:b.min.x,i&2?b.max.y:b.min.y,i&4?b.max.z:b.min.z};
        for(int i=0;i<8;++i)for(int bit:{1,2,4})if(!(i&bit))out.push_back({p[i],p[i^bit]});
    }
    static void collision_edges(std::vector<Edge>& out,const CollisionData& c){
        if(c.kind!=CollisionKind::Box&&c.indices.size()>=3){
            const auto triangles=c.indices.size()/3;
            const auto stride=std::max<std::size_t>(1,(triangles+3999)/4000);
            for(std::size_t t=0;t<triangles;t+=stride){
                auto a=c.vertices.at(c.indices[t*3]),b=c.vertices.at(c.indices[t*3+1]),d=c.vertices.at(c.indices[t*3+2]);
                out.push_back({a,b});out.push_back({b,d});out.push_back({d,a});
            }
        }else box_edges(out,c.bounds);
    }
    // Generic payload inspection: textures (DDS viewer), collision-only, or a model without material context.
    void inspect(const RevisionStore& store,const std::string& d,int lod){
        clear();digest=d;
        try{
            auto payload=store.read_object(d);
            auto tag=le32(payload,0);
            char magic[5]={char(tag),char(tag>>8),char(tag>>16),char(tag>>24),0};
            details.push_back(format("%s | %zu bytes (verified payload)",magic,payload.size()));
            const std::string type=magic;
            if(type=="MSH2"||type=="GEO1"){
                auto m=parse_mesh(payload);
                model_from(m,lod,{});
            }else if(type=="COL1"){
                auto c=parse_col1(payload);bounds=c.bounds;
                details.push_back(format("Collision kind %d | surface %s",int(c.kind),surface_name(c.surface)));
                details.push_back(format("%zu vertices | %zu indices",c.vertices.size(),c.indices.size()));
                collision_edges(edges,c);
                if(c.kind==CollisionKind::Box)details.push_back("Box bounds preview");
            }else if(type=="DDS "){
                auto t=parse_dds(payload);
                details.push_back(format("%u x %u | DXGI %u | %zu mips",t.width,t.height,unsigned(t.format),t.mips.size()));
                for(std::size_t i=0;i<t.mips.size();++i){const auto& m=t.mips[i];details.push_back(format("Mip %zu: %u x %u (%zu bytes)",i,m.width,m.height,m.size));}
                dds=std::make_unique<DdsImage>(std::move(t));
            }else throw DataError("Unsupported payload type");
        }catch(const std::exception& e){error=e.what();edges.clear();tris.clear();}
    }
    // Triangles of one LOD (global budget across submeshes), with the slot each submesh uses.
    void model_from(const MeshData& m,int lod,const std::vector<std::uint32_t>& asset_slots){
        bounds=m.bounds;
        details.push_back(format("%zu vertices | %zu indices | %zu LODs | %zu submeshes%s",m.vertices.size(),m.indices.size(),
                                 m.lods.size(),m.lods.empty()?0:m.lods[0].submeshes.size(),m.from_geo1?" | GEO1 (positions only)":""));
        lods.clear();
        for(const auto& level:m.lods){
            LodRow row;row.error_m=level.error_m;
            for(const auto& r:level.submeshes)row.triangles+=r.count/3;
            lods.push_back(row);
        }
        if(m.lods.empty())return;
        auto n=std::min<std::size_t>(static_cast<std::size_t>(std::max(0,lod)),m.lods.size()-1);
        lod_shown=int(n);
        const auto& level=m.lods[n];
        source_triangles=lods[n].triangles;
        const auto stride=std::max<std::size_t>(1,(source_triangles+kMaxShadedTriangles-1)/kMaxShadedTriangles);
        tris.reserve(std::min(source_triangles,kMaxShadedTriangles));
        std::size_t ordinal=0;
        for(std::size_t s=0;s<level.submeshes.size();++s){
            const auto& range=level.submeshes[s];
            std::uint32_t slot=s<m.material_slots.size()?m.material_slots[s]:std::uint32_t(s);
            (void)asset_slots;
            for(std::size_t t=0;t<range.count/3;++t,++ordinal){
                if(ordinal%stride)continue;
                std::size_t i=static_cast<std::size_t>(range.first)+t*3;
                Tri tri;tri.slot=slot;
                for(int k=0;k<3;++k){
                    const auto& v=m.vertices.at(m.indices.at(i+k));
                    tri.p[k]={v.px,v.py,v.pz};tri.uv[k*2]=v.u;tri.uv[k*2+1]=v.v;
                }
                tris.push_back(tri);
            }
        }
        // The wire view samples up to ~3000 triangles, as before.
        const auto wstride=std::max<std::size_t>(1,(tris.size()+2999)/3000);
        for(std::size_t t=0;t<tris.size();t+=wstride){const auto& q=tris[t];edge(q.p[0],q.p[1]);edge(q.p[1],q.p[2]);edge(q.p[2],q.p[0]);}
    }
    // Model with its materials (tint + one small mip of the base texture per slot) and its collision.
    void inspect_model(const RevisionStore& store,Renderer& renderer,const Revision& r,const AssetDef& a,int lod){
        clear();digest=a.mesh;
        try{
            auto payload=store.read_object(a.mesh);
            auto m=parse_mesh(payload);
            details.push_back(format("Mesh %.16s | %zu bytes (verified payload)",a.mesh.c_str(),payload.size()));
            model_from(m,lod,a.materials);
            std::uint32_t textured=0;
            for(std::size_t s=0;s<a.materials.size();++s){
                Slot slot;
                if(a.materials[s]<r.materials.size()){
                    const auto& md=r.materials[a.materials[s]];
                    slot.name=md.name;std::copy(md.base_color,md.base_color+4,slot.tint);
                    if(!md.tex_base.empty()){
                        try{
                            auto t=parse_dds(store.read_object(md.tex_base));
                            std::uint32_t mip=0;
                            while(mip+1<t.mips.size()&&std::max(t.mips[mip].width,t.mips[mip].height)>kPreviewTexturePx)++mip;
                            require(std::max(t.mips[mip].width,t.mips[mip].height)<=kPreviewTexturePx,
                                    "Texture has no mip within the 256 px model-preview budget");
                            slot.tex=renderer.create_ui_image(t,mip,1,true);slot.tex_px=std::max(t.mips[mip].width,t.mips[mip].height);
                            ++textured;
                        }catch(const std::exception& e){details.push_back(format("Slot %zu texture not shown: %s",s,e.what()));}
                    }
                }
                slots.push_back(std::move(slot));
            }
            details.push_back(format("%zu material slots | %u with base texture (preview mip <= %u px)",slots.size(),textured,kPreviewTexturePx));
            if(!a.collision.empty()){
                try{
                    auto c=parse_col1(store.read_object(a.collision));
                    collision_edges(collision,c);
                    const char* kinds[]={"?","mesh","convex","box"};
                    collision_note=format("Collision %s | %zu vertices | %zu triangles | surface %s",
                                          kinds[std::min<std::uint32_t>(3,std::uint32_t(c.kind))],c.vertices.size(),
                                          c.indices.size()/3,surface_name(c.surface));
                }catch(const std::exception& e){collision_note=std::string("Collision payload error: ")+e.what();}
            }else collision_note="No collision (visual only)";
        }catch(const std::exception& e){error=e.what();edges.clear();tris.clear();}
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
    std::size_t drawn=0;  // triangles emitted last frame (report/evidence)
    void draw(float& yaw,float& pitch){
        if((edges.empty()&&tris.empty())||!bounds.valid())return;
        auto p=ImGui::GetCursorScreenPos();
        auto avail=ImGui::GetContentRegionAvail();
        ImVec2 size{std::max(60.f,avail.x),std::max(120.f,std::min(480.f,avail.y))};
        auto* dl=ImGui::GetWindowDrawList();
        dl->AddRectFilledMultiColor(p,{p.x+size.x,p.y+size.y},IM_COL32(52,60,72,255),IM_COL32(52,60,72,255),
                                    IM_COL32(23,27,33,255),IM_COL32(23,27,33,255));
        dl->PushClipRect(p,{p.x+size.x,p.y+size.y},true);
        const auto center=bounds.center();
        ImGui::InvisibleButton("##model_view",size);
        if(ImGui::IsItemHovered())zoom=std::clamp(zoom*std::pow(1.2f,ImGui::GetIO().MouseWheel),.1f,32.f);
        if(ImGui::IsItemActive()&&ImGui::IsMouseDragging(0)){
            if(ImGui::GetIO().KeyShift){pan.x+=ImGui::GetIO().MouseDelta.x;pan.y+=ImGui::GetIO().MouseDelta.y;}
            else{yaw+=ImGui::GetIO().MouseDelta.x*.01f;pitch=std::clamp(pitch+ImGui::GetIO().MouseDelta.y*.01f,-kPi*.49f,kPi*.49f);}
        }
        float factor=0.42f*std::min(size.x,size.y)*zoom/std::max(0.01f,length(bounds.extent()));
        const Quat yq=Quat::yaw(yaw),pq=Quat::axis_angle({1,0,0},pitch);
        auto view=[&](Vec3 v){return pq.rotate(yq.rotate(v-center));};       // x right, y up, +z toward the viewer
        auto screen=[&](Vec3 v){return ImVec2{p.x+size.x*.5f+pan.x+v.x*factor,p.y+size.y*.5f+pan.y-v.y*factor};};
        auto project=[&](Vec3 v){return screen(view(v));};
        drawn=0;
        if(mode!=2&&!tris.empty()){
            // Orthographic, flat-lit (key light from upper left + ambient), back faces culled, far-to-near order.
            struct Item{float z;std::uint32_t i;ImVec2 s[3];float shade;};
            std::vector<Item> items;items.reserve(tris.size());
            const Vec3 light=normalize(Vec3{-0.45f,0.75f,0.5f});
            for(std::uint32_t i=0;i<tris.size();++i){
                const auto& t=tris[i];
                Vec3 a=view(t.p[0]),b=view(t.p[1]),c=view(t.p[2]);
                Vec3 n=cross(b-a,c-a);
                const float len=length(n);
                if(len<=1e-12f)continue;
                n=n*(1.f/len);
                if(n.z<0){if(cull)continue;n=n*-1.f;}
                items.push_back({(a.z+b.z+c.z)/3.f,i,{screen(a),screen(b),screen(c)},0.30f+0.70f*std::max(0.f,dot(n,light))});
            }
            std::sort(items.begin(),items.end(),[](const Item& x,const Item& y){return x.z<y.z;});
            const ImVec2 white=ImGui::GetFontTexUvWhitePixel();
            GpuUiImage* current=nullptr;
            for(const auto& it:items){
                const auto& t=tris[it.i];
                const Slot* slot=t.slot<slots.size()?&slots[t.slot]:nullptr;
                GpuUiImage* tex=slot&&slot->tex?slot->tex.get():nullptr;
                if(tex!=current){
                    if(current)dl->PopTexture();
                    if(tex)dl->PushTexture(ImTextureRef(static_cast<ImTextureID>(tex->texture_id())));
                    current=tex;
                }
                float r=0.72f,g=0.72f,b=0.70f;
                if(slot){r=slot->tint[0];g=slot->tint[1];b=slot->tint[2];}
                const auto col=ImGui::ColorConvertFloat4ToU32({std::min(1.f,r*it.shade),std::min(1.f,g*it.shade),
                                                               std::min(1.f,b*it.shade),1.f});
                dl->PrimReserve(3,3);
                const auto base=static_cast<ImDrawIdx>(dl->_VtxCurrentIdx);
                dl->PrimWriteIdx(base);dl->PrimWriteIdx(ImDrawIdx(base+1));dl->PrimWriteIdx(ImDrawIdx(base+2));
                for(int k=0;k<3;++k)dl->PrimWriteVtx(it.s[k],tex?ImVec2{t.uv[k*2],t.uv[k*2+1]}:white,col);
                ++drawn;
            }
            if(current)dl->PopTexture();
        }
        if(mode!=0||tris.empty())for(const auto& e:edges)
            dl->AddLine(project(e.a),project(e.b),mode==2||tris.empty()?IM_COL32(118,205,182,175):IM_COL32(20,24,28,110),1.f);
        if(show_collision)for(const auto& e:collision)dl->AddLine(project(e.a),project(e.b),IM_COL32(255,150,40,200),1.5f);
        dl->PopClipRect();
    }
};

// Names and provenance written by WorldBuilder beside its source state (never part of a revision).
struct SourceInfo {
    std::map<std::string,std::string> placement_names, asset_names, collection_names, placement_collection;
    std::map<std::string,json> asset_source;  // latest WorldBuilder record per asset (GLB, collision mode, LOD)
    std::string note;
    void load(const fs::path& store_root,const std::string& active){
        *this=SourceInfo{};
        const auto wb=store_root.parent_path()/"source"/"worldbuilder";
        auto names=read_json_bounded(wb/"names.json");
        if(names.is_object()){
            auto take=[&](const char* key,std::map<std::string,std::string>& out,const char* field){
                if(!names.contains(key)||!names[key].is_object())return;
                for(auto& [id,v]:names[key].items()){auto s=v.is_string()?v.get<std::string>():str_at(v,field);if(!s.empty())out[id]=s;}
            };
            take("placements",placement_names,"name");take("assets",asset_names,"name");
            take("collections",collection_names,"name");take("placements",placement_collection,"collection");
            for(auto& [id,v]:placement_collection)(void)id,(void)v;
        }else note="No names.json yet: names appear after the next WorldBuilder publish (or Refresh Explorer Names). ";
        // Placement "collection" above is the Blender collection name; keep names map for placements separate.
        placement_collection.clear();
        if(names.is_object()&&names.contains("placements")&&names["placements"].is_object())
            for(auto& [id,v]:names["placements"].items())if(auto c=str_at(v,"collection");!c.empty())placement_collection[id]=c;
        auto state=read_json_bounded(wb/"state.json");
        if(state.is_object()&&state.contains("revisions")&&state["revisions"].is_object()){
            for(auto& [digest,rev]:state["revisions"].items()){
                if(digest!=active)continue; // hashes are not chronological; never show another revision's source
                if(!rev.is_object()||!rev.contains("assets")||!rev["assets"].is_object())continue;
                for(auto& [id,rec]:rev["assets"].items())if(rec.is_object()){auto copy=rec;copy["revision"]=digest;asset_source[id]=copy;}
            }
        }else note+="No WorldBuilder source state found beside the store.";
    }
    std::string placement(const std::string& id)const{auto it=placement_names.find(id);return it==placement_names.end()?std::string():it->second;}
    std::string asset(const std::string& id)const{auto it=asset_names.find(id);return it==asset_names.end()?std::string():it->second;}
    std::string collection(const std::string& id)const{auto it=collection_names.find(id);return it==collection_names.end()?std::string():it->second;}
};

struct Explorer {
    Renderer& renderer;
    RevisionStore store;
    std::shared_ptr<Revision> revision;
    studio::Catalogue cat;
    SourceInfo source;
    Preview preview;
    std::vector<std::uint32_t> rows;
    std::vector<std::string> collection_order;                       // hierarchy: collections by readable name
    std::unordered_map<std::uint32_t,std::string> placement_owner;    // placement -> collection id
    int kind=0,lod=0;std::uint32_t selected=studio::none;
    char query[256]{};
    std::string status, handoff;
    float yaw=.45f,pitch=.35f;
    explicit Explorer(fs::path root,Renderer& r):renderer(r),store(std::move(root)){}
    std::string label(int k,std::uint32_t i)const{
        const auto& r=*revision;
        if(k==0){auto n=source.asset(r.assets[i].id);return n.empty()?r.assets[i].id:n+"  ("+r.assets[i].id.substr(0,8)+")";}
        if(k==1)return r.materials[i].name.empty()?r.materials[i].id:r.materials[i].name;
        auto n=source.placement(r.placement_ids[i]);return n.empty()?r.placement_ids[i]:n+"  ("+r.placement_ids[i].substr(0,8)+")";
    }
    void search(){
        if(!revision){rows.clear();return;}
        if(kind==3){rows.clear();return;}
        rows=studio::filter(kind==0?cat.asset_keys:kind==1?cat.material_keys:cat.placement_keys,query);
        std::stable_sort(rows.begin(),rows.end(),[&](auto a,auto b){return studio::lower(label(kind,a))<studio::lower(label(kind,b));});
    }
    void reload(){
        try{
            auto active=store.active();
            if(!active)throw DataError("No active revision");
            auto r=store.load(*active);
            studio::Catalogue next;next.rebuild(*r);
            SourceInfo info;info.load(store.root(),r->digest);
            // Readable names are searchable too.
            for(std::size_t i=0;i<r->assets.size();++i)if(auto n=info.asset(r->assets[i].id);!n.empty())next.asset_keys[i]+=" "+studio::lower(n);
            for(std::size_t i=0;i<r->placements.size();++i)if(auto n=info.placement(r->placement_ids[i]);!n.empty())next.placement_keys[i]+=" "+studio::lower(n);
            revision=std::move(r);cat=std::move(next);source=std::move(info);
            placement_owner.clear();collection_order.clear();
            for(const auto& [cid,members]:revision->collections){collection_order.push_back(cid);for(auto pi:members)placement_owner[pi]=cid;}
            std::sort(collection_order.begin(),collection_order.end(),[&](const auto& a,const auto& b){
                auto na=source.collection(a),nb=source.collection(b);return (na.empty()?"~"+a:na)<(nb.empty()?"~"+b:nb);});
            selected=studio::none;preview.clear();search();
            status="Metadata loaded. Payloads checked only on demand. "+source.note;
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
    void go(int k,std::uint32_t i){kind=k;query[0]=0;search();selected=i;preview.clear();handoff.clear();}
    // Inspect one payload of the current selection: mesh|collision (models), base|normal|orm|splat (materials).
    bool inspect_object(const std::string& object){
        if(!revision||selected==studio::none)return false;
        const auto& r=*revision;std::string d;
        if(kind==0&&object=="mesh"){preview.inspect_model(store,renderer,r,r.assets[selected],lod);return preview.error.empty();}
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
    // ---- hand-offs (explicit, one file each; nothing is published) ----
    std::uint32_t placement_for_selection()const{
        if(!revision||selected==studio::none)return studio::none;
        if(kind==2)return selected;
        if(kind==0)for(std::uint32_t i=0;i<revision->placements.size();++i)if(revision->placements[i].asset==selected)return i;
        return studio::none;
    }
    bool studio_listening()const{
        auto hb=read_json_bounded(store.root()/"studio_inbox"/"heartbeat.json");
        if(!hb.is_object()||!hb.contains("time")||!hb["time"].is_number()||!revision)return false;
        const double age=unix_now()-hb["time"].get<double>();
        return std::isfinite(age)&&age>=0&&age<3.0&&str_at(hb,"revision")==revision->digest;
    }
    bool locate_in_studio(){
        auto pi=placement_for_selection();
        if(pi==studio::none){handoff="Nothing placed to locate (this model has no instances).";return false;}
        if(store.active().value_or("")!=revision->digest){handoff="The active revision changed: Reload first.";return false;}
        if(!studio_listening()){handoff="Studio is not listening. Start it with the engine MCP inbox: Run-StudioScript.ps1 -World <world> -Inbox -OutDir <dir> (or Start-BobbinMill.ps1 -Studio).";return false;}
        const auto id="explorer-"+std::to_string(std::chrono::system_clock::now().time_since_epoch().count());
        json req={{"version",1},{"id",id},{"steps",json::array({
            {{"do","select"},{"placement",revision->placement_ids[pi]},{"delay",0.1}},{{"do","frame"},{"delay",0.1}}})}};
        const auto data=req.dump();
        try{
            write_file_atomic(store.root()/"studio_inbox"/(id+".json"),ByteSpan(reinterpret_cast<const std::uint8_t*>(data.data()),data.size()));
            handoff="Asked Studio to select and frame "+label(2,pi)+".";return true;
        }catch(const std::exception& e){handoff=std::string("Could not write the Studio request: ")+e.what();return false;}
    }
    bool open_in_blender(){
        auto pi=placement_for_selection();
        if(pi==studio::none){handoff="Nothing placed to open (this model has no instances).";return false;}
        if(store.active().value_or("")!=revision->digest){handoff="The active revision changed: Reload first.";return false;}
        const auto& r=*revision;
        json msg={{"version",1},{"world",r.world},{"revision",r.digest},{"placement",r.placement_ids[pi]},{"asset",r.assets[r.placements[pi].asset].id}};
        const auto data=msg.dump(2);
        try{
            write_file_atomic(store.root()/"studio_selection.json",ByteSpan(reinterpret_cast<const std::uint8_t*>(data.data()),data.size()));
            handoff="Sent to WorldBuilder. In Blender choose WorldBuilder > Select Studio entity, then Open isolated Studio edit session.";
            return true;
        }catch(const std::exception& e){handoff=std::string("Could not write the selection: ")+e.what();return false;}
    }
    void handoff_buttons(){
        if(ImGui::Button("Locate in Studio"))locate_in_studio();
        ImGui::SameLine();if(ImGui::Button("Open in Blender"))open_in_blender();
        if(!handoff.empty())ImGui::TextWrapped("%s",handoff.c_str());
    }
    // ---- details ----
    void source_details(const std::string& asset_id){
        auto it=source.asset_source.find(asset_id);
        if(it==source.asset_source.end()){ImGui::TextDisabled("No WorldBuilder source record for this asset.");return;}
        const auto& rec=it->second;
        if(ImGui::TreeNode("Source (WorldBuilder)")){
            ImGui::TextWrapped("Source mesh: source/%s",str_at(rec,"glb").c_str());
            if(rec.contains("collision"))ImGui::TextWrapped("Collision authored as: %s",rec["collision"].dump().c_str());
            if(rec.contains("lod"))ImGui::TextWrapped("LOD settings: %s",rec["lod"].dump().c_str());
            ImGui::TextWrapped("Last exported in revision %.12s",str_at(rec,"revision").c_str());
            ImGui::TreePop();
        }
    }
    void asset_details(const Revision& r){
        const auto& a=r.assets[selected];
        auto name=source.asset(a.id);
        ImGui::TextWrapped("Model %s",name.empty()?"(unnamed)":name.c_str());
        ImGui::TextDisabled("%s",a.id.c_str());
        ImGui::Text("Instances %u",cat.uses[selected]);
        if(ImGui::SliderInt("Requested LOD",&lod,0,7)&&preview.lod_shown>=0)inspect_object("mesh");
        if(ImGui::Button("Shaded model + collision"))inspect_object("mesh");
        ImGui::SameLine();object_button("Collision only",a.collision);
        source_details(a.id);
        if(ImGui::TreeNode("dependencies","Depends on (%zu materials)",a.materials.size())){
            for(std::size_t s=0;s<a.materials.size();++s){
                auto mi=a.materials[s];if(mi>=r.materials.size())continue;
                ImGui::PushID(int(s));
                bool open=ImGui::SmallButton("open");
                ImGui::SameLine();const auto& m=r.materials[mi];
                ImGui::TextWrapped("Slot %zu: %s%s%s%s",s,m.name.c_str(),m.tex_base.empty()?"":" | base",m.tex_normal.empty()?"":" | normal",m.tex_orm.empty()?"":" | ORM");
                ImGui::PopID();
                if(open){ImGui::TreePop();go(1,mi);return;}
            }
            ImGui::TreePop();
        }
        if(ImGui::TreeNode("users","Used by %u placements",cat.uses[selected])){
            int shown=0;
            for(std::uint32_t i=0;i<r.placements.size()&&shown<50;++i)if(r.placements[i].asset==selected){
                ImGui::PushID(int(i));bool open=ImGui::SmallButton("open");ImGui::SameLine();
                ImGui::TextUnformatted(label(2,i).c_str());ImGui::PopID();++shown;
                if(open){ImGui::TreePop();go(2,i);return;}
            }
            if(cat.uses[selected]>50)ImGui::TextDisabled("... first 50 shown");
            ImGui::TreePop();
        }
        handoff_buttons();
    }
    void material_details(const Revision& r){
        const auto& m=r.materials[selected];
        ImGui::TextWrapped("Material %s",m.name.c_str());ImGui::TextDisabled("%s",m.id.c_str());
        ImGui::Text("Base colour %.2f %.2f %.2f %.2f | metal %.2f | roughness %.2f",m.base_color[0],m.base_color[1],m.base_color[2],m.base_color[3],m.metallic,m.roughness);
        object_button("Base texture",m.tex_base);object_button("Normal texture",m.tex_normal);
        object_button("ORM texture",m.tex_orm);object_button("Splat texture",m.tex_splat);
        std::vector<std::uint32_t> users;
        for(std::uint32_t i=0;i<r.assets.size();++i)for(auto mi:r.assets[i].materials)if(mi==selected){users.push_back(i);break;}
        if(ImGui::TreeNode("musers","Used by %zu models",users.size())){
            for(std::size_t n=0;n<users.size()&&n<100;++n){
                ImGui::PushID(int(users[n]));bool open=ImGui::SmallButton("open");ImGui::SameLine();
                ImGui::TextUnformatted(label(0,users[n]).c_str());ImGui::PopID();
                if(open){ImGui::TreePop();go(0,users[n]);return;}
            }
            ImGui::TreePop();
        }
    }
    void placement_details(const Revision& r){
        const auto& p=r.placements[selected];
        auto name=source.placement(r.placement_ids[selected]);
        ImGui::TextWrapped("Placement %s",name.empty()?"(unnamed)":name.c_str());
        ImGui::TextDisabled("%s",r.placement_ids[selected].c_str());
        ImGui::Text("X %.2f | Y %.2f | Z %.2f",p.position.x,p.position.y,p.position.z);
        ImGui::Text("Cell [%d, %d] | scale %.3f",p.cell_x,p.cell_z,p.scale);
        auto owner=placement_owner.find(selected);
        if(owner!=placement_owner.end()){auto cn=source.collection(owner->second);ImGui::TextWrapped("Collection %s",cn.empty()?owner->second.c_str():cn.c_str());}
        else ImGui::TextDisabled("Not in a published collection");
        if(auto it=source.placement_collection.find(r.placement_ids[selected]);it!=source.placement_collection.end())
            ImGui::TextWrapped("Blender collection: %s",it->second.c_str());
        if(ImGui::Button("Inspect referenced model")){go(0,p.asset);inspect_object("mesh");}
        ImGui::SameLine();ImGui::TextUnformatted(label(0,p.asset).c_str());
        handoff_buttons();
    }
    void hierarchy(const Revision& r){
        ImGui::TextWrapped("World %s", r.world.c_str());
        std::vector<bool> grouped(r.placements.size(),false);
        for(const auto& cid:collection_order){
            const auto& members=r.collections.at(cid);
            auto cn=source.collection(cid);
            for(auto pi:members)if(pi<grouped.size())grouped[pi]=true;
            if(ImGui::TreeNode(cid.c_str(),"%s (%zu)",cn.empty()?cid.c_str():cn.c_str(),members.size())){
                ImGuiListClipper clip;clip.Begin(int(members.size()));
                while(clip.Step())for(int n=clip.DisplayStart;n<clip.DisplayEnd;++n){
                    auto pi=members[n];ImGui::PushID(int(pi));
                    if(ImGui::Selectable(label(2,pi).c_str(),false))go(2,pi);
                    ImGui::PopID();
                }
                ImGui::TreePop();
            }
        }
        std::size_t loose=std::count(grouped.begin(),grouped.end(),false);
        if(loose&&ImGui::TreeNode("loose","Not in a collection (%zu)",loose)){
            for(std::uint32_t i=0;i<r.placements.size();++i)if(!grouped[i]){ImGui::PushID(int(i));if(ImGui::Selectable(label(2,i).c_str(),false))go(2,i);ImGui::PopID();}
            ImGui::TreePop();
        }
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
            ImGui::Text("%zu assets | %zu materials | %zu placements | %zu collections | %zu owner cells",r.assets.size(),r.materials.size(),
                        r.placements.size(),r.collections.size(),cat.cells.size());
            const char* kinds[]={"Models / collision","Materials / textures","Placements","Hierarchy (collections)"};
            if(ImGui::Combo("Type",&kind,kinds,4)){selected=studio::none;preview.clear();search();}
            if(kind!=3){if(ImGui::InputText("Filter (name or id)",query,sizeof(query)))search();
                ImGui::Text("%zu matching entries",rows.size());}
            ImGui::BeginChild("Entries",{std::max(180.f,io.DisplaySize.x*.38f),0},true);
            if(kind==3)hierarchy(r);
            else{
                ImGuiListClipper clip;clip.Begin(static_cast<int>(rows.size()));
                while(clip.Step())for(int n=clip.DisplayStart;n<clip.DisplayEnd;++n){
                    auto i=rows[n];
                    ImGui::PushID(static_cast<int>(i));
                    if(ImGui::Selectable(label(kind,i).c_str(),selected==i)){selected=i;preview.clear();handoff.clear();}
                    ImGui::PopID();
                }
            }
            ImGui::EndChild();ImGui::SameLine();ImGui::BeginChild("Details",{0,0},true);
            if(selected!=studio::none&&kind!=3){
                if(kind==0)asset_details(r);else if(kind==1)material_details(r);else placement_details(r);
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
                if(!preview.lods.empty()&&ImGui::BeginTable("lods",3,ImGuiTableFlags_Borders|ImGuiTableFlags_SizingFixedFit)){
                    ImGui::TableSetupColumn("LOD");ImGui::TableSetupColumn("Triangles");ImGui::TableSetupColumn("Error (m)");ImGui::TableHeadersRow();
                    for(std::size_t i=0;i<preview.lods.size();++i){
                        ImGui::TableNextRow();ImGui::TableNextColumn();
                        if(ImGui::Selectable(format("%zu%s",i,int(i)==preview.lod_shown?" (shown)":"").c_str(),int(i)==preview.lod_shown,ImGuiSelectableFlags_SpanAllColumns)){lod=int(i);inspect_object("mesh");}
                        ImGui::TableNextColumn();ImGui::Text("%zu",preview.lods[i].triangles);
                        ImGui::TableNextColumn();ImGui::Text("%.4f",preview.lods[i].error_m);
                    }
                    ImGui::EndTable();
                }
                if(!preview.collision_note.empty())ImGui::TextWrapped("%s",preview.collision_note.c_str());
                if(!preview.edges.empty()||!preview.tris.empty()){
                    const char* modes[]={"Shaded","Shaded + wire","Wire"};
                    ImGui::SetNextItemWidth(140);ImGui::Combo("View",&preview.mode,modes,3);
                    ImGui::SameLine();ImGui::Checkbox("Collision overlay",&preview.show_collision);
                    ImGui::SameLine();ImGui::Checkbox("Cull back faces",&preview.cull);
                    ImGui::SameLine();if(ImGui::Button("Frame model")){preview.zoom=1;preview.pan={0,0};}
                    ImGui::TextDisabled("Preview: orthographic, flat key light, base colour + base texture only%s. Drag orbit | Shift+drag pan | wheel zoom",
                                        preview.source_triangles>kMaxShadedTriangles?" (sampled triangles)":"");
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
    //        [--view shaded|wire|both] [--no-collision] [--yaw DEG] [--pitch DEG] [--hierarchy]
    //        [--locate-studio] [--open-blender] [--screenshot OUT.png] [--report OUT.json]
    if(argc<2){std::fprintf(stderr,"Usage: BobbinMillExplorer STORE [d3d11|d3d12|vulkan] [--asset|--material|--placement UUID] "
                                   "[--object NAME] [--lod N] [--mip N] [--channel rgba|rgb|alpha] [--view shaded|wire|both] "
                                   "[--no-collision] [--yaw DEG] [--pitch DEG] [--hierarchy] [--locate-studio] [--open-blender] "
                                   "[--screenshot OUT.png] [--report OUT.json]\n");return 2;}
    std::string auto_id,auto_object="mesh";int auto_kind=-1,auto_lod=0;fs::path auto_shot,auto_report;
    std::string backend_arg;int auto_mip=0,auto_channel=0,auto_view=0;bool auto_collision=true,auto_hierarchy=false,auto_locate=false,auto_blender=false;
    float auto_yaw=-1000,auto_pitch=-1000;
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
            else if(a=="--view"){auto v=value();if(v=="shaded")auto_view=0;else if(v=="both")auto_view=1;else if(v=="wire")auto_view=2;
                else throw std::runtime_error("view must be shaded, both or wire");}
            else if(a=="--no-collision")auto_collision=false;
            else if(a=="--yaw")auto_yaw=std::stof(value());
            else if(a=="--pitch")auto_pitch=std::stof(value());
            else if(a=="--hierarchy")auto_hierarchy=true;
            else if(a=="--locate-studio")auto_locate=true;
            else if(a=="--open-blender")auto_blender=true;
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
            if(auto_yaw>-999)explorer.yaw=auto_yaw*kPi/180.f;
            if(auto_pitch>-999)explorer.pitch=auto_pitch*kPi/180.f;
            bool running=true;Camera cam;Lighting light;
            int frame=0;json report={{"store",argv[1]},{"selection",auto_id},{"object",auto_object}};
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
                if(frame==2&&auto_hierarchy){explorer.kind=3;explorer.search();report["collections"]=explorer.collection_order.size();}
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
                    explorer.preview.mode=auto_view;explorer.preview.show_collision=auto_collision;
                    report["selected"]=selected;report["inspected"]=inspected;
                    report["details"]=explorer.preview.details;report["error"]=explorer.preview.error;
                    report["digest"]=explorer.preview.digest;report["edges"]=explorer.preview.edges.size();
                    report["triangles"]=explorer.preview.tris.size();report["collision_edges"]=explorer.preview.collision.size();
                    report["collision"]=explorer.preview.collision_note;report["lod_shown"]=explorer.preview.lod_shown;
                    json lods=json::array();for(const auto& l:explorer.preview.lods)lods.push_back({{"triangles",l.triangles},{"error_m",l.error_m}});
                    report["lods"]=lods;
                    std::size_t textured=0;for(const auto& s:explorer.preview.slots)textured+=s.tex?1:0;
                    report["slots"]=explorer.preview.slots.size();report["textured_slots"]=textured;
                    if(selected)report["label"]=explorer.label(auto_kind,explorer.selected);
                    if(auto_locate){report["locate_studio"]=explorer.locate_in_studio();report["handoff"]=explorer.handoff;}
                    if(auto_blender){report["open_blender"]=explorer.open_in_blender();report["handoff_blender"]=explorer.handoff;}
                    if(!selected||!inspected)rc=10;
                    if((auto_locate&&!report["locate_studio"].get<bool>())||(auto_blender&&!report["open_blender"].get<bool>()))rc=10;
                }
                const bool shoot=!auto_shot.empty()&&frame==12;
                renderer.begin_frame(cam,light,0);
                ImGui_ImplSDL3_NewFrame();ImGui::NewFrame();explorer.ui();ImGui::Render();
                if(shoot)renderer.request_capture();
                renderer.end_frame();
                if(shoot){
                    if(explorer.preview.image)report["texture"]["screen_rect"]=explorer.preview.image_rect;
                    report["drawn_triangles"]=explorer.preview.drawn;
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
