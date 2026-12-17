#pragma once
#include "assets/Payloads.hpp"
#include "forge/gameplay/FieldState.hpp"
#include <algorithm>
#include <cmath>

namespace bm {
// Cut affected survey triangles along the quarter-metre lattice and its diagonals.
// Both original ground and displacement are planar on each resulting polygon.
// Shared tile edges therefore use the same function, including fractional posts.
inline void deformEarth(MeshData& mesh,DVec3 origin,const forge::play::EarthMap& edits) {
    using namespace forge::play;
    if (edits.empty()) return;
    struct Point { double x,y,z,u,v; };
    auto point=[&](unsigned index) {
        const auto& p=mesh.vertices[index];
        return Point{4*(origin.x+p.px),p.py,4*(origin.z+p.pz),p.u,p.v};
    };
    auto indices=std::move(mesh.indices);
    mesh.indices.clear();
    mesh.indices.reserve(indices.size());
    using Poly=std::vector<Point>;
    for (size_t k=0;k<indices.size();k+=3) {
        auto a=point(indices[k]),b=point(indices[k+1]),c=point(indices[k+2]);
        double x0=std::min({a.x,b.x,c.x}),x1=std::max({a.x,b.x,c.x});
        double z0=std::min({a.z,b.z,c.z}),z1=std::max({a.z,b.z,c.z});
        bool touch=false;
        for (auto i=edits.lower_bound({int(std::floor(x0)),INT32_MIN});i!=edits.end() && i->first.first<=x1+1;++i)
            if (i->second.steps() && i->first.second>=z0-1 && i->first.second<=z1+1) { touch=true; break; }
        if (!touch) {
            mesh.indices.insert(mesh.indices.end(),indices.begin()+k,indices.begin()+k+3);
            continue;
        }
        std::vector<Poly> pieces{{a,b,c}};
        for (int axis=0;axis<3;++axis) {
            auto value=[&](Point p){return axis==0?p.x:axis==1?p.z:p.x-p.z;};
            const double end=std::max({value(a),value(b),value(c)});
            for (double line=std::floor(std::min({value(a),value(b),value(c)}))+1;line<end;++line) {
                const auto n=pieces.size();
                for (size_t i=0;i<n;++i) {
                    auto& poly=pieces[i];
                    bool neg=false,pos=false;
                    for (auto p:poly) { neg|=value(p)<line-1e-8; pos|=value(p)>line+1e-8; }
                    if (!neg || !pos) continue;
                    Poly lo,hi;
                    auto p=poly.back();
                    for (auto q:poly) {
                        double d=value(p)-line,e=value(q)-line;
                        if ((d>1e-8 && e< -1e-8)||(e>1e-8 && d< -1e-8)) {
                            double t=d/(d-e);
                            Point m{p.x+t*(q.x-p.x),p.y+t*(q.y-p.y),p.z+t*(q.z-p.z),
                                    p.u+t*(q.u-p.u),p.v+t*(q.v-p.v)};
                            lo.push_back(m); hi.push_back(m);
                        }
                        if (e<=1e-8) lo.push_back(q);
                        if (e>=-1e-8) hi.push_back(q);
                        p=q;
                    }
                    poly=std::move(lo);
                    pieces.push_back(std::move(hi));
                }
            }
        }
        for (const auto& poly:pieces) {
            const unsigned first=unsigned(mesh.vertices.size());
            for (auto p:poly) {
                double x=p.x*.25,z=p.z*.25;
                Vec3 v{float(x-origin.x),float(p.y+earth_height(edits,x,z)),float(z-origin.z)};
                auto h=[&](double u,double w){return earth_height(edits,u,w);};
                auto normal=normalize(Vec3{float(h(x-.08,z)-h(x+.08,z)),.16f,float(h(x,z-.08)-h(x,z+.08))});
                auto tangent=normalize(Vec3{normal.y,-normal.x,0});
                mesh.vertices.push_back({v.x,v.y,v.z,normal.x,normal.y,normal.z,tangent.x,tangent.y,0,1,float(p.u),float(p.v)});
                mesh.bounds.add(v);
                mesh.radius=std::max(mesh.radius,length(v));
            }
            for (unsigned i=2;i<poly.size();++i) {
                const auto& p=poly[0]; const auto& q=poly[i-1]; const auto& r=poly[i];
                if (std::abs((q.x-p.x)*(r.z-p.z)-(q.z-p.z)*(r.x-p.x))>1e-7)
                    mesh.indices.insert(mesh.indices.end(),{first,first+i-1,first+i});
            }
        }
    }
    mesh.lods[0].submeshes[0].count=unsigned(mesh.indices.size());
}
} // namespace bm
