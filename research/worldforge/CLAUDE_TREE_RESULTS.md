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
