// WorldForge M2: terrain identity and the bounded production height-pack reader for the runtime adapter.
//
// world.json "terrain" selects the base height source:
//   {"generator": "terrain.synthetic", "major": 1, "minor": 0, "seed": "0x..."}   (M1b, unchanged)
//   {"generator": "terrain.baked", "major": 1, "minor": 0, "seed": "0x...",
//    "pack": {"path": "terrain/height", "format": "worldforge-height", "version": 1, "manifest_sha256": "<hex>"}}
// A baked world reads only a pack inside its own folder whose manifest bytes match the pinned SHA-256, whose
// purpose is "production" (never fixture, surface-preview or surface-diagnostic), and whose every payload
// matches its manifest digest. The pack digest, format and version enter the save's template identity, so a
// save made against one pack is refused against any other.
#pragma once

#include "core/Core.hpp"
#include "forge/store/WorldStore.hpp"
#include "forge/terrain/HeightSource.hpp"

#include <nlohmann/json.hpp>

#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace bm {

struct WorldTerrain {
    std::uint64_t seed = 0;
    std::unique_ptr<forge::HeightSource> base;     // immutable; safe to share with stream workers
    std::string template_digest;                   // StoreConfig::template_digest
    std::vector<forge::GeneratorPin> generators;   // StoreConfig::generators
    std::string pack_manifest_sha256;              // empty for synthetic worlds
    std::size_t pack_tiles = 0;
    std::vector<std::string> notices;              // provider attribution from the pack, shown to the player
};

// world: the parsed world.json; dir: the world folder. Throws DataError on any refusal.
WorldTerrain open_world_terrain(const nlohmann::json& world, const fs::path& dir);

}  // namespace bm
