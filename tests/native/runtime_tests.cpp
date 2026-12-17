// Native runtime tests (no GPU): payload contracts, SHA-256, minimal Jolt shape from the golden
// fixture (G1), character physics at several tick rates (AC-04/AC-05), vehicle validation (AC-07/08),
// save recovery (AC-12/13), water triangulation and animation sanity.
#include "anim/CharacterAnim.hpp"
#include "anim/SkinnedMesh.hpp"
#include "app/RopeBody.hpp"
#include "app/LogCabin.hpp"
#include "forge/gameplay/RopeLine.hpp"
#include "gameplay/Character.hpp"
#include "gameplay/Interiors.hpp"
#include "gameplay/Save.hpp"
#include "gameplay/Traffic.hpp"
#include "gameplay/Pedestrians.hpp"
#include "core/Settings.hpp"
#include "gameplay/Vehicle.hpp"
#include "gameplay/Water.hpp"
#include "physics/Physics.hpp"
#include "world/Revision.hpp"

#include <Jolt/Jolt.h>

#include <Jolt/Physics/Collision/Shape/Shape.h>
#include <Jolt/Physics/PhysicsSystem.h>
#include <Jolt/Physics/Body/BodyInterface.h>

#include <nlohmann/json.hpp>

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <string>
#include <vector>

using namespace bm;

static int g_failures = 0, g_checks = 0;
#define CHECK(cond)                                                                    \
    do {                                                                               \
        ++g_checks;                                                                    \
        if (!(cond)) {                                                                 \
            ++g_failures;                                                              \
            std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);              \
        }                                                                              \
    } while (0)

template <class F>
static bool throws(F f) {
    try {
        f();
    } catch (const std::exception&) {
        return true;
    }
    return false;
}

static void test_log_cabin() {
    // Test both the camp kit and the larger landing variant. Face contact at
    // the seat is intentional, transverse cuts through another part are not.
    auto verify=[](const MeshData& m) {
        bool valid=!m.vertices.empty() && m.indices.size()%3==0;
        for (const auto& v:m.vertices) {
            const Vec3 n{v.nx,v.ny,v.nz},t{v.tx,v.ty,v.tz};
            valid=valid && std::isfinite(v.px+v.py+v.pz+v.u+v.v) &&
                std::abs(length(n)-1)<.001f && std::abs(length(t)-1)<.001f;
        }
        CHECK(valid);
        struct Face { Vec3 a,b,c,n,lo,hi; };
        std::vector<Face> tris;
        auto pos=[&](size_t i) {auto& v=m.vertices.at(m.indices.at(i));return Vec3{v.px,v.py,v.pz};};
        for (size_t i=0;i<m.indices.size();i+=3) {
            const auto a=pos(i),b=pos(i+1),c=pos(i+2);
            Face f{a,b,c,normalize(cross(b-a,c-a)),a,a};
            for(int j=0;j<3;++j) {
                f.lo[j]=std::min({a[j],b[j],c[j]});
                f.hi[j]=std::max({a[j],b[j],c[j]});
            }
            tris.push_back(f);
        }
        std::sort(tris.begin(),tris.end(),[](auto& a,auto& b){return a.lo.y<b.lo.y;});
        auto crosses=[](const Face& f,const Face& g) {
            auto edge=[&](Vec3 a,Vec3 b) {
                const float u=dot(g.n,a-g.a),v=dot(g.n,b-g.a);
                if (u*v>=0 || std::min(std::abs(u),std::abs(v))<.00002f) return false;
                const Vec3 p=a+(b-a)*(u/(u-v));
                auto inside=[&](Vec3 x,Vec3 y) {return dot(cross(y-x,p-x),g.n)>length(y-x)*.00002f;};
                return inside(g.a,g.b) && inside(g.b,g.c) && inside(g.c,g.a);
            };
            return edge(f.a,f.b)||edge(f.b,f.c)||edge(f.c,f.a);
        };
        int clashes=0;
        for(auto i=tris.begin();i!=tris.end();++i) for(auto j=i+1;j!=tris.end() && j->lo.y<=i->hi.y;++j) {
            if(i->hi.x<j->lo.x || i->lo.x>j->hi.x || i->hi.z<j->lo.z || i->lo.z>j->hi.z) continue;
            if(crosses(*i,*j)||crosses(*j,*i)) {
                if (++clashes<=3) std::printf("  crossing at %.3f %.3f %.3f and %.3f %.3f %.3f\n",
                    i->a.x,i->a.y,i->a.z,j->a.x,j->a.y,j->a.z);
            }
        }
        CHECK(clashes==0);
    };
    verify(cabin::Builder{}.build(1,false));
    verify(cabin::Builder{}.build(2,false));
    for (bool porch:{false,true}) {
        auto shell=cabin::Builder{}.build(3,porch);
        verify(shell);
        for(float angle:{0.f,-.78f,-1.62f}) {
            auto door=cabin::Builder{}.door();
            auto whole=shell;
            for(auto i:door.indices) whole.indices.push_back(unsigned(shell.vertices.size())+i);
            for(auto v:door.vertices) {
                auto p=Quat::yaw(angle).rotate({v.px,v.py,v.pz})+Vec3{-.5f,0,1.65f};
                v.px=p.x;v.py=p.y;v.pz=p.z;
                whole.vertices.push_back(v);
            }
            verify(whole);
        }
    }
}

