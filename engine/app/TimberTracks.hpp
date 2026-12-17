#pragma once
#include "forge/gameplay/FieldState.hpp"
#include <algorithm>
#include "forge/gameplay/FieldWorld.hpp"

namespace bm {
// Rebuild the crushed understory from the same Moved records on load.
// Each entry is a quarter-metre root cell and the game time it last bore weight.
class TimberTracks {
    using Cell=forge::play::GroundAt;
    using Point=forge::DVec3;
    struct Pose { Point a,b; };
    std::map<uint32_t,Pose> previous;
    std::map<Cell,int64_t> roots;
public:
    static constexpr int64_t recovery=48*3600LL*60;
    size_t size() const { return roots.size(); }
    void update(const forge::play::Change& c) {
        namespace p=forge::play;
        for (auto id:c.logs_gone) previous.erase(id);
        if (c.what==p::Do::Moved)
            std::erase_if(roots,[&](auto& e){return c.body.elapsed-e.second>=recovery;});
        for (auto& log:c.logs) {
            if (log.where!=p::Where::Ground) { previous.erase(log.id); continue; }
            Pose next{metres(log.a),metres(log.b)};
            auto it=previous.find(log.id);
            if (it!=previous.end() && c.what==p::Do::Moved) {
                auto old=it->second;
                double travel=std::max(p::flat_length(old.a-next.a),p::flat_length(old.b-next.b));
                if (travel>.045) {
                    int steps=std::clamp(int(std::ceil(travel/.18)),1,180);
                    int along=std::clamp(log.timber.length_mm/180,1,180);
                    for (int i=0;i<=steps;++i) {
                        auto a=p::lerp3(old.a,next.a,double(i)/steps),b=p::lerp3(old.b,next.b,double(i)/steps);
                        for (int j=0;j<=along;++j) {
                            auto at=p::lerp3(a,b,double(j)/along);
                            auto root=p::ground_at(at.x,at.z);
                            int radius=log.timber.a_mm>360?2:1;
                            for (int x=-radius;x<=radius;++x) for (int z=-radius;z<=radius;++z) {
                                if (x*x+z*z>radius*radius) continue;
                                Cell cell{root.x+x,root.z+z};
                                if (roots.size()<60000 || roots.contains(cell)) roots[cell]=c.body.elapsed;
                            }
                        }
                    }
                }
            }
            previous[log.id]=next;
        }
    }
    template<class Sample> void paint(int64_t elapsed,Sample sample) const {
        for (auto [at,stamp]:roots) if (auto* pixel=sample(at)) {
            // First day down, second day growing upright again. Other work takes priority.
            double age=double(elapsed-stamp)/recovery;
            if (age<1) pixel[2]=std::max(pixel[2],uint8_t(123*std::clamp((1-age)*2.,0.,1.)));
        }
    }
};
} // namespace bm
