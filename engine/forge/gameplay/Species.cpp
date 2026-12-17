#include "forge/gameplay/Species.hpp"

#include <algorithm>
#include <cmath>

namespace forge::play {

const std::vector<Species>& all_species() {
    using N = Nature;
    using K = AnimalKind;
    using A = Active;
    const Homeland europe{36, 70, -11, 60}, asia{28, 70, 60, 180}, america{25, 70, -168, -52}, africa{-35, 34, -18, 52};
    // walk and run are the gait about its range and the run of a flight or chase; trot, sprint, accel, grip and hip
    // follow calm (see AnimalRules). Speeds of the real animals: research/worldforge/MOVEMENT_REALISM_2026-12-15.md.
    //            walk  run  turn sight hear near home safe fire radius rise calm  trot sprint accel grip hip
    static const std::vector<Species> rows = {
        {K::Deer, "hind", "Red deer", N::Grazer, {1.2, 10., 3.2, 32, 60, 8, 35, 55, 14, .45, .9, 900, 2.8, 14., 6., 7., 0.86},
            120, 72, 2, .1, 1, .3, 0, 5000, 1, 2, 1, A::Always, -100, 2600, false, false, false, {europe, {32, 55, 60, 125}}},
        {K::Fox, "fox", "Red fox", N::Forager, {0.9, 7., 4.5, 20, 40, 5, 45, 35, 8, .22, .9, 600, 2.4, 13., 7., 9., 0.3},
            7, 50, 1, .1, 1, 0, 0, 2500, 1, 1, 1, A::Always, -100, 3000, false, false, true, {europe, asia, america, {30, 37, -10, 12}}},
        {K::Wolf, "wolf", "Black wolf", N::Hunter, {1.4, 8., 4.7, 28, 40, 8, 42, 30, 7, .38, .85, 360, 2.4, 12., 6., 8., 0.61},
            42, 100, 1, 1, 1, .2, 0, 7500, 2, 4, .35, A::Always, -100, 3200, false, false, true, {{40, 66, -168, -52}, {42, 60, -10, 25}}},
        {K::Horse, "horse", "Wild horse", N::Horse, {1.6, 8., 3., 30, 55, 7, 38, 44, 10, .63, .8, 600, 3.8, 12., 2.2, 5., 1.13},
            480, 100, 1, 0, 1, -.6, 0, 0, 1, 1, 1, A::Always, -100, 2600, false, false, false,
            {{35, 62, -11, 60}, {32, 56, 60, 125}, {25, 64, -140, -60}, {-52, -22, -72, -48}}},
        {K::Bear, "bear", "Brown bear", N::Bear, {1.3, 8., 3., 28, 44, 7, 40, 38, 8, .58, .9, 450, 2.5, 14., 5., 5., 0.86},
            260, 260, 3, 1, 1, .3, 0, 15500, 1, 1, 1, A::Always, -100, 3000, false, false, true, {europe, asia, {42, 64, -168, -100}}},

        {K::Roe, "roe", "Roe deer", N::Grazer, {1., 10., 4.2, 34, 62, 9, 30, 60, 14, .28, .95, 900, 2.6, 16., 8., 9., 0.55},
            24, 70, 1, 0, 1.2, .5, .46, 0, 1, 3, 1.3, A::Always, -100, 2400, false, false, false, {{37, 65, -10, 60}}},
        {K::Axis, "axis", "Chital", N::Grazer, {1.1, 11., 3.8, 32, 60, 8, 38, 55, 14, .36, .85, 840, 2.8, 18., 7., 8., 0.7},
            70, 90, 2, 0, 1, .2, .57, 0, 2, 5, 1.6, A::Day, -100, 1300, false, false, false, {{6, 31, 68, 92}}},
        {K::Sika, "sika", "Sika deer", N::Grazer, {1.1, 10., 3.4, 32, 60, 8, 34, 55, 14, .38, .9, 900, 2.8, 14., 7., 8., 0.74},
            65, 90, 2, .1, 1, .5, .57, 0, 1, 4, 1.4, A::Always, -100, 2500, false, false, false, {{20, 52, 100, 147}}},
        {K::Whitetail, "whitetail", "White-tailed deer", N::Grazer, {1.2, 11., 3.7, 36, 66, 10, 34, 65, 15, .38, .95, 960, 3., 16., 7., 8., 0.76},
            85, 100, 2, .05, 1.25, .5, .59, 0, 1, 3, 1.5, A::Always, -100, 2200, false, false, false, {{8, 56, -118, -52}}},
        {K::Mule, "mule", "Mule deer", N::Grazer, {1.2, 10., 3.5, 35, 64, 9, 38, 60, 15, .4, 1., 900, 3., 15., 6., 7., 0.8},
            95, 100, 2, .05, 1.1, -.1, .59, 0, 1, 4, 1.3, A::Always, -100, 3300, false, false, false, {{23, 60, -140, -99}}},
        {K::Moose, "moose", "Moose", N::Grazer, {1.4, 9., 2.2, 26, 50, 6, 40, 34, 10, .7, 1., 600, 3.6, 15., 4., 4., 1.48},
            420, 320, 4, .75, .7, .4, 1.07, 14000, 1, 1, .45, A::Always, -100, 2600, false, false, false,
            {{43, 70, -168, -52}, {55, 70, 4, 180}}},
        {K::Boar, "boar", "Wild boar", N::Boar, {1., 7., 3.6, 18, 46, 5, 36, 34, 8, .4, .85, 480, 2.2, 12., 6., 6., 0.64},
            90, 140, 3, .7, .85, .6, .34, 6500, 1, 5, .8, A::Always, -100, 2200, false, false, false,
            {{35, 58, -10, 60}, {8, 56, 60, 146}, {29, 37, -11, 12}}},
        {K::GrayWolf, "graywolf", "Grey wolf", N::Hunter, {1.4, 8., 4.6, 30, 44, 8, 44, 32, 7, .36, .85, 360, 2.4, 12., 6., 8., 0.61},
            45, 100, 1, 1, 1, .1, .35, 7500, 2, 5, 1, A::Always, -100, 3600, false, false, true, {{36, 72, -168, -52}, {28, 72, 60, 180}}},
        {K::WhiteWolf, "whitewolf", "Arctic wolf", N::Hunter, {1.4, 8., 4.6, 32, 44, 8, 46, 32, 7, .38, .85, 360, 2.5, 12.5, 6., 8., 0.64},
            48, 105, 1, 1, 1, -.5, .38, 7800, 2, 5, .6, A::Always, -100, 2500, false, false, true, {{58, 84, -168, -15}, {66, 80, 60, 180}}},
        {K::EuroWolf, "eurowolf", "Wolf", N::Hunter, {1.4, 8., 4.6, 29, 42, 8, 42, 30, 7, .35, .85, 360, 2.4, 12., 6., 8., 0.59},
            40, 100, 1, 1, 1, .3, .33, 7400, 2, 4, 1, A::Always, -100, 3000, false, false, true, {europe}},
        {K::RedWolf, "redwolf", "Red wolf", N::Hunter, {1.3, 7.5, 4.8, 28, 44, 8, 40, 30, 7, .3, .85, 360, 2.3, 11., 6., 8., 0.53},
            28, 85, 1, .9, 1, .4, .33, 6200, 2, 3, .9, A::Always, -100, 900, false, false, true, {{26, 39, -100, -75}}},
        {K::GrayFox, "grayfox", "Grey fox", N::Forager, {0.8, 6.5, 4.8, 20, 40, 5, 40, 34, 8, .17, 1.05, 600, 2.2, 11.5, 7., 9., 0.29},
            5, 50, 1, 0, 1, .7, .23, 0, 1, 1, .9, A::Night, -100, 2400, false, false, true, {{8, 50, -125, -52}}},
        {K::KitFox, "kitfox", "Kit fox", N::Forager, {0.7, 6.5, 5., 21, 46, 5, 36, 32, 8, .14, .9, 600, 2., 11., 7., 9., 0.23},
            2.5, 35, 1, 0, 1, -.9, .2, 0, 1, 2, 1, A::Night, -100, 2000, false, false, true, {{22, 43, -122, -100}}},
        {K::EarFox, "earfox", "Bat-eared fox", N::Forager, {0.7, 6.5, 5., 22, 55, 5, 34, 32, 8, .16, .85, 600, 2., 11., 7., 9., 0.27},
            4, 45, 1, 0, 1, -.8, .19, 0, 2, 3, 1, A::Always, -100, 2300, false, false, false, {{-35, -12, 11, 41}, {-4, 13, 31, 50}}},
        {K::Maned, "maned", "Maned wolf", N::Forager, {1.1, 7.5, 3.8, 26, 50, 9, 46, 48, 10, .3, .9, 840, 2.5, 12., 6., 7., 0.66},
            23, 80, 1, 0, 1.3, -.6, .48, 0, 1, 1, .9, A::Night, -100, 1800, false, false, true, {{-34, -6, -66, -40}}},
        {K::Bobcat, "bobcat", "Bobcat", N::Forager, {0.9, 7., 5., 26, 48, 7, 42, 42, 9, .22, 1.2, 780, 1.8, 13., 8., 9., 0.39},
            10, 70, 1, .15, 1.2, .5, .3, 3500, 1, 1, .6, A::Always, -100, 3300, false, false, true, {{18, 52, -125, -52}}},
        {K::BlackBear, "blackbear", "Black bear", N::Bear, {1.2, 8., 3.1, 24, 44, 7, 40, 40, 8, .5, 1., 450, 2.3, 14., 5., 5., 0.69},
            130, 190, 2, .35, 1, .7, .31, 11000, 1, 1, 1.3, A::Always, -100, 2900, false, false, true, {{25, 66, -165, -52}}},
        {K::Grizzly, "grizzly", "Grizzly bear", N::Bear, {1.3, 8., 2.8, 28, 46, 8, 46, 40, 8, .66, .95, 450, 2.5, 15., 5., 5., 0.87},
            280, 290, 3, 1, 1, 0, .4, 17500, 1, 1, .7, A::Always, -100, 3200, false, false, true, {{42, 71, -168, -105}}},
        {K::Badger, "badger", "Badger", N::Forager, {0.6, 4., 3.4, 12, 30, 4, 30, 24, 7, .24, .8, 420, 1.5, 7., 4., 5., 0.23},
            11, 75, 1, .25, .8, .6, .11, 3000, 1, 2, .8, A::Night, -100, 1700, false, false, false, {{36, 66, -10, 60}}},
        {K::HoneyBadger, "honeybadger", "Honey badger", N::Forager, {0.7, 4.5, 3.6, 14, 30, 2.5, 40, 18, 6, .22, .85, 300, 1.6, 8., 4., 5., 0.22},
            11, 90, 1, .9, .5, -.3, .12, 5000, 1, 1, .7, A::Always, -100, 2600, false, false, true, {africa, {8, 40, 44, 88}}},
        {K::Raccoon, "raccoon", "Raccoon", N::Forager, {0.6, 4.5, 4., 15, 34, 4, 30, 24, 6, .18, 1.1, 420, 1.3, 6.7, 4., 5., 0.23},
            8, 55, 1, .05, .8, .6, .12, 0, 1, 3, 1, A::Night, -100, 1900, false, false, false, {{8, 55, -128, -52}}},
        {K::Skunk, "skunk", "Striped skunk", N::Forager, {0.4, 3., 3.2, 11, 26, 2.5, 26, 16, 6, .13, .8, 360, 1., 4.4, 3., 4., 0.15},
            3.5, 35, 1, .1, .5, 0, .08, 0, 1, 2, .8, A::Night, -100, 2200, false, false, false, {{22, 60, -128, -52}}},
        {K::Otter, "otter", "Otter", N::Forager, {0.6, 4.5, 4.4, 18, 36, 6, 26, 26, 8, .15, .9, 540, 1.4, 8., 5., 6., 0.19},
            9, 60, 1, .05, 1, 0, .08, 0, 1, 3, 2, A::Always, -100, 2000, false, true, false, {{26, 68, -168, -52}, {36, 69, -10, 60}}},
        {K::Hedgehog, "hedgehog", "Hedgehog", N::Small, {0.25, 1.2, 3., 5, 12, 1.2, 14, 8, 4, .09, .6, 420, 0.5, 2., 2., 3., 0.11},
            .9, 25, 1, 0, .35, .2, .05, 0, 1, 1, .7, A::Night, -100, 1600, false, false, false, {{36, 63, -10, 60}}},
        {K::Porcupine, "porcupine", "Porcupine", N::Small, {0.3, 0.8, 2.4, 7, 18, 1.6, 20, 10, 5, .2, 1.1, 420, 0.6, 1.4, 1.5, 2., 0.26},
            10, 60, 1, 0, .4, .8, .09, 0, 1, 1, .5, A::Night, -100, 2800, false, false, false, {{30, 67, -165, -52}}},
        {K::Hare, "hare", "Brown hare", N::Small, {0.8, 10., 6., 30, 48, 6, 34, 46, 10, .14, .95, 600, 2.5, 15., 10., 12., 0.3},
            3.8, 30, 1, 0, 1.15, -.7, .2, 0, 1, 2, 1.4, A::Always, -100, 1700, true, false, false, {{36, 63, -10, 92}}},
        {K::MountainHare, "mountainhare", "Mountain hare", N::Small, {0.8, 9.5, 6., 30, 48, 6, 32, 44, 10, .13, 1.1, 600, 2.5, 14., 10., 12., 0.29},
            3, 28, 1, 0, 1.1, -.2, .19, 0, 1, 2, 1, A::Always, -100, 2800, true, false, false, {{53, 72, -10, 180}}},
        {K::Snowshoe, "snowshoe", "Snowshoe hare", N::Small, {0.7, 10., 6., 28, 48, 6, 28, 42, 10, .12, 1.1, 600, 2., 13., 9., 11., 0.27},
            1.5, 25, 1, 0, 1.1, .6, .18, 0, 1, 2, 1.3, A::Always, -100, 2600, true, false, false, {{42, 69, -168, -52}}},
        {K::Cottontail, "cottontail", "Cottontail", N::Small, {0.6, 8., 6.5, 24, 44, 5, 22, 34, 9, .1, .95, 540, 2., 11., 9., 11., 0.21},
            1.1, 22, 1, 0, 1, 0, .14, 0, 1, 3, 1.5, A::Always, -100, 2000, true, false, false, {{9, 50, -115, -52}}},
    };
    return rows;
}

const Species& species(AnimalKind k) {
    const auto& rows = all_species();
    return rows[(size_t)k < rows.size() ? (size_t)k : 0];
}

double steps_per_metre(const Species& s, double speed) {
    // One stride is a full turn: every leg once. Its length follows Alexander's dynamic similarity, stride =
    // 2.3 h (v^2 / g h)^0.3 with h the hip height (Alexander 1976, Nature 261:129; Alexander and Jayes 1983), which
    // holds from a walk to a gallop and from a hedgehog to a moose. A big animal takes long, slow strides and a small
    // one short, quick ones, and quickening lengthens the stride more than it hurries the legs.
    const double h = s.rules.hip_m > 0 ? s.rules.hip_m : .5, v = std::max(speed, .05);
    return 2 * 3.14159265358979323846 / (2.3 * h * std::pow(v * v / (9.81 * h), .3));
}

bool known(AnimalKind k) { return (size_t)k < all_species().size(); }

bool tameable(const Species& s) { return s.nature == Nature::Hunter || s.nature == Nature::Horse; }

bool preys_on(const Species& hunter, const Species& prey) {
    const bool game = prey.nature == Nature::Grazer || prey.nature == Nature::Boar || prey.nature == Nature::Small;
    if (hunter.nature == Nature::Hunter || hunter.nature == Nature::Bear) return game && prey.mass_kg < hunter.mass_kg * 5;
    return hunter.nature == Nature::Forager && hunter.hunts && prey.nature == Nature::Small && prey.hops && prey.mass_kg < hunter.mass_kg;
}

std::vector<AnimalKind> natives_of(double latitude, double longitude, std::optional<double> height_m) {
    std::vector<AnimalKind> out;
    for (const Species& s : all_species()) {
        if (height_m && (*height_m < s.low_m || *height_m > s.high_m)) continue;
        if (std::any_of(s.lands.begin(), s.lands.end(), [&](const Homeland& h) {
                return latitude >= h.south && latitude <= h.north && longitude >= h.west && longitude <= h.east;
            })) out.push_back(s.kind);
    }
    return out;
}

}  // namespace forge::play
