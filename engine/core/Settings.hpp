// User preferences (audit finding B08). Precedence, lowest to highest: engine defaults < settings file
// < command line for this run. Loading a save game applies the settings it carries (invert-Y, volume)
// and persists them. Loading never fails the launch: malformed or unsupported files fall back to
// defaults with a warning, and out-of-range values are clamped.
#pragma once
#include "core/Core.hpp"

namespace bm {

struct UserSettings {
    static constexpr int kVersion = 1;
    float mouse_sensitivity = 0.0022f;  // radians per mouse count
    float stick_look_rate = 2.6f;       // radians per second at full stick deflection
    bool invert_y = false;
    float fov_deg = 60.f;
    float lod_pixel_error = 1.0f;
    bool vsync = true;
    int msaa = 4;  // V1.3: multisample anti-aliasing samples for the scene (1 = off; 2, 4, 8 where supported)
    int width = 1600, height = 900;
    bool fullscreen = false;
    std::string backend;   // "" = build default; "d3d11" | "d3d12" | "vulkan"
    float volume = 0.8f;   // persisted (save schema field); used for the expedition sound mix
};

std::string settings_to_json(const UserSettings& s);
// Never throws. Returns true if the file existed and was accepted (possibly with clamped values).
bool load_settings(const fs::path& path, UserSettings& out, std::string& warnings);
bool save_settings(const fs::path& path, const UserSettings& s, std::string& error);
UserSettings parse_settings_text(const std::string& text, std::string& warnings, bool& accepted);

}  // namespace bm
