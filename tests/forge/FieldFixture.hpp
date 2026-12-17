#pragma once
// A made-up landing for the field tests: any ground, any habitat, any trees and rocks. No game data.
#include <functional>

#include "forge/gameplay/FieldWorld.hpp"
#include "forge/gameplay/TreeFall.hpp"

namespace fieldfx {

using namespace forge;
using namespace forge::play;

struct TestWorld : FieldWorld {
    std::function<double(double, double)> height = [](double, double) { return 0.0; };
    std::function<Habitat(double, double)> cover = [](double, double) { return Habitat{.35, 0, 0, 0}; };
    std::vector<Trunk> trees;
    std::vector<Boulder> rocks;
    std::vector<Stump> stumps_left;
    bool roof = false;
    std::function<bool(double, double)> loaded = [](double, double) { return true; };

    bool ready(double x, double z, double) const override { return loaded(x, z); }
    double ground(double x, double z) const override { return height(x, z); }
    Habitat habitat(double x, double z) const override { return cover(x, z); }
    double initial_water_depth(double x, double z) const override {
        return cover(x,z).water>=kWaterEdge ? .4 : 0.;
    }
    std::vector<Trunk> trunks(double x, double z, double r) const override {
        std::vector<Trunk> out;
        for (const Trunk& t : trees)
            if (std::hypot(t.foot.x - x, t.foot.z - z) <= r) out.push_back(t);
        return out;
    }
    std::vector<Boulder> boulders(double x, double z, double r) const override {
        std::vector<Boulder> out;
        for (const Boulder& b : rocks)
            if (std::hypot(b.centre.x - x, b.centre.z - z) <= r) out.push_back(b);
        return out;
    }
    std::vector<Stump> stumps(double x, double z, double r) const override {
        std::vector<Stump> out;
        for (const Stump& s : stumps_left)
            if (std::hypot(s.foot.x - x, s.foot.z - z) <= r) out.push_back(s);
        return out;
    }
    bool sheltered(const DVec3&) const override { return roof; }
    void tree(uint64_t key, double x, double z, double radius = .25, double tall = 16) {
        trees.push_back({key, {x, height(x, z), z}, radius, tall, tall * .35, tall * .22});
    }
    void cut(uint64_t key) {
        std::erase_if(trees, [&](const Trunk& t) { return t.key == key; });
    }
};

inline Stem oak_stem() { return {15, .24, 3.3, 5, 900}; }

}  // namespace fieldfx
