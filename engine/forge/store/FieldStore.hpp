#pragma once
// Trial storage for the field systems: one SQLite file of changes in order, written by one background
// thread. Only the tests link it. Live saves keep Camp v1 until the wider save scope is approved (D-32);
// the migration proposal is in research/worldforge/CLAUDE_GAMEPLAY_RESULTS.md.
//
// It follows the live camp store: a bounded queue, one transaction per batch, a hash chain over every
// record, and a file that does not verify is refused and left as it is. The chain here finds damage and
// truncation. It is not a signature; the live file should keep its SHA-256.
#include <atomic>
#include <condition_variable>
#include <deque>
#include <filesystem>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "forge/gameplay/FieldState.hpp"

struct sqlite3;

namespace forge::play {

class FieldStore {
public:
    static constexpr int kVersion = 1, kMostPending = 128;

    // Creates the file, or verifies it and calls `replay` for every change in order. Null and a reason when
    // anything is wrong. `identity` names the world, the landing and the rules the history was made with.
    static std::unique_ptr<FieldStore> open(const std::filesystem::path& file, const std::string& identity, const LocalFrame& landing,
                                            const std::function<bool(const Change&, std::string&)>& replay, std::string& err);
    ~FieldStore();  // writes what is queued
    FieldStore(const FieldStore&) = delete;
    FieldStore& operator=(const FieldStore&) = delete;

    bool enqueue(const Change& c);               // false: the writer stopped, or too much is waiting
    int pending() const { return pending_; }     // accepted but not yet on disk
    bool failed() const { return failed_; }
    int64_t written() const { return written_; }
    bool flush(int milliseconds = 10'000);       // waits. True when everything is on disk.
    void set_fault(std::function<bool(int64_t seq)> f);  // tests: true makes the write of that record fail

private:
    FieldStore() = default;
    void writer();

    sqlite3* db_ = nullptr;
    LocalFrame landing_;
    uint64_t chain_ = 0;
    int64_t seq_ = 0;
    std::deque<std::vector<uint8_t>> queue_;
    std::mutex mutex_;
    std::condition_variable wake_, idle_;
    std::atomic<int> pending_{0};
    std::atomic<int64_t> written_{0};
    std::atomic<bool> failed_{false};
    std::function<bool(int64_t)> fault_;
    bool stop_ = false;
    std::thread thread_;
};

}  // namespace forge::play
