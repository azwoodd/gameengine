#pragma once
// Asynchronous, ordered persistence of terrain edits (M1b, S6).
//
// The frame thread applies an edit to its own authoritative EditSet immediately ("accepted": visible and
// collidable as soon as the affected tiles are rebuilt) and queues the op. One writer thread owns the
// SQLite connection (WorldStore) for its whole life and commits ops strictly in submission order. Each
// op's state is one of: Pending (accepted, waiting to be saved), Committed (durable), Failed (the writer
// could not save it; never silently dropped). A Pending op is never reported as saved.
//
// Both sides apply the same ops in the same order with the same deterministic brush code, so the
// writer's state hash after each commit must equal the hash the frame thread recorded when it accepted
// the op; a difference is reported as a failure.
#include <cstdint>
#include <filesystem>
#include <memory>
#include <string>
#include <vector>

#include "forge/store/WorldStore.hpp"
#include "forge/terrain/TerrainEdits.hpp"

namespace forge {

enum class OpState { Unknown, Pending, Committed, Failed };
const char* op_state_name(OpState s);

struct JournalStats {
    int64_t accepted = 0;       // ops applied to the live state (highest sequence number)
    int64_t committed = 0;      // highest durable sequence number
    int64_t refused = 0;        // submissions refused (queue full or journal failed)
    size_t queued = 0;          // accepted but not yet committed
    size_t max_queued = 0;      // high-water mark
    bool failed = false;
    std::string error;
    double last_commit_ms = 0;  // writer time of the last commit
    uint64_t committed_hash = 0;  // state hash of the durable state (after `committed`)
};

class EditJournal {
public:
    // Opens `path` (or creates it if missing) on the writer thread and waits until the durable state is
    // loaded; edits() then equals the durable state. `base` must stay alive and be safe to read from two
    // threads (SyntheticHeight is). max_queue bounds the accepted-but-unsaved ops.
    static std::unique_ptr<EditJournal> open(const std::filesystem::path& path, const StoreConfig& cfg,
                                             const HeightSource& base, size_t max_queue, std::string& err);
    ~EditJournal();  // close(): flushes pending ops, then closes the store

    // Frame thread. Applies the brush to the live state and queues it. Returns the op's sequence number,
    // or 0 when refused (the queue is full or the journal has failed); a refused op changes nothing.
    // `changed` receives the tiles whose rasters changed.
    int64_t submit(const BrushOp& op, std::vector<Tile>* changed = nullptr);
    // True when submit() would accept an op now (room in the queue, not failed, not closing). Callers use it
    // for backpressure: hold and coalesce input instead of having ops refused.
    bool can_accept() const;
    OpState state(int64_t seq) const;
    const EditSet& edits() const { return live_; }  // frame thread only
    uint64_t live_hash() const { return live_hash_; }
    // Waits until every accepted op is committed, the journal fails, or the timeout passes.
    bool flush(double timeout_s, std::string& err);
    void close();
    JournalStats stats() const;
    // Durable latencies (submit -> commit) in milliseconds, in commit order; cleared by the call.
    std::vector<double> take_durable_latencies();
    // Test hook: the writer reports a failure instead of committing this sequence number.
    void fail_at(int64_t seq);

    struct Impl;

private:
    EditJournal() = default;
    std::unique_ptr<Impl> d_;
    EditSet live_;
    uint64_t live_hash_ = 0;
    int64_t next_seq_ = 1;
    const HeightSource* base_ = nullptr;
};

}  // namespace forge
