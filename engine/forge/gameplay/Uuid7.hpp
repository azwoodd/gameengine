#pragma once
// UUIDv7 identifiers for owned entities (contract A5; RFC 9562). Stumps, downed stems and timber pieces
// are owned entities. Ids come from an injected IdSource: a live source would use the clock and a CSPRNG;
// fixtures derive them deterministically so tests and retries are reproducible. Replays never mint new
// ids: they reuse the ids recorded in the op log.
#include <array>
#include <compare>
#include <cstdint>
#include <string>
#include <string_view>

namespace forge::play {

struct Uuid {
    std::array<uint8_t, 16> b{};
    auto operator<=>(const Uuid&) const = default;
    bool nil() const;
};

// Big-endian 48-bit Unix milliseconds, version 7, 12 bits rand_a, variant 0b10, 62 bits rand_b.
Uuid uuid7(uint64_t unix_ms, uint64_t rand_a, uint64_t rand_b);
bool is_uuid7(const Uuid& u);
uint64_t uuid7_unix_ms(const Uuid& u);
std::string to_string(const Uuid& u);           // 8-4-4-4-12 lowercase hex
bool parse_uuid(std::string_view s, Uuid& out);  // exact 36-character form only

struct IdSource {
    virtual ~IdSource() = default;
    // `context` names what is being created (site, kind, index); `tick` is the simulation tick.
    virtual Uuid make(uint64_t context, int64_t tick) = 0;
};

// Deterministic fixture ids: time = epoch + tick, random bits from the context hash.
class FixtureIds final : public IdSource {
public:
    FixtureIds(uint64_t epoch_ms, int tick_hz) : epoch_ms_(epoch_ms), tick_hz_(tick_hz) {}
    Uuid make(uint64_t context, int64_t tick) override;

private:
    uint64_t epoch_ms_;
    int tick_hz_;
};

}  // namespace forge::play
