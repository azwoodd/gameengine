#pragma once
// World store v0 (S6, contracts A4, A6, A9): one SQLite file per world save.
//
// - Authoritative records: the op log (`ops`) and materialised edit rasters (`field_edits`). Meshes and
//   other derived data are caches outside the store and can always be deleted.
// - Every operation is one transaction (WAL, synchronous=FULL): a crash leaves the last committed state.
// - The schema version is PRAGMA user_version. Opening runs pending migrations, each in its own
//   transaction, after writing a pre-migration backup. A store newer than this build is refused.
// - Generator versions are pinned. A different major version, an older minor version or a missing
//   generator is refused; a newer minor version is accepted and recorded in `pin_history`.
// - The stored state hash is checked against the rasters on every open; a mismatch is refused.
#include <cstdint>
#include <filesystem>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "forge/terrain/TerrainEdits.hpp"

struct sqlite3;

namespace forge {

struct GeneratorPin {
    std::string name;
    int major = 0;
    int minor = 0;
};

struct Migration {
    int from = 0;
    int to = 0;
    std::string description;
    std::string sql;
};

struct StoreConfig {
    std::string template_digest;              // identity of the world template the save belongs to
    uint64_t world_seed = 0;
    std::vector<GeneratorPin> generators;     // generator versions of this build
    std::vector<Migration> extra_migrations;  // appended after the built-in list (tests, future versions)
};

constexpr int kStoreSchemaVersion = 1;
constexpr uint32_t kStoreApplicationId = 0x57464731;  // "WFG1"
const std::vector<Migration>& builtin_migrations();

struct StoredOp {
    int64_t seq = 0;
    std::string type;
    int version = 0;
    std::vector<uint8_t> payload;
    uint64_t state_after = 0;
};

// Points in commit_brush where tests can simulate a crash.
enum class FaultPoint : int { AfterBegin = 1, AfterOpRow = 2, AfterRasters = 3, BeforeCommit = 4, AfterCommit = 5 };

class WorldStore {
public:
    static std::unique_ptr<WorldStore> create(const std::filesystem::path& path, const StoreConfig& cfg, std::string& err);
    static std::unique_ptr<WorldStore> open(const std::filesystem::path& path, const StoreConfig& cfg, std::string& err);
    ~WorldStore();
    WorldStore(const WorldStore&) = delete;
    WorldStore& operator=(const WorldStore&) = delete;

    // Applies a brush as one atomic transaction and records it in the op log.
    bool commit_brush(const BrushOp& op, const HeightSource& base, std::string& err);

    const EditSet& edits() const { return edits_; }
    uint64_t state_hash() const { return state_hash_; }
    int64_t op_count() const { return op_count_; }
    int schema_version() const { return schema_version_; }
    const std::filesystem::path& path() const { return path_; }

    bool read_ops(std::vector<StoredOp>& out, std::string& err) const;
    bool read_pins(std::vector<GeneratorPin>& out, std::string& err) const;
    int64_t pin_history_count() const;
    // integrity_check, and the hash recomputed from the stored rasters equals the stored and live hash.
    bool verify(std::string& err) const;
    // Consistent online copy (SQLite backup API): includes committed data still in the WAL.
    bool backup_to(const std::filesystem::path& dst, std::string& err) const;
    bool checkpoint(std::string& err);
    void set_fault_hook(std::function<void(FaultPoint)> hook) { fault_ = std::move(hook); }

    // Replaces target (which must not be open) with a backup. Deletes target's stale -wal and -shm
    // first, so that WAL frames from the replaced file can never be applied to the restored one.
    static bool restore_backup(const std::filesystem::path& backup, const std::filesystem::path& target, std::string& err);
    // Re-applies every op of src to dst (an empty store) and checks each op's recorded state hash.
    static bool replay(const WorldStore& src, WorldStore& dst, const HeightSource& base, std::string& err);

private:
    WorldStore() = default;
    bool load(const StoreConfig& cfg, std::string& err);
    void fault(FaultPoint p) const {
        if (fault_) fault_(p);
    }

    sqlite3* db_ = nullptr;
    std::filesystem::path path_;
    EditSet edits_;
    uint64_t state_hash_ = 0;
    int64_t op_count_ = 0;
    int schema_version_ = 0;
    std::function<void(FaultPoint)> fault_;
};

}  // namespace forge
