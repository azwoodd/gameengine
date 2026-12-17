# Prompt for GPT (Codex): continue the character and motion work, 15 December 2026

Paste everything below the line.

---

You are continuing the Free World character and animation work from Claude. Your usage is limited, so spend it on building and testing, not on finding things out again. Everything below has already been established.

**Read only this, in this order:**
1. `research/worldforge/HANDOFF_GPT_CHARACTER_MOTION_2026-12-15.md` in the worktree `C:\Users\Work\.codex\worktrees\worldforge\gameengine`: §0 (rules), §2 (the engine), §5 (your first task, with the bone map), §6 (what the data cannot do yet) and §8 (next steps). Open §3, §4 and §7 only if a step needs them.
2. `engine/anim/CharacterAnim.cpp`: `kJoints` (line 37), `load_package` (line 386) and foot IK (around 600–650). Then `engine/app/ExpeditionField.cpp` around line 1444, where the player's 17 joints are read.

Do not re-read the original brief, re-audit the project, or run the collector's downloads or processing again. The library in `D:\Downloads\AyseMotionLibrary` (1,359 clips, 916 passing every machine check) is built, machine-checked against the engine's clip loader and ready.

**First task: one increment, playable and reversible.**
1. Build a load-time adapter from the library's 23-bone `bobbin_humanoid_v1` clips to the game's 17 joints (map in handoff §5), behind a switch that is **off by default**. Keep the current procedural animator as the fallback.
2. Idle, walk and run only. Jump, fall, land, swim, wade, climb-out and seated stay procedural.
3. Start from the ready package `D:/WorldForge/logs/opus-1412a/motion-package-181` (`picks.json` names the clips). It was verified loading through the engine's own loader: `runtime_tests` at tag 181, ozz within 1.35 mm of the expected joint positions in `golden_fk.json`. None of its clips has the knee-roll fault. The three clips:
   - **idle:** ACCAD Female1 "stand", a 3-second sequence, not a loop (passes every check);
   - **walk:** ACCAD Female1 forward walk loop, 1.12 m/s (passes every check);
   - **run:** 100STYLE neutral forward run loop, 1.47 m/s. Flagged for one thing only: the loop's two ends differ slightly (0.17 against a 0.15 limit), so look for a hitch where it repeats. No neutral forward run passes outright.

**Test once, then compare:**
1. One guarded build, then `runtime_tests`. Expect 810 checks and 0 failures (tag 181), plus any you add.
2. In game, on a disposable world, with the same camera and light, switch off then on. Film standing, walking, running, turning and stopping as screenshot pairs.
3. Check:
   - feet on the ground (foot IK);
   - hand grips and tool poses (`PalmRig.hpp`) and the bow pose (`poseArcher`);
   - clothing on top;
   - the gait speed matching the ground speed (clips carry `root_speed_mps`).
4. Fix only what that comparison shows. If it is worse than the procedural animation, leave the switch off, write down why, and stop there.

**How to save usage:**
- Make all the edits for a change, then build once. Each guarded build costs minutes and may wait for memory.
- Read logs with `Select-String`, or the last lines only, never whole files.
- To choose other clips, run a short script over `catalogue/clips.json` (`qa_status`, `kind`, `category`, `tags`, `qa.flags`). Do not browse folders.
- Do not use leg motion from ACCAD Male1/Male2 or any Rocketbox clip (thighs rolled, not yet corrected; standing clips cannot be measured, so they are not flagged but carry the same roll). ACCAD Female1, 100STYLE and CMU are fine. Never use a 100STYLE style clip (old, limp, crouched, and so on) as a default.
- Leave pipeline fixes to Claude: the knee-roll correction, footstep and contact events, and root extraction. Write what you need from them in the handoff instead of building them.

**Aaron's rules, unchanged:**
- Every build and game run goes through `scripts/guard.py`: one job at a time, a single-worker build. Never change, disable or get around the guard.
- Keep the machine under 89% CPU and memory. The guard waits, or stops a job, below 4 GiB free; wait and retry. Never close Aaron's programs.
- No commit, reset, clean or push. Do not work in the Documents checkout.
- Use disposable test worlds and fresh evidence tags, starting at **182** (`run.ps1` refuses to overwrite a tag).
- Keep saves, outfits, original assets and your own earlier character work intact.

**Before your usage runs low (stop at about 80%):**
- Update §1 and §7 of the handoff: what you changed (files), what you tested (tags and evidence paths), what you saw, and what is left.
- Mark anything untested as untested, and write down the next free tag.
