// Derived geography only. No Revision/World mutation, collision or publishing.
// Tile v1: quads 0 missing / 1 measured. Tile v2: quads 0 missing, 1 EA 1 m LiDAR, 2 OS Terrain 50,
// 3 published detailed cell (the world draws it); "blocks" are footprint blockouts
// [base_z, top_z, estimated, [x,y ring, CCW], [roof triangle indices]].
#pragma once
#include "assets/Payloads.hpp"
#include <nlohmann/json.hpp>

namespace bm::studio {
struct PreviewLine { Vec3 a,b; std::uint32_t color; };
struct PreviewTile {
    MeshData mesh;  // material slots: 0 EA 1 m terrain, 1 Terrain 50 terrain, 2 blocks (measured height), 3 blocks (estimated)
    DVec3 origin;
    std::vector<PreviewLine> lines;
    int blocks=0,estimated_blocks=0,missing_quads=0;
};
namespace preview_colour {  // ABGR
constexpr std::uint32_t road=0xffe4ececu, rail=0xffb8b8b8u, water=0xffffb050u, building=0xff6db4e8u,
    boundary=0xffd040d0u, missing=0xff2020e0u, state_published=0xff40d040u, state_ea=0xff30b8f0u,
    state_t50=0xfff0a040u, state_missing=0xff2020e0u;
}
inline double preview_number(const nlohmann::json& v,double limit=20000) {
    require(v.is_number(),"Preview number expected");
    double d=v.get<double>();require(std::isfinite(d)&&std::abs(d)<=limit,"Preview coordinate outside budget");return d;
}
inline PreviewTile decode_preview_tile(const nlohmann::json& j,double expected_x,double expected_y,bool with_blocks=true) {
    const int version=j.at("version").get<int>();
    require((version==1||version==2)&&j.at("n")==32&&j.at("step")==31.25,"Unsupported preview tile grid");
    double x=preview_number(j.at("x0")),y=preview_number(j.at("y0"));
    require(x==expected_x&&y==expected_y,"Preview tile location mismatch");
    const auto& heights=j.at("heights");const auto& quads=j.at("quads");const auto& lines=j.at("lines");
    require(heights.is_array()&&heights.size()==35*35&&quads.is_array()&&quads.size()==32*32,
            "Preview tile grid length");
    require(lines.is_array()&&lines.size()<=4096,"Preview line budget");
    std::array<float,35*35> h;std::array<bool,35*35> valid;
    for(int i=0;i<35*35;++i){valid[i]=!heights[i].is_null();h[i]=valid[i]?float(preview_number(heights[i],10000)):0.f;}
    PreviewTile out;out.origin={x+500,0,-y-500};auto& m=out.mesh;
    auto local=[&](double px,double py,double z){return Vec3{float(px-x-500),float(z),float(500-py+y)};};
    m.vertices.reserve(33*33);
    for(int row=0;row<33;++row)for(int col=0;col<33;++col){
        int i=(row+1)*35+col+1;
        float dx=valid[i-1]&&valid[i+1]?(h[i+1]-h[i-1])/62.5f:0.f;
        float dy=valid[i-35]&&valid[i+35]?(h[i+35]-h[i-35])/62.5f:0.f;
        auto normal=normalize(Vec3{-dx,1,dy});
        m.vertices.push_back({col*31.25f-500,h[i],500-row*31.25f,normal.x,normal.y,normal.z,1,0,0,1,0,0});
    }
    std::array<std::vector<std::uint32_t>,4> slot;
    std::array<int,32*32> kind{};
    for(int row=0;row<32;++row)for(int col=0;col<32;++col){
        const auto& q=quads[row*32+col];
        require(q.is_number_integer()&&q>=0&&q<=(version==1?1:3),"Preview quad mask out of range");
        int k=kind[row*32+col]=q.get<int>();
        if(k==0||k==3)continue;
        int i=(row+1)*35+col+1;
        require(valid[i]&&valid[i+1]&&valid[i+35]&&valid[i+36],"Preview quad uses missing terrain");
        auto a=std::uint32_t(row*33+col);
        for(auto v:{a,a+1,a+34,a,a+34,a+33})slot[k-1].push_back(v);
    }
    // Missing data is shown, never hidden: a red cross on every missing quad, at the H0 datum.
    auto post=[&](int row,int col){int i=(row+1)*35+col+1;return Vec3{col*31.25f-500,valid[i]?h[i]:0.f,500-row*31.25f};};
    for(int row=0;row<32;++row)for(int col=0;col<32;++col)if(kind[row*32+col]==0){
        ++out.missing_quads;
        Vec3 a{col*31.25f-500,0,500-row*31.25f},b{a.x+31.25f,0,a.z-31.25f};
        out.lines.push_back({a,b,preview_colour::missing});out.lines.push_back({{a.x,0,b.z},{b.x,0,a.z},preview_colour::missing});
    }
    // Tile development-state outline along the ground: published / EA 1 m / Terrain 50 / missing.
    int counts[4]{};for(int k:kind)++counts[k];
    std::uint32_t state=counts[3]?preview_colour::state_published:counts[1]>=counts[2]&&counts[1]?preview_colour::state_ea:
        counts[2]?preview_colour::state_t50:preview_colour::state_missing;
    for(int s=0;s<32;++s){
        out.lines.push_back({post(0,s),post(0,s+1),state});out.lines.push_back({post(32,s),post(32,s+1),state});
        out.lines.push_back({post(s,0),post(s+1,0),state});out.lines.push_back({post(s,32),post(s+1,32),state});
    }
    auto tri=[&](std::vector<std::uint32_t>& dst,std::uint32_t a,std::uint32_t b,std::uint32_t c,Vec3 n){
        const auto& A=m.vertices[a];const auto& B=m.vertices[b];const auto& C=m.vertices[c];
        Vec3 e1{B.px-A.px,B.py-A.py,B.pz-A.pz},e2{C.px-A.px,C.py-A.py,C.pz-A.pz};
        Vec3 f{e1.y*e2.z-e1.z*e2.y,e1.z*e2.x-e1.x*e2.z,e1.x*e2.y-e1.y*e2.x};
        if(f.x*n.x+f.y*n.y+f.z*n.z<0)std::swap(b,c);   // same winding rule as the terrain grid
        dst.insert(dst.end(),{a,b,c});
    };
    if(version==2&&with_blocks&&j.contains("blocks")){
        const auto& blocks=j.at("blocks");require(blocks.is_array()&&blocks.size()<=20000,"Preview block budget");
        std::size_t ring_total=0;
        for(const auto& b:blocks){
            require(b.is_array()&&b.size()==5&&b[3].is_array()&&b[4].is_array(),"Invalid preview block");
            double base=preview_number(b[0],10000),top=preview_number(b[1],10000);
            require(top>base&&top-base<=450,"Preview block height");
            bool est=b[2].get<int>()!=0;
            const auto& ring=b[3];const auto& roof=b[4];
            const std::size_t n=ring.size()/2;
            require(ring.size()%2==0&&n>=3&&n<=4096&&roof.size()==3*(n-2),"Preview block ring/roof size");
            ring_total+=n;require(ring_total<=24000,"Preview block vertex budget");
            std::vector<Vec3> p(n);
            for(std::size_t k=0;k<n;++k){
                double px=preview_number(ring[2*k]),py=preview_number(ring[2*k+1]);
                require(px>=x-500&&px<=x+1500&&py>=y-500&&py<=y+1500,"Preview block outside tile");
                p[k]=local(px,py,0);
            }
            auto& dst=slot[est?3:2];
            const auto first=std::uint32_t(m.vertices.size());
            for(auto v:p)m.vertices.push_back({v.x,float(top),v.z,0,1,0,1,0,0,1,0,0});
            for(std::size_t k=0;k<roof.size();k+=3){
                auto i0=roof[k].get<std::size_t>(),i1=roof[k+1].get<std::size_t>(),i2=roof[k+2].get<std::size_t>();
                require(i0<n&&i1<n&&i2<n,"Preview roof index");
                tri(dst,first+std::uint32_t(i0),first+std::uint32_t(i1),first+std::uint32_t(i2),{0,1,0});
            }
            for(std::size_t k=0;k<n;++k){
                Vec3 a=p[k],c=p[(k+1)%n];
                Vec3 d{c.x-a.x,0,c.z-a.z};float len=std::sqrt(d.x*d.x+d.z*d.z);if(len<1e-3f)continue;
                Vec3 nrm{-d.z/len,0,d.x/len};  // outward for a counter-clockwise (east/north) ring
                const auto w=std::uint32_t(m.vertices.size());
                for(auto v:{Vec3{a.x,float(base),a.z},Vec3{c.x,float(base),c.z},Vec3{c.x,float(top),c.z},Vec3{a.x,float(top),a.z}})
                    m.vertices.push_back({v.x,v.y,v.z,nrm.x,nrm.y,nrm.z,1,0,0,1,0,0});
                tri(dst,w,w+1,w+2,nrm);tri(dst,w,w+2,w+3,nrm);
            }
            ++out.blocks;if(est)++out.estimated_blocks;
        }
    }
    MeshLod lod;
    for(std::uint32_t s=0;s<4;++s){
        if(slot[s].empty())continue;
        lod.submeshes.push_back({std::uint32_t(m.indices.size()),std::uint32_t(slot[s].size())});
        m.material_slots.push_back(s);
        for(auto k:slot[s]){m.indices.push_back(k);const auto& v=m.vertices[k];m.bounds.add({v.px,v.py,v.pz});}
    }
    m.lods.push_back(lod);
    m.radius=m.bounds.valid()?length(m.bounds.extent()):0;
    for(const auto& line:lines){
        require(line.is_array()&&line.size()==7&&line[0].is_string(),"Invalid preview line");
        const auto kind_name=line[0].get<std::string>();
        require(kind_name=="road"||kind_name=="rail"||kind_name=="water"||kind_name=="building"||kind_name=="boundary",
                "Unknown preview line kind");
        auto point=[&](int offset){
            double px=preview_number(line[offset]),py=preview_number(line[offset+1]),z=preview_number(line[offset+2],10000);
            require(px>=x-.01&&px<=x+1000.01&&py>=y-.01&&py<=y+1000.01,"Preview line outside tile");
            return local(px,py,z);
        };
        using namespace preview_colour;
        std::uint32_t color=kind_name=="water"?water:kind_name=="rail"?rail:kind_name=="building"?building:
            kind_name=="boundary"?boundary:road;
        out.lines.push_back({point(1),point(4),color});
    }
    return out;
}
} // namespace bm::studio
