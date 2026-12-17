#pragma once
// What an archer carries: longbow, arrows and quiver, made from the numbers of a BowDef and an ArrowDef. The stave
// is bent afresh for every drawn frame, so limbs, string and arrow always agree with the draw the rules know.
// Generated colours remain the fallback for worlds without a verified joinery texture.
#include "core/Math.hpp"
#include "forge/gameplay/Archery.hpp"
#include "render/Renderer.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <memory>
#include <vector>

namespace bm {
class BowArt {
public:
    enum Slot { Stave, Grip, Horn, Linen, Shaft, Steel, Feather, Hide, Inlay, Count };
    static constexpr int kQuiver=14;  // arrows that show in it

    void make(Renderer& r,const forge::play::ArrowDef& arrow) {
        auto wood=picture(r,"bow wood",256,1024,[](float u,float v) {
            // The pale sapwood is left on the back, which faces away from the archer. The heart is the belly.
            const float edge=std::abs(u-.25f)-.165f+.035f*(noise(u*3,v*7,11)-.5f);
            return grain(u,v,std::clamp(.5f-edge*28.f,0.f,1.f));
        });
        auto ash=picture(r,"arrow wood",64,512,[](float u,float v){return grain(u*.6f,v*.6f+3.1f,.93f);});
        auto hide=picture(r,"quiver hide",256,256,[](float u,float v) {
            const float blot=noise(u*5,v*5,21)*.6f+noise(u*13,v*13,22)*.4f,pore=noise(u*120,v*120,23);
            const float k=.74f+.36f*blot-.17f*std::max(0.f,pore-.62f)*2.6f;
            return Vec3{.50f,.315f,.185f}*k;
        });
        auto vane=picture(r,"goose feather",256,64,[](float u,float v) {
            const float barb=.5f+.5f*std::sin((u*58+v*11+noise(u*9,v*2,31)*.7f)*2*kPi);
            const float bar=std::clamp(.5f+1.2f*std::sin((u*4.2f+v*.75f+noise(u*6,v*3,32)*.5f)*2*kPi),0.f,1.f);
            const auto c=Vec3{.40f,.33f,.265f}*(1-bar)+Vec3{.705f,.645f,.555f}*bar;
            return c*(.80f+.20f*barb)*(1.f-.28f*v*v);
        });
        struct Look { Vec3 tint; float rough,metal; std::shared_ptr<GpuTexture> map; };
        const Look looks[Count]={{{1,1,1},.46f,0,wood},{{.43f,.36f,.31f},.78f,0,hide},{{.052f,.041f,.033f},.27f,0,nullptr},
            {{.40f,.315f,.185f},.82f,0,nullptr},{{1,1,1},.56f,0,ash},{{.30f,.295f,.285f},.42f,.86f,nullptr},
            {{1,1,1},.88f,0,vane},{{1,1,1},.72f,0,hide},{{.49f,.255f,.082f},.41f,.74f,nullptr}};
        for (int i=0;i<Count;++i) {
            MaterialDef mat;
            mat.base_color[0]=looks[i].tint.x; mat.base_color[1]=looks[i].tint.y; mat.base_color[2]=looks[i].tint.z;
            mat.roughness=looks[i].rough;
            mat.metallic=looks[i].metal;
            materials_[size_t(i)]=r.create_material(mat,looks[i].map,nullptr,nullptr);
            slots_.push_back(materials_[size_t(i)].get());
        }
        length_=float(arrow.length_m);
        makeArrow(r,float(arrow.thick_m)*.5f);
        makeQuiver(r);
    }
    // Reuse the world's verified CC0 joinery albedo. Its grain runs across
    // the image. Sample two separate strips lengthwise in the existing UVs.
    std::shared_ptr<GpuTexture> grainColour,grainNormal,grainRough;
    void timberFinish(Renderer& r,const std::shared_ptr<GpuTexture>& grainMap) {
        if((!grainMap && !grainColour) || !ready()) return;
        for(int slot:{int(Stave),int(Shaft)}) {
            MaterialDef m;
            const auto tint=slot==Stave?Vec3{.76f,.565f,.41f}:Vec3{1.19f,1.17f,1.06f};
            for(int c=0;c<3;++c) m.base_color[c]=tint[c];
            m.roughness=grainRough?.91f:slot==Stave?.56f:.65f;
            auto& uv=m.uv_xform[0];
            uv[0]=0;uv[1]=slot==Stave?2.15f:.93f;
            uv[3]=slot==Stave?.17f:.047f;uv[4]=0;uv[5]=slot==Stave?.196f:.72f;
            for(int k:{1,2}) std::copy_n(uv,6,m.uv_xform[k]);
            materials_[slot]=r.create_material(m,grainColour?grainColour:grainMap,grainNormal,grainRough);
            slots_[slot]=materials_[slot].get();
        }
    }
    bool ready() const { return !slots_.empty(); }

