#include "forge/gameplay/Uuid7.hpp"

#include "forge/geo/Hash.hpp"

namespace forge::play {

bool Uuid::nil() const {
    for (uint8_t x : b)
        if (x) return false;
    return true;
}

Uuid uuid7(uint64_t unix_ms, uint64_t rand_a, uint64_t rand_b) {
    Uuid u;
    for (int k = 0; k < 6; ++k) u.b[k] = (uint8_t)(unix_ms >> (8 * (5 - k)));
    u.b[6] = (uint8_t)(0x70 | ((rand_a >> 8) & 0x0F));
    u.b[7] = (uint8_t)(rand_a & 0xFF);
    u.b[8] = (uint8_t)(0x80 | ((rand_b >> 56) & 0x3F));
    for (int k = 9; k < 16; ++k) u.b[k] = (uint8_t)(rand_b >> (8 * (15 - k)));
    return u;
}

bool is_uuid7(const Uuid& u) { return (u.b[6] >> 4) == 7 && (u.b[8] >> 6) == 2; }

uint64_t uuid7_unix_ms(const Uuid& u) {
    uint64_t ms = 0;
    for (int k = 0; k < 6; ++k) ms = (ms << 8) | u.b[k];
    return ms;
}

std::string to_string(const Uuid& u) {
    static const char* hex = "0123456789abcdef";
    std::string s;
    s.reserve(36);
    for (int k = 0; k < 16; ++k) {
        if (k == 4 || k == 6 || k == 8 || k == 10) s.push_back('-');
        s.push_back(hex[u.b[k] >> 4]);
        s.push_back(hex[u.b[k] & 15]);
    }
    return s;
}

bool parse_uuid(std::string_view s, Uuid& out) {
    if (s.size() != 36) return false;
    auto nib = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    Uuid u;
    size_t p = 0;
    for (int k = 0; k < 16; ++k) {
        if (k == 4 || k == 6 || k == 8 || k == 10) {
            if (s[p++] != '-') return false;
        }
        const int hi = nib(s[p++]), lo = nib(s[p++]);
        if (hi < 0 || lo < 0) return false;
        u.b[k] = (uint8_t)(hi << 4 | lo);
    }
    out = u;
    return true;
}

Uuid FixtureIds::make(uint64_t context, int64_t tick) {
    const uint64_t ms = epoch_ms_ + (uint64_t)(tick * 1000 / tick_hz_);
    return uuid7(ms, mix64(context ^ 0x5555'4944'5F41'5F31ull), mix64(context ^ 0x5555'4944'5F42'5F31ull));
}

}  // namespace forge::play
