#pragma once
#include "assets/Payloads.hpp"
#include <array>
#include <algorithm>
#include <cmath>

namespace bm::cabin {
// Metres from the finished floor, door facing local +Z. The renderer supplies
// the same bark, board and end-grain materials used by loose timber.
enum Surface { Bark, Boards, Ends, Heartwood, Pale, Count };
struct Builder {
    MeshData mesh;
    std::array<std::vector<unsigned>,Count> groups;
    static constexpr Vec3 X{1,0,0},Y{0,1,0},Z{0,0,1};
    unsigned seed=810;
    float strip() { seed=seed*1664525u+1013904223u; return float(seed>>8)/16777216.f; }

    unsigned add(Vec3 p,Vec3 n,Vec3 t,float u,float v) {
        mesh.bounds.add(p);
        mesh.radius=std::max(mesh.radius,length(p));
        mesh.vertices.push_back({p.x,p.y,p.z,n.x,n.y,n.z,t.x,t.y,t.z,1,u,v});
        return unsigned(mesh.vertices.size()-1);
    }
    void triangle(Surface mat,unsigned i,unsigned j,unsigned k) {
        auto pos=[&](unsigned a) { const auto& v=mesh.vertices[a]; return Vec3{v.px,v.py,v.pz}; };
        const auto n=cross(pos(j)-pos(i),pos(k)-pos(i));
        if (dot(n,n)<1e-15f) return;
        const auto& a=mesh.vertices[i];
        if (dot(n,Vec3{a.nx,a.ny,a.nz})<0) std::swap(j,k);
        groups[mat].insert(groups[mat].end(),{i,j,k});
    }
    // An extruded trapezoid also handles mitred braces, gable cuts and tapered shakes.
    void prism(Vec3 a,Vec3 b,Vec3 c,Vec3 d,Vec3 offset,Vec3 grain,Surface mat) {
        const Vec3 mid=(a+b+c+d)*.25f+offset*.5f;
        const float u=strip(),v=strip();
        auto face=[&](Vec3 p,Vec3 q,Vec3 r,Vec3 s) {
            Vec3 normal=cross(q-p,r-p)+cross(r-p,s-p);
            if (dot(normal,normal)<1e-15f) return;
            normal=normalize(normal);
            if (dot(normal,p-mid)<0) normal=-normal;
            const bool end=std::abs(dot(normal,grain))>.96f;
            const Vec3 t=end?normalize(q-p):normalize(grain-normal*dot(grain,normal));
            const Vec3 bit=cross(normal,t);
            const auto k=unsigned(mesh.vertices.size());
            for (auto pt:{p,q,r,s}) add(pt,normal,t,u+dot(pt,t)*(end?2.3f:.595f),v+dot(pt,bit)*(end?2.3f:1.47f));
            const Surface finish=end?Ends:mat;
            triangle(finish,k,k+1,k+2);
            triangle(finish,k,k+2,k+3);
        };
        face(a,b,c,d);
        face(a+offset,b+offset,c+offset,d+offset);
        auto edge=[&](Vec3 p,Vec3 q){face(p,q,q+offset,p+offset);};
        edge(a,b); edge(b,c); edge(c,d); edge(d,a);
    }
    void board(Vec3 centre,Vec3 half,Surface mat=Boards) {
        const auto a=centre-half,x=X*(2*half.x),y=Y*(2*half.y),z=Z*(2*half.z);
        const Vec3 grain=half.x>=std::max(half.y,half.z)?X:half.y>=half.z?Y:Z;
        prism(a,a+x,a+x+y,a+y,z,grain,mat);
    }
    // Full log until the joint, then only the lower half through an X corner,
    // upper through Z. Cut shoulders close the other half. Adjacent rows have
    // flat bearing faces, never two full cylinders through the same corner.
    void course(Vec3 centre,Vec3 axis,float low,float high,int lap) {
        constexpr float R=.132f, pitch=.25f, seat=.133f;
        const Vec3 across=cross(axis,Y);
        const float u=strip(),v=strip();
        const float cut=strip()*6.283185f;
        const float angle=std::asin(pitch*.5f/R);
        constexpr int steps=10;
        auto rim=[&](int j) {
            const float t=angle*((j%steps)/5.f-1);
            return across*(j<steps?std::cos(t):-std::cos(t))+Y*(j<steps?std::sin(t):-std::sin(t));
        };
        // Include both ends of each arc, leaving the sawn top and bottom flat.
        auto dir=[&](int j) {
            if (j==10) return across*std::cos(angle)+Y*std::sin(angle);
            if (j==21) return -across*std::cos(angle)-Y*std::sin(angle);
            return rim(j>10?j-1:j);
        };
        auto cap=[&](float pos,int half,float sign) {
            const auto p=centre+axis*pos,n=axis*sign;
            auto k=add(p,n,across,.5f,.5f);
            for (int j=0;j<22;++j) {
                Vec3 a=dir(j),b=dir((j+1)%22);
                if (half && (a.y+b.y)*half<0) continue;
                auto vert=[&](Vec3 off) {const float x=dot(off,across);
                    return add(p+off*R,n,across,.5f+.41f*(x*std::cos(cut)-off.y*std::sin(cut)),
                               .5f+.41f*(x*std::sin(cut)+off.y*std::cos(cut)));};
                const auto i=vert(a),h=vert(b);
                triangle(Ends,k,i,h);
            }
        };
        auto span=[&](float from,float to,int half) {
            for (int j=0;j<22;++j) {
                const auto a=dir(j),b=dir((j+1)%22);
                if (half && (a.y+b.y)*half<0) continue;
                auto k=unsigned(mesh.vertices.size());
                for (float d:{from,to}) {
                    add(centre+axis*d+a*R,a,axis,u+j/22.f,v-d*.68f);
                    add(centre+axis*d+b*R,b,axis,u+(j+1)/22.f,v-d*.68f);
                }
                triangle(Bark,k,k+1,k+2);
                triangle(Bark,k+1,k+2,k+3);
            }
            if (half) {
                auto k=unsigned(mesh.vertices.size());
                for (float d:{from,to}) for (float side:{-1.f,1.f})
                    add(centre+axis*d+across*(side*R),Y*float(-half),axis,u+d*.595f,v+side*.2f);
                triangle(Heartwood,k,k+1,k+2); triangle(Heartwood,k+1,k+2,k+3);
            }
        };
        float cursor=low;
        for (float corner:{-1.5f,1.5f}) if (low<corner && high>corner) {
            span(cursor,corner-seat,0);
            cap(corner-seat,-lap,1);
            span(corner-seat,corner+seat,lap);
            cap(corner+seat,-lap,-1);
            cursor=corner+seat;
        }
        span(cursor,high,0);
        cap(low,0,-1); cap(high,0,1);
    }
    MeshData finish() {
        MeshLod lod;
        for (unsigned i=0;i<Count;++i) if (!groups[i].empty()) {
            mesh.material_slots.push_back(i);
            lod.submeshes.push_back({unsigned(mesh.indices.size()),unsigned(groups[i].size())});
            mesh.indices.insert(mesh.indices.end(),groups[i].begin(),groups[i].end());
        }
        mesh.lods.push_back(std::move(lod));
        return std::move(mesh);
    }

