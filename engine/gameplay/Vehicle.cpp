#include "Vehicle.hpp"

#include <Jolt/Jolt.h>

#include <algorithm>

#include <Jolt/Physics/Body/BodyCreationSettings.h>
#include <Jolt/Physics/Collision/Shape/BoxShape.h>
#include <Jolt/Physics/Collision/Shape/OffsetCenterOfMassShape.h>
#include <Jolt/Physics/Collision/Shape/RotatedTranslatedShape.h>
#include <Jolt/Physics/PhysicsSystem.h>
#include <Jolt/Physics/Vehicle/VehicleCollisionTester.h>
#include <Jolt/Physics/Vehicle/VehicleConstraint.h>
#include <Jolt/Physics/Vehicle/MotorcycleController.h>
#include <Jolt/Physics/Vehicle/WheeledVehicleController.h>
#include <nlohmann/json.hpp>

namespace bm {

using json = nlohmann::json;

namespace {
float num(const json& o, const char* key, float def, float lo, float hi) {
    if (!o.contains(key)) return def;
    const json& v = o[key];
    require(v.is_number(), std::string("vehicle: expected number for ") + key);
    double d = v.get<double>();
    require(std::isfinite(d) && d >= lo && d <= hi, std::string("vehicle: value out of range for ") + key);
    return float(d);
}
Vec3 vec(const json& v, const char* what) {
    require(v.is_array() && v.size() == 3, std::string("vehicle: expected 3-vector for ") + what);
    Vec3 r;
    for (int i = 0; i < 3; ++i) {
        require(v[i].is_number() && std::isfinite(v[i].get<double>()) && std::fabs(v[i].get<double>()) < 100,
                std::string("vehicle: invalid component in ") + what);
        r[i] = v[i].get<float>();
    }
    return r;
}
JPH::Vec3 jv(const Vec3& v) { return JPH::Vec3(v.x, v.y, v.z); }
}  // namespace

VehicleDef parse_vehicle(const std::string& text) {
    json j;
    try {
        j = json::parse(text);
    } catch (const std::exception& e) {
        throw DataError(std::string("vehicle: invalid JSON: ") + e.what());
    }
    require(j.is_object() && j.value("version", 0) == 1, "vehicle: version must be 1");
    VehicleDef d;
    d.name = j.value("name", std::string("vehicle"));
    require(j.contains("mass_kg"), "vehicle: mass_kg required");
    d.mass_kg = num(j, "mass_kg", 0, 50, 40000);
    if (j.contains("body")) {
        d.body_half_extents = vec(j["body"].at("half_extents"), "body.half_extents");
        d.body_offset = vec(j["body"].value("offset", json::array({0, 0.65, 0})), "body.offset");
        for (int i = 0; i < 3; ++i) require(d.body_half_extents[i] > 0.05f, "vehicle: body extents must be positive");
    }
    if (j.contains("center_of_mass_offset")) d.com_offset = vec(j["center_of_mass_offset"], "center_of_mass_offset");
    const json engine = j.value("engine", json::object());
    d.max_torque_nm = num(engine, "max_torque_nm", d.max_torque_nm, 1, 20000);
    d.min_rpm = num(engine, "min_rpm", d.min_rpm, 100, 5000);
    d.max_rpm = num(engine, "max_rpm", d.max_rpm, 1000, 20000);
    require(d.max_rpm > d.min_rpm, "vehicle: max_rpm must exceed min_rpm");
    const json tr = j.value("transmission", json::object());
    if (tr.contains("gear_ratios")) {
        d.gear_ratios.clear();
        require(tr["gear_ratios"].is_array() && !tr["gear_ratios"].empty() && tr["gear_ratios"].size() <= 10, "vehicle: gear_ratios");
        for (const auto& g : tr["gear_ratios"]) {
            require(g.is_number() && std::isfinite(g.get<double>()) && g.get<double>() > 0.1 && g.get<double>() < 20, "vehicle: gear ratio");
            d.gear_ratios.push_back(g.get<float>());
        }
    }
    d.reverse_ratio = -std::fabs(num(tr, "reverse_ratio", d.reverse_ratio, -20, 20));
    require(std::fabs(d.reverse_ratio) > 0.1f, "vehicle: reverse ratio");
    d.differential_ratio = num(tr, "differential_ratio", d.differential_ratio, 0.5f, 20);
    const json br = j.value("brakes", json::object());
    d.brake_torque_nm = num(br, "max_brake_torque_nm", d.brake_torque_nm, 0, 100000);
    d.handbrake_torque_nm = num(br, "handbrake_torque_nm", d.handbrake_torque_nm, 0, 100000);
    d.max_steer_deg = num(j.value("steering", json::object()), "max_angle_deg", d.max_steer_deg, 0, 70);
    d.max_pitch_roll_deg = num(j, "max_pitch_roll_deg", d.max_pitch_roll_deg, 10, 180);
    const json su = j.value("suspension", json::object());
    d.susp_min = num(su, "min_length", d.susp_min, 0, 3);
    d.susp_max = num(su, "max_length", d.susp_max, 0.01f, 3);
    require(d.susp_max > d.susp_min, "vehicle: suspension max_length must exceed min_length");
    d.susp_frequency = num(su, "frequency_hz", d.susp_frequency, 0.1f, 20);
    d.susp_damping = num(su, "damping", d.susp_damping, 0, 5);
    const json ty = j.value("tyres", json::object());
    d.wheel_radius = num(ty, "radius", d.wheel_radius, 0.05f, 2);
    d.wheel_width = num(ty, "width", d.wheel_width, 0.02f, 1.5f);
    d.longitudinal_friction = num(ty, "longitudinal_friction", d.longitudinal_friction, 0.05f, 5);
    d.lateral_friction = num(ty, "lateral_friction", d.lateral_friction, 0.05f, 5);
    d.anti_roll_stiffness = num(su, "anti_roll_stiffness", d.anti_roll_stiffness, 0, 5000);
    const json wa = j.value("water", json::object());
    d.wading_depth = num(wa, "wading_depth", d.wading_depth, 0.05f, 5);
    d.buoyancy_fraction = num(wa, "buoyancy_fraction", d.buoyancy_fraction, 0, 3);
    require(j.contains("wheels") && j["wheels"].is_array(), "vehicle: wheels required");
    for (const auto& w : j["wheels"]) {
        WheelDef wd;
        wd.position = vec(w.at("position"), "wheel.position");
        wd.steer = w.value("steer", false);
        wd.drive = w.value("drive", false);
        wd.handbrake = w.value("handbrake", false);
        d.wheels.push_back(wd);
    }
    d.controller = j.value("controller", std::string("car"));
    require(d.controller == "car" || d.controller == "motorcycle", "vehicle: controller must be \"car\" or \"motorcycle\"");
    bool any_drive = false;
    for (const auto& w : d.wheels) any_drive |= w.drive;
    require(any_drive, "vehicle: at least one driven wheel");
    if (d.controller == "motorcycle") {
        // Two in-line wheels: [0] front (steers), [1] rear (drives).
        require(d.wheels.size() == 2, "vehicle: a motorcycle has exactly 2 wheels (front, rear)");
        require(d.wheels[0].position.z < d.wheels[1].position.z, "vehicle: motorcycle wheels must be listed front (-Z) then rear");
        require(d.wheels[0].steer && !d.wheels[1].steer, "vehicle: a motorcycle steers with the front wheel only");
        require(d.wheels[1].drive && !d.wheels[0].drive, "vehicle: a motorcycle drives the rear wheel only");
        require(std::fabs(d.wheels[0].position.x) < 0.05f && std::fabs(d.wheels[1].position.x) < 0.05f,
                "vehicle: motorcycle wheels must be on the centre line (x = 0)");
        if (j.contains("motorcycle")) {
            d.caster_deg = num(j["motorcycle"], "caster_deg", d.caster_deg, 0, 45);
            d.max_lean_deg = num(j["motorcycle"], "max_lean_deg", d.max_lean_deg, 5, 60);
            d.lean_spring = num(j["motorcycle"], "lean_spring", d.lean_spring, 10, 100000);
            d.lean_damping = num(j["motorcycle"], "lean_damping", d.lean_damping, 1, 20000);
        }
        d.anti_roll_stiffness = 0;  // no axle pairs
    } else {
        require(d.wheels.size() >= 2 && d.wheels.size() <= 8 && d.wheels.size() % 2 == 0, "vehicle: wheel count must be 2, 4, 6 or 8");
        // Wheels are paired left/right in order: (0,1), (2,3)... The differential references these indices.
        for (size_t i = 0; i < d.wheels.size(); i += 2) {
            require(d.wheels[i].drive == d.wheels[i + 1].drive, "vehicle: driven wheels must be paired left/right");
            require(d.wheels[i].position.x < d.wheels[i + 1].position.x, "vehicle: wheel pairs must be listed left then right");
        }
    }
    if (j.contains("seat")) d.seat = vec(j["seat"], "seat");
    if (j.contains("exits")) {
        require(j["exits"].is_array() && j["exits"].size() <= 8, "vehicle: exits");
        for (const auto& e : j["exits"]) d.exits.push_back(vec(e, "exit"));
    }
    if (d.exits.empty()) d.exits = {{1.5f, 0.05f, 0.f}, {-1.5f, 0.05f, 0.f}, {0.f, 0.05f, 3.f}};
    if (j.contains("visual")) {
        const json& vis = j["visual"];
        require(vis.is_object(), "vehicle: visual must be an object");
        auto uuid = [](const json& v, const char* what) {
            require(v.is_string() && v.get<std::string>().size() == 36, std::string("vehicle: visual ") + what + " must be an asset UUID");
            return v.get<std::string>();
        };
        if (vis.contains("body")) d.visual_body = uuid(vis["body"], "body");
        if (vis.contains("wheels")) {
            require(vis["wheels"].is_array() && vis["wheels"].size() == d.wheels.size(), "vehicle: visual wheels must list one asset per wheel");
            for (const auto& w : vis["wheels"]) d.visual_wheels.push_back(uuid(w, "wheel"));
        }
        d.hide_driver = vis.value("hide_driver", false);
    }
    if (j.contains("paint")) {
        Vec3 c = vec(j["paint"], "paint");
        for (int i = 0; i < 3; ++i) d.paint[i] = clampf(c[i], 0, 1);
    }
    return d;
}

float static_wheel_center_y(const VehicleDef& d, const WheelDef& w) {
    float omega = 2 * kPi * d.susp_frequency;
    float compression = 9.81f / (omega * omega);
    float length = clampf(d.susp_max - compression, d.susp_min, d.susp_max);
    return w.position.y - length;
}

std::vector<BodyBox> placeholder_body_boxes(const VehicleDef& d) {
    std::vector<BodyBox> out;
    const Vec3 h = d.body_half_extents, o = d.body_offset;
    if (d.controller == "motorcycle" && d.wheels.size() == 2) {
        // Placeholder bike (V1.2): frame/engine between the wheels, tank, seat, fork and handlebar.
        const auto& fw = d.wheels[0];
        const auto& rw = d.wheels[1];
        float fy = static_wheel_center_y(d, fw), ry = static_wheel_center_y(d, rw), r = d.wheel_radius;
        auto box = [&](Vec3 c, Vec3 half, std::uint32_t slot) { out.push_back({c, half, slot}); };
        float z0 = fw.position.z + r + 0.04f, z1 = rw.position.z - r - 0.04f;
        float cy = 0.5f * (fy + ry);
        if (z1 > z0) box({0, cy, 0.5f * (z0 + z1)}, {0.14f, 0.2f, 0.5f * (z1 - z0)}, 2);       // engine + frame
        box({0, cy + 0.36f, fw.position.z + r + 0.22f}, {0.17f, 0.12f, 0.24f}, 0);             // tank
        box({0, cy + 0.33f, 0.5f * (fw.position.z + rw.position.z) + 0.35f}, {0.14f, 0.06f, 0.32f}, 2);  // seat
        box({0, ry + 0.12f, rw.position.z - 0.1f}, {0.12f, 0.08f, 0.32f}, 0);                  // tail over the rear wheel
        box({0, fy + 0.35f, fw.position.z + 0.12f}, {0.05f, 0.4f, 0.05f}, 2);                  // fork
        box({0, fy + 0.78f, fw.position.z + 0.18f}, {0.36f, 0.025f, 0.025f}, 2);               // handlebar
        box({0, fy + 0.62f, fw.position.z + 0.02f}, {0.09f, 0.07f, 0.03f}, 3);                 // headlight
        box({0, ry + 0.22f, rw.position.z + 0.2f}, {0.08f, 0.03f, 0.02f}, 4);                  // tail light
        return out;
    }
    const float bottom = o.y - h.y, top = o.y + h.y, height = 2 * h.y;
    const float belt = bottom + 0.55f * height;
    // Axles (unique wheel z) and the arch above each: wheel top at static height plus clearance.
    std::vector<std::pair<float, float>> arches;  // z, arch top y
    for (const auto& w : d.wheels) {
        float top_y = static_wheel_center_y(d, w) + d.wheel_radius + 0.05f;
        bool merged = false;
        for (auto& a : arches)
            if (std::fabs(a.first - w.position.z) < 0.05f) {
                a.second = std::max(a.second, top_y);
                merged = true;
            }
        if (!merged) arches.push_back({w.position.z, top_y});
    }
    std::sort(arches.begin(), arches.end());
    const float gap = d.wheel_radius + 0.08f;
    auto box = [&](float x0, float x1, float y0, float y1, float z0, float z1, std::uint32_t slot) {
        if (x1 - x0 < 1e-3f || y1 - y0 < 1e-3f || z1 - z0 < 1e-3f) return;
        out.push_back({{0.5f * (x0 + x1), 0.5f * (y0 + y1), 0.5f * (z0 + z1)}, {0.5f * (x1 - x0), 0.5f * (y1 - y0), 0.5f * (z1 - z0)}, slot});
    };
    // Lower body: full-height sections between arches, a band above each arch.
    float z = o.z - h.z;
    for (const auto& a : arches) {
        float a0 = std::max(o.z - h.z, a.first - gap), a1 = std::min(o.z + h.z, a.first + gap);
        box(-h.x, h.x, bottom, belt, z, a0, 0);
        box(-h.x, h.x, std::min(belt, a.second), belt, a0, a1, 0);
        z = a1;
    }
    box(-h.x, h.x, bottom, belt, z, o.z + h.z, 0);
    // Glasshouse (glass) set back from the bonnet, roof panel, bumpers.
    const float cabin0 = o.z - 0.35f * h.z, cabin1 = o.z + 0.85f * h.z;
    box(-0.9f * h.x, 0.9f * h.x, belt, top - 0.04f, cabin0, cabin1, 1);
    box(-0.88f * h.x, 0.88f * h.x, top - 0.04f, top, cabin0 + 0.03f, cabin1 - 0.03f, 0);
    box(-0.98f * h.x, 0.98f * h.x, bottom, bottom + 0.16f, o.z - h.z, o.z - h.z + 0.08f, 2);
    box(-0.98f * h.x, 0.98f * h.x, bottom, bottom + 0.16f, o.z + h.z - 0.08f, o.z + h.z, 2);
    // V1.2: headlights (slot 3) and tail lights (slot 4), glowing at night.
    const float lamp_y0 = bottom + 0.22f, lamp_y1 = std::min(belt, bottom + 0.36f);
    for (float sx : {-1.f, 1.f}) {
        box(sx > 0 ? 0.55f * h.x : -0.9f * h.x, sx > 0 ? 0.9f * h.x : -0.55f * h.x, lamp_y0, lamp_y1, o.z - h.z - 0.02f, o.z - h.z + 0.02f, 3);
        box(sx > 0 ? 0.6f * h.x : -0.9f * h.x, sx > 0 ? 0.9f * h.x : -0.6f * h.x, lamp_y0, lamp_y1, o.z + h.z - 0.02f, o.z + h.z + 0.02f, 4);
    }
    return out;
}

struct Vehicle::Impl {
    JPH::Ref<JPH::VehicleConstraint> constraint;
    JPH::WheeledVehicleController* controller = nullptr;
};

Vehicle::Vehicle(PhysicsWorld& physics) : d_(std::make_unique<Impl>()), physics_(physics) {}
Vehicle::~Vehicle() { destroy(); }
bool Vehicle::valid() const { return body_ != 0xffffffffu; }

void Vehicle::create(const VehicleDef& def, const DVec3& pos, float yaw) {
    destroy();
    def_ = def;
    auto& sys = physics_.system();
    auto& bi = sys.GetBodyInterface();
    JPH::Ref<JPH::Shape> box = JPH::RotatedTranslatedShapeSettings(jv(def.body_offset), JPH::Quat::sIdentity(),
                                                                   new JPH::BoxShape(jv(def.body_half_extents), 0.05f))
                                   .Create()
                                   .Get();
    JPH::Ref<JPH::Shape> shape = JPH::OffsetCenterOfMassShapeSettings(jv(def.com_offset), box).Create().Get();
    Quat q = Quat::yaw(yaw);
    JPH::BodyCreationSettings bs(shape, JPH::RVec3(pos.x, pos.y, pos.z), JPH::Quat(q.x, q.y, q.z, q.w), JPH::EMotionType::Dynamic,
                                 layers::kMoving);
    bs.mOverrideMassProperties = JPH::EOverrideMassProperties::CalculateInertia;
    bs.mMassPropertiesOverride.mMass = def.mass_kg;
    bs.mUserData = (2ull << 40);
    JPH::Body* body = bi.CreateBody(bs);
    require(body != nullptr, "vehicle: body limit");
    bi.AddBody(body->GetID(), JPH::EActivation::Activate);
    body_ = body->GetID().GetIndexAndSequenceNumber();

    JPH::VehicleConstraintSettings vs;
    vs.mUp = JPH::Vec3(0, 1, 0);
    vs.mForward = JPH::Vec3(0, 0, -1);
    vs.mMaxPitchRollAngle = JPH::DegreesToRadians(def.max_pitch_roll_deg);
    for (const auto& w : def.wheels) {
        auto* ws = new JPH::WheelSettingsWV;
        ws->mPosition = jv(w.position);
        ws->mWheelForward = JPH::Vec3(0, 0, -1);  // our vehicle frame faces -Z (Jolt's default is +Z)
        ws->mSuspensionMinLength = def.susp_min;
        ws->mSuspensionMaxLength = def.susp_max;
        ws->mSuspensionSpring.mFrequency = def.susp_frequency;
        ws->mSuspensionSpring.mDamping = def.susp_damping;
        ws->mRadius = def.wheel_radius;
        ws->mWidth = def.wheel_width;
        ws->mMaxSteerAngle = w.steer ? JPH::DegreesToRadians(def.max_steer_deg) : 0.f;
        if (def.controller == "motorcycle" && w.steer) {
            // Caster: the fork leans back, so the suspension runs down and forward (-Z is forward).
            ws->mSuspensionDirection = JPH::Vec3(0, -1, -std::tan(JPH::DegreesToRadians(def.caster_deg))).Normalized();
            ws->mSteeringAxis = -ws->mSuspensionDirection;
        }
        ws->mMaxBrakeTorque = def.brake_torque_nm;
        ws->mMaxHandBrakeTorque = w.handbrake ? def.handbrake_torque_nm : 0.f;
        ws->mLongitudinalFriction.Clear();
        ws->mLongitudinalFriction.Reserve(3);
        ws->mLongitudinalFriction.AddPoint(0.0f, 0.0f);
        ws->mLongitudinalFriction.AddPoint(0.06f, 1.2f * def.longitudinal_friction);
        ws->mLongitudinalFriction.AddPoint(0.2f, 1.0f * def.longitudinal_friction);
        ws->mLateralFriction.Clear();
        ws->mLateralFriction.Reserve(3);
        ws->mLateralFriction.AddPoint(0.0f, 0.0f);
        ws->mLateralFriction.AddPoint(3.0f, 1.2f * def.lateral_friction);
        ws->mLateralFriction.AddPoint(20.0f, 1.0f * def.lateral_friction);
        vs.mWheels.push_back(ws);
    }
    const bool bike = def.controller == "motorcycle";
    JPH::WheeledVehicleControllerSettings* cs = nullptr;
    if (bike) {
        auto* ms = new JPH::MotorcycleControllerSettings;
        ms->mMaxLeanAngle = JPH::DegreesToRadians(def.max_lean_deg);
        ms->mLeanSpringConstant = def.lean_spring;
        ms->mLeanSpringDamping = def.lean_damping;
        cs = ms;
    } else {
        cs = new JPH::WheeledVehicleControllerSettings;
    }
    cs->mEngine.mMaxTorque = def.max_torque_nm;
    cs->mEngine.mMinRPM = def.min_rpm;
    cs->mEngine.mMaxRPM = def.max_rpm;
    cs->mTransmission.mMode = JPH::ETransmissionMode::Auto;
    cs->mTransmission.mGearRatios.clear();
    for (float g : def.gear_ratios) cs->mTransmission.mGearRatios.push_back(g);
    cs->mTransmission.mReverseGearRatios = {def.reverse_ratio};
    cs->mDifferentials.clear();
    int driven_pairs = 0;
    for (size_t i = 0; i < def.wheels.size(); i += 2) driven_pairs += def.wheels[i].drive;
    if (bike) {  // one driven wheel: a differential with no left wheel (Jolt motorcycle sample)
        JPH::VehicleDifferentialSettings diff;
        diff.mLeftWheel = -1;
        diff.mRightWheel = 1;
        diff.mDifferentialRatio = def.differential_ratio;
        diff.mEngineTorqueRatio = 1.f;
        cs->mDifferentials.push_back(diff);
    }
    for (size_t i = 0; !bike && i < def.wheels.size(); i += 2) {
        if (!def.wheels[i].drive) continue;
        JPH::VehicleDifferentialSettings diff;
        diff.mLeftWheel = int(i);
        diff.mRightWheel = int(i + 1);
        diff.mDifferentialRatio = def.differential_ratio;
        diff.mEngineTorqueRatio = 1.f / float(driven_pairs);
        cs->mDifferentials.push_back(diff);
    }
    for (size_t i = 0; !bike && i + 1 < def.wheels.size(); i += 2) {
        if (def.anti_roll_stiffness <= 0) break;
        JPH::VehicleAntiRollBar bar;
        bar.mLeftWheel = int(i);
        bar.mRightWheel = int(i + 1);
        bar.mStiffness = def.anti_roll_stiffness;
        vs.mAntiRollBars.push_back(bar);
    }
    vs.mController = cs;
    d_->constraint = new JPH::VehicleConstraint(*body, vs);
    // Motorcycle tyres are rounded (convex radius = half the width) so the bike can lean on them.
    d_->constraint->SetVehicleCollisionTester(new JPH::VehicleCollisionTesterCastCylinder(layers::kMoving, bike ? 1.0f : 0.05f));
    sys.AddConstraint(d_->constraint);
    sys.AddStepListener(d_->constraint);
    d_->controller = static_cast<JPH::WheeledVehicleController*>(d_->constraint->GetController());
    flooded_ = false;
    store_previous();
}

void Vehicle::destroy() {
    if (!valid()) return;
    auto& sys = physics_.system();
    sys.RemoveStepListener(d_->constraint);
    sys.RemoveConstraint(d_->constraint);
    d_->constraint = nullptr;
    d_->controller = nullptr;
    auto& bi = sys.GetBodyInterface();
    bi.RemoveBody(JPH::BodyID(body_));
    bi.DestroyBody(JPH::BodyID(body_));
    body_ = 0xffffffffu;
}

void Vehicle::drive(float throttle, float brake, float steer, bool handbrake) {
    if (!valid()) return;
    float forward = throttle > 0.01f ? throttle : (brake > 0.01f ? -brake : 0.f);
    float brake_out = 0.f;
    if (def_.controller == "motorcycle" && forward < 0.f) {  // motorbikes have no reverse gear: brake only
        brake_out = -forward;
        forward = 0.f;
    }
    // Pressing the opposite direction while moving brakes first, then reverses (Jolt sample logic).
    if (previous_forward_ * forward < 0.f) {
        float v = forward_speed();
        if ((forward > 0 && v < -0.1f) || (forward < 0 && v > 0.1f)) {
            forward = 0;
            brake_out = 1;
        } else {
            previous_forward_ = forward;
        }
    }
    if (flooded_) forward = 0;  // stalled: water reached the air intake
    d_->controller->SetDriverInput(forward, clampf(steer, -1, 1), brake_out, handbrake ? 1.f : 0.f);
    if (forward != 0 || steer != 0 || brake_out != 0 || handbrake)
        physics_.system().GetBodyInterface().ActivateBody(JPH::BodyID(body_));
}

void Vehicle::transform(DVec3& pos, Quat& rot) const {
    physics_.body_transform(body_, pos, rot);
}

void Vehicle::store_previous() {
    if (valid()) transform(prev_pos, prev_rot);
}

void Vehicle::interpolated(float alpha, DVec3& pos, Quat& rot) const {
    DVec3 p;
    Quat q;
    transform(p, q);
    pos = lerp(prev_pos, p, double(alpha));
    rot = slerp(prev_rot, q, alpha);
}

void Vehicle::wheel_local_transform(std::size_t i, Vec3& pos, Quat& rot) const {
    JPH::Mat44 m = d_->constraint->GetWheelLocalTransform(JPH::uint(i), JPH::Vec3::sAxisX(), JPH::Vec3::sAxisY());
    JPH::Vec3 t = m.GetTranslation();
    JPH::Quat q = m.GetQuaternion();
    pos = {t.GetX(), t.GetY(), t.GetZ()};
    rot = {q.GetX(), q.GetY(), q.GetZ(), q.GetW()};
}

float Vehicle::uprightness() const {
    DVec3 p;
    Quat q;
    transform(p, q);
    return q.rotate({0, 1, 0}).y;
}

float Vehicle::lowest_wheel_point() const {
    float low = 0;
    for (const auto& w : def_.wheels) low = std::min(low, w.position.y - def_.susp_max - def_.wheel_radius);
    return low;
}

void Vehicle::recover(double ground_y) {
    if (!valid()) return;
    DVec3 p;
    Quat q;
    transform(p, q);
    // Keep the heading (yaw of the forward axis projected on the ground plane).
    Vec3 f = q.rotate({0, 0, -1});
    float yaw = std::hypot(f.x, f.z) > 1e-3f ? std::atan2(-f.x, -f.z) : 0.f;
    place({p.x, ground_y - lowest_wheel_point() + 0.05, p.z}, yaw);
}

void Vehicle::place(const DVec3& to, float yaw) {
    if (!valid()) return;
    Quat up = Quat::yaw(yaw);
    auto& bi = physics_.system().GetBodyInterface();
    JPH::BodyID id(body_);
    bi.SetPositionAndRotation(id, JPH::RVec3(to.x, to.y, to.z), JPH::Quat(up.x, up.y, up.z, up.w), JPH::EActivation::Activate);
    bi.SetLinearAndAngularVelocity(id, JPH::Vec3::sZero(), JPH::Vec3::sZero());
    // Wheels spun up freely while off the ground would launch the car on touchdown.
    for (JPH::Wheel* w : d_->constraint->GetWheels()) w->SetAngularVelocity(0);
    d_->controller->GetEngine().SetCurrentRPM(def_.min_rpm);
    d_->controller->SetDriverInput(0, 0, 0, 1);  // placed at rest with the handbrake on
    prev_pos = to;
    prev_rot = up;
}

void Vehicle::freeze() {
    if (valid()) physics_.system().GetBodyInterface().DeactivateBody(JPH::BodyID(body_));
}

void Vehicle::thaw() {
    if (valid()) physics_.system().GetBodyInterface().ActivateBody(JPH::BodyID(body_));
}

float Vehicle::apply_water(double surface_y, bool in_water, float dt) {
    if (!valid()) return 0;
    DVec3 p;
    Quat q;
    transform(p, q);
    float depth = in_water ? float(surface_y - p.y) : 0.f;  // water surface above the vehicle frame origin
    if (depth > def_.wading_depth) flooded_ = true;
    if (depth <= 0) return depth;
    auto& bi = physics_.system().GetBodyInterface();
    JPH::BodyID id(body_);
    // Box-volume buoyancy on the body: fraction of the body box height below the surface.
    float bottom = def_.body_offset.y - def_.body_half_extents.y, height = 2 * def_.body_half_extents.y;
    float sub = clampf((depth - bottom) / height, 0, 1);
    const float g = 9.81f;
    JPH::Vec3 v = bi.GetLinearVelocity(id), w = bi.GetAngularVelocity(id);
    if (sub > 0) {
        float lift = def_.buoyancy_fraction * def_.mass_kg * g * sub;
        // Buoyancy acts at the submerged volume's centre, above the centre of mass: a righting moment.
        Vec3 c_local = def_.body_offset + Vec3{0, -def_.body_half_extents.y + 0.5f * sub * height, 0};
        DVec3 c = p + DVec3(q.rotate(c_local));
        bi.AddForce(id, JPH::Vec3(0, lift, 0), JPH::RVec3(c.x, c.y, c.z), JPH::EActivation::Activate);
    }
    // Water drag (linear + quadratic) and rotational damping grow with immersion; a car in a canal
    // slows to a crawl instead of driving through it at road speed.
    float immersion = clampf(depth / std::max(0.1f, def_.wading_depth), 0, 3);
    float k = def_.mass_kg * (0.8f + 0.6f * length(Vec3{v.GetX(), v.GetY(), v.GetZ()})) * immersion;
    JPH::Vec3 drag = -v * k;
    // Never reverse the velocity within one tick.
    float max_k = def_.mass_kg / std::max(dt, 1e-3f);
    if (k > max_k) drag = -v * max_k;
    bi.AddForce(id, drag, JPH::EActivation::Activate);
    bi.SetAngularVelocity(id, w * std::max(0.f, 1.f - 1.5f * immersion * dt));
    return depth;
}

void Vehicle::wheel_transform(std::size_t i, DVec3& pos, Quat& rot) const {
    JPH::RMat44 m = d_->constraint->GetWheelWorldTransform(JPH::uint(i), JPH::Vec3::sAxisX(), JPH::Vec3::sAxisY());
    JPH::RVec3 t = m.GetTranslation();
    JPH::Quat q = m.GetQuaternion();
    pos = {t.GetX(), t.GetY(), t.GetZ()};
    rot = {q.GetX(), q.GetY(), q.GetZ(), q.GetW()};
}

DVec3 Vehicle::to_world(const Vec3& local) const {
    DVec3 p;
    Quat q;
    transform(p, q);
    return p + DVec3(q.rotate(local));
}
DVec3 Vehicle::seat_position() const { return to_world(def_.seat); }

float Vehicle::forward_speed() const {
    if (!valid()) return 0;
    auto& bi = physics_.system().GetBodyInterface();
    JPH::Vec3 v = bi.GetLinearVelocity(JPH::BodyID(body_));
    JPH::Quat q = bi.GetRotation(JPH::BodyID(body_));
    return (q.Conjugated() * v).GetZ() * -1.f;
}
float Vehicle::rpm() const { return d_->controller ? d_->controller->GetEngine().GetCurrentRPM() : 0; }
int Vehicle::gear() const { return d_->controller ? d_->controller->GetTransmission().GetCurrentGear() : 0; }

bool Vehicle::find_exit(float half_height, float radius, DVec3& out, const std::function<bool(const DVec3&)>& unsafe) const {
    for (const auto& e : def_.exits) {
        DVec3 feet = to_world(e);
        // Settle onto the ground below the marker.
        RayHit hit;
        if (physics_.raycast(feet + DVec3{0, 1.0, 0}, {0, -2.5f, 0}, hit, false)) feet.y = hit.point.y;
        else continue;  // no ground: unsafe
        DVec3 center = feet + DVec3{0, half_height + radius + 0.05, 0};
        if (physics_.overlaps_capsule(center, half_height, radius)) continue;
        if (unsafe && unsafe(feet)) continue;
        out = feet;
        return true;
    }
    return false;
}

bool Vehicle::find_water_exit(float half_height, float radius, double swim_feet_below_surface,
                              const std::function<bool(const DVec3&, double&)>& water_at, DVec3& out) const {
    if (!valid() || !water_at) return false;
    std::vector<Vec3> candidates = def_.exits;
    float top = def_.body_offset.y + def_.body_half_extents.y;
    candidates.push_back({0, top + 0.1f, 0});  // out through the roof / window
    for (const auto& e : candidates) {
        DVec3 p = to_world(e);
        double surface = 0;
        if (!water_at(p, surface)) continue;
        DVec3 feet{p.x, surface - swim_feet_below_surface, p.z};
        if (&e == &candidates.back()) feet.y = std::max(feet.y, p.y);  // roof: never inside the car
        DVec3 center = feet + DVec3{0, half_height + radius + 0.02, 0};
        if (physics_.overlaps_capsule(center, half_height, radius)) continue;
        out = feet;
        return true;
    }
    return false;
}

}  // namespace bm