static void test_sha256() {
    const char* abc = "abc";
    CHECK(to_hex(sha256(ByteSpan(reinterpret_cast<const std::uint8_t*>(abc), 3))) ==
          "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    CHECK(to_hex(sha256({})) == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    std::string m(1000, 'a');
    CHECK(to_hex(sha256(ByteSpan(reinterpret_cast<const std::uint8_t*>(m.data()), m.size()))) ==
          "41edece42d63e8d9bf515a9ba6932e1c20cbc9f5a5d134645adb5db1b9737ea3");
}

static void test_golden(const fs::path& root) {
    Bytes env = read_file(root / "fixtures/golden/wedge.mesh", 1 << 20);
    auto mesh = parse_mesh(unwrap_owpk(env));
    CHECK(mesh.vertices.size() == 4 && mesh.indices.size() == 12);
    // Corrupting any byte of the envelope or payload must be rejected.
    for (size_t off : {0u, 4u, 8u, 16u, 24u, 40u, 64u, 70u, 80u}) {
        Bytes bad = env;
        bad[off] ^= 1;
        CHECK(throws([&] { parse_mesh(unwrap_owpk(bad)); }));
    }
    for (const char* name : {"base.dds", "normal.dds", "orm.dds"}) {
        Bytes dds = read_file(root / "fixtures/golden/maps" / name, 1 << 20);
        auto img = parse_dds(dds);
        CHECK(img.width == 4 && img.height == 4 && img.mips.size() == 3);
        Bytes truncated(dds.begin(), dds.end() - 1);
        CHECK(throws([&] { parse_dds(truncated); }));
    }
    // G1: minimal Jolt shape from the golden geometry; bounds and support points agree with the mesh.
    CollisionData c;
    c.kind = CollisionKind::Mesh;
    for (auto& v : mesh.vertices) { c.vertices.push_back({v.px, v.py, v.pz}); c.bounds.add({v.px, v.py, v.pz}); }
    c.indices = mesh.indices;
    auto shape = PhysicsWorld::build_shape(c);
    JPH::AABox box = shape.get()->GetLocalBounds();
    CHECK(std::fabs(box.mMin.GetX() - c.bounds.min.x) < 1e-4f && std::fabs(box.mMax.GetY() - c.bounds.max.y) < 1e-4f &&
          std::fabs(box.mMax.GetZ() - c.bounds.max.z) < 1e-4f);
    CollisionData hull = c;
    hull.kind = CollisionKind::Convex;
    hull.indices.clear();
    auto convex = PhysicsWorld::build_shape(hull);
    // Convex hulls are re-centred on their centre of mass; compare in the original mesh frame.
    JPH::AABox hb = convex.get()->GetLocalBounds();
    hb.Translate(convex.get()->GetCenterOfMass());
    CHECK(std::fabs(hb.mMax.GetX() - c.bounds.max.x) < 0.03f && std::fabs(hb.mMin.GetZ() - c.bounds.min.z) < 0.03f);
}

// Wound round something by walking about it, the rope stays wound and outside of it, whatever that is.
static void test_rope_wound() {
    PhysicsWorld phys;
    phys.init(64, 1);
    struct Solid final : forge::play::FieldWorld {
        const PhysicsWorld& physics;
        explicit Solid(const PhysicsWorld& p) : physics(p) {}
        double ground(double, double) const override { return 0; }
        forge::play::Habitat habitat(double, double) const override { return {}; }
        bool push_out(const forge::DVec3& a, const forge::DVec3& b, double r, forge::DVec3& out) const override {
            Vec3 way;
            if (!physics.push_out({a.x, a.y, a.z}, {b.x, b.y, b.z}, float(r), way)) return false;
            out = {way.x, way.y, way.z};
            return true;
        }
    } world(phys);
    const ShapeRef shapes[] = {[] {
        CollisionData trunk;  // leaning and tapered
        trunk.kind = CollisionKind::Convex;
        for (int i = 0; i < 20; ++i) {
            const float r = i < 10 ? .24f : .18f, a = i * kPi / 5;
            trunk.vertices.push_back({r * std::cos(a) + (i < 10 ? -.04f : .04f), i < 10 ? -1.5f : 1.5f, r * std::sin(a)});
        }
        return PhysicsWorld::build_shape(trunk);
    }(), PhysicsWorld::box_shape({.06f, 1.5f, .05f}), PhysicsWorld::box_shape({.9f, 1.5f, .1f})};
    const double around[] = {1.35, .38, 3.9};
    for (int k = 0; k < 3; ++k) {
        const auto body = phys.add_static(shapes[k], {0, 1.5, 0}, {}, .7f, 0);
        forge::play::RopeLine line;
        RopeBody rope;
        const DVec3 chin{1.9, 1.2, .1};
        double deepest = 0, jump = 0, longest = 0, lost = 0;
        std::vector<DVec3> before;
        const int ticks = 60 * 14;
        for (int i = 0; i <= ticks; ++i) {
            const double a = .05 - i * (2.6 * 2 * kPi) / ticks;  // two and a half times about it
            const DVec3 hand{1.5 * std::cos(a), 1.05, 1.5 * std::sin(a)};
            line.follow(world, {chin.x, chin.y, chin.z}, {hand.x, hand.y, hand.z});
            std::vector<DVec3> way;
            for (const auto& p : line.path()) way.push_back({p.x, p.y, p.z});
            longest = std::max(longest, line.length());
            lost = std::max(lost, longest - line.length());
            rope.step(i / 60., chin, hand, line.length() + .15, 99, .0125, [](double, double) { return 0.; },
                      [&](const DVec3& p, const DVec3& q, double r, DVec3& out) {
                          Vec3 w;
                          if (!phys.push_out(p, q, float(r), w)) return false;
                          out = DVec3(w);
                          return true;
                      }, way);
            if (i < 30) continue;
            for (size_t j = 1; j < rope.drawn.size(); ++j) {
                Vec3 w;
                if (phys.push_out(rope.drawn[j - 1], rope.drawn[j], .0125f, w)) deepest = std::max(deepest, double(length(w)));
                jump = std::max(jump, length(rope.drawn[j] - rope.drawn[j - 1]));
            }
        }
        std::printf("    wound %d: %.2f m, %.0f degrees, deepest %.1f mm, lost %.2f m, longest piece %.2f m, pins %zu\n", k, line.length(),
                    line.turned() * 57.2958, deepest * 1000, lost, jump, line.pins.size());
        CHECK(line.turned() > 4 * kPi);
        CHECK(line.length() > 2 * around[k]);
        CHECK(deepest < .03);
        CHECK(jump < .5);
        phys.remove(body);
    }
}

// With nothing in the way the rope is as long as it is told to be, however quickly its end is carried off, and no
// part of it leaps.
static void test_rope_follows_the_hand() {
    RopeBody rope;
    const DVec3 chin{0, 1.35, 0};
    double longest = 0, fastest = 0, over = 0;
    std::vector<DVec3> before;
    DVec3 hand{.9, 1.0, .8};
    for (int i = 0; i < 60 * 9; ++i) {
        const double t = i / 60., pace = t < 1 ? 0 : t < 5 ? 1.8 : 3.4, turn = t * 1.15;  // round about, then away and back
        hand = hand + DVec3{-std::sin(turn), 0, std::cos(turn)} * (pace / 60);
        const double span = length(hand - chin), want = span + std::max(0., 3.6 - span) * .26 + .03;
        rope.step(t, chin, hand, want, 4., .0125, [](double, double) { return 0.; }, [](const DVec3&, const DVec3&, double, DVec3&) { return false; },
                  {chin, hand});
        double size = 0;
        for (size_t j = 1; j < rope.drawn.size(); ++j) size += length(rope.drawn[j] - rope.drawn[j - 1]);
        if (i > 30 && span < 3.9) {
            over = std::max(over, size - want), longest = std::max(longest, size);
            for (size_t j = 0; j < before.size() && j < rope.drawn.size(); ++j) fastest = std::max(fastest, length(rope.drawn[j] - before[j]) * 60);
        }
        before = rope.drawn;
    }
    // The horse trots up to the hand: there is suddenly a lot to spare, but it is caught on nothing.
    bool slipped = false;
    RopeBody near;
    before.clear();
    for (int i = 0; i < 60 * 4; ++i) {
        const double t = i / 60., gap = std::max(1.1, 3.4 - std::max(0., t - 1.2) * 5);
        const DVec3 to{gap * std::cos(.2), 1.0, gap * std::sin(.2)};
        const double span = length(to - chin), want = span + std::max(0., 3.6 - span) * .26 + .03;
        near.step(t, chin, to, want, 4., .0125, [](double, double) { return 0.; }, [](const DVec3&, const DVec3&, double, DVec3&) { return false; }, {chin, to});
        slipped |= near.slips;
        if (i > 30) for (size_t j = 0; j < before.size() && j < near.drawn.size(); ++j) fastest = std::max(fastest, length(near.drawn[j] - before[j]) * 60);
        before = near.drawn;
    }
    CHECK(!slipped);
    // Put somewhere else in one step, as a test or a respawn does: laid afresh there, not swept across.
    const DVec3 there{-1.4, 1.0, .9};
    near.step(4.0 + 1 / 60., chin, there, 2.2, 4., .0125, [](double, double) { return 0.; }, [](const DVec3&, const DVec3&, double, DVec3&) { return false; }, {chin, there});
    CHECK(near.laid);
    double after = 0;
    before = near.drawn;
    for (int i = 2; i < 40; ++i) {
        near.step(4.0 + i / 60., chin, there, 2.2, 4., .0125, [](double, double) { return 0.; }, [](const DVec3&, const DVec3&, double, DVec3&) { return false; }, {chin, there});
        CHECK(!near.laid);
        for (size_t j = 0; j < before.size() && j < near.drawn.size(); ++j) after = std::max(after, length(near.drawn[j] - before[j]) * 60);
        before = near.drawn;
    }
    std::printf("    put somewhere else: fastest afterwards %.1f m/s\n", after);
    CHECK(after < 9);
    std::printf("    in the open: longest %.2f m, at most %.2f m over, fastest %.1f m/s\n", longest, over, fastest);
    CHECK(over < .25);
    CHECK(fastest < 9);
}

// A rope asks the physics world what is solid, so it needs to know nothing about what it meets.
static void test_rope_body() {
    PhysicsWorld phys;
    phys.init(64, 1);
    const ShapeRef shapes[] = {[] {
        CollisionData trunk;  // leaning and tapered
        trunk.kind = CollisionKind::Convex;
        for (int i = 0; i < 20; ++i) {
            const float r = i < 10 ? .24f : .18f, a = i * kPi / 5;
            trunk.vertices.push_back({r * std::cos(a) + (i < 10 ? -.04f : .04f), i < 10 ? -1.5f : 1.5f, r * std::sin(a)});
        }
        return PhysicsWorld::build_shape(trunk);
    }(), PhysicsWorld::box_shape({.2f, 1.5f, .2f}), [] {
        CollisionData hull;  // a lump of nothing in particular
        hull.kind = CollisionKind::Convex;
        for (int i = 0; i < 24; ++i) hull.vertices.push_back({.24f * std::cos(i * 2.4f), i / 12.f - 1, .2f * std::sin(i * 2.4f)});
        return PhysicsWorld::build_shape(hull);
    }()};
    auto flat = [](double, double) { return 0.; };
    auto solid = [&](const DVec3& a, const DVec3& b, double r, DVec3& out) {
        Vec3 way;
        if (!phys.push_out(a, b, float(r), way)) return false;
        out = DVec3(way);
        return true;
    };
    auto longest = [](const RopeBody& rope) {
        double size = 0;
        for (size_t i = 1; i < rope.p.size(); ++i) size += length(rope.p[i] - rope.p[i - 1]);
        return size;
    };
    for (const auto& shape : shapes) for (double turn : {0., .4, 1.1}) {
        const auto body = phys.add_static(shape, {0, 1.5, 0}, Quat::yaw(float(turn)), .7f, 0);
        RopeBody rope;
        // Carried past a post from one side to the other: it catches on the post and stays outside of it.
        for (int i = 0; i <= 240; ++i)
            rope.step(i / 60., {-1.2, 1.2, .5}, {1.2, 1.1, .9 - i * .006}, 2.9, 3.8, .0125, flat, solid);
        double deepest = 0, low = 9;
        for (size_t i = 1; i < rope.p.size(); ++i) {
            Vec3 way;
            if (phys.push_out(rope.p[i - 1], rope.p[i], .0125f, way)) deepest = std::max(deepest, double(length(way)));
            low = std::min(low, rope.p[i].y);
        }
        CHECK(deepest < .02);
        CHECK(low > 0);
        CHECK(longest(rope) < 3.9);
        phys.remove(body);
    }
    // With nothing there it hangs as one curve, still and no longer than it is.
    RopeBody rope;
    for (int i = 0; i <= 300; ++i) rope.step(i / 60., {-1, 1.6, 0}, {1, 1.6, 0}, 2.5, 3, .0125, flat, solid);
    const auto before = rope.p;
    for (int i = 301; i <= 330; ++i) rope.step(i / 60., {-1, 1.6, 0}, {1, 1.6, 0}, 2.5, 3, .0125, flat, solid);
    double moved = 0, low = 9;
    for (size_t i = 0; i < rope.p.size(); ++i) moved = std::max(moved, length(rope.p[i] - before[i])), low = std::min(low, rope.p[i].y);
    CHECK(moved < .01);
    CHECK(low > .75 && low < 1.1);
    CHECK(std::fabs(longest(rope) - 2.5) < .08);
    // Spare rope lies on the ground instead of under it.
    RopeBody slack;
    for (int i = 0; i <= 200; ++i) slack.step(i / 60., {-.6, .9, 0}, {.6, .9, 0}, 3.4, 3.4, .0125, flat, solid);
    low = 9;
    for (const auto& p : slack.p) low = std::min(low, p.y);
    CHECK(low >= .012 && low < .03);
    // Two segments that cross at a known distance.
    double s, t;
    CHECK(std::fabs(length(segment_gap({-1, 0, 0}, {1, 0, 0}, {0, 1, -1}, {0, 1, 3}, s, t)) - 1) < 1e-9 && std::fabs(s - .5) < 1e-9 && std::fabs(t - .25) < 1e-9);
    CHECK(std::fabs(length(segment_gap({0, 0, 0}, {1, 0, 0}, {3, 0, 0}, {4, 0, 0}, s, t)) - 2) < 1e-9);
    // Limbs come from the skin alone: an upright leg 80 cm long and 10 cm thick.
    SkinnedMesh leg;
    for (int i = 0; i < 17; ++i) for (int k = 0; k < 8; ++k) {
        MeshVertex v{};
        v.px = 1 + .1f * std::cos(k * kPi / 4), v.py = i * .05f, v.pz = .1f * std::sin(k * kPi / 4);
        leg.base.vertices.push_back(v);
        leg.joints.push_back({3, 0, 0, 0});
        leg.weights.push_back({1, 0, 0, 0});
    }
    const auto limbs = fit_limbs(leg);
    CHECK(limbs.size() == 1 && limbs[0].joint == 3);
    CHECK(std::fabs(limbs[0].ra - .1f) < .01f && std::fabs(limbs[0].rb - .1f) < .01f);
    CHECK(std::fabs(std::fabs(limbs[0].a.y - limbs[0].b.y) - .6f) < .12f && std::fabs(limbs[0].a.x - 1) < .01f);
}

static void test_triangulation() {
    std::vector<std::array<double, 2>> square = {{0, 0}, {10, 0}, {10, 10}, {0, 10}};
    CHECK(triangulate_polygon(square).size() == 6);
    std::vector<std::array<double, 2>> l = {{0, 0}, {4, 0}, {4, 1}, {1, 1}, {1, 4}, {0, 4}};  // concave
    CHECK(triangulate_polygon(l).size() == 12);
    WaterBody w;
    w.polygon = l;
    w.min_x = 0; w.max_x = 4; w.min_z = 0; w.max_z = 4;
    CHECK(w.contains(0.5, 3.0) && !w.contains(3.0, 3.0));
}

static void test_vehicle_defs(const fs::path& root) {
    std::string good = read_text(root / "data/vehicles/hatchback.json", 1 << 20);
    auto d = parse_vehicle(good);
    CHECK(d.wheels.size() == 4 && d.mass_kg == 1250);
    auto bad = [&](const std::string& from, const std::string& to) {
        std::string t = good;
        auto p = t.find(from);
        if (p == std::string::npos) return false;
        t.replace(p, from.size(), to);
        return throws([&] { parse_vehicle(t); });
    };
    CHECK(bad("\"mass_kg\": 1250", "\"mass_kg\": -5"));
    CHECK(bad("\"mass_kg\": 1250", "\"mass_kg\": 0"));
    CHECK(bad("\"max_torque_nm\": 260", "\"max_torque_nm\": 1e999"));
    CHECK(bad("\"min_length\": 0.26, \"max_length\": 0.46", "\"min_length\": 0.5, \"max_length\": 0.46"));
    CHECK(bad("{\"position\": [-0.76, 0.67, 1.25], \"handbrake\": true},", ""));  // odd wheel count
    CHECK(bad("\"anti_roll_stiffness\": 2500", "\"anti_roll_stiffness\": -1"));
    CHECK(bad("\"anti_roll_stiffness\": 2500", "\"anti_roll_stiffness\": 15000"));  // unstable in Jolt
    CHECK(bad("\"wading_depth\": 0.5", "\"wading_depth\": 0"));
    CHECK(throws([] { parse_vehicle("{not json"); }));
    // ADR-015 visual section: optional; one UUID per wheel.
    const std::string uuid = "\"0b8e4a1c-2f3d-4e5f-8a9b-1c2d3e4f5a6b\"";
    std::string with_visual = good;
    with_visual.insert(with_visual.rfind('}'), ", \"visual\": {\"body\": " + uuid + ", \"wheels\": [" + uuid + ", " + uuid + ", " + uuid +
                                                  ", " + uuid + "], \"hide_driver\": true}");
    auto dv = parse_vehicle(with_visual);
    CHECK(dv.visual_body.size() == 36 && dv.visual_wheels.size() == 4 && dv.hide_driver);
    std::string short_list = good;
    short_list.insert(short_list.rfind('}'), ", \"visual\": {\"wheels\": [" + uuid + "]}");
    CHECK(throws([&] { parse_vehicle(short_list); }));
    CHECK(d.visual_body.empty() && d.visual_wheels.empty());  // placeholder by default
}

// Flat ground + a 0.3 m step + a ledge for character tests.
static void build_test_ground(PhysicsWorld& phys) {
    phys.add_static(PhysicsWorld::box_shape({50, 0.5f, 50}), {0, -0.5, 0}, {}, 0.8f, 0);
    phys.add_static(PhysicsWorld::box_shape({2, 0.15f, 2}), {0, 0.15, -10}, {}, 0.8f, 0);   // step 0.3 m
    phys.add_static(PhysicsWorld::box_shape({3, 1.0f, 3}), {20, 1.0, 0}, {}, 0.8f, 0);      // 2 m ledge
    phys.optimize_broadphase();
}

struct RunResult {
    int land_tick = -1, fall_tick = -1;
    double max_y = 0, final_y = 0, final_z = 0;
};

static RunResult run_jump(double render_fps) {
    PhysicsWorld phys;
    phys.init(1024, 1);
    build_test_ground(phys);
    Character ch(phys);
    ch.spawn({0, 0.02, 0}, 0);
    WaterSystem water;
    RunResult r;
    const double tick = 1.0 / 60.0;
    double acc = 0, t = 0;
    int ticks = 0;
    bool jumped = false;
    while (ticks < 240) {
        acc += 1.0 / render_fps;
        while (acc >= tick) {
            InputState in;
            if (!jumped && ticks == 30) { in.jump = true; jumped = true; }
            ch.tick(float(tick), in, 0, water, true);
            phys.step(float(tick));
            acc -= tick;
            t += tick;
            ++ticks;
            r.max_y = std::max(r.max_y, ch.position().y);
            if (r.fall_tick < 0 && ch.state() == MoveState::Fall) r.fall_tick = ticks;
            if (r.land_tick < 0 && ch.state() == MoveState::Land) r.land_tick = ticks;
        }
    }
    r.final_y = ch.position().y;
    return r;
}

static void test_character() {
    // AC-05: identical fixed-tick behaviour at 30/60/144 rendered FPS.
    RunResult a = run_jump(30), b = run_jump(60), c = run_jump(144);
    std::printf("  jump: max %.3f m, fall tick %d, land tick %d (30/60/144: %d %d %d)\n", b.max_y, b.fall_tick, b.land_tick, a.land_tick,
                b.land_tick, c.land_tick);
    CHECK(b.max_y > 1.0 && b.max_y < 1.6);
    CHECK(b.land_tick > 30 && b.fall_tick > 30);
    CHECK(std::abs(a.land_tick - b.land_tick) <= 1 && std::abs(c.land_tick - b.land_tick) <= 1);
    CHECK(std::fabs(b.final_y) < 0.05);

    // Walk forward onto the 0.3 m step (stairs) and off the 2 m ledge (AC-04).
    PhysicsWorld phys;
    phys.init(1024, 1);
    build_test_ground(phys);
    Character ch(phys);
    ch.spawn({0, 0.02, -5}, 0);
    WaterSystem water;
    double top = 0;
    for (int i = 0; i < 180; ++i) {
        InputState in;
        in.move_y = 1;  // north (-Z) with camera yaw 0
        ch.tick(1.f / 60, in, 0, water, true);
        phys.step(1.f / 60);
        top = std::max(top, ch.position().y);
    }
    CHECK(top > 0.25);  // stepped up
    ch.teleport({20, 2.02, 2.0});
    bool fell = false, landed = false;
    for (int i = 0; i < 240; ++i) {
        InputState in;
        in.move_y = -1;  // walk south off the ledge
        ch.tick(1.f / 60, in, 0, water, true);
        phys.step(1.f / 60);
        fell |= ch.state() == MoveState::Fall;
        landed |= fell && ch.state() == MoveState::Land;
    }
    CHECK(fell && landed && ch.position().y < 0.1);

    // AC-06: with collision not ready the character neither falls nor moves horizontally.
    ch.teleport({0, 5, 0});
    DVec3 before = ch.position();
    for (int i = 0; i < 60; ++i) {
        InputState in;
        in.move_y = 1;
        ch.tick(1.f / 60, in, 0, water, false);
        phys.step(1.f / 60);
    }
    CHECK(length(ch.position() - before) < 0.01);
}

// Gaits of an ordinary adult (research/worldforge/MOVEMENT_REALISM_2026-12-15.md): speeds reached, how fast they are
// reached and lost, the breath a sprint costs, wider turns at speed, and slower going up a grade.
struct GaitRun {
    PhysicsWorld phys;
    WaterSystem water;
    std::unique_ptr<Character> ch;
    explicit GaitRun(float grade = 0) {
        phys.init(1024, 1);
        if (grade == 0) phys.add_static(PhysicsWorld::box_shape({400, 0.5f, 400}), {0, -0.5, 0}, {}, 0.8f, 0);
        else phys.add_static(PhysicsWorld::box_shape({20, 0.5f, 400}), {0, -0.5, 0}, Quat::axis_angle({1, 0, 0}, std::atan(grade)), 0.8f, 0);
        phys.optimize_broadphase();
        ch = std::make_unique<Character>(phys);
        ch->spawn({0, grade == 0 ? 0.02 : 0.6, 0}, 0);
        for (int i = 0; i < 30; ++i) step({});
    }
    void step(const InputState& in) {
        ch->tick(1.f / 60, in, 0, water, true);
        phys.step(1.f / 60);
    }
    // Seconds to first reach `share` of `speed`, holding `in`, or -1 within `limit` seconds.
    float reach(const InputState& in, float speed, float share, float limit) {
        for (int i = 0; i < int(limit * 60); ++i) {
            step(in);
            if (ch->horizontal_speed() >= share * speed) return (i + 1) / 60.f;
        }
        return -1;
    }
};

static void test_character_gaits() {
    InputState walk, jog, sprint, idle;
    walk.move_y = jog.move_y = sprint.move_y = 1;
    jog.sprint = sprint.sprint = sprint.dash = true;
    const CharacterConfig cfg;
    {
        GaitRun g;
        const float t = g.reach(walk, cfg.walk_speed, .95f, 3);
        for (int i = 0; i < 120; ++i) g.step(walk);
        std::printf("  walk %.2f m/s, 95%% in %.2f s, state %s\n", g.ch->horizontal_speed(), t, move_state_name(g.ch->state()));
        CHECK(t > 0 && t < .6f);
        CHECK(std::abs(g.ch->horizontal_speed() - cfg.walk_speed) < .03f && g.ch->state() == MoveState::Walk);
        DVec3 at = g.ch->position();
        for (int i = 0; i < 90; ++i) g.step(idle);
        std::printf("  walk stop in %.2f m\n", length(g.ch->position() - at));
        CHECK(length(g.ch->position() - at) < .4 && g.ch->horizontal_speed() < .05f);
    }
    {
        GaitRun g;
        const float t = g.reach(jog, cfg.run_speed, .95f, 3);
        for (int i = 0; i < 120; ++i) g.step(jog);
        std::printf("  jog %.2f m/s, 95%% in %.2f s, state %s\n", g.ch->horizontal_speed(), t, move_state_name(g.ch->state()));
        CHECK(t > .3f && t < 1.2f);
        CHECK(std::abs(g.ch->horizontal_speed() - cfg.run_speed) < .05f && g.ch->state() == MoveState::Run);
    }
    {
        GaitRun g;
        const float t = g.reach(sprint, cfg.sprint_speed, .95f, 5);
        std::printf("  sprint 95%% of %.1f m/s in %.2f s\n", cfg.sprint_speed, t);
        CHECK(t > 1.5f && t < 3.5f);  // no one is at full speed in one stride
        // A hard stop from flat out takes about a second and a few metres.
        DVec3 at = g.ch->position();
        int ticks = 0;
        while (g.ch->horizontal_speed() > .05f && ticks < 300) g.step(idle), ++ticks;
        std::printf("  sprint stop in %.2f s over %.2f m\n", ticks / 60.f, length(g.ch->position() - at));
        CHECK(ticks / 60.f > .6f && ticks / 60.f < 1.4f && length(g.ch->position() - at) < 4.5);
    }
    {
        // The breath runs out after about 18 s flat out; the runner drops to a jog and cannot sprint until rested.
        GaitRun g;
        float spent = -1;
        for (int i = 0; i < 40 * 60 && spent < 0; ++i) {
            g.step(sprint);
            if (i > 120 && g.ch->horizontal_speed() < cfg.run_speed + .2f) spent = i / 60.f;
        }
        for (int i = 0; i < 120; ++i) g.step(sprint);
        std::printf("  sprint held: down to a jog after %.1f s, now %.2f m/s, wind %.2f\n", spent, g.ch->horizontal_speed(), g.ch->wind());
        CHECK(spent > 14 && spent < 24);
        CHECK(g.ch->horizontal_speed() < cfg.run_speed + .1f);
        for (int i = 0; i < 25 * 60; ++i) g.step(idle);
        std::printf("  after 25 s at rest: wind %.2f\n", g.ch->wind());
        CHECK(g.ch->wind() > .55f);
    }
    {
        // A quarter turn: on the spot at a walk, a curve flat out.
        auto turn = [](const InputState& go, float settle) {
            GaitRun g;
            for (int i = 0; i < int(settle * 60); ++i) g.step(go);
            InputState side = go;
            side.move_y = 0, side.move_x = 1;
            for (int i = 0; i < 15; ++i) g.step(side);
            const Vec3 v = g.ch->velocity();
            return std::atan2(v.x, -v.z) * 57.2958f;  // degrees from north towards east
        };
        const float slow = turn(walk, 1.5f), fast = turn(sprint, 4.f);
        std::printf("  heading after 0.25 s of a quarter turn: walking %.0f deg, flat out %.0f deg\n", slow, fast);
        CHECK(slow > 75);
        CHECK(fast > 8 && fast < 45);
    }
    {
        // Up and down a 10% grade at a walk: Tobler gives about 0.70 and 1.0 of the level speed.
        GaitRun up(.1f);
        for (int i = 0; i < 300; ++i) up.step(walk);
        InputState back = walk;
        back.move_y = -1;
        GaitRun down(.1f);
        for (int i = 0; i < 300; ++i) down.step(back);
        std::printf("  10%% grade at a walk: up %.2f m/s (grade %.3f), down %.2f m/s (grade %.3f)\n", up.ch->horizontal_speed(),
                    up.ch->grade(), down.ch->horizontal_speed(), down.ch->grade());
        CHECK(std::abs(up.ch->grade() - .1f) < .01f && std::abs(down.ch->grade() + .1f) < .01f);
        CHECK(std::abs(up.ch->horizontal_speed() - .70f * cfg.walk_speed) < .06f);
        CHECK(std::abs(down.ch->horizontal_speed() - cfg.walk_speed) < .06f);
    }
}

static void test_vehicle(const fs::path& root) {
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({200, 0.5f, 200}), {0, -0.5, 0}, {}, 1.0f, 0);
    phys.optimize_broadphase();
    auto run = [&](float mass, float torque) {
        std::string t = read_text(root / "data/vehicles/hatchback.json", 1 << 20);
        auto d = parse_vehicle(t);
        d.mass_kg = mass;
        d.max_torque_nm = torque;
        Vehicle v(phys);
        v.create(d, {0, 0.6, 0}, 0);
        for (int i = 0; i < 60; ++i) phys.step(1.f / 60);  // settle
        for (int i = 0; i < 300; ++i) {
            v.drive(1, 0, 0, false);
            phys.step(1.f / 60);
        }
        float speed = v.forward_speed();
        DVec3 p;
        Quat q;
        v.transform(p, q);
        return std::pair<float, double>(speed, p.z);
    };
    auto base = run(1250, 260);
    auto heavy = run(2500, 260);
    std::printf("  car: 5 s full throttle %.1f km/h (heavy %.1f km/h), moved z %.1f m\n", base.first * 3.6f, heavy.first * 3.6f, base.second);
    CHECK(base.first > 8.f);         // accelerates forward
    CHECK(base.second < -10.0);      // forward is north (-Z)
    CHECK(heavy.first < base.first); // AC-07: data-driven mass changes behaviour without recompilation
}

