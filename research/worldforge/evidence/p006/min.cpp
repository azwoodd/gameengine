// P-006 smallest form: no containers. sink() is in another TU so the loop body cannot be removed.
#include <cstdint>
#include <cstdio>

void sink(int f, int level, uint32_t i, uint32_t j);  // sink.cpp

int main() {
    unsigned long long total = 0;
    int bad = 0;
    for (int level = 0; level <= 6; ++level) {
        unsigned long long n = 0;
        for (int f = 0; f < 6; ++f)
            for (uint32_t i = 0; i < (1u << level); ++i)
                for (uint32_t j = 0; j < (1u << level); ++j) {
                    sink(f, level, i, j);
                    ++n;
                }
        const unsigned long long want = 6ull << (2 * level);
        std::printf("level %d: %llu iterations (expected %llu)%s\n", level, n, want, n == want ? "" : "  <-- WRONG");
        bad += n != want;
        total += n;
    }
    std::printf("total %llu, %s\n", total, bad ? "MISCOMPILED" : "OK");
    return bad ? 1 : 0;
}
