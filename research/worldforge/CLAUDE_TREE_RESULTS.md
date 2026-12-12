# Claude's headless tree results

This is the return note for [CLAUDE_NONVISUAL_HANDOFF.md](CLAUDE_NONVISUAL_HANDOFF.md), written by Claude Code on 2026-12-12 starting from `7fd22aa`. It is updated at each verified checkpoint.

**Boundary kept.** Nothing visual, playable or persistent in the game changed:
- the new code lives in `engine/forge/ecology/` (and later `engine/forge/gameplay/`) and builds into a separate static library, `forge_trees`, which only `forge_tests` links;
- `bobbin_forge`, BobbinMill, the launchers, saves, packs and the M1 goldens are unchanged.

**Toolchain.**
- MSVC 19.51.36246 (VS 18 Build Tools), x64 Release;
- CMake 4.2.3-msvc3 with Ninja;
- every build and test ran through `scripts/guard.py` (timeout 900 s, 1,024 MiB, 25 % CPU, one build worker);
- the guard self-test and audit ran first and both exited 0 (`trees-pre-selftest` [3ff50cea], `trees-pre-audit` [987ebdba]). The first attempt at the audit aborted inside my PowerShell wrapper because of stderr handling; the guard itself was not involved.

Log tags below refer to `D:\WorldForge\logs\<stamp>-<tag>.log`. The bracketed values are the first 8 hex digits of each log's SHA-256.

## Checkpoint 1: stable identity for each possible tree

### Identity contract: natural-site key v1

Files: [NaturalSite.hpp](../../engine/forge/ecology/NaturalSite.hpp) and [TreeStand.hpp](../../engine/forge/ecology/TreeStand.hpp).

- **The key** is a `forge::hash_combine` chain, in this order:
  1. domain `"WFNSITE1"` (`0x57464E5349544531`);
  2. key version (1);
  3. world seed;
  4. layer (trees = 1);
  5. species group (woody = 1, fixed);
  6. generator major;
  7. canonical owning chunk tile key;
  8. site index.
- **Unchanged:** the three-argument `forge::site_id` and its goldens; the new key uses a different domain.
- **Excluded from the key:**
  - generator minor;
  - ecological and display density;
  - position and terrain height;
  - LOD and frame time;
  - cosmetic species variants. Oak, birch and hazel are attributes chosen from the key.
- **Site index:** one candidate per 2 × 2 stratum of a 128 × 128-interval chunk tile, index `(j / 2) * 64 + (i / 2)`. It is assigned before acceptance.
- **Immutable candidate coordinates:** tile-relative sample coordinates in 1/65,536 of an interval, jittered from the key within (0.12, 1.88) intervals of the stratum. Every candidate therefore lies strictly inside its owner tile.
- **Foot point:** on the ellipsoid. It never changes.
- **Anchor (A3):** the owner tile key, an ECEF double root, and an orientation whose columns are the body axes.
  - Body Y is the ellipsoid normal at the foot.
  - Yaw comes from a hashed unit-disc sample, so no `sin`/`cos` is involved. Terrain edits never rotate a tree.
- **Root:** on the TileMesh triangle under the candidate (diagonal a–c, the same split as `WorldForgeNature::scatter`), using base or edited heights.
- **Dimensions:** integer millimetres from species table v1 (test values): height, DBH, base diameter, clear bole and crown radius. They are independent of meshes.
- **Acceptance (gameplay only):**
  - a candidate passes when `hash01(key, density salt) < density(foot)`, where density comes from pinned base fields only;
  - it is accepted when it passes and no stronger passing candidate lies within 3 m (foot chord distance). Strength is (priority hash, key);
  - the rule reads a fixed neighbourhood, so any order, tile subset or halo gives the same result;
  - player edits never enter it.
- **Display density (D-24):** `shown_at_display_density(key, f)` selects by key. The sets are nested and nothing is renumbered.
- **`SiteRegistry`:** keeps the full tuple behind every digest and refuses a second tuple under the same digest.
- **Not shared with the visual scatterer.** The visual RNG and its call order are untouched. The renderer does not yet draw these sites, so wiring is Codex's step (see the integration notes below).

### Evidence (synthetic world, seed `0x57414C4B53454544`, density 0.14, exclusion 3 m)

