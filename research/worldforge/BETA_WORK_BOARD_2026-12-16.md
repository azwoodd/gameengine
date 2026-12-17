# Free World | Alpha to beta work board | 16 December 2026

This board follows the owner's *Free World · Ayse Engine Final Alpha to Beta Master Specification* (16 December,
`D:/Downloads/Free_World_Ayse_Engine_Final_Alpha_to_Beta_Master_Specification.md`). It uses that document's §M phases
and §C ticket IDs and the labels §M asks for: `verified-existing`, `in-progress`, `blocked`, `missing`, `done-verified`,
`deferred-approved`. Read so far: Part I headers, A–C, M and O. The other Part I chapters, and Part II, get read per
package, as the spec advises.

**Scope note.** The specification says wider packages begin only on Aaron's separate execution prompt. Aaron's chat on
16 December asked for outstanding work to be finished first and then for alpha to beta work to start. So M0 and M1
(protect the alpha, fix the playtest P0s) are being worked now. M2 onward is proposed here and waits for his go-ahead
on scope.

## M0 · Protect the actual alpha

| Item | Status | Evidence / note |
|---|---|---|
| Local work preserved, guarded builds, disposable worlds, save hashes compared | done-verified | Every check from tag 235 to 286 compares the original save digests |
| Fixture mount, drawing and prompts (B2) | done-verified | 285 `check_fixtures`: block and lit torch fixed to a tree with F, kept through a reload, taken down |
| Crafted torch or block goes to a free slot without replacing bound items | verified-existing | `ExpeditionSurvival.cpp` (the racked set); also covers fertiliser and dyed cloth |
| Ladder wound state persisted | done-verified | 283 `check_winch`: wound, reloaded still wound, let down, reloaded still down |
| Old save compatibility | done-verified | 284 `check_niagara:old`; refill tag 87 frozen, catalogue 2 versioned (Refill, count 2) |

## M1 · Playtest P0

| ID | Status | Evidence / what is left |
|---|---|---|
| P0-01 rain through the roof | done-verified | 247, 281 `check_niagara:roof` (rain left out under the roof and porch); tarps too (285) |
| P0-02 roof collision | done, owner check pending | Slope colliders on both shingle pitches (`ExpeditionCamp.cpp`). Walking on the roof from the deck not yet filmed |
| P0-03 torch mount by prompted controls | done-verified | Tree, beam and log (285, 300 `check_fixtures`); cabin wall, outside and in, refused where it would cross a window or the door (294, 298 `check_fixtures:wall`, `HitchOn::Camp`) |
| P0-04 torch glow obscuring the view | done-verified | 286 `check_torch_view`: flipbook flame first and third person, day and night, no full-screen glow |
| P0-05 crouch feet | done, owner check pending | 250 `check_posture` stills |
| P0-06 prone arms | done, owner check pending | 250 `check_posture` stills |
| P0-07 beds | done-verified | Tent bedroll and cabin cot, F sleeps in either (284 `check_bed`, stills). Straw mattress and timber bed variants, sleeping through a save, and occupancy: missing |
| P0-08 creative/survival | in-progress | Toggle kept per world, meters full, auto refill, versioned catalogue 2 (284). **Item catalogue UI (choose items, set counts):** missing |

## P1 from the same playtest (spec §C)

| ID | Status | Evidence / what is left |
|---|---|---|
| P1-01 tent colours, reusable cloth | done-verified (first slice) | 5 dyes, tent colour, tarp lean-to tied to trees (285 `check_tarp`). The spec's full fabric model (size, wetness, durability, free edge anchors on beams and logs) belongs to M4 |
| P1-02 vegetation tool | done-verified (first slice) | Ash fertiliser (285 `check_grow`). Seeds of other species and a creative brush: later |
| P1-03 dynamic fire | done-verified | forge fire tests, 285 `check_fire`. Embers drifting from a carried torch: missing |
| P1-04 bare hills ahead | missing | M2. Code audit: undergrowth range 49 m (spec B3), so not yet measured here |
| P1-05 footprints only in snow | missing | M5 |

## Third-playtest and Codex leftovers (not in spec §C, still owed)

Tag 307 passed 291 kg backward heave, 29 kg O versus E, and R then Esc cancellation. Tag 308 passed F to load a 600 mm round, reopen and saw. Still check the hand pose from the side, manual alignment of a long dragged end and selection in crowded piles. The overhead third-person test sometimes targeted an adjacent piece. X cycles targets.

Bow drift and arm through the body · torch
vanishing on the horse, and riding hands · bear cubs alone · snow look and drift depth · one radial menu (designed) ·
player-built ladders, hinges and joinery (Codex priority).

## Proposed order after M1 (for Aaron to confirm)

1. Close M1: the creative catalogue, then the third-playtest leftovers above.
2. **M2 Niagara visual pilot:** measure the vegetation ring first (49 m undergrowth, 433 m trees), then add continuous
   ground cover and coverage shading for far hills, tree variety and impostors. Same routes, day, night and rain,
   compared before and after.
3. **M3 shared foundations,** only as far as M4 needs: material, workpiece and fixture contracts and the liquid
   container ledger.
4. **M4 player construction:** a component catalogue, the cloth model, a configurable saw and lathe, roof panels by hoist.

M5–M9 follow the spec's table. Planet, water and machines are large; each needs its own scoped prompt.
