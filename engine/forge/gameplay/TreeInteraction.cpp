#include "forge/gameplay/TreeInteraction.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

#include "forge/geo/Hash.hpp"

namespace forge::play {

namespace {

constexpr uint64_t kStateSeed = 0x5452'4545'5354'3031ull;  // "TREEST01"
constexpr uint64_t kIdDomain = 0x5452'4545'4944'5331ull;   // "TREEIDS1"
constexpr uint8_t kRecordFormat = 1, kActorFormat = 1;
constexpr uint32_t kMaxPieces = 4096, kMaxItems = 1 << 16;

uint64_t id_context(uint64_t site, uint64_t kind, uint64_t index) {
    return hash_combine(hash_combine(hash_combine(kIdDomain, site), kind), index);
}

// ---- byte encoding ----
struct Writer {
    std::vector<uint8_t> b;
    void u8(uint8_t v) { b.push_back(v); }
    void u32(uint32_t v) {
        for (int k = 0; k < 4; ++k) b.push_back((uint8_t)(v >> (8 * k)));
    }
    void u64(uint64_t v) {
        for (int k = 0; k < 8; ++k) b.push_back((uint8_t)(v >> (8 * k)));
    }
    void i32(int32_t v) { u32((uint32_t)v); }
    void i64(int64_t v) { u64((uint64_t)v); }
    void f64(double v) {
        uint64_t u;
        std::memcpy(&u, &v, 8);
        u64(u);
    }
    void v3(const DVec3& v) { f64(v.x), f64(v.y), f64(v.z); }
    void id(const Uuid& u) { b.insert(b.end(), u.b.begin(), u.b.end()); }
    void piece(const Piece& p) {
        id(p.id), i32(p.index), i32(p.length_mm), i32(p.large_mm), i32(p.small_mm), i64(p.volume_cm3);
    }
};

struct Reader {
    const uint8_t* p;
    size_t n, i = 0;
    bool ok = true;
    bool take(size_t k) {
        if (!ok || n - i < k) return ok = false;
        return true;
    }
    uint8_t u8() { return take(1) ? p[i++] : 0; }
    uint32_t u32() {
        if (!take(4)) return 0;
        uint32_t v = 0;
        for (int k = 0; k < 4; ++k) v |= (uint32_t)p[i++] << (8 * k);
        return v;
    }
    uint64_t u64() {
        if (!take(8)) return 0;
        uint64_t v = 0;
        for (int k = 0; k < 8; ++k) v |= (uint64_t)p[i++] << (8 * k);
        return v;
    }
    int32_t i32() { return (int32_t)u32(); }
    int64_t i64() { return (int64_t)u64(); }
    double f64() {
        const uint64_t u = u64();
        double v;
        std::memcpy(&v, &u, 8);
        return std::isfinite(v) ? v : (ok = false, 0.0);
    }
    DVec3 v3() {
        DVec3 v;
        v.x = f64(), v.y = f64(), v.z = f64();
        return v;
    }
    Uuid id() {
        Uuid u;
        if (take(16)) std::memcpy(u.b.data(), p + i, 16), i += 16;
        return u;
    }
    Piece piece() {
        Piece q;
        q.id = id(), q.index = i32(), q.length_mm = i32(), q.large_mm = i32(), q.small_mm = i32(), q.volume_cm3 = i64();
        return q;
    }
    bool done() const { return ok && i == n; }
};

void put_fall(Writer& w, const FallRecord& f) { w.u32(f.actor), w.u64(f.swing), w.i64(f.start_tick), w.v3(f.pivot), w.v3(f.direction); }
FallRecord get_fall(Reader& r) {
    FallRecord f;
    f.actor = r.u32(), f.swing = r.u64(), f.start_tick = r.i64(), f.pivot = r.v3(), f.direction = r.v3();
    return f;
}
void put_rest(Writer& w, const RestPose& p) { w.i64(p.tick), w.v3(p.base), w.v3(p.axis); }
RestPose get_rest(Reader& r) {
    RestPose p;
    p.tick = r.i64(), p.base = r.v3(), p.axis = r.v3();
    return p;
}

bool valid_species(uint8_t s) { return s >= 1 && s <= 3; }

double point_segment_distance(const DVec3& p, const DVec3& a, const DVec3& b) {
    const DVec3 ab = b - a;
    const double l2 = dot(ab, ab);
    const double t = l2 > 0 ? std::clamp(dot(p - a, ab) / l2, 0.0, 1.0) : 0.0;
    return length(p - (a + ab * t));
}

int64_t piece_sum(const std::vector<Piece>& v) {
    int64_t s = 0;
    for (const Piece& p : v) s += p.volume_cm3;
    return s;
}

}  // namespace

const char* reject_name(Reject r) {
    static const char* n[] = {"none", "no_target", "out_of_reach", "behind", "blocked", "not_standing", "duplicate",
                              "too_early", "stale", "cancelled", "unknown_swing", "already_resolved", "not_falling",
                              "already_settled", "not_downed", "nothing_left", "inventory_full", "too_far", "bad_pose",
                              "commit_failed", "unknown_site", "bad_tick"};
    const size_t k = (size_t)r;
    return k < sizeof n / sizeof n[0] ? n[k] : "?";
}

const char* state_name(TreeState s) {
    switch (s) {
        case TreeState::Standing: return "standing";
        case TreeState::Falling: return "falling";
        case TreeState::Downed: return "downed";
        case TreeState::Cleared: return "cleared";
    }
    return "?";
}

const char* op_name(OpKind k) {
    switch (k) {
        case OpKind::Contact: return "tree.contact";
        case OpKind::Fell: return "tree.fell";
        case OpKind::Settle: return "tree.settle";
        case OpKind::Gather: return "tree.gather";
    }
    return "?";
}

Reject check_strike(const Rules& rules, const eco::TreeSite& site, const Pose& pose, const BlockerFn& blocker, Strike& out) {
    DVec3 east, north, up;
    eco::ellipsoid_enu(pose.feet, east, north, up);
    const DVec3 origin = pose.feet + up * rules.strike_height_m;
    const DVec3 R = site.anchor.ecef, U = site.anchor.up();
    const double radius = site.dims.base_diameter_mm / 2000.0, bole = site.dims.bole_mm / 1000.0;
    const DVec3 w = origin - R;
    const double h = dot(w, U), hc = std::clamp(h, 0.0, bole);
    const DVec3 radial = w - U * h;
    const double dr = length(radial);
    const double gap_r = std::max(0.0, dr - radius), gap_h = h - hc;
    out.site = site.key();
    out.distance = std::sqrt(gap_r * gap_r + gap_h * gap_h);
    out.contact = R + U * hc + (dr > 1e-9 ? radial * (radius / dr) : DVec3{});
    if (out.distance > rules.reach_m) return Reject::OutOfReach;
    // In front: the horizontal direction to the trunk axis against the horizontal facing.
    DVec3 f = pose.facing - up * dot(pose.facing, up);
    if (length(f) < 1e-9) return Reject::BadPose;
    DVec3 to = (R + U * hc) - origin;
    to = to - up * dot(to, up);
    if (length(to) > 1e-9 && dot(normalize(f), normalize(to)) < rules.min_facing_cos) return Reject::Behind;
    const double span = length(out.contact - origin);
    if (blocker && blocker(origin, out.contact) < span - 1e-6) return Reject::Blocked;
    return Reject::None;
}

// ---- op and record encoding ----

std::vector<uint8_t> encode_op(const TreeOp& op) {
    Writer w;
    w.u8((uint8_t)kTreeOpVersion), w.u8((uint8_t)op.kind), w.i64(op.tick), w.u64(op.site), w.u32(op.actor), w.u64(op.ref);
    w.i32(op.contacts_after);
    switch (op.kind) {
        case OpKind::Contact: break;
        case OpKind::Fell: put_fall(w, op.fall); break;
        case OpKind::Settle:
            put_rest(w, op.rest), w.id(op.stump), w.id(op.stem), w.u32((uint32_t)op.pieces.size());
            for (const Piece& p : op.pieces) w.piece(p);
            w.i64(op.total_cm3), w.i64(op.waste_cm3);
            break;
        case OpKind::Gather:
            w.u32((uint32_t)op.moved.size());
            for (const Uuid& u : op.moved) w.id(u);
            break;
    }
    return w.b;
}

bool decode_op(const uint8_t* data, size_t size, TreeOp& out) {
    Reader r{data, size};
    TreeOp op;
    if (r.u8() != kTreeOpVersion) return false;
    const uint8_t kind = r.u8();
    if (kind < 1 || kind > 4) return false;
    op.kind = (OpKind)kind;
    op.tick = r.i64(), op.site = r.u64(), op.actor = r.u32(), op.ref = r.u64(), op.contacts_after = r.i32();
    switch (op.kind) {
        case OpKind::Contact: break;
        case OpKind::Fell: op.fall = get_fall(r); break;
        case OpKind::Settle: {
            op.rest = get_rest(r), op.stump = r.id(), op.stem = r.id();
            const uint32_t n = r.u32();
            if (n > kMaxPieces) return false;
            for (uint32_t k = 0; k < n && r.ok; ++k) op.pieces.push_back(r.piece());
            op.total_cm3 = r.i64(), op.waste_cm3 = r.i64();
            break;
        }
        case OpKind::Gather: {
            const uint32_t n = r.u32();
            if (n > kMaxPieces) return false;
            for (uint32_t k = 0; k < n && r.ok; ++k) op.moved.push_back(r.id());
            break;
        }
    }
    if (!r.done()) return false;
    out = std::move(op);
    return true;
}

std::vector<uint8_t> encode_record(const TreeRecord& x) {
    Writer w;
    w.u8(kRecordFormat), w.u64(x.site);
    w.u64(x.tuple.world_seed), w.u32(x.tuple.layer), w.u32(x.tuple.species_group), w.u32(x.tuple.generator_major);
    w.u64(x.tuple.tile_key), w.u32(x.tuple.site_index);
    w.u8((uint8_t)x.species);
    w.i32(x.dims.height_mm), w.i32(x.dims.dbh_mm), w.i32(x.dims.base_diameter_mm), w.i32(x.dims.bole_mm), w.i32(x.dims.crown_radius_mm);
    w.u8((uint8_t)x.state), w.i32(x.contacts);
    put_fall(w, x.fall), put_rest(w, x.rest), w.id(x.stump), w.id(x.stem);
    w.u32((uint32_t)x.on_stem.size());
    for (const Piece& p : x.on_stem) w.piece(p);
    w.i64(x.total_cm3), w.i64(x.waste_cm3);
    return w.b;
}

bool decode_record(const uint8_t* data, size_t size, TreeRecord& out) {
    Reader r{data, size};
    TreeRecord x;
    if (r.u8() != kRecordFormat) return false;
    x.site = r.u64();
    x.tuple.world_seed = r.u64(), x.tuple.layer = r.u32(), x.tuple.species_group = r.u32(), x.tuple.generator_major = r.u32();
    x.tuple.tile_key = r.u64(), x.tuple.site_index = r.u32();
    const uint8_t sp = r.u8();
    x.dims.height_mm = r.i32(), x.dims.dbh_mm = r.i32(), x.dims.base_diameter_mm = r.i32(), x.dims.bole_mm = r.i32();
    x.dims.crown_radius_mm = r.i32();
    const uint8_t st = r.u8();
    x.contacts = r.i32();
    x.fall = get_fall(r), x.rest = get_rest(r), x.stump = r.id(), x.stem = r.id();
    const uint32_t n = r.u32();
    if (n > kMaxPieces || !valid_species(sp) || st > (uint8_t)TreeState::Cleared) return false;
    for (uint32_t k = 0; k < n && r.ok; ++k) x.on_stem.push_back(r.piece());
    x.total_cm3 = r.i64(), x.waste_cm3 = r.i64();
    if (!r.done()) return false;
    x.species = (eco::Species)sp;
    x.state = (TreeState)st;
    out = std::move(x);
    return true;
}

std::vector<uint8_t> encode_actor(const Actor& a) {
    std::vector<const Item*> items;
    for (const Item& i : a.items) items.push_back(&i);
    std::sort(items.begin(), items.end(), [](const Item* x, const Item* y) { return x->piece.id < y->piece.id; });
    Writer w;
    w.u8(kActorFormat), w.u32(a.id), w.u64(a.last_swing), w.u64(a.last_request), w.u32((uint32_t)items.size());
    for (const Item* i : items) w.piece(i->piece), w.u64(i->source_site), w.u8((uint8_t)i->species);
    return w.b;
}

bool decode_actor(const uint8_t* data, size_t size, Actor& out) {
    Reader r{data, size};
    Actor a;
    if (r.u8() != kActorFormat) return false;
    a.id = r.u32(), a.last_swing = r.u64(), a.last_request = r.u64();
    const uint32_t n = r.u32();
    if (n > kMaxItems) return false;
    for (uint32_t k = 0; k < n && r.ok; ++k) {
        Item i;
        i.piece = r.piece(), i.source_site = r.u64();
        const uint8_t sp = r.u8();
        if (!valid_species(sp)) return false;
        i.species = (eco::Species)sp;
        a.items.push_back(i);
    }
    if (!r.done()) return false;
    out = std::move(a);
    return true;
}

std::string trace_line(const Event& e) {
    static const char* names[] = {"swing", "swing_refused", "cancel", "cancel_refused", "contact", "miss", "fall",
                                  "fall_rehydrated", "settled", "settle_ignored", "settle_refused", "gathered",
                                  "gather_refused", "commit_failed"};
    char buf[256];
    int n = std::snprintf(buf, sizeof buf, "{\"t\":%lld,\"ev\":\"%s\"", (long long)e.tick, names[(int)e.kind]);
    if (e.actor) n += std::snprintf(buf + n, sizeof buf - n, ",\"actor\":%u", e.actor);
    if (e.ref) n += std::snprintf(buf + n, sizeof buf - n, ",\"ref\":%llu", (unsigned long long)e.ref);
    if (e.site) n += std::snprintf(buf + n, sizeof buf - n, ",\"site\":\"%016llx\"", (unsigned long long)e.site);
    if (e.reason != Reject::None) n += std::snprintf(buf + n, sizeof buf - n, ",\"why\":\"%s\"", reject_name(e.reason));
    if (e.value) n += std::snprintf(buf + n, sizeof buf - n, ",\"v\":%lld", (long long)e.value);
    std::snprintf(buf + n, sizeof buf - n, "}");
    return buf;
}

// ---- simulation ----

TreeSim::TreeSim(const Rules& rules, std::vector<eco::TreeSite> sites, IdSource& ids) : rules_(rules), sites_(std::move(sites)), ids_(ids) {
    std::sort(sites_.begin(), sites_.end(), [](const eco::TreeSite& a, const eco::TreeSite& b) { return a.key() < b.key(); });
    for (size_t k = 0; k < sites_.size(); ++k) site_index_[sites_[k].key()] = k;
}

void TreeSim::include_site(const eco::TreeSite& s) {
    if (site_index_.emplace(s.key(), sites_.size()).second) sites_.push_back(s);
}

const eco::TreeSite* TreeSim::site(uint64_t key) const {
    auto it = site_index_.find(key);
    return it == site_index_.end() ? nullptr : &sites_[it->second];
}

const TreeRecord* TreeSim::record(uint64_t site) const {
    auto it = records_.find(site);
    return it == records_.end() ? nullptr : &it->second;
}

TreeState TreeSim::state_of(uint64_t site) const {
    const TreeRecord* r = record(site);
    return r ? r->state : TreeState::Standing;
}

const Actor& TreeSim::actor(uint32_t id) {
    static const Actor empty;
    auto it = actors_.find(id);
    return it == actors_.end() ? empty : it->second;
}

TreeRecord& TreeSim::touch(uint64_t key) {
    auto it = records_.find(key);
    if (it != records_.end()) return it->second;
    const eco::TreeSite* s = site(key);
    TreeRecord r;
    r.site = key;
    r.tuple = s->cand.tuple;
    r.species = s->species;
    r.dims = s->dims;
    return records_.emplace(key, r).first->second;
}

Balance TreeSim::balance(uint64_t key) const {
    Balance b;
    const TreeRecord* r = record(key);
    if (!r) return b;
    b.total = r->total_cm3, b.waste = r->waste_cm3, b.remainder = piece_sum(r->on_stem);
    for (auto& [id, a] : actors_)
        for (const Item& i : a.items)
            if (i.source_site == key) b.recovered += i.piece.volume_cm3;
    return b;
}

uint64_t TreeSim::state_hash() const {
    std::vector<uint8_t> all;
    for (auto& [k, r] : records_) {
        const auto b = encode_record(r);
        all.insert(all.end(), b.begin(), b.end());
    }
    for (auto& [id, a] : actors_) {
        const auto b = encode_actor(a);
        all.insert(all.end(), b.begin(), b.end());
    }
    return hash_bytes(all.data(), all.size(), kStateSeed);
}

Reject TreeSim::find_target(const Pose& pose, const BlockerFn& blocker, Strike& out) const {
    bool found = false;
    for (const eco::TreeSite& s : sites_) {
        if (state_of(s.key()) != TreeState::Standing) continue;
        if (length(s.anchor.ecef - pose.feet) > 40.0) continue;  // broad phase: far beyond any trunk and reach
        Strike st;
        if (check_strike(rules_, s, pose, blocker, st) != Reject::None) continue;
        if (!found || st.distance < out.distance || (st.distance == out.distance && st.site < out.site)) out = st, found = true;
    }
    return found ? Reject::None : Reject::NoTarget;
}

bool TreeSim::offer(const TreeOp& op, std::vector<Event>& events) {
    if (commit_ && !commit_(op)) {
        events.push_back({now_, EvKind::CommitFailed, op.actor, op.ref, op.site, Reject::CommitFailed, (int64_t)op.kind});
        return false;
    }
    std::string err;
    if (!apply(op, err)) {  // cannot happen for ops built from the current state; reported, never hidden
        events.push_back({now_, EvKind::CommitFailed, op.actor, op.ref, op.site, Reject::CommitFailed, (int64_t)op.kind});
        return false;
    }
    return true;
}

void TreeSim::step(int64_t t, const std::vector<Command>& delivered, const PoseFn& pose, const BlockerFn& blocker,
                   std::vector<Event>& events) {
    if (t <= now_) return;  // ticks only move forward
    now_ = t;
    std::vector<Command> cmds = delivered;
    std::sort(cmds.begin(), cmds.end(), [](const Command& a, const Command& b) {
        if (a.tick != b.tick) return a.tick < b.tick;
        if (a.actor != b.actor) return a.actor < b.actor;
        if (a.kind != b.kind) return a.kind < b.kind;
        return a.id < b.id;
    });
    for (const Command& c : cmds) {
        switch (c.kind) {
            case CmdKind::Swing: on_swing(c, pose, blocker, events); break;
            case CmdKind::Cancel: on_cancel(c, events); break;
            case CmdKind::Settle: on_settle(c, events); break;
            case CmdKind::Gather: on_gather(c, pose, events); break;
        }
    }
    resolve_contacts(t, pose, blocker, events);
}

void TreeSim::on_swing(const Command& c, const PoseFn& pose, const BlockerFn& blocker, std::vector<Event>& ev) {
    auto refuse = [&](Reject r) { ev.push_back({now_, EvKind::SwingRefused, c.actor, c.id, 0, r, 0}); };
    if (c.tick > now_) return refuse(Reject::BadTick);
    if (now_ - c.tick > rules_.stale_ticks) return refuse(Reject::Stale);
    Session& s = session_[c.actor];
    if (c.id == 0 || c.id <= std::max(actor(c.actor).last_swing, s.max_swing)) return refuse(Reject::Duplicate);
    if (s.started && c.tick < s.last_start + rules_.min_swing_interval_ticks) return refuse(Reject::TooEarly);
    s.max_swing = c.id, s.started = true, s.last_start = c.tick;
    Strike st;
    const Reject r = find_target(pose(c.actor, c.tick), blocker, st);
    Pending p;
    p.actor = c.actor, p.swing = c.id, p.start = c.tick, p.contact = c.tick + rules_.contact_delay_ticks;
    p.target = r == Reject::None ? st.site : 0;
    p.bare_hands = c.bare_hands;
    pending_[{c.actor, c.id}] = p;
    ev.push_back({now_, EvKind::SwingStarted, c.actor, c.id, p.target, Reject::None, p.contact});
}

void TreeSim::on_cancel(const Command& c, std::vector<Event>& ev) {
    auto it = pending_.find({c.actor, c.id});
    if (it == pending_.end()) {
        const Reject why = c.id <= session_[c.actor].max_swing ? Reject::AlreadyResolved : Reject::UnknownSwing;
        ev.push_back({now_, EvKind::CancelRefused, c.actor, c.id, 0, why, 0});
        return;
    }
    const uint64_t target = it->second.target;
    pending_.erase(it);  // a cancelled swing never makes contact
    ev.push_back({now_, EvKind::CancelAccepted, c.actor, c.id, target, Reject::None, 0});
}

void TreeSim::resolve_contacts(int64_t t, const PoseFn& pose, const BlockerFn& blocker, std::vector<Event>& ev) {
    std::vector<Pending> due;
    for (auto it = pending_.begin(); it != pending_.end();) {
        if (it->second.contact <= t) due.push_back(it->second), it = pending_.erase(it);
        else ++it;
    }
    for (const Pending& p : due) {  // (actor, swing) order: simultaneous contacts resolve deterministically
        auto miss = [&](Reject r) { ev.push_back({p.contact, EvKind::Miss, p.actor, p.swing, p.target, r, 0}); };
        if (!p.target) {
            miss(Reject::NoTarget);
            continue;
        }
        if (state_of(p.target) != TreeState::Standing) {
            miss(Reject::NotStanding);
            continue;
        }
        const eco::TreeSite* s = site(p.target);
        const Pose at = pose(p.actor, p.contact);
        Strike st;
        // Revalidate the intended target only; a miss is never transferred to another tree.
        const Reject r = check_strike(rules_, *s, at, blocker, st);
        if (r != Reject::None) {
            miss(r);
            continue;
        }
        const TreeRecord* rec = record(p.target);
        // Credit only real, revalidated hits. Save the same whole notches as
        // before so an axe, a fist and a reloaded camp share one fall threshold.
        if (p.bare_hands && punches(p.target) + 1 < Rules::punches_per_contact) {
            ++punches_[p.target];
            ev.push_back({p.contact, EvKind::Contact, p.actor, p.swing, p.target, Reject::None, rec ? rec->contacts : 0});
            continue;
        }
        TreeOp op;
        op.tick = p.contact, op.site = p.target, op.actor = p.actor, op.ref = p.swing;
        op.contacts_after = (rec ? rec->contacts : 0) + 1;
        op.kind = op.contacts_after >= rules_.contacts_to_fell ? OpKind::Fell : OpKind::Contact;
        if (op.kind == OpKind::Fell) {
            const DVec3 R = s->anchor.ecef, U = s->anchor.up();
            DVec3 d = R - at.feet;
            d = d - U * dot(d, U);  // away from the actor on the tree's tangent plane
            if (length(d) < 1e-3) d = at.facing - U * dot(at.facing, U);  // actor on the axis: along the facing
            if (length(d) < 1e-6) d = s->anchor.orient.col(0);            // no usable facing: the site's body X
            op.fall.actor = p.actor, op.fall.swing = p.swing, op.fall.start_tick = p.contact;
            op.fall.pivot = R + U * rules_.cut_height_m;
            op.fall.direction = normalize(d);
        }
        if (!offer(op, ev)) continue;
        if (p.bare_hands || op.kind == OpKind::Fell) punches_.erase(p.target);
        ev.push_back({p.contact, EvKind::Contact, p.actor, p.swing, p.target, Reject::None, op.contacts_after});
        if (op.kind == OpKind::Fell)
            ev.push_back({p.contact, EvKind::FallStarted, p.actor, p.swing, p.target, Reject::None, op.fall.start_tick});
    }
}

void TreeSim::on_settle(const Command& c, std::vector<Event>& ev) {
    auto refuse = [&](EvKind k, Reject r) { ev.push_back({now_, k, 0, 0, c.site, r, 0}); };
    if (!site(c.site) && !record(c.site)) return refuse(EvKind::SettleRefused, Reject::UnknownSite);
    const TreeRecord* rec = record(c.site);
    if (!rec || rec->state == TreeState::Standing) return refuse(EvKind::SettleRefused, Reject::NotFalling);
    if (rec->state != TreeState::Falling) return refuse(EvKind::SettleIgnored, Reject::AlreadySettled);  // idempotent
    if (c.rest.tick < rec->fall.start_tick || length(c.rest.axis) < 0.5) return refuse(EvKind::SettleRefused, Reject::BadPose);
    const StemCut cut = cut_stem(rec->dims, rules_.timber);
    TreeOp op;
    op.kind = OpKind::Settle, op.tick = now_, op.site = c.site;
    op.rest = c.rest;
    op.rest.axis = normalize(c.rest.axis);
    op.stump = ids_.make(id_context(c.site, 1, 0), now_);
    op.stem = ids_.make(id_context(c.site, 2, 0), now_);
    op.pieces = cut.pieces;
    for (Piece& p : op.pieces) p.id = ids_.make(id_context(c.site, 3, (uint64_t)p.index), now_);
    op.total_cm3 = cut.total_cm3, op.waste_cm3 = cut.waste_cm3;
    if (!offer(op, ev)) return;
    ev.push_back({now_, EvKind::Settled, 0, 0, c.site, Reject::None, (int64_t)op.pieces.size()});
}

void TreeSim::on_gather(const Command& c, const PoseFn& pose, std::vector<Event>& ev) {
    auto refuse = [&](Reject r) { ev.push_back({now_, EvKind::GatherRefused, c.actor, c.id, c.site, r, 0}); };
    if (c.tick > now_) return refuse(Reject::BadTick);
    if (now_ - c.tick > rules_.stale_ticks) return refuse(Reject::Stale);
    const Actor& a = actor(c.actor);
    if (c.id == 0 || c.id <= a.last_request) return refuse(Reject::Duplicate);
    const TreeRecord* rec = record(c.site);
    if (!rec && !site(c.site)) return refuse(Reject::UnknownSite);
    if (!rec || rec->state == TreeState::Standing || rec->state == TreeState::Falling) return refuse(Reject::NotDowned);
    if (rec->state == TreeState::Cleared || rec->on_stem.empty()) return refuse(Reject::NothingLeft);
    const double stem_m = (rec->dims.height_mm - rules_.timber.cut_height_mm) / 1000.0;
    const Pose at = pose(c.actor, c.tick);
    if (point_segment_distance(at.feet, rec->rest.base, rec->rest.base + rec->rest.axis * stem_m) > rules_.gather_reach_m)
        return refuse(Reject::TooFar);
    const int free = rules_.inventory_slots - (int)a.items.size();
    if (free <= 0) return refuse(Reject::InventoryFull);  // the stock stays on the stem, recoverable
    TreeOp op;
    op.kind = OpKind::Gather, op.tick = now_, op.site = c.site, op.actor = c.actor, op.ref = c.id;
    for (size_t k = 0; k < rec->on_stem.size() && (int)op.moved.size() < free; ++k) op.moved.push_back(rec->on_stem[k].id);
    if (!offer(op, ev)) return;
    ev.push_back({now_, EvKind::Gathered, c.actor, c.id, c.site, Reject::None, (int64_t)op.moved.size()});
}

bool TreeSim::apply(const TreeOp& op, std::string& err) {
    const TreeRecord* rec = record(op.site);
    const TreeState state = rec ? rec->state : TreeState::Standing;
    auto fail = [&](const char* why) {
        err = std::string(op_name(op.kind)) + ": " + why;
        return false;
    };
    switch (op.kind) {
        case OpKind::Contact:
        case OpKind::Fell: {
            if (!site(op.site)) return fail("unknown site");
            if (state != TreeState::Standing) return fail("tree is not standing");
            if (op.contacts_after != (rec ? rec->contacts : 0) + 1) return fail("contact count does not follow");
            const bool fells = op.contacts_after >= rules_.contacts_to_fell;
            if (fells != (op.kind == OpKind::Fell)) return fail("contact count does not match the op kind");
            if (op.actor == 0 || op.ref <= actor(op.actor).last_swing) return fail("swing id already applied");
            if (op.kind == OpKind::Fell) {
                const double l = length(op.fall.direction);
                if (l < 0.999 || l > 1.001 || op.fall.start_tick != op.tick || op.fall.actor != op.actor || op.fall.swing != op.ref)
                    return fail("inconsistent fall record");
            }
            TreeRecord& r = touch(op.site);
            r.contacts = op.contacts_after;
            if (op.kind == OpKind::Fell) r.state = TreeState::Falling, r.fall = op.fall;
            Actor& a = actors_[op.actor];
            a.id = op.actor, a.last_swing = op.ref;
            return true;
        }
        case OpKind::Settle: {
            if (state != TreeState::Falling) return fail("tree is not falling");
            if (op.rest.tick < rec->fall.start_tick) return fail("settles before it fell");
            if (op.waste_cm3 < 0 || piece_sum(op.pieces) + op.waste_cm3 != op.total_cm3) return fail("timber does not balance");
            if (!is_uuid7(op.stump) || !is_uuid7(op.stem) || op.stump == op.stem) return fail("bad stump or stem id");
            std::set<Uuid> ids{op.stump, op.stem};
            for (const Piece& p : op.pieces)
                if (!is_uuid7(p.id) || !ids.insert(p.id).second || p.volume_cm3 < 0) return fail("bad piece");
            TreeRecord& r = touch(op.site);
            r.state = op.pieces.empty() ? TreeState::Cleared : TreeState::Downed;
            r.rest = op.rest, r.stump = op.stump, r.stem = op.stem, r.on_stem = op.pieces;
            r.total_cm3 = op.total_cm3, r.waste_cm3 = op.waste_cm3;
            return true;
        }
        case OpKind::Gather: {
            if (state != TreeState::Downed) return fail("tree is not downed");
            if (op.actor == 0 || op.ref <= actor(op.actor).last_request) return fail("request id already applied");
            if (op.moved.empty()) return fail("nothing moved");
            if ((int)(actor(op.actor).items.size() + op.moved.size()) > rules_.inventory_slots) return fail("inventory overflow");
            std::set<Uuid> want(op.moved.begin(), op.moved.end());
            if (want.size() != op.moved.size()) return fail("piece listed twice");
            size_t found = 0;
            for (const Piece& p : rec->on_stem) found += want.count(p.id);
            if (found != want.size()) return fail("piece is not on the stem");
            TreeRecord& r = touch(op.site);
            Actor& a = actors_[op.actor];
            a.id = op.actor, a.last_request = op.ref;
            std::vector<Piece> keep;
            for (const Piece& p : r.on_stem) {
                if (want.count(p.id)) a.items.push_back({p, r.site, r.species});
                else keep.push_back(p);
            }
            r.on_stem = std::move(keep);
            if (r.on_stem.empty()) r.state = TreeState::Cleared;
            return true;
        }
    }
    return fail("unknown op");
}

bool TreeSim::load(const std::vector<TreeRecord>& records, const std::vector<Actor>& actors, std::string& err) {
    std::map<uint64_t, TreeRecord> rs;
    std::map<uint32_t, Actor> as;
    std::set<Uuid> seen;
    auto unique = [&](const Uuid& u) { return is_uuid7(u) && seen.insert(u).second; };
    for (const TreeRecord& r : records) {
        if (r.site != eco::natural_site_key(r.tuple)) return err = "record key does not match its identity tuple", false;
        if (!rs.emplace(r.site, r).second) return err = "record listed twice", false;
        const bool standing = r.state == TreeState::Standing;
        if (standing ? r.contacts >= rules_.contacts_to_fell : r.contacts != rules_.contacts_to_fell)
            return err = "record contacts do not match its state", false;
        if (r.state == TreeState::Downed || r.state == TreeState::Cleared) {
            if (!unique(r.stump) || !unique(r.stem)) return err = "bad stump or stem id", false;
            for (const Piece& p : r.on_stem)
                if (!unique(p.id)) return err = "bad or repeated piece id", false;
        } else if (!r.on_stem.empty() || r.total_cm3 || r.waste_cm3) {
            return err = "timber on a tree that has not settled", false;
        }
    }
    for (const Actor& a : actors) {
        if (a.id == 0 || !as.emplace(a.id, a).second) return err = "bad or repeated actor", false;
        if ((int)a.items.size() > rules_.inventory_slots) return err = "inventory over capacity", false;
        for (const Item& i : a.items) {
            if (!unique(i.piece.id)) return err = "bad or repeated piece id", false;
            auto it = rs.find(i.source_site);
            if (it == rs.end() || it->second.state < TreeState::Downed) return err = "item from a site that was not felled", false;
        }
    }
    for (auto& [k, r] : rs) {  // every site's timber balances across stem and inventories
        int64_t recovered = 0;
        for (auto& [id, a] : as)
            for (const Item& i : a.items)
                if (i.source_site == k) recovered += i.piece.volume_cm3;
        if (r.total_cm3 != recovered + piece_sum(r.on_stem) + r.waste_cm3) return err = "timber does not balance", false;
    }
    records_ = std::move(rs);
    actors_ = std::move(as);
    pending_.clear();
    punches_.clear();
    session_.clear();
    now_ = INT64_MIN;
    return true;
}

void TreeSim::rehydrate(int64_t tick, std::vector<Event>& events) const {
    for (auto& [k, r] : records_)
        if (r.state == TreeState::Falling)
            events.push_back({tick, EvKind::FallRehydrated, r.fall.actor, r.fall.swing, k, Reject::None, r.fall.start_tick});
}

}  // namespace forge::play
