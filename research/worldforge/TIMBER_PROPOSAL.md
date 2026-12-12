# Cut lists and a timber ledger | proposal, 12 December 2026

**Status: headless prototype.** `engine/forge/gameplay/Carpentry.*` is linked by `forge_tests` only. The live game keeps its 50 L bundles, 16-bundle shelter, 2 m stem cut and Camp v1.

**Short answer.** A real 3 m shelter needs about 1.84 m³ of sawn timber in 171 members. The two Holme Wood test oaks give 2.90 m³ of logs, and at a sawn yield near 42 % they run out part way through the roof boards. Three to four oaks finish it. The live price of 16 bundles is 0.80 m³ of logs, so a real bill would cost six to seven times more wood. That is a game decision for Aaron, not a bug.

## The shelter bill

Everything follows from the geometry in `Shelter`. The wall height and 1.16 m doorway match the live hut's collision boxes. All sizes are trial values in millimetres.

| Part, in build order | Count | Length | Section | Joint allowed |
| --- | ---: | ---: | ---: | --- |
| Sills | 4 | 3000, 2800 | 100 × 100 | scarf, on the ground |
| Joists | 4 | 2800 | 100 × 50 | butt, on the ground |
| Posts, with door jambs | 9 | 2000 | 100 × 100 | none |
| Wall plates | 4 | 3000, 2800 | 100 × 100 | scarf, over a post or jamb |
| Gable posts | 2 | 800 | 100 × 100 | none |
| Ridge | 1 | 3000 | 100 × 50 | butt, at a rafter pair |
| Rafters | 12 | 1954 | 100 × 50 | none |
| Floor boards | 20 | 3000 | 150 × 25 | butt, over a joist |
| Roof boards | 28 | 3000 | 150 × 25 | butt, over a rafter |
| Wall boards | 75 | 3000, 920 | 150 × 25 | butt, at a post |
| Gable boards | 12 | 500 to 3000 | 150 × 25 | butt, at the gable post |

The doorway stays clear for 1,160 × 1,975 mm above the floor. No plate joint is centred over it. Cut-outs around posts, bevels, nails, a door and weather laps are not modelled.

## The two oaks

Oak `2ff517f45ce59bb7` is 15.0 m tall and 408 mm at breast height. Oak `abb82b5f5bb90cc2` is 20.0 m and 618 mm.

| Stem cut into | First shortage with two oaks | Left over | Oaks needed | Joints in the finished shelter |
| --- | --- | --- | ---: | --- |
| **2 m, as live** | roof boards, 16 of 28 made | 1 whole log, 42 short boards (136 L) | 4 | 9 scarf, 102 butt |
| One 3 m log, then 2 m | roof boards, 15 of 28 | 43 boards (172 L) | 4 | 0 scarf, 43 butt |
| **Two 3 m logs, then 2 m** | wall boards, 7 of 45 | 2 whole logs, 4 boards (14 L) | 3 | none |
| Three 3 m logs, then 2 m | roof boards, 24 of 28 | 13 boards (87 L) | 3 | none |

**Recommendation:** let the player choose lengths before the stem is cut. Two 3 m butt logs save a tree and every joint. Oaks three and four are samples from the species table, so treat "3 or 4" as typical.

The two oaks can build the floor alone (sills, joists, floor boards) and keep five logs. That is the buildable test bill. A single continuous 3 m beam from 2 m logs is the impossible one, whatever the number of logs.

## How it saws

- A log is squared inside its small end, under 10 mm of bark. It is sawn into flat layers, ripped into lanes and cross-cut, with a 4 mm kerf between neighbours.
- Logs under 500 mm long, or under 90 mm across inside the bark, are refused with a reason.
- A joint appears only where the bill allows one. A scarf uses its 300 mm overlap twice. Short pieces never become a continuous beam.
- The rest of an opened log becomes spare boards. Remainders under 400 mm are waste.
- Volumes are whole cm³, rounded down per piece. For every log: volume = parts + offcuts + waste, exactly. Kerf is reported as a share of the waste.
- Each piece keeps its own UUID, its log's UUID, its tree key and its species.
- The plan is the same for the same pieces in any order. The full shelter plans in about 0.2 ms.

It is a greedy planner, not an optimal one. It does not resaw a thick offcut into thinner boards.

## The ledger

`TimberLedger` gives each piece one record with one place: on the stem, carried, offcut or installed. A reservation marks carried pieces. It has not been connected to a save.

- **Reserve** needs the player's preview. If the same bill would now be cut differently, it answers "stale" and the preview must be redone.
- **Commit** saws everything or nothing. The store is asked first. If it fails, or the offcuts would not fit in the pack, the reservation stands and nothing is spent.
- **Duplicates** do nothing. An accepted request number never works twice, and a sawn log's id can never return.
- At every step: input = on stem + carried + reserved + offcuts + installed + waste.

Twelve tests cover this, including 3,832 random operations replayed to identical hashes, a checker that works from cut positions alone, double spending and negative sizes. Sixteen planted faults were each caught. One slipped through at first, because the test refused a forged log for the wrong reason. The test was fixed.

An automated review of the first version found that a forged reserve operation could label an offcut as a part, and commit would then read past the bill. That is fixed and tested, and so is a stem too large for the running totals. One limit remains: `apply()` proves ownership, sizes, volumes and whole members, but it does not check where the cuts lie in a log. `reserve()` does, because it plans again. A future loader must treat a saved plan the same way.

## What a Timber Workshop export must contain

The cut list never reads a size from a mesh. For each part the engine needs:

1. a stable part id, a version and one role from the table above;
2. nominal length, width and thickness in whole millimetres, with mesh bounds within 1 mm of them;
3. the length axis, the up axis and the origin, all the same for every part;
4. the length range over which the mesh may be trimmed, or "fixed";
5. the joint at each end: none, butt or scarf, with its overlap;
6. one collision box, the LOD meshes and the material slots;
7. end-grain and side-grain slots kept apart, so that cut ends look cut;
8. licence, source and SHA-256.

**Missing, by role: every one.** `D:\Downloads\timberassets` holds bark, wood, end-grain and roof textures, a dead trunk, a stump, saplings and a fir. `D:\Downloads\environmentassets` holds 1,016 surface materials, of which 16 are bark and 3 are clay roof tiles. Neither holds a post, plate, sill, joist, rafter, ridge, board, door or joint. A wood texture is not a buildable part. Plain boxes at the planned sizes would do for a first integration.

## Decisions for Aaron

1. Keep the simple bundle price, or charge real timber and make a shelter cost about four trees.
2. Whether the player chooses log lengths before cutting.
3. Whether offcuts take up pack slots, or go to a pile at the site.
