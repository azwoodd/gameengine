# Bobbin Mill | First night • 13 December 2026

**[Start the expedition](../../scripts/worldforge/play_survival.cmd)** in this worktree. Choose Holme Wood, click to capture, press **V** for first person and follow the green bearing. Here and in Central Africa you start empty. Ice and desert camps get emergency supplies. **Esc**, then **G** returns to the globe. Revisit the same pin to resume.

**E** gathers, **X** cycles adjacent targets and **N** tracks specific supplies. **I** opens the pack. **Q** puts a 3×3 grid inside the wheel. Point or scroll to an ingredient and press **E** or click to add one. Two sticks and a cord make a fire drill once you have a sharp edge. Match the quantities in any arrangement. **R** undoes, **Enter** makes, **B** opens the optional book, arrows turn pages and **C** makes the shown recipe directly. At water and fires the rim changes.

**H** lays a stone ring. **E** lights it and takes finished food. **L** adds fuel. Use the grid beside the fire to boil water or roast a root. **U** eats, **Y** drinks and **Z** rests. Cold can wake you. Feed the fire and rest again. Untreated water costs 1.5 health. At zero health the view falls, fades and offers recovery at the landing.

| Disposable landing | Water | Morning |
|---|---:|---|
| Holme Wood | 118 m | Day 2, 07:28 • 6/6 |
| Central African Republic, 5.9669, 19.2485 | 334 m | Day 2, 07:53 • 6/6 |
| Bernese Alps, 46.5982, 7.9075 | 133 m | Day 2, 07:51 • 6/6 |

Holme Wood had 54 berry bushes, 137 fibre patches, 47 stone sites and 94 stick sites within 100 m. These are game resources. Streams are inferred from terrain. Difficulty appears on arrival. It estimates supplies without proving a walkable route. Cold, weather, sun and tints vary. Forest assets are still shared. The deer and fox appeared at Holme Wood and in the Alps. Central Africa has no animals yet.

