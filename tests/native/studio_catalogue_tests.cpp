// Regression tests: no renderer, no payloads, no source mutation.
#include "studio/Catalogue.hpp"
#include "studio/PreviewData.hpp"
#include "world/WindowPictures.hpp"
#include "script/ScriptHost.hpp"
#include <cstdio>
#include <fstream>
using namespace bm;
int main(){
    int failures=0;
    auto check=[&](bool pass,const char* what){if(!pass){std::fprintf(stderr,"FAIL: %s\n",what);++failures;}};
    Revision r;r.digest="first";
    AssetDef a;a.id="Brick Mill";a.mesh="abc";r.assets.push_back(a);
    AssetDef b;b.id="Canal";r.assets.push_back(b);
    MaterialDef m;m.name="Red Brick";m.id="brick";r.materials.push_back(m);
    Placement p;p.asset=0;p.cell_x=-1;p.cell_z=2;
    Placement q=p;q.asset=1;
    r.placements={p,p,q};r.placement_ids={"building-a","building-b","canal-a"};
    r.placement_index={{"building-a",0},{"building-b",1},{"canal-a",2}};
    studio::Catalogue c;c.rebuild(r);
    check(c.uses==std::vector<std::uint32_t>{2,1},"instance counts");
    check(c.cells.size()==1&&c.cells.at({-1,2})==3,"negative owner cell");
    check(studio::filter(c.asset_keys,"BRICK")==std::vector<std::uint32_t>{0},"case-insensitive filter");
    check(studio::filter(c.placement_keys,"brick").size()==2,"placement asset search");
    check(studio::filter(c.material_keys,"red").size()==1,"material search");
    check(studio::filter(c.asset_keys,"").size()==2,"empty query");
    check(studio::resolve_placement(r,"building-b")==1,"stable placement ID");
    check(studio::resolve_placement(r,"missing")==studio::none,"missing selection");
    std::swap(r.placements[0],r.placements[2]);std::swap(r.placement_ids[0],r.placement_ids[2]);
    r.placement_index={{"canal-a",0},{"building-b",1},{"building-a",2}};
    r.digest="second";c.rebuild(r);
    check(studio::resolve_placement(r,"building-a")==2,"selection remap on revision");
    check(c.uses[0]==2&&c.digest=="second","rebuild does not accumulate counts");
    // Readable names from WorldBuilder's names.json: shown and searchable, never an identity.
    c.names=studio::placement_names({{"version",1},{"placements",{{"building-a",{{"name","1830 Warehouse roof"}}},
        {"building-b",{{"name",7}}},{"canal-a",nlohmann::json::object()}}}});
    c.rebuild(r);
    check(c.names.size()==1,"only text names are kept");
    check(studio::filter(c.placement_keys,"warehouse").size()==1,"search by readable name");
    check(c.label("building-a")=="1830 Warehouse roof  [building]","label shows name and short id");
    check(c.label("canal-a")=="canal-a","label falls back to the id");
    check(studio::placement_names(nlohmann::json::array()).empty(),"unexpected names file is ignored");
    // A new revision that dropped the primary of a group leaves another member as primary.
    std::vector<std::string> group={"building-a","gone-b","canal-a","gone"};std::string primary="gone";
    studio::prune_selection(r,group,primary);
    check(group==std::vector<std::string>({"building-a","canal-a"})&&primary=="canal-a","primary falls back to a member");
    primary="building-a";studio::prune_selection(r,group,primary);
    check(primary=="building-a","surviving primary is kept");
    group={"gone"};primary="gone";studio::prune_selection(r,group,primary);
    check(group.empty()&&primary.empty(),"empty selection has no primary");
    // The optional coarse layer must not turn missing heights into ground or accept unbounded data.
    nlohmann::json tile={{"version",1},{"x0",0},{"y0",0},{"n",32},{"step",31.25},
        {"heights",std::vector<float>(35*35,10.f)},{"quads",std::vector<int>(32*32,1)},{"lines",nlohmann::json::array()}};
    auto decoded=studio::decode_preview_tile(tile,0,0);
    check(decoded.mesh.indices.size()==6144&&decoded.mesh.vertices.size()==1089,"preview grid budget");
    check(decoded.origin.x==500&&decoded.origin.z==-500,"preview east/north axes");
    check(decoded.mesh.vertices.front().ny==1,"preview normal points up");
    auto reject=[&](const nlohmann::json& bad){try{studio::decode_preview_tile(bad,0,0);return false;}catch(const std::exception&){return true;}};
    auto bad=tile;bad["heights"][36]=nullptr;check(reject(bad),"preview refuses triangles using missing data");
    bad["quads"][0]=0;check(!reject(bad),"preview allows explicit missing quad");
    bad=tile;bad["n"]=100000;check(reject(bad),"preview refuses oversized grid");
    bad=tile;bad["x0"]=1000;check(reject(bad),"preview rejects wrong tile location");
    bad=tile;bad["heights"][36]=1e30;check(reject(bad),"preview rejects out-of-range height");
    bad=tile;bad["lines"].push_back({"road",-1,0,10,10,0,10});check(reject(bad),"preview rejects external line");
    // Tile v2: per-source terrain submeshes, explicit missing data, building blockouts.
    auto v2=tile;v2["version"]=2;
    std::vector<int> qm(32*32,1);for(int i=0;i<32;++i)qm[i]=2;qm[40]=0;qm[41]=3;v2["quads"]=qm;
    v2["heights"][2*35+9]=nullptr;  // post (row 1, col 8): allowed because every quad touching it is missing
    for(int i:{7,8,39})v2["quads"][i]=0;
    v2["blocks"]=nlohmann::json::array({nlohmann::json::array({10.0,22.0,0,{100,100,120,100,120,110,100,110},{0,1,2,0,2,3}}),
                                        nlohmann::json::array({10.0,18.0,1,{300,300,310,300,305,310},{0,1,2}})});
    auto t2=studio::decode_preview_tile(v2,0,0);
    check(t2.mesh.material_slots==std::vector<std::uint32_t>({0,1,2,3}),"v2 slots: EA, Terrain 50, measured, estimated");
    check(t2.mesh.lods[0].submeshes[1].count==30*6,"v2 Terrain 50 quads in their own submesh");
    check(t2.missing_quads==4&&t2.blocks==2&&t2.estimated_blocks==1,"v2 missing quads and blocks counted");
    bool roof_up=true,walls_out=true;
    for(std::size_t k=t2.mesh.lods[0].submeshes[2].first;k<t2.mesh.lods[0].submeshes[2].first+t2.mesh.lods[0].submeshes[2].count;k+=3){
        const auto& A=t2.mesh.vertices[t2.mesh.indices[k]];const auto& B=t2.mesh.vertices[t2.mesh.indices[k+1]];
        const auto& C=t2.mesh.vertices[t2.mesh.indices[k+2]];
        Vec3 e1{B.px-A.px,B.py-A.py,B.pz-A.pz},e2{C.px-A.px,C.py-A.py,C.pz-A.pz};
        Vec3 f{e1.y*e2.z-e1.z*e2.y,e1.z*e2.x-e1.x*e2.z,e1.x*e2.y-e1.y*e2.x};
        if(A.ny>0.5f&&f.y<=0)roof_up=false;
        // centre of block 1 in tile-local engine space: (110-500, *, 500-105)
        if(A.ny<0.5f&&((A.px-(-390.f))*A.nx+(A.pz-395.f)*A.nz)<0)walls_out=false;
        if(A.ny<0.5f&&(f.x*A.nx+f.z*A.nz)<=0)walls_out=false;
    }
    check(roof_up&&walls_out,"v2 blocks: roofs face up, walls face outward with matching winding");
    auto badb=v2;badb["blocks"][0][4]={0,1,9,0,2,3};check(reject(badb),"v2 rejects roof index outside ring");
    badb=v2;badb["blocks"][0][1]=5.0;check(reject(badb),"v2 rejects inverted block");
    badb=v2;badb["quads"][0]=4;check(reject(badb),"v2 rejects unknown quad kind");
    auto noblocks=studio::decode_preview_tile(v2,0,0,false);check(noblocks.blocks==0,"far tiles decode without blocks");
    {   // window pictures chosen in the engine
        namespace fs=std::filesystem;
        const auto art=fs::path(__FILE__).parent_path()/".."/".."/"blender_addon"/"textures"/"window";
        const auto tmp=fs::temp_directory_path()/"bobbin_window_pictures_test";
        fs::remove_all(tmp);fs::create_directories(tmp);
        bm::WindowPictures w;w.open(tmp/"world",art);
        check(w.has("shop")&&w.has("living")&&w.chosen("p1",0).empty(),"built-in pictures listed, nothing chosen");
        w.choose("p1",0,"shop");
        bm::WindowPictures again;again.open(tmp/"world",art);
        check(again.chosen("p1",0)=="shop","a choice is saved with the world");
        again.choose("p1",0,"");check(again.choices().empty(),"and can be put back to the published picture");
        bool refused=false;try{again.choose("p1",0,"nothing")  ;}catch(const std::exception&){refused=true;}
        check(refused,"an unknown picture is refused");
        const auto mine=tmp/"My Shop!.png";fs::copy_file(art/"living.png",mine);
        check(again.add(mine)=="My Shop"&&again.add(mine)=="My Shop","adding copies into the world once");
        fs::copy_file(art/"office.png",mine,fs::copy_options::overwrite_existing);
        check(again.add(mine)=="My Shop 2","a different picture with the same name keeps both");
        {std::ofstream(tmp/"bad.png")<<"not a picture";}
        refused=false;try{again.add(tmp/"bad.png");}catch(const std::exception&){refused=true;}
        check(refused,"a file that is not a picture is refused");
        auto img=again.load("My Shop");
        check(img.width==512&&img.height==512&&img.mips.size()==10,"pictures load with mips");
        check(again.show("p2",0,"shop")&&again.shown().at("p2").at(0)=="shop"&&!again.choices().count("p2"),
              "a script's picture is shown but never saved");
        fs::remove_all(tmp);
    }
    {   // gameplay scripts: sandbox, budgets, callbacks, reload
        namespace fs=std::filesystem;
        const auto dir=fs::temp_directory_path()/"bobbin_script_test";
        fs::remove_all(dir);fs::create_directories(dir);
        struct Fake:bm::ScriptWorld {
            std::string shown;
            std::string find(const std::string& n) const override{return n=="shop window"?"w1":"";}
            bool position(const std::string& id,std::array<double,3>& p) const override{p={10,0,0};return id=="w1";}
            bool set_window_picture(const std::string& id,const std::string& pic) override{shown=pic;return id=="w1";}
        } fake;
        std::vector<std::string> lines;
        bm::ScriptHost host(fake,[&](const std::string& l){lines.push_back(l);});
        auto write=[&](const char* name,const char* text){std::ofstream(dir/name)<<text;};
        write("a.lua","local w=world.find('shop window')\n"
              "function on_load() assert(io==nil and os==nil and require==nil and load==nil and dofile==nil) end\n"
              "function on_hour(h) world.set_window_picture(w, h>=17 and 'shop' or '') end\n"
              "world.on_interact(w, 3, function() world.set_window_picture(w,'cafe') end)\n");
        check(host.load(dir)==1&&host.errors().empty(),"a script loads in the sandbox");
        host.update(0.016,18.0);check(fake.shown=="shop","on_hour reaches the world");
        host.interact({0,0,0});check(fake.shown=="shop","out of reach does nothing");
        host.interact({9,0,0});check(fake.shown=="cafe","interaction in reach runs");
        write("b.lua","function on_update() while true do pcall(function() while true do end end) end end\n");
        write("c.lua","local t={} for i=1,1e7 do t[i]=string.rep('x',1000)..i end\n");
        write("d.lua","this is not lua");
        check(host.load(dir)==2,"memory hog and broken script are refused at load");
        host.update(0.016,9.0);
        check(host.running()==1&&host.errors().size()==3,"an endless loop is stopped and switched off; the others run");
        fs::remove(dir/"b.lua");fs::remove(dir/"c.lua");fs::remove(dir/"d.lua");
        check(host.load(dir)==1&&host.errors().empty(),"reload starts clean");
        fs::remove_all(dir);
    }
    return failures?1:0;
}
