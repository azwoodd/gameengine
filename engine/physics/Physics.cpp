#include "Physics.hpp"

#include <Jolt/Jolt.h>

#include <Jolt/Core/Factory.h>
#include <Jolt/Core/JobSystemThreadPool.h>
#include <Jolt/Core/TempAllocator.h>
#include <Jolt/Physics/Body/BodyCreationSettings.h>
#include <Jolt/Physics/Collision/CastResult.h>
#include <Jolt/Physics/Collision/CollideShape.h>
#include <Jolt/Physics/Collision/CollisionCollectorImpl.h>
#include <Jolt/Physics/Collision/RayCast.h>
#include <Jolt/Physics/Collision/Shape/BoxShape.h>
#include <Jolt/Physics/Collision/Shape/CapsuleShape.h>
#include <Jolt/Physics/Collision/Shape/ConvexHullShape.h>
#include <Jolt/Physics/Collision/Shape/MeshShape.h>
#include <Jolt/Physics/Collision/Shape/RotatedTranslatedShape.h>
#include <Jolt/Physics/Collision/Shape/ScaledShape.h>
#include <Jolt/Physics/Collision/Shape/SphereShape.h>
#include <Jolt/Physics/Collision/ShapeCast.h>
#include <Jolt/Physics/PhysicsSettings.h>
#include <Jolt/Physics/PhysicsSystem.h>
#include <Jolt/RegisterTypes.h>

#include <algorithm>
#include <atomic>
#include <mutex>

