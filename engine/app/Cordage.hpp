// Laid rope. Every rope, cord and lashing of a frame goes into one dynamic mesh: three strands twisted round
// each other along the line it takes. The picture shows strands lying side by side on a slant, so each modelled
// strand takes one strand of the picture, along its own length. Close up the strands are modelled. Further off
// the same twist is carried by the picture alone on a round section.
#pragma once
#include "render/Renderer.hpp"
#include "core/Math.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <iterator>
#include <memory>
#include <vector>

namespace bm {
// How a picture of laid rope goes on one: where a groove is, the step to the next strand, and the way along it.
struct RopeCloth {
    float lay=6.4f;                  // one full turn, in rope radii
    float origin[2]{};
    float across[2]={1.f/8,0};       // one strand over
    float along[2]={.059f,-.059f};   // per rope radius of length
    bool upright=true;               // the rope's length runs up the picture, otherwise along it
};

class Cordage {
public:
    static constexpr int kStrands=3,kAcross=7,kRing=kStrands*kAcross;
    RopeCloth cloth;

    void begin() { lines_.clear(); }
    // Consecutive pieces of the same line join up. A step in position starts another rope.
    void segment(Vec3 a,Vec3 b,float radius) {
        if (!(length(b-a)>1e-4f)) return;
        if (lines_.empty() || length(lines_.back().back().p-a)>2e-4f) lines_.push_back({{a,radius}});
        lines_.back().push_back({b,radius});
    }
    // An overhand knot pulled tight, lying flat against whatever `out` points away from.
    template<class Cord> static void knot(Cord&& cord,Vec3 p,Vec3 out,Vec3 axis,float radius) {
        out=normalize(out);
        axis=axis-out*dot(axis,out);
        axis=length(axis)>1e-3f?normalize(axis):normalize(cross(out,std::abs(out.y)<.9f?Vec3{0,1,0}:Vec3{1,0,0}));
        const auto side=cross(out,axis);
        auto at=[&](float t) {
            return p+(axis*(std::sin(t)+2*std::sin(2*t))*1.06f+side*(std::cos(t)-2*std::cos(2*t))*.92f-
                out*std::sin(3*t)*1.15f)*radius;
        };
        auto q=at(0);
        for (int i=1;i<=30;++i) {
            const auto v=at(i*2*kPi/30);
            cord(q,v,radius);
            q=v;
        }
    }
    void draw(Renderer& r,const std::vector<const GpuMaterial*>& material) {
        if (lines_.empty()) return;
        v_.clear();
        // Nearest first, so a crowded frame gives up the far ones.
        auto nearest=[](const std::vector<Point>& l) {
            float d=1e9f;
            for (const auto& q:l) d=std::min(d,dot(q.p,q.p));
            return d;
        };
        order_.clear();
        for (size_t i=0;i<lines_.size();++i) order_.push_back({nearest(lines_[i]),i});
        std::sort(order_.begin(),order_.end());
        for (const auto& [d,i]:order_) if (std::sqrt(d)<lines_[i].front().radius*9000) sweep(lines_[i]);
        if (v_.empty()) return;
        // The vertex buffer has a fixed size. Take the smallest that holds this frame and fold the rest away.
        size_t tier=0;
        const size_t rings=v_.size()/kRing;
        while (tier+1<std::size(kRings) && rings>kRings[tier]) ++tier;
        auto& mesh=mesh_[tier];
        if (!mesh) mesh=make(r,kRings[tier]);
        AABB box;
        for (size_t i=0;i<v_.size();i+=kAcross) box.add({v_[i].px,v_[i].py,v_[i].pz});
        const auto last=v_.back();
        v_.resize(kRings[tier]*kRing,last);
        r.update_mesh_vertices(*mesh,v_.data(),v_.size());
        DrawInstance di;
        di.mesh=mesh.get();
        di.materials=&material;
        di.center=box.center();
        di.radius=length(box.extent())+.05f;
        di.visible=di.cast_shadow=true;
        const float rows[12]={1,0,0,0,0,1,0,0,0,0,1,0};
        std::copy(rows,rows+12,di.rows);
        r.submit(di);
    }

private:
    struct Point { Vec3 p; float radius; };
    static constexpr size_t kRings[]={900,3000,8000};
    std::vector<std::vector<Point>> lines_;
    std::vector<std::pair<float,size_t>> order_;
    std::vector<MeshVertex> v_;
    std::array<std::shared_ptr<GpuMesh>,3> mesh_;

