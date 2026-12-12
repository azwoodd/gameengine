# Claude's headless tree results

This is the return note for [CLAUDE_NONVISUAL_HANDOFF.md](CLAUDE_NONVISUAL_HANDOFF.md), written by Claude Code on 2026-12-12 starting from `7fd22aa`. It is updated at each verified checkpoint.

**Boundary kept.** Nothing visual, playable or persistent in the game changed:
- the new code lives in `engine/forge/ecology/` (and later `engine/forge/gameplay/`) and builds into a separate static library, `forge_trees`, which only `forge_tests` links;
- `bobbin_forge`, BobbinMill, the launchers, saves, packs and the M1 goldens are unchanged;
- checkpoint 4 adds a read-only Python diagnostic in `tools/worldforge_bake/` that writes only to a new folder under `D:\WorldForge\tests`. No existing file there changed.

**Toolchain.**
- MSVC 19.51.36246 (VS 18 Build Tools), x64 Release;
- CMake 4.2.3-msvc3 with Ninja;
- every build and test ran through `scripts/guard.py` (timeout 900 s, 1,024 MiB, 25 % CPU, one build worker);
- the guard self-test and audit ran first and both exited 0 (`trees-pre-selftest` [3ff50cea], `trees-pre-audit` [987ebdba]). The first attempt at the audit aborted inside my PowerShell wrapper because of stderr handling; the guard itself was not involved;
- I ran both again, separately, at the end, and both exited 0 (`trees-final-pre-selftest` [4e68ddf7], `trees-final-pre-audit` [a1c084bf]).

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

Commit: `f4e55ea`.

## Checkpoint 3: persistence, test-only

Files:
- [TreeStore.hpp](../../tests/forge/TreeStore.hpp) and [TreeStore.cpp](../../tests/forge/TreeStore.cpp): compiled into `forge_tests` only;
- [test_tree_store.cpp](../../tests/forge/test_tree_store.cpp);
- a `--tree-child` entry in [forge_tests.cpp](../../tests/forge/forge_tests.cpp).

There is no runtime loader and no second shipping database. The integration proposal is [TREE_STORE_PROPOSAL.md](TREE_STORE_PROPOSAL.md).

### Store design (mirrors S6)

- **Tables:**
  - `meta`: schema version, world seed, `gen.ecology.trees` pin, committed state hash and op count;
  - `ops`: sequence, UUIDv7, type, version, tick, site, payload and recorded state hash;
  - `trees` and `actors`: the canonical record bytes;
  - `upgrades`: a note of each minor upgrade.
- **Identification:** `application_id` is "WFT1", so a world save cannot be mistaken for a tree store.
- **One op is one transaction:**
  1. the op is validated first against the store's own replayed state;
  2. then the op row, the changed tree and actor rows, the state hash and the op count are written;
  3. then `COMMIT`.
  
  WAL is on with `synchronous=FULL`. Five fault points can stop it: after `BEGIN`, after the op row, after the rows, before `COMMIT` and after `COMMIT`.
- **Open checks:**
  - application id, `quick_check`, no triggers or views, required columns NOT NULL;
  - schema major must match; a newer minor is refused; an older minor is upgraded and noted;
  - world seed must match;
  - generator major must match, because keys include it; a newer generator minor is refused;
  - a full replay must match the recorded hash after every op;
  - the rows must decode and pass `TreeSim::load` validation, which checks the key against its tuple, contacts against state, unique UUIDv7s, capacity and per-site balance;
  - rows, replay and committed hash must all agree.
  
  A refused open leaves the simulation empty.
- **Ids:** UUIDv7 everywhere, from injected `FixtureIds` in fixtures. Replay never mints ids.

### Evidence

The scene is the real 250 m pilot stand of 5,243 sites; the worker fells the oak nearest the centre. All six tests pass: complete native suite `trees-c3-full` [5f9921de], **82 passed, 0 failed**, 261 s.

