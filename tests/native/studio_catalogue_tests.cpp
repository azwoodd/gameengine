// Regression tests: no renderer, no payloads, no source mutation.
#include "studio/Catalogue.hpp"
#include "studio/PreviewData.hpp"
#include <cstdio>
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
    return failures?1:0;
}
