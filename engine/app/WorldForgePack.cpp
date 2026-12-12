#include "app/WorldForgePack.hpp"

#include "forge/geo/CubeTile.hpp"
#include "forge/terrain/BakedHeight.hpp"

#include <algorithm>
#include <charconv>
#include <iterator>
#include <stdexcept>

namespace bm {
namespace {
using json = nlohmann::json;

constexpr const char* kPackFormat = "worldforge-height";
constexpr int kPackVersion = 1;
constexpr std::uint64_t kManifestMaxBytes = 1u << 20;
constexpr std::size_t kSamples = std::size_t(forge::kChunkSamples) * forge::kChunkSamples;

[[noreturn]] void refuse(const std::string& why) { throw DataError(why); }

std::uint64_t parse_seed(const json& terrain) {
    const auto it = terrain.find("seed");
    if (it == terrain.end() || !it->is_string()) refuse("world.json terrain.seed must be a hex string");
    std::string_view s = it->get_ref<const std::string&>();
    if (s.size() > 2 && s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) s.remove_prefix(2);
    std::uint64_t seed = 0;
    const auto [end, ec] = std::from_chars(s.data(), s.data() + s.size(), seed, 16);
    if (s.empty() || s.size() > 16 || ec != std::errc() || end != s.data() + s.size())
        refuse("world.json terrain.seed must be a hex string such as 0x0123abcd");
    return seed;
}

// One or more '/'-separated components of [A-Za-z0-9._-], none empty, none starting or ending with '.'.
// This rules out drive letters, roots, backslashes, "." and "..", and Windows trailing-dot aliases.
fs::path pack_folder(const fs::path& world_dir, const std::string& rel) {
    auto bad = [&] { refuse("world.json terrain.pack.path must be a relative folder inside the world: " + rel); };
    if (rel.empty() || rel.size() > 200) bad();
    fs::path out = world_dir;
    std::size_t start = 0;
    for (;;) {
        const std::size_t slash = rel.find('/', start);
        const std::string part = rel.substr(start, slash == std::string::npos ? std::string::npos : slash - start);
        if (part.empty() || part.front() == '.' || part.back() == '.') bad();
        for (char c : part)
            if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')) bad();
        out /= part;
        // A plain directory at every step: no symbolic links, junctions or files on the way.
        std::error_code ec;
        const auto st = fs::symlink_status(out, ec);
        if (ec || st.type() != fs::file_type::directory) refuse("pack folder is missing or not a plain directory: " + out.string());
        if (slash == std::string::npos) return out;
        start = slash + 1;
    }
}

Bytes read_payload(const fs::path& file, std::size_t bytes) {
    std::error_code ec;
    const auto st = fs::symlink_status(file, ec);
    if (ec || st.type() != fs::file_type::regular) refuse("pack payload is missing or not a regular file: " + file.string());
    Bytes data = read_file(file, bytes);
    require(data.size() == bytes, "pack payload has the wrong size: " + file.string());
    return data;
}

const json& member(const json& obj, const char* key, const std::string& where) {
    const auto it = obj.find(key);
    if (it == obj.end()) refuse(where + " lacks " + key);
    return *it;
}

void expect_int(const json& m, const char* key, int value) {
    const json& v = member(m, key, "pack manifest");
    if (!v.is_number_integer() || v.get<long long>() != value)
        refuse(std::string("pack manifest ") + key + " must be " + std::to_string(value));
}

void expect_string(const json& m, const char* key, const char* value) {
    const json& v = member(m, key, "pack manifest");
    if (!v.is_string() || v.get_ref<const std::string&>() != value)
        refuse(std::string("pack manifest ") + key + " must be \"" + value + "\"");
}

struct Pin {
    fs::path folder;
    std::string manifest_sha256;
};

Pin read_pin(const json& terrain, const fs::path& world_dir) {
    const auto it = terrain.find("pack");
    if (it == terrain.end() || !it->is_object()) refuse("world.json terrain.pack is required for terrain.baked");
    const json& pin = *it;
    for (const auto& [key, _] : pin.items())
        if (key != "path" && key != "format" && key != "version" && key != "manifest_sha256")
            refuse("world.json terrain.pack has an unknown key: " + key);
    const json& format = member(pin, "format", "world.json terrain.pack");
    if (!format.is_string() || format.get_ref<const std::string&>() != kPackFormat)
        refuse("world.json pins a pack format this build cannot read");
    const json& version = member(pin, "version", "world.json terrain.pack");
    if (!version.is_number_integer() || version.get<long long>() != kPackVersion)
        refuse("world.json pins a pack version this build cannot read (supported: 1)");
    const json& sha = member(pin, "manifest_sha256", "world.json terrain.pack");
    if (!sha.is_string() || !is_hex_digest(sha.get_ref<const std::string&>()))
        refuse("world.json terrain.pack.manifest_sha256 must be a lowercase SHA-256 hex digest");
    const json& path = member(pin, "path", "world.json terrain.pack");
    if (!path.is_string()) refuse("world.json terrain.pack.path must be a string");
    return {pack_folder(world_dir, path.get<std::string>()), sha.get<std::string>()};
}

// Validates everything except the payloads. Returns the provider notices.
std::vector<std::string> check_manifest(const json& m) {
    if (!m.is_object()) refuse("pack manifest must be a JSON object");
    static const char* const kKeys[] = {"format", "version", "purpose", "tile_level", "sample_level", "side",
                                        "source", "layout", "datum", "fields", "tiles"};
    for (const auto& [key, _] : m.items())
        if (std::find(std::begin(kKeys), std::end(kKeys), key) == std::end(kKeys))
            refuse("pack manifest has an unknown key: " + key);
    expect_string(m, "format", kPackFormat);
    expect_int(m, "version", kPackVersion);
    // Fixtures, surface previews (a DSM) and diagnostics never reach the runtime.
    const json& purpose = member(m, "purpose", "pack manifest");
    if (!purpose.is_string() || purpose.get_ref<const std::string&>() != "production")
        refuse("pack purpose must be \"production\"; got " + purpose.dump());
    expect_int(m, "tile_level", forge::kChunkLevel);
    expect_int(m, "sample_level", forge::kSampleLevel);
    expect_int(m, "side", forge::kChunkSamples);
    expect_string(m, "layout", "j-major,i-fastest");
    expect_string(m, "datum", "WGS84 ellipsoid");
    static const json kFields = {{"height", {{"type", "int32-le"}, {"unit", "mm"}, {"nodata", nullptr}}},
                                 {"blend", {{"type", "uint16-le"}, {"unit", "1/65535"}, {"nodata", nullptr}}}};
    if (member(m, "fields", "pack manifest") != kFields)
        refuse("pack manifest fields must be exactly the version 1 height and blend fields");
    const json& source = member(m, "source", "pack manifest");
    const json* notices = nullptr;
    if (source.is_object()) {
        const auto inputs = source.find("inputs");
        if (inputs != source.end() && inputs->is_object()) {
            const auto n = inputs->find("notices");
            if (n != inputs->end()) notices = &*n;
        }
    }
    if (!notices || !notices->is_array() || notices->empty())
        refuse("pack manifest source.inputs.notices must list the provider notices");
    std::vector<std::string> out;
    for (const json& n : *notices) {
        if (!n.is_string() || n.get_ref<const std::string&>().empty()) refuse("pack notices must be nonempty strings");
        out.push_back(n.get<std::string>());
    }
    const json& tiles = member(m, "tiles", "pack manifest");
    if (!tiles.is_object() || tiles.empty()) refuse("pack manifest tiles must be a nonempty object");
    if (tiles.size() > forge::BakedHeight::kMaxTiles)
        refuse("pack lists too many tiles (" + std::to_string(tiles.size()) + " > " +
               std::to_string(forge::BakedHeight::kMaxTiles) + ")");
    for (const auto& [name, entry] : tiles.items()) {
        bool hex = name.size() == 16;
        for (char c : name) hex = hex && ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'));
        if (!hex) refuse("pack tile name " + name + " is not 16 lowercase hex digits");
        const std::uint64_t key = std::stoull(name, nullptr, 16);
        forge::Tile t;
        if (!forge::tile_from_key(key, t) || t.level != forge::kChunkLevel || forge::tile_key(t) != key)
            refuse("pack tile " + name + " is not a level-16 chunk");
        if (!entry.is_object() || entry.size() != 2 || !entry.contains("height") || !entry.contains("blend"))
            refuse("pack tile entry " + name + " must be exactly {height, blend}");
        for (const char* f : {"height", "blend"})
            if (!entry.at(f).is_string() || !is_hex_digest(entry.at(f).get_ref<const std::string&>()))
                refuse("pack tile " + name + " " + f + " is not a SHA-256 hex digest");
    }
    return out;
}

forge::BakedHeight::Region read_region(const fs::path& folder, const json& tiles) {
    forge::BakedHeight::Region region;
    region.reserve(tiles.size());
    for (const auto& [name, entry] : tiles.items()) {
        const Bytes h = read_payload(folder / (name + ".i32"), kSamples * 4);
        require(to_hex(sha256(h)) == entry.at("height").get_ref<const std::string&>(), "pack tile " + name + " height hash mismatch");
        const Bytes w = read_payload(folder / (name + ".u16"), kSamples * 2);
        require(to_hex(sha256(w)) == entry.at("blend").get_ref<const std::string&>(), "pack tile " + name + " blend hash mismatch");
        forge::BakedHeight::Chunk chunk;
        chunk.millimetres.resize(kSamples);
        chunk.blend.resize(kSamples);
        for (std::size_t n = 0; n < kSamples; ++n) {
            chunk.millimetres[n] = static_cast<std::int32_t>(le32(h, 4 * n));
            chunk.blend[n] = static_cast<std::uint16_t>(w[2 * n] | (w[2 * n + 1] << 8));
        }
        region.emplace(std::stoull(name, nullptr, 16), std::move(chunk));
    }
    return region;
}
}  // namespace

WorldTerrain open_world_terrain(const json& world, const fs::path& dir) {
    try {
        if (!world.is_object()) refuse("world.json must be a JSON object");
        const auto tit = world.find("terrain");
        if (tit == world.end() || !tit->is_object()) refuse("world.json terrain must be an object");
        const json& terrain = *tit;
        const std::string name = world.value("name", std::string("world"));
        const json& gen = member(terrain, "generator", "world.json terrain");
        const std::string generator = gen.is_string() ? gen.get<std::string>() : gen.dump();
        WorldTerrain out;
        out.seed = parse_seed(terrain);
        const std::string seed_text = terrain.at("seed").get<std::string>();
        if (generator == forge::SyntheticHeight::kGenerator) {  // M1b: identity unchanged
            out.base = std::make_unique<forge::SyntheticHeight>(out.seed);
            out.template_digest = "worldforge:" + name + ":seed=" + seed_text + ":v1";
            out.generators = {{forge::SyntheticHeight::kGenerator, forge::SyntheticHeight::kMajor, forge::SyntheticHeight::kMinor},
                              {"terrain.mesh", 1, 0}};
            return out;
        }
        if (generator != forge::BakedHeight::kGenerator) refuse("unsupported terrain generator: " + generator);
        const json& major = member(terrain, "major", "world.json terrain");
        const json& minor = member(terrain, "minor", "world.json terrain");
        if (!major.is_number_integer() || !minor.is_number_integer() || major.get<long long>() != forge::BakedHeight::kMajor ||
            minor.get<long long>() != forge::BakedHeight::kMinor)
            refuse("unsupported terrain.baked generator version");
        const Pin pin = read_pin(terrain, dir);
        const fs::path manifest_path = pin.folder / "manifest.json";
        std::error_code ec;
        if (fs::symlink_status(manifest_path, ec).type() != fs::file_type::regular)
            refuse("pack manifest is missing or not a regular file: " + manifest_path.string());
        const Bytes raw = read_file(manifest_path, kManifestMaxBytes);
        const std::string sha = to_hex(sha256(raw));
        if (sha != pin.manifest_sha256) refuse("pack manifest digest " + sha + " does not match the world.json pin");
        json manifest;
        try {
            manifest = json::parse(raw.begin(), raw.end());
        } catch (const json::exception& e) {
            refuse(std::string("pack manifest is not valid JSON: ") + e.what());
        }
        out.notices = check_manifest(manifest);
        const json& tiles = manifest.at("tiles");
        try {
            out.base = std::make_unique<forge::BakedHeight>(out.seed, read_region(pin.folder, tiles));
        } catch (const std::invalid_argument& e) {
            refuse(std::string("pack region refused: ") + e.what());
        }
        out.pack_manifest_sha256 = sha;
        out.pack_tiles = tiles.size();
        out.template_digest = "worldforge:" + name + ":seed=" + seed_text + ":pack=" + kPackFormat + "/" +
                              std::to_string(kPackVersion) + "/" + sha + ":v1";
        out.generators = {{forge::BakedHeight::kGenerator, forge::BakedHeight::kMajor, forge::BakedHeight::kMinor},
                          {forge::SyntheticHeight::kGenerator, forge::SyntheticHeight::kMajor, forge::SyntheticHeight::kMinor},
                          {"terrain.mesh", 1, 0}};
        return out;
    } catch (const json::exception& e) {
        refuse(std::string("world.json: ") + e.what());
    }
}

}  // namespace bm