The stand is a 250 m square centred on the (1, 1) corner of the chunk tile under the Loweswater spawn, with a 3 m halo. It reaches 13 tiles; 6 of them hold core sites.

| Measure | Value |
|---|---|
| Owned candidates in the 13 tiles | 53,248 |
| Passed density | 7,373 |
| Accepted | 5,243 |
| **Core sites (in the square)** | **1,351** |
| **Halo sites (3 m band)** | **79** |
| **Sorted key digest: core** | **`0x1a02ab8e1a8da504`** |
| **Sorted key digest: core and halo** | **`0x62d07a97b9ad69b4`** |
| Sites shared at density 0.10 and 0.20 (all attributes identical) | 3,247 |
| Roots moved by a 2 m, 25 m raise brush (identity, foot, orientation and dims unchanged) | 46 |
| Largest distance from a root to its TileMesh triangle after the edit | 0 m |
| Sites across a cube-face edge (6 tiles); within 6 m of the edge on each side | 3,244; 54 and 56 |

**Test vectors**, from an independent Python reimplementation of the field chain (scratch `nsk_ref.py`; the C++ matches it):

| Tuple (seed, layer, group, major, tile, index) | Key |
|---|---|
| all zero | `0x7cd00ebe18dcc2d2` |
| (`0x57414C4B53454544`, 1, 1, 1, `0x123456789ABCDEF0`, 0) | `0xfc70c03dbcd35ce0` |
| same, index 4095 | `0x07581e7428308f30` |
| same, major 2 | `0x8893685e83eb4be0` |
| same, seed + 1 | `0x5c18369b0fba0cff` |

**Proved by [test_tree_sites.cpp](../../tests/forge/test_tree_sites.cpp), 10 tests:**
- **Repeatable:** per-tile evaluation in forward, reverse and shuffled order equals a single pass, with no duplicate owner and no missing edge site. Evicting a tile and regenerating it alone gives the same result. Display densities are nested. A minor bump (1 and 99) leaves the digest unchanged.
- **Distinguishable:** a major or seed change gives a different digest, with zero shared keys.
- **Terrain edits:** an edit moves root heights only.
- **Geometry:** no accepted pair is closer than 3 m, including across tile and cube-face edges. Every candidate's foot lies in its owner tile.
- **Identity:** a felled key is never reassigned to a neighbour, and after a major bump it matches no site, so there is no re-matching.

**Logs:**
- build `trees-c1-b2` [a3170e8c];
- focused run `trees-c1-r2` [63d6bd63], 10/10;
- **complete native forge suite `trees-c1-full` [b55051f2]: 65 passed, 0 failed** (55 existing + 10 new; 268 s).

**Failures on the way:**
- the first run had placeholder digests;
- a brush centre fell outside the tested tile;
- the face-edge fixture listed one tile twice, because faces are rotated and a j-step from the far tile folds back.

All three were test-side and are fixed. No engine code needed changing.

**Caveat (T-14):** the digests are bit-exact within one build. Foot points use the lattice's tangent warp, so another compiler could move a borderline exclusion decision. Keys and candidate coordinates are integer-only and portable.

Commit: `9fe027e`.

## Checkpoint 2: empty-hand interaction as a pure simulation

Files:
- [TreeInteraction.hpp](../../engine/forge/gameplay/TreeInteraction.hpp);
- [Timber.hpp](../../engine/forge/gameplay/Timber.hpp);
- [Uuid7.hpp](../../engine/forge/gameplay/Uuid7.hpp);
- tests in [test_tree_interaction.cpp](../../tests/forge/test_tree_interaction.cpp).

### Model

- **Lifecycle.** A site goes Standing → Falling → Downed → Cleared. Downed and Cleared keep a stump; stump and root removal are left for later. An untouched site is Standing by definition and has no record.
- **Ticks.** There is a fixed 60 Hz tick, and commands carry the tick they were issued on. Display rate never enters the simulation.
- **Rules.** These are the editable test values (`Rules`):

  | Rule | Value |
  |---|---|
  | Contacts to fell | 8 |
  | Minimum interval between swing starts | 30 ticks (0.5 s) |
  | Contact marker | 9 ticks after the swing starts |
  | Stale after | 6 ticks |
  | Reach, strike origin to trunk surface | 0.9 m |
  | Strike origin | 1.3 m above the feet |
  | Facing limit | ±60° |
  | Gather reach | 2.5 m |
  | Cut height | 0.3 m |
  | Inventory | 12 slots |

