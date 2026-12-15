// Jolt Physics integration: world lifecycle, shapes from COL1 payloads, static streaming bodies,
// kinematic/dynamic bodies and queries. Double-precision positions (JPH_DOUBLE_PRECISION).
#pragma once
#include "assets/Payloads.hpp"
#include "core/Math.hpp"

#include <functional>
#include <memory>
#include <vector>

namespace JPH {
class PhysicsSystem;
class BodyInterface;
class Shape;
class TempAllocator;
class JobSystem;
}  // namespace JPH

namespace bm {

namespace layers {
constexpr std::uint16_t kStatic = 0;      // streamed world geometry
constexpr std::uint16_t kMoving = 1;      // dynamic bodies, vehicles
constexpr std::uint16_t kKinematic = 2;   // doors
constexpr std::uint16_t kSensor = 3;
constexpr std::uint16_t kCount = 4;
}  // namespace layers

// Opaque, reference-counted Jolt shape (JPH::Ref<JPH::Shape> inside). Safe to build on worker threads.
struct ShapeRef {
    std::shared_ptr<void> holder;
    const JPH::Shape* get() const;
    explicit operator bool() const { return bool(holder); }
};

float surface_friction(Surface s);

struct RayHit {
    double distance = 0;
    DVec3 point;
    Vec3 normal;
    std::uint32_t body = 0xffffffff;
    std::uint64_t user = 0;
};

class PhysicsWorld {
public:
    PhysicsWorld();
    ~PhysicsWorld();
    void init(std::uint32_t max_bodies = 65536, int threads = 2);

    static ShapeRef build_shape(const CollisionData& c);  // thread-safe
    static ShapeRef box_shape(Vec3 half_extents);
    static ShapeRef scaled(const ShapeRef& s, float scale);

    // Static streamed body. Returns a body ID (JPH::BodyID index+sequence packed).
    std::uint32_t add_static(const ShapeRef& shape, const DVec3& pos, const Quat& rot, float friction, std::uint64_t user);
    std::uint32_t add_kinematic(const ShapeRef& shape, const DVec3& pos, const Quat& rot, float friction, std::uint64_t user);
    std::uint32_t add_dynamic(const ShapeRef& shape, const DVec3& pos, const Quat& rot, float mass, float friction, std::uint64_t user);
    void remove(std::uint32_t body);
    void move_kinematic(std::uint32_t body, const DVec3& pos, const Quat& rot, float dt);
    void set_transform(std::uint32_t body, const DVec3& pos, const Quat& rot);
    bool body_transform(std::uint32_t body, DVec3& pos, Quat& rot) const;
    // Rebuild the broad phase after bulk insertion (streaming batches).
    void optimize_broadphase();
    void step(float dt);

    bool raycast(const DVec3& origin, const Vec3& dir_times_length, RayHit& hit, bool include_dynamic = true) const;
    // V1.5 Studio: nearest static hit on a body that is not in `ignore`.
    bool raycast_static(const DVec3& origin, const Vec3& dir_times_length, RayHit& hit,
                        const std::vector<std::uint32_t>& ignore) const;
    // Sphere sweep; returns the fraction [0,1] of the sweep that is free.
    float sphere_cast(const DVec3& from, const Vec3& delta, float radius, std::uint32_t ignore_body = 0xffffffff) const;
    bool overlaps_capsule(const DVec3& center, float half_height, float radius, std::uint32_t ignore_body = 0xffffffff) const;

    // The way out for a short thick line from a to b that runs into any solid body: the deepest one first.
    // Bodies whose user data starts with `skip` (the top 16 bits) are left out.
    bool push_out(const DVec3& a, const DVec3& b, float radius, Vec3& out, std::uint64_t skip = 0) const;

    std::uint32_t body_count() const;
    std::uint32_t static_body_count() const { return static_bodies_; }
    JPH::PhysicsSystem& system();
    JPH::TempAllocator& temp_allocator();
    using LineSink = std::function<void(const DVec3& a, const DVec3& b, std::uint32_t abgr)>;
    // Wireframe of bodies within radius of `center` (bounded number of bodies).
    void debug_draw(const DVec3& center, float radius, const LineSink& sink) const;

    struct Impl;
private:
    std::unique_ptr<Impl> d_;
    std::uint32_t static_bodies_ = 0;
};

}  // namespace bm
