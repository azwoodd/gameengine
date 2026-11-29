// Candidate revision preparation (audit finding B03). A revision becomes active only after its index,
// every referenced payload (digest + semantic type check) and the collision near the player have been
// validated. Validation reads one object at a time (bounded memory) and caches results per file
// identity (size + modification time), so republishing re-validates only new or changed files.
#pragma once
#include "physics/Physics.hpp"
#include "world/Revision.hpp"

#include <atomic>
#include <mutex>
#include <unordered_map>

namespace bm {

struct PreparedCollision {
    std::string digest;
    ShapeRef shape;
    Surface surface = Surface::Default;
    std::uint64_t bytes = 0;
};

struct CandidateResult {
    std::string digest;
    std::shared_ptr<const Revision> revision;
    bool ok = false;
    bool cancelled = false;
    std::string reason;
    std::vector<PreparedCollision> collisions;  // shapes for the player's surroundings
    std::uint32_t objects_checked = 0, objects_from_cache = 0;
    double seconds = 0;
};

// Remembers which object files were fully validated (thread-safe). A file whose size or modification
// time changed is validated again.
class ValidationCache {
public:
    bool fresh(const fs::path& p, const std::string& role);
    void remember(const fs::path& p, const std::string& role);
private:
    std::mutex mutex_;
    std::unordered_map<std::string, std::pair<std::uintmax_t, std::int64_t>> entries_;
};

// `focus` is where the player will be when the candidate activates; collision for placements within
// `radius` of it is built and returned. `cancel` is polled between objects.
CandidateResult prepare_candidate(const RevisionStore& store, const std::string& digest, const DVec3* focus, float radius,
                                  ValidationCache& cache, const std::atomic<bool>& cancel);

}  // namespace bm
