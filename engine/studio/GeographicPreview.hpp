#pragma once
#include "studio/PreviewData.hpp"
#include "render/Renderer.hpp"
#include "world/Revision.hpp"
#include <imgui.h>
#include <set>
#include <map>

namespace bm::studio {
struct GeographicPreview {
    using json=nlohmann::json;
    struct Tile { double x,y;std::string digest;bool known; };
    struct Resident { std::shared_ptr<GpuMesh> mesh;DVec3 origin;std::vector<PreviewLine> lines;
        Vec3 line_center;float line_radius=0;bool blocks=false;int block_count=0; };
    fs::path path;
    std::string revision,error;
    bool enabled=true,attempted=false,reload=false,show_lines=true,show_blocks=true,cull_lines=true;
    std::size_t submitted_lines=0,culled_lines=0,culled_line_tiles=0;
    int size_km=0,version=1,buildings=0;double coverage=0;
    nlohmann::json coverage_by_source=nlohmann::json::object();
    std::vector<Tile> tiles;
    std::map<std::size_t,Resident> resident;
    std::vector<std::shared_ptr<GpuMaterial>> owned;
    std::vector<const GpuMaterial*> materials;
    std::uint64_t bytes=0,peak_bytes=0;
    std::size_t loads=0,evictions=0;
    static constexpr std::size_t kResidentTiles=32,kBlockTiles=9;  // blockouts only near the camera
    static constexpr std::uint64_t kGpuBytes=48ull<<20;
    void clear(){resident.clear();materials.clear();owned.clear();bytes=0;}
    void load(const Revision& r,const fs::path& world){
        auto j=json::parse(read_text(path,1u<<20));
        version=j.at("version").get<int>();
        require((version==1||version==2)&&j.at("tile_m")==1000,"Unsupported geographic preview index");
        require(j.at("world")==json::parse(read_text(world/"world.json",65536)),"Geographic preview world/origin mismatch");
        require(j.at("world").at("id")==r.world&&j.at("revision")==r.digest,"Geographic preview is for another world or revision");
        size_km=j.at("size_km").get<int>();require(size_km==8||size_km==12||size_km==16,"Preview extent");
        coverage=preview_number(j.at("coverage_fraction"),1);require(coverage>=0,"Negative preview coverage");
        coverage_by_source=j.value("coverage",nlohmann::json::object());buildings=j.value("buildings",0);
        const auto& ts=j.at("tiles");require(ts.is_array()&&ts.size()==std::size_t(size_km*size_km),"Preview tile count");
        std::set<std::pair<double,double>> seen;
        std::vector<Tile> next;
        for(const auto& t:ts){
            double x=preview_number(t.at("x0")),y=preview_number(t.at("y0"));
            require(std::fmod(x,1000)==0&&std::fmod(y,1000)==0&&x>=-size_km*500&&y>=-size_km*500&&
                    x<size_km*500&&y<size_km*500&&seen.emplace(x,y).second,"Invalid/duplicate preview tile");
            std::string hash=t.at("digest").get<std::string>();require(is_hex_digest(hash),"Preview tile digest");
            int known=t.at("known_quads").get<int>();require(known>=0&&known<=1024,"Preview coverage count");
            next.push_back({x,y,hash,known>0||version==2});  // v2 tiles also show where data is missing
        }
        tiles=std::move(next);revision=r.digest;
    }
    void render(Renderer& renderer,const Camera& cam,const Revision& r,const fs::path& world){
        submitted_lines=culled_lines=culled_line_tiles=0;
        if(path.empty())return;
        if(reload){clear();attempted=false;error.clear();tiles.clear();reload=false;}
        if(!enabled){clear();return;}
        try{
            if(!attempted){attempted=true;load(r,world);}
            if(!error.empty())return;
            require(revision==r.digest,"Geographic preview stale after revision change; regenerate before reloading");
            if(owned.empty()){
                // EA 1 m terrain, OS Terrain 50 terrain, measured-height blocks, estimated-height blocks.
                const float colours[4][3]={{.30f,.38f,.26f},{.46f,.42f,.32f},{.58f,.57f,.55f},{.52f,.44f,.60f}};
                for(const auto& c:colours){
                    MaterialDef d;d.base_color[0]=c[0];d.base_color[1]=c[1];d.base_color[2]=c[2];d.roughness=1;
                    owned.push_back(renderer.create_material(d,nullptr,nullptr,nullptr));materials.push_back(owned.back().get());
                }
            }
            std::vector<std::pair<double,std::size_t>> order;
            for(std::size_t i=0;i<tiles.size();++i){
                const auto& t=tiles[i];if(!t.known)continue;
                double dx=t.x+500-cam.position.x,dy=-t.y-500-cam.position.z;
                double d=dx*dx+dy*dy;
                if(d<(cam.far_m+1500)*(cam.far_m+1500))order.emplace_back(d,i);
            }
            std::sort(order.begin(),order.end());if(order.size()>kResidentTiles)order.resize(kResidentTiles);
            std::set<std::size_t> wanted,near;
            for(std::size_t k=0;k<order.size();++k){wanted.insert(order[k].second);if(show_blocks&&k<kBlockTiles)near.insert(order[k].second);}
            for(auto it=resident.begin();it!=resident.end();){
                // Leaving the near ring (or toggling blockouts) re-decodes the tile with/without its blocks.
                if(!wanted.count(it->first)||it->second.blocks!=bool(near.count(it->first))){
                    if(it->second.mesh)bytes-=it->second.mesh->bytes;it=resident.erase(it);++evictions;}
                else ++it;
            }
            // At most one small verified tile read/upload per frame. Never load the complete detailed world.
            for(const auto& [dist,i]:order){
                if(resident.count(i))continue;
                const auto& t=tiles[i];auto raw=read_file(path.parent_path()/(t.digest+".json"),2u<<20);
                require(to_hex(sha256(raw))==t.digest,"Geographic preview tile digest mismatch");
                const bool with_blocks=near.count(i)>0;
                auto decoded=decode_preview_tile(json::parse(raw.begin(),raw.end()),t.x,t.y,with_blocks);
                Resident value;value.origin=decoded.origin;value.lines=std::move(decoded.lines);
                // Include every endpoint (also missing-data markers and tall source lines), independently
                // of mesh bounds. The enclosing sphere is conservative at every frustum plane.
                AABB line_bounds;for(const auto& line:value.lines){line_bounds.add(line.a);line_bounds.add(line.b);}
                if(line_bounds.valid()){value.line_center=line_bounds.center();value.line_radius=length(line_bounds.extent())+.01f;}
                value.blocks=with_blocks;value.block_count=decoded.blocks;
                if(!decoded.mesh.indices.empty()){
                    const auto estimate=decoded.mesh.vertices.size()*sizeof(MeshVertex)+decoded.mesh.indices.size()*4;
                    require(bytes+estimate<=kGpuBytes,"Geographic preview GPU budget reached");
                    value.mesh=renderer.create_mesh(decoded.mesh,"coarse geographic preview");bytes+=value.mesh->bytes;
                    peak_bytes=std::max(peak_bytes,bytes);
                }
                resident.emplace(i,std::move(value));++loads;break;
            }
            for(const auto& [i,t]:resident){
                Vec3 offset=Vec3(t.origin-cam.position);
                if(t.mesh){
                    DrawInstance d;d.mesh=t.mesh.get();d.materials=&materials;d.radius=t.mesh->radius;
                    d.center=offset+t.mesh->bounds.center();d.visible=cam.frustum.sphere_visible(d.center,d.radius);d.cast_shadow=false;
                    float rows[]={1,0,0,offset.x,0,1,0,offset.y,0,0,1,offset.z};std::copy(rows,rows+12,d.rows);
                    renderer.submit(d);
                }
                if(show_lines&&!t.lines.empty()){
                    if(cull_lines&&!cam.frustum.sphere_visible(t.line_center+offset,t.line_radius)){
                        culled_lines+=t.lines.size();++culled_line_tiles;
                    }else{
                        submitted_lines+=t.lines.size();
                        for(const auto& line:t.lines)renderer.line(line.a+offset,line.b+offset,line.color);
                    }
                }
            }
        }catch(const std::exception& e){error=e.what();clear();BM_WARN("geographic preview disabled: %s",error.c_str());}
    }
    int resident_blocks()const{int n=0;for(const auto& [i,t]:resident)n+=t.block_count;return n;}
    json status()const{return {{"enabled",enabled},{"version",version},{"coverage_by_source",coverage_by_source},
        {"cull_lines",cull_lines},{"submitted_lines",submitted_lines},{"culled_lines",culled_lines},{"culled_line_tiles",culled_line_tiles},
        {"buildings",buildings},{"resident_blocks",resident_blocks()},{"show_blocks",show_blocks},{"error",error},{"size_km",size_km},{"coverage",coverage},
        {"resident",resident.size()},{"resident_limit",kResidentTiles},{"gpu_bytes",bytes},{"peak_gpu_bytes",peak_bytes},
        {"loads",loads},{"evictions",evictions},{"revision",revision}};}
    void ui(){
        if(path.empty())return;
        ImGui::SeparatorText("Geographic preview (read-only)");
        ImGui::Checkbox("Show preview",&enabled);ImGui::SameLine();ImGui::Checkbox("Lines",&show_lines);
        ImGui::SameLine();ImGui::Checkbox("Blocks",&show_blocks);
        ImGui::Text("%d x %d km | terrain %.1f%% of area",size_km,size_km,coverage*100);
        if(coverage_by_source.is_object()&&!coverage_by_source.empty())
            ImGui::Text("EA 1 m %.0f%%  Terrain 50 %.0f%%  published %.1f%%  missing %.1f%%",
                coverage_by_source.value("ea_quads",0.)*100,coverage_by_source.value("t50_quads",0.)*100,
                coverage_by_source.value("published_quads",0.)*100,coverage_by_source.value("missing_quads",0.)*100);
        ImGui::Text("%zu / %zu tiles | %d blocks | %.1f MiB GPU",resident.size(),kResidentTiles,resident_blocks(),bytes/1048576.);
        auto key=[](ImU32 c,const char* t){ImGui::ColorButton(t,ImGui::ColorConvertU32ToFloat4(c),
            ImGuiColorEditFlags_NoTooltip,{10,10});ImGui::SameLine();ImGui::TextUnformatted(t);};
        key(IM_COL32(64,208,64,255),"published (detailed)");ImGui::SameLine();key(IM_COL32(240,184,48,255),"EA 1 m");
        key(IM_COL32(64,160,240,255),"OS Terrain 50");ImGui::SameLine();key(IM_COL32(224,32,32,255),"missing data");
        key(IM_COL32(133,112,153,255),"estimated building height");
        ImGui::TextWrapped("Read-only reference: no collision, picking or publishing. Lines follow measured ground.");
        if(!error.empty())ImGui::TextWrapped("%s",error.c_str());
        if(ImGui::Button("Reload preview index"))reload=true; // release next frame, after submitted draws finish
    }
};
} // namespace bm::studio
