#include "forge/runtime/EditJournal.hpp"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <future>
#include <mutex>
#include <thread>

namespace forge {

namespace {
using Clock = std::chrono::steady_clock;
double ms_since(Clock::time_point t) { return std::chrono::duration<double, std::milli>(Clock::now() - t).count(); }
}  // namespace

const char* op_state_name(OpState s) {
    switch (s) {
        case OpState::Pending: return "pending";
        case OpState::Committed: return "committed";
        case OpState::Failed: return "failed";
        default: return "unknown";
    }
}

struct EditJournal::Impl {
    struct Item {
        int64_t seq;
        BrushOp op;
        uint64_t expected_hash;
        Clock::time_point submitted;
    };
    mutable std::mutex m;
    std::condition_variable cv_work, cv_done;
    std::deque<Item> queue;
    bool stopping = false, failed = false;
    std::string error;
    int64_t committed = 0, fail_at = 0;
    uint64_t committed_hash = 0;
    size_t max_queue = 0, max_queued = 0;
    int64_t refused = 0;
    double last_commit_ms = 0;
    std::vector<double> durable_ms;
    std::thread writer;

    void run(std::filesystem::path path, StoreConfig cfg, const HeightSource* base,
             std::promise<std::pair<std::unique_ptr<EditSet>, std::string>> ready, int64_t* initial_count) {
        // The store is created, used and destroyed on this thread only.
        std::string err;
        std::unique_ptr<WorldStore> store = std::filesystem::exists(path) ? WorldStore::open(path, cfg, err)
                                                                           : WorldStore::create(path, cfg, err);
        if (!store) {
            ready.set_value({nullptr, err});
            return;
        }
        *initial_count = store->op_count();
        {
            std::lock_guard<std::mutex> lk(m);
            committed = store->op_count();
            committed_hash = store->state_hash();
        }
        ready.set_value({std::make_unique<EditSet>(store->edits()), std::string()});
        for (;;) {
            Item item;
            {
                std::unique_lock<std::mutex> lk(m);
                cv_work.wait(lk, [&] { return stopping || (!queue.empty() && !failed); });
                if (failed || queue.empty()) break;  // stopping with nothing (more) that can be saved
                item = queue.front();               // stays queued (Pending) until committed
            }
            const Clock::time_point t0 = Clock::now();
            std::string e;
            bool ok;
            if (item.seq == fail_at) {
                ok = false;
                e = "injected write failure (test)";
            } else {
                ok = store->commit_brush(item.op, *base, e);
                if (ok && store->state_hash() != item.expected_hash) {
                    ok = false;
                    e = "durable state diverged from the live state at op " + std::to_string(item.seq);
                }
            }
            std::lock_guard<std::mutex> lk(m);
            if (!ok) {
                failed = true;
                error = "edit " + std::to_string(item.seq) + " was not saved: " + e;
            } else {
                queue.pop_front();
                committed = item.seq;
                committed_hash = store->state_hash();
                last_commit_ms = ms_since(t0);
                durable_ms.push_back(ms_since(item.submitted));
            }
            cv_done.notify_all();
            if (!ok) break;
        }
        std::string e;
        if (!failed) store->checkpoint(e);  // fold the WAL into the main file on a clean close
        store.reset();
        std::lock_guard<std::mutex> lk(m);
        stopping = true;
        cv_done.notify_all();
    }
};

std::unique_ptr<EditJournal> EditJournal::open(const std::filesystem::path& path, const StoreConfig& cfg,
                                               const HeightSource& base, size_t max_queue, std::string& err) {
    std::unique_ptr<EditJournal> j(new EditJournal());
    j->d_ = std::make_unique<Impl>();
    j->d_->max_queue = max_queue;
    j->base_ = &base;
    std::promise<std::pair<std::unique_ptr<EditSet>, std::string>> ready;
    auto fut = ready.get_future();
    int64_t initial = 0;
    j->d_->writer = std::thread(&Impl::run, j->d_.get(), path, cfg, &base, std::move(ready), &initial);
    auto [edits, e] = fut.get();
    if (!edits) {
        err = e;
        j->d_->writer.join();
        return nullptr;
    }
    j->live_ = std::move(*edits);
    j->live_hash_ = j->live_.state_hash();
    j->next_seq_ = initial + 1;
    return j;
}

EditJournal::~EditJournal() { close(); }

int64_t EditJournal::submit(const BrushOp& op, std::vector<Tile>* changed) {
    {
        std::lock_guard<std::mutex> lk(d_->m);
        if (d_->failed || d_->stopping || d_->queue.size() >= d_->max_queue) {
            ++d_->refused;
            return 0;
        }
    }
    const auto changes = compute_brush(op, *base_, live_);
    uint64_t h = live_hash_;
    for (auto& [k, r] : changes) {
        if (const Raster* old = live_.find(k)) h -= EditSet::row_hash(k, *old);
        h += EditSet::row_hash(k, r);
    }
    if (changed) {
        changed->clear();
        for (auto& [k, r] : changes) {
            Tile t;
            if (tile_from_key(k, t)) changed->push_back(t);
        }
    }
    apply_changes(live_, changes);
    live_hash_ = h;
    const int64_t seq = next_seq_++;
    std::lock_guard<std::mutex> lk(d_->m);
    d_->queue.push_back({seq, op, h, Clock::now()});
    d_->max_queued = std::max(d_->max_queued, d_->queue.size());
    d_->cv_work.notify_one();
    return seq;
}

bool EditJournal::can_accept() const {
    std::lock_guard<std::mutex> lk(d_->m);
    return !d_->failed && !d_->stopping && d_->queue.size() < d_->max_queue;
}

OpState EditJournal::state(int64_t seq) const {
    if (seq <= 0 || seq >= next_seq_) return OpState::Unknown;
    std::lock_guard<std::mutex> lk(d_->m);
    if (seq <= d_->committed) return OpState::Committed;
    return d_->failed ? OpState::Failed : OpState::Pending;
}

bool EditJournal::flush(double timeout_s, std::string& err) {
    std::unique_lock<std::mutex> lk(d_->m);
    const bool done = d_->cv_done.wait_for(lk, std::chrono::duration<double>(timeout_s),
                                           [&] { return d_->failed || d_->queue.empty(); });
    if (d_->failed) {
        err = d_->error;
        return false;
    }
    if (!done) {
        err = std::to_string(d_->queue.size()) + " edits still waiting to be saved after " + std::to_string(timeout_s) + " s";
        return false;
    }
    return true;
}

void EditJournal::close() {
    if (!d_ || !d_->writer.joinable()) return;
    {
        std::lock_guard<std::mutex> lk(d_->m);
        d_->stopping = true;  // the writer drains the queue first, then closes the store
        d_->cv_work.notify_all();
    }
    d_->writer.join();
}

JournalStats EditJournal::stats() const {
    std::lock_guard<std::mutex> lk(d_->m);
    JournalStats s;
    s.accepted = next_seq_ - 1;
    s.committed = d_->committed;
    s.refused = d_->refused;
    s.queued = d_->queue.size();
    s.max_queued = d_->max_queued;
    s.failed = d_->failed;
    s.error = d_->error;
    s.last_commit_ms = d_->last_commit_ms;
    s.committed_hash = d_->committed_hash;
    return s;
}

std::vector<double> EditJournal::take_durable_latencies() {
    std::lock_guard<std::mutex> lk(d_->m);
    return std::exchange(d_->durable_ms, {});
}

void EditJournal::fail_at(int64_t seq) {
    std::lock_guard<std::mutex> lk(d_->m);
    d_->fail_at = seq;
}

}  // namespace forge