    void windows(float side) {
        // The side courses stop at the outside edges of the casing.
        for (float y:{1.04f,1.71f}) board({side*1.5f,y,0},{.164f,.04f,.53f},Pale);
        for (float sign:{-1.f,1.f}) {
            board({side*1.5f,1.375f,sign*.49f},{.151f,.295f,.04f});
            for (int i=0;i<4;++i)
                board({side*1.656f,1.375f,sign*(.61f+i*.108f)},{.022f,.356f,.0528f},i==1?Pale:Boards);
            for (float y:{1.14f,1.61f}) {
                board({side*1.699f,y,sign*.77f},{.021f,.033f,.213f},Heartwood);
                for (float z:{.611f,.925f}) board({side*1.726f,y,sign*z},{.006f,.012f,.012f},Ends);
            }
        }
        board({side*1.5f,1.375f,0},{.029f,.295f,.021f});
        for (float z:{-.2355f,.2355f}) board({side*1.5f,1.375f,z},{.025f,.018f,.2145f});
    }
    void workDeck() {
        // The winch sits outboard of the deck. Leave a clear landing at the ladder.
        for (int i=0;i<8;++i)
            board({0,2.092f,-1.8675f-i*.175f},{1.32f,.028f,.0868f},i%4?Boards:Pale);
        for (float s:{-1.f,1.f}) {
            board({s*1.18f,1.997f,-2.48f},{.076f,.067f,.70f},Heartwood);
            for (float z:{-2.f,-3.03f}) board({s*1.18f,.765f,z},{.079f,1.165f,.079f},Boards);
            for (float z:{-2.07f,-3.07f}) board({s*1.18f,2.574f,z},{.059f,.454f,.059f},Boards);
            for (float y:{2.42f,2.92f}) board({s*1.18f,y,-2.57f},{.048f,.045f,.441f},Pale);
        }
        for (float x:{-.18f,.93f}) {
            board({x,1.997f,-3.31f},{.053f,.067f,.245f},Heartwood);
            board({x,2.60f,-3.079f},{.048f,.48f,.05f},Pale);
        }
        board({-.65f,2.92f,-3.07f},{.417f,.045f,.04f},Boards);
        board({0,1.86f,-3.03f},{1.101f,.07f,.077f},Heartwood);
    }
    void porch() {
        workDeck();
        board({0,-.17f,2.904f},{1.602f,.08f,.09f},Heartwood);
        board({0,-.135f,3.19f},{.83f,.045f,.18f});
        board({0,2.17f,2.904f},{1.60f,.08f,.09f});
        for (float s:{-1.f,1.f}) {
            board({s*1.48f,1.045f,2.904f},{.09f,1.045f,.09f});
            board({s*.68f,-.30f,3.19f},{.075f,.12f,.135f},Heartwood);
            // Diagonal knee brace, end faces sawn flush to post and lintel.
            prism({s*1.39f,1.52f,2.84f},{s*1.39f,1.704f,2.84f},
                  {s*1.004f,2.09f,2.84f},{s*.82f,2.09f,2.84f},Z*.128f,normalize(Y-X*s),Pale);
            for (float y:{.13f,.85f})
                board({s*1.48f,y,2.301f},{.064f,.039f,.513f});
            for (int i=0;i<5;++i)
                board({s*1.48f,.49f,1.885f+.204f*i},{.032f,.321f,.032f},Pale);
        }
    }
    static constexpr float ceiling(float x) { return 3.245f-.59f*x; }
    void roof(bool veranda) {
        const float rear=-1.94f,front=veranda?3.23f:1.94f;
        // Matched trapezoids close the gable right up to the pitched deck.
        for (float z:{-1.54f,1.46f}) for (int i=0;i<7;++i) {
            const float a=2.25f+i*.142f,b=i==6?3.245f:a+.142f;
            const float lo=(3.245f-a)/.59f,hi=(3.245f-b)/.59f;
            prism({-lo,a,z},{lo,a,z},{hi,b,z},{-hi,b,z},Z*.08f,X,i%3?Boards:Heartwood);
        }
        for (float side:{-1.f,1.f}) {
            auto slope=[&](float x,float h,float z){return Vec3{side*x,ceiling(x)+h,z};};
            auto sheet=[&](float a,float b,float z,float w,float bottom,float thin,float thick,Surface mat) {
                prism(slope(a,bottom,z),slope(b,bottom,z),slope(b,thick,z),slope(a,thin,z),
                      Z*w,normalize(X*side-Y*.59f),mat);
            };
            // Rafters on the open ends and porch truss. Limit their depth at the tie.
            for (float z:{rear+.06f,front-.15f}) sheet(0,1.88f,z,.086f,-.113f,0,0,Boards);
            if (veranda) sheet(0,1.61f,2.85f,.108f,-.044f,0,0,Pale);
            sheet(0,1.87f,rear,front-rear,0,.048f,.048f,Heartwood);
            // Taper each exposed shingle rather than crossing a tilted slab
            // through its neighbour. Offset joints by half a width each row.
            for (int j=0;j<12;++j) {
                const float a=.077f+j*.15f;
                for (float z=rear-(j%2)*.102f;z<front;z+=.204f) {
                    const float start=std::max(rear,z),stop=std::min(front,z+.204f);
                    if (stop-start<.014f) continue;
                    sheet(a,a+.1495f,start+.0015f,stop-start-.003f,.048f,.055f,.079f+.009f*strip(),
                          strip()<.26f?Boards:Heartwood);
                }
            }
            sheet(0,.077f,rear-.027f,front-rear+.054f,.048f,.111f,.111f,Boards);
        }
    }
    MeshData door() {
        for (int j=0;j<7;++j)
            board({.08f+.14f*j,1,0},{.0695f,.986f,.036f},j==1||j==4?Heartwood:Boards);
        for (float y:{.27f,1.73f}) {
            board({.5f,y,.058f},{.47f,.063f,.022f},Heartwood);
            for (float x:{.082f,.918f}) board({x,y,.085f},{.014f,.014f,.005f},Ends);
        }
        prism({.056f,.333f,.036f},{.189f,.333f,.036f},{.944f,1.667f,.036f},
              {.811f,1.667f,.036f},Z*.044f,normalize(Y+X*.566f),Heartwood);
        for (float side:{-1.f,1.f}) {
            for (float y:{.89f,1.11f}) board({.862f,y,side*.065f},{.023f,.027f,.029f},Heartwood);
            board({.862f,1,side*.114f},{.022f,.14f,.02f},Boards);
        }
        return finish();
    }
    MeshData build(int stage,bool veranda) {
        veranda=veranda && stage==3;
        for (float s:{-1.f,1.f}) {
            for (float z:{-1.47f,0.f,1.47f}) board({s*1.46f,-.359f,z},{.129f,.109f,.129f},Heartwood);
            board({s*1.46f,-.17f,0},{.104f,.08f,1.602f},Heartwood);
            if (veranda) board({s*1.48f,-.355f,2.904f},{.123f,.105f,.126f},Heartwood);
            if (stage==1) for (float z:{-1.5f,1.5f}) board({s*1.5f,1.125f,z},{.106f,1.125f,.106f});
        }
        for (int i=0;i<(veranda?23:15);++i) {
            const float z=i<15?(i-7)*.214f:1.605f+(i-14.5f)*.177f;
            board({0,-.045f,z},{1.616f,.045f,i<15?.1066f:.0881f},i%5==1?Pale:Boards);
        }
        if (stage<2) return finish();
        for (int i=0;i<9;++i) {
            const float y=.125f+.25f*i;
            const float end=i==8?1.681f:1.749f+.033f*strip(); // trim the top ends to clear the eaves
            course({0,y,-1.5f},X,-end,end,-1);
            if (i==8) course({0,y,1.5f},X,-end,end,-1);
            else {
                course({0,y,1.5f},X,-end,-.60f,-1);
                course({0,y,1.5f},X,.60f,end,-1);
            }
            for (float s:{-1.f,1.f}) {
                const auto axis=X*(1.5f*s)+Y*y;
                const float tip=1.741f+.034f*strip();
                if (i<4 || i>=7) course(axis,Z,-tip,tip,1);
                else {
                    course(axis,Z,-tip,-.53f,1);
                    course(axis,Z,.53f,tip,1);
                }
            }
        }
        for (float s:{-1.f,1.f}) {
            windows(s);
            board({s*.552f,1,1.5f},{.048f,1,.145f});
        }
        if (stage==3) {
            if (veranda) porch();
            roof(veranda);
        }
        return finish();
    }
};
} // namespace bm::cabin
