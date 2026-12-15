#pragma once
#include "core/Core.hpp"
#include "forge/geo/Frames.hpp"
#include "forge/terrain/TileMesh.hpp"
#include <map>
#include <memory>
#include <cmath>
#include <algorithm>
#include <bit>
#include "forge/geo/Geodesy.hpp"

namespace bm {
// Pages are addressed in the original landing frame. One page contains eight-metre
// elevation posts and four-metre habitat, including its shared east/south edges.
class SurveyGrid final : public forge::HeightSource {
    using Key=std::pair<int,int>;
    using Time=std::chrono::steady_clock;
    static constexpr int start=56, fieldStart=start+129*129*4;
    struct Page {
        Bytes data;
        bool legacy=false;
        double height(double u,double v) const {
            u/=8; v/=8;
            int i=std::clamp(int(u),0,127),j=std::clamp(int(v),0,127);
            double a=u-i,b=v-j;
            auto h=[&](int k){return double(int32_t(le32(data,start+4*(i+j*129+k))));};
            return (1-b)*((1-a)*h(0)+a*h(1))+b*((1-a)*h(129)+a*h(130));
        }
    };
    struct Entry { std::shared_ptr<Page> page; Time::time_point used; };
    inline static std::atomic<uint64_t> serial{0};
    const uint64_t id=++serial;
    mutable std::map<Key,Entry> cache;
    mutable std::mutex lock;
    std::unique_ptr<forge::HeightSource> original;
    forge::LocalFrame frame;
    fs::path folder,pages;
    double lat,lon;
    bool baked;
    Time::time_point next{};
    std::string requested;
    forge::DVec3 last{},velocity{},planned{};
    bool tracking=false;
    static int cell(double x) { return int(std::floor(x/1024)); }
    std::shared_ptr<Page> get(int x,int z) const {
        // The same worker visits thousands of adjacent posts per mesh.
        struct Recent { uint64_t owner=0; Key key{}; std::shared_ptr<Page> page; };
        thread_local Recent hot;
        if (hot.owner==id && hot.key==Key{x,z} && hot.page) return hot.page;
        std::lock_guard guard(lock);
        auto now=Time::now();
        auto& e=cache[{x,z}];
        if (e.page) {e.used=now;hot={id,{x,z},e.page};return e.page;}
        if (now-e.used<std::chrono::milliseconds(300)) return {};
        e.used=now;
        if (cache.size()>24) {
            auto oldest=cache.end();
            for(auto it=cache.begin();it!=cache.end();++it)
                if (&it->second!=&e && (oldest==cache.end() || it->second.used<oldest->second.used)) oldest=it;
            if (oldest!=cache.end()) cache.erase(oldest);
        }
        try {
            auto file=pages/format("%d_%d.bin",x,z);
            const bool legacy=!fs::exists(file);
            if (legacy) file=folder/file.filename(); // earlier cache-only editions
            if (!fs::exists(file) || fs::canonical(file)!=file) return {};
            constexpr size_t bytes=fieldStart+257*257*4;
            auto data=read_file(file,bytes);
            if (data.size()!=bytes || int32_t(le32(data,32))!=x || int32_t(le32(data,36))!=z ||
                std::bit_cast<double>(le64(data,40))!=lat || std::bit_cast<double>(le64(data,48))!=lon) return {};
            auto sum=sha256(ByteSpan(data).subspan(32));
            if (!std::equal(sum.begin(),sum.end(),data.begin())) return {};
            for(int i=start;i<fieldStart;i+=4) {
                int h=int32_t(le32(data,i));
                if(h< -620000 || h>9120000) return {};
            }
            e.page=std::make_shared<Page>(Page{std::move(data),legacy});
            ++revision;
            BM_INFO("survey: ready %d %d",x,z);
        } catch(const std::exception& ex) { BM_WARN("survey: %s",ex.what()); }
        return e.page;
    }
public:
    SurveyGrid(std::unique_ptr<forge::HeightSource> base,forge::LocalFrame f,const fs::path& dir,
               double a,double b,bool pilot):original(std::move(base)),frame(f),lat(a),lon(b),baked(pilot) {
        folder=fs::canonical(dir)/"cache"/"survey-v1";
        pages=fs::canonical(dir)/"terrain"/"survey-v1";
        for(const auto& path:{folder,pages}) {
            fs::create_directories(path.parent_path());
            require(fs::canonical(path.parent_path())==path.parent_path(),"invalid survey parent");
            fs::create_directories(path);
            require(fs::canonical(path)==path,"invalid survey path");
        }
    }
    mutable std::atomic<unsigned> revision{0};
    forge::DVec3 lead() const {
        const double speed=std::hypot(velocity.x,velocity.z);
        return velocity*std::min(8.,112./std::max(.1,speed));
    }
    double core() const { return baked?896.:2048.; }
    bool ready(double x,double z,double radius) const {
        if (std::max(std::abs(x),std::abs(z))+radius<core()) return true;
        for(int i=cell(x-radius);i<=cell(x+radius);++i)
            for(int j=cell(z-radius);j<=cell(z+radius);++j) {
                if (!baked && i>=-2 && i<2 && j>=-2 && j<2) continue;
                if (!get(i,j)) return false;
            }
        return true;
    }
    bool ready(const forge::Tile& t) const {
        auto p=frame.to_local(forge::lattice_ecef(forge::tile_corner(t,0,0,forge::kChunkLevel),0));
        double x0=p.x,x1=p.x,z0=p.z,z1=p.z;
        for(int i=1;i<4;++i) {
            p=frame.to_local(forge::lattice_ecef(forge::tile_corner(t,i%2,i/2,forge::kChunkLevel),0));
            x0=std::min(x0,p.x);x1=std::max(x1,p.x);z0=std::min(z0,p.z);z1=std::max(z1,p.z);
        }
        return ready((x0+x1)/2,(z0+z1)/2,24+std::max(x1-x0,z1-z0)/2);
    }
    void predict(forge::DVec3 p,double dt) {
        if (tracking && dt>0) {
            auto v=(p-last)*(1/dt);
            if (std::hypot(v.x,v.z)<40) velocity=velocity*.88+v*.12;
            else velocity={};
        }
        tracking=true;last=p;
        if(Time::now()<next && std::hypot(p.x-planned.x,p.z-planned.z)<110) return;
        planned=p;
        next=Time::now()+std::chrono::milliseconds(350);
        auto ahead=p+velocity*32;
        std::vector<std::pair<double,Key>> list;
        for(int x=cell(p.x)-2;x<=cell(p.x)+2;++x) for(int z=cell(p.z)-2;z<=cell(p.z)+2;++z) {
            if (!baked && x>=-2 && x<2 && z>=-2 && z<2) continue;
            auto dist=[&](auto q){
                return std::hypot(std::max(0.,std::abs(q.x-x*1024-512)-512),
                                  std::max(0.,std::abs(q.z-z*1024-512)-512));
            };
            if (std::min(dist(p),dist(ahead))>1000) continue;
            auto page=get(x,z);
            if (page) {
                // The worker copies validated cache-only pages after filling real gaps.
                if (!page->legacy) continue;
                std::error_code ec;
                if (fs::exists(pages/format("%d_%d.bin",x,z),ec)) continue;
            }
            list.push_back({dist(p)+.6*dist(ahead)+(page?5000.:0.),{x,z}});
        }
        std::sort(list.begin(),list.end());
        std::string text;
        for(auto [_,k]:list) text+=format("%d %d\n",k.first,k.second);
        if(text==requested) return;
        try {
            write_file_atomic(folder/"want.txt",ByteSpan(reinterpret_cast<const uint8_t*>(text.data()),text.size()));
            requested=text;
        } catch(const std::exception& ex) { BM_WARN("survey: %s",ex.what()); }
    }
    const uint8_t* habitat(double x,double z) const {
        int i=cell(x),j=cell(z);
        thread_local std::shared_ptr<Page> hold;
        hold=get(i,j);
        if(!hold) return nullptr;
        return &hold->data[fieldStart+4*(int(std::round((x-i*1024)/4))+257*int(std::round((z-j*1024)/4)))];
    }
    double elevation(double x,double z) const {
        int i=cell(x),j=cell(z);
        if(auto page=get(i,j)) return page->height(x-i*1024,z-j*1024)*.001;
        return 0;
    }
    int32_t height_mm(const forge::CubeInt& p) const override {
        auto q=frame.to_local(forge::lattice_ecef(p,0));
        double d=std::max(std::abs(q.x),std::abs(q.z));
        if (d<=core()) return original->height_mm(p);
        int i=cell(q.x),j=cell(q.z);
        if(auto page=get(i,j)) {
            double h=page->height(q.x-i*1024,q.z-j*1024);
            if (baked && d<1024) {
                double t=(d-896)/128;
                h=std::lerp(double(original->height_mm(p)),h,t*t*(3-2*t));
            }
            return int32_t(std::lround(h));
        }
        // Off-screen queries (atlas preview). Missing pages never enter the tile queue.
        return original->height_mm(p);
    }
};
} // namespace bm
