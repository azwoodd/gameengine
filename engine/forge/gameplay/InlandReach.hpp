#pragma once
// Closed, cell-centred CPU reference reach. Local XZ, metres, seconds, one
// vertical datum. Snapshot stores depth and depth-integrated momentum, never
// derived velocities. This lab has no connection to the field save format.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <vector>
#include <utility>

namespace forge::water {
struct Cell {
    double bed=0, h=0, mx=0, mz=0;
    bool operator==(const Cell&) const = default;
};
struct Sample {
    double bed, surface, depth, vx, vz;
    bool wet;
    uint64_t revision;
};
class Reach {
    static constexpr double g=9.81;
    int width_,height_;
    double dx_;
    std::vector<Cell> cells_,next_;
    uint64_t revision_=0;
    double time_=0;
    static double velocity(double m,double h) { return h>1e-8?m/h:0.; }
    int index(int x,int z) const { return z*width_+x; }
    bool inside(int x,int z) const { return x>=0 && z>=0 && x<width_ && z<height_; }
public:
    Reach(int width,int height,double dx,std::vector<Cell> initial,double time=0,uint64_t revision=0)
        :width_(width),height_(height),dx_(dx),cells_(std::move(initial)),revision_(revision),time_(time) {
        if (time<0 || !std::isfinite(time)) throw std::invalid_argument("Invalid reach time");
        if (width<=0 || height<=0 || width>4096 || height>4096 || !(dx>0) || !std::isfinite(dx)
            || cells_.size()!=size_t(width)*height) throw std::invalid_argument("Invalid reach dimensions");
        for (const auto& c:cells_)
            if (c.h<0 || !std::isfinite(c.bed+c.h+c.mx+c.mz) || (c.h==0 && (c.mx || c.mz)))
                throw std::invalid_argument("Invalid water state");
    }
    const std::vector<Cell>& cells() const { return cells_; }
    double time() const { return time_; }
    uint64_t revision() const { return revision_; }
    std::optional<Sample> sample(int x,int z) const {
        if (!inside(x,z)) return {};
        auto c=cells_[index(x,z)];
        return Sample{c.bed,c.bed+c.h,c.h,velocity(c.mx,c.h),velocity(c.mz,c.h),c.h>1e-8,revision_};
    }
    void edit(int x,int z,double bed) {
        if (!inside(x,z) || !std::isfinite(bed)) throw std::invalid_argument("Invalid bed edit");
        cells_[index(x,z)].bed=bed;
        ++revision_;
    }
    // Hydrostatic reconstruction and local Lax-Friedrichs flux. Subtract
    // equilibrium pressure on each side separately so a stepped lake rests.
    // Reflecting boundaries have zero normal mass and tangential flux.
    double step(double limit) {
        if (!(limit>0) || !std::isfinite(limit)) throw std::invalid_argument("Invalid step");
        double speed=0;
        for (const auto& c:cells_)
            speed=std::max(speed,std::sqrt(g*c.h)+std::max(std::abs(velocity(c.mx,c.h)),std::abs(velocity(c.mz,c.h))));
        const double dt=speed>0?std::min(limit,.22*dx_/speed):limit, ratio=dt/dx_;
        next_=cells_;
        auto face=[&](int i,int j,bool alongZ) {
            Cell a=cells_[i], b=cells_[j];
            if (!a.h && !b.h) return;
            if (alongZ) {std::swap(a.mx,a.mz);std::swap(b.mx,b.mz);}
            const double sill=std::max(a.bed,b.bed);
            const double h=std::max(0.,a.bed+a.h-sill), k=std::max(0.,b.bed+b.h-sill);
            const double u=velocity(a.mx,a.h), v=velocity(b.mx,b.h);
            const double t=velocity(a.mz,a.h), w=velocity(b.mz,b.h);
            const double wave=std::max(std::abs(u)+std::sqrt(g*h),std::abs(v)+std::sqrt(g*k));
            const double mass=.5*ratio*(h*u+k*v-wave*(k-h));
            const double momentum=.5*ratio*(h*u*u+k*v*v-wave*(k*v-h*u));
            const double pressure=.25*ratio*g*(k*k-h*h);
            const double shear=.5*ratio*(h*u*t+k*v*w-wave*(k*w-h*t));
            auto& l=next_[i]; auto& r=next_[j];
            l.h-=mass; r.h+=mass;
            (alongZ?l.mz:l.mx)-=momentum+pressure;
            (alongZ?r.mz:r.mx)+=momentum-pressure;
            (alongZ?l.mx:l.mz)-=shear;
            (alongZ?r.mx:r.mz)+=shear;
        };
        for (int z=0;z<height_;++z) for (int x=0;x<width_;++x) {
            const int i=index(x,z);
            if (x+1<width_) face(i,i+1,false);
            if (z+1<height_) face(i,i+width_,true);
            // Mirrored normal velocity at each closed wall, less the static pressure.
            auto wall=[&](double m,double sign) {
                const double u=velocity(m,cells_[i].h);
                return ratio*m*(sign*u-std::abs(u)-std::sqrt(g*cells_[i].h));
            };
            if (!x) next_[i].mx+=wall(cells_[i].mx,1);
            if (x+1==width_) next_[i].mx+=wall(cells_[i].mx,-1);
            if (!z) next_[i].mz+=wall(cells_[i].mz,1);
            if (z+1==height_) next_[i].mz+=wall(cells_[i].mz,-1);
        }
        for (auto& c:next_) {
            if (c.h<0 || !std::isfinite(c.h+c.mx+c.mz)) throw std::runtime_error("Unstable water step");
            if (c.h<1e-8) c.mx=c.mz=0;
        }
        cells_.swap(next_);
        time_+=dt;
        ++revision_;
        return dt;
    }
};
} // namespace forge::water
