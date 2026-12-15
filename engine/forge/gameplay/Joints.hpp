#pragma once
// The real surfaces of timber, and nails driven into them one at a time.
//
// Framing.hpp judges a frame by the axes of its pieces. Here a piece has its true section and turn, so a ray
// meets a face, an edge or an end, a piece can be laid flush against another at any angle, and a nail has a
// place, a direction and a depth. What a nail holds comes from how far it reaches into the second piece. A
// joint of one nail is a pivot: it carries weight, but the piece turns about it unless something else steadies it.
#include <optional>

#include "forge/gameplay/Framing.hpp"

namespace forge::play {

// A piece as it stands: x across its width, y along it from the butt, z through its thickness.
struct Solid {
    Timber timber;
    DVec3 a, b;
    DVec3 x, y, z;
    double length = 0;
    double radius(double u) const { return (timber.a_mm + (timber.b_mm - timber.a_mm) * u) * .0005; }  // not for sawn pieces
    DVec3 local(const DVec3& p) const { const DVec3 d = p - a; return {dot(d, x), dot(d, y), dot(d, z)}; }
    DVec3 world(const DVec3& p) const { return a + x * p.x + y * p.y + z * p.z; }
};
Solid solid_of(const Timber& t, const DVec3& a, const DVec3& b, int twist_deg);
// From the axis to the surface along `n`, at 0..1 of the length.
double reach_along(const Solid& s, const DVec3& n, double u);
// The turn in whole degrees about an axis that lays the piece's thickness closest to `n`. `quarter` adds right angles.
int twist_to(const DVec3& dir, const DVec3& n, int quarter = 0);

enum class Side : uint8_t { Round, Wide, Edge, Split, End };
struct SurfaceHit {
    double in = 0, out = 0;  // metres along the ray
    DVec3 p, normal;         // where it enters
    double u = 0;            // 0..1 from the butt
    Side side = Side::Round;
};
std::optional<SurfaceHit> meet(const Solid& s, const DVec3& from, const DVec3& dir, double far);

// Where a piece goes when it is laid on a surface. `along` is the wanted direction, kept in the plane of the
// surface. `grip` is the part of the piece that sits on `p`, 0 butt to 1 tip.
struct Lay { DVec3 a, b; };
Lay lay_on(const Timber& t, const DVec3& p, const DVec3& normal, const DVec3& along, int twist_deg, double grip);
// From one surface to another, resting on both. Empty when the piece is too short. `slide` moves it lengthways.
std::optional<Lay> lay_between(const Timber& t, const DVec3& p, const DVec3& pn, const DVec3& q, const DVec3& qn, int twist_deg, double slide);
// How far two crossing pieces run into each other, 0 when they only touch.
double overlap(const Solid& s, const Solid& o);

constexpr int kNailMost = 110;     // millimetres
constexpr int kNailBlow = 28;      // one blow of the hammer
constexpr int kNailBite = 12;      // less than this in the second piece holds nothing
constexpr int kNailsPerJoint = 8;
struct Spike {                     // all in the frame of the piece its head is in, so it moves with that piece
    int32_t x = 0, y = 0, z = 0;   // the point on its surface, mm
    int32_t dx = 0, dy = 0, dz = 0;  // direction, thousandths
    int32_t length = 0;            // mm
    int32_t through = 0;           // mm before it reaches the second piece
    int32_t thick = 0;             // mm of the second piece on its line
    int32_t depth = 0;             // mm driven
    int32_t back = 0;              // 1 when it goes in through the support and into the piece
    int bite() const { return std::clamp(depth - through, 0, thick); }
    bool home() const { return depth >= length; }
    bool operator==(const Spike&) const = default;
};
using Spikes = std::map<uint64_t, std::vector<Spike>>;  // support << 32 | piece
inline uint32_t head_piece(uint64_t joint, const Spike& s) { return uint32_t(s.back ? joint >> 32 : joint); }
double nail_hold_kg(const Spike& s);                     // across its length
struct NailPath {
    Spike spike;
    uint32_t with = 0;  // the piece behind, 0 when there is none in reach
    std::string why;    // empty when it can be driven
};
// A nail at `p` on `s`, square to the surface, or along `look` when only that reaches the second piece.
NailPath nail_path(const Solid& s, const SurfaceHit& at, const DVec3& look, const std::vector<std::pair<uint32_t, Solid>>& near);

// Whether the joints of one standing piece bear what it asks of them.
struct Judged {
    enum class Gives : uint8_t { Nothing, Turns, Pulls } gives = Gives::Nothing;
    uint32_t with = 0;     // the joint that goes
    DVec3 pivot, axis;     // Turns: about this nail
    double share = 0;      // of what the worst joint can hold
};
struct Built { std::vector<Member> members; Fastenings fixed; const Spikes* spikes = nullptr; const std::map<uint32_t, int32_t>* twists = nullptr; };
Judged judge(const Built& f, const Standing& s);
// Where a piece comes to rest when it turns about one nail: hanging, or against whatever stops it.
struct Swung { Spot a, b; int32_t twist = 0; double turn = 0; };
std::optional<Swung> swing(const FieldWorld& w, const Built& f, const Member& m, const Judged& j);

}  // namespace forge::play
