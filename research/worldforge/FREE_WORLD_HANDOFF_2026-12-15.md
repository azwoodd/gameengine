# Free World technical handoff, 2026-12-15 (coding continuation)

Supersedes `FREE_WORLD_HANDOFF_2026-12-14_EVENING.md` (kept for history). Character work: `HANDOFF_FOR_CHARACTER_AGENT_2026-12-15.md`.
Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`, branch `worldforge/main`, HEAD 620ad33. Nothing is committed or pushed; about 160 paths are uncommitted. Do not reset, clean, commit or push. Do not work in the Documents checkout.
Evidence: `D:/WorldForge/logs/opus-1412a`. `before/` is the tree as it was when Claude's sessions began; `app-before-bow-g/` is `engine/app` before the bow.
Aaron runs `D:\WorldForge\Free World Wardrobe.cmd` himself, with the game closed. Agents do not run the full install.

## Rules that still hold
Owner's limits: the whole machine never over 89% CPU or memory. All builds and game runs go through `scripts/guard.py` (4 GiB free, one heavy job at a time, single-worker compile); never change or bypass it. Disposable test worlds only; real saves in `D:/WorldForge/worlds` are only ever copied. Fresh evidence folders, new tag every run. Do not close Aaron's other programs. Trailer work stays paused. Wolves and bears stay dangerous. Timebox a feature: once the asked-for part works, one simple fix for leftovers, then park it and write it down.

## How to run
`powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag N -Steps "build:BobbinMill:forge_tests:runtime_tests,field,runtime,range,timber:x,script:check_x.py[:arg...],views:[--backend:d3d12:]NAME...,selftest,audit"`
Or `bash D:/WorldForge/logs/opus-1412a/go.sh N "STEPS"`, which writes `outN.txt`. Arguments split on `:` and `,`, so a path with a drive letter cannot be passed; `check_oldsave.py` takes world names for this reason. The runner waits for other guard, ninja, cl, link or game processes, but cannot stop another agent starting beside it. Tags up to 137 are used; the next free tag is 138.
Journal `Do` tags: Sever 82, Hew 83, Loose 84, Lodge 85, Gather 86; next free 87. Never reuse a tag, because old saves must replay.

## Fixed and checked in game on 15 December
- Hauling rope twitch (`RopeBody.hpp`): `laid` lays the rope afresh when an end jumps further than it could move (a ground snap counted as 150 m/s). A rope that grips its tree no longer pays out length when the load pushes it. `check_wound.py OUT haul` passes: never slips, 6 mm deep at most (tag 102). Native test "put somewhere else".
- Arrows missing the bear (`arrowMeets`): an undrawn animal is met by a stand-in trunk as long as its body, no longer by a ball. Test op `bow animal` leads a moving animal. `check_bow.py OUT hunt` passes: deer at 16 m, bear at 12.5 m (tag 107). `archerReport` lists nearby targets.
- Drawing the bow forces first person; the view returns once the bow is lowered (`Archer::sighting`). Checked in `check_bow.py OUT shoot` (tag 116: all 12 drawn samples in first person, third person after).
- No cold breath in first person (ExpeditionArt.cpp).
- Archer anchor at the jaw, not the throat; drawing elbow no longer flips over the head (Codex's `poseArcher`, two numbers; details in the character note).
- Sky "cracked egg shell": low over the horizon, clouds broke into horizontal stripes (24 fixed ray-march steps over kilometres). `CloudSky` now takes up to 64 steps of at most 110 m. The night is clean and the day nearly so (`gap99.png` before, `gap111.png` after, `script-check_vista-alps111`). Night with this fix: GPU 5.8 ms against 5.0 ms (+0.8 ms).
- Rain: treetops are no longer frosted (`views-rain108`).
- Memory warning: fires only when the whole machine has under 11% free; the game uses about 0.92 GB. Unchanged, now understood.
- `check_sever.py` (cutting built timber) passed on its first ever run (tag 112).
- `check_fauna.py` moved worlds (rockies, carolina, india, japan, cerrado) never loaded: the world file names its nature manifest by digest. Fixed in the script. Rockies passes with 18 species (tag 117); Africa passes (tag 114).
- New `check_oldsave.py OUT NAME...`: copies real worlds into a disposable folder, replays their saves, and checks the originals are unchanged.

## Known issues
- Africa, India, South America, Australia and Antarctica have few or no native animals: see "Animals by region" below. Needs models and species rows (`Species.cpp`, lands are lat/lon boxes).
- A saw cut begun on a loose log disappears when the log is built in; keeping it would break old saves.
- A game window without focus runs at 15 frames a second on purpose (`main.cpp` ~876). Pictures taken while Aaron uses the machine show 67 ms frames; this is not a fault.
- By day a few faint cloud bands remain right at the horizon in some views. If Aaron still sees a ring, a fixed per-pixel start offset in `CloudSky` is the next step; it is deterministic, not temporal.
- A pale winding line on the ground at night, seen from above (night-east), is most likely a stream catching the sky. Not checked.
- For Codex: first-person saw arm extends oddly; first-person axe shows under the arm and clips the body; hairline.

## Not done yet (priority order, Aaron's list)
0. Creative mode, asked for by Aaron on 15 December so he can test building without running out. Today the admin page (P) has H heal, N fly, arrow keys for hour and weather, W wardrobe; there is no way to get materials. Suggested design, replay-safe: a new journal action (next free `Do` tag 87, e.g. Grant) that puts a stack of any item into the pack, offered on the admin page as "fill pack" (nails, rope, pegs, tools, boards, cut stock). Because it is journalled, old saves and replays stay correct; do not skip costs in the rules, or a save made in creative play would replay wrongly. Optionally also a per-world "creative" flag in the world's config that refills a stack when it runs out, done through the same Grant action. Add a forge test (grant, spend, reload) and an in-game check.
1. Construction job 3: roofs, floors, neighbour snapping, weight transfer, in game.
2. Construction job 5: doors, gates, hinges, latches. No prefabs; built from parts.
3. Horse lead extras.
4. Water and riverbanks: keep the water material; reference `D:\WorldForge\logs\resume-1412b\stream12\banks.png`.
5. Ecosystem, more species per region.
6. Frame spikes, and the abrupt exit when VS Code opens.
7. Walk settlement spacing (10 to 15 minutes apart) in game; combat feedback in game (written, never seen).

## Animals by region (from `Species.cpp`, 34 species; heights also limit some)
Britain and the Alps: red and roe deer, red fox, black wolf and wolf, wild horse, brown bear, wild boar, badger, otter, hedgehog, brown hare (plus mountain hare in Britain). Scandinavia: as Europe, plus moose, minus boar. Siberia: red fox, brown bear, moose, grey wolf, mountain hare. China and Mongolia: red deer, red fox, wild horse, brown bear, sika deer, boar, grey wolf. Hokkaido: red fox, brown bear, sika, boar, grey wolf. India: chital, boar, honey badger. Arctic and Greenland: arctic wolf. Alaska: 12, including grizzly, black bear, moose, porcupine, snowshoe hare. Rockies: 18. US East: 12, including red wolf. US Southwest: 13, including kit fox. Mexico: 5. Amazon: none. Cerrado: maned wolf. Patagonia: wild horse. Africa: honey badger and bat-eared fox. Australia and Antarctica: none.

## Final regression (tags 118 to 137, on the final build, 2026-12-15)
FreeWorld.exe and BobbinMill.exe in `build/windows-runtime/engine`, built 00:57, both sha256 `7736734b3b6555d3e3a2717282a09d2728694b20eb4e9bd0225370b678803257`. The game is built from the current sources and playable.
Passed: build, forge_tests (141), field, runtime; range; timber drive, aimed, joints, slats, lash; check_rope; check_joinery; check_tree_contact; check_stock_pointer; check_wildlife; check_oldsave (Aarons Alps save, 24 pieces, and Lancashire save, 56 pieces, replay with no fault, originals unchanged); DX12 beside DX11 (landing and rain, mean pixel difference about 2 of 255); selftest; audit. Earlier today: check_wound lead and haul, check_bow shoot and hunt, check_sever, check_fauna rockies and africa, check_vista alps.
**Failed, for the next agent** (logs in the evidence folder):
- `check_lead.py` (tag 125), step "far": the player is moved 5.4 m from a led horse to show a horse out of reach is not hitched, but the lead (3.6 m, let go when stretched 1.6 m past that, `followLead` in ExpeditionField.cpp ~703) is pulled out of the hand first, so `led` is 0. The lead uses `RopeLine`, not the `RopeBody` changed today. The assertion message "a horse out of reach was hitched" is misleading; nothing was hitched. Probably the test should stand about 4 m away (beyond the 3.4 m hitch reach, inside the lead). Not changed.
- `check_pet.py` (tag 129): `StopIteration` at line 21; no fallen animal fits the pet's hunt (`hunt["fallen"]`). Not looked into. Arrows and the bear stand-in changed today; check whether a fallen animal's fields changed.
- `check_stream.py holme` (tag 130): the `camp stream` op fails at noon. Possibly the wrong place for this check (another agent's earlier run used a different pin; see `D:\WorldForge\logs\resume-1412b\stream12`). Not looked into.
