#include "forge/ecology/NaturalSite.hpp"

#include <cstdio>

#include "forge/geo/Hash.hpp"

namespace forge::eco {

uint64_t natural_site_key(const NaturalSiteTuple& t) {
    uint64_t h = kNaturalSiteDomain;
    h = hash_combine(h, kNaturalSiteKeyVersion);
    h = hash_combine(h, t.world_seed);
    h = hash_combine(h, t.layer);
    h = hash_combine(h, t.species_group);
    h = hash_combine(h, t.generator_major);
    h = hash_combine(h, t.tile_key);
    h = hash_combine(h, t.site_index);
    return h;
}

std::string describe(const NaturalSiteTuple& t) {
    char buf[160];
    std::snprintf(buf, sizeof buf, "seed=0x%016llx layer=%u group=%u major=%u tile=0x%016llx index=%u",
                  (unsigned long long)t.world_seed, t.layer, t.species_group, t.generator_major,
                  (unsigned long long)t.tile_key, t.site_index);
    return buf;
}

bool SiteRegistry::record(uint64_t digest, const NaturalSiteTuple& t, std::string& err) {
    auto [it, inserted] = by_digest_.emplace(digest, t);
    if (inserted || it->second == t) return true;
    char buf[48];
    std::snprintf(buf, sizeof buf, "0x%016llx", (unsigned long long)digest);
    err = std::string("natural-site digest ") + buf + " is shared by two tuples: {" + describe(it->second) + "} and {" +
          describe(t) + "}";
    return false;
}

const NaturalSiteTuple* SiteRegistry::find(uint64_t digest) const {
    auto it = by_digest_.find(digest);
    return it == by_digest_.end() ? nullptr : &it->second;
}

}  // namespace forge::eco