    static std::shared_ptr<GpuMesh> make(Renderer& r,size_t rings) {
        MeshData m;
        m.vertices.resize(rings*kRing);
        for (size_t i=0;i+1<rings;++i) for (int s=0;s<kStrands;++s) for (int k=0;k+1<kAcross;++k) {
            const uint32_t a=uint32_t(i*kRing+s*kAcross+k),b=a+1,c=a+kRing,d=c+1;
            m.indices.insert(m.indices.end(),{a,b,c,b,d,c});
        }
        m.material_slots={0};
        m.lods.push_back({0,{{0,uint32_t(m.indices.size())}}});
        m.bounds.add({-1,-1,-1});
        m.bounds.add({1,1,1});
        m.radius=2;
        return r.create_mesh(m,"Rope",true);
    }
    bool full() const { return v_.size()>=kRings[std::size(kRings)-1]*kRing; }
    // `turn` is how far the lay has come round, `along` the length so far in rope radii.
    void ring(Vec3 p,Vec3 x,Vec3 y,Vec3 dir,float radius,float turn,float along,bool modelled) {
        if (full()) return;
        // The outline of three strands pressed together, from one groove to the next.
        static constexpr float angle[kAcross]={-60,-43,-24,0,24,43,60},deep[kAcross]={.60f,.71f,.91f,1.f,.91f,.71f,.60f};
        for (int s=0;s<kStrands;++s) for (int k=0;k<kAcross;++k) {
            // A round section keeps still and lets the picture turn, so it can take long steps.
            const float fixed=s*2*kPi/kStrands+angle[k]*kPi/180,a=modelled?fixed+turn:fixed;
            const float strand=(modelled?fixed:fixed-turn)/(2*kPi/kStrands)+.5f;
            const float nx=std::cos(a),ny=std::sin(a),out=radius*(modelled?deep[k]:.93f);
            const auto n=x*nx+y*ny,q=p+n*out,t=cloth.upright?y*nx-x*ny:dir;
            v_.push_back({q.x,q.y,q.z,n.x,n.y,n.z,t.x,t.y,t.z,1.f,
                cloth.origin[0]+cloth.across[0]*strand+cloth.along[0]*along,
                cloth.origin[1]+cloth.across[1]*strand+cloth.along[1]*along});
        }
    }
    void fold(Vec3 p) {  // an end: the section closes to a point, so the next rope can follow without a web
        if (full()) return;
        for (int i=0;i<kRing;++i) v_.push_back({p.x,p.y,p.z,0,1,0,1,0,0,1,0,0});
    }
    void sweep(const std::vector<Point>& l) {
        if (l.size()<2) return;
        const size_t n=l.size();
        const bool closed=n>3 && length(l.front().p-l.back().p)<3e-3f;
        auto at=[&](int i) {
            if (i<0) return closed?l[n-2].p:l[0].p*2.f-l[1].p;
            if (i>=int(n)) return closed?l[1].p:l[n-1].p*2.f-l[n-2].p;
            return l[size_t(i)].p;
        };
        Vec3 dir=normalize(l[1].p-l[0].p);
        Vec3 x=normalize(cross(dir,std::abs(dir.y)<.9f?Vec3{0,1,0}:Vec3{1,0,0}));
        float turn=0,along=0;
        bool first=true;
        Vec3 prev=l[0].p;
        for (size_t i=0;i+1<n;++i) {
            const auto a=at(int(i)-1),b=l[i].p,c=l[i+1].p,d=at(int(i)+2);
            const float len=length(c-b),away=std::min(length(b),length(c));
            const float radius=std::max(.0015f,(l[i].radius+l[i+1].radius)*.5f);
            const bool modelled=away<radius*480;
            const float step=modelled?std::max(radius*cloth.lay/10,away*.0035f):std::clamp(away*.02f,.03f,.25f);
            const int count=std::clamp(int(std::ceil(len/step)),1,600);
            for (int j=first?0:1;j<=count;++j) {
                const float t=float(j)/count,t2=t*t,t3=t2*t;
                // Through every point of the line, rounded between them.
                const auto p=(b*2.f+(c-a)*t+(a*2.f-b*5.f+c*4.f-d)*t2+(b*3.f-a-c*3.f+d)*t3)*.5f;
                const auto tangent=(c-a)+(a*2.f-b*5.f+c*4.f-d)*(2*t)+(b*3.f-a-c*3.f+d)*(3*t2);
                if (length(tangent)>1e-6f) dir=normalize(tangent);
                x=x-dir*dot(x,dir);
                x=length(x)>1e-4f?normalize(x):normalize(cross(dir,Vec3{.3f,.9f,.2f}));
                const float wide=std::max(.0012f,l[i].radius+(l[i+1].radius-l[i].radius)*t);
                const float ds=length(p-prev);
                turn+=ds*2*kPi/(cloth.lay*wide);
                along+=ds/wide;
                if (first) fold(p),first=false;
                ring(p,x,cross(dir,x),dir,wide,turn,along,modelled);
                prev=p;
            }
        }
        fold(prev);
    }
};
} // namespace bm
