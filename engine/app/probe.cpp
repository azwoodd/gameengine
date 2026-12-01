// bobbin_probe: headless validation of a revision store or a single compiled object.
//   bobbin_probe STORE_DIR [REVISION]   -> verifies the index and every referenced object
//   bobbin_probe --object FILE          -> verifies one OWPK object (mesh/collision/texture)
// Prints JSON; exit 0 when everything is valid, 1 otherwise.
#include "physics/Physics.hpp"
#include "world/Revision.hpp"

#include <nlohmann/json.hpp>

#include <set>

using namespace bm;
using json = nlohmann::json;

static json check_payload(ByteSpan payload) {
    json r;
    std::uint32_t tag = le32(payload, 0);
    char magic[5] = {char(tag), char(tag >> 8), char(tag >> 16), char(tag >> 24), 0};
    r["type"] = magic;
    if (std::string(magic) == "GEO1" || std::string(magic) == "MSH2") {
        auto m = parse_mesh(payload);
        r["vertices"] = m.vertices.size();
        r["indices"] = m.indices.size();
        r["lods"] = m.lods.size();
        r["submeshes"] = m.material_slots.size();
    } else if (std::string(magic) == "COL1") {
        auto c = parse_col1(payload);
        auto shape = PhysicsWorld::build_shape(c);  // must also be accepted by Jolt
        r["kind"] = int(c.kind);
        r["vertices"] = c.vertices.size();
        r["surface"] = surface_name(c.surface);
    } else if (std::string(magic) == "DDS ") {
        auto d = parse_dds(payload);
        r["format"] = int(d.format);
        r["width"] = d.width;
        r["height"] = d.height;
        r["mips"] = d.mips.size();
    } else {
        throw DataError("unknown payload type");
    }
    return r;
}

int main(int argc, char** argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: bobbin_probe STORE [REVISION] | --object FILE\n");
        return 2;
    }
    json out;
    try {
        if (std::string(argv[1]) == "--object") {
            if (argc < 3) return 2;
            Bytes data = read_file(argv[2], kMaxObjectBytes);
            out = check_payload(unwrap_owpk(data));
            out["ok"] = true;
            std::printf("%s\n", out.dump().c_str());
            return 0;
        }
        RevisionStore store(argv[1]);
        std::string digest = argc > 2 ? argv[2] : store.active().value_or("");
        require(!digest.empty(), "store has no active revision");
        auto rev = store.load(digest);
        std::set<std::string> objects;
        for (const auto& a : rev->assets) {
            objects.insert(a.mesh);
            if (!a.collision.empty()) objects.insert(a.collision);
        }
        for (const auto& m : rev->materials)
            for (const auto* t : {&m.tex_base, &m.tex_normal, &m.tex_orm, &m.tex_splat})
                if (!t->empty()) objects.insert(*t);
        json failures = json::array();
        std::map<std::string, int> types;
        std::uint64_t bytes = 0;
        for (const auto& d : objects) {
            try {
                Bytes payload = store.read_object(d);
                bytes += payload.size();
                types[check_payload(payload)["type"].get<std::string>()]++;
            } catch (const std::exception& e) {
                failures.push_back({{"object", d}, {"error", e.what()}});
            }
        }
        out = {{"revision", digest}, {"version", rev->version}, {"world", rev->world}, {"assets", rev->assets.size()},
               {"materials", rev->materials.size()}, {"placements", rev->placements.size()}, {"objects", objects.size()},
               {"payload_bytes", bytes}, {"types", types}, {"spawns", rev->spawns.size()}, {"water", rev->water.size()},
               {"interiors", rev->interiors.size()}, {"doors", rev->doors.size()}, {"vehicles", rev->vehicles.size()},
               {"roads", rev->roads.size()}, {"failures", failures}, {"ok", failures.empty()}};
        std::printf("%s\n", out.dump(2).c_str());
        return failures.empty() ? 0 : 1;
    } catch (const std::exception& e) {
        std::printf("%s\n", json({{"ok", false}, {"error", e.what()}}).dump().c_str());
        return 1;
    }
}
