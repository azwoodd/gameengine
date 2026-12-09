// V1.5 first Studio workspace. Real runtime scene, read-only metadata and existing overlays.
#pragma once
#include "studio/Catalogue.hpp"
#include "app/Diagnostics.hpp"
#include <imgui.h>
#include <nlohmann/json.hpp>
#include <array>
#include <cstring>

namespace bm::studio {
struct Panel {
    Catalogue catalogue;
    std::string selected, selected_asset, selected_material, sync_status;
    char query[256]{};
    int kind=0;
    bool play=false, bounds=false, grid=false, show_map=true;
    int min_cell_x=0,max_cell_x=0,min_cell_n=0,max_cell_n=0;
    bool dirty=true;
    std::vector<std::uint32_t> rows;
    bool refresh(const Revision& r) {
        if (catalogue.digest==r.digest) return false;
        catalogue.rebuild(r);
        auto p=resolve_placement(r,selected);
        if (p==none) selected.clear();
        else selected_asset=r.assets[r.placements[p].asset].id;
        if (r.asset_index.find(selected_asset)==r.asset_index.end()) selected_asset.clear();
        if(!catalogue.cells.empty()){
            min_cell_x=max_cell_x=catalogue.cells.begin()->first.first;
            min_cell_n=max_cell_n=catalogue.cells.begin()->first.second;
            for(const auto& [cell,n]:catalogue.cells){
                min_cell_x=std::min(min_cell_x,cell.first);max_cell_x=std::max(max_cell_x,cell.first);
                min_cell_n=std::min(min_cell_n,cell.second);max_cell_n=std::max(max_cell_n,cell.second);
            }
        }
        selected_material.clear();
        dirty=true;
        return true;
    }
    void pick(const Revision& r,std::uint32_t i) {
        selected=i<r.placement_ids.size()?r.placement_ids[i]:"";
        selected_asset.clear(); selected_material.clear();
        if(i<r.placements.size() && r.placements[i].asset<r.assets.size())
            selected_asset=r.assets[r.placements[i].asset].id;
    }
    // Overview is metadata only: no terrain mesh loads. Map axes follow runtime X east / -Z north.
    void draw_map(const Revision& r,Game& game,const Camera& cam) {
        if(!show_map)return;
        ImGui::SetNextWindowPos({8,650},ImGuiCond_FirstUseEver);
        ImGui::SetNextWindowSize({350,300},ImGuiCond_FirstUseEver);
        if(ImGui::Begin("Studio | Published world map",&show_map)){
            if(catalogue.cells.empty())ImGui::TextUnformatted("No published owner cells");
            else{
                ImGui::TextUnformatted("Owner cells; north up. Click to fly here in Inspect mode.");
                const auto pos=ImGui::GetCursorScreenPos();
                const auto avail=ImGui::GetContentRegionAvail();
                ImVec2 size{std::max(100.f,avail.x),std::max(100.f,avail.y-30.f)};
                const double span_x=double(max_cell_x)-min_cell_x+1;
                const double span_n=double(max_cell_n)-min_cell_n+1;
                const double scale=std::min(double(size.x-8)/span_x,double(size.y-8)/span_n);
                const double left=pos.x+(size.x-span_x*scale)*.5;
                const double top=pos.y+(size.y-span_n*scale)*.5;
                auto project=[&](double x,double n){return ImVec2{float(left+(x-min_cell_x)*scale),float(top+(double(max_cell_n)+1-n)*scale)};};
                auto* dl=ImGui::GetWindowDrawList();
                dl->AddRectFilled(pos,{pos.x+size.x,pos.y+size.y},IM_COL32(22,27,34,255),3);
                dl->PushClipRect(pos,{pos.x+size.x,pos.y+size.y},true);
                // Bound draw calls on large indexes; occupancy is sampled, not a terrain image.
                const auto stride=std::max<std::size_t>(1,(catalogue.cells.size()+4095)/4096);
                std::size_t ordinal=0;
                for(const auto& [cell,n]:catalogue.cells){
                    if(ordinal++%stride)continue;
                    auto lo=project(cell.first,double(cell.second)+1),hi=project(double(cell.first)+1,cell.second);
                    float pad=scale>4?0.7f:0.f;
                    int green=std::min(190,75+int(std::log2(double(n)+1)*16));
                    dl->AddRectFilled({lo.x+pad,lo.y+pad},{hi.x-pad,hi.y-pad},IM_COL32(60,green,112,255));
                }
                auto p=resolve_placement(r,selected);
                if(p!=none){
                    auto cell=r.placements[p];
                    auto lo=project(cell.cell_x,double(cell.cell_z)+1),hi=project(double(cell.cell_x)+1,cell.cell_z);
                    dl->AddRect(lo,hi,IM_COL32(250,204,90,255),0,0,2.f);
                }
                const auto dot_pos=project(cam.position.x/r.cell_m,-cam.position.z/r.cell_m);
                dl->AddCircleFilled(dot_pos,4.f,IM_COL32(255,255,255,255));
                dl->PopClipRect();
                ImGui::InvisibleButton("##map_click",size);
                if(ImGui::IsItemHovered()){
                    auto mouse=ImGui::GetMousePos();
                    double x=(mouse.x-left)/scale+min_cell_x,n=double(max_cell_n)+1-(mouse.y-top)/scale;
                    if(x>=min_cell_x&&x<double(max_cell_x)+1&&n>=min_cell_n&&n<double(max_cell_n)+1){
                        auto key=std::make_pair(std::int32_t(std::floor(x)),std::int32_t(std::floor(n)));
                        auto it=catalogue.cells.find(key);
                        if(it!=catalogue.cells.end()){
                            ImGui::SetTooltip("Cell %d, %d | %u owner placements",key.first,key.second,it->second);
                            if(!play&&ImGui::IsItemClicked()){
                                double wx=(double(key.first)+.5)*r.cell_m,wz=-(double(key.second)+.5)*r.cell_m;
                                // Preserve view height when possible; this is camera navigation, not player teleport.
                                game.camera_rig().set_free_position({wx,cam.position.y,wz});
                            }
                        }
                    }
                }
                if(stride>1)ImGui::TextUnformatted("Large index: occupancy sampled");
                else ImGui::Text("%.0f x %.0f m published extent",span_x*r.cell_m,span_n*r.cell_m);
            }
        }
        ImGui::End();
    }
    void draw(World& world, Game& game, DiagnosticsState& diagnostics, Lighting& lighting,
              const Camera& cam, const FrameTimes& times, bool mouse_captured, const fs::path& store_root) {
        const auto* r=world.revision();
        ImGui::SetNextWindowPos({8,38},ImGuiCond_FirstUseEver);
        ImGui::SetNextWindowSize({350,600},ImGuiCond_FirstUseEver);
        if (ImGui::Begin("BobbinMill Studio | World / Assets")) {
            if(ImGui::Button(play?"Return to editor":"Play world")) play=!play;
            ImGui::SameLine(); ImGui::TextUnformatted(play?"Play":"Inspect");
            ImGui::TextWrapped("Tab: release/capture mouse. WASD + mouse: navigate. Click the world to select when released.");
            if(r) {
                refresh(*r);
                ImGui::Text("Revision %.12s | %zu cells",r->digest.c_str(),catalogue.cells.size());
                ImGui::Text("%zu placements | %zu assets",r->placements.size(),r->assets.size());
                if(ImGui::Button("Pick under crosshair")) pick(*r,world.pick(cam.position,normalize(cam.forward),400.f));
                ImGui::SameLine(); if(ImGui::Button("Clear")) {selected.clear();selected_asset.clear();selected_material.clear();}
                if(ImGui::InputText("Search",query,sizeof(query))) dirty=true;
                const char* types[]={"Placements","Assets","Materials","Cells"};
                if(ImGui::Combo("Catalogue",&kind,types,4)) dirty=true;
                if(dirty) {
                    rows=kind==0?filter(catalogue.placement_keys,query):kind==1?filter(catalogue.asset_keys,query):
                         kind==2?filter(catalogue.material_keys,query):std::vector<std::uint32_t>{};
                    dirty=false;
                }
                if(kind<3) {
                    ImGui::Text("%zu results",rows.size());
                    ImGui::BeginChild("catalogue",ImVec2(0,240),true);
                    ImGuiListClipper clip;
                    clip.Begin(static_cast<int>(rows.size()));
                    while(clip.Step()) for(int n=clip.DisplayStart;n<clip.DisplayEnd;++n) {
                        auto i=rows[n];
                        const auto& name=kind==0?r->placement_ids[i]:kind==1?r->assets[i].id:r->materials[i].name;
                        bool active=kind==0?selected==name:kind==1?selected_asset==name:selected_material==r->materials[i].id;
                        ImGui::PushID(static_cast<int>(i));
                        if(ImGui::Selectable(name.c_str(),active)) {
                            if(kind==0) pick(*r,i);
                            else if(kind==1) {selected_asset=name;selected.clear();selected_material.clear();}
                            else {selected_material=r->materials[i].id;selected.clear();selected_asset.clear();}
                        }
                        ImGui::PopID();
                    }
                    ImGui::EndChild();
                } else {
                    ImGui::TextUnformatted("Owner cells (not residency)");
                    ImGui::BeginChild("cells",ImVec2(0,240),true);
                    // Bounded output; large city map UI is a later milestone.
                    std::size_t shown=0;
                    for(const auto& [cell,n]:catalogue.cells) {
                        if(shown++==256) {ImGui::TextUnformatted("First 256 cells shown");break;}
                        ImGui::Text("[%d, %d]  %u placements",cell.first,cell.second,n);
                    }
                    ImGui::EndChild();
                }
            } else ImGui::TextUnformatted("No active revision");
            ImGui::Separator();
            ImGui::Checkbox("Bounds",&bounds);ImGui::SameLine();ImGui::Checkbox("Cell grid",&grid);
            ImGui::Checkbox("World map",&show_map);
            ImGui::Checkbox("Collision overlay (near player)",&diagnostics.physics_debug);
            ImGui::SliderInt("View: lit / normals / albedo",&lighting.debug_view,0,2);
            ImGui::Text("CPU %.2f ms | frame %.2f ms",times.cpu_ms,times.frame_ms);
        }
        ImGui::End();
        world.draw_bounds=bounds;world.draw_cell_grid=grid;
        world.highlight=r?resolve_placement(*r,selected):none;
        ImGui::SetNextWindowPos({380,38},ImGuiCond_FirstUseEver);
        ImGui::SetNextWindowSize({370,300},ImGuiCond_FirstUseEver);
        if(ImGui::Begin("Studio | Inspector")) {
            if(r) {
                auto pi=resolve_placement(*r,selected);
                if(pi!=none) {
                    const auto& p=r->placements[pi];
                    ImGui::TextWrapped("Placement: %s",selected.c_str());
                    ImGui::Text("Position %.3f %.3f %.3f m",p.position.x,p.position.y,p.position.z);
                    ImGui::Text("Owner cell [%d, %d] | scale %.3f",p.cell_x,p.cell_z,p.scale);
                    ImGui::TextUnformatted("Bounds picking is approximate.");
                    if(!play && ImGui::Button("Send selection to Blender")) {
                        try {
                            RevisionStore store(store_root);
                            if(store.active().value_or("")!=r->digest)
                                throw std::runtime_error("Active revision changed; wait for runtime acknowledgement");
                            const auto& a=r->assets[p.asset];
                            nlohmann::json message={{"version",1},{"world",r->world},{"revision",r->digest},
                                {"placement",selected},{"asset",a.id}};
                            auto data=message.dump(2);
                            write_file_atomic(store_root/"studio_selection.json",
                                ByteSpan(reinterpret_cast<const std::uint8_t*>(data.data()),data.size()));
                            sync_status="Selection sent. In Blender choose WorldBuilder > Select Studio entity.";
                        } catch(const std::exception& e) { sync_status=e.what(); }
                    }
                    if(!sync_status.empty()) ImGui::TextWrapped("%s",sync_status.c_str());
                    if(!play && ImGui::Button("Frame selection")) {
                        const auto& a=r->assets[p.asset];
                        const float distance=a.has_bounds?std::clamp(length(a.bounds.extent())*p.scale*2.f,8.f,200.f):15.f;
                        game.camera_rig().set_free_position(p.position-DVec3(normalize(cam.forward)*distance));
                    }
                }
                auto ai=r->asset_index.find(selected_asset);
                if(ai!=r->asset_index.end() && ai->second<r->assets.size()) {
                    const auto& a=r->assets[ai->second];
                    ImGui::TextWrapped("Asset: %s",a.id.c_str());
                    ImGui::Text("Instances: %u",catalogue.uses[ai->second]);
                    ImGui::TextWrapped("Mesh: %s",a.mesh.c_str());
                    ImGui::TextWrapped("Collision: %s",a.collision.empty()?"none":a.collision.c_str());
                    if(a.has_bounds) {
                        auto size=a.bounds.max-a.bounds.min;
                        ImGui::Text("Local dimensions %.2f x %.2f x %.2f m",size.x,size.y,size.z);
                    }
                    for(auto mi:a.materials) if(mi<r->materials.size()) {
                        const auto& m=r->materials[mi];
                        ImGui::TextWrapped("Material: %s",m.name.c_str());
                    }
                }
                if(!selected_material.empty()) for(const auto& m:r->materials) if(m.id==selected_material) {
                    ImGui::TextWrapped("Material: %s",m.name.c_str());
                    ImGui::Text("Metallic %.2f | Roughness %.2f",m.metallic,m.roughness);
                    ImGui::TextWrapped("Base: %s",m.tex_base.c_str());
                    ImGui::TextWrapped("Normal: %s",m.tex_normal.c_str());
                    ImGui::TextWrapped("ORM: %s",m.tex_orm.c_str());
                    break;
                }
            }
            ImGui::TextWrapped("WorldBuilder: open isolated edit session, import preview, apply and explicitly Delta publish. Runtime reload uses the existing revision watcher.");
        }
        ImGui::End();
        if(r)draw_map(*r,game,cam);
        // Use the actual scene camera and logical viewport coordinates; picking uses existing world bounds.
        const auto& io=ImGui::GetIO();
        if(r && !play && !mouse_captured && !io.WantCaptureMouse &&
           ImGui::IsMouseClicked(ImGuiMouseButton_Left) && io.DisplaySize.x>0 && io.DisplaySize.y>0) {
            const auto mouse=ImGui::GetMousePos();
            const float nx=2.f*mouse.x/io.DisplaySize.x-1.f;
            const float ny=1.f-2.f*mouse.y/io.DisplaySize.y;
            const Vec3 f=normalize(cam.forward), right=normalize(cross(f,cam.up));
            const Vec3 up=cross(right,f);
            const float half=std::tan(cam.fov_y*.5f);
            const Vec3 dir=normalize(f+right*(nx*half*io.DisplaySize.x/io.DisplaySize.y)+up*(ny*half));
            pick(*r,world.pick(cam.position,dir,400.f));
        }
    }
};
}
