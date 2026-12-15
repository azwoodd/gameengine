// Right work glove. Local origin is the shaft centre. +Y runs up the haft,
// +Z runs out through the heel of the hand. Profile samples are millimetres.
#pragma once
#include "render/Renderer.hpp"
#include "app/PalmRig.hpp"
#include "world/Revision.hpp"
#include <vector>
#include <algorithm>
#include <array>
#include <cmath>

namespace bm {
struct FieldGlove {
    struct Section { Vec3 p; float a,b; };
    enum Surface { Hide, Knuckle, Welt, Canvas, Strap, Stitch, Rivet, Count };
    std::array<std::shared_ptr<GpuMaterial>,Count> materials;
    std::vector<const GpuMaterial*> slots;
    struct Skin {
        std::shared_ptr<GpuMesh> mesh;
        std::vector<MeshVertex> bind, posed;
    } hand, leftHand, view, other;  // `other` is the left hand, as seen from inside the head
    Vec3 wrist{.036f,-.021f,.071f};
    const SkinnedMesh* fitted=nullptr;

    struct Pattern {
        MeshData m;
        std::array<std::vector<std::uint32_t>,Count> groups;
        // Sweep elliptical sections along a centreline with a parallel-transport
        // frame. Smooth normals across rings including tapered end caps.
        void sew(int mat,Vec3 reference,const std::vector<Section>& path,int sides=18) {
            auto& indices=groups[mat];
            const unsigned base=unsigned(m.vertices.size());
            const auto rows=int(path.size());
            float dist=0;
            for (int i=0;i<rows;++i) {
                Vec3 p=path[i].p;
                if (i) dist+=length(p-path[i-1].p);
                auto axis=normalize(path[std::min(i+1,rows-1)].p-path[std::max(i-1,0)].p);
                Vec3 a=normalize(reference-axis*dot(axis,reference)),b=cross(axis,a);
                reference=a;
                for (int j=0;j<sides;++j) {
                    float t=2*kPi*j/sides;
                    Vec3 n=normalize(a*std::cos(t)+b*std::sin(t));
                    Vec3 dp=a*(path[i].a*std::cos(t))+b*(path[i].b*std::sin(t));
                    Vec3 pos=(p+dp)*.001f;
                    Vec3 tangent=normalize(cross(axis,n));
                    m.vertices.push_back({pos.x,pos.y,pos.z,n.x,n.y,n.z,tangent.x,tangent.y,tangent.z,1,
                        float(j)/sides,dist*.005f});
                    m.bounds.add(pos);
                    if (i) {
                        auto u=base+(i-1)*sides+j,v=base+(i-1)*sides+(j+1)%sides;
                        indices.insert(indices.end(),{u,v,v+sides,u,v+sides,u+sides});
                    }
                }
            }
            auto point=[&](int i,int j){
                const auto& v=m.vertices[base+i*sides+(j+sides)%sides]; return Vec3{v.px,v.py,v.pz};
            };
            for (int i=0;i<rows;++i) for (int j=0;j<sides;++j) {
                auto& v=m.vertices[base+i*sides+j];
                Vec3 n=normalize(cross(point(i,j+1)-point(i,j-1),point(std::min(i+1,rows-1),j)-point(std::max(0,i-1),j)));
                v.nx=n.x; v.ny=n.y; v.nz=n.z;
            }
        }

        void finish(Renderer& r,Skin& skin) {
            m.lods.clear();
            m.indices.clear();
            m.material_slots.clear();
            m.lods.push_back({0,{}});
            for (int k=0;k<Count;++k) if (!groups[k].empty()) {
                m.material_slots.push_back(k);
                m.lods[0].submeshes.push_back({unsigned(m.indices.size()),unsigned(groups[k].size())});
                m.indices.insert(m.indices.end(),groups[k].begin(),groups[k].end());
            }
            m.radius=length(m.bounds.max-m.bounds.min);
            skin.mesh=r.create_mesh(m,"Expedition glove",true);
            skin.bind=m.vertices;
            skin.posed=skin.bind;
        }
    };

