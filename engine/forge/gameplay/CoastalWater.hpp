#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <limits>
#include <queue>
#include <vector>

namespace forge::play {
// Estimate relative to local mean sea level, not chart datum. The Irish Sea
// pilot uses Whitehaven range proxies (7 m springs, 3.9 m neaps). Phase is
// illustrative, not a reconstruction of a particular day in 1900.
struct CoastalForcing {
    double lunar=0,solar=0;
    static CoastalForcing region(double lat,double lon) {
        if (std::abs(lat-54.55)<.18 && std::abs(lon+3.6)<.24) return {2.725,.775};
        return {}; // unknown constituents, never project this tide onto lakes or other regions
    }
    double tide(int64_t tick) const {
        // Six tidal seconds per wall second. Survival ticks are journalled at
        // 60 Hz, independent of render FPS and of the accelerated daylight clock.
        const double hours=double(tick)/36000.;
        constexpr double radians=3.141592653589793/180.;
        return lunar*std::sin(hours*28.9841042*radians)+solar*std::sin(hours*30.*radians);
    }
};

// Minimum connected spill elevation at every post. Flood from known ocean
// seeds, crossing each sill at its own elevation. Four neighbours prevent a
// diagonal leak between touching embankments. Rebuild only on topology edits.
template<class Edge>
std::vector<float> coast_access(int width,int height,const std::vector<float>& bed,
                                const std::vector<int>& seeds,Edge crest) {
    if (width<=0 || height<=0 || int64_t(width)*height!=int64_t(bed.size()) ||
        bed.size()>size_t(std::numeric_limits<int>::max())) return {};
    using Node=std::pair<float,int>;
    std::priority_queue<Node,std::vector<Node>,std::greater<Node>> todo;
    std::vector<float> spill(bed.size(),std::numeric_limits<float>::infinity());
    for (int i:seeds) if (i>=0 && i<int(bed.size()) && std::isfinite(bed[i])) {
        spill[i]=bed[i];
        todo.emplace(bed[i],i);
    }
    while (!todo.empty()) {
        auto [level,i]=todo.top();
        todo.pop();
        if (level!=spill[i]) continue;
        auto cross=[&](int j) {
            if (!std::isfinite(bed[j]) || spill[j]<=level) return;
            const float head=std::max({level,bed[j],float(crest(i,j))});
            if (head<spill[j]) {
                spill[j]=head;
                todo.emplace(head,j);
            }
        };
        if (i%width) cross(i-1);
        if (i%width+1<width) cross(i+1);
        if (i>=width) cross(i-width);
        if (i<int(bed.size())-width) cross(i+width);
    }
    return spill;
}
} // namespace forge::play