- **Reopen after each stage.** The store was reopened after 3 partial hits, after the final hit, after settling and after collection.
  - After the restart, the last applied swing id (3) is refused as a duplicate.
  - After the final hit, two reopens each report exactly one `fall_rehydrated`, with a bit-identical pivot and direction. The op count stays at 8, so the fall is never re-applied.
  - After settling, a reopen with an id source on a different epoch still loads the recorded stump, stem and piece ids.
  - After collection, the site is Cleared with the stump kept, and the inventory bytes are identical.
- **Crash recovery.** A child process (`_Exit(77)`, no SQLite close) was crashed at each of the five fault points while committing `tree.fell` (op 8) and `tree.gather` (op 10). That is 10 cases:

  | Crash | Recovered ops | Final hash after retry to 10 ops |
  |---|---|---|
  | fell, faults 1–4 | 7: the complete previous state | `9c308fac94a669df` |
  | fell, fault 5 | 8: the complete next state; the retried swing 8 is refused as a duplicate | `7271688fb3eb94d6` |
  | gather, faults 1–4 | 9 | `d2e0e20931c004ff`, equal to the uncrashed reference |
  | gather, fault 5 | 10; the retried request 1 is refused as a duplicate | `d2e0e20931c004ff` |

  In every case, the recovered state hash equals the reference hash after that many ops, and the log, rows and replay agree on reopen.
  
  Every retry preserves the balance: total, recovered and waste equal the reference, with no remainder.
  
  A retried fell happens at a later tick, so its fall start tick and the ids minted at settle differ from the reference. That is why its hash differs.
- **Malformed and tampered stores.** All 17 were refused, each with a specific reason:
  - truncated tree record;
  - actor record with a trailing byte;
  - text in a record column;
  - record filed under another site;
  - truncated op payload;
  - unknown op version;
  - op column disagreeing with its payload;
  - edited recorded hash;
  - gap in the log;
  - log cut short;
  - edited committed hash;
  - tree rows lost;
  - inventory lost;
  - trigger added;
  - another application id;
  - malformed version;
  - junk file.
- **Versions.**
  - Refused: schema major 2, generator major 2 ("its natural-site keys would not match") and another world seed.
  - A store with a felled tree, opened with schema 1.1 and ecology.trees 1.1, upgrades once and records two notes at op 9. The 1.1 stand has the same keys and site digest. The tree keeps its record, stump and state hash, and can then be gathered. The second open does not upgrade again, and the old 1.0 build then refuses the store ("written by a newer build").
- **Cache deletion and regeneration.**
  - Only the 167,776-byte test stand cache was deleted.
  - The stand was regenerated from the seed with identical keys, digest and target.
  - 5,242 of 5,243 sites are standing: the harvested tree is absent. Its stump remains (`is_uuid7`) and the inventory bytes are unchanged.
- **Storage and timing.** 32 sites were worked at once by 32 actors, giving 320 ops:

  | Measure | Value |
  |---|---|
  | Commit, per op | 34 ms (40 ms in the earlier run) |
  | Reopen | 16.6 ms, of which replay 14.6 ms |
  | File, per site | 4,096 bytes |
  | Tree row, per site | 243 bytes |
  | Actor row, per site | 304 bytes |
  | Op log, per site | 1,159 bytes |

  For a single site: reopen 1.6 ms, replay 0.06 ms, tree row 243 bytes, actor row 417 bytes, op log 1,288 bytes.

**The tests can fail.** I planted three faults in a backed-up copy of `TreeStore.cpp`:
- **The actor row is never written:** caught across the suite (`trees-c3-mutant-r` [3adab8d1]), with "materialised rows do not match" in all 10 crash cases.
- **The recorded hash is not checked during replay:** caught by the edited-hash case, which opened (`trees-c3-mutant-m1-r` [4d70ff26]).
- **A newer schema minor is accepted:** the store was still refused, by the generator-pin check. The test failed because the refusal reason it expects was missing (`trees-c3-mutant-m3-r` [6e3eec5f]).

The source was restored byte-identical and recompiled.

**Logs:**
- build `trees-c3-b1` [e360f1fb] and, after restore, `trees-c3-b2` [dac6dc9b], both without warnings;
- focused run `trees-c3-r1` [ae613e23]: 5 of 6 passed.

