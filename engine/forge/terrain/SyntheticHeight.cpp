#include <cmath>

#include "forge/geo/Hash.hpp"
#include "forge/terrain/HeightSource.hpp"

namespace forge {

namespace {

constexpr int kRefLevel = 28;  // noise domain: cube coordinates at lattice level 28 (~1/54 m per unit)

double fade(double t) { return t * t * t * (t * (t * 6.0 - 15.0) + 10.0); }

double corner(int64_t x, int64_t y, int64_t z, uint64_t seed) {
    const uint64_t h = hash_combine(hash_combine(hash_combine(seed, (uint64_t)x), (uint64_t)y), (uint64_t)z);
    return hash01(h) * 2.0 - 1.0;
}

// Trilinear value noise with quintic fade on a cubic grid of 2^shift units. Exact cell fractions
// (power-of-two divisor) keep the result deterministic.
double value_noise(const int64_t p[3], int shift, uint64_t seed) {
    int64_t c[3];
    double f[3];
    const double inv = 1.0 / (double)((int64_t)1 << shift);
    for (int k = 0; k < 3; ++k) {
        c[k] = p[k] >> shift;  // arithmetic shift: floor for negative values
        f[k] = fade((double)(p[k] - (c[k] << shift)) * inv);
    }
    double v[2][2][2];
    for (int dx = 0; dx < 2; ++dx)
        for (int dy = 0; dy < 2; ++dy)
            for (int dz = 0; dz < 2; ++dz) v[dx][dy][dz] = corner(c[0] + dx, c[1] + dy, c[2] + dz, seed);
    auto lerp = [](double a, double b, double t) { return a + (b - a) * t; };
    const double x00 = lerp(v[0][0][0], v[1][0][0], f[0]), x10 = lerp(v[0][1][0], v[1][1][0], f[0]);
    const double x01 = lerp(v[0][0][1], v[1][0][1], f[0]), x11 = lerp(v[0][1][1], v[1][1][1], f[0]);
    return lerp(lerp(x00, x10, f[1]), lerp(x01, x11, f[1]), f[2]);
}

struct Octave {
    int shift;   // cell size 2^shift units at level 28 (1 m ~ 54 units)
    double amp;  // metres
};
// Wavelengths ~9.7 km, 2.4 km, 600 m, 150 m, 38 m, 9.5 m.
constexpr Octave kOctaves[] = {{19, 350.0}, {17, 140.0}, {15, 45.0}, {13, 12.0}, {11, 3.0}, {9, 0.6}};

}  // namespace

int32_t SyntheticHeight::height_mm(const CubeInt& p) const {
    const int shift = kRefLevel - p.level;
    const int64_t q[3] = {p.c[0] * ((int64_t)1 << shift), p.c[1] * ((int64_t)1 << shift), p.c[2] * ((int64_t)1 << shift)};
    double h = 150.0;
    uint64_t s = mix64(seed_ ^ 0x54455252ull);  // "TERR"
    for (const Octave& o : kOctaves) {
        h += o.amp * value_noise(q, o.shift, s);
        s = mix64(s + 1);
    }
    return (int32_t)std::llround(h * 1000.0);
}

}  // namespace forge
