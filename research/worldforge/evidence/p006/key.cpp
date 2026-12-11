#include <cstdint>

struct Tile {
    int face = 0;
    int level = 0;
    uint32_t i = 0, j = 0;
};

uint64_t tile_key(const Tile& t) {
    return ((uint64_t)t.face << 61) | ((uint64_t)t.level << 56) | ((uint64_t)t.i << 28) | (uint64_t)t.j;
}
