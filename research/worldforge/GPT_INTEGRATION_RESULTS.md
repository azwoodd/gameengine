# Bobbin Mill | First night • 13 December 2026

**[Start the expedition](../../scripts/worldforge/play_survival.cmd)** in this worktree. Choose Holme Wood, click to capture, press **V** for first person and follow the green bearing. Here and in Central Africa you start empty. Ice and desert camps get emergency supplies. **F** collects the optional rack tools. **P**, then **G** returns to the globe. Revisit the same pin to resume.

**E** gathers, **X** cycles adjacent targets and **N** tracks specific supplies. **I** opens the pack. **Q** puts a 3×3 grid inside the wheel. Point or scroll to an ingredient and press **E** or click to add one. Two sticks and a cord make a fire drill once you have a sharp edge. Match the quantities in any arrangement. **R** undoes, **Enter** makes, **B** opens the optional book, arrows turn pages and **C** makes the shown recipe directly. At water and fires the rim changes.

**H** lays a stone ring. **E** lights it and takes finished food. **L** adds fuel. Use the grid beside the fire to boil water or roast a root. **U** eats, **Y** drinks and **Z** rests. Cold can wake you. Feed the fire and rest again. Untreated water costs 1.5 health. At zero health the view falls, fades and offers recovery at the landing.

| Disposable landing | Water | Morning |
|---|---:|---|
| Holme Wood | 118 m | Day 2, 07:28 • 6/6 |
| Central African Republic, 5.9669, 19.2485 | 334 m | Day 2, 07:53 • 6/6 |
| Bernese Alps, 46.5982, 7.9075 | 133 m | Day 2, 07:51 • 6/6 |

Holme Wood had 54 berry bushes, 137 fibre patches, 47 stone sites and 94 stick sites within 100 m. These are game resources. Streams are inferred from terrain. Difficulty appears on arrival. It estimates supplies without proving a walkable route. Cold, weather, sun and tints vary. Forest assets are still shared. The deer and fox appeared at Holme Wood and in the Alps. Central Africa has no animals yet.

**Six reviewed captures** • [Berries](file:///D:/WorldForge/logs/integration-1213/pick-final/holme-pickups.png) · [Fire drill](file:///D:/WorldForge/logs/integration-1213/wheel-final/holme-crafting.png) · [Night fire](file:///D:/WorldForge/logs/integration-1213/night-final/holme-fire.png) · [Day 2](file:///D:/WorldForge/logs/integration-1213/morning/holme-morning.png) · [Central Africa](file:///D:/WorldForge/logs/integration-1213/africa/africa-landing.png) · [Alps](file:///D:/WorldForge/logs/integration-1213/alps/alps-landing.png)

**Camp v2** restores the pack, fires, goals, time and meters in `camp-v2.sqlite`. The game opens v1 read-only. The disposable upgrade kept the original v1 bytes and tree state. Return, interrupted writes, full queue and corruption checks passed. Damaged v2 stops loading. Tracks, animals and trial frames reset. Snow tracks expose ground visually, with no simulated depth. The SDL audio stream opened during the captures. Sound quality, polar sky and long-term balance still need playtesting.

**Timber** now deflects, catches and rests against other trunks. Removing the holder can free a lodged tree. The contact test measured 17 mm clearance after release and reload. Branches and foliage may still overlap. Q offers timber near a downed log. Building still uses bundles for the hut and temporary post-and-beam frames. Individual Field timber, ropes, the other releases, full Wildlife, hunting and glove adjustments remain open.

**Aaron’s calls** • Keep May with a winter light preview above 60° latitude (**P**, **K**), or start those places in winter? Keep 1–2 berries per bush every five days and one root every ten days after your playtest?

**Verification** • [Local logs](file:///D:/WorldForge/logs/integration-1213). Guarded single-worker windows-runtime builds of BobbinMill and camp_probe. Under `scripts/worldforge`, `check_survival.py <holme|africa|alps> day <out>`, Holme book and rack routes, `check_tree_contact.py <out>`, `check_expedition.py --game`, `check_camp.py` and `check_visit.py D:\WorldForge\logs\integration-1213\visits` passed. Keep the pre-v2 fixture in `visits`. Guard selftest and audit passed before and after. The day script moves the actor between sites and uses live key handlers. It cannot judge unaided navigation. The captures predate the final tree-contact pass. Checkpoints `bc7a352`, `ea3b177`, `3148c8a`, `25fa696`, `2b08c6e`, `05fcb77`, `6356d3b`. EXE SHA-256 `eddb70515a5b0cf71581321a1caab9d82b84b5c6d9d4c5a6e867416d8233bed1`.

## Handoff for the ORIGINAL CODEX AGENT

```text
ORIGINAL CODEX AGENT — continue Bobbin Mill in C:\Users\Work\.codex\worktrees\worldforge\gameengine on worldforge/main. Check git log -5 --oneline. Read research/worldforge/GPT_INTEGRATION_RESULTS.md and the Field interface notes. First play the guided night unaided. Next prioritize individual timber and supported construction through Q, with a single owner per stem, no duplicate credit, no Settle while lodged, and an explicit save compatibility decision before extending Camp v2. Preserve the circular recipe grid and optional book. Use disposable worlds, guard all builds and tests one at a time with one worker and the 4 GiB floor, selftest and audit before and after. Leave v1, player saves, existing worlds, geo_worker, Manchester and Castlefield untouched. No downloads or asset publishing. Keep assets and logs out of Git. Push checkpoints fast-forward only and verify the remote.
```