static void test_save(const fs::path& tmp) {
    fs::create_directories(tmp);
    fs::path slot = tmp / "slot.json";
    fs::remove(slot);
    fs::remove(fs::path(slot.string() + ".bak"));
    SaveGame s;
    s.world = "b0682fd8-4ac7-4461-a097-a3cda8af455f";
    s.world_revision = std::string(64, 'a');
    s.player = "5b0b6d3e-7a52-4c55-9a0f-000000000001";
    s.position = {1, 2, 3};
    s.spawn = {0, 0, 0};
    s.time_seconds = 100;
    s.doors = {{"c3f17fdb-d51c-4dd2-8500-000000000016", true}};
    std::string err;
    CHECK(write_save(slot, s, err));
    SaveGame s2 = s;
    s2.position = {9, 9, 9};
    CHECK(!write_save(slot, s2, err, SaveFault::ShortWrite));  // AC-12
    CHECK(!write_save(slot, s2, err, SaveFault::FailBeforeReplace));
    auto back = read_save(slot, err);
    CHECK(back && back->position.x == 1 && back->doors.size() == 1 && back->doors[0].second);
    CHECK(write_save(slot, s2, err));
    // Corrupt the primary: the previous complete slot is recovered from the backup (AC-12).
    { std::ofstream(slot, std::ios::binary) << "{\"version\": 1, garbage"; }
    bool used_backup = false;
    back = read_save(slot, err, &used_backup);
    CHECK(back && used_backup && back->position.x == 1);
    // AC-13: incompatible major version and malformed records are rejected before use.
    std::string text = save_to_json(s);
    std::string v2 = text;
    v2.replace(v2.find("\"version\": 1"), 12, "\"version\": 2");
    CHECK(!save_from_json(v2, err) && err.find("incompatible") != std::string::npos);
    std::string extra = text;
    extra.insert(1, "\"cheat\": true, ");
    CHECK(!save_from_json(extra, err));
    std::string nan = text;
    nan.replace(nan.find("\"time_seconds\": 100"), 19, "\"time_seconds\": -1");
    CHECK(!save_from_json(nan, err));
}


// AC-10 / AC-18: rooms A [0,8] and B [8,16] (shell-local x), entrance outside->A at x=0, door portal A<->B
// at x=8 bound to a door, window B->outside at x=16 (see, no walk) closing a cycle outside->A->B->outside.
static Revision make_interior_revision() {
    Revision rev;
    rev.version = 3;
    rev.cell_m = 125;
    rev.materials.push_back({});
    AssetDef a;
    a.id = "00000000-0000-0000-0000-0000000000a1";
    a.mesh = std::string(64, '0');
    a.materials = {0};
    rev.assets.push_back(a);
    Placement shell, door, prop_a, prop_b;
    door.position = {8, 0, -4};
    prop_a.position = {4, 0.5, -4};
    prop_b.position = {12, 0.5, -4};
    rev.placements = {shell, door, prop_a, prop_b};
    Interior in;
    in.id = "i";
    in.shell = 0;
    in.rooms = {{"A", AABB{{0, 0, -8}, {8, 3, 0}}}, {"B", AABB{{8, 0, -8}, {16, 3, 0}}}};
    auto quad = [](float x, float z0, float z1, float y0, float y1) {
        return std::vector<Vec3>{{x, y0, z0}, {x, y0, z1}, {x, y1, z1}, {x, y1, z0}};
    };
    in.portals.push_back({"entrance", -1, 0, quad(0, -5, -3, 0, 2.2f), true, true, ""});
    in.portals.push_back({"door", 0, 1, quad(8, -5, -3, 0, 2.2f), true, true, "d"});
    in.portals.push_back({"window", 1, -1, quad(16, -6, -2, 1, 2.5f), true, false, ""});
    rev.interiors.push_back(in);
    DoorDef d;
    d.id = "d";
    d.placement = 1;
    d.portal = "door";
    rev.doors.push_back(d);
    return rev;
}

static Camera look(const DVec3& pos, const Vec3& fwd) {
    Camera c;
    c.position = pos;
    c.forward = normalize(fwd);
    c.view = Mat4::look_to({0, 0, 0}, c.forward, {0, 1, 0});
    c.proj = Mat4::perspective_reversed(c.fov_y, 16.f / 9.f, c.near_m, c.far_m);
    c.view_proj = c.view * c.proj;
    c.frustum = Frustum::from(c.view_proj, true);
    return c;
}

