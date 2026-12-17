#pragma once
#include "anim/SkinnedMesh.hpp"
#include <algorithm>
#include <cmath>

namespace bm {
// In the grip frame +Y runs across the fingers, +Z back to the wrist.
// All measurements are on the exported body, in metres, before skinning.
struct PalmRig {
    struct Hand {
        Vec3 cuff,centre;
        float span=0;
        Mat4 local;
        Vec3 heel() const { return inverse(local).transform_point(cuff); }
    } hands[2];

    struct Finger { size_t index; MeshVertex open,closed; };
    std::vector<Finger> digits[2];

    static MeshVertex curled(MeshVertex v,const Mat4& toGrip,float side) {
        Vec3 p=toGrip.transform_point({v.px,v.py,v.pz});
        auto n=toGrip.transform_dir({v.nx,v.ny,v.nz});
        p.x*=side;
        n.x*=side;
        const float thumb=std::clamp((.004f-p.x)/.026f,0.f,1.f)*std::clamp((p.y-.028f)/.016f,0.f,1.f)
                        *std::clamp((p.z+.026f)/.012f,0.f,1.f);
        const float d=std::max(0.f,.004f-p.z);
        const float radius=.031f;
        const float angle=std::min(4.05f,d/radius)*(1-thumb);
        auto fold=Quat::yaw(angle);
        const float close=std::clamp((d+.006f)/.032f,0.f,1.f);
        // The little finger is both shorter and more splayed in the bind mesh.
        float base=.025f-.30f*p.y-.36f*d;
        float radial=radius+.77f*(p.x-base);
        Vec3 digit{p.x+(radial-p.x)*close,p.y*(1-.31f*close),std::max(.004f,p.z)};
        auto q=fold.rotate(digit);
        auto pad=Vec3{p.x*.58f,p.y*.64f+.21f*p.x,p.z+.19f*p.x};
        q=lerp(q,pad,thumb);
        n=normalize(fold.rotate(n));
        auto tangent=toGrip.transform_dir({v.tx,v.ty,v.tz});
        tangent.x*=side;
        tangent=normalize(fold.rotate(tangent));
        q.x*=side; n.x*=side; tangent.x*=side;
        v.px=q.x;v.py=q.y;v.pz=q.z;
        v.nx=n.x;v.ny=n.y;v.nz=n.z;
        v.tx=tangent.x;v.ty=tangent.y;v.tz=tangent.z;
        return v;
    }

    void flex(SkinnedMesh& mesh,int mask,float right=1) const {
        for(int i=0;i<2;++i) {
            // Open hands rest in partial flexion. An active grip still uses
            // its full authored range, including opening on release.
            float amount=(mask & (i?1:2))?(i?right:1.f):(i?.26f:.22f);
            for(const auto& d:digits[i]) {
                auto& v=mesh.base.vertices[d.index];
                v=d.open;
                if(amount==0) continue;
                auto& c=d.closed;
                auto mix=[&](float& value,float goal) {value+=(goal-value)*amount;};
                mix(v.px,c.px);mix(v.py,c.py);mix(v.pz,c.pz);
                mix(v.nx,c.nx);mix(v.ny,c.ny);mix(v.nz,c.nz);
                mix(v.tx,c.tx);mix(v.ty,c.ty);mix(v.tz,c.tz);
            }
        }
    }

