// V1.5 Studio workspace: the real runtime scene with docked panels, a toolbar, viewport gizmos and staged
// transform edits. Edits never publish from here: they go to WorldBuilder (store/studio_edits.json).
#pragma once
#include "studio/Catalogue.hpp"
#include "studio/Editing.hpp"
#include "studio/GeographicPreview.hpp"
#include "app/Diagnostics.hpp"
#include "assets/Payloads.hpp"
#include "world/WindowPictures.hpp"
#include <SDL3/SDL_dialog.h>
#include <imgui.h>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <mutex>
#include <optional>

namespace bm::studio {
struct Panel {
    GeographicPreview geography;
    Catalogue catalogue;
    std::string selected, selected_asset, selected_material, sync_status;
    std::vector<std::string> selection;
    std::map<std::string,Xform> drag_initial;
    std::map<std::string,std::optional<Xform>> drag_previous;
    char query[256]{};
    int kind=0;
    bool play=false, bounds=false, grid=false, show_map=true;
    bool scripted=false;  // V1.5: a --studio-script owns selection; stray viewport input is ignored
    int min_cell_x=0,max_cell_x=0,min_cell_n=0,max_cell_n=0;
    bool dirty=true;
    std::vector<std::uint32_t> rows;
    // V1.5 Phase B editing workspace.
    EditSession edits;
    Gizmo gizmo;
    std::optional<Xform> drag_from;  // staged state when the current gizmo drag began (one undo step per drag)
    bool selection_mode=true;        // right-click selects in the viewport
    bool show_outliner=true, show_inspector=true;
    float outliner_w=300.f, inspector_w=340.f, move_speed=12.f, gpu_ms=0.f;
    int look_button=-1;              // mouse button currently dragging the view
    bool right_press_in_view=false;
    static constexpr float kToolbarH=38.f, kStatusH=26.f;
    std::optional<ImVec2> box_start;  // Ctrl+drag selection rectangle
    bool persist=false, workspace_read=false;
    std::string workspace_text, names_revision;
    fs::file_time_type names_time{};
    double names_checked=-10.0;

    // ---- Remembered layout and tool settings (<world>/studio_workspace.json) -------------------------------
    nlohmann::json workspace_json() const {
        return {{"version",1},{"outliner_w",outliner_w},{"inspector_w",inspector_w},{"show_outliner",show_outliner},
                {"show_inspector",show_inspector},{"tool",tool_name(gizmo.tool)},{"local",gizmo.local},
                {"snap",gizmo.snap},{"pivot",Gizmo::pivot_name(gizmo.pivot)},{"move_speed",move_speed},{"selection_mode",selection_mode},{"bounds",bounds},
                {"grid",grid},{"map",show_map}};
    }
    void apply_workspace(const nlohmann::json& j) {  // unknown or ill-typed entries are ignored
        auto number=[&](const char* k,float& v,float lo,float hi){if(j.contains(k)&&j[k].is_number())v=std::clamp(j[k].get<float>(),lo,hi);};
        auto flag=[&](const char* k,bool& v){if(j.contains(k)&&j[k].is_boolean())v=j[k].get<bool>();};
        number("outliner_w",outliner_w,220.f,1200.f);number("inspector_w",inspector_w,240.f,1200.f);
        number("move_speed",move_speed,1.f,200.f);
        flag("show_outliner",show_outliner);flag("show_inspector",show_inspector);flag("local",gizmo.local);
        flag("snap",gizmo.snap);flag("selection_mode",selection_mode);flag("bounds",bounds);flag("grid",grid);flag("map",show_map);
        if(j.contains("pivot")&&j["pivot"].is_string())gizmo.set_pivot(j["pivot"].get<std::string>());
        if(j.contains("tool")&&j["tool"].is_string())
            for(int t=0;t<4;++t)if(j["tool"].get<std::string>()==tool_name(Tool(t)))gizmo.tool=Tool(t);
    }
    void save_workspace(const fs::path& store_root) const {
        const auto data=workspace_json().dump(2);
        write_file_atomic(store_root.parent_path()/"studio_workspace.json",
            ByteSpan(reinterpret_cast<const std::uint8_t*>(data.data()),data.size()));
    }
    bool load_workspace(const fs::path& store_root) {
        try { apply_workspace(nlohmann::json::parse(read_text(store_root.parent_path()/"studio_workspace.json",65536))); return true; }
        catch(const std::exception&) { return false; }  // none yet, or unreadable: keep the defaults
    }
    void keep_workspace(const fs::path& store_root) {
        if(!persist)return;
        if(!workspace_read){workspace_read=true;load_workspace(store_root);workspace_text=workspace_json().dump();return;}
        if(ImGui::IsMouseDown(ImGuiMouseButton_Left))return;  // not while a panel edge is being dragged
        const auto now=workspace_json().dump();
        if(now==workspace_text)return;
        workspace_text=now;
        try { save_workspace(store_root); } catch(const std::exception& e) { BM_INFO("studio: layout not saved: %s",e.what()); }
    }
    // Readable names are written just after a publish, so re-read when the file changes.
    void load_names(const Revision& r,const fs::path& store_root,double now) {
        if(now-names_checked<1.0&&names_revision==r.digest)return;
        names_checked=now;names_revision=r.digest;
        const auto path=store_root.parent_path()/"source"/"worldbuilder"/"names.json";
        std::error_code ec;
        const auto time=fs::last_write_time(path,ec);
        if(ec||time==names_time)return;
        names_time=time;
        try { catalogue.names=placement_names(nlohmann::json::parse(read_text(path,16u<<20))); }
        catch(const std::exception& e) { BM_INFO("studio: names not read: %s",e.what()); return; }
        catalogue.rebuild(r);
        dirty=true;
    }

