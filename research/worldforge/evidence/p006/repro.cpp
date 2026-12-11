// P-006 minimal reproduction: shift-bounded unsigned loops nested under a signed loop variable.
#include <cstdint>
#include <cstdio>
#include <set>

struct Tile {
    int face = 0;
    int level = 0;
    uint32_t i = 0, j = 0;
};

uint64_t tile_key(const Tile& t);  // defined in key.cpp (separate TU, as in bobbin_forge)

#ifndef VARIANT
#define VARIANT 0
#endif

int main() {
    std::set<uint64_t> keys;
    size_t count = 0;
    for (int level = 0; level <= 6; ++level) {
#if VARIANT == 1
        const uint32_t span = 1u << level;  // hoisted bound
#endif
        for (int f = 0; f < 6; ++f)
#if VARIANT == 1
            for (uint32_t i = 0; i < span; ++i)
                for (uint32_t j = 0; j < span; ++j) {
#else
            for (uint32_t i = 0; i < (1u << level); ++i)
                for (uint32_t j = 0; j < (1u << level); ++j) {
#endif
                    keys.insert(tile_key(Tile{f, level, i, j}));
                    ++count;
                    if (count > 1000000) {  // safety stop: expected total is 32766
                        std::printf("RUNAWAY level=%d f=%d i=%u j=%u count=%zu\n", level, f, i, j, count);
                        return 2;
                    }
                }
    }
    std::printf("keys=%zu count=%zu expected=32766 -> %s\n", keys.size(), count, count == 32766 && keys.size() == count ? "OK" : "WRONG");
    return count == 32766 ? 0 : 1;
}