    void fit(const SkinnedMesh& mesh) {
        for(int j:{7,10}) {
            auto& h=hands[j==10];
            const float side=j==7?-1.f:1.f;
            float tip=1,top=0;
            auto sample=[&](auto visit) {
                for(size_t i=0;i<mesh.base.vertices.size();++i) if(mesh.joints[i][0]==j) {
                    const auto& v=mesh.base.vertices[i];
                    visit(Vec3{v.px,v.py,v.pz});
                }
            };
            sample([&](Vec3 p){tip=std::min(tip,p.y); top=std::max(top,p.y);});
            h.span=top-tip;
            if(h.span<.12f || h.span>.30f) {
                h.cuff={side*.20f,.96f,0}; h.span=.20f;
            } else {
                Vec3 lo{1,2,1},hi{-1,-1,-1};
                sample([&](Vec3 p){ if(p.y>top-.055f*h.span) {lo=vmin(lo,p);hi=vmax(hi,p);} });
                h.cuff=(lo+hi)*.5f;
                h.cuff.y=top;
            }
            // Trace the knuckle ridge on the back, excluding the opposing thumb.
            float back=0,nearZ=1,farZ=-1;
            const float level=h.cuff.y-.44f*h.span;
            sample([&](Vec3 p) {
                if(std::abs(p.y-level)<.045f*h.span && p.x*side>h.cuff.x*side-.028f) {
                    back=std::max(back,p.x*side);
                    nearZ=std::min(nearZ,p.z); farZ=std::max(farZ,p.z);
                }
            });
            if(back==0) back=side*h.cuff.x+.013f;
            h.centre={side*(back-.047f),level,(nearZ+farZ)*.5f};
            h.local=Mat4::trs(h.centre,Quat::axis_angle({1,0,0},-kPi*.5f),1);
            auto& list=digits[j==10];
            list.clear();
            const auto toGrip=inverse(h.local);
            for(size_t i=0;i<mesh.base.vertices.size();++i) if(mesh.joints[i][0]==j) {
                const auto& v=mesh.base.vertices[i];
                auto c=curled(v,toGrip,side);
                auto q=h.local.transform_point({c.px,c.py,c.pz});
                auto n=h.local.transform_dir({c.nx,c.ny,c.nz});
                auto t=h.local.transform_dir({c.tx,c.ty,c.tz});
                list.push_back({i,v,{q.x,q.y,q.z,n.x,n.y,n.z,t.x,t.y,t.z,v.tw,v.u,v.v}});
            }
        }
    }
    Mat4 frame(const std::vector<Mat4>& pose,bool left) const {
        return hands[!left].local*pose[left?7:10];
    }

    // Reach a palm target with a continuous elbow pole. The last joint maps
    // the measured cuff onto the end of the forearm, not the handle centre.
    void reach(std::vector<Mat4>& pose,const Vec3* bind,bool left,Mat4 target,Vec3 pole,float weight=1) const {
        const int j=left?5:8;
        const auto& h=hands[!left];
        const auto root=pose[j].transform_point(bind[j]);
        const auto wrist=target.transform_point(h.heel());
        auto d=wrist-root;
        const float dist=length(d);
        if(dist<.001f || weight<=0) return;
        d*=1/dist;
        const float upper=length(bind[j+1]-bind[j]),lower=length(h.cuff-bind[j+1]);
        float along=(dist*dist+upper*upper-lower*lower)/(2*dist);
        along=std::clamp(along,dist*.32f,dist*.68f);
        auto normal=pole-d*dot(d,pole);
        if(length(normal)<.01f) normal=cross(d,std::abs(d.y)<.9f?Vec3{0,1,0}:Vec3{1,0,0});
        const auto elbow=root+d*along+normalize(normal)*std::sqrt(std::max(.00004f,upper*upper-along*along));
        auto segment=[](Vec3 a,Vec3 b,Vec3 p,Vec3 q) {
            auto u=normalize(b-a),v=normalize(q-p),axis=cross(u,v);
            auto rot=dot(u,v)<-.9999f?Quat::axis_angle({1,0,0},kPi):Quat{axis.x,axis.y,axis.z,1+dot(u,v)}.normalized();
            // Scale only along the bone if a contact lies just outside the reach.
            auto stretch=Mat4::identity();
            float delta=length(q-p)/length(b-a)-1.f;
            for(int i=0;i<3;++i) for(int k=0;k<3;++k) stretch.m[i][k]+=delta*u[i]*u[k];
            return Mat4::translation(-a)*stretch*Mat4::trs(p,rot,1);
        };
        Mat4 solved[]={segment(bind[j],bind[j+1],root,elbow),segment(bind[j+1],h.cuff,elbow,wrist),inverse(h.local)*target};
        for(int i=0;i<3;++i) for(int a=0;a<4;++a) for(int b=0;b<3;++b) {
            auto& val=pose[j+i].m[a][b];
            val+=(solved[i].m[a][b]-val)*weight;
        }
    }
};
} // namespace bm
