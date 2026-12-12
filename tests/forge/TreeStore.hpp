#pragma once
// TEST-ONLY experimental persistence for the tree simulation (checkpoint 3). Not a shipping database and
// not a runtime loader: it is compiled into forge_tests only. It mirrors S6 and the M1a WorldStore:
// one writer; versioned ops; the op row, the materialised rows it changes and the committed state hash in
// one transaction (WAL, synchronous=FULL); on open the rows must decode, pass the simulation's own
// validation and hash to the committed value, and a full replay of the op log must agree op by op.
// The production WorldStore (schema 1) and EditJournal are untouched; see TREE_STORE_PROPOSAL.md.
#include <cstdint>
#include <filesystem>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "forge/gameplay/TreeInteraction.hpp"

struct sqlite3;

namespace treestore {

using namespace forge;
using namespace forge::play;

constexpr int kSchemaMajor = 1, kSchemaMinor = 0;
constexpr const char* kGenerator = "ecology.trees";

enum class Fault : int { AfterBegin = 1, AfterOpRow = 2, AfterRows = 3, BeforeCommit = 4, AfterCommit = 5 };

struct Config {
    uint64_t world_seed = 0;
    uint32_t gen_major = 1, gen_minor = 0;  // ecology.trees generator of this build
    int schema_major = kSchemaMajor, schema_minor = kSchemaMinor;  // only tests change these (to fake old or new stores)
};

struct OpenStats {
    double open_ms = 0, replay_ms = 0;
    int64_t ops = 0;
    size_t trees = 0, actors = 0;
    int64_t tree_bytes = 0, actor_bytes = 0, op_bytes = 0;
    bool upgraded_minor = false;
};

class TreeStore {
public:
    static std::unique_ptr<TreeStore> create(const std::filesystem::path& path, const Config& cfg, const Rules& rules,
                                             const std::vector<eco::TreeSite>& sites, std::string& err);
    // Verifies the store and loads its state into `sim` (which must use the same rules and sites).
    static std::unique_ptr<TreeStore> open(const std::filesystem::path& path, const Config& cfg, const Rules& rules,
                                           const std::vector<eco::TreeSite>& sites, TreeSim& sim, std::string& err,
                                           OpenStats* stats = nullptr);
    ~TreeStore();
    TreeStore(const TreeStore&) = delete;
    TreeStore& operator=(const TreeStore&) = delete;

    // One op as one transaction. Validated first against the store's own copy of the state.
    bool commit(const TreeOp& op, std::string& err);
    int64_t op_count() const { return op_count_; }
    uint64_t state_hash() const;
    void set_fault_hook(std::function<void(Fault)> f) { fault_ = std::move(f); }

private:
    TreeStore(const Rules& rules, const std::vector<eco::TreeSite>& sites);
    void fault(Fault f) const {
        if (fault_) fault_(f);
    }

    sqlite3* db_ = nullptr;
    FixtureIds ids_;  // op uuids (and the shadow's id source; apply() never mints ids)
    std::unique_ptr<TreeSim> shadow_;
    int64_t op_count_ = 0;
    std::function<void(Fault)> fault_;
};

}  // namespace treestore
