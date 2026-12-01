#include "Settings.hpp"

#include "core/Math.hpp"

#include <nlohmann/json.hpp>

namespace bm {

using json = nlohmann::json;

std::string settings_to_json(const UserSettings& s) {
    json j = {{"version", UserSettings::kVersion}, {"mouse_sensitivity", s.mouse_sensitivity}, {"stick_look_rate", s.stick_look_rate},
              {"invert_y", s.invert_y}, {"fov_deg", s.fov_deg}, {"lod_pixel_error", s.lod_pixel_error}, {"vsync", s.vsync}, {"msaa", s.msaa},
              {"width", s.width}, {"height", s.height}, {"fullscreen", s.fullscreen}, {"backend", s.backend}, {"volume", s.volume}};
    return j.dump(2);
}

UserSettings parse_settings_text(const std::string& text, std::string& warnings, bool& accepted) {
    UserSettings s, d;
    accepted = false;
    json j;
    try {
        j = json::parse(text);
    } catch (const std::exception& e) {
        warnings += std::string("settings: malformed JSON, using defaults (") + e.what() + "); ";
        return d;
    }
    if (!j.is_object() || !j.contains("version") || !j["version"].is_number_integer()) {
        warnings += "settings: missing version, using defaults; ";
        return d;
    }
    if (j["version"].get<int>() != UserSettings::kVersion) {
        warnings += "settings: unsupported version " + std::to_string(j["version"].get<int>()) + ", using defaults; ";
        return d;
    }
    auto num = [&](const char* k, float& v, float lo, float hi) {
        if (!j.contains(k)) return;
        if (!j[k].is_number() || !std::isfinite(j[k].get<double>())) {
            warnings += std::string("settings: ") + k + " invalid, default kept; ";
            return;
        }
        float x = j[k].get<float>();
        if (x < lo || x > hi) warnings += std::string("settings: ") + k + " clamped; ";
        v = clampf(x, lo, hi);
    };
    auto boolean = [&](const char* k, bool& v) {
        if (!j.contains(k)) return;
        if (j[k].is_boolean()) v = j[k].get<bool>();
        else warnings += std::string("settings: ") + k + " invalid, default kept; ";
    };
    auto integer = [&](const char* k, int& v, int lo, int hi) {
        if (!j.contains(k)) return;
        if (!j[k].is_number_integer()) {
            warnings += std::string("settings: ") + k + " invalid, default kept; ";
            return;
        }
        int x = j[k].get<int>();
        if (x < lo || x > hi) warnings += std::string("settings: ") + k + " clamped; ";
        v = std::max(lo, std::min(hi, x));
    };
    num("mouse_sensitivity", s.mouse_sensitivity, 0.0002f, 0.02f);
    num("stick_look_rate", s.stick_look_rate, 0.2f, 10.f);
    boolean("invert_y", s.invert_y);
    num("fov_deg", s.fov_deg, 40.f, 100.f);
    num("lod_pixel_error", s.lod_pixel_error, 0.25f, 8.f);
    boolean("vsync", s.vsync);
    integer("msaa", s.msaa, 1, 8);
    integer("width", s.width, 640, 7680);
    integer("height", s.height, 360, 4320);
    boolean("fullscreen", s.fullscreen);
    num("volume", s.volume, 0.f, 1.f);
    if (j.contains("backend")) {
        std::string b = j["backend"].is_string() ? j["backend"].get<std::string>() : "?";
        if (b.empty() || b == "d3d11" || b == "d3d12" || b == "vulkan") s.backend = b;
        else warnings += "settings: unknown backend ignored; ";
    }
    accepted = true;
    return s;
}

bool load_settings(const fs::path& path, UserSettings& out, std::string& warnings) {
    std::error_code ec;
    if (!fs::exists(path, ec)) return false;
    try {
        bool accepted = false;
        out = parse_settings_text(read_text(path, 1 << 16), warnings, accepted);
        return accepted;
    } catch (const std::exception& e) {
        warnings += std::string("settings: unreadable (") + e.what() + "), using defaults; ";
        out = UserSettings{};
        return false;
    }
}

bool save_settings(const fs::path& path, const UserSettings& s, std::string& error) {
    try {
        fs::create_directories(path.parent_path());
        std::string text = settings_to_json(s);
        write_file_atomic(path, ByteSpan(reinterpret_cast<const std::uint8_t*>(text.data()), text.size()));
        return true;
    } catch (const std::exception& e) {
        error = e.what();
        return false;
    }
}

}  // namespace bm
