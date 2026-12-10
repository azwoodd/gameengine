// V1.5 Studio: read-only catalogue over the existing validated revision index.
// No graphics, payload loading, file writes or second authoritative world database.
#pragma once
#include "world/Revision.hpp"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <cctype>
#include <limits>
#include <map>
#include <string_view>
#include <utility>

namespace bm::studio {
constexpr std::uint32_t none = std::numeric_limits<std::uint32_t>::max();
inline std::string lower(std::string_view s) {
    std::string out(s);
    for (char& c : out) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return out;
}
// Readable names WorldBuilder writes beside its source state (source/worldbuilder/names.json): for people only,
// never part of a revision and never an identity.
inline std::map<std::string,std::string> placement_names(const nlohmann::json& doc) {
    std::map<std::string,std::string> out;
    if (!doc.is_object() || !doc.contains("placements") || !doc["placements"].is_object()) return out;
    for (const auto& [id, v] : doc["placements"].items())
        if (v.is_object() && v.contains("name") && v["name"].is_string()) out[id] = v["name"].get<std::string>();
    return out;
}
struct Catalogue {
    std::string digest;
    std::map<std::string,std::string> names;  // placement id -> readable name (optional)
    std::string label(const std::string& id) const {
        auto it = names.find(id);
        return it == names.end() ? id : it->second + "  [" + id.substr(0, 8) + "]";
    }
    std::vector<std::uint32_t> uses;
    std::vector<std::string> asset_keys, placement_keys, material_keys;
    std::map<std::pair<std::int32_t,std::int32_t>, std::uint32_t> cells;
    void rebuild(const Revision& r) {
        digest = r.digest;
        uses.assign(r.assets.size(), 0);
        asset_keys.clear(); placement_keys.clear(); material_keys.clear(); cells.clear();
        asset_keys.reserve(r.assets.size());
        placement_keys.reserve(r.placements.size());
        material_keys.reserve(r.materials.size());
        for (const auto& a : r.assets)
            asset_keys.push_back(lower(a.id + " " + a.mesh + " " + a.collision));
        for (const auto& m : r.materials)
            material_keys.push_back(lower(m.id + " " + m.name + " " + m.tex_base + " " + m.tex_normal + " " + m.tex_orm + " " + m.tex_splat));
        for (std::size_t i=0; i<r.placements.size(); ++i) {
            const auto& p = r.placements[i];
            if (p.asset < uses.size()) ++uses[p.asset];
            ++cells[{p.cell_x,p.cell_z}];
            std::string key = i < r.placement_ids.size() ? r.placement_ids[i] : "";
            if (p.asset < r.assets.size()) key += " " + r.assets[p.asset].id;
            if (i < r.placement_ids.size()) {
                auto name = names.find(r.placement_ids[i]);
                if (name != names.end()) key += " " + name->second;
            }
            placement_keys.push_back(lower(key));
        }
    }
};
inline std::vector<std::uint32_t> filter(const std::vector<std::string>& keys, std::string_view query) {
    const auto q = lower(query);
    std::vector<std::uint32_t> rows;
    for (std::size_t i=0;i<keys.size();++i)
        if (q.empty() || keys[i].find(q)!=std::string::npos) rows.push_back(static_cast<std::uint32_t>(i));
    return rows;
}
inline std::uint32_t resolve_placement(const Revision& r, const std::string& id) {
    auto it = r.placement_index.find(id);
    return it != r.placement_index.end() && it->second < r.placements.size() ? it->second : none;
}
// After a new revision: drop members it no longer has; the primary stays if it survived, else the last member.
inline void prune_selection(const Revision& r, std::vector<std::string>& selection, std::string& primary) {
    std::erase_if(selection, [&](const std::string& id) { return resolve_placement(r, id) == none; });
    if (resolve_placement(r, primary) == none) primary = selection.empty() ? std::string() : selection.back();
}
}