static void test_portals() {
    Revision rev = make_interior_revision();
    Interiors in;
    in.set_revision(&rev, nullptr);
    CHECK(in.classify({4, 1.5, -4}) == std::make_pair(0, 0));
    CHECK(in.classify({12, 1.5, -4}) == std::make_pair(0, 1));
    CHECK(in.classify({-5, 1.5, -4}).first == -1);
    CHECK(in.room_member_count(0, 0) == 1 && in.room_member_count(0, 1) == 1);  // door panel excluded
    // Inside A looking at the closed door: B hidden; exterior behind the camera is not visible.
    in.update_visibility(look({4, 1.5, -4}, {1, 0, 0}));
    CHECK(in.room_visible(0, 0) && !in.room_visible(0, 1));
    CHECK(!in.exterior_visible());
    // Opening the door changes only that visibility edge.
    in.toggle_door("d");
    in.door("d")->angle = 90;  // as if animated
    in.update_visibility(look({4, 1.5, -4}, {1, 0, 0}));
    CHECK(in.room_visible(0, 1));
    CHECK(in.exterior_visible());  // through the door and B's window (cycle reaches outside)
    CHECK(in.room_member_count(0, 1) == 1);  // contents untouched
    // Outside looking at B's window with the door closed: B visible (window), A visible only via the
    // entrance route, which is in view (conservative, multiple routes).
    in.toggle_door("d");
    in.door("d")->angle = 0;
    in.update_visibility(look({24, 1.8, -4}, {-1, 0, 0}));
    CHECK(in.room_visible(0, 1));
    // Looking away from the building: nothing inside is visible.
    in.update_visibility(look({24, 1.8, -4}, {1, 0, 0}));
    CHECK(!in.room_visible(0, 0) && !in.room_visible(0, 1));
    // Windows never allow traversal; the door portal does only when open.
    CHECK(!in.portal_walkable(0, 2) && in.portal_see_through(0, 2));
    CHECK(!in.portal_walkable(0, 1));
    // Camera between rooms (inside the shell, in no room): conservative, everything visible.
    rev.interiors[0].rooms[1].bounds.min.x = 8.5f;
    Interiors gap;
    gap.set_revision(&rev, nullptr);
    gap.update_visibility(look({8.2, 1.5, -4}, {1, 0, 0}));
    CHECK(gap.room_visible(0, 0) && gap.room_visible(0, 1) && gap.exterior_visible());
}


// B08: settings round trip, malformed input, unsupported version, clamping.
static void test_settings(const fs::path& tmp) {
    fs::create_directories(tmp);
    fs::path f = tmp / "settings.json";
    UserSettings s;
    s.mouse_sensitivity = 0.004f;
    s.invert_y = true;
    s.fov_deg = 72;
    s.backend = "vulkan";
    std::string err, warn;
    CHECK(save_settings(f, s, err));
    UserSettings back;
    CHECK(load_settings(f, back, warn) && warn.empty());
    CHECK(back.mouse_sensitivity == 0.004f && back.invert_y && back.fov_deg == 72 && back.backend == "vulkan");
    bool ok = false;
    warn.clear();
    UserSettings bad = parse_settings_text("{not json", warn, ok);
    CHECK(!ok && !warn.empty() && bad.fov_deg == UserSettings{}.fov_deg);
    warn.clear();
    bad = parse_settings_text("{\"version\": 2, \"invert_y\": true}", warn, ok);
    CHECK(!ok && !bad.invert_y);
    warn.clear();
    bad = parse_settings_text("{\"version\": 1, \"fov_deg\": 1000, \"invert_y\": \"yes\", \"backend\": \"opengl\", \"width\": 10}", warn, ok);
    CHECK(ok && bad.fov_deg == 100.f && !bad.invert_y && bad.backend.empty() && bad.width == 640 && !warn.empty());
    UserSettings missing;
    warn.clear();
    CHECK(!load_settings(tmp / "absent.json", missing, warn));
}

static void test_animation() {
    CharacterAnimator a;
    CHECK(a.joint_count() == 17);
    a.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
    float head_idle = a.model_matrices()[4].m[3][1];
    CHECK(head_idle > 1.5f && head_idle < 1.8f);  // head height in character space
    for (int i = 0; i < 30; ++i) a.update(1.f / 60, MoveState::Run, 5.4f, 0, 1.8f, 5.4f);
    float lfoot_z = a.model_matrices()[13].m[3][2];
    for (int i = 0; i < 20; ++i) a.update(1.f / 60, MoveState::Run, 5.4f, 0, 1.8f, 5.4f);
    float lfoot_z2 = a.model_matrices()[13].m[3][2];
    CHECK(std::fabs(lfoot_z - lfoot_z2) > 0.05f);  // feet actually move while running
    CHECK(a.debug_weights().find("run") != std::string::npos);
    for (int i = 0; i < 30; ++i) a.update(1.f / 60, MoveState::Swim, 1.f, 0, 1.8f, 5.4f);
    CHECK(a.debug_weights().find("swim") != std::string::npos);
}

// ---- V1.2 gameplay defect regressions (docs/v1.2/GAMEPLAY_DEFECTS.md) -------------------------------
// The V1.1 hatchback definition, kept verbatim as the reproducer baseline (anti-roll bars did not exist).
static const char* kHatchbackV11 = R"({"version": 1, "name": "hatchback-v1.1", "mass_kg": 1250,
  "body": {"half_extents": [0.85, 0.5, 2.05], "offset": [0, 0.75, 0]}, "center_of_mass_offset": [0, -0.35, 0],
  "engine": {"max_torque_nm": 260, "min_rpm": 900, "max_rpm": 6500},
  "transmission": {"gear_ratios": [3.3, 2.1, 1.45, 1.1, 0.9], "reverse_ratio": 3.2, "differential_ratio": 3.6},
  "brakes": {"max_brake_torque_nm": 1800, "handbrake_torque_nm": 3500}, "steering": {"max_angle_deg": 32},
  "suspension": {"min_length": 0.25, "max_length": 0.45, "frequency_hz": 1.6, "damping": 0.55, "anti_roll_stiffness": 0},
  "tyres": {"radius": 0.32, "width": 0.2, "longitudinal_friction": 1.2, "lateral_friction": 1.1},
  "wheels": [{"position": [-0.78, 0.35, -1.3], "steer": true, "drive": true}, {"position": [0.78, 0.35, -1.3], "steer": true, "drive": true},
             {"position": [-0.78, 0.35, 1.25], "handbrake": true}, {"position": [0.78, 0.35, 1.25], "handbrake": true}],
  "max_pitch_roll_deg": 60, "seat": [0.38, 0.95, -0.1], "exits": [[1.55, 0.05, -0.1], [-1.55, 0.05, -0.1], [0.0, 0.05, 3.0], [0.0, 0.05, -3.1]]})";

static float spawn_clearance(const VehicleDef& d) {
    float c = 0.05f;
    for (const auto& w : d.wheels) c = std::max(c, d.susp_max + d.wheel_radius - w.position.y + 0.05f);
    return c;
}

struct TurnResult { float min_up = 1, entry_kmh = 0, max_lat_g = 0; };
// Straight-line acceleration for `straight_s`, then full lock with full throttle for 4 s (the manoeuvre
// that rolled the V1.1 car in play-testing), on flat high-grip ground.
static TurnResult hard_turn(const VehicleDef& d, float straight_s) {
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({400, 0.5f, 400}), {0, -0.5, 0}, {}, 1.0f, 0);
    phys.optimize_broadphase();
    Vehicle v(phys);
    v.create(d, {0, spawn_clearance(d), 0}, 0);
    TurnResult r;
    for (int i = 0; i < 60; ++i) phys.step(1.f / 60);
    int n = int(straight_s * 60);
    for (int i = 0; i < n; ++i) {
        v.drive(1, 0, 0, false);
        phys.step(1.f / 60);
    }
    r.entry_kmh = v.forward_speed() * 3.6f;
    auto& bi = phys.system().GetBodyInterface();
    JPH::Vec3 prev = bi.GetLinearVelocity(JPH::BodyID(v.body()));
    float lat_sum = 0;
    for (int i = 0; i < 240; ++i) {
        v.drive(1, 0, 1, false);
        phys.step(1.f / 60);
        r.min_up = std::min(r.min_up, v.uprightness());
        // Lateral acceleration: horizontal acceleration perpendicular to the velocity, averaged over
        // 0.25 s windows (filters solver noise).
        JPH::Vec3 lv = bi.GetLinearVelocity(JPH::BodyID(v.body()));
        Vec3 a{(lv.GetX() - prev.GetX()) * 60, 0, (lv.GetZ() - prev.GetZ()) * 60};
        Vec3 dir = normalize(Vec3{lv.GetX(), 0, lv.GetZ()});
        lat_sum += std::fabs(a.x * dir.z - a.z * dir.x);
        prev = lv;
        if (i % 15 == 14) {
            r.max_lat_g = std::max(r.max_lat_g, lat_sum / 15 / 9.81f);
            lat_sum = 0;
        }
    }
    return r;
}

static void test_vehicle_stability(const fs::path& root) {
    auto d = parse_vehicle(read_text(root / "data/vehicles/hatchback.json", 1 << 20));
    auto old = parse_vehicle(kHatchbackV11);
    for (float straight : {3.f, 5.f}) {
        TurnResult a = hard_turn(old, straight), b = hard_turn(d, straight);
        VehicleDef no_bars = d;
        no_bars.anti_roll_stiffness = 0;
        TurnResult c = hard_turn(no_bars, straight);
        std::printf("  (V1.2 geometry without anti-roll bars: %.2f)\n", c.min_up);
        std::printf("  full-lock turn at %.0f / %.0f km/h: min uprightness V1.1 %.2f, V1.2 %.2f (peak lateral %.2f g / %.2f g)\n", a.entry_kmh,
                    b.entry_kmh, a.min_up, b.min_up, a.max_lat_g, b.max_lat_g);
        CHECK(b.max_lat_g > 0.6f);  // a real hard turn, not a straight-line run
        CHECK(b.min_up > 0.85f);  // V1.2: stays on its wheels (roll < ~32 deg)
        if (straight == 5.f) CHECK(a.min_up < 0.5f);  // reproducer: the V1.1 car rolls over
    }
}

static void test_vehicle_slope_spawn(const fs::path& root) {
    // Spawned at rest on a 10 deg cross-slope (Castlefield towpath edge), the car must settle on its wheels.
    auto d = parse_vehicle(read_text(root / "data/vehicles/hatchback.json", 1 << 20));
    for (float arb : {0.f, d.anti_roll_stiffness}) {
        for (float slope_deg : {5.f, 10.f, 15.f}) {
            PhysicsWorld phys;
            phys.init(1024, 1);
            Quat tilt = Quat::axis_angle({0, 0, 1}, slope_deg * kPi / 180.f);
            phys.add_static(PhysicsWorld::box_shape({50, 0.5f, 50}), {0, -0.5, 0}, tilt, 1.0f, 0);
            phys.optimize_broadphase();
            VehicleDef dd = d;
            dd.anti_roll_stiffness = arb;
            Vehicle v(phys);
            float lift = std::tan(slope_deg * kPi / 180.f) * d.body_half_extents.x;
            v.create(dd, {0, spawn_clearance(d) + lift, 0}, 0);
            float min_up = 1;
            for (int i = 0; i < 300; ++i) {
                v.drive(0, 0, 0, false);
                phys.step(1.f / 60);
                min_up = std::min(min_up, v.uprightness());
            }
            std::printf("  slope %.0f deg, anti-roll %.0f: min uprightness %.3f, final %.3f\n", slope_deg, arb, min_up, v.uprightness());
            CHECK(v.uprightness() > std::cos((slope_deg + 6) * kPi / 180.f));
        }
    }
}

