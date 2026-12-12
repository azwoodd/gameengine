#pragma once
// Natural-site identity, key version 1 (contract A5; S3, S6; D-24, D-25).
//
// key = hash chain, in this order, over:
//   domain "WFNSITE1", key version, world seed, layer, species group, generator major,
//   canonical owning chunk tile key, site index
// using forge::hash_combine (SplitMix64-based, integer only). The three-argument forge::site_id and its
// golden values are a different domain and are left unchanged.
//
// Deliberately excluded from the key: generator minor version, ecological or display density, current
// position or terrain height, LOD, frame time and cosmetic species variants (oak, birch, ...). The species
// group is a fixed woody group. A change of world seed or generator major gives different keys (the S6
// upgrade rules then apply; there is no nearest-site re-matching).
//
// Site index for the pilot tree layer: one candidate per 2 x 2 stratum of a 128 x 128-interval chunk
// tile, zero-based index (j / 2) * 64 + (i / 2), assigned before any acceptance test.
#include <cstdint>
#include <map>
#include <string>

namespace forge::eco {

constexpr uint32_t kNaturalSiteKeyVersion = 1;
constexpr uint64_t kNaturalSiteDomain = 0x57464E53'49544531ull;  // "WFNSITE1"

constexpr uint32_t kLayerTrees = 1;   // generator layer: trees
constexpr uint32_t kGroupWoody = 1;   // fixed woody group, independent of cosmetic species variants

struct NaturalSiteTuple {
    uint64_t world_seed = 0;
    uint32_t layer = kLayerTrees;
    uint32_t species_group = kGroupWoody;
    uint32_t generator_major = 1;
    uint64_t tile_key = 0;     // canonical owning chunk tile (level kChunkLevel)
    uint32_t site_index = 0;   // index in that tile's deterministic candidate list
    bool operator==(const NaturalSiteTuple&) const = default;
};

uint64_t natural_site_key(const NaturalSiteTuple& t);
// "seed=0x.. layer=1 group=1 major=1 tile=0x.. index=123" (diagnostics).
std::string describe(const NaturalSiteTuple& t);

// Pilot tree layer: stratum index of the sample interval (i, j) of a chunk tile.
constexpr uint32_t stratum_index(int i, int j) { return (uint32_t)((j / 2) * 64 + (i / 2)); }

// Records the full identity tuple behind each digest and refuses a different tuple that shares a digest
// (a 64-bit collision or a corrupted record must never merge two sites silently).
class SiteRegistry {
public:
    bool record(uint64_t digest, const NaturalSiteTuple& t, std::string& err);
    bool record(const NaturalSiteTuple& t, std::string& err) { return record(natural_site_key(t), t, err); }
    const NaturalSiteTuple* find(uint64_t digest) const;
    size_t size() const { return by_digest_.size(); }

private:
    std::map<uint64_t, NaturalSiteTuple> by_digest_;
};

}  // namespace forge::eco
