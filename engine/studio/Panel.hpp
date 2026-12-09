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
    bool play=false, bounds=false, grid=false;
    bool dirty=true;
    std::vector<std::uint32_t> rows;
    bool refresh(const Revision& r) {
        if (catalogue.digest==r.digest) return false;
        catalogue.rebuild(r);
        if (resolve_placement(r,selected)==none) selected.clear();
        if (r.asset_index.find(selected_asset)==r.asset_index.end()) selected_asset.clear();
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
            ImGui::TextUnformatted("Selection handoff only. Source editing and publish sync are not connected here yet.");
        }
        ImGui::End();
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
