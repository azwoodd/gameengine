// Drives the real CameraRig and compares its forward vector with the HUD bearing. No window, GPU or
// physics world. The one physics query CameraRig links against is never reached without a world.
#include <cmath>
#include <cstdio>
#include <cstdlib>

#include "forge/gameplay/MapView.hpp"
#include "gameplay/CameraRig.hpp"

float bm::PhysicsWorld::sphere_cast(const DVec3&, const Vec3&, float, std::uint32_t) const { std::abort(); }

int main() {
    using namespace forge::play;
    int bad = 0, checked = 0;
    double worst = 0;
    auto expect = [&](double a, double b) {
        const double off = std::abs(std::remainder(a - b, 360));
        worst = std::max(worst, off);
        bad += !(off < 1e-2);
        ++checked;
    };
    auto looking = [&](const bm::CameraRig& rig) {
        bm::Camera cam;
        rig.fill(cam);
        const double seen = bearing_to(0, 0, cam.forward.x, cam.forward.z);
        expect(seen, bearing_from_yaw(rig.yaw()));
        return seen;
    };
    for (auto mode : {bm::CameraMode::Follow, bm::CameraMode::Free}) {
        for (int deg = -360; deg <= 360; deg += 5) {
            bm::CameraRig rig;
            rig.set_mode(mode);
            rig.set_yaw(float(deg) * bm::kPi / 180.f);
            rig.update(1.f / 60, {}, {0, 0, 0}, 0, nullptr, 0);
            expect(looking(rig), -deg);
        }
        bm::CameraRig rig;
        rig.set_mode(mode);
        bm::InputState in;
        rig.update(1.f / 60, in, {0, 0, 0}, 0, nullptr, 0);
        expect(looking(rig), 0);   // yaw 0 looks along -Z, north
        in.look_x = bm::kPi / 2;   // mouse to the right
        rig.update(1.f / 60, in, {0, 0, 0}, 0, nullptr, 0);
        expect(looking(rig), 90);  // turns to the east, +X
        in.look_x = 0;
        in.move_y = 1;             // walking forward in the free camera moves east on the map
        const auto from = rig.position();
        for (int i = 0; i < 60; ++i) rig.update(1.f / 60, in, {0, 0, 0}, 0, nullptr, 0);
        if (mode == bm::CameraMode::Free) expect(bearing_to(from.x, from.z, rig.position().x, rig.position().z), 90);
    }
    std::printf("map_probe: %d checks, %d failed, worst bearing difference %.6f deg\n", checked, bad, worst);
    return bad != 0;
}
