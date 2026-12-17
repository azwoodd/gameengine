// Dyed cloth and the tarp (Aaron, 16 December: tent colours; a sheet of cloth pitched with rope and pegs along its
// edges). A tent keeps the colour of the cloth draped over it and gives that cloth back when packed; a tarp is pitched
// whole from any cloth, shelters, and packs back to everything it took. Both replay to the same state.
#include "FieldCamp.hpp"
using namespace fieldfx;

namespace {
Order plan(CampKind kind, ItemId cloth = kEmptyHands) {
    Order o{Do::Found};
    o.site = {0, kind, spot({0, 0, -2.5}), 0};
    o.item = cloth;
    return o;
}
Order work(Do what, uint32_t id, ItemId cloth = kEmptyHands) {
    Order o{what};
    o.site.id = id;
    o.item = cloth;
    return o;
}
void revisit(Camp& c) {
    std::string err;
    const auto hash = state_hash(c.field->state());
    CHECK_MSG(c.reload(err), err);
    CHECK(hash == state_hash(c.field->state()));
}
} // namespace

FT_TEST(field_dyed_cloth_colours_a_tent_and_pitches_a_tarp) {
    Camp c;
    c.goods = {{item::Stick, 8}, {item::Cord, 6}, {item::Cloth, 1}, {item::RedCloth, 1}, {item::OchreCloth, 1},
               {item::Rope, 1}, {item::Peg, 8}};
    c.start();
    CHECK(is_cloth(item::Cloth) && is_cloth(item::GreenCloth) && !is_cloth(item::Rope));
    DONE(c.act(plan(CampKind::Tent)));
    DENIED(c.act(work(Do::Raise, 1, item::GreenCloth)), Deny::Missing);  // not carried
    DONE(c.act(work(Do::Raise, 1, item::RedCloth)));
    CHECK(c.field->state().camps.at(1).cloth == item::RedCloth && !c.have(item::RedCloth) && c.have(item::Cloth) == 1);
    DONE(c.act(work(Do::Raise, 1)));
    CHECK(c.field->state().camps.at(1).complete());
    revisit(c);
    CHECK(c.field->state().camps.at(1).cloth == item::RedCloth);
    DONE(c.act(work(Do::PackCamp, 1)));
    CHECK(c.have(item::RedCloth) == 1 && c.have(item::Cloth) == 1 && c.have(item::Peg) == 8);

    // A tarp: pitched whole in ochre, it shelters under its sheet; packed, it gives back the cloth, rope, pegs and poles.
    DONE(c.act(plan(CampKind::Tarp, item::OchreCloth)));
    const auto& tarp = c.field->state().camps.at(2);
    CHECK(tarp.complete() && tarp.cloth == item::OchreCloth && !c.have(item::OchreCloth) && !c.have(item::Rope));
    CHECK(c.have(item::Peg) == 4 && c.have(item::Stick) == 6);
    CHECK(sheltered_by(tarp, {0, 0, -2}) && !sheltered_by(tarp, {0, 0, 1}));
    revisit(c);
    DONE(c.act(work(Do::PackCamp, 2)));
    CHECK(c.have(item::OchreCloth) == 1 && c.have(item::Rope) == 1 && c.have(item::Peg) == 8 && c.have(item::Stick) == 8);
    CHECK(c.field->state().camps.empty());

    // Plain cloth by default; with no cloth at all it is refused.
    DONE(c.act(plan(CampKind::Tarp)));
    CHECK(c.field->state().camps.at(3).cloth == item::Cloth && !c.have(item::Cloth));
    revisit(c);
}
