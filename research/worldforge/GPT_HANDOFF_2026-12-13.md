# Bobbin Mill • next GPT agent • 13 December 2026

Use `C:\Users\Work\.codex\worktrees\worldforge\gameengine` on `worldforge/main`. Stay in this worktree. **Keep the local changes**, including the new `tests/forge/test_field_stack.cpp`. Check status and the last eight commits before editing. Read `CLAUDE_HANDOFF_2026-12-13.md` for the underlying systems. The older GPT integration notes predate Claude's new controls.

## Verified checkpoint

Claude's three gameplay commits end at `d58b1e1`. The final guard results are recorded in `5f94299`. Claude had 217 native passes and four Python failures detailed in his handoff. Those Python failures are unresolved.

`6d83119` fixes Aaron's B crash. I reproduced access violation 0xc0000005 carrying a 58 kg, 500 mm round. The deferred renderer retained a temporary material vector. The preview now uses persistent slots. The new rendered `check_timber.py <fresh-folder> preview` route passed pickup, B, R, cancel, reopen and rotate. I reviewed [the fixed preview and stump](file:///D:/WorldForge/logs/pickup-1213-r1/fixed-preview/preview.png). The current EXE contains this fix.

Aaron's screenshot shows the desert emergency kit. The numbers match `Expedition.cpp`'s starting pack. Desert and ice get it even on first arrival. Holme starts empty. Do not reset anyone's save.

## Resume local work first

**Start here.** GitHub and local HEAD both verified at `6d83119`. The changes below are uncommitted. The native test target built. The new punch test passed. **All eight new stacking tests failed** in [stack.log](file:///D:/WorldForge/logs/pickup-1213-r1/stack.log). The first side-by-side placement at test_field_stack.cpp line 76 returns “There is no room for it there”. Trace `Field::stack_on` through `offer` and `clear_strip` first. Check strip clearance against the intended neighbour, especially the extra 20 mm width and tapered logs. This is a lead, not a confirmed cause. Re-run `--filter field_stack_` before the full suite. The game EXE has only the verified preview fix on top of Claude's work. The local app changes have not been compiled. Guard self-test and all five audit checks passed before and after this pass.

1. The working tree changes bare hands from eight to 48 valid hits per tree. Axes still take eight. The HUD counts punches. Each group of six earns one durable contact. Partial groups are per tree and reset on reload. Existing limbing, splitting and crosscutting require tools. Verify actual empty hands and axe routes.
2. Claude's three drafts are **already applied** with adjustments. Do not run the patch scripts again. A carried log or plank aimed at a nearby pile should offer E to stack with a cyan preview. Looking away should give ordinary placement. B remains structural placement. Check a six-log pile, slope, support removal and a returned board. Inspect the cost of computing a preview per tick on large piles.
3. Build `BobbinMill forge_tests camp_probe` with preset `windows-runtime`, one worker. Run the full native suite, `check_expedition.py --game`, `check_tree_contact.py`, and fresh timber routes `preview`, `hands`, `build`, `beam`, `lash` and `camp`. The new continuous camp route is unverified. Debug its actual observations before trusting the draft assumptions. Review rendered captures. The local gameplay changes need a new application build and verification before committing or pushing.
4. Then resume the visual pass. Prioritise stroke-synchronised saw and axe motion, rope hand movement driven by tension with matching knot position, bark scale and continuity, cut surfaces and high-contrast guides. Review piles, carrying, stump clearance and terrain transitions in real gameplay. Keep timber physical.

Use only disposable worlds. Run guard self-test and audit before and after. Guard builds and tests one at a time, one worker, 4 GiB free floor. No downloads or asset publishing. Leave player saves, v1, existing worlds, geo_worker, Manchester, Castlefield and untracked build.log untouched. Keep assets and logs out of Git. Preserve saved action numbers, the 65 cm pack limit, one owner per stem, no Settle while lodged, the circular grid and optional book. Push tested checkpoints fast-forward only and verify the remote.

Current run logs are under `D:\WorldForge\logs\pickup-1213-r1`.
