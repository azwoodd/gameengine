// WorldForge M2 production pack reader and terrain identity. No renderer, physics or GPU.
// Usage: worldforge_pack_tests SCRATCH_DIR (created fresh; must not exist).
#include "app/WorldForgePack.hpp"
#include "forge/terrain/BakedHeight.hpp"

#include <cstdio>
#include <cstring>
#include <fstream>
#include <functional>

using namespace bm;
using json = nlohmann::json;

namespace {
int failures = 0;
void check(bool pass, const char* what) {
    if (!pass) {
        std::fprintf(stderr, "FAIL: %s\n", what);
        ++failures;
    }
}

constexpr int S = forge::kChunkSamples;
const forge::Tile kTile{4, forge::kChunkLevel, 32000, 30000};
const char* kSeed = "0x57414c4b53454544";

std::string hex_key(std::uint64_t key) {
    char name[17];
    std::snprintf(name, sizeof name, "%016llx", static_cast<unsigned long long>(key));
    return name;
}

Bytes le_i32(const std::vector<std::int32_t>& v) {
    Bytes b(v.size() * 4);
    for (size_t i = 0; i < v.size(); ++i)
        for (int k = 0; k < 4; ++k) b[4 * i + k] = std::uint8_t(std::uint32_t(v[i]) >> (8 * k));
    return b;
}
Bytes le_u16(const std::vector<std::uint16_t>& v) {
    Bytes b(v.size() * 2);
    for (size_t i = 0; i < v.size(); ++i) {
        b[2 * i] = std::uint8_t(v[i]);
        b[2 * i + 1] = std::uint8_t(v[i] >> 8);
    }
    return b;
}
void put(const fs::path& p, const Bytes& b) {
    std::ofstream(p, std::ios::binary | std::ios::trunc).write(reinterpret_cast<const char*>(b.data()), std::streamsize(b.size()));
}
void put_text(const fs::path& p, const std::string& s) { std::ofstream(p, std::ios::binary | std::ios::trunc) << s; }
std::string sha_of(const Bytes& b) { return to_hex(sha256(b)); }
std::string sha_text(const std::string& s) { return to_hex(sha256(ByteSpan(reinterpret_cast<const std::uint8_t*>(s.data()), s.size()))); }

json production_manifest() {
    return {{"format", "worldforge-height"}, {"version", 1}, {"purpose", "production"},
            {"tile_level", 16}, {"sample_level", 23}, {"side", 129},
            {"layout", "j-major,i-fastest"}, {"datum", "WGS84 ellipsoid"},
            {"fields", {{"height", {{"type", "int32-le"}, {"unit", "mm"}, {"nodata", nullptr}}},
                        {"blend", {{"type", "uint16-le"}, {"unit", "1/65535"}, {"nodata", nullptr}}}}},
            {"source", {{"recipe", "test-production"},
                        {"inputs", {{"notices", {"Test notice A", "Test notice B"}}}}}},
            {"tiles", json::object()}};
}

// Writes a valid one-tile production pack under world/terrain/height and returns its manifest digest.
struct Fixture {
    fs::path world;
    fs::path pack;
    Bytes heights, blend;
    json manifest;
    std::string write_manifest(const json& m) {
        const std::string text = m.dump() + "\n";
        put_text(pack / "manifest.json", text);
        return sha_text(text);
    }
};

Fixture make_pack(const fs::path& world) {
    Fixture f;
    f.world = world;
    f.pack = world / "terrain" / "height";
    fs::create_directories(f.pack);
    std::vector<std::int32_t> mm(S * S, 150000);
    std::vector<std::uint16_t> w(S * S, 0);
    w[64 * S + 64] = 65535;  // fully regional at the centre, synthetic on every edge
    mm[64 * S + 64] = 123456;
    f.heights = le_i32(mm);
    f.blend = le_u16(w);
    const std::string name = hex_key(forge::tile_key(kTile));
    put(f.pack / (name + ".i32"), f.heights);
    put(f.pack / (name + ".u16"), f.blend);
    f.manifest = production_manifest();
    f.manifest["tiles"][name] = {{"height", sha_of(f.heights)}, {"blend", sha_of(f.blend)}};
    return f;
}

json synthetic_world() {
    return {{"format", "worldforge-world"}, {"version", 1}, {"name", "synthetic-m1b"},
            {"note", "SYNTHETIC terrain for M1b; not real geography"},
            {"terrain", {{"generator", "terrain.synthetic"}, {"major", 1}, {"minor", 0}, {"seed", kSeed}}},
            {"anchor", {{"lat_deg", 20.0}, {"lon_deg", 44.995}}},
            {"save", "saves/world.wfsave"}};
}

json baked_world(const std::string& manifest_sha) {
    json w = synthetic_world();
    w["name"] = "loweswater-test";
    w.erase("note");
    w["terrain"] = {{"generator", "terrain.baked"}, {"major", 1}, {"minor", 0}, {"seed", kSeed},
                    {"pack", {{"path", "terrain/height"}, {"format", "worldforge-height"}, {"version", 1},
                              {"manifest_sha256", manifest_sha}}}};
    return w;
}

bool refused(const std::function<void()>& f, const char* expect) {
    try {
        f();
    } catch (const DataError& e) {
        if (expect && !std::strstr(e.what(), expect)) {
            std::fprintf(stderr, "  unexpected refusal text: %s (wanted %s)\n", e.what(), expect);
            return false;
        }
        return true;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "  wrong exception type: %s\n", e.what());
        return false;
    }
    return false;
}

