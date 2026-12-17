// Ash fertiliser (Aaron, 16 December: "a vegitation tool that kinda works like bonemeal"): fed to a planted birch
// it grows on three of its ten days; fed to a picked plant it is full again at once. Both replay.
#include <algorithm>

#include "FieldCamp.hpp"

using namespace fieldfx;

FT_TEST(field_ash_fertiliser_grows_a_sapling_on_and_a_picked_plant_back) {
    Camp c;
    c.goods = {{item::Stick, 2}, {item::Fertiliser, 3}};
    c.start();
    Order feed;
    feed.what = Do::Fertilise, feed.count = 1;
    DENIED(c.act(feed), Deny::NothingThere);  // nothing planted yet
    DONE(c.act(Do::Collect, 0, item::Hoe));
    DONE(c.at(Do::Plant, {1, 0, 0}));
    if (c.field->state().planted.empty()) return;
    const double before = c.field->state().planted.front().growth(c.field->tick());
    DONE(c.act(feed));
    const double after = c.field->state().planted.front().growth(c.field->tick());
    CHECK_MSG(after - before > .29 && after - before < .31, after - before);  // three of ten days
    CHECK(c.have(item::Fertiliser) == 2);

    const auto near = c.field->nearby(70, 2000);
    const auto fibre = std::find_if(near.begin(), near.end(), [](const Target& t) { return t.item == item::Fibre && t.count > 2; });
    CHECK(fibre != near.end());
    if (fibre == near.end()) return;
    c.stand(fibre->at + DVec3{.8, 0, 0});
    c.tick();
    Order regrow;
    regrow.what = Do::Fertilise, regrow.target = fibre->id;
    DENIED(c.act(regrow), Deny::NotNeeded);  // never picked
    DONE(c.act(Do::Pick, fibre->id, kEmptyHands, 100));
    DENIED(c.act(Do::Pick, fibre->id), Deny::NothingThere);
    CHECK(c.field->regrowing(c.who.feet, 3).has_value());
    DONE(c.act(regrow));
    DENIED(c.act(regrow), Deny::NotNeeded);  // full again
    DONE(c.act(Do::Pick, fibre->id, kEmptyHands, 100));
    CHECK(c.have(item::Fibre) == 2 * fibre->count && c.have(item::Fertiliser) == 1);
    std::string err;
    const auto hash = c.field->hash();
    CHECK_MSG(c.reload(err) && c.field->hash() == hash, err);
    DONE(c.act(regrow));
    DENIED(c.act(regrow), Deny::Missing);  // none left
}
