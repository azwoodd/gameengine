#include <cstdint>
volatile uint64_t g_sink;
void sink(int f, int level, uint32_t i, uint32_t j) { g_sink = g_sink + (uint64_t)f + (uint64_t)level + i + j; }
