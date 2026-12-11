#pragma once
// Integer hashing for stable identities (contract A5). Results depend only on integer inputs, never on
// floating-point state, so they are identical across builds, platforms and region frames.
#include <cstddef>
#include <cstdint>

namespace forge {

// SplitMix64 finaliser (Steele, Lea, Flood 2014). mix64(0x9e3779b97f4a7c15) == 0xe220a8397b1dcdaf.
uint64_t mix64(uint64_t z);
uint64_t hash_combine(uint64_t h, uint64_t v);
// Uniform double in [0, 1) from the top 53 bits.
double hash01(uint64_t h);
// Hash of a byte buffer (little-endian 8-byte words).
uint64_t hash_bytes(const void* data, size_t size, uint64_t seed);

// Stable identity of a generated site: the tile that owns it, the generator layer and the site's index
// within that tile's deterministic candidate list.
uint64_t site_id(uint64_t tile_key, uint32_t layer, uint32_t index);

}  // namespace forge
