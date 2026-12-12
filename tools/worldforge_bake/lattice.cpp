// Offline bridge. Keep all planet geometry and shared sample ownership in bobbin_forge.
// "locate LAT LON" prints a level-16 tile key. "samples KEY ..." streams fixed-size
// tile blocks on stdout (little-endian Q key then 129x129 Qddd = sample key + ECEF metres).
#include "forge/geo/CubeTile.hpp"
#include "forge/geo/Geodesy.hpp"
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <limits>
#include <string_view>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace {
template<class T> bool parse(std::string_view text, T& value) {
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data(), end, value);
    return result.ec == std::errc{} && result.ptr == end;
}

struct Sample { uint64_t key; double x, y, z; };
static_assert(std::endian::native == std::endian::little && sizeof(Sample) == 32);
static_assert(std::numeric_limits<double>::is_iec559 && forge::kSampleLevel == 23);
bool emit(uint64_t key) {
    forge::Tile tile;
    if (!forge::tile_from_key(key, tile) || tile.level != forge::kChunkLevel) return false;
    if (std::fwrite(&key, sizeof key, 1, stdout) != 1) return false;
    std::array<Sample, forge::kChunkSamples> row{};
    const int64_t i0 = int64_t(tile.i) * forge::kChunkIntervals;
    const int64_t j0 = int64_t(tile.j) * forge::kChunkIntervals;
    for (int j = 0; j < forge::kChunkSamples; ++j) {
        for (int i = 0; i < forge::kChunkSamples; ++i) {
            forge::CubeInt p;
            if (!forge::lattice_point(tile.face, forge::kSampleLevel, i0+i, j0+j, p)) return false;
            const auto xyz = forge::lattice_ecef(p, 0.0);
            row[i] = {forge::canonical_sample_key(p), xyz.x, xyz.y, xyz.z};
        }
        if (std::fwrite(row.data(), sizeof(Sample), row.size(), stdout) != row.size()) return false;
    }
    return true;
}
}

int main(int argc, char** argv) {
    if (argc == 4 && std::string_view(argv[1]) == "locate") {
        double lat{}, lon{};
        if (!parse(argv[2], lat) || !parse(argv[3], lon) || !std::isfinite(lat) ||
            !std::isfinite(lon) || std::abs(lat) > 90 || std::abs(lon) > 180) return 2;
        const auto p = forge::geodetic_to_ecef({forge::deg2rad(lat), forge::deg2rad(lon), 0});
        const auto key = forge::tile_key(forge::tile_at(p, forge::kChunkLevel));
        return std::printf("%llu\n", static_cast<unsigned long long>(key)) < 0 ? 1 : 0;
    }
    if (argc < 3 || argc > 34 || std::string_view(argv[1]) != "samples") return 2;
#ifdef _WIN32
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) return 1;
#endif
    for (int index = 2; index < argc; ++index) {
        uint64_t key{};
        if (!parse(argv[index], key) || !emit(key)) return 2;
    }
    return std::fflush(stdout) == 0 ? 0 : 1;
}
