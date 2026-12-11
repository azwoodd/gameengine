#pragma once
// Brush stroke coalescing with backpressure (M1b, S6).
//
// Input arrives every frame while the brush is held; edits are emitted as discrete BrushOps. The coalescer
// turns held time into ops:
// - one op per `interval_s` of stroke, or earlier when the brush has moved more than `spacing` x radius
//   since the last op (so a fast drag still leaves a continuous trail);
// - Raise/Lower amount = rate x the stroke time the op covers, so the total change equals rate x held time
//   whatever the frame rate or op count;
// - Smooth/Flatten strength = strength_rate x covered time, capped at 1 per op;
// - Flatten's target height is fixed when the stroke starts (from the live, authoritative state);
// - backpressure: while the caller cannot submit (save queue busy), nothing is emitted and the stroke keeps
//   accumulating, so no input is refused or lost; the next op covers the whole wait. A stroke released while
//   blocked keeps its remainder until it can be submitted.
// Each emitted op is exactly what is applied and stored, so the durable result equals what was seen.
#include <optional>

#include "forge/terrain/TerrainEdits.hpp"

namespace forge {

struct StrokeConfig {
    double interval_s = 0.1;     // at most one op per interval while held still
    double spacing = 0.5;        // ... or when the brush moved this fraction of its radius
    double rate_m_per_s = 1.5;   // Raise/Lower speed at the brush centre
    double strength_per_s = 3.0; // Smooth/Flatten strength per second (capped at 1 per op)
};

struct StrokeInput {
    bool held = false;
    bool valid = false;     // the brush has a surface point this frame
    BrushKind kind = BrushKind::Raise;
    DVec3 center;           // ECEF
    double radius = 8.0;
    double surface_h = 0.0; // height of the surface under the brush (used as Flatten target at stroke start)
};

class StrokeCoalescer {
public:
    explicit StrokeCoalescer(StrokeConfig cfg = {}) : cfg_(cfg) {}
    // Once per frame. can_submit: the caller can submit an op now (save queue has room). Returns an op to
    // apply and submit, if one is due.
    std::optional<BrushOp> update(double dt, const StrokeInput& in, bool can_submit);
    bool active() const { return stroking_ || pending_s_ > 0.0; }
    double pending_seconds() const { return pending_s_; }
    long long emitted() const { return emitted_; }
    long long held_frames_blocked() const { return blocked_frames_; }
    const StrokeConfig& config() const { return cfg_; }

private:
    BrushOp make(double covered_s) const;

    StrokeConfig cfg_;
    bool stroking_ = false;
    double pending_s_ = 0.0;  // stroke time not yet covered by an emitted op
    BrushKind kind_ = BrushKind::Raise;
    DVec3 center_, last_emit_center_;
    double radius_ = 8.0, target_h_ = 0.0;
    long long emitted_ = 0, blocked_frames_ = 0;
};

}  // namespace forge