    // For the near camera, reuse the selected body's exact hand triangles
    // and UVs. Only a short fabric sleeve is extended behind the wrist.
    void bare(Renderer& r,const SkinnedMesh& mesh,const PalmRig& rig) {
        fitted=&mesh;
        wrist=rig.hands[1].heel();
        for(int j:{7,10}) {
            Pattern g;
            const auto& h=rig.hands[j==10];
            const auto toGrip=inverse(h.local);
            std::vector<int> remap(mesh.base.vertices.size(),-1);
            auto add=[&](size_t i,MeshVertex v) {
                remap[i]=int(g.m.vertices.size());
                g.m.vertices.push_back(v);
                g.m.bounds.add({v.px,v.py,v.pz});
            };
            for(const auto& d:rig.digits[j==10]) add(d.index,PalmRig::curled(d.open,toGrip,j==10?1.f:-1.f));
            for(size_t i=0;i<mesh.base.vertices.size();++i) {
                const auto& v=mesh.base.vertices[i];
                if(mesh.joints[i][0]==j-1 && v.py<h.cuff.y+.022f)
                    add(i,PalmRig::curled(v,toGrip,j==10?1.f:-1.f));
            }
            const auto& src=mesh.base.indices;
            for(size_t i=0;i<src.size();i+=3) {
                int a=remap[src[i]],b=remap[src[i+1]],c=remap[src[i+2]];
                if(a>=0 && b>=0 && c>=0) g.groups[Hide].insert(g.groups[Hide].end(),{unsigned(a),unsigned(b),unsigned(c)});
            }
            const auto heel=h.heel()*1000;
            std::vector<Section> sleeve;
            for(int i=0;i<=52;++i) {
                float t=i/52.f;
                float size=36+35*std::sqrt(t)+std::sin(44*t+std::sin(t*17))*3;
                if(i<5) size=i==0?35.f:41.f;
                sleeve.push_back({heel+Vec3{0,0,4+438*t},size*.91f,size});
            }
            g.sew(Knuckle,{1,0,0},sleeve,32);
            g.finish(r,j==7?other:view);
        }
    }

    void make(Renderer& r) {
        slots.clear();
        const Vec3 colours[]={{.115f,.047f,.021f},{.167f,.076f,.035f},{.039f,.016f,.008f},
            {.055f,.036f,.024f},{.073f,.026f,.011f},{.39f,.216f,.091f},{.49f,.25f,.064f}};
        for (int i=0;i<Count;++i) {
            MaterialDef mat;
            for (int k=0;k<3;++k) mat.base_color[k]=colours[i][k];
            mat.roughness=i==Rivet?.36f:i==Canvas?.93f:.64f;
            mat.metallic=i==Rivet?.62f:0;
            materials[i]=r.create_material(mat,nullptr,nullptr,nullptr);
            slots.push_back(materials[i].get());
        }
        Pattern g;
        constexpr Vec3 x{1,0,0}, y{0,1,0};
        // Glove back, thenar pad and the thumb folded over the first two fingers.
        g.sew(Hide,x,{{{38,1,-32},2,12},{{39,0,-26},10,38},{{42,0,-15},15,48},
            {{43,-2,0},18,51},{{44,-4,16},20,52},{{42,-8,34},23,51},
            {{38,-12,50},30,47},{{35,-16,61},34,44},{{35,-19,68},34,40},{{36,-20,74},35,38},
            {{36,-21,81},37,38},{{36,-21,87},38,39},{{36,-21,94},36,38},
            {{36,-21,108},41,43},{{36,-21,117},43,45},{{36,-21,120},42,42}},28);
        g.sew(Hide,y,{{{42,-16,62},14,12},{{31,-3,55},28,18},{{18,9,48},24,17},
                      {{6,21,42},21,16},{{-7,31,36},18,15},{{-18,34,32},16,15},
                      {{-23,34,29},15.6f,14.7f},{{-26,34,28},14.4f,14},
                      {{-30,33,26},15,14},{{-39,28,20},13,13},{{-45,22,14},11,11},
                      {{-48,19,11},8,8},{{-50,17,9},.2f,.2f}});
        for (int i=0;i<4;++i) {
            const float h=35.f-23.5f*i, size=i==3?.84f:i==2?.95f:1.f;
            std::vector<Section> hoop,seam;
            for (int j=0;j<=31;++j) {
                const float t=j/31.f;
                float theta=.09f+t*(4.42f-.089f*i);
                float r0=37-4.2f*t;
                float a=std::cos(theta)*r0,b=-std::sin(theta)*r0;
                float fold=1.f-.09f*std::pow(std::sin(t*3*kPi),8.f);
                float k=size*(1-.06f*t)*fold*std::sqrt(std::clamp((1-t)*11.f,.0001f,1.f));
                Vec3 centre{a,h+.75f*std::sin(theta)-4*t,b};
                hoop.push_back({centre,k*13.4f,k*15.1f});
                if (j>1 && j<29) seam.push_back({centre+Vec3{a*.236f*k,10.8f*k,b*.236f*k},.9f,.9f});
            }
            g.sew(Knuckle,y,hoop);
            g.sew(Welt,y,seam,7);
        }
        // Reinforced cuff bridges the wrist. Welt and brass stud follow the strap.
        g.sew(Strap,x,{{{36,-21,84},37,38},{{36,-21,86},41,42},{{36,-21,99},42,43},{{36,-21,102},39,40}},28);
        for (float z:{85.f,101.f,115.f}) {
            float radius=z>110?44.f:41.f;
            g.sew(Welt,x,{{{36,-21,z-2},radius-2,radius},{{36,-21,z},radius+1,radius+2},
                          {{36,-21,z+2},radius-2,radius}},28);
        }
        for (int j=0;j<24;++j) {
            auto stitch=[](float a){return Vec3{36+42*std::sin(a),-21+43*std::cos(a),90};};
            float a=j*kPi/12;
            g.sew(Stitch,{0,0,1},{{stitch(a),.8f,.8f},{stitch(a+.13f),.8f,.8f}},6);
        }
        g.sew(Rivet,x,{{{36,19,94},6,6},{{36,23,94},5,5},{{36,25,94},.2f,.2f}});
        // Both versions have exactly the same palm and cuff. In the chase view
        // the coat continues into the survivor's skinned forearm.
        g.finish(r,hand);
        auto mirror=[&](Skin& dest) {
            MeshData m=g.m;
            for(auto& v:m.vertices) v.px=-v.px,v.nx=-v.nx,v.tx=-v.tx,v.tw=-v.tw;
            for(size_t i=0;i+2<m.indices.size();i+=3) std::swap(m.indices[i+1],m.indices[i+2]);
            std::swap(m.bounds.min.x,m.bounds.max.x);
            m.bounds.min.x=-m.bounds.min.x; m.bounds.max.x=-m.bounds.max.x;
            dest.mesh=r.create_mesh(m,"Left glove",true);
            dest.bind=dest.posed=m.vertices;
        };
        mirror(leftHand);
        std::vector<Section> fabric;
        for (int i=0;i<=54;++i) {
            const float t=i/54.f;
            float roll=std::sin(39*t+std::sin(19*t))*std::min(1.f,t*6);
            float radius=38+36*std::sqrt(t)+roll*3.2f;
            fabric.push_back({{36,-21,105+412*t},radius*.96f,radius});
        }
        g.sew(Canvas,x,fabric,28);
        g.sew(Welt,x,{{{36,-21,118},42,42},{{36,-21,125},48,48},
                      {{36,-21,131},49,49},{{36,-21,140},46,46}},28);
        g.finish(r,view);
        mirror(other);
    }