static void test_vehicle_geometry(const fs::path& root) {
    auto d = parse_vehicle(read_text(root / "data/vehicles/hatchback.json", 1 << 20));
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({100, 0.5f, 100}), {0, -0.5, 0}, {}, 1.0f, 0);
    phys.optimize_broadphase();
    Vehicle v(phys);
    v.create(d, {0, spawn_clearance(d), 0}, 0.3f);
    for (int i = 0; i < 180; ++i) phys.step(1.f / 60);
    DVec3 p;
    Quat q;
    v.transform(p, q);
    // Ride height: the frame origin settles on the ground; each tyre touches it.
    std::printf("  static ride: origin y %.3f, body bottom %.3f m above ground\n", p.y, p.y + d.body_offset.y - d.body_half_extents.y);
    CHECK(std::fabs(p.y) < 0.05);
    for (std::size_t i = 0; i < v.wheel_count(); ++i) {
        DVec3 wp;
        Quat wq;
        v.wheel_transform(i, wp, wq);
        CHECK(std::fabs(wp.y - d.wheel_radius) < 0.04);
        CHECK(std::fabs(static_wheel_center_y(d, d.wheels[i]) - d.wheel_radius) < 0.04);
    }
    // Placeholder body inside the collision box and clear of the wheels at static height.
    const Vec3 h = d.body_half_extents, o = d.body_offset;
    bool inside = true, clear = true;
    for (const auto& b : placeholder_body_boxes(d)) {
        // Lamp lenses (slots 3/4, V1.2) may stand 3 cm proud of the body faces (no z-fighting); the body may not.
        float tol = b.slot >= 3 ? 0.03f : 1e-4f;
        for (int k = 0; k < 3; ++k) inside &= b.center[k] - b.half[k] >= o[k] - h[k] - tol && b.center[k] + b.half[k] <= o[k] + h[k] + tol;
        for (const auto& w : d.wheels) {
            float cy = static_wheel_center_y(d, w);
            bool overlap = std::fabs(b.center.y - cy) < b.half.y + d.wheel_radius - 0.01f &&
                           std::fabs(b.center.z - w.position.z) < b.half.z + d.wheel_radius - 0.01f &&
                           std::fabs(b.center.x - w.position.x) < b.half.x + 0.5f * d.wheel_width - 0.01f;
            clear &= !overlap;
        }
    }
    CHECK(inside);
    CHECK(clear);
    // Render consistency: interpolated body * wheel-local equals Jolt's world wheel transform at alpha 1,
    // also while driving and steering (V01: wheels drawn separately from the body).
    for (int i = 0; i < 90; ++i) {
        v.store_previous();
        v.drive(1, 0, 0.6f, false);
        phys.step(1.f / 60);
    }
    DVec3 ip;
    Quat iq;
    v.interpolated(1.f, ip, iq);
    Mat4 body = Mat4::trs({0, 0, 0}, iq, 1.f);
    double worst = 0;
    for (std::size_t i = 0; i < v.wheel_count(); ++i) {
        Vec3 wl;
        Quat wq;
        v.wheel_local_transform(i, wl, wq);
        Mat4 wm = Mat4::trs(wl, wq, 1.f) * body;
        DVec3 wp;
        Quat wwq;
        v.wheel_transform(i, wp, wwq);
        Vec3 pos_err = wm.transform_point({0, 0, 0}) - Vec3(wp - ip);
        Vec3 ax = wm.transform_dir({1, 0, 0}) - wwq.rotate({1, 0, 0});
        worst = std::max(worst, double(length(pos_err)) + double(length(ax)));
    }
    std::printf("  wheel local*body vs world mismatch %.2e\n", worst);
    CHECK(worst < 1e-3);
    // Seated driver (V04): every body part inside the cabin box (head below the roof, feet above the
    // body bottom) when the pelvis sits on the seat hip point.
    CharacterAnimator a;
    for (int i = 0; i < 60; ++i) a.update(1.f / 60, MoveState::Seated, 0, 0, 1.8f, 5.4f);
    Mat4 seat = Mat4::translation(d.seat - Vec3{0, CharacterAnimator::kSeatedPelvisHeight, 0});
    float lo = 1e9f, hi = -1e9f, xmax = 0, zmin = 1e9f, zmax = -1e9f;
    for (const auto& part : a.parts()) {
        Mat4 m = Mat4::translation(part.offset) * a.model_matrices()[size_t(part.joint)] * seat;
        for (int c = 0; c < 8; ++c) {
            Vec3 corner{(c & 1 ? 1 : -1) * part.half_extents.x, (c & 2 ? 1 : -1) * part.half_extents.y, (c & 4 ? 1 : -1) * part.half_extents.z};
            Vec3 w = m.transform_point(corner);
            lo = std::min(lo, w.y); hi = std::max(hi, w.y); xmax = std::max(xmax, std::fabs(w.x));
            zmin = std::min(zmin, w.z); zmax = std::max(zmax, w.z);
        }
    }
    std::printf("  seated driver: y %.2f..%.2f (body %.2f..%.2f), |x| <= %.2f, z %.2f..%.2f\n", lo, hi, o.y - h.y, o.y + h.y, xmax, zmin, zmax);
    CHECK(hi < o.y + h.y - 0.04f);  // below the roof panel
    CHECK(lo > o.y - h.y);           // above the underbody
    CHECK(xmax < h.x && zmin > o.z - h.z && zmax < o.z + h.z);
    // The V1.1 definition put the head through the roof (reproducer).
    auto old = parse_vehicle(kHatchbackV11);
    CHECK(old.seat.y - 0.56f + (hi - (d.seat.y - CharacterAnimator::kSeatedPelvisHeight)) > old.body_offset.y + old.body_half_extents.y);
}

static void test_vehicle_recovery(const fs::path& root) {
    auto d = parse_vehicle(read_text(root / "data/vehicles/hatchback.json", 1 << 20));
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({100, 0.5f, 100}), {0, -0.5, 0}, {}, 1.0f, 0);
    phys.optimize_broadphase();
    Vehicle v(phys);
    v.create(d, {3, 1.2, -4}, 0.0f);
    auto& bi = phys.system().GetBodyInterface();
    JPH::BodyID id(v.body());
    // On its side against a wall: 90 deg about the forward axis.
    phys.add_static(PhysicsWorld::box_shape({0.3f, 2, 6}), {3 - 2.0, 2, -4}, {}, 1.0f, 0);
    bi.SetRotation(id, JPH::Quat::sRotation(JPH::Vec3::sAxisZ(), 1.5708f), JPH::EActivation::Activate);
    float up_max = -1;
    for (int i = 0; i < 180; ++i) {
        v.drive(1, 0, 0, false);  // throttle while overturned must not right it
        phys.step(1.f / 60);
        up_max = std::max(up_max, v.uprightness());
    }
    std::printf("  tipped uprightness %.2f (max %.2f)\n", v.uprightness(), up_max);
    CHECK(v.uprightness() < 0.5f);
    DVec3 before;
    Quat bq;
    v.transform(before, bq);
    v.recover(0.0);
    v.drive(0, 0, 0, false);  // release the throttle (the controller keeps the last driver input)
    for (int i = 0; i < 120; ++i) phys.step(1.f / 60);
    DVec3 after;
    Quat aq;
    v.transform(after, aq);
    std::printf("  recovered uprightness %.3f, moved %.2f m\n", v.uprightness(), std::hypot(after.x - before.x, after.z - before.z));
    CHECK(v.uprightness() > 0.98f);
    CHECK(std::hypot(after.x - before.x, after.z - before.z) < 0.5);
    CHECK(std::fabs(after.y) < 0.06);  // back on its wheels, not dropped or embedded
    // It drives again afterwards.
    for (int i = 0; i < 180; ++i) {
        v.drive(1, 0, 0, false);
        phys.step(1.f / 60);
    }
    CHECK(v.forward_speed() > 5.f);
}

// Flat ground with a 1.0 m deep ford (water surface at y = 1.0) for z < -30, like a flooded canal edge.
static void test_vehicle_water(const fs::path& root) {
    auto d = parse_vehicle(read_text(root / "data/vehicles/hatchback.json", 1 << 20));
    auto run = [&](bool water_on, float& travelled_in_water, bool& flooded, Vehicle*& keep, PhysicsWorld& phys) {
        auto* v = new Vehicle(phys);
        v->create(d, {0, spawn_clearance(d), 0}, 0);
        for (int i = 0; i < 60; ++i) phys.step(1.f / 60);
        double entered = 0;
        bool in_water_seen = false;
        for (int i = 0; i < 600; ++i) {
            DVec3 p;
            Quat q;
            v->transform(p, q);
            bool wet = p.z < -30;
            if (wet && !in_water_seen) { in_water_seen = true; entered = p.z; }
            v->drive(1, 0, 0, false);
            if (water_on) v->apply_water(1.0, wet, 1.f / 60);
            phys.step(1.f / 60);
        }
        DVec3 p;
        Quat q;
        v->transform(p, q);
        travelled_in_water = in_water_seen ? float(entered - p.z) : 0.f;
        flooded = v->engine_flooded();
        keep = v;
    };
    PhysicsWorld p1, p2;
    for (auto* p : {&p1, &p2}) {
        p->init(1024, 1);
        p->add_static(PhysicsWorld::box_shape({400, 0.5f, 400}), {0, -0.5, 0}, {}, 1.0f, 0);
        p->optimize_broadphase();
    }
    float dist_old = 0, dist_new = 0;
    bool fl_old = false, fl_new = false;
    Vehicle *v_old = nullptr, *v_new = nullptr;
    run(false, dist_old, fl_old, v_old, p1);
    run(true, dist_new, fl_new, v_new, p2);
    std::printf("  distance driven into 1 m deep water: V1.1 %.1f m, V1.2 %.1f m (flooded %d)\n", dist_old, dist_new, int(fl_new));
    CHECK(dist_old > 60.f);           // reproducer: V1.1 drove through water at road speed
    CHECK(dist_new < 15.f && fl_new);  // V1.2: slows to a stop and stalls
    CHECK(std::fabs(v_new->forward_speed()) < 1.f);
    CHECK(v_new->uprightness() > 0.9f);
    // Exits from the flooded car (V06). Every dry exit is over water -> refused; the water exit puts a
    // swimmer at swim height on a free capsule. Player capsule: height 1.8, radius 0.3.
    const float half = 0.5f * (1.8f - 0.6f), radius = 0.3f;
    auto over_water = [](const DVec3& p) { return p.z < -30 && p.y < 1.05; };
    auto water_at = [](const DVec3& p, double& y) { y = 1.0; return p.z < -30; };
    DVec3 exit;
    CHECK(!v_new->find_exit(half, radius, exit, over_water));
    CHECK(v_new->find_water_exit(half, radius, 1.8 - 0.35, water_at, exit));
    CHECK(std::fabs(exit.y - (1.0 - 1.45)) < 1e-6 || exit.y > 1.0 - 1.45);
    CHECK(!p2.overlaps_capsule(exit + DVec3{0, half + radius + 0.02, 0}, half, radius));
    // AC-09 unchanged on land: walls around a dry car block every exit and there is no water exit.
    PhysicsWorld p3;
    p3.init(1024, 1);
    p3.add_static(PhysicsWorld::box_shape({100, 0.5f, 100}), {0, -0.5, 0}, {}, 1.0f, 0);
    p3.add_static(PhysicsWorld::box_shape({0.2f, 2, 5}), {1.25, 2, 0}, {}, 1.0f, 0);
    p3.add_static(PhysicsWorld::box_shape({0.2f, 2, 5}), {-1.25, 2, 0}, {}, 1.0f, 0);
    p3.add_static(PhysicsWorld::box_shape({2, 2, 0.2f}), {0, 2, 2.4}, {}, 1.0f, 0);
    p3.add_static(PhysicsWorld::box_shape({2, 2, 0.2f}), {0, 2, -2.4}, {}, 1.0f, 0);
    p3.add_static(PhysicsWorld::box_shape({2, 0.2f, 3}), {0, 1.8, 0}, {}, 1.0f, 0);  // low ceiling
    p3.optimize_broadphase();
    Vehicle boxed(p3);
    boxed.create(d, {0, spawn_clearance(d), 0}, 0);
    for (int i = 0; i < 60; ++i) p3.step(1.f / 60);
    auto dry = [](const DVec3&, double&) { return false; };
    CHECK(!boxed.find_exit(half, radius, exit, {}));
    CHECK(!boxed.find_water_exit(half, radius, 1.45, dry, exit));
    delete v_old;
    delete v_new;
}

static void test_swim_orientation() {
    // C01: the swimmer must lie prone with the head leading. Character space faces -Z.
    CharacterAnimator a;
    for (int i = 0; i < 60; ++i) a.update(1.f / 60, MoveState::Swim, 1.f, 0, 1.8f, 5.4f);
    const auto& m = a.model_matrices();
    auto pos = [&](int j) { return Vec3{m[size_t(j)].m[3][0], m[size_t(j)].m[3][1], m[size_t(j)].m[3][2]}; };
    Vec3 pelvis = pos(0), head = pos(4), lfoot = pos(13), rfoot = pos(16);
    // The chest's front (-Z in joint space) must face down when prone.
    Vec3 chest_front = m[2].transform_dir({0, 0, -1});
    std::printf("  swim: head z %.2f, pelvis z %.2f, feet z %.2f/%.2f, chest front y %.2f\n", head.z, pelvis.z, lfoot.z, rfoot.z, chest_front.y);
    CHECK(head.z < pelvis.z - 0.4f);                         // head ahead (forward is -Z)
    CHECK(lfoot.z > pelvis.z + 0.4f && rfoot.z > pelvis.z + 0.4f);  // legs trailing
    CHECK(chest_front.y < -0.5f);                            // face down
    CHECK(head.y > pelvis.y);                                // head up out of the water line
    float minLead=1, maxLead=-1;
    for (int i=0;i<90;++i) {
        a.update(1.f/60,MoveState::Swim,1.f,0,1.8f,5.4f);
        const float lead=pos(7).z-pos(10).z;
        minLead=std::min(minLead,lead);
        maxLead=std::max(maxLead,lead);
    }
    CHECK(minLead<-.5f && maxLead>.5f);
    CharacterAnimator runner;
    for (int i=0;i<90;++i) runner.update(1.f/60,MoveState::Run,5.4f,0,1.8f,5.4f);
    const auto& gait=runner.model_matrices();
    CHECK(gait[2].transform_point({}).z<gait[0].transform_point({}).z-.025f);
    // Movement: swimming forward (W, camera north) moves north (-Z) and faces the direction of travel.
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({50, 0.5f, 50}), {0, -3.5, 0}, {}, 0.8f, 0);  // pool floor at -3
    phys.optimize_broadphase();
    Revision rev;
    WaterBody pool;
    pool.id = "pool";
    pool.polygon = {{-40, -40}, {40, -40}, {40, 40}, {-40, 40}};
    pool.surface_y = 0;
    pool.bottom_y = -3;
    pool.min_x = pool.min_z = -40;
    pool.max_x = pool.max_z = 40;
    rev.water.push_back(pool);
    WaterSystem water;
    water.set_revision(&rev, nullptr);
    Character ch(phys);
    ch.spawn({0, -1.4, 0}, 0);
    for (int i = 0; i < 240; ++i) {
        InputState in;
        in.move_y = 1;
        ch.tick(1.f / 60, in, 0, water, true);
        phys.step(1.f / 60);
    }
    Vec3 vel = ch.velocity();
    Vec3 facing{-std::sin(ch.yaw()), 0, -std::cos(ch.yaw())};
    std::printf("  swim velocity (%.2f, %.2f), facing (%.2f, %.2f), state %s\n", vel.x, vel.z, facing.x, facing.z, move_state_name(ch.state()));
    CHECK(ch.state() == MoveState::Swim);
    CHECK(vel.z < -0.5f && dot(normalize(Vec3{vel.x, 0, vel.z}), facing) > 0.95f);
}