**Six reviewed captures** • [Berries](file:///D:/WorldForge/logs/integration-1213/pick-final/holme-pickups.png) · [Fire drill](file:///D:/WorldForge/logs/integration-1213/wheel-final/holme-crafting.png) · [Night fire](file:///D:/WorldForge/logs/integration-1213/night-final/holme-fire.png) · [Day 2](file:///D:/WorldForge/logs/integration-1213/morning/holme-morning.png) · [Central Africa](file:///D:/WorldForge/logs/integration-1213/africa/africa-landing.png) · [Alps](file:///D:/WorldForge/logs/integration-1213/alps/alps-landing.png)

**Camp v2** restores the pack, fires, goals, time and meters in `camp-v2.sqlite`. The game opens v1 read-only. The disposable upgrade kept the original v1 bytes and tree state. Return, interrupted writes, full queue and corruption checks passed. Damaged v2 stops loading. Snow, tracks and animals reset. Settled timber, planted trees and individual structural members persist. Pausing to save or leaving sets a hauled load down. The SDL audio stream opened during the captures. Sound quality, polar sky and long-term balance still need playtesting.

**Timber and transport** • This pass replaces the prefab shelter and bundle shortcut for new construction. Existing huts still load. At the stand, **F** takes all tools and **G** opens a wheel to take or return one. The stand stays at the landing. **Q**, **B** shows a recipe's ingredients in the grid. **Z** fills what you have and **Enter** crafts. **C** still makes the displayed recipe directly. Three stones and two sticks make a pick. Sticks can fuel a fire, become tinder or serve as handles.

- **9** equips the rope. Stand near either end of a trunk or board. **LMB** ties one, **C** lashes up to eight parallel boards of the same length within 1.6 m. Walk away to pull, hold **LMB** to brace and **E** to release. Turn around snags. A knot takes one second, plus half a second per board in a stack. Bracing trades speed for leverage. Very heavy trees may need limbing or shorter sections.
- **1** axe or **2** saw, then **LMB** to limb. Use **R** or scroll to change the marked crosscut, **LMB** to cut. With the axe, **C** splits the whole length into halves, then quarters. With the saw, **C** cuts planks and **F** saws a 100 mm square beam from a round section. **X** changes the selected piece. Only quarter logs up to 65 cm fit, subject to pack space and weight. **Q** can split short pieces into firewood.
- **E** lifts a single piece up to 40 kg or puts it down. **B** starts placement when carrying. **R** switches post or beam. **C** or scroll turns it 15 degrees. **LMB** sets it if it has support and you have the required cord. Axe or chisel **LMB** releases a member. **C** confirms removing a support and dropping what rests on it. **Esc**, **Tab** or **P** pauses. **G** while paused returns to the globe. Scroll to zoom the **M** map.

**Working with timber** • After you untie boards, **E** with another tool selected lifts the exposed board. **X** skips covered boards. Loose timber can stop against or rest on another piece. If you lift a crossing support, the upper piece can drop. Aligned stacks still come apart from the top. A tied load moves as one body. The contact model uses flat footprints and local thickness. Complex piles, tapered ends and branches can still overlap.

**Planting** • Take a hoe from the stand and gather a stick. Select **6**, face open, dry soil and press **C**. Planting takes three seconds. Leave 3 m between trees. A stick represents a birch cutting in this trial. Growth takes ten days of simulation including rest. Changing the preview hour does not advance growth. The camp keeps up to 64 planting records. A mature birch joins the tree simulation at a saved tick. Use this build to reopen a camp after planting because older builds cannot read the new planting action.

**Snow** • Select snow with the up and down arrows while paused. The weather panel shows depth underfoot. Fresh snow slows walking. Boots compress it and the rake (**7**, **LMB**) clears a patch and pushes up a rim. Warm weather melts the layer. The snow surface follows the player, with full depth within 3 m tapering to the original terrain at 4 m. Undisturbed depth is capped at 24 cm. The latest 32 marks last until the snow melts or new marks replace them.

**Open work** • A lodged tree releases when its holder falls. Its other releases, carrying or crafting the stand and full Wildlife remain open. Rope bends round standing trees, with no separate simulation for each strand.

**Aaron’s calls** • Keep May with a winter light preview above 60° latitude (**P**, **K**), or start those places in winter? Keep 1–2 berries per bush every five days and one root every ten days after your playtest?

**Timber checkpoint** • [Earlier logs](file:///D:/WorldForge/logs/timber-1213) cover the original 51 field tests at `ee6671e` and the [failed post run](file:///D:/WorldForge/logs/timber-1213/post/frame.json). Bracing uses FieldRules.haul_brace 8 and braced_pace 0.48. This is game tuning.

**Post regression fixed** • At `f5cbfaa` the selected board follows the top of the same stack. In the [final post run](file:///D:/WorldForge/logs/timber-field-1213-r1/post-final/frame.json) board 14 reached the shoulder. The player placed it upright, removed it with the axe and reloaded all 18 pieces. The horizontal beam stayed in place across a reload. The 31 kg stack travelled 3.13 m in four seconds and the 730 kg oak travelled 0.61 m in eight seconds.

**Earlier first-night verification** • [Local logs](file:///D:/WorldForge/logs/integration-1213). Guarded single-worker windows-runtime builds of BobbinMill and camp_probe. Under `scripts/worldforge`, `check_survival.py <holme|africa|alps> day <out>`, Holme book and rack routes, `check_tree_contact.py <out>`, `check_expedition.py --game`, `check_camp.py` and `check_visit.py D:\WorldForge\logs\integration-1213\visits` passed. Keep the pre-v2 fixture in `visits`. Guard selftest and audit passed before and after. The day script moves the actor between sites and uses live key handlers. It cannot judge unaided navigation. The captures predate the final tree-contact pass. Checkpoints `bc7a352`, `ea3b177`, `3148c8a`, `25fa696`, `2b08c6e`, `05fcb77`, `6356d3b`. EXE SHA-256 `eddb70515a5b0cf71581321a1caab9d82b84b5c6d9d4c5a6e867416d8233bed1`.

## Timber, planting and snow checks

The guarded Windows builds of BobbinMill, forge_tests and camp_probe used one worker and the 4 GiB floor. All [55 field tests](file:///D:/WorldForge/logs/timber-field-1213-r1/final-field.log) passed. The tree contact, expedition, camp, visit, Holme book and nine timber routes below passed in disposable worlds. The visit used a copy of the original fixture. The guard self-test and all five audit checks passed before and after. BobbinMill.exe SHA-256 `9915f9de945b995f7f993df02e536311dae562ccc4d8ea75237f6f4abfc2b931`.

The birch kept its position through a reload. A second planting inside the spacing limit left the stick count unchanged. The field tests cover growth timing. Felling a ten-day-old planted birch still needs a live playtest. In the snow run, 10.6 cm of snow raised the player by 10.1 cm. Raking cleared the tool contact point. A partial thaw kept the marks, then a full thaw cleared them and restored the original ground height.

**Reviewed captures** • [Map](file:///D:/WorldForge/logs/timber-field-1213-r1/map-final/map.png) · [Rope](file:///D:/WorldForge/logs/timber-field-1213-r1/rope-final/rope.png) · [Foliage](file:///D:/WorldForge/logs/timber-field-1213-r1/crown-final/crown.png) · [Birch on return](file:///D:/WorldForge/logs/timber-field-1213-r1/plant-final/birch.png) · [Raked snow](file:///D:/WorldForge/logs/timber-field-1213-r1/snow-final/snow.png)

## Repeat the checks

Use the existing WorldForge worktree on `worldforge/main`. Run guard self-test and audit separately before and after work. Use the unchanged guard, one job and one worker at a time, with the 4 GiB floor. Run `scripts/worldforge/check_timber.py <fresh-folder> <route>` for each of `build`, `beam`, `work`, `haul`, `map`, `rope`, `foliage`, `plant` and `snow`. All landings must be disposable. Leave the original pre-v2 fixture, v1, player saves, existing worlds, geo_worker, Manchester and Castlefield untouched. Keep logs and assets out of Git. No downloads or asset publishing. Push verified checkpoints fast-forward only and verify the remote.

Keep one owner per stem, no Settle while lodged, the 65 cm quarter-log pack limit, the circular recipe grid and the optional book.
