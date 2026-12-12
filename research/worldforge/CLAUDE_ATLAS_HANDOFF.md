# Claude, prepare the globe, item wheel and survival systems

Aaron wants a convincing human traveller, a rotating Earth spawn screen and a survival HUD. I retain the visual work, character and live integration. Build the underlying code and tests now, in order. This brief supersedes the previous assignment. Start after Codex has finished pushing this brief.

Use only `C:\Users\Work\.codex\worktrees\worldforge\gameengine` on `worldforge/main`. Verify branch, status, ancestry, running jobs, memory and disk. Preserve newer work. No checkout, new worktree, reset, clean, merge or force push. Read [Expeditions](EXPEDITION.md), [decisions](DECISIONS.md), [evidence](EVIDENCE_INDEX.md), [resources](ASSET_PROVENANCE.md) and [the previous brief](CLAUDE_EXPEDITION_HANDOFF.md). The playable loop is at `aae98c5`. I completed C1 in `4df7d49` with 18 abrupt exits and 22 prefix checks. Skip C1. The current launcher still uses the flat locator. The new art and atlas inputs are staged only.

**Work offline and headless.** Add isolated Python modules under scripts/worldforge, isolated C++ under engine/forge/gameplay, focused tests and minimal test-only CMake wiring. No live app, launcher, UI, input bindings, rendering, physics, audio, asset changes, Blender, GUI, save changes, migration, downloads, dependencies or expenditure. Ignore the Meshy file entirely. Preserve all worlds, existing evidence, goldens, M2 gates, protected checkouts, Manchester, Castlefield and geo_worker. Use fresh scratch under D:\WorldForge\tests. Never modify scripts/guard.py.

## 1. Make the globe usable without a network

Read the exact two local inputs in `D:\WorldForge\downloads\atlas`. Pin the hashes in [provenance](ASSET_PROVENANCE.md), check sizes and reject changes before decoding. No extraction. NASA is globe colour only. Natural Earth 5.1.2 has 7,342 DBF records. Use UTF-8 NAME, NAMEASCII, ADM1NAME, ADM0NAME, LATITUDE, LONGITUDE and POP_MAX. Provide a small callable offline search returning ranked place, region, country and coordinates. Handle accents, ambiguous names, bounded results and empty queries. Preserve exact coordinate entry through expedition_ground.location. No street address claims or online lookup.

Provide pure orthographic project and inverse functions with arbitrary centre, north up, east right, screen Y down, back hemisphere hidden and outside-disc clicks refused. Return texture UVs with longitude wrapping. Test antimeridian, poles, limb, landmarks, duplicate names, corrupt inputs and seeded round trips within 1e-6 degrees away from singularities. Block network in tests. Measure load time and query p95. Include a tiny API example for me. No drawing.

## 2. One selection state for wheel and keys

Build a pure ten-slot state machine. 1 through 9 and 0 select slots 0 through 9. Hold Q to preview, twelve o'clock first, clockwise. Release confirms. Dead zone, Escape, capture loss and menus cancel safely. Consume gameplay actions during selection and prevent held click leaking into a strike or placement on release. Keys and wheel resolve to the same stable item identity. If stock changes during preview, revalidate before committing. No free items. Empty hands must always be available. Keep actions like opening a bag separate from equipping an item.

Test every sector and boundary, cancellation, empty stock, simultaneous events and repeated input at 30, 60 and 144 fps. Prove one selection per gesture and zero unintended actions. [Art IDs](../../scripts/worldforge/art/README.md) are independent of inventory IDs.

## 3. Supply the HUD with real state

Prototype fixed 60 Hz health, hunger, thirst and energy, with configurable exertion, rest and recovery. Keep tuning explicit and provisional. Model limited food, drink and bandage consumption in fixtures only. A duplicate or cancelled action must never spend twice. Provide a read-only snapshot with values and maxima, clock, date, day and simulated weather. Test bounds, depletion, recovery, midnight, calendar rollover and deterministic replay across frame rates. Document units and a future save proposal. D-32 covers trees, wood and huts only. Do not change Camp v1.

Provide pure bearing and north-up minimap coordinate helpers. Use +X east and -Z north in the landing frame, check against the actual camera convention. Test the four cardinal directions, wraparound, clipping and a known hut offset. Leave artwork, screen layout, weather rendering and hand poses to me.

## 4. Finish the outstanding world and building work

Execute C2 then C3 exactly as specified in [the previous brief](CLAUDE_EXPEDITION_HANDOFF.md), including planted faults and acceptance checks. Use pinned N54 W004 and cached N46 E007 only. Keep the M2 stream result 25.5% against 90% open. No EA validation data in gameplay. The current 50 L bundles and 16-bundle shelter remain live. Treat D:\Downloads\timberassets and D:\Downloads\environmentassets as read-only catalogues. Report missing timber roles without assuming a texture is a buildable model.

## Verification and return

Use the previous brief's resource limits and [verification commands](EVIDENCE_INDEX.md). Run guard self-test and audit separately before and after. Every heavy job under the unchanged guard, one globally, one build worker, absolute executables, total CPU and RAM below 89%, at least 4 GiB free physical memory, about 7 GiB before heavy builds. Hard ceilings 60% job CPU, 6 GiB commit, 3,600 seconds. Stop on pressure, failed assurance or OOM. Never kill unrelated jobs.

Commit each verified checkpoint. Write **research/worldforge/CLAUDE_ATLAS_RESULTS.md** with commits, APIs, commands, exits, test counts, measurements, hashes, planted faults, remaining gaps and the first integration test for Codex. If short on time, finish the current verification and identify the first unfinished step. Follow D-04, fast-forward push to origin/worldforge/main only and verify matching heads. Report divergence instead of rewriting history.