- **Targeting.**
  - The trunk is finite: a cylinder of the base diameter from the root up the clear bole, along the tree's up axis.
  - The target must be within reach and in front of the actor, with clear line of sight through an injected blocker distance.
  - The nearest eligible trunk wins. Ties go to the smaller key.
- **Swings.**
  - A swing's target is chosen at the start. At the contact tick, *that* target is revalidated: still standing, still in reach, still in front, not blocked. A failure is a miss and is never transferred to another tree.
  - These are refused: duplicate ids (at or below the actor's applied or session maximum), too-early, stale, future-dated and cancelled swings. Each swing id yields at most one contact.
- **Felling.** The eighth contact is one `tree.fell` op: pivot at root + up × 0.3 m, direction away from the actor on the tree's tangent plane.
  - If the actor stands on the axis, the direction falls back to the actor's facing, then to the site's body X.
  - The event carries the source key, pivot, dimensions (on the record), direction and start tick.
- **Settling.** A separate, idempotent command: a repeated or delayed settle is ignored, and there is never a second stem.
  - It takes its pose from a fixture.
  - It creates a stump id, a stem id and the timber pieces.
- **Gathering.**
  - It is a separate command with an increasing per-actor request id. Duplicate request ids are refused; this guard survives restarts.
  - It moves as many pieces as fit. A full inventory is refused and the stock stays on the stem. Collecting while standing or falling is refused.
  - When the stem is empty the site is Cleared, with the stump kept.
  - The last punch awards nothing.
- **Timber** is integer throughout. The stem is a cone from the cut to the tip, through the DBH at 1.3 m. It is cut into 2 m frustum pieces (minimum 0.5 m) up to a 70 mm top, with π as 355/113 and volumes in cm³. For every tree, total = recovered + remainder + waste exactly.
- **Inventory items** keep species, piece dimensions, source site and piece id.
- **Owned ids** (stump, stem, pieces) are UUIDv7 from an injected `IdSource`. Fixtures derive them from (site, kind, index), so a retry reproduces them; replays reuse the logged ids.
- **Authority.**
  - Each state change is an op: `tree.contact`, `tree.fell`, `tree.settle` or `tree.gather` (versioned binary, exact doubles).
  - An op is offered to a commit callback first and applied only if it commits.
  - `apply()` is the single transition for live play and replay, and it re-validates every op.
- **Ordering.** Simultaneous commands are processed by (issue tick, actor, kind, id), and simultaneous contacts by (actor, swing). Delivery order therefore never changes the outcome.

### Evidence

Eleven tests cover:
- **Targeting:** miss, behind the actor, range limit (in at an axis distance of 1.18 m, out at 1.20 m), the 50°/70° facing cases, blocking terrain, the finite trunk seen from 5 m up a bank, nearer tree, exact tie and crossing a tile edge.
- **Swing rules and felling:** duplicate, too-early, stale, future-dated and cancelled swings; a missed hit not transferred; eight contacts to one fall; settle once; repeated, delayed or premature settle.
- **Gathering:** too far, partial gather into a full inventory, duplicate request, a second actor taking the rest, then Cleared.
- **No double pay:** simultaneous final hits and simultaneous gathers, in both delivery orders.
- **Ops:** round trip, replay and refused invalid ops.
- **Display rate:** the same pilot session at 30, 60 and 144 frames per second.

The C++ timber cut matches an independent Python implementation (scratch `timber_ref.py`):

| Stem (height, DBH) | Total cm³ | Pieces | Waste cm³ |
|---|---|---|---|
| 17 m, 500 mm | 1,232,747 | 7 | 7,998 |
| 5.5 m, 120 mm | 29,819 | 2 | 3,215 |
| 4 m, 80 mm | 11,508 | 1 | 3,133 |

All 5,243 accepted stand sites balance exactly: 4,127 m³ of stem in 30,063 pieces.

**Pilot fixture.** The oak nearest the stand centre is struck from the side away from its nearest neighbour, at the same tick schedule for 30, 60 and 144 fps.
- The state hash is `0xf36c0c120d3743ec` at all three rates, with identical traces and equal recovered stock.
- 8 pieces were recovered: 1,555,667 cm³ recovered and 8,080 cm³ waste.
- Only the struck site has a record, so the neighbours are unchanged.
- The trace has 24 events (`trees_pilot_trace_60fps.jsonl`, SHA-256 `c2100c2a70c4a0be6897f46a33496789caa8ebaac6e36b44fefb40a8dd05e762`). Each `v` is the contact count, the scheduled contact tick or the number of pieces:

```
{"t":10,"ev":"swing","actor":1,"ref":1,"site":"333ba98d390c5efe","v":19}
{"t":19,"ev":"contact","actor":1,"ref":1,"site":"333ba98d390c5efe","v":1}
{"t":40,"ev":"swing","actor":1,"ref":2,"site":"333ba98d390c5efe","v":49}
{"t":49,"ev":"contact","actor":1,"ref":2,"site":"333ba98d390c5efe","v":2}
{"t":70,"ev":"swing","actor":1,"ref":3,"site":"333ba98d390c5efe","v":79}
{"t":79,"ev":"contact","actor":1,"ref":3,"site":"333ba98d390c5efe","v":3}
{"t":95,"ev":"swing_refused","actor":1,"ref":4,"why":"too_early"}
{"t":100,"ev":"swing_refused","actor":1,"ref":3,"why":"duplicate"}
{"t":100,"ev":"swing","actor":1,"ref":4,"site":"333ba98d390c5efe","v":109}
{"t":109,"ev":"contact","actor":1,"ref":4,"site":"333ba98d390c5efe","v":4}
{"t":130,"ev":"swing","actor":1,"ref":5,"site":"333ba98d390c5efe","v":139}
{"t":133,"ev":"cancel","actor":1,"ref":5,"site":"333ba98d390c5efe"}
{"t":160,"ev":"swing","actor":1,"ref":6,"site":"333ba98d390c5efe","v":169}
{"t":169,"ev":"contact","actor":1,"ref":6,"site":"333ba98d390c5efe","v":5}
{"t":190,"ev":"swing","actor":1,"ref":7,"site":"333ba98d390c5efe","v":199}
{"t":199,"ev":"contact","actor":1,"ref":7,"site":"333ba98d390c5efe","v":6}
{"t":220,"ev":"swing","actor":1,"ref":8,"site":"333ba98d390c5efe","v":229}
{"t":229,"ev":"contact","actor":1,"ref":8,"site":"333ba98d390c5efe","v":7}
{"t":250,"ev":"swing","actor":1,"ref":9,"site":"333ba98d390c5efe","v":259}
{"t":259,"ev":"contact","actor":1,"ref":9,"site":"333ba98d390c5efe","v":8}
{"t":259,"ev":"fall","actor":1,"ref":9,"site":"333ba98d390c5efe","v":259}
{"t":290,"ev":"settled","site":"333ba98d390c5efe","v":8}
{"t":291,"ev":"settle_ignored","site":"333ba98d390c5efe","why":"already_settled"}
{"t":310,"ev":"gathered","actor":1,"ref":1,"site":"333ba98d390c5efe","v":8}
```

**The tests can fail.** I planted three faults, each in a copy of `TreeInteraction.cpp`, and each was caught by the test aimed at it (`trees-c2-mutant-r` [4036cbcf]: 18 passed, 3 failed):
- no revalidation at contact;
- no duplicate-gather guard;
- `apply` accepting a second settle.

The source was then restored byte-identical.

**Logs:**
- build `trees-c2-b4` [87f74180];
- focused run `trees-c2-r1` [3a01f067], 21/21 tree tests;
- **complete native forge suite `trees-c2-full2` [2c036a75]: 76 passed, 0 failed** (241 s).

**Failure on the way:** `trees-c2-full` [a0211e6c] still ran the mutant object, because restoring the file with `Copy-Item` kept its older timestamp and Ninja did not recompile it. I touched the file, it recompiled, and the suite passed.

**Not covered** (left to Codex's live integration): collision and Jolt bodies for falling stems, animation contact markers, input priority, sound, and visible motion. The settle pose comes from a fixture.