static void test_character_package(const fs::path& root) {
    // V1.2 humanoid standard: the packed fixture (tools/character/make_fixture.py) loads into ozz and the
    // sampled model-space joint positions match Python's forward kinematics (frame conversion, quaternion
    // packing and hierarchy agree); the character faces -Z (feet/toes ahead of the ankles at rest).
    CharacterAnimator a;
    std::string err;
    CHECK(!a.load_package((root / "fixtures/does-not-exist").string(), err) && !err.empty());
    CHECK(!a.authored() && a.joint_count() == 17);  // unchanged after a failed load
    bool ok = a.load_package((root / "fixtures/character/standard").string(), err);
    if (!ok) std::printf("  load: %s\n", err.c_str());
    CHECK(ok && a.authored() && a.joint_count() == 23);
    if (!ok) return;
    auto golden = nlohmann::json::parse(read_text(root / "fixtures/character/standard/golden_fk.json", 1 << 22));
    double worst = 0;
    for (auto& [key, g] : golden["frames"].items()) {
        std::string clip = key.substr(0, key.find('@'));
        MoveState st = clip == "walk" ? MoveState::Walk : clip == "run" ? MoveState::Run : MoveState::Seated;
        CHECK(a.sample_clip(st, g["time_s"].get<float>()));
        for (auto& [name, p] : g["positions"].items()) {
            int j = a.joint_index(name);
            CHECK(j >= 0);
            if (j < 0) continue;
            const auto& m = a.model_matrices()[size_t(j)];
            double e = std::hypot(std::hypot(m.m[3][0] - p[0].get<double>(), m.m[3][1] - p[1].get<double>()), m.m[3][2] - p[2].get<double>());
            worst = std::max(worst, e);
        }
    }
    std::printf("  golden FK vs ozz sampling: worst joint error %.2e m over %zu frames\n", worst, golden["frames"].size());
    CHECK(worst < 1e-3);  // ozz stores 16-bit quaternions and half-float translations: ~0.4 mm; a frame error is cm..m
    a.sample_clip(MoveState::Idle, 0.f);
    const auto& M = a.model_matrices();
    float toe_z = M[size_t(a.joint_index("ball_l"))].m[3][2], ankle_z = M[size_t(a.joint_index("foot_l"))].m[3][2];
    float left_x = M[size_t(a.joint_index("hand_l"))].m[3][0];
    CHECK(toe_z < ankle_z);   // toes forward of the ankle: faces -Z (not backwards)
    CHECK(left_x < 0);        // character's left hand on -X (runtime right is +X)
    // Walk: drift removed (in place) and gait synced to the clip's own 1.4 m/s.
    a.sample_clip(MoveState::Walk, 0.f);
    float p0 = M[size_t(a.joint_index("pelvis"))].m[3][2];
    a.sample_clip(MoveState::Walk, 1.0f);
    float p1 = M[size_t(a.joint_index("pelvis"))].m[3][2];
    CHECK(std::fabs(p1 - p0) < 1e-3);
    CHECK(std::fabs(a.seated_pelvis_height() - 0.56f) < 0.01f);
    CHECK(a.has_clip(MoveState::Seated) && !a.has_clip(MoveState::Swim));
    // Blended update keeps working on the authored skeleton (falls back to idle for missing states).
    for (int i = 0; i < 60; ++i) a.update(1.f / 60, MoveState::Swim, 1.f, 0, 1.8f, 5.4f);
    CHECK(a.debug_weights().find("idle") != std::string::npos);
    for (int i = 0; i < 60; ++i) a.update(1.f / 60, MoveState::Walk, 1.4f, 0, 1.8f, 5.4f);
    CHECK(a.debug_weights().find("walk") != std::string::npos);
    CHECK(!a.parts().empty());
}

static void test_library_package() {
    // Ayse motion library: a package that tools/motion_library/package.py makes from real library clips loads
    // through the engine's own loader, and ozz sampling matches Python's forward kinematics of the same clips.
    // Needs AYSE_MOTION_PACKAGE (the package folder); skipped without it, so the normal run is unchanged.
    const char* env = std::getenv("AYSE_MOTION_PACKAGE");
    if (!env || !*env) {
        std::printf("  skipped: AYSE_MOTION_PACKAGE not set\n");
        return;
    }
    const fs::path dir(env);
    CharacterAnimator a;
    std::string err;
    bool ok = a.load_package(dir.string(), err);
    if (!ok) std::printf("  load: %s\n", err.c_str());
    CHECK(ok && a.authored() && a.joint_count() == 23);
    if (!ok) return;
    auto golden = nlohmann::json::parse(read_text(dir / "golden_fk.json", 1 << 24));
    double worst = 0;
    std::string where;
    for (auto& [key, g] : golden["frames"].items()) {
        std::string clip = key.substr(0, key.find('@'));
        MoveState st = clip == "walk" ? MoveState::Walk : clip == "run" ? MoveState::Run : MoveState::Idle;
        CHECK(a.sample_clip(st, g["time_s"].get<float>()));
        for (auto& [name, p] : g["positions"].items()) {
            int j = a.joint_index(name);
            CHECK(j >= 0);
            if (j < 0) continue;
            const auto& m = a.model_matrices()[size_t(j)];
            double e = std::hypot(std::hypot(m.m[3][0] - p[0].get<double>(), m.m[3][1] - p[1].get<double>()), m.m[3][2] - p[2].get<double>());
            if (e > worst) worst = e, where = key + " " + name;
        }
    }
    std::printf("  library clips vs Python FK: worst joint error %.2e m (%s) over %zu frames\n", worst, where.c_str(), golden["frames"].size());
    CHECK(worst < 2e-3);  // ozz's 16-bit quaternions and half-float translations; a wrong frame or joint is cm..m
    // The walk loop is turned to face forward: toes ahead of the ankles (-Z) and the left hand on -X.
    a.sample_clip(MoveState::Walk, 0.f);
    const auto& M = a.model_matrices();
    auto at = [&](const char* n) { return M[size_t(a.joint_index(n))].m[3]; };
    CHECK(at("ball_l")[2] < at("foot_l")[2] && at("ball_r")[2] < at("foot_r")[2]);
    CHECK(at("hand_l")[0] < at("hand_r")[0]);
    CharacterAnimator player, procedural;
    CHECK(!player.load_locomotion((dir/"missing").string(),err) && player.joint_count()==17);
    bool loaded=player.load_locomotion(dir.string(),err);
    if (!loaded) std::printf("  adapter: %s\n",err.c_str());
    CHECK(loaded && !player.authored() && player.joint_count()==17);
    if (!loaded) return;
    CHECK(player.joint_index("l_hand")==7 && player.joint_index("r_hand")==10 &&
          player.joint_index("l_foot")==13 && player.joint_index("r_foot")==16);
    auto point=[&](int i) {
        const auto& m=player.model_matrices()[size_t(i)];
        return Vec3{m.m[3][0],m.m[3][1],m.m[3][2]};
    };
    for (auto state : {MoveState::Jump,MoveState::Fall,MoveState::Land,MoveState::Wade,
                       MoveState::Swim,MoveState::ClimbOut,MoveState::Seated}) {
        player.update(0,state,1,0,1.8f,5.4f);
        procedural.update(0,state,1,0,1.8f,5.4f);
        bool same=true;
        for (int j=0;j<17;++j) for (int k=0;k<4;++k) for (int l=0;l<4;++l)
            same &= player.model_matrices()[j].m[k][l]==procedural.model_matrices()[j].m[k][l];
        CHECK(same);
    }
    // Expedition calibration must be local to the player, including fallback.
    CharacterAnimator tuned;
    tuned.use_expedition_gaits();
    for (auto [speed,spm] : {std::pair{1.4f,112.f},std::pair{3.1f,160.f},std::pair{6.f,196.f}}) {
        float before=tuned.phase();
        tuned.update(1.f/60,speed<2?MoveState::Walk:MoveState::Run,speed,0,1.8f,5.4f);
        CHECK(std::abs(tuned.phase()-before-spm/7200.f)<1e-5f);
    }
    CHECK(tuned.load_locomotion(dir.string(),err));
    tuned.update(.25f,MoveState::Walk,1.4f,0,1.8f,5.4f);
    CHECK(tuned.debug_weights().find("motion_walk")!=std::string::npos);
    for (float speed : {3.1f,6.f}) {
        tuned.update(.25f,MoveState::Run,speed,0,1.8f,5.4f);
        CHECK(tuned.debug_weights().find("motion_")==std::string::npos);
    }
    auto manifest=nlohmann::json::parse(read_text(dir/"character.json",4<<20));
    for (auto& spec:manifest["clips"]) {
        const auto name=spec.at("state").get<std::string>();
        if (name!="idle" && name!="walk" && name!="run") continue;
        auto clip=nlohmann::json::parse(read_text(dir/spec.at("file").get<std::string>(),64<<20));
        auto state=name=="idle"?MoveState::Idle:name=="walk"?MoveState::Walk:MoveState::Run;
        float duration=float(clip["samples"].size()-1)/clip["fps"].get<float>();
        if (state==MoveState::Idle) duration*=2;
        bool sound=true;
        float low=2, high=-2;
        for (int f=0;f<=120;++f) {
            sound &= player.sample_clip(state,duration*f/120.f);
            sound &= length(point(0)-Vec3{0,.98f,0})<.5f;
            for (int leg:{11,14}) {
                sound &= std::abs(length(point(leg)-point(leg+1))-.44f)<.001f;
                sound &= std::abs(length(point(leg+1)-point(leg+2))-.42f)<.001f;
            }
            float ankle=std::min(point(13).y,point(16).y);
            low=std::min(low,ankle); high=std::max(high,ankle);
        }
        CHECK(sound);
        auto end=player.model_matrices();
        player.sample_clip(state,0);
        float seam=0;
        for (int i=0;i<17;++i) {
            auto p=end[i].m[3];
            seam=std::max(seam,length(point(i)-Vec3{p[0],p[1],p[2]}));
        }
        std::printf("  adapted %s: low ankle %.3f..%.3f m, seam %.5f m\n",name.c_str(),low,high,seam);
        CHECK(seam<.002f);
        const Vec3 left=player.foot_position(true);
        player.apply_foot_ik(-.05f,0,0);
        CHECK(std::abs(player.foot_position(true).y-left.y+.05f)<.002f);
        if (state!=MoveState::Idle) {
            float speed=state==MoveState::Walk?1.8f:5.4f;
            float expected=std::fmod(player.phase()+speed/clip["root_speed_mps"].get<float>()/duration/60,1.f);
            player.update(1.f/60,state,speed,0,1.8f,5.4f);
            CHECK(std::abs(player.phase()-expected)<1e-5f);
        }
    }
}

static void test_skinned_mesh(const fs::path& root) {
    // ADR-018: SKM1 parses, and CPU skinning with inverse(bind) * pose matches the Python reference.
    const fs::path dir = root / "fixtures/character/standard";
    Bytes raw = read_file(dir / "body.skm", 1 << 24);
    SkinnedMesh mesh = parse_skm1(raw);
    CHECK(mesh.joint_names.size() == 23 && mesh.base.vertices.size() == 22 * 8 && mesh.materials.size() == 1);
    auto corrupt = [&](std::size_t at, std::uint8_t value) {
        Bytes b = raw;
        b[at] = value;
        return throws([&] { parse_skm1(b); });
    };
    CHECK(corrupt(0, 'X'));                                   // magic
    CHECK(throws([&] { Bytes b(raw.begin(), raw.end() - 4); parse_skm1(b); }));  // truncated
    std::size_t first_vertex = 32 + 23 * 32 + 32;
    CHECK(corrupt(first_vertex + 56 + 3, 0x40));              // first weight -> 2.x: weights no longer sum to 1
    CharacterAnimator a;
    std::string err;
    CHECK(a.load_package(dir.string(), err));
    auto golden = nlohmann::json::parse(read_text(dir / "golden_skin.json", 1 << 20));
    CHECK(a.sample_clip(MoveState::Walk, golden["time_s"].get<float>()));
    std::vector<Mat4> skin;
    for (const auto& name : mesh.joint_names) {
        int j = a.joint_index(name);
        skin.push_back(inverse(a.rest_models()[size_t(j)]) * a.model_matrices()[size_t(j)]);
    }
    std::vector<MeshVertex> out;
    skin_vertices(mesh, skin, out);
    double worst = 0;
    std::size_t stride = golden["stride"].get<std::size_t>(), k = 0;
    for (const auto& p : golden["positions"]) {
        const auto& v = out[k * stride];
        worst = std::max(worst, std::hypot(std::hypot(v.px - p[0].get<double>(), v.py - p[1].get<double>()), v.pz - p[2].get<double>()));
        ++k;
    }
    std::printf("  CPU skinning vs Python reference: worst %.2e m over %zu vertices\n", worst, k);
    CHECK(k > 30 && worst < 1e-3);
    // Bind pose reproduces the bind mesh exactly.
    std::vector<Mat4> ident(mesh.joint_names.size());
    skin_vertices(mesh, ident, out);
    CHECK(std::fabs(out[17].px - mesh.base.vertices[17].px) < 1e-6f && std::fabs(out[17].py - mesh.base.vertices[17].py) < 1e-6f);
}