**Failure on the way:** in `trees-c3-r1`, one test expected 4 contacts where swings 4–8 make 5; the eighth reports a contact and then the fall. I corrected the expectation; no store code changed.

## Checkpoint 4: shoreline diagnostic, read-only

Aaron asked for this after checkpoint 3 was pushed. [shoreline.py](../../tools/worldforge_bake/shoreline.py) reads two inputs:
- the pinned southern C analysis (manifest `c2a6956b…ef16`), checking every field digest;
- the lattice bridge, for tile keys.

It writes a JSON and a CSV file into a new folder under `D:\WorldForge\tests` and nothing else. It produces no bake input, game mask, texture, visual weight, lake edit or water depth. The 25.5 % stream result and the 90 % target are untouched.

**Each sample reports**, every 4 m along a transect:
- `shore_distance_m`: the exact signed distance to the edge of the 30 m `pilot_lake` cells, in local metres, positive on land. It is null where a nearer shore could lie off the analysis grid.
- `height_above_lake_m`: `ground_orthometric_m` minus `lake_level_m` (120.5 m). Both are EGM2008 orthometric, so they share one vertical datum. Heights use the pack's clamped cardinal cubic interpolation. Over the lake the value is the measured water surface, not a depth.
- `slope_deg` and `wetness_index`: the analysis fields, with the same interpolation.
- `confidence`: the weaker of two scores. Position is |distance| ÷ 15 m (half a cell), capped at 1. Agreement is WorldCover's water share of the containing cell, which is independent of the GLO-30 mask behind `pilot_lake`. It is a diagnostic score, not a probability.
- `spacing_m`: the local distance from the previous sample. Requests finer than 4 m are refused.
- Also: BNG and local x/z, the level-16 tile key, the mask class and the reason for each missing value.

The local axes are x east and z south from the nature pilot's anchor (54.5775°, −3.3512°). That anchor reprojects to BNG (312755.000, 521095.000), the pilot's spawn, which cross-checks the local coordinates.

**My reading of "the 4 m resampling limit":** samples may be no closer together than the pilot's 4 m visual grid, because resampling 30 m data more finely adds no information. Codex should confirm this is what was meant.

**Transect selection** is automatic and deterministic, and the JSON records the method:
1. Candidates are land cells in the play square that touch the lake and are not other mapped water.
2. Each transect runs from 84 m lakeward to 120 m landward of the cell centre, pointing away from the lake along the gradient of the smoothed mask.
3. A transect is usable only if it has no missing value, starts in the lake, ends on land, crosses the shore once and stays in the play square.
4. Steep and gentle are the usable transects with the largest and smallest mean slope within 60 m inland.
5. The tile transect is the usable one nearest the anchor, at least 150 m from both others, whose tile changes within 8 m of its shore crossing.

### Evidence (pinned bake, run twice)

| | Steep | Gentle | Tile crossing |
|---|---|---|---|
| Analysis cell (row, column) | 140, 152 | 104, 126 | 135, 146 |
| Mapped shore, local x, z | ≈ −177, −102 m | ≈ −975, −1137 m | ≈ −350, −246 m |
| Bearing, lake to land | 198.1° | 334.3° | 229.5° |
| Mean slope, 0–60 m inland | 28.6° | 0.67° | 25.3° |
| Ground above lake at the mapped edge | 6.2 m | 0.67 m | 3.7 m |
| Where the ground reaches lake level | 20.7 m lakeward of the mapped edge | 39.6 m lakeward | 11.6 m lakeward |
| Ground above lake about 60 m inland | 37.4 m | 1.1 m | 35.7 m |
| Wetness index range | 5.8–10.3 | 7.5–13.8 | 4.4–10.3 |
| WorldCover water share of the edge lake cells | 0.50 | 0.50, 0.86 | 0.33 |
| Tile edges, as s from the cell centre | +6, +82 m | −46 m | −22 m (2.3 m lakeward of the shore), +14 m |
| Largest distance change per metre of travel | 0.989 | 0.987 | 0.9996 |

Every transect has 52 samples and no missing values, and crosses from lake to land once. The local spacing is 4.0011 m, because one BNG metre is about 1.0003 local metres here.