namespace bm {

namespace {

std::mutex g_jolt_mutex;
int g_jolt_users = 0;

void jolt_acquire() {
    std::lock_guard lock(g_jolt_mutex);
    if (g_jolt_users++ == 0) {
        JPH::RegisterDefaultAllocator();
        JPH::Factory::sInstance = new JPH::Factory();
        JPH::RegisterTypes();
    }
}
void jolt_release() {
    std::lock_guard lock(g_jolt_mutex);
    if (--g_jolt_users == 0) {
        JPH::UnregisterTypes();
        delete JPH::Factory::sInstance;
        JPH::Factory::sInstance = nullptr;
    }
}

// Jolt's type registry must exist before any shape is built (shapes may be built by asset workers
// before the PhysicsWorld is created), so a process-wide guard keeps it alive.
struct JoltRegistry {
    JoltRegistry() { jolt_acquire(); }
    ~JoltRegistry() { jolt_release(); }
};
JoltRegistry& registry() {
    static JoltRegistry r;
    return r;
}

namespace bp {
constexpr JPH::BroadPhaseLayer kStatic(0);
constexpr JPH::BroadPhaseLayer kMoving(1);
constexpr unsigned kCount = 2;
}  // namespace bp

class BPLayers final : public JPH::BroadPhaseLayerInterface {
public:
    unsigned GetNumBroadPhaseLayers() const override { return bp::kCount; }
    JPH::BroadPhaseLayer GetBroadPhaseLayer(JPH::ObjectLayer l) const override {
        return l == layers::kStatic ? bp::kStatic : bp::kMoving;
    }
#if defined(JPH_EXTERNAL_PROFILE) || defined(JPH_PROFILE_ENABLED)
    const char* GetBroadPhaseLayerName(JPH::BroadPhaseLayer l) const override {
        return l == bp::kStatic ? "static" : "moving";
    }
#endif
};
class ObjVsBP final : public JPH::ObjectVsBroadPhaseLayerFilter {
public:
    bool ShouldCollide(JPH::ObjectLayer l, JPH::BroadPhaseLayer b) const override {
        if (l == layers::kStatic || l == layers::kKinematic) return b == bp::kMoving;
        return true;
    }
};
class ObjPairs final : public JPH::ObjectLayerPairFilter {
public:
    bool ShouldCollide(JPH::ObjectLayer a, JPH::ObjectLayer b) const override {
        auto fixed = [](JPH::ObjectLayer l) { return l == layers::kStatic || l == layers::kKinematic; };
        if (fixed(a) && fixed(b)) return false;
        if (a == layers::kSensor || b == layers::kSensor) return a == layers::kMoving || b == layers::kMoving;
        return true;
    }
};

class StaticOnlyLayer final : public JPH::ObjectLayerFilter {
public:
    explicit StaticOnlyLayer(bool dynamic) : dynamic_(dynamic) {}
    bool ShouldCollide(JPH::ObjectLayer l) const override {
        if (l == layers::kSensor) return false;
        return dynamic_ || l == layers::kStatic || l == layers::kKinematic;
    }
private:
    bool dynamic_;
};
class IgnoreBody final : public JPH::BodyFilter {
public:
    explicit IgnoreBody(std::uint32_t id) : id_(id) {}
    bool ShouldCollide(const JPH::BodyID& b) const override { return b.GetIndexAndSequenceNumber() != id_; }
private:
    std::uint32_t id_;
};
class IgnoreBodies final : public JPH::BodyFilter {
public:
    explicit IgnoreBodies(const std::vector<std::uint32_t>& ids) : ids_(ids) {}
    bool ShouldCollide(const JPH::BodyID& b) const override {
        return std::find(ids_.begin(), ids_.end(), b.GetIndexAndSequenceNumber()) == ids_.end();
    }
private:
    const std::vector<std::uint32_t>& ids_;
};

JPH::RVec3 to_j(const DVec3& v) { return JPH::RVec3(v.x, v.y, v.z); }
JPH::Quat to_j(const Quat& q) { return JPH::Quat(q.x, q.y, q.z, q.w).Normalized(); }

}  // namespace

const JPH::Shape* ShapeRef::get() const {
    return holder ? static_cast<JPH::Ref<JPH::Shape>*>(holder.get())->GetPtr() : nullptr;
}

static ShapeRef wrap(JPH::Ref<JPH::Shape> s) {
    ShapeRef r;
    r.holder = std::shared_ptr<void>(new JPH::Ref<JPH::Shape>(std::move(s)), [](void* p) { delete static_cast<JPH::Ref<JPH::Shape>*>(p); });
    return r;
}

float surface_friction(Surface s) {
    switch (s) {
        case Surface::Asphalt: return 1.0f;
        case Surface::Concrete: return 0.9f;
        case Surface::Cobble: return 0.75f;
        case Surface::Grass: return 0.55f;
        case Surface::Soil: return 0.5f;
        case Surface::Wood: return 0.7f;
        case Surface::Metal: return 0.5f;
        case Surface::Brick: return 0.8f;
        case Surface::Glass:
        case Surface::Window: return 0.3f;
        case Surface::Stone: return 0.8f;
        case Surface::WaterEdge: return 0.6f;
        default: return 0.7f;
    }
}

struct PhysicsWorld::Impl {
    BPLayers bp_layers;
    ObjVsBP obj_vs_bp;
    ObjPairs obj_pairs;
    std::unique_ptr<JPH::TempAllocatorImpl> temp;
    std::unique_ptr<JPH::JobSystemThreadPool> jobs;
    std::unique_ptr<JPH::PhysicsSystem> system;
};

PhysicsWorld::PhysicsWorld() : d_(std::make_unique<Impl>()) { registry(); }
PhysicsWorld::~PhysicsWorld() {
    d_->system.reset();
    d_->jobs.reset();
    d_->temp.reset();
}

void PhysicsWorld::init(std::uint32_t max_bodies, int threads) {
    registry();
    d_->temp = std::make_unique<JPH::TempAllocatorImpl>(24u << 20);
    d_->jobs = std::make_unique<JPH::JobSystemThreadPool>(JPH::cMaxPhysicsJobs, JPH::cMaxPhysicsBarriers, threads);
    d_->system = std::make_unique<JPH::PhysicsSystem>();
    d_->system->Init(max_bodies, 0, max_bodies, 10240, d_->bp_layers, d_->obj_vs_bp, d_->obj_pairs);
    d_->system->SetGravity(JPH::Vec3(0, -9.81f, 0));
}

JPH::PhysicsSystem& PhysicsWorld::system() { return *d_->system; }
JPH::TempAllocator& PhysicsWorld::temp_allocator() { return *d_->temp; }

ShapeRef PhysicsWorld::build_shape(const CollisionData& c) {
    registry();
    JPH::ShapeSettings::ShapeResult result;
    if (c.kind == CollisionKind::Box) {
        JPH::Ref<JPH::ShapeSettings> box = new JPH::BoxShapeSettings(JPH::Vec3(c.half_extents.x, c.half_extents.y, c.half_extents.z),
                                                                     std::min({0.05f, c.half_extents.x * 0.5f, c.half_extents.y * 0.5f, c.half_extents.z * 0.5f}));
        if (length(c.center) > 1e-5f)
            result = JPH::RotatedTranslatedShapeSettings(JPH::Vec3(c.center.x, c.center.y, c.center.z), JPH::Quat::sIdentity(), box).Create();
        else
            result = box->Create();
    } else if (c.kind == CollisionKind::Convex) {
        JPH::Array<JPH::Vec3> pts;
        for (auto& v : c.vertices) pts.push_back(JPH::Vec3(v.x, v.y, v.z));
        result = JPH::ConvexHullShapeSettings(pts, 0.02f).Create();
    } else {
        JPH::VertexList verts;
        verts.reserve(c.vertices.size());
        for (auto& v : c.vertices) verts.push_back(JPH::Float3(v.x, v.y, v.z));
        JPH::IndexedTriangleList tris;
        tris.reserve(c.indices.size() / 3);
        for (size_t i = 0; i < c.indices.size(); i += 3) tris.push_back(JPH::IndexedTriangle(c.indices[i], c.indices[i + 1], c.indices[i + 2], 0));
        result = JPH::MeshShapeSettings(std::move(verts), std::move(tris)).Create();
    }
    if (result.HasError()) throw DataError(std::string("collision shape: ") + result.GetError().c_str());
    return wrap(result.Get());
}

ShapeRef PhysicsWorld::box_shape(Vec3 h) {
    registry();
    auto r = JPH::BoxShapeSettings(JPH::Vec3(h.x, h.y, h.z), std::min({0.05f, h.x * 0.5f, h.y * 0.5f, h.z * 0.5f})).Create();
    if (r.HasError()) throw DataError("box shape");
    return wrap(r.Get());
}

ShapeRef PhysicsWorld::scaled(const ShapeRef& s, float scale) {
    if (std::fabs(scale - 1.f) < 1e-6f) return s;
    return wrap(new JPH::ScaledShape(s.get(), JPH::Vec3::sReplicate(scale)));
}

static std::uint32_t add_body(PhysicsWorld::Impl& d, const ShapeRef& shape, const DVec3& pos, const Quat& rot, JPH::EMotionType motion,
                              JPH::ObjectLayer layer, float friction, float mass, std::uint64_t user) {
    JPH::BodyCreationSettings bs(shape.get(), to_j(pos), to_j(rot), motion, layer);
    bs.mFriction = friction;
    bs.mUserData = user;
    if (motion == JPH::EMotionType::Dynamic && mass > 0) {
        bs.mOverrideMassProperties = JPH::EOverrideMassProperties::CalculateInertia;
        bs.mMassPropertiesOverride.mMass = mass;
    }
    auto& bi = d.system->GetBodyInterface();
    JPH::BodyID id = bi.CreateAndAddBody(bs, motion == JPH::EMotionType::Static ? JPH::EActivation::DontActivate : JPH::EActivation::Activate);
    if (id.IsInvalid()) throw std::runtime_error("physics body limit reached");
    return id.GetIndexAndSequenceNumber();
}

std::uint32_t PhysicsWorld::add_static(const ShapeRef& shape, const DVec3& pos, const Quat& rot, float friction, std::uint64_t user) {
    ++static_bodies_;
    return add_body(*d_, shape, pos, rot, JPH::EMotionType::Static, layers::kStatic, friction, 0, user);
}
std::uint32_t PhysicsWorld::add_kinematic(const ShapeRef& shape, const DVec3& pos, const Quat& rot, float friction, std::uint64_t user) {
    return add_body(*d_, shape, pos, rot, JPH::EMotionType::Kinematic, layers::kKinematic, friction, 0, user);
}
std::uint32_t PhysicsWorld::add_dynamic(const ShapeRef& shape, const DVec3& pos, const Quat& rot, float mass, float friction, std::uint64_t user) {
    return add_body(*d_, shape, pos, rot, JPH::EMotionType::Dynamic, layers::kMoving, friction, mass, user);
}

void PhysicsWorld::remove(std::uint32_t body) {
    JPH::BodyID id(body);
    auto& bi = d_->system->GetBodyInterface();
    if (bi.GetMotionType(id) == JPH::EMotionType::Static && static_bodies_ > 0) --static_bodies_;
    bi.RemoveBody(id);
    bi.DestroyBody(id);
}

void PhysicsWorld::move_kinematic(std::uint32_t body, const DVec3& pos, const Quat& rot, float dt) {
    d_->system->GetBodyInterface().MoveKinematic(JPH::BodyID(body), to_j(pos), to_j(rot), dt);
}
void PhysicsWorld::set_transform(std::uint32_t body, const DVec3& pos, const Quat& rot) {
    d_->system->GetBodyInterface().SetPositionAndRotation(JPH::BodyID(body), to_j(pos), to_j(rot), JPH::EActivation::Activate);
}
bool PhysicsWorld::body_transform(std::uint32_t body, DVec3& pos, Quat& rot) const {
    JPH::RVec3 p;
    JPH::Quat q;
    d_->system->GetBodyInterface().GetPositionAndRotation(JPH::BodyID(body), p, q);
    pos = {p.GetX(), p.GetY(), p.GetZ()};
    rot = {q.GetX(), q.GetY(), q.GetZ(), q.GetW()};
    return true;
}
void PhysicsWorld::optimize_broadphase() { d_->system->OptimizeBroadPhase(); }
void PhysicsWorld::step(float dt) { d_->system->Update(dt, 1, d_->temp.get(), d_->jobs.get()); }
std::uint32_t PhysicsWorld::body_count() const { return d_->system->GetNumBodies(); }

bool PhysicsWorld::raycast(const DVec3& origin, const Vec3& dir, RayHit& hit, bool include_dynamic) const {
    JPH::RRayCast ray{to_j(origin), JPH::Vec3(dir.x, dir.y, dir.z)};
    JPH::RayCastResult r;
    StaticOnlyLayer filter(include_dynamic);
    if (!d_->system->GetNarrowPhaseQuery().CastRay(ray, r, {}, filter)) return false;
    JPH::RVec3 p = ray.GetPointOnRay(r.mFraction);
    hit.distance = r.mFraction * double(length(dir));
    hit.point = {p.GetX(), p.GetY(), p.GetZ()};
    hit.body = r.mBodyID.GetIndexAndSequenceNumber();
    JPH::BodyLockRead lock(d_->system->GetBodyLockInterface(), r.mBodyID);
    if (lock.Succeeded()) {
        JPH::Vec3 n = lock.GetBody().GetWorldSpaceSurfaceNormal(r.mSubShapeID2, p);
        hit.normal = {n.GetX(), n.GetY(), n.GetZ()};
        hit.user = lock.GetBody().GetUserData();
    }
    return true;
}

bool PhysicsWorld::raycast_static(const DVec3& origin, const Vec3& dir, RayHit& hit,
                                  const std::vector<std::uint32_t>& ignore) const {
    JPH::RRayCast ray{to_j(origin), JPH::Vec3(dir.x, dir.y, dir.z)};
    JPH::RayCastResult r;
    StaticOnlyLayer filter(false);
    IgnoreBodies bodies(ignore);
    if (!d_->system->GetNarrowPhaseQuery().CastRay(ray, r, {}, filter, bodies)) return false;
    JPH::RVec3 p = ray.GetPointOnRay(r.mFraction);
    hit.distance = r.mFraction * double(length(dir));
    hit.point = {p.GetX(), p.GetY(), p.GetZ()};
    hit.body = r.mBodyID.GetIndexAndSequenceNumber();
    return true;
}

float PhysicsWorld::sphere_cast(const DVec3& from, const Vec3& delta, float radius, std::uint32_t ignore) const {
    JPH::SphereShape sphere(radius);
    sphere.SetEmbedded();
    JPH::RShapeCast cast = JPH::RShapeCast::sFromWorldTransform(&sphere, JPH::Vec3::sReplicate(1), JPH::RMat44::sTranslation(to_j(from)),
                                                                JPH::Vec3(delta.x, delta.y, delta.z));
    JPH::ShapeCastSettings settings;
    settings.mBackFaceModeTriangles = JPH::EBackFaceMode::CollideWithBackFaces;
    JPH::ClosestHitCollisionCollector<JPH::CastShapeCollector> collector;
    StaticOnlyLayer filter(true);
    IgnoreBody body_filter(ignore);
    d_->system->GetNarrowPhaseQuery().CastShape(cast, settings, to_j(from), collector, {}, filter, body_filter);
    return collector.HadHit() ? collector.mHit.mFraction : 1.f;
}

bool PhysicsWorld::overlaps_capsule(const DVec3& center, float half_height, float radius, std::uint32_t ignore) const {
    JPH::CapsuleShape capsule(half_height, radius);
    capsule.SetEmbedded();
    JPH::CollideShapeSettings settings;
    JPH::AnyHitCollisionCollector<JPH::CollideShapeCollector> collector;
    StaticOnlyLayer filter(true);
    IgnoreBody body_filter(ignore);
    d_->system->GetNarrowPhaseQuery().CollideShape(&capsule, JPH::Vec3::sReplicate(1), JPH::RMat44::sTranslation(to_j(center)), settings,
                                                   to_j(center), collector, {}, filter, body_filter);
    return collector.HadHit();
}

bool PhysicsWorld::push_out(const DVec3& a, const DVec3& b, float radius, Vec3& out, std::uint64_t skip) const {
    const Vec3 line(b - a);
    const float size = length(line);
    const DVec3 mid = (a + b) * 0.5;
    JPH::CapsuleShape capsule(std::max(0.001f, size * 0.5f), radius);
    capsule.SetEmbedded();
    const JPH::Quat turn = size > 1e-5f ? JPH::Quat::sFromTo(JPH::Vec3::sAxisY(), JPH::Vec3(line.x, line.y, line.z) / size) : JPH::Quat::sIdentity();
    class Skip final : public JPH::BodyFilter {
    public:
        explicit Skip(std::uint64_t tag) : tag_(tag) {}
        bool ShouldCollideLocked(const JPH::Body& b) const override { return !tag_ || (b.GetUserData() >> 48) != (tag_ >> 48); }
    private:
        std::uint64_t tag_;
    };
    JPH::CollideShapeSettings settings;
    settings.mBackFaceMode = JPH::EBackFaceMode::IgnoreBackFaces;
    JPH::ClosestHitCollisionCollector<JPH::CollideShapeCollector> collector;  // the deepest, by its early-out fraction
    StaticOnlyLayer filter(true);
    Skip bodies(skip);
    d_->system->GetNarrowPhaseQuery().CollideShape(&capsule, JPH::Vec3::sReplicate(1), JPH::RMat44::sRotationTranslation(turn, to_j(mid)), settings,
                                                   to_j(mid), collector, {}, filter, bodies);
    if (!collector.HadHit() || collector.mHit.mPenetrationDepth <= 0) return false;
    const JPH::Vec3 way = -collector.mHit.mPenetrationAxis.NormalizedOr(JPH::Vec3::sAxisY()) * collector.mHit.mPenetrationDepth;
    out = {way.GetX(), way.GetY(), way.GetZ()};
    return true;
}

void PhysicsWorld::debug_draw(const DVec3& center, float radius, const LineSink& sink) const {
    JPH::BodyIDVector ids;
    d_->system->GetBodies(ids);
    int drawn = 0;
    const auto& lock_if = d_->system->GetBodyLockInterfaceNoLock();
    for (const auto& id : ids) {
        if (drawn > 3000) break;
        JPH::BodyLockRead lock(lock_if, id);
        if (!lock.Succeeded()) continue;
        JPH::AABox box = lock.GetBody().GetWorldSpaceBounds();
        JPH::Vec3 c = box.GetCenter();
        DVec3 bc{c.GetX(), c.GetY(), c.GetZ()};
        if (length(bc - center) > radius) continue;
        JPH::Vec3 mn = box.mMin, mx = box.mMax;
        DVec3 p[8];
        for (int i = 0; i < 8; ++i)
            p[i] = {i & 1 ? mx.GetX() : mn.GetX(), i & 2 ? mx.GetY() : mn.GetY(), i & 4 ? mx.GetZ() : mn.GetZ()};
        static const int e[12][2] = {{0, 1}, {2, 3}, {4, 5}, {6, 7}, {0, 2}, {1, 3}, {4, 6}, {5, 7}, {0, 4}, {1, 5}, {2, 6}, {3, 7}};
        std::uint32_t col = lock.GetBody().IsStatic() ? 0xff40c040u : 0xff4080ffu;
        for (auto& k : e) sink(p[k[0]], p[k[1]], col);
        ++drawn;
    }
}

}  // namespace bm
