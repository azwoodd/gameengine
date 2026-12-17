#pragma once
#include "forge/gameplay/CoastalWater.hpp"
#include <array>
#include <cmath>

namespace bm {
// Bounded equilibrium boundary for the 4096 m landing. Mainland hollows
// connect only over a sill. The 8 m posts approximate shore connectivity,
// not sub-grid player structures or travelling flood fronts.
class CoastalShelf {
public:
    static constexpr int Side=513;
    static constexpr double curvature=12742000.;
    struct Column {
        float mean=0,bed=0,sill=0,distance=0;
        bool marine=false;
    };
    template<class Bed>
    void build(double latitude,double longitude,const std::vector<int16_t>& distance,
               const std::vector<int32_t>& heights,Bed naturalBed) {
        if (distance.size()!=Side*Side || heights.size()!=distance.size()) return;
        forcing_=forge::play::CoastalForcing::region(latitude,longitude);
        std::vector<int> seeds;
        std::vector<float> levels;
        for (int k=0;k<Side*Side;++k) if (distance[k]>=480) {
            levels.push_back(heights[k]*.001f);
            if (k%Side==0 || k%Side==Side-1 || k<Side || k>=Side*(Side-1)) seeds.push_back(k);
        }
        if (seeds.empty()) return;
        auto mid=levels.begin()+levels.size()/2;
        std::nth_element(levels.begin(),mid,levels.end());
        // The sea DSM carries the ellipsoid datum. No chart datum offset.
        level_=*mid+.14;
        std::vector<float> bed(Side*Side);
        for (int k=0;k<Side*Side;++k) {
            const double x=(k%Side-256)*8.,z=(k/Side-256)*8.;
            double h=heights[k]*.001;
            if (distance[k]>-120) h=std::min(h,naturalBed(x,z)+(x*x+z*z)/curvature);
            bed[k]=float(h-level_);
            if (distance[k]<-960) bed[k]=100.f;
        }
        spill_=forge::play::coast_access(Side,Side,bed,seeds,[](int,int){return -10000.f;});
        bed_=std::move(bed);
    }
    bool available() const { return !spill_.empty(); }
    double tide(int64_t tick) const { return forcing_.tide(tick); }
    double mean(double x,double z) const { return level_-(x*x+z*z)/curvature; }
    static float phase(int64_t tick) {
        // All components wrap at 100 seconds. Keep the phase small on GPU.
        return float(tick%6000)*(6.28318530718f/6000.f);
    }
    static float swell(float d,float phase,float x,float z,float column) {
        // Depth limits the incoming energy. Differing group and phase speeds
        // split successive crests; the asymmetric harmonic steepens their fronts.
        float a=std::clamp((column+.24f)/4.f,0.f,1.f);
        float bank=std::sin(.036f*x+.079f*z+5*phase);
        float train=.79f+.21f*std::sin(.067f*d+.033f*z+6*phase+bank);
        float u=.236f*d+.073f*z+24*phase+.85f*bank;
        float along=std::sin(u);
        float crossSea=std::sin(.307f*d+.046f*x-.169f*z+28*phase+.52f*std::sin(.088f*x+7*phase));
        float wind=std::sin(.44f*d-.16f*x+.245f*z+39*phase+.82f*crossSea);
        float chop=std::sin(.74f*d-.36f*z+45*phase+1.14f*wind);
        float shape=along+.36f*(along*along-.5f)-.095f*std::sin(2*u);
        return (.205f+.58f*a)*train*shape+(.13f+.18f*a)*crossSea
             +(.075f+.096f*a)*wind+(.028f+.053f*a)*chop;
    }
    Column sample(double x,double z,double distance) const {
        if (!available() || distance < -88 || std::max(std::abs(x),std::abs(z))>2048.) return {};
        const double u=x/8+256,v=z/8+256;
        const int i=std::min(511,int(u)),j=std::min(511,int(v)),k=j*Side+i;
        const float a=float(u-i),b=float(v-j);
        auto value=[&](const std::vector<float>& data) {
            return data[k]*(1-std::max(a,b))+data[k+Side+1]*std::min(a,b)+
                   data[k+(a>b?1:Side)]*std::abs(a-b);
        };
        return {float(mean(x,z)),value(bed_),value(spill_),float(distance),true};
    }
private:
    forge::play::CoastalForcing forcing_;
    double level_=0;
    std::vector<float> bed_,spill_;
};
} // namespace bm
