#include "Input.hpp"

#include "core/Core.hpp"

#include <SDL3/SDL.h>
#include <nlohmann/json.hpp>

#include <cmath>

namespace bm {

InputSystem::InputSystem() { open_gamepads(); }
InputSystem::~InputSystem() {
    if (pad_) SDL_CloseGamepad(static_cast<SDL_Gamepad*>(pad_));
}

void InputSystem::open_gamepads() {
    if (pad_) return;
    int count = 0;
    SDL_JoystickID* ids = SDL_GetGamepads(&count);
    if (ids && count > 0) {
        pad_ = SDL_OpenGamepad(ids[0]);
        if (pad_) BM_INFO("gamepad connected: %s", SDL_GetGamepadName(static_cast<SDL_Gamepad*>(pad_)));
    }
    SDL_free(ids);
}

void InputSystem::set_mouse_captured(bool c) {
    captured_ = c;
    if (window_) SDL_SetWindowRelativeMouseMode(static_cast<SDL_Window*>(window_), c);
}

void InputSystem::begin_frame() {}

void InputSystem::handle_event(const SDL_Event& e, bool ui_kb, bool ui_mouse) {
    switch (e.type) {
        case SDL_EVENT_QUIT: quit_ = true; break;
        case SDL_EVENT_GAMEPAD_ADDED: open_gamepads(); break;
        case SDL_EVENT_GAMEPAD_REMOVED:
            if (pad_ && SDL_GetGamepadID(static_cast<SDL_Gamepad*>(pad_)) == e.gdevice.which) {
                SDL_CloseGamepad(static_cast<SDL_Gamepad*>(pad_));
                pad_ = nullptr;
                BM_INFO("gamepad disconnected");
                open_gamepads();
            }
            break;
        case SDL_EVENT_KEY_DOWN:
        case SDL_EVENT_KEY_UP: {
            if (ui_kb && !captured_) break;
            bool down = e.type == SDL_EVENT_KEY_DOWN;
            int sc = int(e.key.scancode);
            if (sc >= 0 && sc < 512) keys_[sc] = down;
            if (down && !e.key.repeat) {
                switch (e.key.scancode) {
                    case SDL_SCANCODE_E: case SDL_SCANCODE_F: edge_interact_ = true; break;
                    case SDL_SCANCODE_SPACE: edge_jump_ = true; break;
                    case SDL_SCANCODE_R: edge_reset_ = true; break;
                    case SDL_SCANCODE_F1: edge_debug_ = true; break;
                    case SDL_SCANCODE_F2: edge_free_ = true; break;
                    case SDL_SCANCODE_F5: edge_save_ = true; break;
                    case SDL_SCANCODE_F9: edge_load_ = true; break;
                    case SDL_SCANCODE_TAB: edge_cursor_ = true; break;
                    case SDL_SCANCODE_ESCAPE: edge_cursor_ = edge_escape_ = true; break;
                    default: break;
                }
            }
            break;
        }
        case SDL_EVENT_MOUSE_MOTION:
            if (captured_) {
                mouse_dx_ += e.motion.xrel;
                mouse_dy_ += e.motion.yrel;
            }
            break;
        case SDL_EVENT_MOUSE_BUTTON_DOWN:
            if (!captured_ && !ui_mouse && e.button.button == SDL_BUTTON_LEFT) set_mouse_captured(true);
            break;
        default: break;
    }
}

InputState InputSystem::sample(float dt) {
    InputState s;
    auto key = [&](SDL_Scancode k) { return keys_[k]; };
    s.move_y = float(key(SDL_SCANCODE_W) || key(SDL_SCANCODE_UP)) - float(key(SDL_SCANCODE_S) || key(SDL_SCANCODE_DOWN));
    s.move_x = float(key(SDL_SCANCODE_D) || key(SDL_SCANCODE_RIGHT)) - float(key(SDL_SCANCODE_A) || key(SDL_SCANCODE_LEFT));
    // Held, the run key jogs. Let go and pressed again within a third of a second and held, it runs flat out.
    const bool shift = key(SDL_SCANCODE_LSHIFT);
    if (shift && !shift_prev_) dash_ = since_shift_ < .35f;
    if (!shift && shift_prev_) since_shift_ = 0;
    if (!shift) dash_ = false;
    since_shift_ += dt;
    shift_prev_ = shift;
    s.sprint = shift;
    s.dash = dash_;
    s.crouch = key(SDL_SCANCODE_LCTRL);
    s.prone = key(SDL_SCANCODE_LALT);
    s.jump = edge_jump_;
    s.throttle = float(key(SDL_SCANCODE_W) || key(SDL_SCANCODE_UP));
    s.brake = float(key(SDL_SCANCODE_S) || key(SDL_SCANCODE_DOWN));
    s.steer = s.move_x;
    s.handbrake = key(SDL_SCANCODE_SPACE);
    s.look_x = mouse_dx_ * mouse_sensitivity;
    s.look_y = mouse_dy_ * mouse_sensitivity * (invert_y ? -1.f : 1.f);
    s.interact_pressed = edge_interact_;
    s.toggle_debug = edge_debug_;
    s.toggle_free_camera = edge_free_;
    s.quick_save = edge_save_;
    s.quick_load = edge_load_;
    s.toggle_cursor = edge_cursor_;
    s.escape = edge_escape_;
    s.reset_vehicle = edge_reset_;
    s.quit = quit_;
    if (pad_) {
        auto* p = static_cast<SDL_Gamepad*>(pad_);
        auto axis = [&](SDL_GamepadAxis a) {
            float v = SDL_GetGamepadAxis(p, a) / 32767.f;
            float m = std::fabs(v);
            if (m < dead_zone) return 0.f;
            return std::copysign((m - dead_zone) / (1.f - dead_zone), v);
        };
        float lx = axis(SDL_GAMEPAD_AXIS_LEFTX), ly = axis(SDL_GAMEPAD_AXIS_LEFTY);
        float rx = axis(SDL_GAMEPAD_AXIS_RIGHTX), ry = axis(SDL_GAMEPAD_AXIS_RIGHTY);
        float rt = SDL_GetGamepadAxis(p, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) / 32767.f;
        float lt = SDL_GetGamepadAxis(p, SDL_GAMEPAD_AXIS_LEFT_TRIGGER) / 32767.f;
        bool south = SDL_GetGamepadButton(p, SDL_GAMEPAD_BUTTON_SOUTH);
        bool west = SDL_GetGamepadButton(p, SDL_GAMEPAD_BUTTON_WEST) || SDL_GetGamepadButton(p, SDL_GAMEPAD_BUTTON_NORTH);
        if (std::fabs(lx) + std::fabs(ly) + std::fabs(rx) + std::fabs(ry) + rt + lt > 0.05f || south || west) s.device = "gamepad";
        s.move_x = std::fabs(lx) > std::fabs(s.move_x) ? lx : s.move_x;
        s.move_y = std::fabs(ly) > std::fabs(s.move_y) ? -ly : s.move_y;
        s.steer = std::fabs(lx) > std::fabs(s.steer) ? lx : s.steer;
        s.look_x += rx * stick_look_rate * dt;
        s.look_y += ry * stick_look_rate * dt * (invert_y ? -1.f : 1.f);
        s.throttle = std::max(s.throttle, rt > 0.1f ? rt : 0.f);
        s.brake = std::max(s.brake, lt > 0.1f ? lt : 0.f);
        // East held jogs. A click of the left stick runs flat out until the stick is let go.
        const bool l3 = SDL_GetGamepadButton(p, SDL_GAMEPAD_BUTTON_LEFT_STICK);
        if (l3 && !pad_l3_prev_) pad_dash_ = true;
        if (std::fabs(lx) + std::fabs(ly) < .2f) pad_dash_ = false;
        pad_l3_prev_ = l3;
        s.sprint = s.sprint || pad_dash_ || SDL_GetGamepadButton(p, SDL_GAMEPAD_BUTTON_EAST);
        s.dash = s.dash || pad_dash_;
        s.handbrake = s.handbrake || SDL_GetGamepadButton(p, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER);
        s.jump = s.jump || (south && !pad_south_prev_);
        s.interact_pressed = s.interact_pressed || (west && !pad_west_prev_);
        bool back = SDL_GetGamepadButton(p, SDL_GAMEPAD_BUTTON_BACK);
        s.reset_vehicle = s.reset_vehicle || (back && !pad_back_prev_);
        pad_back_prev_ = back;
        pad_south_prev_ = south;
        pad_west_prev_ = west;
        s.gamepad_connected = true;
    }
    mouse_dx_ = mouse_dy_ = 0;
    edge_interact_ = edge_jump_ = edge_debug_ = edge_free_ = edge_save_ = edge_load_ = edge_cursor_ = edge_reset_ = edge_escape_ = false;
    return s;
}

std::vector<ScriptStep> load_script(const std::string& path) {
    auto j = nlohmann::json::parse(read_text(path, 4 << 20));
    std::vector<ScriptStep> steps;
    for (const auto& s : j.at("steps")) {
        ScriptStep st;
        st.t0 = s.at("t0").get<double>();
        st.t1 = s.value("t1", st.t0);
        auto& in = st.input;
        in.move_x = s.value("move_x", 0.f);
        in.move_y = s.value("move_y", 0.f);
        in.look_x = s.value("look_x", 0.f);
        in.look_y = s.value("look_y", 0.f);
        in.sprint = s.value("sprint", false);
        in.dash = s.value("dash", false);
        in.crouch = s.value("crouch", false);
        in.prone = s.value("prone", false);
        in.jump = s.value("jump", false);
        in.interact_pressed = s.value("interact", false);
        in.throttle = s.value("throttle", 0.f);
        in.brake = s.value("brake", 0.f);
        in.steer = s.value("steer", 0.f);
        in.handbrake = s.value("handbrake", false);
        in.device = s.value("device", std::string("script"));
        st.action = s.value("action", std::string{});
        if (s.contains("target")) {
            require(s["target"].is_array() && s["target"].size() == 2, "script target must be [x, z]");
            st.has_target = true;
            st.target_x = s["target"][0].get<double>();
            st.target_z = s["target"][1].get<double>();
        }
        require(st.t1 >= st.t0 && st.t0 >= 0, "script step times");
        steps.push_back(std::move(st));
    }
    return steps;
}

}  // namespace bm