static void test_running_knees() {
    // Aaron, 15 December: "every few running steps one or both legs bend the wrong way". A knee bends forward of the
    // line from its hip to its ankle. Jog and sprint strides over uneven ground (each foot's ground offset changing as
    // it would under a running foot), and every frame each knee is checked against that line before and after foot IK.
    auto pos = [](const Mat4& m) { return Vec3{m.m[3][0], m.m[3][1], m.m[3][2]}; };
    for (float speed : {3.1f, 6.0f}) {
        CharacterAnimator a;
        a.use_expedition_gaits();
        int before = 0, after = 0, frames = 0;
        float worst = 0;
        for (int f = 0; f < 600; ++f) {
            const float t = f / 60.f;
            a.update(1.f / 60, MoveState::Run, speed, 0, 1.4f, 3.1f);
            auto behind = [&](const char* hip, const char* knee, bool left) {
                const Vec3 H = pos(a.model_matrices()[size_t(a.joint_index(hip))]);
                const Vec3 K = pos(a.model_matrices()[size_t(a.joint_index(knee))]);
                const Vec3 A = a.foot_position(left);
                const Vec3 d = normalize(A - H), k = (K - H) - d * dot(K - H, d);
                return -dot(k, Vec3{0, 0, -1});   // metres the knee sits behind the hip-ankle line (+ is backwards)
            };
            for (int s = 0; s < 2; ++s) before += behind(s ? "r_hip" : "l_hip", s ? "r_knee" : "l_knee", !s) > .005f;
            const float left = .08f * std::sin(2 * kPi * 1.3f * t), right = -.06f * std::sin(2 * kPi * .9f * t + 1);
            const float r = .25f * std::sin(2 * kPi * .4f * t);   // slopes up to about 14 degrees
            a.apply_foot_ik(left, right, 1.f / 60, {0, std::cos(r), std::sin(r)}, {0, std::cos(r), -std::sin(r)});
            for (int s = 0; s < 2; ++s) {
                const float b = behind(s ? "r_hip" : "l_hip", s ? "r_knee" : "l_knee", !s);
                worst = std::max(worst, b);
                after += b > .005f;
            }
            ++frames;
        }
        std::printf("  %.1f m/s: knees more than 5 mm behind the hip-ankle line in %d of %d leg-frames before foot IK, %d after"
                    " (worst %.1f cm)\n", speed, before, 2 * frames, after, worst * 100);
        CHECK(before == 0);
        CHECK(after == 0);
    }
}

static void test_foot_ik(const fs::path& root) {
    // V1.2 foot IK: feet reach the ground under them (step up / step down), bone lengths and knee direction
    // are kept, the pelvis lowers for the lower foot. Both the procedural and an authored skeleton.
    auto pos = [](const Mat4& m) { return Vec3{m.m[3][0], m.m[3][1], m.m[3][2]}; };
    for (int authored = 0; authored < 2; ++authored) {
        CharacterAnimator a;
        std::string err;
        if (authored) CHECK(a.load_package((root / "fixtures/character/standard").string(), err));
        const char* hip_l = authored ? "thigh_l" : "l_hip";
        const char* knee_l = authored ? "calf_l" : "l_knee";
        const char* hip_r = authored ? "thigh_r" : "r_hip";
        const char* knee_r = authored ? "calf_r" : "r_knee";
        const char* pelvis = authored ? "pelvis" : "pelvis";
        auto J = [&](const char* n) { return pos(a.model_matrices()[size_t(a.joint_index(n))]); };
        a.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
        Vec3 L0 = a.foot_position(true), R0 = a.foot_position(false), P0 = J(pelvis);
        float thigh0 = length(J(knee_l) - J(hip_l)), shin0 = length(a.foot_position(true) - J(knee_l));
        // Left foot on a 0.2 m step.
        float p = a.apply_foot_ik(0.2f, 0.f, 0.f);
        Vec3 L1 = a.foot_position(true), R1 = a.foot_position(false);
        CHECK(std::fabs(p) < 1e-6f);
        std::printf("  %s: untouched right foot moved %.3e m by the left-foot step\n", authored ? "authored" : "procedural", length(R1 - R0));
        CHECK(std::fabs(L1.y - (L0.y + 0.2f)) < 0.01f);
        CHECK(length(R1 - R0) < 1e-4f);
        CHECK(R1.x == R0.x && R1.y == R0.y && R1.z == R0.z);  // V1.3 E01: a leg without an offset is not re-solved
        CHECK(std::fabs(length(J(knee_l) - J(hip_l)) - thigh0) < 1e-3f && std::fabs(length(L1 - J(knee_l)) - shin0) < 1e-3f);
        CHECK(J(knee_l).z < J(hip_l).z + 0.02f);  // the knee bends forward (-Z), never backwards
        // Right foot 0.15 m lower (downhill): the pelvis lowers, the right foot reaches down, the left stays.
        a.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
        L0 = a.foot_position(true), R0 = a.foot_position(false), P0 = J(pelvis);  // idle breathing moved them
        p = a.apply_foot_ik(0.f, -0.15f, 0.f);
        Vec3 L2 = a.foot_position(true), R2 = a.foot_position(false);
        std::printf("  %s: step-up foot %+.3f m, step-down foot %+.3f m, pelvis %+.3f m\n", authored ? "authored" : "procedural",
                    L1.y - L0.y, R2.y - R0.y, J(pelvis).y - P0.y);
        CHECK(std::fabs(p + 0.15f) < 1e-6f && std::fabs(J(pelvis).y - (P0.y - 0.15f)) < 1e-4f);
        CHECK(std::fabs(R2.y - (R0.y - 0.15f)) < 0.01f);
        CHECK(std::fabs(L2.y - L0.y) < 0.01f);
        CHECK(J(knee_r).z < J(hip_r).z + 0.02f);
        // V1.3 E01: a tiny step on a straight (idle) leg moves the foot by that step - the solve is well
        // conditioned near full extension (no 0.1 mm reach clamp, double-precision law of cosines).
        {
            CharacterAnimator c;
            if (authored) c.load_package((root / "fixtures/character/standard").string(), err);
            c.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
            Vec3 C0 = c.foot_position(true);
            c.apply_foot_ik(0.002f, 0.f, 0.f);
            Vec3 C1 = c.foot_position(true);
            std::printf("  %s: 2 mm step on the idle leg moved the foot %+.5f m (x %+.1e, z %+.1e)\n", authored ? "authored" : "procedural",
                        C1.y - C0.y, C1.x - C0.x, C1.z - C0.z);
            CHECK(std::fabs((C1.y - C0.y) - 0.002f) < 2e-4f);
        }
        // Smoothing: a sudden 0.3 m step is reached over ~0.1 s, not in one frame.
        a.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
        CharacterAnimator b;
        if (authored) b.load_package((root / "fixtures/character/standard").string(), err);
        b.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
        Vec3 B0 = b.foot_position(true);
        b.apply_foot_ik(0.3f, 0.f, 1.f / 60);
        CHECK(b.foot_position(true).y - B0.y < 0.15f);
        // Slopes (V1.2): the foot tilts to the ground normal about the ankle, bounded to 30 degrees.
        const char* foot_l = authored ? "foot_l" : "l_foot";
        auto tilt_of = [&](float slope_deg) {
            CharacterAnimator c, flat;  // compare with the same IK on level ground
            if (authored) {
                c.load_package((root / "fixtures/character/standard").string(), err);
                flat.load_package((root / "fixtures/character/standard").string(), err);
            }
            c.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
            flat.update(0.1f, MoveState::Idle, 0, 0, 1.8f, 5.4f);
            flat.apply_foot_ik(0.f, 0.f, 0.f);
            Mat4 before = flat.model_matrices()[size_t(flat.joint_index(foot_l))];
            float r = slope_deg * kPi / 180.f;
            c.apply_foot_ik(0.f, 0.f, 0.f, {0, std::cos(r), std::sin(r)}, {0, 1, 0});
            Mat4 after = c.model_matrices()[size_t(c.joint_index(foot_l))];
            float worst = 0;
            for (int row = 0; row < 3; ++row) {
                Vec3 u = normalize(Vec3{before.m[row][0], before.m[row][1], before.m[row][2]});
                Vec3 v = normalize(Vec3{after.m[row][0], after.m[row][1], after.m[row][2]});
                worst = std::max(worst, std::acos(std::clamp(dot(u, v), -1.f, 1.f)) * 180.f / kPi);
            }
            CHECK(length(pos(before) - pos(after)) < 1e-4f);  // ankle stays put
            return worst;
        };
        float t20 = tilt_of(20.f), t50 = tilt_of(50.f), t0 = tilt_of(0.f);
        std::printf("  %s: foot tilt on 20 deg slope %.2f deg, on 50 deg %.2f deg (limit 30)\n", authored ? "authored" : "procedural", t20, t50);
        CHECK(std::fabs(t20 - 20.f) < 0.05f);
        CHECK(std::fabs(t50 - 30.f) < 0.05f);
        CHECK(t0 < 1e-3f);
    }
}

static RoadRecord make_road(std::vector<DVec3> pts, const char* kind = "residential", float width = 7.3f) {
    RoadRecord r;
    r.kind = kind;
    r.width_m = width;
    r.lanes = 2;
    r.points = std::move(pts);
    return r;
}

