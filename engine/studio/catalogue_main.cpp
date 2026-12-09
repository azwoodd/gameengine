// Metadata-only Asset Explorer CLI: never initializes SDL, physics or a GPU.
#include "studio/Catalogue.hpp"
#include <nlohmann/json.hpp>
#include <cstdio>
using namespace bm;
using nlohmann::json;
int main(int argc,char** argv) {
    if(argc<2||argc>5) {
        std::fprintf(stderr,"Usage: bobbin_catalogue STORE [placements|assets|materials|cells] [query] [limit]\n"); return 2;
    }
    try {
        const std::string kind=argc>2?argv[2]:"assets", query=argc>3?argv[3]:"";
        if(kind!="placements"&&kind!="assets"&&kind!="materials"&&kind!="cells")
            throw std::runtime_error("unknown catalogue type");
        std::size_t limit=argc>4?std::min(1000UL,std::stoul(argv[4])):100;
        RevisionStore store(argv[1]);
        auto d=store.active();
        if(!d) throw std::runtime_error("no active revision");
        auto r=store.load(*d);
        studio::Catalogue cat;cat.rebuild(*r);
        json entries=json::array();
        std::size_t total=0;
        if(kind=="cells") {
            for(const auto& [cell,n]:cat.cells) {
                auto name=std::to_string(cell.first)+","+std::to_string(cell.second);
                if(!query.empty()&&name.find(query)==std::string::npos) continue;
                ++total;
                if(entries.size()<limit) entries.push_back({{"x",cell.first},{"north",cell.second},{"placements",n}});
            }
        } else {
            const auto& keys=kind=="assets"?cat.asset_keys:kind=="placements"?cat.placement_keys:cat.material_keys;
            auto hits=studio::filter(keys,query);total=hits.size();
            for(auto i:hits) {
                if(entries.size()>=limit) break;
                if(kind=="assets") {
                    const auto& a=r->assets[i];
                    entries.push_back({{"id",a.id},{"mesh",a.mesh},{"collision",a.collision},{"instances",cat.uses[i]},{"materials",a.materials}});
                } else if(kind=="placements") {
                    const auto& p=r->placements[i];
                    entries.push_back({{"id",r->placement_ids[i]},{"asset",r->assets[p.asset].id},{"position",{p.position.x,p.position.y,p.position.z}},
                                       {"cell",{p.cell_x,p.cell_z}},{"rotation",{p.rotation.x,p.rotation.y,p.rotation.z,p.rotation.w}},{"scale",p.scale}});
                } else {
                    const auto& m=r->materials[i];
                    entries.push_back({{"id",m.id},{"name",m.name},{"base",m.tex_base},{"normal",m.tex_normal},{"orm",m.tex_orm},{"splat",m.tex_splat}});
                }
            }
        }
        auto out=json{{"ok",true},{"revision",r->digest},{"world",r->world},{"kind",kind},{"total",total},
            {"returned",entries.size()},{"payloads_verified",false},{"entries",entries}};
        std::puts(out.dump(2).c_str()); return 0;
    } catch(const std::exception& e) {
        std::puts(json{{"ok",false},{"error",e.what()}}.dump().c_str());return 1;
    }
}