    // elbow is expressed in the same space as the grip. Skin the continuous
    // palm-to-sleeve rings about a single wrist. Only fingers stay shaft-fixed.
    void draw(Renderer& r,const Mat4& grip,bool eyes,Vec3 elbow,bool left=false) {
        auto& skin=left?(eyes?other:leftHand):(eyes?view:hand);
        const Vec3 pivot{left?-wrist.x:wrist.x,wrist.y,wrist.z};
        const auto toward=elbow-grip.transform_point(pivot);
        // In first person the far end of the sleeve must reach past the
        // edge of the view, even at full extension on a forward stroke.
        // Keep the cuff and stitching fixed in the local frame of the hand.
        const float extension=eyes?std::max(0.f,length(toward)/length(grip.transform_dir({0,0,1}))+.10f-.446f):0.f;
        auto axis=normalize(Vec3{dot(toward,grip.transform_dir({1,0,0})),
                                 dot(toward,grip.transform_dir({0,1,0})),
                                 dot(toward,grip.transform_dir({0,0,1}))});
        auto turn=Quat{-axis.y,axis.x,0,1+axis.z}.normalized();
        for (size_t i=0;i<skin.bind.size();++i) {
            auto& v=skin.bind[i];
            if (v.pz<=pivot.z-.025f) continue;
            const float t=std::min(1.f,(v.pz-pivot.z+.025f)/.041f);
            Quat q=t<1 ? slerp({},turn,t*t*(3-2*t)) : turn;
            float z=v.pz+extension*std::clamp((v.pz-.175f)/.342f,0.f,1.f);
            auto pos=pivot+q.rotate(Vec3{v.px,v.py,z}-pivot);
            auto n=q.rotate({v.nx,v.ny,v.nz}), b=q.rotate({v.tx,v.ty,v.tz});
            auto& o=skin.posed[i];
            o.px=pos.x; o.py=pos.y; o.pz=pos.z;
            o.nx=n.x; o.ny=n.y; o.nz=n.z;
            o.tx=b.x; o.ty=b.y; o.tz=b.z;
        }
        r.update_mesh_vertices(*skin.mesh,skin.posed.data(),skin.posed.size());
        DrawInstance di;
        di.mesh=skin.mesh.get();
        di.materials=&slots;
        di.center=grip.transform_point({});
        di.radius=.55f;
        di.cast_shadow=!eyes;
        di.extra[3]=fitted?11.f:3.f;
        for (int i=0;i<3;++i) for (int j=0;j<4;++j) di.rows[4*i+j]=grip.m[j][i];
        r.submit(di);
    }
};
} // namespace bm
