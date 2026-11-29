#include "Vehicle.hpp"

#include <Jolt/Jolt.h>

#include <Jolt/Physics/Body/BodyCreationSettings.h>
#include <Jolt/Physics/Collision/Shape/BoxShape.h>
#include <Jolt/Physics/Collision/Shape/OffsetCenterOfMassShape.h>
#include <Jolt/Physics/Collision/Shape/RotatedTranslatedShape.h>
#include <Jolt/Physics/PhysicsSystem.h>
#include <Jolt/Physics/Vehicle/VehicleCollisionTester.h>
#include <Jolt/Physics/Vehicle/VehicleConstraint.h>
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
    require(j.contains("wheels") && j["wheels"].is_array(), "vehicle: wheels required");
    for (const auto& w : j["wheels"]) {
        WheelDef wd;
        wd.position = vec(w.at("position"), "wheel.position");
        wd.steer = w.value("steer", false);
        wd.drive = w.value("drive", false);
        wd.handbrake = w.value("handbrake", false);
        d.wheels.push_back(wd);
    }
    require(d.wheels.size() >= 2 && d.wheels.size() <= 8 && d.wheels.size() % 2 == 0, "vehicle: wheel count must be 2, 4, 6 or 8");
    bool any_drive = false;
    for (const auto& w : d.wheels) any_drive |= w.drive;
    require(any_drive, "vehicle: at least one driven wheel");
    // Wheels are paired left/right in order: (0,1), (2,3)... The differential references these indices.
    for (size_t i = 0; i < d.wheels.size(); i += 2) {
        require(d.wheels[i].drive == d.wheels[i + 1].drive, "vehicle: driven wheels must be paired left/right");
        require(d.wheels[i].position.x < d.wheels[i + 1].position.x, "vehicle: wheel pairs must be listed left then right");
    }
    if (j.contains("seat")) d.seat = vec(j["seat"], "seat");
    if (j.contains("exits")) {
        require(j["exits"].is_array() && j["exits"].size() <= 8, "vehicle: exits");
        for (const auto& e : j["exits"]) d.exits.push_back(vec(e, "exit"));
    }
    if (d.exits.empty()) d.exits = {{1.5f, 0.05f, 0.f}, {-1.5f, 0.05f, 0.f}, {0.f, 0.05f, 3.f}};
    if (j.contains("paint")) {
        Vec3 c = vec(j["paint"], "paint");
        for (int i = 0; i < 3; ++i) d.paint[i] = clampf(c[i], 0, 1);
    }
    return d;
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
    vs.mMaxPitchRollAngle = JPH::DegreesToRadians(60.f);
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
    auto* cs = new JPH::WheeledVehicleControllerSettings;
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
    for (size_t i = 0; i < def.wheels.size(); i += 2) {
        if (!def.wheels[i].drive) continue;
        JPH::VehicleDifferentialSettings diff;
        diff.mLeftWheel = int(i);
        diff.mRightWheel = int(i + 1);
        diff.mDifferentialRatio = def.differential_ratio;
        diff.mEngineTorqueRatio = 1.f / float(driven_pairs);
        cs->mDifferentials.push_back(diff);
    }
    vs.mController = cs;
    d_->constraint = new JPH::VehicleConstraint(*body, vs);
    d_->constraint->SetVehicleCollisionTester(new JPH::VehicleCollisionTesterCastCylinder(layers::kMoving, 0.05f));
    sys.AddConstraint(d_->constraint);
    sys.AddStepListener(d_->constraint);
    d_->controller = static_cast<JPH::WheeledVehicleController*>(d_->constraint->GetController());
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

}  // namespace bm