**Findings for the waterline pass.** These are measurements; I have not turned them into visual choices.
- On all three banks the 30 m ground reaches lake level 12–40 m lakeward of the 30 m mask edge. At the mapped edge it already stands 0.7–6.2 m above the lake. WorldCover independently puts the edge lake cells at 33–50 % water.
- Both sources are 30 m products. The DSM smooths the bank across the water's edge, so neither places the true waterline to better than about one cell.
- Near the tile bank the measured water surface dips up to 1.7 m below the median level. This is an artefact of the surface model, not a depth; the lake bed is unknown.
- Heights come from the analysis grid. The pack interpolates the DSM directly, so its surface can differ slightly. Comparing the pack and the rendered water along these transects belongs in Codex's shoreline walk.

**Outputs:** `D:\WorldForge\tests\shore-c4-A` and `-B`. The two runs are byte-identical:
- `shoreline.json`: 96,690 B, SHA-256 `8644639e08ea2ed49b57682a7be03dc324965c74861cd62669419467d2829f73`;
- `shoreline.csv`: 27,990 B, SHA-256 `fb4e4d95ddda499f918edf73a509d45b66c90b7cb328d37293211a80f61d3458`.

Each run took 3–4 s and peaked at 68 MB commit, under the guard (600 s, 768 MiB, 25 % CPU).

**Proved by [check_shoreline.py](../../tools/worldforge_bake/check_shoreline.py), 19 synthetic tests:**
- **Sign and distance:** correct sign, and exact distances that match an independent edge oracle on an irregular lake; one crossing, at the mapped edge.
- **Continuity:** the distance never changes faster than the spacing, and tile edges change only the tile column.
- **Missing data:** nodata, off-grid samples, incomplete support and an off-grid shore are reported, never filled. Grids that are all lake or all land are refused.
- **The 4 m limit:** 3.99, 0, negative, NaN and infinite spacings are refused.
- **Values:** height is in the lake's datum, and the confidence calculation is checked.
- **Selection:** steep, gentle and tile transects are chosen correctly despite a stream cell, an inland pond and the play-square boundary.
- **Outputs and pins:** fresh-folder JSON and CSV; tampered inputs are refused; the anchor and analysis pins equal the nature pilot's.

**The tests can fail.** I planted four faults, one at a time. Each was caught, and the source was restored byte-identical:
- no 4 m limit: `shore-c4-m1-no-4m-limit` [fd8384c6];
- shores that may lie off the grid accepted: `shore-c4-m2-no-beyond-grid` [fe24e66f];
- nodata treated as valid: `shore-c4-m3-fill-nodata` [de25dc75]. The test errored because the shared interpolator also refuses nodata;
- several shore crossings accepted, so the pond row became the steepest: `shore-c4-m4-multi-crossing` [50a2599f].

**Logs:**
- red: `shore-c4-red-check` [ed4c03cd]. On the stub, 18 of 19 tests raised NotImplementedError; the pin test passed;
- green: `shore-c4-green3-check` [31df24e8], 19 of 19;
- real runs: `shore-c4-A-run` [44a675fd] and `shore-c4-B-run` [5a2399a8];
- complete native suite: `shore-c4-native-full-tests` [6ad7a23c], 82 passed and 0 failed. No C++ changed;
- guard self-test and audit, all exit 0: before, `shore-c4-red-selftest` [ee93cbdc] and `shore-c4-red-audit` [8b1d71da]; after, `shore-c4-final-selftest` [05595ecf] and `shore-c4-final-audit` [237c8fbe].

**Failures on the way:** three mistakes in my test fixtures; the tool did not change.
- I missed a second tile edge (`shore-c4-green-check` [cded6939]).
- I placed two confidence probes closer to the grid edge than to the shore. The tool correctly reported their distance as unknown (`shore-c4-green-check`, then `shore-c4-green2-check` [ed7cb38a]).

**To reproduce,** in the developer shell from the worktree root:

```powershell
$py = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe"
$env:PROJ_NETWORK = 'OFF'; $env:OMP_NUM_THREADS = '1'; $env:OPENBLAS_NUM_THREADS = '1'
& $py -B scripts\guard.py --timeout 300 --memory-mib 512 --cpu-percent 15 -- $py -I -B "$PWD\tools\worldforge_bake\check_shoreline.py"
& $py -B scripts\guard.py --timeout 600 --memory-mib 768 --cpu-percent 25 -- $py -I -B "$PWD\tools\worldforge_bake\shoreline.py" --exe "$PWD\build\windows\engine\forge\worldforge_lattice.exe" --out D:\WorldForge\tests\<new folder>
```

## Not done

- **Unchanged:** the 25.5 % stream result, the 90 % target and every existing file in `tools/worldforge_bake/`.
- **The 4 m limit:** my reading above needs Codex to confirm it.

## Summary for Codex

**Commits**, on `worldforge/main` after `7fd22aa`:

| Commit | Content |
|---|---|
| `9fe027e` | C1: identity |
| `f4e55ea` | C2: simulation |
| `2ed1a69` | C3: test-only persistence and this handoff |
| The commit carrying this revision | C4: read-only shoreline diagnostic |

**Changed paths:**
- `engine/forge/ecology/`: NaturalSite and TreeStand;
- `engine/forge/gameplay/`: Uuid7, Timber and TreeInteraction;
- `engine/forge/CMakeLists.txt`: the `forge_trees` library, linked only by `forge_tests`;
- `tests/forge/`: TreeFixture, test_tree_sites, test_tree_interaction, TreeStore, test_tree_store, and the `--tree-child` dispatch in forge_tests;
- `tools/worldforge_bake/`: two new files, shoreline.py and check_shoreline.py;
- `research/worldforge/`: this note and TREE_STORE_PROPOSAL.md.

Nothing under `engine/app`, `engine/render`, `engine/gameplay`, `engine/anim`, shaders, launchers, saves, packs, goldens or `scripts/guard.py` changed.

**Event trace:** the 24-event pilot trace is in checkpoint 2 above.

**Integration points**, all Codex's to wire, none of them done:
1. **Renderer and streamer:** draw standing trees from `eco::accept_owned` and `make_site`, keyed by natural-site key, instead of the scatter RNG. Skip sites whose `TreeSim::state_of` is not Standing. Draw stumps and downed stems from `TreeRecord` (`rest.base`, `rest.axis`, `dims`). Display density is `shown_at_display_density(key, f)`.
2. **Collision:** a finite trunk capsule per standing site (base diameter, clear bole, `anchor.up()`), as `check_strike` uses. Jolt bodies for falling stems start from `FallRecord` (pivot, direction and start tick).
3. **Input and animation:** the punch animation's contact marker becomes a `Swing` command with an increasing per-actor id, issued at the swing start. The simulation's `contact_delay_ticks` should match the marker. `Cancel` is sent on interrupt. The blocker distance comes from a terrain and rock ray.
4. **Physics settle:** when the stem comes to rest, send `Settle` with the physics `RestPose`, which replaces the fixture. On load, `rehydrate` lists each falling tree once, for physics to re-simulate.
5. **Inventory UI:** `Gathered`, `GatherRefused` (InventoryFull, TooFar, NothingLeft) and the `Item` provenance (species, piece dimensions, source site).
6. **Persistence:** see TREE_STORE_PROPOSAL.md. It covers a schema-2 additive migration, one op sequence with brushes, and EditJournal variant items. Group commit is needed, because a commit costs about 34 ms with `synchronous=FULL`.

**For the waterline pass,** not an integration point: the three transects in `D:\WorldForge\tests\shore-c4-A` are numeric inputs for choosing one water edge. On these banks the ground reaches lake level 12–40 m lakeward of the mask edge (checkpoint 4).

**First remaining test:** tree ops through an asynchronous EditJournal:
- interleave brush and tree ops in one sequence;
- crash a child process with tree ops still queued;
- the recovered state must be the durable prefix;
- the frame thread's live hash must equal the writer's `state_after` for every op;
- a gather that was Pending at the crash must come back to the stem exactly once.

After that, the first live test is Aaron's sign-off in the playable build: fell one tree, quit, relaunch, and see a stump with the stem where it settled and the inventory unchanged.