    void update_pivot(const Revision& r) {
        gizmo.pivot_local={};
        auto primary=edits.current(r,selected);if(!primary)return;
        DVec3 centre;std::size_t count=0;
        for(const auto& id:selection){auto i=resolve_placement(r,id);auto x=edits.current(r,id);if(i==none||!x)continue;
            if(gizmo.pivot!=Gizmo::Pivot::Centre&&id!=selected)continue;
            const auto& a=r.assets[r.placements[i].asset];
            centre+=x->position+DVec3(x->rotation.rotate((a.has_bounds?a.bounds.center():Vec3{})*x->scale));++count;}
        if(count)gizmo.pivot_local=primary->rotation.conjugate().rotate(Vec3(centre/double(count)-primary->position))/primary->scale;
    }
    void begin_selection_drag(const Revision& r) {
        drag_initial.clear();drag_previous.clear();
        for(const auto& id:selection)if(auto x=edits.current(r,id)){drag_initial[id]=*x;drag_previous[id]=edits.staged(id);}
    }
    // A drag that cannot be completed leaves everything as it was before it began.
    void cancel_selection_drag(World& world,const Revision& r) {
        for(const auto& [id,previous]:drag_previous)edits.set_state(world,r,id,previous,true);
        drag_initial.clear();drag_previous.clear();
    }
    // World-space box around the selected geometry at its current (staged) transforms: {min, max}.
    std::optional<std::pair<DVec3,DVec3>> selection_bounds(const Revision& r) const {
        DVec3 lo{1e18,1e18,1e18},hi{-1e18,-1e18,-1e18};
        bool any=false;
        for(const auto& id:selection){
            auto i=resolve_placement(r,id);auto x=edits.current(r,id);
            if(i==none||!x)continue;
            const auto& a=r.assets[r.placements[i].asset];
            for(int k=0;k<8;++k){
                const Vec3 c=a.has_bounds?Vec3{k&1?a.bounds.max.x:a.bounds.min.x,k&2?a.bounds.max.y:a.bounds.min.y,k&4?a.bounds.max.z:a.bounds.min.z}:Vec3{};
                const DVec3 p=x->position+DVec3(x->rotation.rotate(c*x->scale));
                lo={std::min(lo.x,p.x),std::min(lo.y,p.y),std::min(lo.z,p.z)};
                hi={std::max(hi.x,p.x),std::max(hi.y,p.y),std::max(hi.z,p.z)};
                any=true;
            }
        }
        if(!any)return std::nullopt;
        return std::make_pair(lo,hi);
    }
    // Rest the selection on the surface under its centre; a group moves as one, as one undo step.
    bool drop_to_ground(World& world,const Revision& r) {
        const auto box=selection_bounds(r);
        if(!box){edits.status="Nothing selected";return false;}
        std::vector<std::uint32_t> own;
        for(const auto& id:selection)if(auto i=resolve_placement(r,id);i!=none)own.push_back(i);
        const DVec3 from{(box->first.x+box->second.x)*.5,box->second.y+0.5,(box->first.z+box->second.z)*.5};
        const auto ground=world.surface_below(from,600.f,own);
        if(!ground){edits.status="No surface found below (move the camera closer so its collision loads)";return false;}
        const double dy=*ground-box->first.y;
        if(std::fabs(dy)<0.001){edits.status="Already resting on the surface";return true;}
        std::vector<EditSession::Step> steps;
        for(const auto& id:selection)if(auto x=edits.current(r,id)){
            const auto before=edits.staged(id);
            Xform y=*x;y.position.y+=dy;
            edits.set_state(world,r,id,y,true);
            steps.push_back({id,before,edits.staged(id)});
        }
        edits.record_group(std::move(steps));
        update_pivot(r);
        char text[96];std::snprintf(text,sizeof text,"Moved %+.2f m onto the surface below (staged)",dy);
        edits.status=text;
        return true;
    }
    void ground_now(World& world,const Revision& r) {
        try { drop_to_ground(world,r); } catch(const std::exception& e) { edits.status=e.what(); }
    }
    void apply_selection_drag(World& world,const Revision& r,const Xform& target,bool finish) {
        const auto before=drag_initial.at(selected);
        const auto q=(target.rotation*before.rotation.conjugate()).normalized();
        const float ratio=target.scale/before.scale;
        const auto c0=gizmo.at_pivot(before).position,c1=gizmo.at_pivot(target).position;
        std::map<std::string,Xform> next;
        for(const auto& [id,x]:drag_initial){
            Xform y=id==selected?target:Xform{c1+DVec3(q.rotate(Vec3(x.position-c0)*ratio)),(q*x.rotation).normalized(),x.scale*ratio};
            if(y.scale<.01f||y.scale>100.f)throw std::runtime_error("Group scale exceeds a member's supported range");
            if(id!=selected&&gizmo.pivot==Gizmo::Pivot::Each)
                if(auto i=resolve_placement(r,id);i!=none){  // about its own centre, following the primary's movement
                    const auto& a=r.assets[r.placements[i].asset];
                    const Vec3 c=a.has_bounds?a.bounds.center():Vec3{};
                    const DVec3 own=x.position+DVec3(x.rotation.rotate(c*x.scale))+(c1-c0);
                    y.position=own-DVec3(y.rotation.rotate(c*y.scale));
                }
            next[id]=y;
        }
        for(const auto& [id,x]:next)edits.set_state(world,r,id,x,finish);
        if(finish){std::vector<EditSession::Step> steps;
            for(const auto& [id,x]:next)steps.push_back({id,drag_previous.at(id),edits.staged(id)});
            edits.record_group(std::move(steps));drag_initial.clear();drag_previous.clear();}
    }
    bool refresh(const Revision& r,World& world) {
        if (catalogue.digest==r.digest) return false;
        catalogue.rebuild(r);
        gizmo.end(); drag_from.reset(); box_start.reset();
        edits.rebase(world,r);  // World dropped every preview with the old revision
        prune_selection(r,selection,selected);
        if (auto p=resolve_placement(r,selected); p!=none) selected_asset=r.assets[r.placements[p].asset].id;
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
        update_pivot(r);
        dirty=true;
        return true;
    }
    // ---- V1.5 window pictures: which picture each window shows, chosen here (see world/WindowPictures.hpp) ----
    using WindowSlot=std::pair<std::string,std::uint32_t>;  // placement id, material slot
    std::string window_status;
    std::size_t mix_turn=0;
    static bool window_asset(const Revision& r,std::uint32_t placement) {
        for(auto m:r.assets[r.placements[placement].asset].materials)
            if(m<r.materials.size()&&r.materials[m].window_material())return true;
        return false;
    }
    std::vector<WindowSlot> window_targets(const Revision& r) const {
        std::vector<WindowSlot> out;
        const auto ids=selection.empty()?std::vector<std::string>{selected}:selection;
        for(const auto& id:ids){
            auto i=resolve_placement(r,id);if(i==none)continue;
            const auto& a=r.assets[r.placements[i].asset];
            for(std::uint32_t s=0;s<a.materials.size();++s)
                if(a.materials[s]<r.materials.size()&&r.materials[a.materials[s]].window_material())
                    out.emplace_back(r.placement_ids[i],s);
        }
        return out;
    }
    std::size_t set_window_picture(WindowPictures& pictures,const Revision& r,const std::string& name) const {
        const auto targets=window_targets(r);
        for(const auto& [id,slot]:targets)pictures.choose(id,slot,name);
        return targets.size();
    }
    // A different picture on each window, row by row; pressing again shuffles them along.
    std::size_t mix_window_pictures(WindowPictures& pictures,const Revision& r) {
        auto targets=window_targets(r);const auto names=pictures.names();
        if(names.empty())return 0;
        std::stable_sort(targets.begin(),targets.end(),[&](const WindowSlot& a,const WindowSlot& b){
            const auto& p=r.placements[resolve_placement(r,a.first)].position;
            const auto& q=r.placements[resolve_placement(r,b.first)].position;
            const long long ph=std::llround(p.y*2),qh=std::llround(q.y*2);
            return ph!=qh?ph<qh:p.x!=q.x?p.x<q.x:p.z<q.z;});
        for(std::size_t i=0;i<targets.size();++i)
            pictures.choose(targets[i].first,targets[i].second,names[(i+mix_turn)%names.size()]);
        ++mix_turn;
        return targets.size();
    }
    // Select the window objects that sit on the selected building.
    std::size_t select_windows_on(const Revision& r,const char* source) {
        const auto box=selection_bounds(r);
        if(!box)return 0;
        const double pad=0.6;
        std::vector<std::string> found;
        for(std::uint32_t i=0;i<r.placements.size()&&found.size()<256;++i){
            if(!window_asset(r,i)||std::find(selection.begin(),selection.end(),r.placement_ids[i])!=selection.end())continue;
            const auto& p=r.placements[i];const auto& a=r.assets[p.asset];
            const DVec3 c=p.position+DVec3(p.rotation.rotate((a.has_bounds?a.bounds.center():Vec3{})*p.scale));
            if(c.x>=box->first.x-pad&&c.x<=box->second.x+pad&&c.y>=box->first.y-pad&&c.y<=box->second.y+pad&&
               c.z>=box->first.z-pad&&c.z<=box->second.z+pad)found.push_back(r.placement_ids[i]);
        }
        if(found.empty())return 0;
        clear_selection(r,source);
        for(const auto& id:found)select_placement(r,id,source,true);
        return found.size();
    }
    // The file dialog answers on another thread, later.
    struct PictureInbox { std::mutex lock; std::vector<std::string> files; };
    static PictureInbox& picture_inbox() { static PictureInbox inbox; return inbox; }
    static void SDLCALL pictures_picked(void*,const char* const* files,int) {
        std::lock_guard guard(picture_inbox().lock);
        for(;files&&*files;++files)picture_inbox().files.emplace_back(*files);
    }
    void take_picked_pictures(WindowPictures& pictures) {
        std::vector<std::string> files;
        {std::lock_guard guard(picture_inbox().lock);files.swap(picture_inbox().files);}
        for(const auto& f:files){
            try{window_status="Added "+pictures.add(fs::path(std::u8string(f.begin(),f.end())));}
            catch(const std::exception& e){window_status=e.what();}
        }
    }
    static bool picture_combo(const char* label,const std::vector<std::string>& names,const std::string& current,
                              const char* none_label,std::string& out) {
        bool changed=false;
        if(ImGui::BeginCombo(label,current.empty()?none_label:current.c_str())){
            if(ImGui::Selectable("As published",false)){out.clear();changed=true;}
            for(const auto& n:names)if(ImGui::Selectable(n.c_str(),n==current)){out=n;changed=true;}
            ImGui::EndCombo();
        }
        return changed;
    }
    void window_section(WindowPictures& pictures,const Revision& r) {
        take_picked_pictures(pictures);
        if(std::none_of(r.materials.begin(),r.materials.end(),[](const auto& m){return m.window_material();}))return;
        ImGui::SeparatorText("Window pictures");
        const auto names=pictures.names();
        const auto targets=window_targets(r);
        try{
            std::string pick_name;
            if(targets.size()>1){
                ImGui::Text("%zu windows selected",targets.size());
                if(picture_combo("##all",names,"","Set all to...",pick_name))set_window_picture(pictures,r,pick_name);
                ImGui::SameLine();
                if(ImGui::Button("Mix"))mix_window_pictures(pictures,r);
            }
            if(targets.size()<=24)for(std::size_t i=0;i<targets.size();++i){
                const auto& [id,slot]=targets[i];
                const auto name=catalogue.names.find(id);
                auto label=name!=catalogue.names.end()?name->second:id.substr(0,8);
                // several windows on one object: tell them apart by the room each was published with
                const auto sharing=std::count_if(targets.begin(),targets.end(),[&](const WindowSlot& t){return t.first==id;});
                if(sharing>1){
                    label=r.materials[r.assets[r.placements[resolve_placement(r,id)].asset].materials[slot]].name;
                    if(label.rfind("BobbinWindow_",0)==0)label=label.substr(13);
                }
                label+="##w"+std::to_string(i);
                ImGui::SetNextItemWidth(150);
                if(picture_combo(label.c_str(),names,pictures.chosen(id,slot),"As published",pick_name))
                    pictures.choose(id,slot,pick_name);
            }
            if(targets.empty()){
                ImGui::TextWrapped("Select a window to choose its picture.");
                if(resolve_placement(r,selected)!=none&&ImGui::Button("Select the windows on this object")&&
                   !select_windows_on(r,"windows on object"))window_status="No window objects found on this one";
            }
            static const SDL_DialogFileFilter filter{"Pictures","png;jpg;jpeg"};
            if(ImGui::Button("Add picture..."))SDL_ShowOpenFileDialog(&Panel::pictures_picked,nullptr,nullptr,&filter,1,nullptr,true);
            ImGui::SameLine();
            if(ImGui::Button("Rescan"))pictures.rescan();
        } catch(const std::exception& e){window_status=e.what();}
        if(!window_status.empty())ImGui::TextWrapped("%s",window_status.c_str());
    }
    // `source` names the UI path or command that changed the selection (logged for diagnostics).
    void pick(const Revision& r,std::uint32_t i,const char* source="ui",bool extend=false) {
        if(gizmo.active!=kNoHandle)return;
        const std::string id=i<r.placement_ids.size()?r.placement_ids[i]:"";
        if(!extend)selection.clear();
        if(!id.empty()){
            auto it=std::find(selection.begin(),selection.end(),id);
            if(extend&&it!=selection.end())selection.erase(it);
            else if(selection.size()<256)selection.push_back(id);
            else {edits.status="Selection limit: 256 objects";return;}
        }
        selected=selection.empty()?"":selection.back();
        selection_changed(r,source);
    }
    void selection_changed(const Revision& r,const char* source) {
        selected_asset.clear();selected_material.clear();
        const auto p=resolve_placement(r,selected);
        if(p!=none)selected_asset=r.assets[r.placements[p].asset].id;
        update_pivot(r);
        BM_INFO("studio: selection %zu objects, primary %s via %s",selection.size(),selected.c_str(),source);
    }
    void clear_selection(const Revision& r,const char* source) { pick(r,none,source); }
    // Every placement whose whole outline is inside the screen rectangle, within picking range: a building only
    // partly in the box, or the ground under it, is left alone. The nearest becomes the primary.
    std::size_t box_select(const Revision& r,const Camera& cam,ImVec2 a,ImVec2 b,float width,float height,bool extend,
                           const char* source) {
        if(gizmo.active!=kNoHandle)return selection.size();
        const View view=View::of(cam,width,height);
        const float x0=std::min(a.x,b.x),x1=std::max(a.x,b.x),y0=std::min(a.y,b.y),y1=std::max(a.y,b.y);
        std::vector<std::pair<double,std::uint32_t>> found;
        for(std::uint32_t i=0;i<r.placements.size()&&i<r.placement_ids.size();++i){
            const auto& asset=r.assets[r.placements[i].asset];
            if(!asset.has_bounds)continue;
            const auto x=edits.current(r,r.placement_ids[i]);
            if(!x)continue;
            const DVec3 centre=x->position+DVec3(x->rotation.rotate(asset.bounds.center()*x->scale));
            const double distance=length(centre-cam.position);
            if(distance>400.0)continue;
            bool inside=true;
            for(int k=0;k<8&&inside;++k){
                const Vec3 c{k&1?asset.bounds.max.x:asset.bounds.min.x,k&2?asset.bounds.max.y:asset.bounds.min.y,k&4?asset.bounds.max.z:asset.bounds.min.z};
                ImVec2 s;
                inside=view.project(x->position+DVec3(x->rotation.rotate(c*x->scale)),s)&&s.x>=x0&&s.x<=x1&&s.y>=y0&&s.y<=y1;
            }
            if(inside)found.push_back({distance,i});
        }
        std::sort(found.begin(),found.end());
        if(!extend)selection.clear();
        const std::size_t room=256-std::min<std::size_t>(256,selection.size());
        std::vector<std::string> add;
        std::size_t over=0;
        for(const auto& [distance,i]:found){
            const auto& id=r.placement_ids[i];
            if(std::find(selection.begin(),selection.end(),id)!=selection.end())continue;
            if(add.size()<room)add.push_back(id);else ++over;
        }
        selection.insert(selection.end(),add.rbegin(),add.rend());
        if(over)edits.status="Selection limit: 256 objects ("+std::to_string(over)+" farther ones left out)";
        selected=selection.empty()?"":selection.back();
        selection_changed(r,source);
        return selection.size();
    }
    bool select_placement(const Revision& r,const std::string& id,const char* source="command",bool extend=false) {
        auto p=resolve_placement(r,id);if(p==none)return false;pick(r,p,source,extend);return true;
    }
    // Ray through a logical viewport position (pixels) using the actual scene camera.
    static Vec3 screen_ray(const Camera& cam,float mx,float my,float width,float height) {
        return View::of(cam,width,height).ray({mx,my});
    }
    std::uint32_t pick_screen(World& world,const Revision& r,const Camera& cam,float mx,float my,float width,float height,
                              const char* source,bool extend=false) {
        if(!(width>0&&height>0&&mx>=0&&my>=0&&mx<=width&&my<=height)) return none;  // never ray-cast from garbage
        auto i=world.pick(cam.position,screen_ray(cam,mx,my,width,height),400.f);
        pick(r,i,source,extend);
        return resolve_placement(r,selected);
    }
    // The part of the window the docked panels leave for the 3D view (logical pixels: x0, y0, x1, y1).
    ImVec4 viewport() const {
        const auto& io=ImGui::GetIO();
        const float x0=!play&&show_outliner?outliner_w:0.f;
        const float x1=io.DisplaySize.x-(!play&&show_inspector?inspector_w:0.f);
        return {x0,kToolbarH,std::max(x0+1.f,x1),std::max(kToolbarH+1.f,io.DisplaySize.y-kStatusH)};
    }
    // Camera navigation only (never moves the player).
    // Fit the selection's bounding sphere (staged transform if any) in the free viewport. yaw/pitch (radians)
    // choose the view direction, otherwise the current one is kept. Without screen_x the target is centred in
    // the area between the docked panels; screen_x in [-0.8,0.8] places it relative to the whole window.
    bool frame_selection(const Revision& r,Game& game,const Camera& cam,float aspect=16.f/9.f,
                         std::optional<float> yaw={},std::optional<float> pitch={},float margin=1.2f,
                         std::optional<float> screen_x={}) {
        auto pi=resolve_placement(r,selected);
        if(pi==none) return false;
        const auto& a=r.assets[r.placements[pi].asset];
        const Xform x=edits.current(r,selected).value_or(published_xform(r,pi));
        DVec3 centre=x.position;
        float radius=5.f;
        if(a.has_bounds) {
            centre=x.position+DVec3(x.rotation.rotate(a.bounds.center()*x.scale));
            radius=std::max(0.25f,length(a.bounds.extent())*x.scale);
        }
        if(selection.size()>1){
            update_pivot(r);centre=gizmo.at_pivot(x).position;radius=.25f;
            for(const auto& id:selection){auto i=resolve_placement(r,id);auto pose=edits.current(r,id);if(i==none||!pose)continue;
                const auto& asset=r.assets[r.placements[i].asset];
                const auto c=pose->position+DVec3(pose->rotation.rotate((asset.has_bounds?asset.bounds.center():Vec3{})*pose->scale));
                radius=std::max(radius,float(length(c-centre))+(asset.has_bounds?length(asset.bounds.extent())*pose->scale:5.f));}
        }
        float offset=screen_x.value_or(0.f), visible=1.f;
        if(!screen_x) {
            const auto v=viewport();
            const float w=std::max(1.f,ImGui::GetIO().DisplaySize.x);
            offset=((v.x+v.z)*.5f-w*.5f)/(w*.5f);
            visible=std::clamp((v.z-v.x)/w,0.2f,1.f);
        }
        auto& rig=game.camera_rig();
        if(yaw) rig.set_yaw(*yaw);
        if(pitch) rig.set_pitch(*pitch);
        Vec3 f=normalize(cam.forward);
        if(yaw||pitch) {
            const float y=yaw.value_or(rig.yaw()), p=pitch.value_or(rig.pitch());
            f={-std::sin(y)*std::cos(p),std::sin(p),-std::cos(y)*std::cos(p)};
        }
        const Vec3 right=normalize(Vec3{-f.z,0.f,f.x});
        const float half_v=cam.fov_y*0.5f, half_h=std::atan(std::tan(half_v)*std::max(0.1f,aspect));
        const float half_vis=std::atan(std::tan(half_h)*visible);
        const float distance=std::clamp(radius*std::max(1.f,margin)/std::sin(std::min(half_v,half_vis)),2.f,400.f);
        const float side=std::clamp(offset,-0.8f,0.8f)*distance*std::tan(half_h);
        rig.set_free_position(centre-DVec3(f*distance)-DVec3(right*side));
        return true;
    }
    // Explicit, revision-bound handoff to WorldBuilder (writes store/studio_selection.json only).
    std::string send_selection(const Revision& r,const fs::path& store_root) {
        auto pi=resolve_placement(r,selected);
        if(pi==none) throw std::runtime_error("Nothing selected");
        RevisionStore store(store_root);
        if(store.active().value_or("")!=r.digest)
            throw std::runtime_error("Active revision changed; wait for runtime acknowledgement");
        const auto& a=r.assets[r.placements[pi].asset];
        nlohmann::json message={{"version",1},{"world",r.world},{"revision",r.digest},
            {"placement",selected},{"asset",a.id}};
        if(selection.size()>1){
            message={{"version",2},{"world",r.world},{"revision",r.digest},{"placements",nlohmann::json::array()}};
            for(const auto& id:selection){const auto i=resolve_placement(r,id);if(i==none)throw std::runtime_error("Selection changed");
                message["placements"].push_back({{"placement",id},{"asset",r.assets[r.placements[i].asset].id}});}
        }
        auto data=message.dump(2);
        write_file_atomic(store_root/"studio_selection.json",
            ByteSpan(reinterpret_cast<const std::uint8_t*>(data.data()),data.size()));
        BM_INFO("studio: selection %s sent to WorldBuilder (revision %.12s)",selected.c_str(),r.digest.c_str());
        return "Selection sent. In Blender choose WorldBuilder > Select Studio entity.";
    }
    // Read-only description of the selection. With a store, the referenced mesh and collision payloads are
    // read and digest-verified on demand (never per frame).
    nlohmann::json inspect_json(const Revision& r,const RevisionStore* store) const {
        using nlohmann::json;
        json out={{"revision",r.digest},{"world",r.world}};
        auto pi=resolve_placement(r,selected);
        if(pi!=none) {
            const auto& p=r.placements[pi];
            out["placement"]={{"id",selected},{"position",{p.position.x,p.position.y,p.position.z}},
                {"rotation_xyzw",{p.rotation.x,p.rotation.y,p.rotation.z,p.rotation.w}},{"scale",p.scale},
                {"cell",{p.cell_x,p.cell_z}}};
            if(auto staged=edits.staged(selected)) out["placement"]["staged"]=xform_json(*staged);
            if(auto name=catalogue.names.find(selected);name!=catalogue.names.end()) out["placement"]["name"]=name->second;
            std::vector<std::string> in;
            for(const auto& [name,members]:r.collections)
                if(std::find(members.begin(),members.end(),pi)!=members.end()) in.push_back(name);
            out["placement"]["collections"]=in;
        }
        auto ai=r.asset_index.find(selected_asset);
        if(ai!=r.asset_index.end() && ai->second<r.assets.size()) {
            const auto& a=r.assets[ai->second];
            json asset={{"id",a.id},{"mesh",a.mesh},{"collision",a.collision},{"cast_shadow",a.cast_shadow},
                {"always_resident",a.always_resident},{"instances",ai->second<catalogue.uses.size()?catalogue.uses[ai->second]:0}};
            if(a.has_bounds) asset["local_bounds"]={{"min",{a.bounds.min.x,a.bounds.min.y,a.bounds.min.z}},
                {"max",{a.bounds.max.x,a.bounds.max.y,a.bounds.max.z}}};
            json mats=json::array();
            for(auto mi:a.materials) if(mi<r.materials.size()) {
                const auto& m=r.materials[mi];
                mats.push_back({{"id",m.id},{"name",m.name},{"metallic",m.metallic},{"roughness",m.roughness},
                    {"base_color",{m.base_color[0],m.base_color[1],m.base_color[2],m.base_color[3]}},
                    {"alpha",int(m.alpha)},{"surface",surface_name(m.surface)},{"tex_base",m.tex_base},
                    {"tex_normal",m.tex_normal},{"tex_orm",m.tex_orm},{"terrain",m.terrain()}});
                if(m.window_material()) {
                    json window={{"room_depth_m",m.window[0][1]},{"room_width_m",m.window[0][2]},{"room_height_m",m.window[0][3]},
                        {"lit_fraction",m.window[1][1]},{"mapping",m.window[1][3]>0.5f?"world":"uv"}};
                    if(m.window[2][0]>0.5f) window["picture"]={{"columns",m.window[2][0]},{"rows",m.window[2][1]},
                        {"depth",m.window[2][2]}};
                    mats.back()["window"]=window;
                }
            }
            asset["materials"]=mats;
            if(store) {
                try {
                    auto mesh=parse_mesh(store->read_object(a.mesh));
                    json lods=json::array();
                    for(const auto& l:mesh.lods) {
                        std::size_t tris=0; for(const auto& s:l.submeshes) tris+=s.count/3;
                        lods.push_back({{"error_m",l.error_m},{"triangles",tris},{"submeshes",l.submeshes.size()}});
                    }
                    asset["mesh_payload"]={{"verified",true},{"vertices",mesh.vertices.size()},{"indices",mesh.indices.size()},
                        {"material_slots",mesh.material_slots.size()},{"lods",lods},{"radius",mesh.radius},
                        {"bounds_min",{mesh.bounds.min.x,mesh.bounds.min.y,mesh.bounds.min.z}},
                        {"bounds_max",{mesh.bounds.max.x,mesh.bounds.max.y,mesh.bounds.max.z}}};
                } catch(const std::exception& e) { asset["mesh_payload"]={{"verified",false},{"error",e.what()}}; }
                if(!a.collision.empty()) try {
                    auto c=parse_col1(store->read_object(a.collision));
                    const char* kinds[]={"?","mesh","convex","box"};
                    asset["collision_payload"]={{"verified",true},{"kind",kinds[std::min<unsigned>(3,unsigned(c.kind))]},
                        {"surface",surface_name(c.surface)},{"vertices",c.vertices.size()},{"triangles",c.indices.size()/3},
                        {"bounds_min",{c.bounds.min.x,c.bounds.min.y,c.bounds.min.z}},
                        {"bounds_max",{c.bounds.max.x,c.bounds.max.y,c.bounds.max.z}}};
                } catch(const std::exception& e) { asset["collision_payload"]={{"verified",false},{"error",e.what()}}; }
            }
            out["asset"]=asset;
        }
        if(selection.size()>1) {
            json members=json::array();
            for(const auto& id:selection){
                const auto i=resolve_placement(r,id);
                if(i==none)continue;
                json member={{"id",id},{"asset",r.assets[r.placements[i].asset].id}};
                if(auto name=catalogue.names.find(id);name!=catalogue.names.end()) member["name"]=name->second;
                members.push_back(std::move(member));
            }
            out["group"]={{"count",members.size()},{"members",members}};
            if(const auto box=selection_bounds(r)) {
                out["group"]["min"]={box->first.x,box->first.y,box->first.z};
                out["group"]["max"]={box->second.x,box->second.y,box->second.z};
            }
        }
        return out;
    }
    // Camera navigation to an owner cell centre, preserving view height; never a player teleport.
    void navigate_cell(const Revision& r,Game& game,const Camera& cam,std::int32_t x,std::int32_t n,const char* source) {
        double wx=(double(x)+.5)*r.cell_m,wz=-(double(n)+.5)*r.cell_m;
        game.camera_rig().set_free_position({wx,cam.position.y,wz});
        BM_INFO("studio: camera to cell [%d, %d] via %s",x,n,source);
    }
    // Overview is metadata only: no terrain mesh loads. Map axes follow runtime X east / -Z north.
    void draw_map(const Revision& r,Game& game,const Camera& cam,ImVec2 size) {
        if(catalogue.cells.empty()) { ImGui::TextUnformatted("No published owner cells"); return; }
        const auto pos=ImGui::GetCursorScreenPos();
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
        const Vec3 f=normalize(cam.forward);  // view direction on the map (north up)
        dl->AddLine(dot_pos,{dot_pos.x+f.x*12.f,dot_pos.y+f.z*12.f},IM_COL32(255,255,255,255),2.f);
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
                    if(!play&&ImGui::IsItemClicked()) navigate_cell(r,game,cam,key.first,key.second,"map click");
                }
            }
        }
        if(stride>1)ImGui::TextUnformatted("Large index: occupancy sampled");
        else ImGui::Text("%.0f x %.0f m published extent",span_x*r.cell_m,span_n*r.cell_m);
    }

    // ---- Toolbar, docked panels and status bar ------------------------------------------------------------
    // Editor look: neutral controls, one blue accent for whatever is switched on (applied once, Studio only).
    bool themed=false;
    void theme() {
        if(themed) return;
        themed=true;
        auto& st=ImGui::GetStyle();
        st.WindowRounding=0.f; st.FrameRounding=3.f; st.GrabRounding=3.f; st.WindowBorderSize=1.f;
        st.FramePadding={7,4}; st.ItemSpacing={6,5};
        auto* c=st.Colors;
        c[ImGuiCol_WindowBg]={0.105f,0.115f,0.13f,0.97f};
        c[ImGuiCol_TitleBg]=c[ImGuiCol_TitleBgActive]={0.14f,0.155f,0.18f,1.f};
        c[ImGuiCol_Border]={0.22f,0.24f,0.28f,1.f};
        c[ImGuiCol_FrameBg]={0.17f,0.185f,0.21f,1.f};
        c[ImGuiCol_FrameBgHovered]={0.22f,0.24f,0.28f,1.f};
        c[ImGuiCol_FrameBgActive]={0.26f,0.29f,0.34f,1.f};
        c[ImGuiCol_Button]={0.20f,0.215f,0.245f,1.f};
        c[ImGuiCol_ButtonHovered]={0.27f,0.30f,0.35f,1.f};
        c[ImGuiCol_ButtonActive]={0.20f,0.42f,0.78f,1.f};
        c[ImGuiCol_Header]={0.20f,0.42f,0.78f,0.55f};
        c[ImGuiCol_HeaderHovered]={0.24f,0.46f,0.82f,0.75f};
        c[ImGuiCol_HeaderActive]={0.20f,0.42f,0.78f,1.f};
        c[ImGuiCol_CheckMark]={0.45f,0.68f,1.f,1.f};
        c[ImGuiCol_SliderGrab]={0.35f,0.55f,0.9f,1.f};
        c[ImGuiCol_SliderGrabActive]={0.45f,0.65f,1.f,1.f};
        c[ImGuiCol_Separator]={0.24f,0.26f,0.30f,1.f};
        c[ImGuiCol_TableRowBgAlt]={1.f,1.f,1.f,0.03f};
    }
    static bool toggle(const char* label,bool on,const char* tip=nullptr) {
        if(on) {
            ImGui::PushStyleColor(ImGuiCol_Button,ImVec4{0.20f,0.42f,0.78f,1.f});
            ImGui::PushStyleColor(ImGuiCol_ButtonHovered,ImVec4{0.26f,0.50f,0.88f,1.f});
        }
        const bool clicked=ImGui::Button(label);
        if(on) ImGui::PopStyleColor(2);
        if(tip && ImGui::IsItemHovered()) ImGui::SetTooltip("%s",tip);
        return clicked;
    }
    static void bar() { ImGui::SameLine(); ImGui::TextDisabled("|"); ImGui::SameLine(); }
    void undo(World& world,const Revision& r) { if(edits.undo(world,r)) BM_INFO("studio: undo"); }
    void redo(World& world,const Revision& r) { if(edits.redo(world,r)) BM_INFO("studio: redo"); }
    void frame_now(const Revision& r,Game& game,const Camera& cam) {
        const auto& io=ImGui::GetIO();
        frame_selection(r,game,cam,io.DisplaySize.x/std::max(1.f,io.DisplaySize.y));
    }
    void draw_toolbar(World& world,Game& game,const Camera& cam,const Revision* r) {
        const auto& io=ImGui::GetIO();
        ImGui::SetNextWindowPos({0,0});
        ImGui::SetNextWindowSize({io.DisplaySize.x,kToolbarH});
        ImGui::Begin("##studio_toolbar",nullptr,ImGuiWindowFlags_NoDecoration|ImGuiWindowFlags_NoMove|
                     ImGuiWindowFlags_NoSavedSettings|ImGuiWindowFlags_NoBringToFrontOnFocus);
        if(toggle(play?"Return to editor":"Play world",play,"Play the published world as the player; return to edit")) {
            play=!play; gizmo.end(); drag_from.reset();
        }
        if(!play) {
            bar();
            if(toggle("Selection mode",selection_mode,"When on, right-click in the viewport selects")) selection_mode=!selection_mode;
            bar();
            const char* names[]={"Select","Move","Rotate","Scale"};
            const char* tips[]={"No gizmo (1)","Move gizmo (2)","Rotate gizmo (3)","Uniform scale gizmo (4)"};
            for(int t=0;t<4;++t) {
                if(t) ImGui::SameLine();
                if(toggle(names[t],int(gizmo.tool)==t,tips[t])) gizmo.tool=Tool(t);
            }
            bar();
            if(toggle(gizmo.local?"Local":"World",gizmo.local,"Gizmo axes: world or the object's own (L)")) gizmo.local=!gizmo.local;
            ImGui::SameLine();
            if(toggle("Snap",gizmo.snap,"Snap moves to 0.5 m, rotations to 15 deg, scale to 0.1")) gizmo.snap=!gizmo.snap;
            ImGui::SameLine();
            static const char* pivot_labels[]={"Pivot: centre","Pivot: active","Pivot: each"};
            if(toggle(pivot_labels[int(gizmo.pivot)],gizmo.pivot!=Gizmo::Pivot::Centre,
                      "What a group turns and scales about: its centre, the last picked object, or each its own centre"))
                gizmo.pivot=Gizmo::Pivot((int(gizmo.pivot)+1)%3);
            bar();
            ImGui::BeginDisabled(!r||edits.undo_stack.empty());
            if(ImGui::Button("Undo")&&r) undo(world,*r);
            ImGui::EndDisabled(); ImGui::SameLine();
            ImGui::BeginDisabled(!r||edits.redo_stack.empty());
            if(ImGui::Button("Redo")&&r) redo(world,*r);
            ImGui::EndDisabled(); ImGui::SameLine();
            ImGui::BeginDisabled(!r||resolve_placement(*r,selected)==none);
            if(ImGui::Button("Frame")&&r) frame_now(*r,game,cam);
            if(ImGui::IsItemHovered()) ImGui::SetTooltip("Fly to the selection (F)");
            ImGui::SameLine();
            if(ImGui::Button("To ground")&&r) ground_now(world,*r);
            if(ImGui::IsItemHovered()) ImGui::SetTooltip("Rest the selection on the surface below it (G)");
            ImGui::SameLine();
            if(ImGui::Button("Deselect")&&r) clear_selection(*r,"toolbar");
            if(ImGui::IsItemHovered()) ImGui::SetTooltip("Clear the selection (Esc)");
            ImGui::EndDisabled();
            bar();
            ImGui::SetNextItemWidth(120);
            ImGui::SliderFloat("##speed",&move_speed,1.f,200.f,"%.0f m/s",ImGuiSliderFlags_Logarithmic);
            if(ImGui::IsItemHovered()) ImGui::SetTooltip("Camera speed (Shift: x5)");
            bar();
            if(toggle("Outliner",show_outliner)) show_outliner=!show_outliner;
            ImGui::SameLine();
            if(toggle("Inspector",show_inspector)) show_inspector=!show_inspector;
        }
        ImGui::End();
    }
    void draw_status(Game& game,const Camera& cam,const FrameTimes& times,const Revision* r) {
        const auto& io=ImGui::GetIO();
        ImGui::SetNextWindowPos({0,io.DisplaySize.y-kStatusH});
        ImGui::SetNextWindowSize({io.DisplaySize.x,kStatusH});
        ImGui::Begin("##studio_status",nullptr,ImGuiWindowFlags_NoDecoration|ImGuiWindowFlags_NoMove|
                     ImGuiWindowFlags_NoSavedSettings|ImGuiWindowFlags_NoBringToFrontOnFocus|ImGuiWindowFlags_NoInputs);
        ImGui::Text("%s | %s | rev %.12s | %zu staged | cam %.1f %.1f %.1f | %.0f FPS  CPU %.1f ms  GPU %.1f ms",
                    play?"PLAY":"EDIT",tool_name(gizmo.tool),r?r->digest.c_str():"-",edits.sendable(),
                    cam.position.x,cam.position.y,cam.position.z,times.frame_ms>0?1000.0/times.frame_ms:0.0,times.cpu_ms,gpu_ms);
        ImGui::SameLine();
        if(play) {
            if(!game.last_message().empty()) ImGui::TextColored({1,0.7f,0.3f,1},"| %s",game.last_message().c_str());
            else ImGui::TextDisabled("| E interact  F5 save  F9 load  Tab cursor");
        } else ImGui::TextDisabled("| RMB select  Ctrl+drag box  drag look  WASD/QE  F frame  G ground  Esc none  1-4 tools");
        ImGui::End();
    }
    void draw_outliner(World& world,Game& game,DiagnosticsState& diagnostics,Lighting& lighting,const Camera& cam,
                       const Revision* r) {
        const auto& io=ImGui::GetIO();
        const float h=io.DisplaySize.y-kToolbarH-kStatusH;
        ImGui::SetNextWindowPos({0,kToolbarH});
        ImGui::SetNextWindowSize({outliner_w,h});
        ImGui::SetNextWindowSizeConstraints({220,h},{std::max(221.f,io.DisplaySize.x*.45f),h});
        if(ImGui::Begin("Outliner",nullptr,ImGuiWindowFlags_NoMove|ImGuiWindowFlags_NoCollapse|ImGuiWindowFlags_NoSavedSettings)) {
            if(r) {
                ImGui::Text("Revision %.12s",r->digest.c_str());
                ImGui::TextDisabled("%zu placements | %zu assets | %zu cells",r->placements.size(),r->assets.size(),catalogue.cells.size());
                ImGui::SetNextItemWidth(-1);
                if(ImGui::InputTextWithHint("##search","Search names and ids",query,sizeof(query))) dirty=true;
                const char* types[]={"Placements","Assets","Materials","Cells"};
                ImGui::SetNextItemWidth(-1);
                if(ImGui::Combo("##catalogue",&kind,types,4)) dirty=true;
                if(dirty) {
                    rows=kind==0?filter(catalogue.placement_keys,query):kind==1?filter(catalogue.asset_keys,query):
                         kind==2?filter(catalogue.material_keys,query):std::vector<std::uint32_t>{};
                    dirty=false;
                }
                const float reserve=150.f+(show_map?250.f:0.f);
                const float list_h=std::max(120.f,ImGui::GetContentRegionAvail().y-reserve);
                if(kind<3) {
                    ImGui::TextDisabled("%zu results | %zu selected (Shift-click)",rows.size(),selection.size());
                    ImGui::BeginChild("catalogue",ImVec2(0,list_h),true);
                    ImGuiListClipper clip;
                    clip.Begin(static_cast<int>(rows.size()));
                    while(clip.Step()) for(int n=clip.DisplayStart;n<clip.DisplayEnd;++n) {
                        auto i=rows[n];
                        const auto& name=kind==0?r->placement_ids[i]:kind==1?r->assets[i].id:r->materials[i].name;
                        const std::string shown=kind==0?catalogue.label(name):name;
                        bool active=kind==0?std::find(selection.begin(),selection.end(),name)!=selection.end():kind==1?selected_asset==name:selected_material==r->materials[i].id;
                        ImGui::PushID(static_cast<int>(i));
                        const bool staged=kind==0&&edits.edits.count(name);
                        if(staged) ImGui::PushStyleColor(ImGuiCol_Text,IM_COL32(255,214,64,255));
                        if(ImGui::Selectable(shown.c_str(),active)) {
                            if(kind==0) pick(*r,i,"catalogue list",ImGui::GetIO().KeyShift);
                            else if(kind==1) {selected_asset=name;selected.clear();selection.clear();selected_material.clear();}
                            else {selected_material=r->materials[i].id;selected.clear();selection.clear();selected_asset.clear();}
                        }
                        if(staged) ImGui::PopStyleColor();
                        if(kind==0&&ImGui::IsItemHovered()&&ImGui::IsMouseDoubleClicked(ImGuiMouseButton_Left)) frame_now(*r,game,cam);
                        ImGui::PopID();
                    }
                    ImGui::EndChild();
                } else {
                    ImGui::TextDisabled("Owner cells (not residency)");
                    ImGui::BeginChild("cells",ImVec2(0,list_h),true);
                    std::size_t shown=0;
                    for(const auto& [cell,n]:catalogue.cells) {
                        if(shown++==256) {ImGui::TextUnformatted("First 256 cells shown");break;}
                        ImGui::PushID(int(shown));
                        char label[64]; std::snprintf(label,sizeof label,"[%d, %d]  %u placements",cell.first,cell.second,n);
                        if(ImGui::Selectable(label)) navigate_cell(*r,game,cam,cell.first,cell.second,"cell list");
                        ImGui::PopID();
                    }
                    ImGui::EndChild();
                }
            } else ImGui::TextUnformatted("No active revision");
            ImGui::SeparatorText("Overlays");
            ImGui::Checkbox("Bounds",&bounds); ImGui::SameLine(); ImGui::Checkbox("Cell grid",&grid);
            ImGui::SameLine(); ImGui::Checkbox("Map",&show_map);
            ImGui::Checkbox("Collision (near view)",&diagnostics.physics_debug);
            const char* views[]={"Lit","Normals","Albedo"};
            ImGui::SetNextItemWidth(-1);
            ImGui::Combo("##view",&lighting.debug_view,views,3);
            if(r&&show_map) {
                ImGui::SeparatorText("Published world map");
                draw_map(*r,game,cam,{std::max(100.f,ImGui::GetContentRegionAvail().x),200.f});
            }
            geography.ui();
        }
        outliner_w=ImGui::GetWindowWidth();
        ImGui::End();
    }
    void transform_editor(World& world,const Revision& r) {
        if(selection.size()>1)return;  // groups are listed by group_section and moved with the gizmo
        auto cur=edits.current(r,selected);
        if(!cur) return;
        Xform x=*cur;
        bool changed=false;
        const float w=(ImGui::GetContentRegionAvail().x-ImGui::GetStyle().ItemSpacing.x*2)/3.f;
        auto row=[&](const char* label){ ImGui::TextUnformatted(label); };
        row("Position (m)  x / y (up) / z");
        double pos[3]={x.position.x,x.position.y,x.position.z};
        for(int k=0;k<3;++k) {
            if(k) ImGui::SameLine();
            ImGui::PushID(k); ImGui::SetNextItemWidth(w);
            ImGui::InputDouble("##p",&pos[k],0,0,"%.3f");
            if(ImGui::IsItemDeactivatedAfterEdit()) { x.position={pos[0],pos[1],pos[2]}; changed=true; }
            ImGui::PopID();
        }
        row("Rotation (deg)  heading / pitch / roll");
        const Vec3 hpr=to_hpr_deg(x.rotation);
        float e[3]={hpr.x+0.f,hpr.y+0.f,hpr.z+0.f};
        for(float& v:e) if(std::fabs(v)<5e-4f) v=0.f;  // no "-0.00"
        for(int k=0;k<3;++k) {
            if(k) ImGui::SameLine();
            ImGui::PushID(10+k); ImGui::SetNextItemWidth(w);
            ImGui::InputFloat("##r",&e[k],0,0,"%.2f");
            if(ImGui::IsItemDeactivatedAfterEdit()) { x.rotation=from_hpr_deg({e[0],e[1],e[2]}); changed=true; }
            ImGui::PopID();
        }
        float sc=x.scale;
        ImGui::SetNextItemWidth(w);
        ImGui::InputFloat("Scale (uniform)",&sc,0,0,"%.4f");
        if(ImGui::IsItemDeactivatedAfterEdit()&&sc>0.f) { x.scale=std::clamp(sc,0.01f,100.f); changed=true; }
        if(ImGui::Button("Heading -15")) { x.rotation=(Quat::yaw(-15.f*kPi/180.f)*x.rotation).normalized(); changed=true; }
        ImGui::SameLine();
        if(ImGui::Button("Heading +15")) { x.rotation=(Quat::yaw(15.f*kPi/180.f)*x.rotation).normalized(); changed=true; }
        ImGui::SameLine();
        ImGui::BeginDisabled(!edits.edits.count(selected));
        if(ImGui::Button("Revert")) edits.revert(world,r,selected);
        ImGui::EndDisabled();
        if(changed) try { edits.stage(world,r,selected,x); } catch(const std::exception& ex) { edits.status=ex.what(); }
    }
    // The members of a group: click one to make it the primary, x to leave it out.
    void group_section(const Revision& r) {
        ImGui::SeparatorText((std::to_string(selection.size())+" objects selected").c_str());
        if(const auto box=selection_bounds(r)){
            const DVec3 size=box->second-box->first;
            ImGui::Text("Group size %.1f x %.1f x %.1f m (x, up, z)",size.x,size.y,size.z);
        }
        std::string remove,primary;
        const float rows=std::min(8.f,float(selection.size()));
        ImGui::BeginChild("members",ImVec2(0,rows*(ImGui::GetTextLineHeightWithSpacing()+3.f)+10.f),true);
        ImGuiListClipper clip;
        clip.Begin(static_cast<int>(selection.size()));
        while(clip.Step()) for(int n=clip.DisplayStart;n<clip.DisplayEnd;++n){
            const auto& id=selection[n];
            ImGui::PushID(n);
            if(ImGui::SmallButton("x"))remove=id;
            if(ImGui::IsItemHovered())ImGui::SetTooltip("Remove from the selection");
            ImGui::SameLine();
            if(ImGui::Selectable(catalogue.label(id).c_str(),id==selected))primary=id;
            ImGui::PopID();
        }
        ImGui::EndChild();
        if(!remove.empty())select_placement(r,remove,"group list",true);
        else if(!primary.empty()&&primary!=selected){
            std::erase(selection,primary);selection.push_back(primary);selected=primary;
            selection_changed(r,"group list");
        }
        ImGui::TextDisabled("Move, rotate and scale act on the whole group.");
    }
    void draw_inspector(World& world,Game& game,const Camera& cam,const Revision* r,const fs::path& store_root) {
        const auto& io=ImGui::GetIO();
        const float h=io.DisplaySize.y-kToolbarH-kStatusH;
        ImGui::SetNextWindowPos({io.DisplaySize.x-inspector_w,kToolbarH});
        ImGui::SetNextWindowSize({inspector_w,h});
        ImGui::SetNextWindowSizeConstraints({240,h},{std::max(241.f,io.DisplaySize.x*.45f),h});
        if(ImGui::Begin("Inspector",nullptr,ImGuiWindowFlags_NoMove|ImGuiWindowFlags_NoCollapse|ImGuiWindowFlags_NoSavedSettings)) {
            if(r) {
                auto pi=resolve_placement(*r,selected);
                if(pi!=none) {
                    const auto& p=r->placements[pi];
                    if(selection.size()>1) group_section(*r);
                    else {
                        ImGui::SeparatorText("Placement");
                        if(auto name=catalogue.names.find(selected);name!=catalogue.names.end()) ImGui::TextWrapped("%s",name->second.c_str());
                        ImGui::TextDisabled("%s",selected.c_str());
                        if(edits.staged(selected)) ImGui::TextColored({1.f,0.84f,0.25f,1.f},"Staged edit - not published");
                        else ImGui::TextDisabled("Published transform");
                        transform_editor(world,*r);
                        ImGui::TextDisabled("Owner cell [%d, %d]",p.cell_x,p.cell_z);
                    }
                    pi=resolve_placement(*r,selected);
                    if(ImGui::Button("Frame (F)")) frame_now(*r,game,cam);
                    ImGui::SameLine();
                    if(ImGui::Button("Send selection to Blender")) {
                        try { sync_status=send_selection(*r,store_root); }
                        catch(const std::exception& e) { sync_status=e.what(); }
                    }
                    if(ImGui::Button("Duplicate here (Ctrl+D)")) duplicate_now(world,*r);
                    ImGui::SameLine();
                    if(ImGui::Button("Delete (Del)")) delete_now(world,*r);
                    if(!sync_status.empty()) ImGui::TextWrapped("%s",sync_status.c_str());
                }
                window_section(world.window_pictures,*r);
                auto ai=r->asset_index.find(selected_asset);
                if(selection.size()<2 && ai!=r->asset_index.end() && ai->second<r->assets.size()) {
                    const auto& a=r->assets[ai->second];
                    ImGui::SeparatorText("Asset");
                    if(a.has_bounds) {
                        auto size=a.bounds.max-a.bounds.min;
                        ImGui::Text("Size %.2f x %.2f x %.2f m (x, up, z)",size.x,size.y,size.z);
                    }
                    ImGui::Text("Used %u time(s) | collision: %s",catalogue.uses[ai->second],a.collision.empty()?"none":"yes");
                    for(auto mi:a.materials) if(mi<r->materials.size()) ImGui::BulletText("%s",r->materials[mi].name.c_str());
                    if(ImGui::TreeNode("Technical")) {
                        ImGui::TextWrapped("Asset %s",a.id.c_str());
                        ImGui::TextWrapped("Mesh %.16s",a.mesh.c_str());
                        ImGui::TextWrapped("Collision %.16s",a.collision.empty()?"none":a.collision.c_str());
                        ImGui::TreePop();
                    }
                }
                if(!selected_material.empty()) for(const auto& m:r->materials) if(m.id==selected_material) {
                    ImGui::SeparatorText("Material");
                    ImGui::TextWrapped("%s",m.name.c_str());
                    ImGui::Text("Metallic %.2f | Roughness %.2f",m.metallic,m.roughness);
                    ImGui::TextWrapped("Base: %s",m.tex_base.c_str());
                    ImGui::TextWrapped("Normal: %s",m.tex_normal.c_str());
                    ImGui::TextWrapped("ORM: %s",m.tex_orm.c_str());
                    break;
                }
                draw_edits(world,*r,store_root);
            } else ImGui::TextUnformatted("No active revision");
        }
        inspector_w=ImGui::GetWindowWidth();
        ImGui::End();
    }
    std::vector<std::string> chosen_ids() const {
        if(!selection.empty())return selection;
        if(selected.empty())return {};
        return {selected};
    }
    std::size_t delete_now(World& world,const Revision& r) {
        std::size_t n=0;
        try{
            n=edits.stage_delete(world,r,chosen_ids());
            if(n){clear_selection(r,"staged delete");edits.status=std::to_string(n)+" staged for deletion (Ctrl+Z brings back)";}
        }catch(const std::exception& e){edits.status=e.what();}
        return n;
    }
    std::size_t duplicate_now(World& world,const Revision& r) {
        std::size_t n=0;
        try{
            n=edits.stage_copy(world,r,chosen_ids());
            edits.status=n?std::to_string(n)+" copy(ies) staged; the original(s) stay where they were"
                          :"Move it first, then Duplicate here: a copy stays at the new place";
        }catch(const std::exception& e){edits.status=e.what();}
        return n;
    }

    void draw_edits(World& world,const Revision& r,const fs::path& store_root) {
        ImGui::SeparatorText("Staged edits");
        ImGui::Text("%zu staged%s",edits.sendable(),edits.edits.size()>edits.sendable()?" (+ conflicts)":"");
        ImGui::SameLine();
        ImGui::BeginDisabled(edits.empty());
        if(ImGui::SmallButton("Revert all")) edits.revert_all(world,r);
        ImGui::EndDisabled();
        if(!edits.edits.empty() && ImGui::BeginTable("edits",3,ImGuiTableFlags_RowBg|ImGuiTableFlags_ScrollY|ImGuiTableFlags_SizingStretchProp,
                                                     ImVec2(0,std::min(150.f,22.f*float(edits.edits.size()+1))))) {
            for(const auto& [id,e]:edits.edits) {
                ImGui::TableNextRow();
                ImGui::TableNextColumn();
                if(ImGui::Selectable((id.substr(0,8)+(e.conflict?" !":"")).c_str(),selected==id,ImGuiSelectableFlags_SpanAllColumns))
                    select_placement(r,id,"edit list");
                ImGui::TableNextColumn();
                const DVec3 d=e.after.position-e.before.position;
                ImGui::Text("%.2f m",std::sqrt(d.x*d.x+d.y*d.y+d.z*d.z));
                ImGui::TableNextColumn();
                const float turn=2.f*std::acos(std::min(1.f,std::fabs((e.after.rotation*e.before.rotation.conjugate()).w)))*180.f/kPi;
                ImGui::Text("%.1f deg  x%.2f",turn,e.after.scale/e.before.scale);
            }
            ImGui::EndTable();
        }
        for(const auto& id:edits.deletions)ImGui::TextColored({1.f,0.5f,0.4f,1.f},"delete  %s",id.substr(0,8).c_str());
        for(const auto& c:edits.copies)ImGui::TextColored({0.5f,0.85f,1.f,1.f},"copy of %s",c.placement.substr(0,8).c_str());
        ImGui::BeginDisabled(!edits.sendable());
        if(ImGui::Button("Send edits to WorldBuilder",ImVec2(-1,0))) {
            try { edits.status=edits.send(r,store_root); } catch(const std::exception& e) { edits.status=e.what(); }
        }
        ImGui::EndDisabled();
        if(!edits.status.empty()) ImGui::TextWrapped("%s",edits.status.c_str());
        ImGui::TextDisabled("Edits stay previews until WorldBuilder applies them to the source objects and publishes "
                            "them with Publish Selected (Delta).");
    }

    // ---- Viewport input: CodeWalker-style navigation, right-click selection and gizmo drags -------------------
    void viewport_input(World& world,const Revision& r,Game& game,const Camera& cam,bool mouse_captured) {
        auto& io=ImGui::GetIO();
        auto& rig=game.camera_rig();
        const float dt=std::min(0.1f,io.DeltaTime);
        if(!io.WantCaptureKeyboard) {
            if(ImGui::IsKeyPressed(ImGuiKey_1,false)) gizmo.tool=Tool::Select;
            if(ImGui::IsKeyPressed(ImGuiKey_2,false)) gizmo.tool=Tool::Move;
            if(ImGui::IsKeyPressed(ImGuiKey_3,false)) gizmo.tool=Tool::Rotate;
            if(ImGui::IsKeyPressed(ImGuiKey_4,false)) gizmo.tool=Tool::Scale;
            if(ImGui::IsKeyPressed(ImGuiKey_L,false)) gizmo.local=!gizmo.local;
            if(ImGui::IsKeyPressed(ImGuiKey_F,false)) frame_now(r,game,cam);
            if(!mouse_captured&&ImGui::IsKeyPressed(ImGuiKey_G,false)) ground_now(world,r);
            if(!mouse_captured&&gizmo.active==kNoHandle&&ImGui::IsKeyPressed(ImGuiKey_Delete,false)) delete_now(world,r);
            if(io.KeyCtrl&&gizmo.active==kNoHandle&&ImGui::IsKeyPressed(ImGuiKey_D,false)) duplicate_now(world,r);
            if(!mouse_captured&&gizmo.active==kNoHandle&&ImGui::IsKeyPressed(ImGuiKey_Escape,false)) clear_selection(r,"Escape");
            if(io.KeyCtrl&&ImGui::IsKeyPressed(ImGuiKey_Z,false)) { if(io.KeyShift) redo(world,r); else undo(world,r); }
            if(io.KeyCtrl&&ImGui::IsKeyPressed(ImGuiKey_Y,false)) redo(world,r);
            if(!io.KeyCtrl) {
                const Vec3 f=normalize(cam.forward), right=normalize(cross(f,cam.up));
                Vec3 move{};
                if(ImGui::IsKeyDown(ImGuiKey_W)||ImGui::IsKeyDown(ImGuiKey_UpArrow)) move+=f;
                if(ImGui::IsKeyDown(ImGuiKey_S)||ImGui::IsKeyDown(ImGuiKey_DownArrow)) move-=f;
                if((ImGui::IsKeyDown(ImGuiKey_D)&&!io.KeyCtrl)||ImGui::IsKeyDown(ImGuiKey_RightArrow)) move+=right;
                if(ImGui::IsKeyDown(ImGuiKey_A)||ImGui::IsKeyDown(ImGuiKey_LeftArrow)) move-=right;
                if(ImGui::IsKeyDown(ImGuiKey_E)) move+=Vec3{0,1,0};
                if(ImGui::IsKeyDown(ImGuiKey_Q)) move-=Vec3{0,1,0};
                if(length(move)>1e-4f)
                    rig.set_free_position(rig.position()+DVec3(normalize(move)*(move_speed*(io.KeyShift?5.f:1.f)*dt)));
            }
        }
        if(mouse_captured) { look_button=-1; return; }  // Tab mouse-look owns the pointer
        const auto vp=viewport();
        const ImVec2 m=io.MousePos;
        const bool over=!io.WantCaptureMouse&&ImGui::IsMousePosValid()&&m.x>=vp.x&&m.x<vp.z&&m.y>=vp.y&&m.y<vp.w;
        const View view=View::of(cam,io.DisplaySize.x,io.DisplaySize.y);
        auto cur=edits.current(r,selected);
        // Gizmo drag in progress: preview every frame, rebuild collision and record one undo step on release.
        if(gizmo.active!=kNoHandle) {
            if(!cur) { gizmo.end(); drag_from.reset(); }
            else {
                const Xform x=gizmo.drag(view,m);
                const bool released=!ImGui::IsMouseDown(ImGuiMouseButton_Left);
                try {
                    apply_selection_drag(world,r,x,released);
                    if(released) {
                        BM_INFO("studio: %s gizmo handle %d released at (%.0f, %.0f): %.4f",tool_name(gizmo.tool),gizmo.active,m.x,m.y,gizmo.readout);
                        gizmo.end(); drag_from.reset();
                    }
                } catch(const std::exception& e) { edits.status=e.what(); cancel_selection_drag(world,r); gizmo.end(); drag_from.reset(); }
            }
            return;
        }
        gizmo.hovered=(cur&&over&&look_button<0)?gizmo.hit(view,*cur,m):kNoHandle;
        if(over&&gizmo.hovered!=kNoHandle&&ImGui::IsMouseClicked(ImGuiMouseButton_Left)) {
            drag_from=edits.staged(selected);
            begin_selection_drag(r);
            if(gizmo.begin(view,*cur,gizmo.hovered,m)) {
                BM_INFO("studio: %s gizmo handle %d grabbed at (%.0f, %.0f)",tool_name(gizmo.tool),gizmo.active,m.x,m.y);
                return;
            }
            drag_from.reset();
        }
        // Ctrl+drag: select everything wholly inside the rectangle (with Shift, add to the selection).
        if(box_start) {
            if(ImGui::IsMouseDown(ImGuiMouseButton_Left)) {
                auto* dl=ImGui::GetForegroundDrawList();
                dl->AddRectFilled(*box_start,m,IM_COL32(90,150,255,40));
                dl->AddRect(*box_start,m,IM_COL32(150,190,255,230));
            } else {
                if(std::hypot(m.x-box_start->x,m.y-box_start->y)>4.f)
                    box_select(r,cam,*box_start,m,io.DisplaySize.x,io.DisplaySize.y,io.KeyShift,"viewport box");
                box_start.reset();
            }
            return;
        }
        if(over&&selection_mode&&io.KeyCtrl&&look_button<0&&ImGui::IsMouseClicked(ImGuiMouseButton_Left)) { box_start=m; return; }
        // Drag with either button to look around (cursor stays free); scroll to dolly.
        if(look_button<0&&over) {
            if(ImGui::IsMouseClicked(ImGuiMouseButton_Left)) look_button=ImGuiMouseButton_Left;
            else if(ImGui::IsMouseClicked(ImGuiMouseButton_Right)) look_button=ImGuiMouseButton_Right;
            if(ImGui::IsMouseClicked(ImGuiMouseButton_Right)) right_press_in_view=true;
        }
        if(look_button>=0) {
            if(ImGui::IsMouseDown(look_button)) {
                rig.set_yaw(rig.yaw()-io.MouseDelta.x*0.0035f);
                rig.set_pitch(std::clamp(rig.pitch()-io.MouseDelta.y*0.0035f,-1.5f,1.5f));
            } else look_button=-1;
        }
        if(over&&io.MouseWheel!=0.f)
            rig.set_free_position(rig.position()+DVec3(normalize(cam.forward)*(io.MouseWheel*std::max(1.f,move_speed*0.25f))));
        // Selection mode: a right click (not a drag) selects what is under the cursor.
        if(ImGui::IsMouseReleased(ImGuiMouseButton_Right)) {
            if(right_press_in_view&&selection_mode&&io.MouseDragMaxDistanceSqr[ImGuiMouseButton_Right]<25.f)
                pick_screen(world,r,cam,m.x,m.y,io.DisplaySize.x,io.DisplaySize.y,"viewport right-click",io.KeyShift);
            right_press_in_view=false;
        }
    }

    void draw(World& world, Game& game, DiagnosticsState& diagnostics, Lighting& lighting,
              const Camera& cam, const FrameTimes& times, bool mouse_captured, const fs::path& store_root) {
        const auto* r=world.revision();
        if(r) { refresh(*r,world); load_names(*r,store_root,ImGui::GetTime()); }
        keep_workspace(store_root);
        theme();
        draw_toolbar(world,game,cam,r);
        if(!play) {
            if(show_outliner) draw_outliner(world,game,diagnostics,lighting,cam,r);
            if(show_inspector) draw_inspector(world,game,cam,r,store_root);
        }
        draw_status(game,cam,times,r);
        world.draw_bounds=bounds;world.draw_cell_grid=grid;
        world.highlight=r?resolve_placement(*r,selected):none;
        if(!r||play) { gizmo.end(); look_button=-1; return; }
        if(gizmo.active==kNoHandle)update_pivot(*r);
        if(scripted) gizmo.hovered=kNoHandle;  // a command script owns selection and edits
        else viewport_input(world,*r,game,cam,mouse_captured);
        if(auto cur=edits.current(*r,selected)) {
            const auto& io=ImGui::GetIO();
            gizmo.draw(ImGui::GetBackgroundDrawList(),View::of(cam,io.DisplaySize.x,io.DisplaySize.y),*cur);
            if(selection.size()>1){
                const auto view=View::of(cam,io.DisplaySize.x,io.DisplaySize.y);
                auto* dl=ImGui::GetBackgroundDrawList();
                for(const auto& id:selection){auto i=resolve_placement(*r,id);auto pose=edits.current(*r,id);if(i==none||!pose)continue;
                    const auto& a=r->assets[r->placements[i].asset];if(!a.has_bounds)continue;
                    ImVec2 screen[8];bool visible[8];
                    for(int k=0;k<8;++k){Vec3 p{k&1?a.bounds.max.x:a.bounds.min.x,k&2?a.bounds.max.y:a.bounds.min.y,k&4?a.bounds.max.z:a.bounds.min.z};
                        visible[k]=view.project(pose->position+DVec3(pose->rotation.rotate(p*pose->scale)),screen[k]);}
                    for(int k=0;k<8;++k)for(int bit:{1,2,4})if(!(k&bit)&&visible[k]&&visible[k|bit])
                        dl->AddLine(screen[k],screen[k|bit],IM_COL32(255,214,64,220),1.5f);
                }
                if(const auto box=selection_bounds(*r)){  // the whole group
                    ImVec2 screen[8];bool visible[8];
                    for(int k=0;k<8;++k)
                        visible[k]=view.project({k&1?box->second.x:box->first.x,k&2?box->second.y:box->first.y,k&4?box->second.z:box->first.z},screen[k]);
                    for(int k=0;k<8;++k)for(int bit:{1,2,4})if(!(k&bit)&&visible[k]&&visible[k|bit])
                        dl->AddLine(screen[k],screen[k|bit],IM_COL32(235,240,250,150),1.f);
                }
            }
        }
    }
};
}
