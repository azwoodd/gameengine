// Small engine math: double-precision world positions, float local/render maths. Runtime axes:
// +X east, +Y up, -Z north. Quaternions are XYZW. Matrices are row-major with row vectors (v * M),
// matching Diligent's HLSL convention (mul(v, M)).
#pragma once
#include <algorithm>
#include <cmath>

namespace bm {

constexpr float kPi = 3.14159265358979323846f;

template <class T>
struct V3 {
    T x = 0, y = 0, z = 0;
    constexpr V3() = default;
    constexpr V3(T x_, T y_, T z_) : x(x_), y(y_), z(z_) {}
    template <class U>
    explicit constexpr V3(const V3<U>& o) : x(T(o.x)), y(T(o.y)), z(T(o.z)) {}
    constexpr V3 operator+(const V3& o) const { return {x + o.x, y + o.y, z + o.z}; }
    constexpr V3 operator-(const V3& o) const { return {x - o.x, y - o.y, z - o.z}; }
    constexpr V3 operator-() const { return {-x, -y, -z}; }
    constexpr V3 operator*(T s) const { return {x * s, y * s, z * s}; }
    constexpr V3 operator/(T s) const { return {x / s, y / s, z / s}; }
    constexpr V3 operator*(const V3& o) const { return {x * o.x, y * o.y, z * o.z}; }
    V3& operator+=(const V3& o) { x += o.x; y += o.y; z += o.z; return *this; }
    V3& operator-=(const V3& o) { x -= o.x; y -= o.y; z -= o.z; return *this; }
    V3& operator*=(T s) { x *= s; y *= s; z *= s; return *this; }
    T& operator[](int i) { return (&x)[i]; }
    const T& operator[](int i) const { return (&x)[i]; }
};
using Vec3 = V3<float>;
using DVec3 = V3<double>;

template <class T> constexpr T dot(const V3<T>& a, const V3<T>& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
template <class T> constexpr V3<T> cross(const V3<T>& a, const V3<T>& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
template <class T> T length(const V3<T>& a) { return std::sqrt(dot(a, a)); }
template <class T> V3<T> normalize(const V3<T>& a) {
    T l = length(a);
    return l > T(1e-12) ? a / l : V3<T>{0, 0, 0};
}
template <class T> V3<T> lerp(const V3<T>& a, const V3<T>& b, T t) { return a + (b - a) * t; }
template <class T> V3<T> vmin(const V3<T>& a, const V3<T>& b) { return {std::min(a.x, b.x), std::min(a.y, b.y), std::min(a.z, b.z)}; }
template <class T> V3<T> vmax(const V3<T>& a, const V3<T>& b) { return {std::max(a.x, b.x), std::max(a.y, b.y), std::max(a.z, b.z)}; }

struct Vec4 {
    float x = 0, y = 0, z = 0, w = 0;
};

struct Quat {
    float x = 0, y = 0, z = 0, w = 1;
    static Quat axis_angle(Vec3 axis, float radians) {
        axis = normalize(axis);
        float s = std::sin(radians * 0.5f);
        return {axis.x * s, axis.y * s, axis.z * s, std::cos(radians * 0.5f)};
    }
    static Quat yaw(float radians) { return axis_angle({0, 1, 0}, radians); }
    Quat operator*(const Quat& b) const {
        return {w * b.x + x * b.w + y * b.z - z * b.y, w * b.y - x * b.z + y * b.w + z * b.x,
                w * b.z + x * b.y - y * b.x + z * b.w, w * b.w - x * b.x - y * b.y - z * b.z};
    }
    Vec3 rotate(const Vec3& v) const {
        Vec3 u{x, y, z};
        Vec3 t = cross(u, v) * 2.f;
        return v + t * w + cross(u, t);
    }
    Quat conjugate() const { return {-x, -y, -z, w}; }
    Quat normalized() const {
        float l = std::sqrt(x * x + y * y + z * z + w * w);
        return l > 0 ? Quat{x / l, y / l, z / l, w / l} : Quat{};
    }
};
inline Quat slerp(Quat a, Quat b, float t) {
    float d = a.x * b.x + a.y * b.y + a.z * b.z + a.w * b.w;
    if (d < 0) { b = {-b.x, -b.y, -b.z, -b.w}; d = -d; }
    if (d > 0.9995f) {
        return Quat{a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t, a.w + (b.w - a.w) * t}.normalized();
    }
    float th = std::acos(d), s = std::sin(th);
    float wa = std::sin((1 - t) * th) / s, wb = std::sin(t * th) / s;
    return {a.x * wa + b.x * wb, a.y * wa + b.y * wb, a.z * wa + b.z * wb, a.w * wa + b.w * wb};
}

struct Mat4 {
    float m[4][4] = {{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}};
    static Mat4 identity() { return {}; }
    Mat4 operator*(const Mat4& b) const {
        Mat4 r;
        for (int i = 0; i < 4; ++i)
            for (int j = 0; j < 4; ++j)
                r.m[i][j] = m[i][0] * b.m[0][j] + m[i][1] * b.m[1][j] + m[i][2] * b.m[2][j] + m[i][3] * b.m[3][j];
        return r;
    }
    Vec3 transform_point(const Vec3& v) const {
        return {v.x * m[0][0] + v.y * m[1][0] + v.z * m[2][0] + m[3][0],
                v.x * m[0][1] + v.y * m[1][1] + v.z * m[2][1] + m[3][1],
                v.x * m[0][2] + v.y * m[1][2] + v.z * m[2][2] + m[3][2]};
    }
    Vec4 transform4(const Vec3& v) const {
        return {v.x * m[0][0] + v.y * m[1][0] + v.z * m[2][0] + m[3][0], v.x * m[0][1] + v.y * m[1][1] + v.z * m[2][1] + m[3][1],
                v.x * m[0][2] + v.y * m[1][2] + v.z * m[2][2] + m[3][2], v.x * m[0][3] + v.y * m[1][3] + v.z * m[2][3] + m[3][3]};
    }
    Vec3 transform_dir(const Vec3& v) const {
        return {v.x * m[0][0] + v.y * m[1][0] + v.z * m[2][0], v.x * m[0][1] + v.y * m[1][1] + v.z * m[2][1],
                v.x * m[0][2] + v.y * m[1][2] + v.z * m[2][2]};
    }
    // Rotation, uniform scale, translation (row-vector convention).
    static Mat4 trs(const Vec3& t, const Quat& q, float s) {
        Mat4 r;
        Vec3 ax = q.rotate({1, 0, 0}) * s, ay = q.rotate({0, 1, 0}) * s, az = q.rotate({0, 0, 1}) * s;
        r.m[0][0] = ax.x; r.m[0][1] = ax.y; r.m[0][2] = ax.z; r.m[0][3] = 0;
        r.m[1][0] = ay.x; r.m[1][1] = ay.y; r.m[1][2] = ay.z; r.m[1][3] = 0;
        r.m[2][0] = az.x; r.m[2][1] = az.y; r.m[2][2] = az.z; r.m[2][3] = 0;
        r.m[3][0] = t.x; r.m[3][1] = t.y; r.m[3][2] = t.z; r.m[3][3] = 1;
        return r;
    }
    static Mat4 translation(const Vec3& t) { return trs(t, {}, 1.f); }
    // The world is right-handed (X east, Y up, Z south). View space is left-handed (camera looks down
    // +Z, X right, Y up) as Diligent/D3D expect, so screen-right is cross(forward, up). The image is not
    // mirrored, so glTF counter-clockwise front faces stay counter-clockwise on screen; the pipelines set
    // FrontCounterClockwise accordingly.
    static Mat4 look_to(const Vec3& eye, const Vec3& forward, const Vec3& up_hint) {
        Vec3 f = normalize(forward);
        Vec3 r = normalize(cross(f, up_hint));
        if (length(r) < 1e-6f) r = normalize(cross(f, Vec3{0, 0, -1}));
        Vec3 u = cross(r, f);
        Mat4 v;
        v.m[0][0] = r.x; v.m[0][1] = u.x; v.m[0][2] = f.x; v.m[0][3] = 0;
        v.m[1][0] = r.y; v.m[1][1] = u.y; v.m[1][2] = f.y; v.m[1][3] = 0;
        v.m[2][0] = r.z; v.m[2][1] = u.z; v.m[2][2] = f.z; v.m[2][3] = 0;
        v.m[3][0] = -dot(r, eye); v.m[3][1] = -dot(u, eye); v.m[3][2] = -dot(f, eye); v.m[3][3] = 1;
        return v;
    }
    // Reversed-Z perspective (near -> 1, far -> 0) for depth precision across a city.
    static Mat4 perspective_reversed(float fov_y, float aspect, float zn, float zf) {
        float ys = 1.f / std::tan(fov_y * 0.5f), xs = ys / aspect;
        Mat4 p;
        p.m[0][0] = xs; p.m[0][1] = 0; p.m[0][2] = 0; p.m[0][3] = 0;
        p.m[1][0] = 0; p.m[1][1] = ys; p.m[1][2] = 0; p.m[1][3] = 0;
        p.m[2][0] = 0; p.m[2][1] = 0; p.m[2][2] = zn / (zn - zf); p.m[2][3] = 1;
        p.m[3][0] = 0; p.m[3][1] = 0; p.m[3][2] = -zf * zn / (zn - zf); p.m[3][3] = 0;
        return p;
    }
    static Mat4 ortho(float w, float h, float zn, float zf) {
        Mat4 p;
        p.m[0][0] = 2.f / w; p.m[1][1] = 2.f / h; p.m[2][2] = 1.f / (zf - zn); p.m[3][2] = -zn / (zf - zn);
        return p;
    }
    Mat4 transposed() const {
        Mat4 r;
        for (int i = 0; i < 4; ++i)
            for (int j = 0; j < 4; ++j) r.m[i][j] = m[j][i];
        return r;
    }
};
Mat4 inverse(const Mat4& m);

struct AABB {
    Vec3 min{1e30f, 1e30f, 1e30f}, max{-1e30f, -1e30f, -1e30f};
    void add(const Vec3& p) { min = vmin(min, p); max = vmax(max, p); }
    bool valid() const { return min.x <= max.x; }
    Vec3 center() const { return (min + max) * 0.5f; }
    Vec3 extent() const { return (max - min) * 0.5f; }
};

// Frustum from a view-projection matrix (row-vector convention), planes ax+by+cz+d >= 0 inside.
struct Frustum {
    Vec4 planes[6];
    static Frustum from(const Mat4& vp, bool reversed_z);
    bool sphere_visible(const Vec3& c, float r) const {
        for (const auto& p : planes)
            if (p.x * c.x + p.y * c.y + p.z * c.z + p.w < -r) return false;
        return true;
    }
};

inline float clampf(float v, float a, float b) { return std::max(a, std::min(b, v)); }
inline float smooth_approach(float current, float target, float rate, float dt) {
    return target + (current - target) * std::exp(-rate * dt);
}
inline float wrap_angle(float a) {
    while (a > kPi) a -= 2 * kPi;
    while (a < -kPi) a += 2 * kPi;
    return a;
}

}  // namespace bm
