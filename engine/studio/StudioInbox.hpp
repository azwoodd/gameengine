// V1.5 Studio MCP inbox (opt-in: --studio-inbox). The local MCP bridge (tools/studio_mcp) drops one request at a
// time into <world>/store/studio_inbox/<id>.json; Studio validates it, runs its steps with the same Automation
// code as studio scripts (so every action is the UI's own function), and writes <id>.result.json. Only a fixed
// whitelist of steps is accepted: no input injection, no quitting (unless the test-only allow_quit is set), no
// paths - screenshots and inspection files are bare names written under <world>/studio_captures/. Staged edits
// stay previews until WorldBuilder publishes them (Studio never publishes).
#pragma once
#include "studio/Automation.hpp"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <chrono>
#include <fstream>
#include <regex>
#include <set>

namespace bm::studio {
struct StudioInbox {
    using json = nlohmann::json;
    bool enabled = false;
    bool allow_quit = false;      // tests only (--studio-inbox-allow-quit)
    fs::path dir, captures;
    double next_poll = 0, next_beat = 0;
    std::string current;          // request id in progress
    std::size_t served = 0, refused = 0;
    static constexpr std::size_t kMaxRequest = 64 * 1024;
    static constexpr std::size_t kMaxSteps = 32;

    void start(const fs::path& world_root) {
        enabled = true;
        dir = world_root / "store" / "studio_inbox";
        captures = world_root / "studio_captures";
        fs::create_directories(dir);
        fs::create_directories(captures);
        BM_INFO("studio inbox: listening in %s", dir.string().c_str());
    }
    static bool valid_id(const std::string& id) {
        static const std::regex re("^[0-9A-Za-z][0-9A-Za-z_-]{0,63}$");
        return std::regex_match(id, re);
    }
    static bool valid_name(const std::string& n, const char* ext) {
        static const std::regex re("^[0-9A-Za-z][0-9A-Za-z_-]{0,63}$");
        const std::string e(ext);
        return n.size() > e.size() && n.compare(n.size() - e.size(), e.size(), e) == 0 &&
               std::regex_match(n.substr(0, n.size() - e.size()), re);
    }
    // Whitelisted steps, with their outputs confined to captures/. Throws on anything else.
    json sanitise(const json& steps) const {
        static const std::set<std::string> allowed = {
            "select", "select_first_instance", "pick_screen", "camera", "frame", "map_cell", "inspect",
            "send_to_blender", "view", "tool", "transform", "undo", "redo", "revert_edits", "edits", "send_edits",
            "screenshot", "wait_streaming", "wait_revision", "geographic_preview", "status", "drop_to_ground", "window_picture", "select_windows", "stage_delete", "stage_duplicate"};
        if (!steps.is_array() || steps.empty() || steps.size() > kMaxSteps)
            throw std::runtime_error("steps must be an array of 1.." + std::to_string(kMaxSteps));
        json out = json::array();
        for (const auto& s : steps) {
            if (!s.is_object() || !s.contains("do") || !s["do"].is_string()) throw std::runtime_error("each step needs a 'do' name");
            const auto what = s["do"].get<std::string>();
            if (!allowed.count(what) && !(allow_quit && what == "quit"))
                throw std::runtime_error("step not allowed over the inbox: " + what);
            json c = s;
            if (c.contains("delay") && (!c["delay"].is_number() || c["delay"].get<double>() < 0 || c["delay"].get<double>() > 30))
                throw std::runtime_error("delay must be 0..30 s");
            if (what == "screenshot") {
                const auto n = c.at("path").get<std::string>();
                if (!valid_name(n, ".png")) throw std::runtime_error("screenshot path must be a bare name.png");
            }
            if (c.contains("out")) {
                const auto n = c["out"].get<std::string>();
                if (!valid_name(n, ".json")) throw std::runtime_error("out must be a bare name.json");
            }
            out.push_back(std::move(c));
        }
        return out;
    }
    void write_json(const fs::path& path, const json& doc) const {
        fs::path tmp = path;
        tmp += ".tmp";
        { std::ofstream f(tmp, std::ios::binary); f << doc.dump(2); }
        std::error_code ec;
        fs::rename(tmp, path, ec);
    }
    // Call once per frame while Studio runs. Starts the oldest waiting request when no script/request is active.
    void update(double wall, Automation& automation, const std::string& revision) {
        if (!enabled) return;
        if (wall >= next_beat) {
            next_beat = wall + 1.0;
            const auto now = std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
            write_json(dir / "heartbeat.json", {{"version", 1}, {"time", now}, {"revision", revision},
                                                {"busy", automation.active()}, {"request", current},
                                                {"served", served}, {"refused", refused}});
        }
        if (automation.active() || wall < next_poll) return;
        if (!current.empty()) { BM_INFO("studio inbox: request %s finished", current.c_str()); current.clear(); }
        next_poll = wall + 0.2;
        std::vector<fs::path> waiting;
        std::error_code ec;
        for (const auto& e : fs::directory_iterator(dir, ec)) {
            const auto n = e.path().filename().string();
            if (e.is_regular_file() && n.size() > 5 && n.ends_with(".json") && !n.ends_with(".result.json") &&
                n != "heartbeat.json")
                waiting.push_back(e.path());
        }
        if (waiting.empty()) return;
        std::sort(waiting.begin(), waiting.end());
        const fs::path req = waiting.front();
        const std::string id = req.stem().string();
        const fs::path result = dir / (id + ".result.json");
        json doc;
        try {
            if (!valid_id(id)) throw std::runtime_error("invalid request id");
            if (fs::file_size(req) > kMaxRequest) throw std::runtime_error("request too large");
            doc = json::parse(read_text(req, kMaxRequest));
            if (!doc.is_object() || doc.value("version", 0) != 1 || doc.value("id", std::string()) != id)
                throw std::runtime_error("request needs version 1 and its own id");
            json steps = sanitise(doc.at("steps"));
            fs::remove(req, ec);
            automation.load_inline(steps, result, captures);
            current = id;
            ++served;
            BM_INFO("studio inbox: request %s (%zu steps)", id.c_str(), steps.size());
        } catch (const std::exception& e) {
            fs::remove(req, ec);
            ++refused;
            write_json(valid_id(id) ? result : dir / "refused.result.json",
                       {{"failed", true}, {"completed", true}, {"refused", e.what()}, {"steps", json::array()}});
            BM_WARN("studio inbox: refused %s: %s", id.c_str(), e.what());
        }
    }
};
}  // namespace bm::studio
