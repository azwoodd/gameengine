#include "app/Vista.hpp"
#include "core/Core.hpp"

#include <algorithm>
#include <bit>
#include <cmath>

namespace bm {
namespace fs=std::filesystem;
constexpr double kEarth=6371000;

Vista::Vista(Renderer* renderer,const fs::path& world,double lat,double lon):renderer_(renderer),lat_(lat),lon_(lon) {
    const auto root=fs::canonical(world);
    pages_dir_=root/"terrain"/"vista-v1";
    request_=root/"cache"/"survey-v1"/"vista.txt";
    fs::create_directories(pages_dir_);
    require(fs::canonical(pages_dir_)==pages_dir_,"invalid vista path");
}

double Vista::gap(const DVec3& p,double x0,double z0,double x1,double z1) {
    return std::hypot(std::max({0.,x0-p.x,p.x-x1}),std::max({0.,z0-p.z,p.z-z1}));
}

void Vista::update(const DVec3& focus) {
    const auto now=std::chrono::steady_clock::now();
    if (now<next_) return;
    next_=now+std::chrono::milliseconds(120);
    std::vector<std::pair<double,Key>> missing;
    bool far=true;
    for (int level=2;level>=0;--level) {  // the skyline first
        const auto& ring=rings[level];
        const double size=ring.step*kPosts;
        const int reach=int(std::ceil(ring.outer/size)),ci=int(std::floor(focus.x/size)),cj=int(std::floor(focus.z/size));
        for (int i=ci-reach;i<=ci+reach;++i) for (int j=cj-reach;j<=cj+reach;++j) {
            const double d=gap(focus,i*size,j*size,(i+1)*size,(j+1)*size);
            if (d>ring.outer) continue;
            const double corner=std::hypot(std::max(std::abs(i*size-focus.x),std::abs((i+1)*size-focus.x)),
                                           std::max(std::abs(j*size-focus.z),std::abs((j+1)*size-focus.z)));
            const Key key{level,i,j};
            if (corner<ring.inner || pages_.contains(key) || bad_.contains(key)) continue;
            missing.push_back({(2-level)*1e6+d,key});
            if (level==2 && d<4000) far=false;
        }
    }
    ready_=far && !pages_.empty();
    std::erase_if(pages_,[&](const auto& p) {
        const auto [level,i,j]=p.first;
        const double size=rings[level].step*kPosts;
        return gap(focus,i*size,j*size,(i+1)*size,(j+1)*size)>rings[level].outer+size*.5;
    });
    std::sort(missing.begin(),missing.end());
    std::string text;
    bool loaded=false;
    for (const auto& [_,key]:missing) {
        if (!loaded && load(key)) { loaded=true; continue; }  // one a turn: a page takes about two milliseconds
        if (bad_.contains(key)) continue;
        const auto [level,i,j]=key;
        if (!fs::exists(pages_dir_/format("%d_%d_%d.bin",level,i,j))) text+=format("%d %d %d\n",level,i,j);
    }
    if (text==asked_) return;
    try {
        write_file_atomic(request_,ByteSpan(reinterpret_cast<const uint8_t*>(text.data()),text.size()));
        asked_=text;
    } catch (const std::exception& e) { BM_WARN("vista: %s",e.what()); }
}

bool Vista::load(const Key& key) {
    const auto [level,pi,pj]=key;
    const auto file=pages_dir_/format("%d_%d_%d.bin",level,pi,pj);
    constexpr size_t head=32+12+16,posts=size_t(kRow)*kRow,bytes=head+posts*8;
    std::error_code ec;
    if (!fs::exists(file,ec)) return false;
    Bytes data;
    try {
        data=read_file(file,bytes);
        const auto sum=data.size()==bytes?sha256(ByteSpan(data).subspan(32)):Digest{};
        require(data.size()==bytes && std::equal(sum.begin(),sum.end(),data.begin()) && int(le32(data,32))==level &&
                int(le32(data,36))==pi && int(le32(data,40))==pj && std::bit_cast<double>(le64(data,44))==lat_ &&
                std::bit_cast<double>(le64(data,52))==lon_,"vista page does not match");
    } catch (const std::exception& e) {
        BM_WARN("vista: %d %d %d: %s",level,pi,pj,e.what());
        bad_.insert(key);
        return false;
    }
    const double step=rings[level].step,x0=pi*step*kPosts,z0=pj*step*kPosts;
    // Posts lie on the landing's level plane. The ground falls away from that with the curve of the earth.
    auto high=[&](int i,int j) {
        const double x=x0+i*step,z=z0+j*step;
        return int32_t(le32(data,head+4*size_t((j+1)*kRow+i+1)))*.001-(x*x+z*z)/(2*kEarth);
    };
    auto cover=[&](int i,int j) { return data.data()+head+posts*4+4*size_t((j+1)*kRow+i+1); };
    Page page;
    for (int bj=0;bj<kParts;++bj) for (int bi=0;bi<kParts;++bi) {
        Part part;
        part.x0=x0+bi*kQuads*step; part.z0=z0+bj*kQuads*step;
        part.x1=part.x0+kQuads*step; part.z1=part.z0+kQuads*step;
        part.at={(part.x0+part.x1)*.5,high(bi*kQuads+kQuads/2,bj*kQuads+kQuads/2),(part.z0+part.z1)*.5};
        MeshData m;
        constexpr int n=kQuads+1;
        for (int b=0;b<n;++b) for (int a=0;a<n;++a) {
            const int i=bi*kQuads+a,j=bj*kQuads+b;
            const auto up=normalize(Vec3{float(high(i-1,j)-high(i+1,j)),float(2*step),float(high(i,j-1)-high(i,j+1))});
            const auto* c=cover(i,j);
            MeshVertex v{};
            v.px=float(x0+i*step-part.at.x); v.py=float(high(i,j)-part.at.y); v.pz=float(z0+j*step-part.at.z);
            v.nx=up.x; v.ny=up.y; v.nz=up.z;
            const auto along=normalize(Vec3{up.y,-up.x,0});
            v.tx=along.x; v.ty=along.y; v.tz=along.z;
            v.u=c[0]/255.f; v.v=c[1]/255.f; v.tw=1+c[2]/255.f;  // as the surveyed tiles carry their cover
            m.vertices.push_back(v);
            m.bounds.add({v.px,v.py,v.pz});
            if (a && b) {
                const auto k=uint32_t(b*n+a),w=uint32_t(n);
                m.indices.insert(m.indices.end(),{k-w-1,k-1,k,k-w-1,k,k-w});
            }
        }
        m.material_slots={0};
        m.lods.push_back({0,{{0,uint32_t(m.indices.size())}}});
        m.radius=length(m.bounds.extent())+length(m.bounds.center());
        if (renderer_) part.mesh=renderer_->create_mesh(m,"Far land");
        page.parts.push_back(std::move(part));
    }
    pages_[key]=std::move(page);
    return true;
}

void Vista::draw(Renderer& r,const Camera& cam,const std::vector<const GpuMaterial*>& material) const {
    for (const auto& [key,page]:pages_) {
        const auto& ring=rings[std::get<0>(key)];
        for (const auto& p:page.parts) {
            if (!p.mesh || gap(cam.position,p.x0,p.z0,p.x1,p.z1)>ring.outer+120) continue;
            const double corner=std::hypot(std::max(std::abs(p.x0-cam.position.x),std::abs(p.x1-cam.position.x)),
                                           std::max(std::abs(p.z0-cam.position.z),std::abs(p.z1-cam.position.z)));
            if (corner<ring.inner) continue;
            DrawInstance di;
            di.mesh=p.mesh.get();
            di.materials=&material;
            const DVec3 rel=p.at-cam.position;
            const float rows[12]={1,0,0,float(rel.x),0,1,0,float(rel.y),0,0,1,float(rel.z)};
            std::copy(rows,rows+12,di.rows);
            di.center=Vec3(rel)+p.mesh->bounds.center();
            di.radius=length(p.mesh->bounds.extent())+float(ring.inner*.12);
            di.visible=cam.frustum.sphere_visible(di.center,di.radius);
            di.cast_shadow=false;
            di.extra[0]=float(ring.inner);
            di.extra[1]=float(ring.outer);
            di.extra[2]=9;   // surveyed cover in the vertices, and far land
            di.extra[3]=-1;
            if (di.visible) r.submit(di);
        }
    }
}
}  // namespace bm
