# Bobbin Mill | next session, 13 December 2026

## Prompt to pick up

Continue development of the original Bobbin Mill survival game in C:/Users/Work/.codex/worktrees/worldforge/gameengine on worldforge/main. Read this file and [camp controls](CAMP_BETA_2026-12-13.md) first. The beta budget has at most two more sessions after this camp pass. Prioritise a playable wildlife survival loop, then seeded camps with chests, paths and small farms. Keep working changes and saves intact. Leave a concise handoff and real test results.

The owner wants animals from D:/Downloads/animals. I confirmed GLBs including black-wolf, deer, axis-deer, cottontail-rabbit, black-bear, foxes and birds. Wildlife and procedural settlements are NEXT, unimplemented in this pass. Check actual rigs, clips, units and budgets before importing. Inspect ExpeditionField.cpp wildlife(), Expedition.hpp fauna, scripts/worldforge/field_pack.py and existing hind/fox first. Start with wolves and a prey species. Spawn in bounded habitat-appropriate groups within a configurable radius outside immediate view, pack versus solitary by species. Use stable IDs and group home ranges. Model hunger, rest, wandering, fleeing, stalking, pursuit, escape, feeding and scavenging. Let animals consume actual forage, crops and carcasses, including a dead character where the death system supports it. Avoid depleting a player's first supplies on spawn. Test pack coordination, survival danger, player defence using the existing axe/knife game actions, one meat yield per kill, cooking at a real fire and eating. Preserve tree, timber and gathering controls. Save persistent deaths, consumption and loot to avoid duplicates on reload. Start small, cap active animals, and test the whole loop.

Then add original seeded camp clearings, occasional groups of small buildings, paths and planted plots with loot in persistent chests. Reuse the SitePlan, CampStructure and stock, path/soil and terrain checks. Keep spawn, trees, water, player structures and existing landings safe. Give generated locations stable IDs and persist looted state so re-entry does not refill. Budget for regression and playtesting.

## Local state

HEAD 620ad33 plus uncommitted previous-agent and current changes, including NEW untracked source files. Run git status -sb. Do not clean/reset. No commit or push this session. The Documents checkout was empty. Existing build.log is unrelated. Older GPT_TO_GPT_2026-12-13.md is historical context, including its old publication language. No player saves used for testing. Launch scripts/worldforge/play_survival.cmd, Holme Wood. Rebuilt build/windows-runtime/engine/BobbinMill.exe.

This pass added K tent/cabin/chest plans, 15 degree wheel rotation, 10 cm arrows, F staged construction and transfers, nails or cord in B, R precise loose placement, N tracking, more forage, real ore depletion, collision and short-round launch fixes. Tent cloth is staged. Timber is consumed whole with surplus counted to the site. Nails have a simplified recipe. Other ores are collectable. See engine/forge/gameplay/Camp.cpp, FieldState.cpp (journal IDs 42–49, preserve old layout), Field.cpp, Haul.cpp, Items.cpp, engine/app/ExpeditionCamp.cpp and Expedition*.cpp. Existing art in D:/WorldForge/assets/field-v1. New D:/WorldForge/assets/camp-v1 loads 77 meshes from 20 owner ZIPs. scripts/worldforge/camp_import.py runs in headless Blender 4.2, camp_pack.py separates welded components, SKM1 per variant with shared atlases. Do not commit generated binary packs.

## Verification

D:/WorldForge/logs/camps-1213-b holds all reports. allfinal.log 235 passed, field4.log 96 passed after naming cleanup. app4 and app5 built, latter adjusts ember brightness. campEnd stacking, lash, haul and reload passed. treeEnd actual lodged tree and release passed. tentEnd/return.png shows pegged tent on reload. homestead1/clearing.png shows finished cabin, open door and chest after reload. homestead1 passed cut, 30 degree rotation, 10 cm shift, fixed preview while stepping aside, release within 2 mm, refit, store, retrieve, mine iron and reload. ringEnd passed fire and meals. 

**First remaining check** is scripts/worldforge/check_homestead.py with a fresh output directory. I added closed/open walk-through assertions after homestead1. homestead2 failed before spawn at 15 virtual seconds, so changed both new walks to the normal 360 second warmup. This last change still needs running. Check closed.json and enter.json final.position. No known door toggle failure. Test on disposable worlds only.

Run one guarded job at a time from the active worktree, one worker with existing memory floor. See older handoff for MSVC 18 x64 environment and windows-runtime commands. PowerShell example

```powershell
$py='C:/Users/Work/AppData/Local/Python/pythoncore-3.14-64/python.exe'
$out='D:/WorldForge/logs/door-'+(Get-Date -Format yyyyMMddHHmmss)
& $py -B scripts/guard_selftest.py
& $py -B scripts/guard_audit.py
& $py -B scripts/guard.py --timeout 900 --cpu-percent 60 --memory-mib 4096 -- $py -B scripts/worldforge/check_homestead.py $out --render
```

Keep guard unchanged. Check each result before proceeding. Other useful scripts are check_camps.py, check_timber.py, check_tree_contact.py and check_survival.py. End with guard self-test and audit.
