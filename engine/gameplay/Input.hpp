// Device-independent gameplay actions. Filled from SDL (keyboard/mouse/gamepad) or from a scripted
// route, so automated tests and players drive identical code paths.
#pragma once
#include <cstdint>
#include <string>
#include <vector>

union SDL_Event;

namespace bm {

struct InputState {
    float move_x = 0, move_y = 0;  // strafe right, forward (-1..1)
    float look_x = 0, look_y = 0;  // radians this frame (mouse) or rate * dt (stick)
    bool mounted = false, noclip = false;
    bool sprint = false, jump = false, crouch = false, prone = false;  // sprint: the run key, a jog
    bool dash = false;              // with sprint: flat out (the run key pressed twice and held; gamepad left stick)
    bool interact_pressed = false;  // enter/exit vehicle, open door (edge)
    float throttle = 0, brake = 0, steer = 0;
    bool handbrake = false;
    bool reset_vehicle = false;     // put an overturned vehicle back on its wheels (edge; R / gamepad Back)
    bool toggle_debug = false, toggle_free_camera = false, quick_save = false, quick_load = false;
    bool toggle_cursor = false, quit = false;
    bool escape = false;  // the toggle came from Escape (Studio uses it to clear the selection)
    bool gamepad_connected = false;
    std::string device = "keyboard";
};

class InputSystem {
public:
    InputSystem();
    ~InputSystem();
    void begin_frame();
    void handle_event(const SDL_Event& e, bool ui_wants_keyboard, bool ui_wants_mouse);
    // Produces the action state for this frame (dt in seconds) and clears edge-triggered flags.
    InputState sample(float dt);
    bool mouse_captured() const { return captured_; }
    void set_mouse_captured(bool c);
    void set_window(void* sdl_window) { window_ = sdl_window; }
    float mouse_sensitivity = 0.0022f, stick_look_rate = 2.6f, dead_zone = 0.18f;
    bool invert_y = false;

private:
    void open_gamepads();
    bool keys_[512] = {};
    float mouse_dx_ = 0, mouse_dy_ = 0;
    bool edge_interact_ = false, edge_jump_ = false, edge_debug_ = false, edge_free_ = false, edge_save_ = false, edge_load_ = false;
    bool edge_cursor_ = false, edge_reset_ = false, pad_back_prev_ = false, quit_ = false, edge_escape_ = false;
    bool captured_ = false;
    void* window_ = nullptr;
    void* pad_ = nullptr;  // SDL_Gamepad*
    bool pad_south_prev_ = false, pad_west_prev_ = false;
    bool shift_prev_ = false, dash_ = false, pad_dash_ = false, pad_l3_prev_ = false;
    float since_shift_ = 1e9f;      // seconds since the run key was last let go
};

// Scripted input for repeatable route replays (tests/benchmarks).
struct ScriptStep {
    double t0 = 0, t1 = 0;
    InputState input;
    bool has_target = false;  // walk towards (target_x, target_z) at walking pace
    double target_x = 0, target_z = 0;
    std::string action;  // optional: "teleport x y z", "save", "load", "expect ..." (interpreted by Game)
};
std::vector<ScriptStep> load_script(const std::string& path);

}  // namespace bm
