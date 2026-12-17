# Free World technical handoff, 2026-12-14 night

**Superseded by `FREE_WORLD_HANDOFF_2026-12-15.md`.** Kept for history.

Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`, branch `worldforge/main`, HEAD 620ad33. Nothing is committed or pushed. All work is uncommitted: do not reset or clean.
Evidence: `D:/WorldForge/logs/opus-1412a`. `before/` holds the tree as it was when this session began, `app-before-bow-g/` a copy of `engine/app` before the bow went in.
Follows `CLAUDE_OPUS_FREE_WORLD_HANDOFF_2026-12-14.md`. Character work has its own note: `HANDOFF_CHARACTERS_AND_ARCHER_2026-12-14.md`.

## Two agents share this folder
Who owns which files is in the character note. Only one build or game run at a time. `run.ps1` waits until no other guard.py, ninja, cl, link or game process runs, but it cannot stop the other side from starting beside it.

## How to run
`powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag N -Steps "build:BobbinMill:forge_tests:runtime_tests,field,runtime,range,timber:x,script:check_x.py[:arg],selftest,audit"`
New tag each time, the last one used is at the end of this file. It stops at the first failing step. Owner's limits: the whole machine never over 89% CPU or memory, 4 GiB free for the guard.

## Done and checked in game
- Bow and arrows (`Archery.*`, `BowArt.hpp`, `ExpeditionBow.cpp`, journal tags Loose 84, Lodge 85, Gather 86; next free tag 87): from the rack (F), slot 7, hold the left button to draw, release to shoot, right button to let down, E takes an arrow back. `check_bow.py OUT shoot`: no arrow leaves when let down or drawn too little, six shots at a tree, arrows still there after a reload, one picked up. `check_bow.py OUT hunt`: a deer hit at 16 m. Models are made in code, so no third-party asset is used.
- Horse lead: never inside a trunk, no jumps, goes round a tree (`check_wound.py OUT lead`).
- Hauling rope round a tree: holds the player at its full length and stays wound.
- Earlier: rope look, timber joints, 29 animal species (holme and alps), pack and chest.

## Fixed on 15 December (Claude, after Codex's character overhaul)
- Hauling rope twitch: passes in game (`script-check_wound-haul102`): never slips, 6 mm deep at most, fastest 12.7 m/s, which is the player's own pace. Two causes: (1) a forced reposition of the player (ground snap) counted as the rope moving 150 m/s; `RopeBody::laid` now marks a frame where an end jumped further than it could move, and the rope is laid afresh there; native test "put somewhere else". (2) A rope gripping its tree paid out more length whenever the load pushed it; it no longer pays out while gripping (`grip_>0`).
- Arrows missing the bear: an animal that is not drawn has no posed body, and arrows met only a ball of its radius around its middle. A bear is 1.9 m long. The stand-in is now its trunk, nose to tail (`arrowMeets`). Animals that are drawn were always met limb by limb. The test op `bow animal` aims where the animal will be and at the stand-in's height. `check_bow.py OUT hunt` passes: deer at 16 m, bear at 12.5 m (tag 107).
- `archerReport` lists animals within 40 m: posed or not, limbs, centre, reach.
- Archer anchor: the drawing hand anchored at the throat inside the collar. It now anchors at the jaw, the arrow at mouth height (`poseArcher` high +9.5 cm, 3 cm forward). The elbow pole was nearly along the arm and flipped up when the hand moved; it now points out to the side.
- Sky ring: low over the horizon the clouds broke into horizontal stripes, day and night (`gap99.png`). 24 fixed steps through a layer many kilometres long at grazing angles; now up to 64 steps of at most 110 m (`CloudSky`). Check `script-check_vista-alps111`.
- Rain: treetops no longer look frosted (`views-rain108/rain-d3d11.png`).
- Memory warning: shown only when the whole machine has under 11% of its memory free (under 1.75 GB on this 16 GB machine). The game itself uses about 0.92 GB with the distant land on (vista run 99). If it shows, other programs are using the memory.

## Known issues
- A saw cut begun on a loose log disappears when the log is built in. Keeping it would break the replay of old saves.
- Central Africa has one native species among the 29.
- A window that loses focus runs at 15 frames a second on purpose (`main.cpp` line 876). A test picture taken while another window has focus shows 67 ms frames: not a performance fault (vista run 99, south).

## Partly checked
- Distant land (`Vista.*`, 16 km): mountains stand on the horizon by day and by night above the Alps, seen from 40 m up (`script-check_vista-alps99`: noon, east, south, west, night, night-east, dusk). 60 frames a second, about 920 MiB private.

## Written, not checked in game
- Combat: a blow lands 10 ticks after the swing starts, staggers the animal, plays a sound; a red arc shows where a hit came from.
- Cutting built timber (Sever 82, Hew 83): rules tests pass, `check_sever.py` has never run.
- Settlements every 10 to 15 minutes: rules test passes, never walked.
- `check_fauna.py` for rockies, carolina, india, japan, cerrado, africa.

## Not started
Roofs, floors and neighbour snapping in game; doors, gates, hinges and latches; water and riverbanks; ecosystem; frame spikes and the exit when VS Code opens.

## Where it stands, 2026-12-15
Codex overhauled the characters on 14 to 15 December (PalmRig, procedural archer, wardrobe and people materials; see the character note). Claude has the folder again. Runner: `run.ps1` also takes `views:NAME` now (check_expedition_views with `--out`). Tags 97 to 114 used; next free tag is 115.
Aaron runs `D:\WorldForge\Free World Wardrobe.cmd` himself, with the game closed. Agents do not run the full install.

## To run on the final build
range, timber drive/aimed/joints/slats/lash, check_lead, check_rope, check_joinery, check_tree_contact, check_pet, check_stream, check_stock_pointer, check_wildlife, selftest, audit, an old save, DX12 beside DX11, and the hashes of FreeWorld.exe and BobbinMill.exe.
The rake gave its place on the belt to the bow. Tests that need it use `camp slot rake`.
