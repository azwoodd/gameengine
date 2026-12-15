# Bobbin Mill development, 13 December 2026

Work began at `6d83119` on `worldforge/main`, including the previous agent’s local changes. All logs and captures for this pass are under [mill-1213-a](file:///D:/WorldForge/logs/mill-1213-a/). Test landings use disposable copies of the cached inputs. No player camp is a fixture.

## Timber and contact

The guard self-test and all five audit checks passed before work. The original eight stacking failures are in [stack.log](file:///D:/WorldForge/logs/pickup-1213-r1/stack.log). The original placement check used the maximum diameter over the full length, plus a net 5 mm of padding. This rectangle overlapped the neighbour near the thin end even when the actual taper cleared it. A batch of two narrow boards also spread into two lanes, leaving no board beneath the top one.

Manual placement now uses the carried piece's own profile. A row leaves 8 mm between round pieces and 30 mm alongside flat stock. The change in spacing is limited to 40 mm per metre of length to keep the row aligned. Boards milled at the standard 22 mm thickness form at least two courses when possible. Structural stock remains individually accessible. The hand placement height limit is 1.5 m. A level placement supported at both ends is immediately available. Other placements wake the contact solver.

The first full suite (`all2.log`) caught five failures. In particular a fresh 4 mm kerf allowed the round-contact solver to drive the sawn ends apart, and putting a second post atop the first prevented construction in order. Testing only one width for a tapered log missed 24.8 mm of overlap after pulling out a support. The solver now projects both end widths onto the end and side normals of both footprints, then resolves curved sides at up to five points. All 87 Field tests passed in `field6.log`, including all eight original stack tests without relaxing their checks.

**Controls.** Carry with E. Aim at nearby timber for a cyan preview, then press E to stack. Look away to set it down separately. B opens the structural preview. R changes post or beam. Empty hands require six confirmed punches per durable notch, 48 in all. An axe requires eight hits. Partial groups of punches are per tree and clear on reload. Existing camp action numbers and the 65 cm quarter-log pack limit are unchanged.

The two additional tests cover the kerf, wide-end contact and preview cost. In `st7.log`, 100 previews among 128 poles averaged 30.2 µs apiece without changing the field hash. A returned board on a slope was 12 mm longer in projection than its neighbour. Normalising the axis about its centre now keeps both ends aligned with the layer beneath. Shorter pieces can also be placed near the end of a long log.

## Live game checks

The full native suite passed all 228 tests on the corrected gameplay code (`all7.log`). The post-checkpoint guard self-test and all five audits passed (`gameplay-post-selftest.log` and `gameplay-post-audit.log`).

One-worker guarded `windows-runtime` builds of BobbinMill, forge_tests and camp_probe are in `app1.log` and `app2.log`. The first empty-hand contact check misread the log format because the zero counter is omitted. With the reader corrected, `exp2.log` shows 48 contacts on a single tree and validates every sixth punch. `preview.log` checks eight axe contacts and the [rendered B preview](file:///D:/WorldForge/logs/mill-1213-a/preview/preview.png) through rotate, cancel, reopen and rotate. `tree.log` covers a lodged tree, the fall of its holder and the next visit. Separate hands, build, beam and lash runs passed. Manual end dragging moved the piece 2.23 m.

The first continuous run (`camp1`) reached the stump but a nearby log consumed the chisel input. Slot 8 now shows the stump action and accepts LMB at the stump even near loose logs. The [repeat run](file:///D:/WorldForge/logs/mill-1213-a/camp2/camp.json) completed the loop. The route uses scripted approaches to place and orient the actor, real input handlers and simulated time. It does not assess unaided navigation.

- The player took the tools, felled and limbed one tree, made five crosscuts, carried 300, 500 and 400 mm rounds, switched between stack and structural previews, stacked by hand and dragged a 93 kg length by one end.
- Two 2 m halves were tied at both ends. An axe strike was refused while lashed. The player hauled from near the middle, moving the halves 1.803 and 1.801 m, then undid one lashing and recovered three cord.
- A 2.4 m section yielded 14 boards. The player took and returned one and set another as a freestanding post. A post without joints uses no cord. The remaining 13 board butts were within 0.402 m of each other. The last section yielded one half and two quarters.
- The stump was cut flush. The landing refused tilling. The resulting bed covered 1.55 m² and the path 2.46 m². The cleared area including both covered 5.52 m².
- The [return visit](file:///D:/WorldForge/logs/mill-1213-a/camp2/return.json) matched identifiers, source trees, shapes, dimensions, volumes, locations of both ends in millimetres, lashing anchors, post, stump count, ground totals, pack, hotbar and tree hash.

Reviewed [boards](file:///D:/WorldForge/logs/mill-1213-a/camp2/stack.png), [rounds](file:///D:/WorldForge/logs/mill-1213-a/camp2/rounds.png), [lashed halves](file:///D:/WorldForge/logs/mill-1213-a/camp2/tied.png) and [soil](file:///D:/WorldForge/logs/mill-1213-a/camp2/bed.png). The first images show grass through boards and split faces, grain across the halves, a hidden lashing and little visible soil relief.

## Wood and ground materials

Gameplay checkpoint `e82d57d` verified on the remote. The next pass tracks distance along each stem from committed cuts and reconstructs it during journal replay, including the kerf. No new saved field or action is required. Standing and processed wood use the same bark scale. Split faces and boards use lengthwise grain. Cut ends have a separate radial texture. Meshes have a 7 mm bark edge or a 1.4 mm bevel on sawn stock. Matching ends still share the same source texture, so repeated centres can be apparent.

The local ground mask encodes the existing soil type and suppresses plants and their shadows under resting timber without recording permanent clearing. Vegetation refreshes after moving wood settles. Surface shading distinguishes compacted grass, woodland litter, sand, mud and gravel. The relief on [tilled soil](file:///D:/WorldForge/logs/mill-1213-a/ground1/bed.png) is shaded. The [path](file:///D:/WorldForge/logs/mill-1213-a/ground1/way.png) has a continuous tread. Only the temperate landing has been visually assessed in this pass.

The guarded build (`art1`), repeat continuous route (`camp3`), ground tests (`ground1`), first-person partial cuts over seven visits (`motion1`) and `materials-post` guard self-test and audit passed. Reviewed the [three rounds](file:///D:/WorldForge/logs/mill-1213-a/camp3/rounds.png), [boards](file:///D:/WorldForge/logs/mill-1213-a/camp3/stack.png) and [halves](file:///D:/WorldForge/logs/mill-1213-a/camp3/tied.png). Pile clearance and grain improved. The rope between wraps is still hidden. The [saw](file:///D:/WorldForge/logs/mill-1213-a/motion1/pull.png) misses the chosen line and the [axe](file:///D:/WorldForge/logs/mill-1213-a/motion1/axe.png) appears well above the chips.

## First-person checkpoint

The first build (art2) caught a local view matrix hiding the job state. The corrected art3 and motion3 passed but the forward stroke exposed a cut-off sleeve. The final guarded app build art4, seven-visit motion4, rendered B preview4, continuous camp4 and final guard self-test and five audits all passed. The game now projects the axe edge or saw teeth onto the work, uses separate axe arcs and a reciprocal saw stroke, distinguishes chips from dust, shows cyan or red cutting guides and reduces competing HUD hints. The glove cuff stays fixed as the sleeve reaches the edge of the view. Reviewed both motion4 saw positions. The standing notch remains difficult to see and its visual orientation is local to the visit. See [the GPT handoff](GPT_TO_GPT_2026-12-13.md) for captures, controls, limitations and the next prompt.
