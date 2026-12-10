// V1.5 gameplay scripting foundation. Each <world>/scripts/*.lua runs in its own Lua state with only the base, table,
// string and math libraries (no files, processes, modules or bytecode), an instruction budget per call and a memory
// cap. A script that errors or overruns is switched off with its message. Scripts reach the world only through
// ScriptWorld; entities are placement ids, which stay the same across publishes.
#pragma once
#include <array>
#include <filesystem>
#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace bm {

struct ScriptWorld {
    virtual ~ScriptWorld() = default;
    virtual std::string find(const std::string& name) const = 0;  // readable name -> placement id, "" if unknown
    virtual bool position(const std::string& placement, std::array<double, 3>& out) const = 0;
    virtual bool set_window_picture(const std::string& placement, const std::string& picture) = 0;  // not saved
};

class ScriptHost {
public:
    static constexpr int kInstructionsPerCall = 200000;
    static constexpr std::size_t kMemoryPerScript = 8u << 20;

    ScriptHost(ScriptWorld& world, std::function<void(const std::string&)> log);
    ~ScriptHost();
    // Drops what was loaded and loads every *.lua in the folder (sorted), calling on_load(). Returns how many run.
    std::size_t load(const std::filesystem::path& folder);
    void update(double dt, double hour);                // on_update(dt); on_hour(h) when the whole hour changes
    void interact(const std::array<double, 3>& player);  // the nearest world.on_interact in reach
    std::size_t running() const;
    const std::vector<std::string>& errors() const { return errors_; }

    struct Script;

private:
    ScriptWorld& world_;
    std::function<void(const std::string&)> log_;
    std::vector<std::unique_ptr<Script>> scripts_;
    std::vector<std::string> errors_;
    int hour_ = -1;
};

}  // namespace bm
