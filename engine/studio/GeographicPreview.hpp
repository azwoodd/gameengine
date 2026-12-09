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
    struct Resident { std::shared_ptr<GpuMesh> mesh;DVec3 origin;std::vector<PreviewLine> lines; };
    fs::path path;
    std::string revision,error;
    bool enabled=true,attempted=false,reload=false;
    int size_km=0;double coverage=0;
    std::vector<Tile> tiles;
    std::map<std::size_t,Resident> resident;
    std::shared_ptr<GpuMaterial> material;
    std::vector<const GpuMaterial*> materials;
    std::uint64_t bytes=0,peak_bytes=0;
    std::size_t loads=0,evictions=0;
    static constexpr std::size_t kResidentTiles=32;
    static constexpr std::uint64_t kGpuBytes=8ull<<20;
    void clear(){resident.clear();materials.clear();material.reset();bytes=0;}
    void load(const Revision& r,const fs::path& world){
        auto j=json::parse(read_text(path,1u<<20));
        require(j.at("version")==1&&j.at("tile_m")==1000,"Unsupported geographic preview index");
        require(j.at("world")==json::parse(read_text(world/"world.json",65536)),"Geographic preview world/origin mismatch");
        require(j.at("world").at("id")==r.world&&j.at("revision")==r.digest,"Geographic preview is for another world or revision");
        size_km=j.at("size_km").get<int>();require(size_km==8||size_km==12||size_km==16,"Preview extent");
        coverage=preview_number(j.at("coverage_fraction"),1);require(coverage>=0,"Negative preview coverage");
        const auto& ts=j.at("tiles");require(ts.is_array()&&ts.size()==std::size_t(size_km*size_km),"Preview tile count");
        std::set<std::pair<double,double>> seen;
        std::vector<Tile> next;
        for(const auto& t:ts){
            double x=preview_number(t.at("x0")),y=preview_number(t.at("y0"));
            require(std::fmod(x,1000)==0&&std::fmod(y,1000)==0&&x>=-size_km*500&&y>=-size_km*500&&
                    x<size_km*500&&y<size_km*500&&seen.emplace(x,y).second,"Invalid/duplicate preview tile");
            std::string hash=t.at("digest").get<std::string>();require(is_hex_digest(hash),"Preview tile digest");
            int known=t.at("known_quads").get<int>();require(known>=0&&known<=1024,"Preview coverage count");
            next.push_back({x,y,hash,known>0});
        }
        tiles=std::move(next);revision=r.digest;
    }
    void render(Renderer& renderer,const Camera& cam,const Revision& r,const fs::path& world){
        if(path.empty())return;
        if(reload){clear();attempted=false;error.clear();tiles.clear();reload=false;}
        if(!enabled){clear();return;}
        try{
            if(!attempted){attempted=true;load(r,world);}
            if(!error.empty())return;
            require(revision==r.digest,"Geographic preview stale after revision change; regenerate before reloading");
            if(!material){
                MaterialDef d;d.base_color[0]=.32f;d.base_color[1]=.40f;d.base_color[2]=.28f;d.roughness=1;
                material=renderer.create_material(d,nullptr,nullptr,nullptr);materials={material.get()};
            }
            std::vector<std::pair<double,std::size_t>> order;
            for(std::size_t i=0;i<tiles.size();++i){
                const auto& t=tiles[i];if(!t.known)continue;
                double dx=t.x+500-cam.position.x,dy=-t.y-500-cam.position.z;
                double d=dx*dx+dy*dy;
                if(d<(cam.far_m+1500)*(cam.far_m+1500))order.emplace_back(d,i);
            }
            std::sort(order.begin(),order.end());if(order.size()>kResidentTiles)order.resize(kResidentTiles);
            std::set<std::size_t> wanted;for(const auto& [dist,i]:order)wanted.insert(i);
            for(auto it=resident.begin();it!=resident.end();){
                if(!wanted.count(it->first)){if(it->second.mesh)bytes-=it->second.mesh->bytes;it=resident.erase(it);++evictions;}
                else ++it;
            }
            // At most one small verified tile read/upload per frame. Never load the complete detailed world.
            for(const auto& [dist,i]:order){
                if(resident.count(i))continue;
                const auto& t=tiles[i];auto raw=read_file(path.parent_path()/(t.digest+".json"),512u<<10);
                require(to_hex(sha256(raw))==t.digest,"Geographic preview tile digest mismatch");
                auto decoded=decode_preview_tile(json::parse(raw.begin(),raw.end()),t.x,t.y);
                Resident value;value.origin=decoded.origin;value.lines=std::move(decoded.lines);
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
                for(const auto& line:t.lines)renderer.line(line.a+offset,line.b+offset,line.color);
            }
        }catch(const std::exception& e){error=e.what();clear();BM_WARN("geographic preview disabled: %s",error.c_str());}
    }
    json status()const{return {{"enabled",enabled},{"error",error},{"size_km",size_km},{"coverage",coverage},
        {"resident",resident.size()},{"resident_limit",kResidentTiles},{"gpu_bytes",bytes},{"peak_gpu_bytes",peak_bytes},
        {"loads",loads},{"evictions",evictions},{"revision",revision}};}
    void ui(){
        if(path.empty())return;
        ImGui::SeparatorText("Geographic preview (read-only)");
        ImGui::Checkbox("Coarse terrain / reference lines",&enabled);
        ImGui::Text("%d km | %.1f%% measured coverage",size_km,coverage*100);
        ImGui::Text("%zu / %zu tiles | %.2f MiB GPU",resident.size(),kResidentTiles,bytes/1048576.);
        ImGui::TextWrapped("Missing coverage is empty. No collision. Roads and footprints are ground-level references.");
        if(!error.empty())ImGui::TextWrapped("%s",error.c_str());
        if(ImGui::Button("Reload preview index"))reload=true; // release next frame, after submitted draws finish
    }
};
} // namespace bm::studio
