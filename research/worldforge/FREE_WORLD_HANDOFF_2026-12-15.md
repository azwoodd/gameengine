# Free World technical handoff, 2026-12-15 (coding continuation)

**16 December update. Read [HANDOFF_NIAGARA_2026-12-16.md](HANDOFF_NIAGARA_2026-12-16.md) first for the current build, tests and remaining work.**

Supersedes `FREE_WORLD_HANDOFF_2026-12-14_EVENING.md` (kept for history). Character work: `HANDOFF_FOR_CHARACTER_AGENT_2026-12-15.md`.
Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`, branch `worldforge/main`, HEAD 620ad33. Nothing is committed or pushed; about 160 paths are uncommitted. Do not reset, clean, commit or push. Do not work in the Documents checkout.
Evidence: `D:/WorldForge/logs/opus-1412a`. `before/` is the tree as it was when Claude's sessions began; `app-before-bow-g/` is `engine/app` before the bow.
Aaron runs `D:\WorldForge\Free World Wardrobe.cmd` himself, with the game closed. Agents do not run the full install.

**Current state (15 December, late evening): playable build tag 221 (game 223) with Aaron's saw bench; next free evidence tag 224; journal `Do` tags unchanged (next free 89); item 137 is the torch.** Read §0 of `HANDOFF_GPT_CHARACTER_MOTION_2026-12-15.md` and `PERF_AND_FEEL_2026-12-15.md` §5 first.

## Rules that still hold
Owner's limits: the whole machine never over 89% CPU or memory. All builds and game runs go through `scripts/guard.py` (4 GiB free, one heavy job at a time, single-worker compile); never change or bypass it. Disposable test worlds only; real saves in `D:/WorldForge/worlds` are only ever copied. Fresh evidence folders, new tag every run. Do not close Aaron's other programs. Trailer work stays paused. Wolves and bears stay dangerous. Timebox a feature: once the asked-for part works, one simple fix for leftovers, then park it and write it down.

## How to run
`powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag N -Steps "build:BobbinMill:forge_tests:runtime_tests,field,runtime,range,timber:x,script:check_x.py[:arg...],views:[--backend:d3d12:]NAME...,selftest,audit"`
Or `bash D:/WorldForge/logs/opus-1412a/go.sh N "STEPS"`, which writes `outN.txt`. Arguments split on `:` and `,`, so a path with a drive letter cannot be passed; `check_oldsave.py` takes world names for this reason. The runner waits for other guard, ninja, cl, link or game processes, but cannot stop another agent starting beside it. Tags up to 199 are used (as of 17:50); the next free tag is 200. Playable build: tag 198 (see `PERF_AND_FEEL_2026-12-15.md` §4).
Journal `Do` tags (`FieldState.hpp`): Sever 82, Hew 83, Loose 84, Lodge 85, Gather 86, Refill 87, SupplyTimber 88; next free 89. Never reuse a tag, because old saves must replay.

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

## Later on 15 December (Claude, after this note was first written)
Aaron reported glitchy sound, a game that did not feel smooth, and nails that should drive themselves home.
- **Sound** (`Expedition.cpp` ~1529-1580): the expedition sound is now made on SDL's own device thread at 24 kHz, in a callback that runs whenever the device wants more. The game thread changes sound state only while holding the stream's lock (`Hold`), which is the same lock the device thread holds while asking for samples, as confirmed in SDL's source. Before, the game thread fed the stream itself; the likely cause (inferred, not measured) is that a long frame (alt-tab, building, loading) left the stream short. The log says "Expedition audio open at 24 kHz, made on the device thread". Built in tags 138, 150 and 153. The rendered runs 139, 151, 154 and 156 exited cleanly. Aaron has not yet listened to it in play.
- **Frame pacing** (`main.cpp` ~875-890, `Renderer.cpp` Present): with vsync on and the window focused, the game no longer also sleeps to 60 Hz; the two fought, and a frame now and then missed a refresh (judder). It presents every Nth refresh (`sync_interval` = refresh ÷ 57, so 1 to 4), which keeps frames evenly spaced on fast displays. A window behind others, minimised or paused still sleeps as before.
- **Slow-frame log** (`main.cpp`): a frame whose own work takes over 40 ms is logged, at most one line a second, to find the frame spikes on Aaron's list.
- **Nails** (`Expedition.hpp:412`, `ExpeditionJoinery.cpp:205`): a nail started as before, then struck again, is driven home blow by blow without holding the button, while the view stays on it. Holding still drives it too. Checked by `timber drive`, tag 152 (exit 0).
- **Survival clothing and rucksack:** built from sewing patterns, then judged "terrible" by Aaron and **parked**. `D:/WorldForge/assets/wardrobe-v1/survival.json` was renamed to `survival.json.parked`, so the game shows only Codex's looks again (tag 178: all 9 PASS, a new traveller in Codex's default navy shirt and brown trousers). The engine kept two safe fixes from that work: garment textures load by their real file extension, with a fallback to the tailored cut if one cannot load (`People.inl`), and up to 8 garments. Details for Codex are in `HANDOFF_FOR_CHARACTER_AGENT_2026-12-15.md`.
- **New direction from Aaron (about 04:00):** Claude builds only non-visual systems from now on; anything on screen is Codex's. Following Aaron's brief "Character Realism, Animation Library, Performance Capture and Gameplay Integration", Claude built the motion collector and processing tools. Nothing of it is switched on in the game. Status: `AYSE_CHARACTER_MOTION_STATUS.md`.
  - By 09:30: a motion library of 1,359 clips (647 machine_pass) from ACCAD, 100STYLE, CMU (126 survival takes) and Rocketbox (FBX read by guarded headless Blender), plus a motion-matching feature database. All clips meet the engine loader's rules.
  - One engine-side change, a test only: `tests/native/runtime_tests.cpp` gained "library clips (Ayse motion library)", which loads a package of library clips through `CharacterAnimator::load_package` when `AYSE_MOTION_PACKAGE` is set, and is skipped otherwise. `runtime_tests` rebuilt (tag 180): 810 checks, 0 failures. Tag 181 (13:47) reran it on the version 4 starter package for GPT (`motion-package-181`): 810 checks, 0 failures, worst joint 1.35 mm. The game itself was not rebuilt and no game code changed.
  - Afternoon: processing version 4 (foot lock keeps the captured height; a new knee-roll check) and a handoff to GPT for the character and motion work: `HANDOFF_GPT_CHARACTER_MOTION_2026-12-15.md`.
- **Movement realism (Claude, 15 December afternoon; full detail in `MOVEMENT_REALISM_2026-12-15.md`):**
  - **Player:** walk 1.4 m/s (was 1.8); Shift is a 3.1 m/s jog (was a 5.4 m/s run); a new 6.0 m/s sprint (double-tap and hold Shift, or L3; about 18 s of breath). It has momentum and grip-limited turns; slope (Tobler), pack weight (no sprint over 20 kg, no jog over 32 kg) and exhaustion slow it. Files: `Character.{hpp,cpp}`, `Input.{hpp,cpp}`, `Expedition.cpp`, `Game.cpp`, `main.cpp`.
  - **Animals:** every species has a real walk, trot, run and sprint, plus acceleration, grip and hip height (`Species.{hpp,cpp}`, `Wildlife.{hpp,cpp}`). The leg cycle follows hip height (Alexander); before, bears' legs turned over 1.5× too fast. A jog counts as running to animals (2.4 m/s). A badly hurt animal cannot sprint; hunters and bears still sprint to close.
  - **Motion library version 5:** knee hinge per performer, foot contacts by ankle or ball, footstep events, root tracks, one-stride loops. 1,111 clips pass every machine check (916 before), but 183 of them are ACCAD Male1/Male2 with the neck and head rolled about 82° (found at tag 191, present in version 4 too), so usable is 928. Package 190 is not recommended; 181 stays. Package 190 is new; 181 is kept.
  - **Tests:** a runtime test "character gaits" and a forge test `field_species_gaits_and_leg_rate_match_their_size`. Two wildlife tests were re-read: a wounded deer now cannot sprint, and the ripple test's walker walks at 1.4 m/s.
  - **Tag 190 (guarded rebuild, exit 0 in 361 s):** field 144, surv 18, archery 15 passed, all with 0 failed; runtime 846 checks, 0 failures; in-game hunt, gather and reload `check_wildlife` PASS ("deer, meat, farm, soil, path and chest persisted").
  - `check_fauna` was stopped by the guard: the whole machine reached 93.9% CPU against the 89% ceiling. The machine was idle (2%) afterwards.
  - **Tag 191**, retried: `check_fauna` PASS (13 Holme species placed, seen, moving and struck); `check_player_motion` PASS (matched captures). The frames were inspected.
- The last game build is tag 190 (`build190.log`, exit 0).

## Known issues
- Africa, India, South America, Australia and Antarctica have few or no native animals: see "Animals by region" below. Needs models and species rows (`Species.cpp`, lands are lat/lon boxes).
- A saw cut begun on a loose log disappears when the log is built in; keeping it would break old saves.
- A game window without focus runs at 15 frames a second on purpose (`main.cpp` ~876). Pictures taken while Aaron uses the machine show 67 ms frames; this is not a fault.
- By day a few faint cloud bands remain right at the horizon in some views. If Aaron still sees a ring, a fixed per-pixel start offset in `CloudSky` is the next step; it is deterministic, not temporal.
- A pale winding line on the ground at night, seen from above (night-east), is most likely a stream catching the sky. Not checked.
- For Codex: first-person saw arm extends oddly; first-person axe shows under the arm and clips the body; hairline.

## Not done yet (priority order, Aaron's list)
0. Creative mode, asked for by Aaron on 15 December so he can test building without running out. Update: another agent has since added journal actions `Refill` (87) and `SupplyTimber` (88) with more admin options; check what they cover before building anything below. Today the admin page (P) has H heal, N fly, arrow keys for hour and weather, W wardrobe; there is no way to get materials. Suggested design, replay-safe: a new journal action (next free `Do` tag 87, e.g. Grant) that puts a stack of any item into the pack, offered on the admin page as "fill pack" (nails, rope, pegs, tools, boards, cut stock). Because it is journalled, old saves and replays stay correct; do not skip costs in the rules, or a save made in creative play would replay wrongly. Optionally also a per-world "creative" flag in the world's config that refills a stack when it runs out, done through the same Grant action. Add a forge test (grant, spend, reload) and an in-game check.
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

## Reported by Aaron in play, 15 December (not looked into; screenshots were in chat)
- A large feather- or fibre-like blob shows on the player's back and on a tree trunk where arrows stick. Probably arrow fletchings drawn at the wrong size or place (BowArt.hpp `arrow`, `drawArrows`, quiver arrows). Check first.
- Arrows land to the right of the aim point. See `Expedition::shoot` (from = eye+side*.05, aim through `lens`) and the third-person shoulder offset.
- No hit feedback when an arrow strikes an animal (damage does land): add a flinch, blood or sound and a HUD mark.
- (Withdrawn: the wrong-item prompt was the build menu still being open.)
