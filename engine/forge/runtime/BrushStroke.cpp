#include "forge/runtime/BrushStroke.hpp"

#include <algorithm>

namespace forge {

BrushOp StrokeCoalescer::make(double covered_s) const {
    BrushOp op;
    op.kind = kind_;
    op.center = center_;
    op.radius = radius_;
    op.target_h = target_h_;
    if (kind_ == BrushKind::Raise || kind_ == BrushKind::Lower) op.amount = cfg_.rate_m_per_s * covered_s;
    else op.amount = std::min(1.0, cfg_.strength_per_s * covered_s);
    return op;
}

std::optional<BrushOp> StrokeCoalescer::update(double dt, const StrokeInput& in, bool can_submit) {
    const bool down = in.held && in.valid;
    if (down) {
        if (!stroking_ && pending_s_ <= 0.0) {  // a new stroke: fix its kind, size and flatten target
            kind_ = in.kind;
            radius_ = in.radius;
            target_h_ = in.surface_h;
            last_emit_center_ = in.center;
        }
        if (!stroking_ && pending_s_ > 0.0 && (in.kind != kind_ || in.radius != radius_)) {
            // a remainder of the previous stroke is still waiting: it must go out before a different brush starts
        } else {
            stroking_ = true;
            center_ = in.center;
            pending_s_ += std::max(0.0, dt);
        }
    } else {
        stroking_ = false;
    }
    if (pending_s_ <= 0.0) return std::nullopt;
    const double moved = length(center_ - last_emit_center_);
    // Tolerance: frame times summed in floating point fall just short of the interval (6 x 1/60 < 0.1).
    const bool due = pending_s_ + 1e-9 >= cfg_.interval_s || moved >= cfg_.spacing * radius_ || !stroking_;
    if (!due) return std::nullopt;
    if (!can_submit) {
        ++blocked_frames_;
        return std::nullopt;  // keep accumulating; nothing is lost
    }
    BrushOp op = make(pending_s_);
    pending_s_ = 0.0;
    last_emit_center_ = center_;
    ++emitted_;
    return op;
}

}  // namespace forge