    // `back`: the string behind the grip, metres. `at` takes the bow's own space, as BowDef has it, to the camera's.
    void bow(Renderer& r,const forge::play::BowDef& b,double back,const Mat4& at,bool shadow) {
        Shape s;
        bend(s,b,back,length(at.transform_point({})));
        if (!bow_) {
            s.finish();
            bow_=r.create_mesh(s.m,"Longbow",true);
        } else r.update_mesh_vertices(*bow_,s.m.vertices.data(),s.m.vertices.size());
        submit(r,*bow_,0,at,1.f,shadow);
    }
    // Its string end at the origin, its point at -Z.
    void arrow(Renderer& r,const Mat4& at,bool shadow) {
        const float far=length(at.transform_point({0,0,-.4f}));
        submit(r,*arrow_,far>r.lod_distance(.0011f)?1:0,at,.5f,shadow && far<30,{0,0,-length_*.5f});
    }
    // Hangs from its mouth, which is at the origin and opens along +Y.
    void quiver(Renderer& r,const Mat4& at,int arrows,bool shadow) {
        submit(r,*quiver_,0,at,.45f,shadow,{0,-.25f,0});
        for (int i=0;i<std::min(arrows,kQuiver);++i) {
            const float out=.033f*std::sqrt((i+.5f)/kQuiver),turn=2.39996f*i;
            const Vec3 side{std::cos(turn)*out,0,std::sin(turn)*out};
            const auto lean=Quat::axis_angle({0,0,1},-side.x*1.7f)*Quat::axis_angle({1,0,0},side.z*1.7f);
            const auto down=lean*Quat::axis_angle({1,0,0},-kPi*.5f)*Quat::axis_angle({0,0,1},turn*1.7f);
            arrow(r,Mat4::trs(side+Vec3{0,length_-.48f+.016f*std::sin(turn*3),0},down,1)*at,shadow);
        }
    }

private:
    struct Ring { Vec3 p,x,y; float a,b,c; float v; };  // half axes: along x, along +y and along -y
    struct Shape {
        MeshData m;
        std::vector<std::array<std::vector<std::uint32_t>,Count>> lods{1};
        std::uint32_t add(Vec3 p,Vec3 n,Vec3 t,float u,float v) {
            m.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,u,v});
            return std::uint32_t(m.vertices.size()-1);
        }
        // Round the ring from x to y, outward normals when y is cross(way,x).
        void tube(int lod,Slot slot,const std::vector<Ring>& rings,int sides,float wraps=1,bool caps=true) {
            auto& out=lods[size_t(lod)][slot];
            const auto base=std::uint32_t(m.vertices.size());
            const int n=int(rings.size());
            auto at=[&](int i,int j) {
                const auto& q=rings[size_t(i)];
                const float t=2*kPi*j/sides,s=std::sin(t);
                return q.p+q.x*(q.a*std::cos(t))+q.y*((s>0?q.b:q.c)*s);
            };
            for (int i=0;i<n;++i) for (int j=0;j<=sides;++j) {
                const auto round=at(i,j+1)-at(i,j-1),along=at(std::min(i+1,n-1),j)-at(std::max(i-1,0),j);
                auto normal=cross(round,along);
                const float t=2*kPi*j/sides;
                normal=length(normal)>1e-10f?normalize(normal):normalize(rings[size_t(i)].x*std::cos(t)+rings[size_t(i)].y*std::sin(t));
                add(at(i,j),normal,length(round)>1e-9f?normalize(round):rings[size_t(i)].x,wraps*j/sides,rings[size_t(i)].v);
                if (i && j) {
                    const auto d=base+std::uint32_t(i*(sides+1)+j),c=d-1,b=d-std::uint32_t(sides+1),a=b-1;
                    out.insert(out.end(),{a,b,d,a,d,c});
                }
            }
            if (caps) for (int end:{0,n-1}) {
                const auto way=normalize(rings[size_t(end)].p-rings[size_t(end?n-2:1)].p);
                const auto mid=add(rings[size_t(end)].p,way,rings[size_t(end)].x,.5f,rings[size_t(end)].v);
                for (int j=0;j<=sides;++j) {
                    const auto k=add(at(end,j),way,rings[size_t(end)].x,wraps*j/sides,rings[size_t(end)].v);
                    if (j) { if (end) out.insert(out.end(),{mid,k-1,k}); else out.insert(out.end(),{mid,k,k-1}); }
                }
            }
        }
        // Straight and round, from a to b.
        void cord(int lod,Slot slot,Vec3 a,Vec3 b,float ra,float rb,int sides,float from=0,float to=1,bool caps=false) {
            const auto way=normalize(b-a),x=normalize(cross(std::abs(way.x)<.8f?Vec3{1,0,0}:Vec3{0,1,0},way)),y=cross(way,x);
            tube(lod,slot,{{a,x,y,ra,ra,ra,from},{b,x,y,rb,rb,rb,to}},sides,1,caps);
        }
        void facet(int lod,Slot slot,Vec3 a,Vec3 b,Vec3 c) {
            const auto n=normalize(cross(b-a,c-a)),t=normalize(b-a);
            const auto i=add(a,n,t,0,0);
            add(b,n,t,1,0); add(c,n,t,0,1);
            auto& out=lods[size_t(lod)][slot];
            out.insert(out.end(),{i,i+1,i+2});
        }
        void finish(float coarse=.003f) {
            m.indices.clear(); m.lods.clear(); m.material_slots.clear();
            std::vector<int> used;
            for (int k=0;k<Count;++k) for (const auto& l:lods) if (!l[size_t(k)].empty()) { used.push_back(k); break; }
            for (int k:used) m.material_slots.push_back(std::uint32_t(k));
            for (size_t l=0;l<lods.size();++l) {
                MeshLod lod;
                lod.error_m=l?coarse:0;
                for (int k:used) {
                    const auto& list=lods[l][size_t(k)];
                    lod.submeshes.push_back({std::uint32_t(m.indices.size()),std::uint32_t(list.size())});
                    m.indices.insert(m.indices.end(),list.begin(),list.end());
                }
                m.lods.push_back(lod);
            }
            m.bounds={};
            for (const auto& v:m.vertices) m.bounds.add({v.px,v.py,v.pz});
            m.radius=length(m.bounds.max-m.bounds.min);
        }
    };
    std::array<std::shared_ptr<GpuMaterial>,Count> materials_;
    std::vector<const GpuMaterial*> slots_;
    std::shared_ptr<GpuMesh> bow_,arrow_,quiver_;
    float length_=.76f;

    void submit(Renderer& r,const GpuMesh& mesh,std::uint32_t lod,const Mat4& at,float radius,bool shadow,Vec3 centre={}) {
        DrawInstance di;
        di.mesh=&mesh;
        di.lod=lod;
        di.materials=&slots_;
        di.center=at.transform_point(centre);
        di.radius=radius;
        di.cast_shadow=shadow;
        for (int i=0;i<3;++i) for (int j=0;j<4;++j) di.rows[4*i+j]=at.m[j][i];
        r.submit(di);
    }

    static void bend(Shape& s,const forge::play::BowDef& b,double back,float far=0) {
        constexpr int half=42,sides=24;
        constexpr Vec3 x{1,0,0};
        const auto shape=forge::play::bow_shape(b,back);
        auto ring=[&](float u,float more=0) {  // u from -1, the lower tip, to 1, the upper
            const auto p=forge::play::limb_point(b,shape.bend,std::abs(u));
            const float side=u<0?-1.f:1.f,c=float(std::cos(p.turn)),n=side*float(std::sin(p.turn)),a=std::abs(u);
            const float wide=.0158f*(1-.62f*std::pow(a,1.7f)),thick=.0136f*(1-.58f*std::pow(a,1.35f));
            return Ring{{0,side*float(p.y),float(p.z)},x,{0,n,-c},wide+more,thick*.74f+more,thick*1.24f+more,(u+1)*.5f};
        };
        std::vector<Ring> stave;
        for (int i=-half;i<=half;++i) stave.push_back(ring(float(i)/half*.985f));
        // A subtle hand-finished silhouette with paired copper pinstripes.
        // Keep the animation curve and the gameplay definition identical.
        for(auto& q:stave) {
            float fade=std::clamp((std::abs(q.v-.5f)-.052f)*13,0.f,1.f);
            float ripple=fade*(.025f*std::sin(51*q.v)+.017f*std::sin(107*q.v+.72f));
            q.a*=1+ripple;
            q.b*=1-.64f*ripple;
            q.c*=1+.46f*ripple;
        }
        s.tube(0,Stave,stave,sides);
        for(float side:{-1.f,1.f}) for(float mark:{.091f,.104f,.303f,.313f}) {
            float t=side*mark;
            s.tube(0,Inlay,{ring(t-.003f,.0001f),ring(t-.002f,.00065f),
                              ring(t+.002f,.00065f),ring(t+.003f,.0001f)},sides,1,false);
        }
        // Hide wound on where the hand goes, its ends whipped with linen.
        std::vector<Ring> hold;
        for (int i=-5;i<=5;++i) hold.push_back(ring(i*.0122f,.0019f+(i%2?.0004f:0)));
        for (auto& q:hold) q.v=(q.v-.5f)*13;
        s.tube(0,Grip,hold,sides,2);
        for (float e:{-.066f,.066f}) s.tube(0,Linen,{ring(e-.005f,.0011f),ring(e-.003f,.0024f),ring(e+.003f,.0024f),ring(e+.005f,.0011f)},sides);
        // Horn at the tips, with the loops of the string lying round it.
        for (float side:{-1.f,1.f}) {
            std::vector<Ring> horn{ring(side*.955f,.0004f),ring(side*.966f,.0017f),ring(side*.985f,.0012f),ring(side,.0004f)};
            auto tip=horn.back();
            const auto way=normalize(horn[3].p-horn[2].p);
            for (auto [go,size]:{std::pair{.010f,.55f},std::pair{.016f,.12f}}) {
                auto q=tip;
                q.p=q.p+way*go; q.a*=size; q.b*=size; q.c*=size;
                horn.push_back(q);
            }
            if (side<0) std::reverse(horn.begin(),horn.end());
            s.tube(0,Horn,horn,10);
            s.tube(0,Linen,side<0?std::vector<Ring>{ring(-.981f,.0026f),ring(-.977f,.0034f),ring(-.973f,.0026f)}:
                                  std::vector<Ring>{ring(.973f,.0026f),ring(.977f,.0034f),ring(.981f,.0026f)},10);
        }
        const Vec3 hand{0,float(b.rest.y),float(back)};
        for (float side:{-1.f,1.f}) {
            const auto q=ring(side*.977f);
            const auto tip=q.p-q.y*q.c;
            const auto way=normalize(tip-hand);
            const float line=std::clamp(far*.00062f,.00135f,.006f);  // never thinner than is seen as a line from there
            s.cord(0,Linen,hand,tip,line,line,6);
            s.cord(0,Linen,hand,hand+way*.062f,.0021f,.0021f,8,0,1,true);  // served, where fingers and arrow wear it
        }
    }
    void makeArrow(Renderer& r,float thick) {
        Shape s;
        s.lods.resize(2);
        const float L=length_,neck=L-.046f;
        constexpr Vec3 x{1,0,0},y{0,-1,0};
        auto ring=[&](float z,float radius){return Ring{{0,0,-z},x,y,radius,radius,radius,z/L};};
        s.tube(0,Shaft,{ring(.013f,thick*1.04f),ring(.22f,thick),ring(neck,thick*.96f)},10);
        s.tube(0,Horn,{ring(-.004f,thick*.86f),ring(.001f,thick*1.18f),ring(.014f,thick*1.12f)},10);
        for (float z:{.030f,.187f}) s.tube(0,Linen,{ring(z,thick*1.03f),ring(z+.002f,thick*1.22f),ring(z+.010f,thick*1.22f),ring(z+.012f,thick*1.03f)},10);
        s.tube(0,Steel,{ring(neck-.020f,thick*1.26f),ring(neck,thick*1.18f),ring(neck+.010f,thick*.62f)},10);
        s.tube(1,Shaft,{ring(0,thick*1.1f),ring(neck,thick*1.1f)},4);
        // A small two-edged hunting head.
        const Vec3 tip{0,0,-L};
        auto blade=[&](int lod) {
            const Vec3 base{0,0,-neck-.002f},wide{.0118f,0,-neck-.012f},up{0,.0026f,-neck-.014f};
            for (float a:{-1.f,1.f}) for (float b:{-1.f,1.f}) {
                const Vec3 edge{wide.x*a,0,wide.z},ridge{0,up.y*b,up.z};
                if (a*b>0) { s.facet(lod,Steel,ridge,edge,tip); s.facet(lod,Steel,edge,ridge,base); }
                else { s.facet(lod,Steel,edge,ridge,tip); s.facet(lod,Steel,ridge,edge,base); }
            }
        };
        blade(0); blade(1);
        for (int f=0;f<3;++f) {
            const float turn=kPi*.5f+f*2*kPi/3;
            const Vec3 out{std::cos(turn),std::sin(turn),0},flat{-std::sin(turn),std::cos(turn),0};
            for (int lod:{0,1}) {
                const int columns=lod?3:14,rows=lod?1:3;
                for (float face:{-1.f,1.f}) {
                    const auto base=std::uint32_t(s.m.vertices.size());
                    for (int i=0;i<=columns;++i) for (int j=0;j<=rows;++j) {
                        const float t=float(i)/columns,v=float(j)/rows;
                        const float high=.0185f*std::min(1.f,t*7.5f+.12f)*std::pow(std::max(0.f,1-t),.72f);
                        // The barbs lean back and the vane curls a little to one side.
                        const auto p=out*(thick*.86f+high*v)+flat*(.0026f*v*v)+Vec3{0,0,-(.036f+.152f*t)+.013f*v*(1-t)};
                        const auto n=normalize(flat-out*(.28f*v))*face;
                        s.add(p,n,{0,0,-1},t,v);
                        if (i && j) {
                            const auto d=base+std::uint32_t(i*(rows+1)+j),c=d-1,b=d-std::uint32_t(rows+1),a=b-1;
                            auto& list=s.lods[size_t(lod)][Feather];
                            if (face>0) list.insert(list.end(),{a,d,c,a,b,d}); else list.insert(list.end(),{a,c,d,a,d,b});
                        }
                    }
                }
            }
        }
        s.finish();
        arrow_=r.create_mesh(s.m,"Arrow");
    }
    void makeQuiver(Renderer& r) {
        Shape s;
        constexpr Vec3 x{1,0,0},y{0,0,-1};  // rings go upward
        auto ring=[&](float down,float more=0) {
            const float radius=.0405f+.011f*(1-down/.50f)+more;
            return Ring{{0,-down,0},x,y,radius,radius*.88f,radius*.88f,down*2.6f};
        };
        s.tube(0,Hide,{ring(.503f,-.040f),ring(.502f,-.008f),ring(.494f),ring(.38f),ring(.25f,.0012f),ring(.12f),ring(0)},22,1,false);
        // Inside, down to where it is dark.
        std::vector<Ring> inner{ring(0,-.003f),ring(.05f,-.003f),ring(.16f,-.004f),ring(.161f,-.047f)};
        s.tube(0,Grip,inner,22,1,false);
        for (float at:{.006f,.075f,.43f}) s.tube(0,Grip,{ring(at+.011f,.0004f),ring(at+.009f,.0026f),ring(at-.004f,.0026f),ring(at-.006f,.0004f)},22,1,false);
        // Two straps up to the belt.
        for (float z:{-.026f,.026f}) {
            const Vec3 low{-.052f,-.07f,z},high{-.062f,.088f,z*.8f};
            const auto way=normalize(high-low),side=Vec3{0,0,1},flat=cross(way,side);
            s.tube(0,Grip,{{low,side,flat,.0095f,.0016f,.0016f,0},{high,side,flat,.0095f,.0016f,.0016f,1}},8);
        }
        s.finish();
        quiver_=r.create_mesh(s.m,"Quiver");
    }

    static float hash(int x,int y,int seed) {
        auto h=std::uint32_t(x)*374761393u+std::uint32_t(y)*668265263u+std::uint32_t(seed)*2147483647u;
        h=(h^(h>>13))*1274126177u;
        return float((h^(h>>16))&0xffffff)/float(0xffffff);
    }
    static float noise(float x,float y,int seed) {
        const float fx=std::floor(x),fy=std::floor(y);
        float u=x-fx,v=y-fy;
        u=u*u*(3-2*u); v=v*v*(3-2*v);
        const int i=int(fx),j=int(fy);
        const float a=hash(i,j,seed),b=hash(i+1,j,seed),c=hash(i,j+1,seed),d=hash(i+1,j+1,seed);
        return (a+(b-a)*u)*(1-v)+(c+(d-c)*u)*v;
    }
    // Yew, or any straight-grained wood: u round the stave, v along it, `sap` 1 for pale wood and 0 for heartwood.
    static Vec3 grain(float u,float v,float sap) {
        const float drift=noise(u*4,v*5,1)*.9f;
        const float fibre=noise(u*95,v*17,2)*.55f+noise(u*210,v*31,3)*.45f;
        const float ringed=std::pow(.5f+.5f*std::sin((u*21+drift*1.6f)*2*kPi),5.f);
        float k=.86f+.26f*fibre-.17f*ringed*(.5f+.5f*noise(u*21,v*4,4));
        k*=.93f+.14f*noise(u*3,v*9,5);
        // A few pin knots.
        for (int i=0;i<9;++i) {
            const float a=hash(i,7,6),b=hash(i,8,6),size=.011f+.011f*hash(i,9,6);
            const float d=std::hypot(std::abs(u-a),(std::fmod(v,1.f)-b)*2.6f)/size;
            if (d<1.6f) k*=1-.5f*std::max(0.f,1-d*d*.4f);
        }
        return (Vec3{.60f,.365f,.185f}*(1-sap)+Vec3{.80f,.675f,.475f}*sap)*k;
    }
    template<class F> static std::shared_ptr<GpuTexture> picture(Renderer& r,const char* name,std::uint32_t w,std::uint32_t h,F&& colour) {
        DdsImage map;
        map.width=w; map.height=h;
        map.format=DxgiFormat::R8G8B8A8_UNORM_SRGB;
        std::size_t total=0;
        for (std::uint32_t a=w,b=h;;a=std::max(1u,a/2),b=std::max(1u,b/2)) {
            map.mips.push_back({a,b,total,std::size_t(4)*a*b,std::size_t(4)*a});
            total+=std::size_t(4)*a*b;
            if (a==1 && b==1) break;
        }
        map.data.resize(total);
        auto byte=[](float f){return std::uint8_t(std::lround(std::clamp(f,0.f,1.f)*255));};
        auto* out=reinterpret_cast<std::uint8_t*>(map.data.data());
        for (std::uint32_t j=0;j<h;++j) for (std::uint32_t i=0;i<w;++i) {
            const Vec3 c=colour((i+.5f)/w,(j+.5f)/h);
            auto* q=out+std::size_t(4)*(j*w+i);
            q[0]=byte(c.x); q[1]=byte(c.y); q[2]=byte(c.z); q[3]=255;
        }
        for (std::size_t k=1;k<map.mips.size();++k) {
            const auto &from=map.mips[k-1],&to=map.mips[k];
            for (std::uint32_t j=0;j<to.height;++j) for (std::uint32_t i=0;i<to.width;++i) for (int c=0;c<4;++c) {
                int sum=0;
                for (std::uint32_t b:{0u,1u}) for (std::uint32_t a:{0u,1u})
                    sum+=out[from.offset+std::size_t(4)*(std::min(from.height-1,j*2+b)*from.width+std::min(from.width-1,i*2+a))+std::size_t(c)];
                out[to.offset+std::size_t(4)*(j*to.width+i)+std::size_t(c)]=std::uint8_t(sum/4);
            }
        }
        return r.create_texture(map,name,0);
    }
};
} // namespace bm
