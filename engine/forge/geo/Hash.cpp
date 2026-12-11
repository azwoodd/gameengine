#include "forge/geo/Hash.hpp"

#include <cstring>

namespace forge {

namespace {
constexpr uint64_t kGamma = 0x9e3779b97f4a7c15ull;
constexpr uint64_t kSiteDomain = 0x57464731'53495445ull;  // "WFG1SITE"
}  // namespace

uint64_t mix64(uint64_t z) {
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ull;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebull;
    return z ^ (z >> 31);
}

uint64_t hash_combine(uint64_t h, uint64_t v) { return mix64(h ^ mix64(v + kGamma)); }

double hash01(uint64_t h) { return (double)(h >> 11) * (1.0 / 9007199254740992.0); }

uint64_t hash_bytes(const void* data, size_t size, uint64_t seed) {
    const unsigned char* p = static_cast<const unsigned char*>(data);
    uint64_t h = mix64(seed ^ ((uint64_t)size * kGamma));
    size_t i = 0;
    for (; i + 8 <= size; i += 8) {
        uint64_t w;
        std::memcpy(&w, p + i, 8);  // little-endian hosts only (x64, arm64)
        h = mix64(h ^ w) * kGamma;
    }
    uint64_t tail = 0;
    for (size_t k = 0; i + k < size; ++k) tail |= (uint64_t)p[i + k] << (8 * k);
    h = mix64(h ^ tail ^ 0xff00000000000000ull);
    return mix64(h);
}

uint64_t site_id(uint64_t tile_key, uint32_t layer, uint32_t index) {
    return hash_combine(hash_combine(hash_combine(kSiteDomain, tile_key), layer), index);
}

}  // namespace forge
