#pragma once
// Double-precision vector and 3x3 matrix helpers for WorldForge. Kept separate from engine/core/Math.hpp
// so the forge library has no dependency on the runtime.
#include <cmath>

namespace forge {

struct DVec3 {
    double x = 0.0, y = 0.0, z = 0.0;
};

inline DVec3 operator+(DVec3 a, DVec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline DVec3 operator-(DVec3 a, DVec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline DVec3 operator-(DVec3 a) { return {-a.x, -a.y, -a.z}; }
inline DVec3 operator*(DVec3 a, double s) { return {a.x * s, a.y * s, a.z * s}; }
inline DVec3 operator*(double s, DVec3 a) { return a * s; }
inline double dot(DVec3 a, DVec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline DVec3 cross(DVec3 a, DVec3 b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline double length(DVec3 a) { return std::sqrt(dot(a, a)); }
inline DVec3 normalize(DVec3 a) {
    const double l = length(a);
    return l > 0.0 ? a * (1.0 / l) : a;
}

// Row-major 3x3 matrix. Row r is m[r].
struct DMat3 {
    double m[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
    static DMat3 from_rows(DVec3 r0, DVec3 r1, DVec3 r2) {
        DMat3 o;
        const DVec3 r[3] = {r0, r1, r2};
        for (int i = 0; i < 3; ++i) {
            o.m[i][0] = r[i].x;
            o.m[i][1] = r[i].y;
            o.m[i][2] = r[i].z;
        }
        return o;
    }
    DVec3 row(int r) const { return {m[r][0], m[r][1], m[r][2]}; }
    DVec3 col(int c) const { return {m[0][c], m[1][c], m[2][c]}; }
};

inline DVec3 mul(const DMat3& a, DVec3 v) { return {dot(a.row(0), v), dot(a.row(1), v), dot(a.row(2), v)}; }
// transpose(a) * v
inline DVec3 mul_t(const DMat3& a, DVec3 v) { return {dot(a.col(0), v), dot(a.col(1), v), dot(a.col(2), v)}; }
inline DMat3 transpose(const DMat3& a) {
    DMat3 o;
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) o.m[i][j] = a.m[j][i];
    return o;
}
inline DMat3 mul(const DMat3& a, const DMat3& b) {
    DMat3 o;
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) o.m[i][j] = a.m[i][0] * b.m[0][j] + a.m[i][1] * b.m[1][j] + a.m[i][2] * b.m[2][j];
    return o;
}

constexpr double kPi = 3.14159265358979323846;
constexpr double deg2rad(double d) { return d * (kPi / 180.0); }
constexpr double rad2deg(double r) { return r * (180.0 / kPi); }

}  // namespace forge