// Positive cases must report an unexpected refusal as a named failure, not abort the run.
void expect_ok(const char* what, const std::function<void()>& body) {
    try {
        body();
    } catch (const std::exception& e) {
        std::fprintf(stderr, "FAIL: %s: unexpected exception: %s\n", what, e.what());
        ++failures;
    }
}

forge::CubeInt centre_sample() {
    forge::CubeInt p;
    forge::lattice_point(kTile.face, forge::kSampleLevel, std::int64_t(kTile.i) * forge::kChunkIntervals + 64,
                         std::int64_t(kTile.j) * forge::kChunkIntervals + 64, p);
    return p;
}
}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        std::fprintf(stderr, "usage: worldforge_pack_tests SCRATCH_DIR\n");
        return 2;
    }
    const fs::path root = argv[1];
    if (fs::exists(root)) {
        std::fprintf(stderr, "scratch directory must not exist: %s\n", root.string().c_str());
        return 2;
    }
    fs::create_directories(root);
    int case_no = 0;
    auto fresh = [&] { return root / ("case" + std::to_string(++case_no)); };

    // Synthetic worlds keep the exact M1b template identity and generator pins.
    expect_ok("synthetic world", [&] {
        const auto t = open_world_terrain(synthetic_world(), fresh());
        check(t.template_digest == "worldforge:synthetic-m1b:seed=0x57414c4b53454544:v1", "synthetic template digest unchanged");
        check(t.seed == 0x57414c4b53454544ull, "synthetic seed");
        check(t.generators.size() == 2 && t.generators[0].name == "terrain.synthetic" && t.generators[0].major == 1 &&
                  t.generators[0].minor == 0 && t.generators[1].name == "terrain.mesh",
              "synthetic generator pins unchanged");
        check(t.pack_manifest_sha256.empty() && t.notices.empty(), "synthetic has no pack");
        forge::SyntheticHeight reference(0x57414c4b53454544ull);
        check(t.base && t.base->height_mm(centre_sample()) == reference.height_mm(centre_sample()), "synthetic heights");
    });

    // A valid production pack loads, is pinned in the template identity and keeps its notices.
    expect_ok("valid production pack", [&] {
        auto f = make_pack(fresh());
        const std::string sha = f.write_manifest(f.manifest);
        const auto t = open_world_terrain(baked_world(sha), f.world);
        check(t.pack_manifest_sha256 == sha, "pack digest reported");
        check(t.pack_tiles == 1, "pack tile count");
        check(t.template_digest == "worldforge:loweswater-test:seed=0x57414c4b53454544:pack=worldforge-height/1/" + sha + ":v1",
              "baked template digest pins pack format, version and digest");
        check(t.generators.size() == 3 && t.generators[0].name == "terrain.baked" && t.generators[1].name == "terrain.synthetic" &&
                  t.generators[2].name == "terrain.mesh",
              "baked generator pins");
        check(t.notices == std::vector<std::string>({"Test notice A", "Test notice B"}), "notices kept");
        check(t.base && t.base->height_mm(centre_sample()) == 123456, "regional height at full blend");
    });

    // Refusals. Each case rewrites the manifest so that only the named defect remains.
    auto refuse_manifest = [&](const char* what, const char* expect, const std::function<void(json&)>& edit) {
        auto f = make_pack(fresh());
        json m = f.manifest;
        edit(m);
        const std::string sha = f.write_manifest(m);
        check(refused([&] { open_world_terrain(baked_world(sha), f.world); }, expect), what);
    };
    for (const char* purpose : {"fixture", "surface-preview", "surface-diagnostic", "production-draft"})
        refuse_manifest("non-production purpose refused", "purpose", [&](json& m) { m["purpose"] = purpose; });
    refuse_manifest("missing purpose refused", "purpose", [](json& m) { m.erase("purpose"); });
    refuse_manifest("wrong format refused", "format", [](json& m) { m["format"] = "worldforge-analysis"; });
    refuse_manifest("wrong version refused", "version", [](json& m) { m["version"] = 2; });
    refuse_manifest("wrong sample level refused", "sample_level", [](json& m) { m["sample_level"] = 22; });
    refuse_manifest("wrong side refused", "side", [](json& m) { m["side"] = 128; });
    refuse_manifest("wrong datum refused", "datum", [](json& m) { m["datum"] = "EGM2008"; });
    refuse_manifest("wrong layout refused", "layout", [](json& m) { m["layout"] = "i-major"; });
    refuse_manifest("unknown field refused", "fields", [](json& m) { m["fields"]["class"] = {{"type", "uint8"}}; });
    refuse_manifest("wrong height field type refused", "fields", [](json& m) { m["fields"]["height"]["type"] = "float32-le"; });
    refuse_manifest("missing notices refused", "notices", [](json& m) { m["source"]["inputs"].erase("notices"); });
    refuse_manifest("empty notices refused", "notices", [](json& m) { m["source"]["inputs"]["notices"] = json::array(); });
    refuse_manifest("empty tile set refused", "tiles", [](json& m) { m["tiles"] = json::object(); });
    refuse_manifest("uppercase tile name refused", "tile name", [](json& m) {
        auto v = m["tiles"].begin().value();
        std::string name = m["tiles"].begin().key();
        for (auto& c : name) c = char(std::toupper(static_cast<unsigned char>(c)));
        m["tiles"] = {{name, v}};
    });
    refuse_manifest("non-chunk tile key refused", "tile", [](json& m) {
        auto v = m["tiles"].begin().value();
        forge::Tile t = kTile;
        t.level = 15;
        m["tiles"] = {{hex_key(forge::tile_key(t)), v}};
    });
    refuse_manifest("tile hash not hex refused", "digest", [](json& m) { m["tiles"].begin().value()["height"] = "xyz"; });
    refuse_manifest("extra tile entry key refused", "tile entry", [](json& m) { m["tiles"].begin().value()["class"] = std::string(64, '0'); });
    refuse_manifest("too many tiles refused before reading files", "too many tiles", [](json& m) {
        const auto v = m["tiles"].begin().value();
        for (std::uint32_t k = 0; k < forge::BakedHeight::kMaxTiles; ++k) {
            forge::Tile t = kTile;
            t.i += 1 + k;
            m["tiles"][hex_key(forge::tile_key(t))] = v;
        }
    });
    refuse_manifest("tile payload hash mismatch refused", "hash", [](json& m) {
        m["tiles"].begin().value()["height"] = std::string(64, 'a');
    });

    // Payload defects with an otherwise valid, correctly pinned manifest.
    auto refuse_files = [&](const char* what, const char* expect, const std::function<void(Fixture&, const std::string&)>& edit) {
        auto f = make_pack(fresh());
        const std::string sha = f.write_manifest(f.manifest);
        edit(f, hex_key(forge::tile_key(kTile)));
        check(refused([&] { open_world_terrain(baked_world(sha), f.world); }, expect), what);
    };
    refuse_files("corrupt height payload refused", "hash", [](Fixture& f, const std::string& n) {
        Bytes b = f.heights;
        b[1000] ^= 1;
        put(f.pack / (n + ".i32"), b);
    });
    refuse_files("missing blend payload refused", nullptr, [](Fixture& f, const std::string& n) { fs::remove(f.pack / (n + ".u16")); });
    refuse_files("truncated height payload refused", nullptr, [](Fixture& f, const std::string& n) {
        Bytes b = f.heights;
        b.pop_back();
        put(f.pack / (n + ".i32"), b);
    });
    refuse_files("oversized blend payload refused", nullptr, [](Fixture& f, const std::string& n) {
        Bytes b = f.blend;
        b.push_back(0);
        put(f.pack / (n + ".u16"), b);
    });
    refuse_files("substituted manifest refused", "manifest", [](Fixture& f, const std::string&) {
        json m = f.manifest;
        m["source"]["recipe"] = "someone-else";
        f.write_manifest(m);
    });
    refuse_files("missing manifest refused", nullptr, [](Fixture& f, const std::string&) { fs::remove(f.pack / "manifest.json"); });
    refuse_files("missing pack folder refused", nullptr, [](Fixture& f, const std::string&) { fs::remove_all(f.pack); });
    refuse_files("oversized manifest refused", nullptr, [](Fixture& f, const std::string&) {
        put_text(f.pack / "manifest.json", std::string((1u << 20) + 1, ' '));
    });

    // Region defects that only BakedHeight can see surface as data errors, not crashes.
    {
        auto f = make_pack(fresh());
        const std::string name = hex_key(forge::tile_key(kTile));
        std::vector<std::uint16_t> w(S * S, 0);
        w[0] = 1;  // nonzero blend on an exposed edge
        f.blend = le_u16(w);
        put(f.pack / (name + ".u16"), f.blend);
        f.manifest["tiles"][name]["blend"] = sha_of(f.blend);
        const std::string sha = f.write_manifest(f.manifest);
        check(refused([&] { open_world_terrain(baked_world(sha), f.world); }, "boundary"), "nonzero boundary refused");
    }

    // world.json defects: wrong pins, unsafe paths and unknown generators.
    auto refuse_world = [&](const char* what, const char* expect, const std::function<void(json&)>& edit) {
        auto f = make_pack(fresh());
        json w = baked_world(f.write_manifest(f.manifest));
        edit(w);
        check(refused([&] { open_world_terrain(w, f.world); }, expect), what);
    };
    refuse_world("changed manifest pin refused", "manifest", [](json& w) { w["terrain"]["pack"]["manifest_sha256"] = std::string(64, 'b'); });
    refuse_world("non-hex manifest pin refused", "manifest_sha256", [](json& w) { w["terrain"]["pack"]["manifest_sha256"] = "abc"; });
    refuse_world("missing pack pin refused", "pack", [](json& w) { w["terrain"].erase("pack"); });
    refuse_world("pinned version mismatch refused", "version", [](json& w) { w["terrain"]["pack"]["version"] = 2; });
    refuse_world("pinned format mismatch refused", "format", [](json& w) { w["terrain"]["pack"]["format"] = "worldforge-analysis"; });
    refuse_world("parent path refused", "path", [](json& w) { w["terrain"]["pack"]["path"] = "../height"; });
    refuse_world("absolute path refused", "path", [](json& w) { w["terrain"]["pack"]["path"] = "C:/height"; });
    refuse_world("rooted path refused", "path", [](json& w) { w["terrain"]["pack"]["path"] = "/height"; });
    refuse_world("unknown generator refused", "generator", [](json& w) { w["terrain"]["generator"] = "terrain.other"; });
    refuse_world("baked generator version refused", "generator", [](json& w) { w["terrain"]["major"] = 2; });
    refuse_world("bad seed refused", "seed", [](json& w) { w["terrain"]["seed"] = "not-hex"; });

    // A different but valid pack pinned by a changed world.json changes the template identity, so an
    // existing save made against the first pack is refused by the store's template check.
    expect_ok("repinned pack", [&] {
        auto f = make_pack(fresh());
        const std::string first = f.write_manifest(f.manifest);
        json m = f.manifest;
        m["source"]["recipe"] = "rebaked";
        const std::string second = f.write_manifest(m);
        const auto t2 = open_world_terrain(baked_world(second), f.world);
        check(first != second && t2.template_digest.find(second) != std::string::npos &&
                  t2.template_digest.find(first) == std::string::npos,
              "repinned pack changes template identity");
    });

    std::error_code ec;
    fs::remove_all(root, ec);
    if (failures) {
        std::fprintf(stderr, "%d failure(s)\n", failures);
        return 1;
    }
    std::printf("worldforge_pack_tests: all checks passed\n");
    return 0;
}
