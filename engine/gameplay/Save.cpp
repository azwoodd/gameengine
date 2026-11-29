#include "Save.hpp"

#include <nlohmann/json.hpp>

#include <fstream>
#include <set>

namespace bm {

using json = nlohmann::json;

namespace {
bool uuid_ok(const json& j) {
    if (!j.is_string()) return false;
    const std::string s = j.get<std::string>();
    if (s.size() != 36) return false;
    for (size_t i = 0; i < 36; ++i) {
        char c = s[i];
        if (i == 8 || i == 13 || i == 18 || i == 23) { if (c != '-') return false; }
        else if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    }
    return true;
}
bool vec3_ok(const json& j) {
    if (!j.is_array() || j.size() != 3) return false;
    for (const auto& v : j)
        if (!v.is_number() || !std::isfinite(v.get<double>()) || std::fabs(v.get<double>()) > 2e9) return false;
    return true;
}
}  // namespace

std::string save_to_json(const SaveGame& s) {
    json doors = json::array();
    for (const auto& [id, open] : s.doors) doors.push_back({{"id", id}, {"open", open}});
    json j = {{"version", 1},
              {"world", s.world},
              {"world_revision", s.world_revision},
              {"player", s.player},
              {"position_m", {s.position.x, s.position.y, s.position.z}},
              {"spawn_m", {s.spawn.x, s.spawn.y, s.spawn.z}},
              {"time_seconds", s.time_seconds},
              {"doors", doors},
              {"settings", {{"volume", s.volume}, {"invert_y", s.invert_y}}}};
    return j.dump(2);
}

std::optional<SaveGame> save_from_json(const std::string& text, std::string& error) {
    json j;
    try {
        j = json::parse(text);
    } catch (const std::exception& e) {
        error = std::string("corrupt save: ") + e.what();
        return std::nullopt;
    }
    if (!j.is_object()) { error = "corrupt save: not an object"; return std::nullopt; }
    if (!j.contains("version") || !j["version"].is_number_integer()) { error = "corrupt save: missing version"; return std::nullopt; }
    if (j["version"].get<int>() != 1) {
        error = "incompatible save major version " + std::to_string(j["version"].get<int>()) + " (supported: 1)";
        return std::nullopt;
    }
    static const std::set<std::string> fields = {"version", "world", "world_revision", "player", "position_m", "spawn_m",
                                                 "time_seconds", "doors", "settings"};
    for (auto& [k, v] : j.items())
        if (!fields.count(k)) { error = "corrupt save: unknown field " + k; return std::nullopt; }
    for (const auto& f : fields)
        if (!j.contains(f)) { error = "corrupt save: missing field " + f; return std::nullopt; }
    SaveGame s;
    if (!uuid_ok(j["world"]) || !uuid_ok(j["player"])) { error = "corrupt save: invalid UUID"; return std::nullopt; }
    if (!j["world_revision"].is_string() || !is_hex_digest(j["world_revision"].get<std::string>())) {
        error = "corrupt save: invalid revision digest";
        return std::nullopt;
    }
    if (!vec3_ok(j["position_m"]) || !vec3_ok(j["spawn_m"])) { error = "corrupt save: invalid position"; return std::nullopt; }
    if (!j["time_seconds"].is_number() || !(j["time_seconds"].get<double>() >= 0) || !std::isfinite(j["time_seconds"].get<double>())) {
        error = "corrupt save: invalid time";
        return std::nullopt;
    }
    const json& doors = j["doors"];
    if (!doors.is_array() || doors.size() > 4096) { error = "corrupt save: doors"; return std::nullopt; }
    std::set<std::string> seen;
    for (const auto& d : doors) {
        if (!d.is_object() || d.size() != 2 || !uuid_ok(d.value("id", json())) || !d.contains("open") || !d["open"].is_boolean()) {
            error = "corrupt save: door record";
            return std::nullopt;
        }
        if (!seen.insert(d["id"].get<std::string>()).second) { error = "corrupt save: duplicate door"; return std::nullopt; }
        s.doors.push_back({d["id"].get<std::string>(), d["open"].get<bool>()});
    }
    const json& st = j["settings"];
    if (!st.is_object() || st.size() != 2 || !st.contains("volume") || !st["volume"].is_number() || !st.contains("invert_y") ||
        !st["invert_y"].is_boolean() || st["volume"].get<double>() < 0 || st["volume"].get<double>() > 1) {
        error = "corrupt save: settings";
        return std::nullopt;
    }
    s.world = j["world"].get<std::string>();
    s.world_revision = j["world_revision"].get<std::string>();
    s.player = j["player"].get<std::string>();
    s.position = {j["position_m"][0].get<double>(), j["position_m"][1].get<double>(), j["position_m"][2].get<double>()};
    s.spawn = {j["spawn_m"][0].get<double>(), j["spawn_m"][1].get<double>(), j["spawn_m"][2].get<double>()};
    s.time_seconds = j["time_seconds"].get<double>();
    s.volume = st["volume"].get<float>();
    s.invert_y = st["invert_y"].get<bool>();
    return s;
}

bool write_save(const fs::path& path, const SaveGame& s, std::string& error, SaveFault fault) {
    std::string text = save_to_json(s);
    std::string check;
    if (!save_from_json(text, check)) {  // never write something we could not read back
        error = "refusing to write invalid save: " + check;
        return false;
    }
    try {
        fs::create_directories(path.parent_path());
        // Keep the previous complete save as a backup before replacing it.
        std::error_code ec;
        if (fs::exists(path, ec)) {
            std::string old = read_text(path, 1 << 20);
            std::string err;
            if (save_from_json(old, err)) write_file_atomic(fs::path(path.string() + ".bak"), ByteSpan(reinterpret_cast<const std::uint8_t*>(old.data()), old.size()));
        }
        if (fault == SaveFault::ShortWrite) {
            // Simulate a crash mid-write: only a truncated temporary file exists, the slot is untouched.
            std::ofstream tmp(path.string() + ".tmp", std::ios::binary);
            tmp.write(text.data(), std::streamsize(text.size() / 2));
            error = "injected short write";
            return false;
        }
        if (fault == SaveFault::FailBeforeReplace) {
            error = "injected failure before replacement (disk full)";
            return false;
        }
        write_file_atomic(path, ByteSpan(reinterpret_cast<const std::uint8_t*>(text.data()), text.size()));
        return true;
    } catch (const std::exception& e) {
        error = e.what();
        return false;
    }
}

std::optional<SaveGame> read_save(const fs::path& path, std::string& error, bool* used_backup) {
    if (used_backup) *used_backup = false;
    std::string primary_error;
    try {
        auto s = save_from_json(read_text(path, 1 << 20), primary_error);
        if (s) return s;
    } catch (const std::exception& e) {
        primary_error = e.what();
    }
    std::error_code ec;
    fs::path bak = path.string() + ".bak";
    if (fs::exists(bak, ec)) {
        std::string e2;
        try {
            auto s = save_from_json(read_text(bak, 1 << 20), e2);
            if (s) {
                if (used_backup) *used_backup = true;
                error = "primary save rejected (" + primary_error + "); loaded backup";
                return s;
            }
        } catch (const std::exception& e) {
            e2 = e.what();
        }
        error = primary_error + "; backup also rejected: " + e2;
        return std::nullopt;
    }
    error = primary_error;
    return std::nullopt;
}

}  // namespace bm
