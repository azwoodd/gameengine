#include "CandidatePrep.hpp"

#include <set>

namespace bm {

bool ValidationCache::fresh(const fs::path& p, const std::string& role) {
    std::error_code ec;
    auto size = fs::file_size(p, ec);
    if (ec) return false;
    auto time = fs::last_write_time(p, ec).time_since_epoch().count();
    if (ec) return false;
    std::lock_guard lock(mutex_);
    auto it = entries_.find(p.string() + "|" + role);
    return it != entries_.end() && it->second.first == size && it->second.second == std::int64_t(time);
}

void ValidationCache::remember(const fs::path& p, const std::string& role) {
    std::error_code ec;
    auto size = fs::file_size(p, ec);
    auto time = fs::last_write_time(p, ec).time_since_epoch().count();
    if (ec) return;
    std::lock_guard lock(mutex_);
    entries_[p.string() + "|" + role] = {size, std::int64_t(time)};
}

CandidateResult prepare_candidate(const RevisionStore& store, const std::string& digest, const DVec3* focus, float radius,
                                  ValidationCache& cache, const std::atomic<bool>& cancel) {
    CandidateResult r;
    r.digest = digest;
    Stopwatch sw;
    try {
        auto rev = store.load(digest);  // index digest, structure, references, IDs
        // Role per object: a digest may only be used in roles whose payload type matches.
        std::vector<std::pair<std::string, std::string>> objects;  // (digest, role)
        std::set<std::pair<std::string, std::string>> seen;
        auto add = [&](const std::string& d, const char* role) {
            if (!d.empty() && seen.insert({d, role}).second) objects.push_back({d, role});
        };
        for (const auto& a : rev->assets) {
            add(a.mesh, "mesh");
            add(a.collision, "collision");
        }
        for (const auto& m : rev->materials) {
            add(m.tex_base, "texture");
            add(m.tex_normal, "texture");
            add(m.tex_orm, "texture");
            add(m.tex_splat, "texture");
        }
        // Collision needed around the player at activation (built now, handed to the asset manager).
        std::set<std::string> near;
        if (focus) {
            for (const auto& p : rev->placements) {
                const auto& a = rev->assets[p.asset];
                if (a.collision.empty()) continue;
                float reach = a.has_bounds ? length(a.bounds.extent()) * p.scale : 0.f;
                double dx = p.position.x - focus->x, dz = p.position.z - focus->z;
                if (std::sqrt(dx * dx + dz * dz) <= double(radius + reach)) near.insert(a.collision);
            }
        }
        for (const auto& [d, role] : objects) {
            if (cancel.load()) {
                r.cancelled = true;
                r.reason = "cancelled: a newer revision was published";
                return r;
            }
            fs::path path = store.object_path(d);
            bool cached = cache.fresh(path, role) && !(role == "collision" && near.count(d));
            if (cached) {
                ++r.objects_from_cache;
                continue;
            }
            Bytes payload;
            try {
                payload = store.read_object(d);  // existence, size limit, file digest, OWPK envelope
            } catch (const std::exception& e) {
                throw DataError(role + " object " + d.substr(0, 12) + ": " + e.what());
            }
            try {
                if (role == "mesh") {
                    parse_mesh(payload);
                } else if (role == "texture") {
                    parse_dds(payload);
                } else {
                    CollisionData c = parse_col1(payload);
                    if (near.count(d)) {
                        PreparedCollision pc{d, PhysicsWorld::build_shape(c), c.surface, payload.size()};
                        r.collisions.push_back(std::move(pc));
                    }
                }
            } catch (const std::exception& e) {
                throw DataError(role + " object " + d.substr(0, 12) + " is invalid: " + e.what());
            }
            cache.remember(path, role);
            ++r.objects_checked;
        }
        r.revision = rev;
        r.ok = true;
    } catch (const std::exception& e) {
        r.ok = false;
        r.reason = e.what();
    }
    r.seconds = sw.seconds();
    return r;
}

}  // namespace bm
