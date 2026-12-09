// Derived geography only. No Revision/World mutation, collision or publishing.
#pragma once
#include "assets/Payloads.hpp"
#include <nlohmann/json.hpp>

namespace bm::studio {
struct PreviewLine { Vec3 a,b; std::uint32_t color; };
struct PreviewTile {
    MeshData mesh;
    DVec3 origin;
    std::vector<PreviewLine> lines;
};
inline double preview_number(const nlohmann::json& v,double limit=20000) {
    require(v.is_number(),"Preview number expected");
    double d=v.get<double>();require(std::isfinite(d)&&std::abs(d)<=limit,"Preview coordinate outside budget");return d;
}
inline PreviewTile decode_preview_tile(const nlohmann::json& j,double expected_x,double expected_y) {
    require(j.at("version")==1&&j.at("n")==32&&j.at("step")==31.25,"Unsupported preview tile grid");
    double x=preview_number(j.at("x0")),y=preview_number(j.at("y0"));
    require(x==expected_x&&y==expected_y,"Preview tile location mismatch");
    const auto& heights=j.at("heights");const auto& quads=j.at("quads");const auto& lines=j.at("lines");
    require(heights.is_array()&&heights.size()==35*35&&quads.is_array()&&quads.size()==32*32,
            "Preview tile grid length");
    require(lines.is_array()&&lines.size()<=4096,"Preview line budget");
    std::array<float,35*35> h;std::array<bool,35*35> valid;
    for(int i=0;i<35*35;++i){valid[i]=!heights[i].is_null();h[i]=valid[i]?float(preview_number(heights[i],10000)):0.f;}
    PreviewTile out;out.origin={x+500,0,-y-500};auto& m=out.mesh;
    m.vertices.reserve(33*33);
    for(int row=0;row<33;++row)for(int col=0;col<33;++col){
        int i=(row+1)*35+col+1;
        float dx=valid[i-1]&&valid[i+1]?(h[i+1]-h[i-1])/62.5f:0.f;
        float dy=valid[i-35]&&valid[i+35]?(h[i+35]-h[i-35])/62.5f:0.f;
        auto normal=normalize(Vec3{-dx,1,dy});
        m.vertices.push_back({col*31.25f-500,h[i],500-row*31.25f,normal.x,normal.y,normal.z,1,0,0,1,0,0});
    }
    for(int row=0;row<32;++row)for(int col=0;col<32;++col){
        const auto& q=quads[row*32+col];require(q==0||q==1,"Preview quad mask must be 0 or 1");
        if(q==0)continue;
        int i=(row+1)*35+col+1;
        require(valid[i]&&valid[i+1]&&valid[i+35]&&valid[i+36],"Preview quad uses missing terrain");
        auto a=std::uint32_t(row*33+col);
        for(auto k:{a,a+1,a+34,a,a+34,a+33}){
            m.indices.push_back(k);const auto& v=m.vertices[k];m.bounds.add({v.px,v.py,v.pz});
        }
    }
    m.material_slots={0};MeshLod lod;lod.submeshes.push_back({0,std::uint32_t(m.indices.size())});m.lods.push_back(lod);
    m.radius=m.bounds.valid()?length(m.bounds.extent()):0;
    for(const auto& line:lines){
        require(line.is_array()&&line.size()==7&&line[0].is_string(),"Invalid preview line");
        const auto kind=line[0].get<std::string>();
        require(kind=="road"||kind=="rail"||kind=="water"||kind=="building","Unknown preview line kind");
        auto point=[&](int offset){
            double px=preview_number(line[offset]),py=preview_number(line[offset+1]),z=preview_number(line[offset+2],10000);
            require(px>=x-.01&&px<=x+1000.01&&py>=y-.01&&py<=y+1000.01,"Preview line outside tile");
            return Vec3{float(px-x-500),float(z),float(500-py+y)};
        };
        std::uint32_t color=kind=="water"?0xffffb050u:kind=="rail"?0xffb8b8b8u:kind=="building"?0xff6db4e8u:0xffe4ececu;
        out.lines.push_back({point(1),point(4),color});
    }
    return out;
}
} // namespace bm::studio