static void test_traffic(const fs::path& root) {
    // Lane graph: an east-west road crossed by a north-south road at the origin, and a T road leaving the
    // east-west road northwards at x = 50 (it starts at the kerb, 3 m from the centre line).
    std::vector<RoadRecord> roads{make_road({{-100, 0, 0}, {100, 0, 0}}), make_road({{0, 0, 100}, {0, 0, -100}}),
                                  make_road({{50, 0, -3}, {50, 0, -100}})};
    LaneGraph g;
    g.build(roads, true);
    std::size_t road_lanes = 0, connectors = 0;
    for (const auto& l : g.lanes) (l.connector ? connectors : road_lanes) += 1;
    CHECK(road_lanes == 12);  // EW in 3 pieces, NS in 2, T in 1; two directions each
    CHECK(connectors == 4 * 3 + 3 * 2);  // crossing: 4 entries x 3 ways; T: 3 entries x 2 ways
    for (const auto& l : g.lanes)
        if (l.connector) {  // junction curves join the trimmed lane ends smoothly
            CHECK(l.next.size() == 1 && l.length() > 2.0 && l.length() < 25.0);
            CHECK(g.min_radius(int(&l - g.lanes.data()), 0.0, l.length()) > 3.0);
        }
    CHECK(g.nodes.size() == 7);
    // Left-hand traffic: eastbound (+X) lanes keep to the north side (-Z).
    int east_in = -1;
    for (std::size_t i = 0; i < g.lanes.size(); ++i) {
        const auto& l = g.lanes[i];
        DVec3 d = g.direction_at(int(i), 1.0);
        if (l.road == 0 && d.x > 0.9 && l.pts.front().x < -50) east_in = int(i);
        if (l.road == 0 && !l.connector) CHECK(std::fabs(l.pts.front().z - (d.x > 0 ? -1.825 : 1.825)) < 1e-6);
    }
    CHECK(east_in >= 0);
    if (east_in >= 0) {
        const auto& l = g.lanes[std::size_t(east_in)];
        CHECK(l.next.size() == 3);  // straight on, left, right - never its own U-turn
        for (int n : l.next) CHECK(n != l.reverse);
        CHECK(std::fabs(g.point_at(east_in, 30.0).x - (l.pts.front().x + 30.0)) < 1e-6);
        CHECK(std::fabs(g.project(east_in, {-70, 0, 3}) - (-70 - l.pts.front().x)) < 1e-6);
    }
    int t_lanes = 0, dead_ends = 0;
    for (const auto& l : g.lanes) {
        if (l.road == 2 && !l.connector) {
            ++t_lanes;
            CHECK(!l.next.empty());
        }
        if (l.next.size() == 1 && l.next[0] == l.reverse) ++dead_ends;
    }
    CHECK(t_lanes == 2);
    CHECK(dead_ends == 5);  // west, east, north, south ends of the cross, and the far end of the T
    // The T joins the east-west road: its southbound lane continues onto east-west lanes.
    bool t_joined = false;
    for (std::size_t i = 0; i < g.lanes.size(); ++i)
        if (g.lanes[i].road == 2 && !g.lanes[i].connector && g.direction_at(int(i), 1.0).z > 0.9)
            for (int n : g.lanes[i].next) t_joined = t_joined || g.lanes[std::size_t(n)].road == 0;
    CHECK(t_joined);
    // Priority (all residential here): nobody gives way on equal roads; a residential stem onto a primary does.
    for (const auto& l : g.lanes) CHECK(!l.give_way);
    std::vector<RoadRecord> pri{make_road({{-100, 0, 0}, {100, 0, 0}}, "primary"), make_road({{40, 0, -3}, {40, 0, -100}})};
    LaneGraph gp;
    gp.build(pri, true);
    int stem_in = 0, main_yield = 0;
    for (const auto& l : gp.lanes) {
        if (l.connector) continue;
        if (l.road == 1 && l.give_way) ++stem_in;
        if (l.road == 0 && l.give_way) ++main_yield;
    }
    CHECK(stem_in == 1);    // the stem's lane into the junction
    CHECK(main_yield == 0); // the primary road never yields
    // Footpaths and bridges: a footway is ignored; a road crossing 6 m above does not join.
    std::vector<RoadRecord> more{make_road({{-50, 0, 0}, {50, 0, 0}}), make_road({{0, 6, 50}, {0, 6, -50}}),
                                 make_road({{-50, 0, 20}, {50, 0, 20}}, "footway", 3.0f)};
    LaneGraph g2;
    g2.build(more, true);
    CHECK(g2.lanes.size() == 4);
    CHECK(road_speed_limit("residential") < road_speed_limit("primary"));

    // Driver: steer sign, throttle/brake, stop.
    DriveCommand c = drive_toward({0, 0, 0}, {0, 0, -1}, 5.f, {5, 0, -10}, 10.f, 2.6f, 32.f);
    CHECK(c.steer > 0.1f && c.throttle > 0 && c.brake == 0);   // target ahead right -> steer right, accelerate
    c = drive_toward({0, 0, 0}, {0, 0, -1}, 12.f, {-5, 0, -10}, 5.f, 2.6f, 32.f);
    CHECK(c.steer < -0.1f && c.brake > 0 && c.throttle == 0);  // ahead left, too fast -> steer left, brake
    c = drive_toward({0, 0, 0}, {0, 0, -1}, 0.f, {0, 0, -10}, 0.f, 2.6f, 32.f);
    CHECK(c.handbrake && c.throttle == 0 && c.brake == 0);  // hold
    c = drive_toward({0, 0, 0}, {0, 0, -1}, 0.6f, {0, 0, -10}, 0.4f, 2.6f, 32.f);
    CHECK(c.brake == 0);  // brake at walking pace would engage reverse (Vehicle::drive): coast instead
    c = drive_toward({0, 0, 0}, {0, 0, -1}, -1.f, {0, 0, -10}, 3.f, 2.6f, 32.f);
    CHECK(c.throttle > 0 && c.brake == 0);  // rolling back: forward input stops it

    // A physics car follows an L-shaped lane (north 60 m, rounded corner, east 60 m) with the controller.
    std::vector<DVec3> lpts;
    for (int i = 0; i <= 25; ++i) lpts.push_back({0, 0, -2.0 * i});
    for (int k = 1; k <= 8; ++k) {
        double a = k * kPi / 2 / 8;
        lpts.push_back({15 - 15 * std::cos(a), 0, -50 - 15 * std::sin(a)});
    }
    for (int i = 1; i <= 25; ++i) lpts.push_back({15 + 2.0 * i, 0, -65});
    std::vector<RoadRecord> lr{make_road(lpts, "primary")};
    lr[0].oneway = true;
    LaneGraph lg;
    lg.build(lr, true);
    CHECK(lg.lanes.size() == 1);
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({300, 0.5f, 300}), {0, -0.5, 0}, {}, 1.0f, 0);
    phys.optimize_broadphase();
    auto def = parse_vehicle(read_text(root / "data/vehicles/hatchback.json", 1 << 20));
    Vehicle v(phys);
    v.create(def, {0, 0.7, 0}, 0);
    for (int i = 0; i < 30; ++i) phys.step(1.f / 60);
    double s = 0, worst = 0;
    for (int i = 0; i < 60 * 25; ++i) {
        DVec3 p;
        Quat q;
        v.transform(p, q);
        s = lg.project(0, p, s, 30.0);
        DVec3 on = lg.point_at(0, s);
        if (s > 2 && s < lg.lanes[0].length() - 2) worst = std::max(worst, std::hypot(p.x - on.x, p.z - on.z));
        float speed = v.forward_speed();
        double look = std::clamp(4.0 + 0.5 * speed, 5.0, 18.0);
        float vmax = std::min(10.f, float(std::sqrt(2.5 * lg.min_radius(0, s, s + 25.0))));
        if (s > lg.lanes[0].length() - 8) vmax = 0;
        DriveCommand d = drive_toward(p, q.rotate({0, 0, -1}), speed, lg.point_at(0, s + look), vmax, 2.5f, def.max_steer_deg);
        v.drive(d.throttle, d.brake, d.steer, d.handbrake);
        phys.step(1.f / 60);
    }
    std::printf("  lanes %zu, nodes %zu; L-lane follow: %.1f m of %.1f m, worst lateral error %.2f m\n", g.lanes.size(),
                g.nodes.size(), s, lg.lanes[0].length(), worst);
    CHECK(s > lg.lanes[0].length() - 15);  // reached the end
    CHECK(worst < 1.5);                     // stayed in its lane through the bend
    CHECK(std::fabs(v.forward_speed()) < 0.5f);
}

static void test_walk_network() {
    // A residential road, a footway and a motorway: pavement lines both sides 1.3 m behind the kerbs, the
    // footway's centre line, nothing for the motorway.
    std::vector<RoadRecord> roads{make_road({{0, 0, 0}, {50, 0, 0}}), make_road({{50, 0, 0}, {50, 0, -40}}, "footway", 2.0f),
                                  make_road({{0, 0, 100}, {100, 0, 100}}, "motorway", 11.0f)};
    WalkNetwork w;
    w.build(roads);
    CHECK(w.lines.size() == 3);
    int pavements = 0;
    for (std::size_t i = 0; i < w.lines.size(); ++i) {
        const auto& l = w.lines[i];
        if (std::fabs(l.pts.front().z) > 1.0 && std::fabs(l.pts.back().z) > 1.0 && l.pts.back().x > 40) {
            ++pavements;
            CHECK(std::fabs(std::fabs(l.pts.front().z) - (3.65 + 1.3)) < 1e-6);
        }
    }
    CHECK(pavements == 2);
    CHECK(std::fabs(w.point_at(0, 10.0).x - 10.0) < 1e-6 || std::fabs(w.point_at(0, 10.0).x - 40.0) < 1e-6 ||
          std::fabs(w.point_at(0, 10.0).z) > 1.0);
    auto ends = w.ends_near({50, 0, 0}, 5.0);
    CHECK(ends.size() == 3);  // both pavement ends and the start of the footway
    DVec3 d = w.direction_at(0, 1.0);
    CHECK(std::fabs(length(d) - 1.0) < 1e-9 && d.y == 0.0);
}

static void test_motorcycle(const fs::path& root) {
    PhysicsWorld phys;
    phys.init(1024, 1);
    phys.add_static(PhysicsWorld::box_shape({300, 0.5f, 300}), {0, -0.5, 0}, {}, 1.0f, 0);
    phys.optimize_broadphase();
    auto def = parse_vehicle(read_text(root / "data/vehicles/motorbike.json", 1 << 20));
    CHECK(def.controller == "motorcycle" && def.wheels.size() == 2);
    Vehicle v(phys);
    v.create(def, {0, 0.75, 0}, 0);
    for (int i = 0; i < 120; ++i) {  // 2 s at rest
        v.drive(0, 0, 0, true);
        phys.step(1.f / 60);
    }
    float rest_up = v.uprightness();
    for (int i = 0; i < 300; ++i) {  // 5 s accelerating straight ahead
        v.drive(0.6f, 0, 0, false);
        phys.step(1.f / 60);
    }
    float speed = v.forward_speed(), straight_up = v.uprightness();
    DVec3 p0;
    Quat q0;
    v.transform(p0, q0);
    float min_up = 1.f, turned = 0.f, right_lean = 0.f;
    Vec3 prev = q0.rotate({0, 0, -1});
    for (int i = 0; i < 240; ++i) {  // 4 s right turn (steer + = right); heading change accumulated per step
        v.drive(0.35f, 0, 0.25f, false);
        phys.step(1.f / 60);
        min_up = std::min(min_up, v.uprightness());
        DVec3 p1;
        Quat q1;
        v.transform(p1, q1);
        Vec3 f1 = q1.rotate({0, 0, -1});
        turned += std::atan2(prev.x * f1.z - prev.z * f1.x, prev.x * f1.x + prev.z * f1.z) * 180.f / kPi;  // + = right
        prev = f1;
        right_lean = q1.rotate({1, 0, 0}).y;  // < 0: the right side is down (leaning into a right turn)
    }
    std::printf("  motorbike: upright at rest %.3f, %.1f km/h after 5 s (upright %.3f), turned %.0f deg, min uprightness %.2f\n",
                rest_up, speed * 3.6f, straight_up, turned, min_up);
    CHECK(rest_up > 0.95f);          // held upright when stopped
    CHECK(speed > 8.f && straight_up > 0.95f);
    CHECK(turned > 30.f);            // it turns right...
    CHECK(right_lean < -0.1f);        // ...leaning to the right (into the turn)
    CHECK(min_up > 0.5f);            // ...leaning, without falling over
    CHECK(min_up < 0.995f);          // and it really leans into the turn
    // Bicycle on the same controller: light, slow, still held upright and stable in a turn.
    {
        auto bdef = parse_vehicle(read_text(root / "data/vehicles/bicycle.json", 1 << 20));
        PhysicsWorld bp;
        bp.init(1024, 1);
        bp.add_static(PhysicsWorld::box_shape({300, 0.5f, 300}), {0, -0.5, 0}, {}, 1.0f, 0);
        bp.optimize_broadphase();
        Vehicle b(bp);
        b.create(bdef, {0, 0.6, 0}, 0);
        for (int i = 0; i < 120; ++i) {
            b.drive(0, 0, 0, true);
            bp.step(1.f / 60);
        }
        float b_rest = b.uprightness();
        for (int i = 0; i < 600; ++i) {
            b.drive(1.f, 0, 0, false);
            bp.step(1.f / 60);
        }
        float b_speed = b.forward_speed(), b_min = 1.f;
        for (int i = 0; i < 180; ++i) {
            b.drive(0.6f, 0, 0.25f, false);
            bp.step(1.f / 60);
            b_min = std::min(b_min, b.uprightness());
        }
        std::printf("  bicycle: upright at rest %.3f, %.1f km/h after 10 s, min uprightness in a turn %.2f\n", b_rest, b_speed * 3.6f, b_min);
        CHECK(b_rest > 0.95f);
        CHECK(b_speed * 3.6f > 12.f && b_speed * 3.6f < 40.f);  // a bicycle, not a motorbike
        CHECK(b_min > 0.5f);
    }
    bool rejected = false;
    try {
        parse_vehicle(R"({"version": 1, "mass_kg": 200, "controller": "motorcycle", "wheels": [{"position": [0, 0.6, 0.7], "drive": true}, {"position": [0, 0.6, -0.7], "steer": true}]})");
    } catch (const std::exception&) {
        rejected = true;
    }
    CHECK(rejected);  // wheels listed rear first
}

int main(int argc, char** argv) {
    fs::path root = argc > 1 ? fs::path(argv[1]) : fs::current_path();
    struct T { const char* name; std::function<void()> fn; };
    T tests[] = {{"sha256", test_sha256},
                 {"log cabin joinery and door sweep", test_log_cabin},
                 {"golden fixture + Jolt shape", [&] { test_golden(root); }},
                 {"rope against anything solid", test_rope_body},
                 {"rope wound round anything solid", test_rope_wound},
                 {"rope follows the hand", test_rope_follows_the_hand},
                 {"triangulation", test_triangulation},
                 {"vehicle definitions", [&] { test_vehicle_defs(root); }},
                 {"character", test_character},
                 {"character gaits (movement realism)", test_character_gaits},
                 {"vehicle dynamics", [&] { test_vehicle(root); }},
                 {"vehicle stability (V1.2 V03)", [&] { test_vehicle_stability(root); }},
                 {"vehicle geometry + render transforms (V1.2 V01/V02/V04)", [&] { test_vehicle_geometry(root); }},
                 {"vehicle recovery (V1.2 V03)", [&] { test_vehicle_recovery(root); }},
                 {"vehicle slope spawn (V1.2 V03)", [&] { test_vehicle_slope_spawn(root); }},
                 {"vehicle water + exits (V1.2 V05/V06, AC-09)", [&] { test_vehicle_water(root); }},
                 {"swim orientation (V1.2 C01)", test_swim_orientation},
                 {"save", [&] { test_save(fs::temp_directory_path() / "bobbin_runtime_tests"); }},
                 {"animation", test_animation},
                 {"character package (V1.2 humanoid standard)", [&] { test_character_package(root); }},
                 {"skinned mesh (ADR-018)", [&] { test_skinned_mesh(root); }},
                 {"library clips (Ayse motion library)", test_library_package},
                 {"foot IK (V1.2)", [&] { test_foot_ik(root); }},
                 {"running knees bend forward", test_running_knees},
                 {"traffic lanes + driver (V1.2)", [&] { test_traffic(root); }},
                 {"motorcycle (V1.2)", [&] { test_motorcycle(root); }},
                 {"pedestrian walk network (V1.2)", test_walk_network},
                 {"portals", test_portals},
                 {"settings", [&] { test_settings(fs::temp_directory_path() / "bobbin_settings_tests"); }}};
    for (auto& t : tests) {
        int before = g_failures;
        std::printf("[%s]\n", t.name);
        try {
            t.fn();
        } catch (const std::exception& e) {
            ++g_failures;
            std::printf("  EXCEPTION %s\n", e.what());
        }
        std::printf("  %s\n", g_failures == before ? "ok" : "FAILED");
    }
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
