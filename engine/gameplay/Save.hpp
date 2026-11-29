// Persistent player state (schemas/save.schema.json, version 1). World assets stay immutable; a save
// only records player/spawn/time/settings and door overrides by stable ID.
#pragma once
#include "core/Core.hpp"
#include "core/Math.hpp"

#include <optional>
#include <string>
#include <vector>

namespace bm {

struct SaveGame {
    std::string world, world_revision, player;
    DVec3 position, spawn;
    double time_seconds = 0;
    std::vector<std::pair<std::string, bool>> doors;
    float volume = 0.8f;
    bool invert_y = false;
};

enum class SaveFault { None, ShortWrite, FailBeforeReplace };

std::string save_to_json(const SaveGame& s);
// Strict parse + validation. Returns nullopt and an error message on corrupt or incompatible data.
std::optional<SaveGame> save_from_json(const std::string& text, std::string& error);
// Atomic write: the previous complete save survives any failure (and is also kept as <path>.bak).
bool write_save(const fs::path& path, const SaveGame& s, std::string& error, SaveFault fault = SaveFault::None);
// Loads <path>, falling back to <path>.bak if the primary is missing or invalid.
std::optional<SaveGame> read_save(const fs::path& path, std::string& error, bool* used_backup = nullptr);

}  // namespace bm
