#include "AssetManager.hpp"

#include <algorithm>

namespace bm {

// V1.3 ADR-024: every texture a material binds - its own maps, a terrain material's splat and its layers' maps.
static std::vector<const std::string*> material_digests(const Revision& r, const MaterialDef& d) {
    std::vector<const std::string*> out{&d.tex_base, &d.tex_normal, &d.tex_orm, &d.tex_splat};
    for (auto l : d.terrain_layers) {
        const auto& m = r.materials[l];
        out.push_back(&m.tex_base);
        out.push_back(&m.tex_normal);
        out.push_back(&m.tex_orm);
    }
    return out;
}


const char* load_state_name(LoadState s) {
    switch (s) {
        case LoadState::Unloaded: return "unloaded";
        case LoadState::Queued: return "queued";
        case LoadState::Loading: return "loading";
        case LoadState::Ready: return "ready";
        case LoadState::Failed: return "failed";
    }
    return "?";
}

namespace {
constexpr std::uint64_t kRetireFrames = 4;       // frames in flight + margin before dropping old textures
constexpr std::uint64_t kIdleEvictFrames = 900;  // unreferenced resources are dropped after ~15 s at 60 Hz
constexpr std::uint64_t kTextureGraceFrames = 120;  // unreferenced texture entries are retired after ~2 s
int level_for_distance(float d) {
    if (d < 35.f) return 0;
    if (d < 100.f) return 1;
    if (d < 240.f) return 2;
    return 3;
}
}  // namespace

AssetManager::AssetManager(const RevisionStore& store, Renderer* renderer, int threads) : store_(store), renderer_(renderer) {
    threads = std::max(1, std::min(threads, 4));
    for (int i = 0; i < threads; ++i) threads_.emplace_back([this] { worker(); });
}

AssetManager::~AssetManager() {
    {
        std::lock_guard lock(mutex_);
        stop_ = true;
        queue_.clear();  // queued jobs are dropped; in-flight jobs finish their current object and exit
    }
    cv_.notify_all();
    for (auto& t : threads_) t.join();
}

void AssetManager::set_revision(std::shared_ptr<const Revision> rev) {
    rev_ = std::move(rev);
    // Materials are rebuilt for the new revision. Old material objects are kept for kRetireFrames so
    // draw lists of frames in flight stay valid (GPU destruction is additionally deferred by Diligent).
    for (auto& m : materials_)
        if (m.gpu) retiring_.push_back({nullptr, m.gpu, frame_, 0});
    materials_.assign(rev_ ? rev_->materials.size() : 0, MaterialEntry{});
    // B04: texture entries whose object is not referenced by any material of the new revision are
    // retired now; shared digests stay cached (Ready) and are reused, or retired later by the
    // per-frame orphan pass if the new revision never binds them.
    std::unordered_set<std::string> used;
    if (rev_)
        for (const auto& d : rev_->materials)
            for (const auto* t : material_digests(*rev_, d))
                if (!t->empty()) used.insert(*t);
    for (auto it = textures_.begin(); it != textures_.end();) {
        auto at = it->first.rfind('@');
        std::string digest = it->first.substr(0, at);
        if (used.count(digest)) {
            ++it;
            continue;
        }
        auto next = std::next(it);
        retire_texture(it, frame_);
        it = next;
    }
}

void AssetManager::retire_texture(std::unordered_map<std::string, TextureEntry>::iterator it, std::uint64_t frame) {
    auto& t = it->second;
    if (t.request_id) cancel(t.request_id);
    if (t.state == LoadState::Ready) {
        retiring_.push_back({t.gpu, nullptr, frame, t.bytes});
        ++stats_.textures_retired;
        stats_.textures_retired_bytes += t.bytes;
    }
    textures_.erase(it);
}

// ---- request identities and queue capacity (B01, B05) ----

bool AssetManager::has_capacity_locked(Kind kind) const {
    std::uint64_t outstanding = queue_.size() + std::uint64_t(active_jobs_.load()) + done_.size();
    std::uint64_t limit = budgets_.max_queued;
    if (kind != Kind::Collision) limit = limit > budgets_.collision_reserved ? limit - budgets_.collision_reserved : 1;
    return outstanding < limit;
}

void AssetManager::submit_locked(Job job) {
    queue_.push_back(std::move(job));
    std::uint32_t outstanding = std::uint32_t(queue_.size() + std::size_t(active_jobs_.load()) + done_.size());
    peak_outstanding_ = std::max(peak_outstanding_, outstanding);
}

std::uint64_t AssetManager::request(Kind kind, const std::string& digest, std::uint32_t mip, float priority, std::uint64_t not_before) {
    Job job{kind, digest, mip, priority, ++next_request_id_, not_before};
    std::uint64_t id = job.id;
    bool col = kind == Kind::Collision;
    bool submitted = false;
    // Fast path: submit straight away when there is capacity and nothing of this class waits ahead
    // of it (the pending list is sorted by priority and drained in update()).
    if (not_before <= frame_ && (col ? pending_collision_ : pending_visual_) == 0) {
        {
            std::lock_guard lock(mutex_);
            if (has_capacity_locked(kind)) {
                submit_locked(std::move(job));
                submitted = true;
            }
        }
        if (submitted) cv_.notify_one();
    }
    if (!submitted) {
        pending_.push_back(std::move(job));
        pending_live_[id] = kind;
        ++(col ? pending_collision_ : pending_visual_);
        stats_.peak_pending = std::max(stats_.peak_pending, std::uint32_t(pending_live_.size()));
    }
    return id;
}

void AssetManager::cancel(std::uint64_t id) {
    if (!id) return;
    auto pl = pending_live_.find(id);
    if (pl != pending_live_.end()) {
        --(pl->second == Kind::Collision ? pending_collision_ : pending_visual_);
        pending_live_.erase(pl);  // the stale Job is dropped by the next pump
        return;
    }
    std::lock_guard lock(mutex_);
    for (auto it = queue_.begin(); it != queue_.end(); ++it)
        if (it->id == id) {
            queue_.erase(it);  // never started: its slot is released immediately
            return;
        }
    cancelled_.insert(id);  // in flight or completed: the worker skips parsing, integration discards it
}

bool AssetManager::pump_submissions() {
    if (pending_.empty()) return false;
    // Drop lazily cancelled jobs, then order: collision first, then by priority (smaller first).
    pending_.erase(std::remove_if(pending_.begin(), pending_.end(), [&](const Job& j) { return !pending_live_.count(j.id); }),
                   pending_.end());
    std::stable_sort(pending_.begin(), pending_.end(), [](const Job& a, const Job& b) {
        bool ca = a.kind == Kind::Collision, cb = b.kind == Kind::Collision;
        if (ca != cb) return ca;
        return a.priority < b.priority;
    });
    std::size_t submitted = 0;
    bool backpressure = false;
    {
        std::lock_guard lock(mutex_);
        bool visual_full = false, collision_full = false;
        std::vector<Job> keep;
        keep.reserve(pending_.size());
        for (auto& j : pending_) {
            bool col = j.kind == Kind::Collision;
            if (j.not_before > frame_ || (col ? collision_full : visual_full) || !has_capacity_locked(j.kind)) {
                if (j.not_before <= frame_) (col ? collision_full : visual_full) = true;
                keep.push_back(std::move(j));
                continue;
            }
            pending_live_.erase(j.id);
            --(col ? pending_collision_ : pending_visual_);
            submit_locked(std::move(j));
            ++submitted;
        }
        pending_ = std::move(keep);
        backpressure = visual_full || collision_full;
    }
    if (submitted) cv_.notify_all();
    return backpressure;
}

int AssetManager::pick_job_locked() const {
    int best = -1, best_visual = -1;
    for (int i = 0; i < int(queue_.size()); ++i) {
        const Job& j = queue_[i];
        if (j.kind == Kind::Collision) {
            if (best < 0 || j.priority < queue_[best].priority) best = i;
        } else if (best_visual < 0 || j.priority < queue_[best_visual].priority) {
            best_visual = i;
        }
    }
    if (best >= 0) return best;  // collision outranks visuals; it is also exempt from the bytes cap
    if (completed_bytes_ >= budgets_.max_completed_bytes) return -1;
    return best_visual;
}

void AssetManager::execute(Job& job, Result& r) {
    if (test_before_read) test_before_read(job.digest);
    if (job.kind == Kind::Collision && collision_delay_ms > 0)
        std::this_thread::sleep_for(std::chrono::milliseconds(collision_delay_ms.load()));
    Bytes data;
    try {
        data = read_file(store_.object_path(job.digest), kMaxObjectBytes);
    } catch (const std::exception& e) {
        r.error = e.what();
        // Missing/unreadable file may be a store still being written or a transient IO error;
        // an oversized object is a contract violation.
        r.transient = std::string(r.error).rfind("file exceeds size limit", 0) != 0;
        return;
    }
    {
        std::lock_guard lock(mutex_);
        if (cancelled_.count(job.id) || stop_) {
            r.cancelled = true;
            return;
        }
    }
    // Everything below is semantic validation: a failure is permanent for this object.
    try {
        require(to_hex(sha256(data)) == job.digest, "object digest mismatch");
        ByteSpan payload = unwrap_owpk(data);
        if (job.kind == Kind::Mesh) {
            r.mesh = std::make_unique<MeshData>(parse_mesh(payload));
            r.bytes = r.mesh->vertices.size() * sizeof(MeshVertex) + r.mesh->indices.size() * 4;
        } else if (job.kind == Kind::Collision) {
            CollisionData c = parse_col1(payload);
            r.surface = c.surface;
            r.shape = PhysicsWorld::build_shape(c);
            r.bytes = payload.size();
        } else {
            r.image = std::make_unique<DdsImage>(parse_dds(payload, job.first_mip));
            r.bytes = r.image->data.size();
        }
        r.ok = true;
    } catch (const std::exception& e) {
        r.error = e.what();
        r.ok = false;
        r.bytes = 0;
        r.mesh.reset();
        r.image.reset();
    }
}

void AssetManager::worker() {
    for (;;) {
        Job job;
        {
            std::unique_lock lock(mutex_);
            int idx = -1;
            cv_.wait(lock, [&] { return stop_ || (idx = pick_job_locked()) >= 0; });
            if (stop_) return;
            job = std::move(queue_[idx]);
            queue_.erase(queue_.begin() + idx);
            ++active_jobs_;
        }
        Result r;
        r.job = job;
        execute(job, r);
        {
            std::lock_guard lock(mutex_);
            completed_bytes_ += r.bytes;
            peak_completed_bytes_ = std::max(peak_completed_bytes_, completed_bytes_);
            done_.push_back(std::move(r));
            --active_jobs_;
        }
    }
}

MeshEntry& AssetManager::acquire_mesh(const std::string& digest, float priority) {
    auto& e = meshes_[digest];
    ++e.refs;
    e.priority = std::min(e.priority, priority);
    e.last_used_frame = frame_;
    if (e.state == LoadState::Unloaded) {
        e.state = LoadState::Queued;
        e.attempts = 0;
        e.error.clear();
        e.request_id = request(Kind::Mesh, digest, 0, priority);
    }
    return e;
}

void AssetManager::release_mesh(const std::string& digest) {
    auto it = meshes_.find(digest);
    if (it == meshes_.end() || it->second.refs == 0) return;
    auto& e = it->second;
    if (--e.refs == 0 && (e.state == LoadState::Queued || e.state == LoadState::Loading)) {
        cancel(e.request_id);  // the job becomes obsolete; a later acquire issues a new request
        e.request_id = 0;
        e.state = LoadState::Unloaded;
        ++stats_.cancelled;
    }
}

MeshEntry* AssetManager::mesh(const std::string& digest) {
    auto it = meshes_.find(digest);
    return it == meshes_.end() ? nullptr : &it->second;
}

CollisionEntry& AssetManager::acquire_collision(const std::string& digest, float priority) {
    auto& e = collisions_[digest];
    ++e.refs;
    e.priority = std::min(e.priority, priority);
    e.last_used_frame = frame_;
    if (e.state == LoadState::Unloaded) {
        e.state = LoadState::Queued;
        e.attempts = 0;
        e.error.clear();
        e.request_id = request(Kind::Collision, digest, 0, priority * 0.5f);  // collision outranks visuals
    }
    return e;
}

void AssetManager::release_collision(const std::string& digest) {
    auto it = collisions_.find(digest);
    if (it == collisions_.end() || it->second.refs == 0) return;
    auto& e = it->second;
    if (--e.refs == 0 && (e.state == LoadState::Queued || e.state == LoadState::Loading)) {
        cancel(e.request_id);
        e.request_id = 0;
        e.state = LoadState::Unloaded;
        ++stats_.cancelled;
    }
}

void AssetManager::preload_collision(const std::string& digest, ShapeRef shape, Surface surface, std::uint64_t bytes) {
    auto& e = collisions_[digest];
    if (e.request_id) cancel(e.request_id);
    e.request_id = 0;
    e.shape = std::move(shape);
    e.surface = surface;
    e.bytes = bytes;
    e.state = LoadState::Ready;
    e.error.clear();
    e.attempts = 0;
    e.last_used_frame = frame_;
}

CollisionEntry* AssetManager::collision(const std::string& digest) {
    auto it = collisions_.find(digest);
    return it == collisions_.end() ? nullptr : &it->second;
}

const GpuMaterial* AssetManager::material(std::uint32_t index) {
    if (!renderer_ || index >= materials_.size()) return nullptr;
    auto& m = materials_[index];
    if (!m.gpu) {
        const auto& def = rev_->materials[index];
        if (def.terrain()) {
            std::vector<const MaterialDef*> layers;
            for (auto l : def.terrain_layers) layers.push_back(&rev_->materials[l]);
            m.gpu = renderer_->create_terrain_material(def, layers);
        } else {
            m.gpu = renderer_->create_material(def, nullptr, nullptr, nullptr);
        }
    }
    return m.gpu.get();
}

void AssetManager::touch_material(std::uint32_t index, float distance) {
    if (index < materials_.size()) materials_[index].nearest = std::min(materials_[index].nearest, distance);
}
void AssetManager::acquire_material(std::uint32_t index) {
    if (index < materials_.size()) ++materials_[index].refs;
}
void AssetManager::release_material(std::uint32_t index) {
    if (index < materials_.size() && materials_[index].refs) --materials_[index].refs;
}

const TextureEntry* AssetManager::texture(const std::string& digest, std::uint32_t first_mip) const {
    auto it = textures_.find(texture_key(digest, first_mip));
    return it == textures_.end() ? nullptr : &it->second;
}

QueueSnapshot AssetManager::queue_snapshot() {
    QueueSnapshot q;
    q.pending = std::uint32_t(pending_live_.size());
    std::lock_guard lock(mutex_);
    q.queued = std::uint32_t(queue_.size());
    q.in_flight = std::uint32_t(active_jobs_.load());
    q.completed = std::uint32_t(done_.size());
    q.completed_bytes = completed_bytes_;
    q.peak_completed_bytes = peak_completed_bytes_;
    q.peak_outstanding = peak_outstanding_;
    return q;
}

void AssetManager::update_textures(std::uint64_t frame) {
    if ((!renderer_ && !headless_textures) || !rev_) return;
    stats_.texture_pressure = stats_.texture_bytes + stats_.texture_retiring_bytes > budgets_.textures;
    stats_.fallback_materials = 0;
    auto want_texture = [&](const std::string& digest, int level) {
        if (digest.empty()) return true;
        auto key = texture_key(digest, std::uint32_t(level));
        auto& t = textures_[key];
        t.last_used_frame = frame;
        if (t.state == LoadState::Unloaded) {
            t.state = LoadState::Queued;
            t.first_mip = std::uint32_t(level);
            t.request_id = this->request(Kind::Texture, digest, std::uint32_t(level), level >= 3 ? 0.f : float(3 - level) * 40.f);
        }
        return t.state == LoadState::Ready || t.state == LoadState::Failed;
    };
    auto drop_level = [&](const MaterialDef& def, int level) {
        if (level < 0) return;
        for (const auto* d : material_digests(*rev_, def)) {
            if (d->empty()) continue;
            auto key = texture_key(*d, std::uint32_t(level));
            auto it = textures_.find(key);
            if (it == textures_.end()) continue;
            // Keep it if another material still binds the same texture at the same level.
            bool shared = false;
            for (size_t k = 0; k < materials_.size() && !shared; ++k) {
                const auto& other = rev_->materials[k];
                if ((materials_[k].resident_level == level || materials_[k].pending_level == level) && &other != &def)
                    for (const auto* o : material_digests(*rev_, other))
                        if (*o == *d) shared = true;
            }
            if (shared) continue;
            retire_texture(it, frame);
        }
    };
    for (size_t i = 0; i < materials_.size(); ++i) {
        auto& m = materials_[i];
        const auto& def = rev_->materials[i];
        const auto digests = material_digests(*rev_, def);
        bool textured = false;
        for (const auto* d : digests) textured |= !d->empty();
        if (!textured || (!m.gpu && !headless_textures)) {
            m.nearest = 1e9f;
            continue;
        }
        int want = m.refs ? level_for_distance(m.nearest) : -1;
        if (want >= 0 && stats_.texture_pressure && m.nearest > 35.f) want = std::min(want + 1, 4);
        m.desired_level = want;
        m.nearest = 1e9f;
        if (want < 0) {
            if (m.resident_level >= 0) {
                if (renderer_ && m.gpu) {
                    if (def.terrain()) renderer_->update_terrain_textures(*m.gpu, nullptr, {});
                    else renderer_->update_material_textures(*m.gpu, nullptr, nullptr, nullptr);
                }
                drop_level(def, m.resident_level);
                m.resident_level = -1;
            }
            if (m.pending_level >= 0) { drop_level(def, m.pending_level); m.pending_level = -1; }
            continue;
        }
        if (m.resident_level < 0 && m.refs) ++stats_.fallback_materials;
        if (want == m.resident_level) {
            if (m.pending_level >= 0 && m.pending_level != want) { drop_level(def, m.pending_level); m.pending_level = -1; }
            continue;
        }
        // Progressive residency: with nothing resident yet, fetch a small mip first (fast, tiny) so
        // surfaces do not stay on constant fallbacks, then refine to the wanted level.
        if (m.resident_level < 0 && want < 3) want = 3;
        if (m.pending_level != want) {
            if (m.pending_level >= 0) drop_level(def, m.pending_level);
            m.pending_level = want;
        }
        bool ready = true;
        for (const auto* d : digests) ready &= want_texture(*d, want);
        if (ready) {
            auto get = [&](const std::string& d) -> std::shared_ptr<GpuTexture> {
                if (d.empty()) return nullptr;
                return textures_[texture_key(d, std::uint32_t(want))].gpu;
            };
            if (renderer_ && m.gpu) {
                if (def.terrain()) {
                    std::array<std::shared_ptr<GpuTexture>, 12> layer_tex;
                    for (std::size_t k = 0; k < def.terrain_layers.size() && k < 4; ++k) {
                        const auto& l = rev_->materials[def.terrain_layers[k]];
                        layer_tex[3 * k] = get(l.tex_base);
                        layer_tex[3 * k + 1] = get(l.tex_normal);
                        layer_tex[3 * k + 2] = get(l.tex_orm);
                    }
                    renderer_->update_terrain_textures(*m.gpu, get(def.tex_splat), layer_tex);
                } else {
                    renderer_->update_material_textures(*m.gpu, get(def.tex_base), get(def.tex_normal), get(def.tex_orm));
                }
            }
            int old = m.resident_level;
            m.resident_level = want;
            m.pending_level = -1;
            drop_level(def, old);
        }
    }
    // B04 orphan pass: an entry no material binds or waits for is retired after a grace period
    // (immediately under texture pressure). Covers entries left behind by revision changes and
    // by materials that stopped being referenced.
    std::unordered_set<std::string> referenced;
    for (size_t i = 0; i < materials_.size(); ++i) {
        const auto& m = materials_[i];
        const auto& def = rev_->materials[i];
        for (int level : {m.resident_level, m.pending_level}) {
            if (level < 0) continue;
            for (const auto* d : material_digests(*rev_, def))
                if (!d->empty()) referenced.insert(texture_key(*d, std::uint32_t(level)));
        }
    }
    for (auto it = textures_.begin(); it != textures_.end();) {
        if (referenced.count(it->first)) {
            it->second.last_used_frame = frame;
            ++it;
            continue;
        }
        if (stats_.texture_pressure || frame > it->second.last_used_frame + kTextureGraceFrames) {
            auto next = std::next(it);
            retire_texture(it, frame);
            it = next;
        } else {
            ++it;
        }
    }
    stats_.textures_referenced = std::uint32_t(referenced.size());
}

void AssetManager::integrate(Result& r, std::uint64_t& uploaded) {
    const Job& j = r.job;
    auto obsolete = [&] {
        ++stats_.obsolete_results;
    };
    if (j.kind == Kind::Mesh) {
        auto it = meshes_.find(j.digest);
        if (it == meshes_.end() || it->second.request_id != j.id || r.cancelled) return obsolete();
        auto& e = it->second;
        e.request_id = 0;
        ++e.attempts;
        if (!r.ok) {
            e.transient_error = r.transient;
            if (r.transient && e.attempts <= budgets_.max_load_retries) {
                e.state = LoadState::Queued;
                e.request_id = request(Kind::Mesh, j.digest, 0, j.priority, frame_ + std::uint64_t(budgets_.retry_backoff_frames) * e.attempts);
                ++stats_.retries;
                return;
            }
            e.state = LoadState::Failed;
            e.error = r.error;
            BM_WARN("mesh %s failed: %s", j.digest.substr(0, 12).c_str(), r.error.c_str());
            return;
        }
        try {
            e.bytes = r.mesh->vertices.size() * sizeof(MeshVertex) + r.mesh->indices.size() * 4;
            if (renderer_) e.gpu = renderer_->create_mesh(*r.mesh, j.digest.substr(0, 12));  // CPU copy freed here
            e.state = LoadState::Ready;
            uploaded += e.bytes;
        } catch (const std::exception& ex) {
            e.state = LoadState::Failed;
            e.error = ex.what();
        }
    } else if (j.kind == Kind::Collision) {
        auto it = collisions_.find(j.digest);
        if (it == collisions_.end() || it->second.request_id != j.id || r.cancelled) return obsolete();
        auto& e = it->second;
        e.request_id = 0;
        ++e.attempts;
        if (!r.ok) {
            e.transient_error = r.transient;
            e.error = r.error;
            if (r.transient && e.attempts <= budgets_.max_load_retries) {
                e.state = LoadState::Queued;  // still pending: World keeps the placement waiting
                e.request_id = request(Kind::Collision, j.digest, 0, j.priority,
                                       frame_ + std::uint64_t(budgets_.retry_backoff_frames) * e.attempts);
                ++stats_.retries;
                return;
            }
            e.state = LoadState::Failed;
            BM_WARN("collision %s failed after %u attempt(s): %s", j.digest.substr(0, 12).c_str(), e.attempts, r.error.c_str());
            return;
        }
        e.shape = r.shape;
        e.surface = r.surface;
        e.bytes = r.bytes;
        e.error.clear();
        e.state = LoadState::Ready;
    } else {
        auto it = textures_.find(texture_key(j.digest, j.first_mip));
        if (it == textures_.end() || it->second.request_id != j.id || r.cancelled) return obsolete();
        auto& t = it->second;
        t.request_id = 0;
        if (!r.ok) {
            t.state = LoadState::Failed;  // material keeps fallback constants
            t.error = r.error;
            BM_WARN("texture %s failed: %s", j.digest.substr(0, 12).c_str(), r.error.c_str());
            return;
        }
        try {
            if (renderer_) t.gpu = renderer_->create_texture(*r.image, j.digest.substr(0, 12), j.first_mip);
            t.bytes = r.bytes;
            t.state = LoadState::Ready;
            uploaded += r.bytes;
        } catch (const std::exception& ex) {
            t.state = LoadState::Failed;
            t.error = ex.what();
        }
    }
}

void AssetManager::update(std::uint64_t frame, bool allow_speculative) {
    frame_ = frame;
    (void)allow_speculative;
    std::uint64_t uploaded = 0;
    // Integrate finished work. Collision results, failures and cancelled results are always taken
    // (no GPU upload); visual results are bounded by the per-frame upload budget.
    {
        std::vector<Result> batch;
        {
            std::lock_guard lock(mutex_);
            std::uint64_t planned = uploaded;
            for (auto it = done_.begin(); it != done_.end();) {
                bool free = it->job.kind == Kind::Collision || !it->ok || it->cancelled || cancelled_.count(it->job.id);
                if (!free && planned >= budgets_.upload_per_frame) {
                    ++it;
                    continue;
                }
                if (!free) planned += it->bytes;
                completed_bytes_ -= std::min(completed_bytes_, it->bytes);
                cancelled_.erase(it->job.id);
                batch.push_back(std::move(*it));
                it = done_.erase(it);
            }
        }
        for (auto& r : batch) integrate(r, uploaded);
    }
    cv_.notify_all();  // completed bytes dropped: workers may take visual jobs again
    stats_.uploaded_last_frame = uploaded;
    update_textures(frame);
    // Retire replaced textures/materials only after frames in flight have completed. Texture bytes
    // stay counted until then, so replacement overlap is part of the budget.
    stats_.texture_retiring_bytes = 0;
    retiring_.erase(std::remove_if(retiring_.begin(), retiring_.end(), [&](const Retiring& r) { return frame >= r.frame + kRetireFrames; }),
                    retiring_.end());
    for (const auto& r : retiring_) stats_.texture_retiring_bytes += r.bytes;

    // Accounting and eviction of unreferenced resources (LRU), over budget or idle for long.
    auto evict = [&](auto& map, std::uint64_t budget, std::uint64_t& total, bool& pressure) {
        total = 0;
        for (auto& [k, e] : map) if (e.state == LoadState::Ready) total += e.bytes;
        pressure = total > budget;
        std::vector<std::pair<std::uint64_t, std::string>> idle;
        for (auto& [k, e] : map)
            if (e.refs == 0 && (e.state == LoadState::Ready || e.state == LoadState::Failed || e.state == LoadState::Unloaded))
                idle.push_back({e.last_used_frame, k});
        std::sort(idle.begin(), idle.end());
        for (auto& [last, k] : idle) {
            auto& e = map[k];
            bool old = frame > last + kIdleEvictFrames;
            // Semantic failures stay negative-cached until idle (re-reading an immutable bad object
            // on every cell re-entry is wasted IO); transient failures are dropped so re-entry retries.
            bool negative_cached = e.state == LoadState::Failed && !e.transient_error;
            if (negative_cached && !old) continue;
            if (!(total > budget || old || e.state != LoadState::Ready)) continue;
            if (e.state == LoadState::Ready) {
                total -= e.bytes;
                ++stats_.evicted;
            }
            map.erase(k);
        }
    };
    bool dummy = false;
    evict(meshes_, budgets_.geometry, stats_.geometry_bytes, stats_.geometry_pressure);
    evict(collisions_, budgets_.collision, stats_.collision_bytes, dummy);

    stats_.texture_bytes = 0;
    stats_.meshes_ready = stats_.meshes_pending = stats_.meshes_failed = 0;
    stats_.collisions_ready = stats_.collisions_pending = stats_.collisions_failed = 0;
    stats_.textures_ready = stats_.textures_pending = stats_.textures_failed = 0;
    for (auto& [k, e] : meshes_) {
        e.priority = 1e9f;
        if (e.state == LoadState::Ready) ++stats_.meshes_ready;
        else if (e.state == LoadState::Failed) ++stats_.meshes_failed;
        else if (e.state != LoadState::Unloaded) ++stats_.meshes_pending;
    }
    for (auto& [k, e] : collisions_) {
        e.priority = 1e9f;
        if (e.state == LoadState::Ready) ++stats_.collisions_ready;
        else if (e.state == LoadState::Failed) ++stats_.collisions_failed;
        else if (e.state != LoadState::Unloaded) ++stats_.collisions_pending;
    }
    for (auto& [k, t] : textures_) {
        if (t.state == LoadState::Ready) { ++stats_.textures_ready; stats_.texture_bytes += t.bytes; }
        else if (t.state == LoadState::Failed) ++stats_.textures_failed;
        else ++stats_.textures_pending;
    }
    stats_.textures_cached = std::uint32_t(textures_.size());

    // Submit waiting requests into freed capacity (priority order), then publish queue counters.
    bool backpressure = pump_submissions();
    {
        std::lock_guard lock(mutex_);
        stats_.pending_requests = std::uint32_t(pending_live_.size());
        stats_.queued = std::uint32_t(queue_.size());
        stats_.in_flight = std::uint32_t(active_jobs_.load());
        stats_.completed = std::uint32_t(done_.size());
        stats_.completed_bytes = completed_bytes_;
        stats_.peak_completed_bytes = peak_completed_bytes_;
        stats_.peak_queued = peak_outstanding_;
        stats_.queue_depth = stats_.pending_requests + stats_.queued + stats_.in_flight + stats_.completed;
    }
    if (backpressure) ++stats_.backpressure_frames;  // eligible requests left waiting for capacity
}

std::vector<std::pair<std::string, const MeshEntry*>> AssetManager::debug_meshes() const {
    std::vector<std::pair<std::string, const MeshEntry*>> out;
    for (const auto& [k, e] : meshes_) out.push_back({k, &e});
    std::sort(out.begin(), out.end(), [](auto& a, auto& b) { return a.first < b.first; });
    return out;
}

void AssetManager::wait_idle(double timeout_s) {
    Stopwatch sw;
    while (sw.seconds() < timeout_s) {
        {
            std::lock_guard lock(mutex_);
            // Idle when no worker is busy and no queued job can be taken (visual jobs may be held
            // back by the completed-bytes cap until update() integrates results).
            if (active_jobs_ == 0 && pick_job_locked() < 0) return;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
}

}  // namespace bm
