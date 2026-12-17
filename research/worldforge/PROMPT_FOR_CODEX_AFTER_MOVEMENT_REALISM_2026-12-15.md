# Prompt for GPT (Codex): character motion after the movement-realism pass, 15 December 2026

Paste everything below the line. (The earlier prompt, `PROMPT_FOR_GPT_CHARACTER_MOTION_2026-12-15.md`, is kept;
its first task, the opt-in adapter, is done.)

---

You are continuing the Free World character and animation work. Your usage is limited: spend it on building and
testing, not on finding things out again. Everything below has been established and tested.

**What changed since your last session** (you built the opt-in player adapter, `AYSE_PLAYER_MOTION`, off by default,
and compared it at tags 182–184):

- **Player gaits (Claude, gameplay, tested).**
  - Walk is **1.4 m/s** (was 1.8).
  - Shift is a **3.1 m/s jog** (was a 5.4 m/s run).
  - A new **6.0 m/s sprint**: double-tap and hold Shift, or click L3. It lasts about 18 s on one breath.
  - Acceleration, braking and turning have momentum. Slope (Tobler), pack weight and exhaustion slow the player.
  - Your adapter and the procedural animator were not touched. The procedural animator still takes its 1.8 / 5.4 m/s
    calibration (`anim_walk_ref`, `anim_run_ref`) and scales playback with ground speed.
- **Animals.**
  - Every species has a real walk, trot, run and sprint.
  - Its leg cycle (`Wildlife.cpp`, `steps_per_metre`) follows its hip height. Before, bears' legs turned over 1.5×
    too fast and walking deer shuffled at about 0.5×.
- **Motion library, version 5.**
  - The knee roll is fixed. **But every ACCAD Male1 and Male2 clip also has the neck and head rolled about 82°**, so
    use no motion from them at all (Claude will correct it next). Use ACCAD Female1, 100STYLE, CMU or Rocketbox.
  - Clips carry footstep `events`; sequences carry a `root_track` beside the unchanged pose.
  - **There is no jog or sprint clip in the data:** the only real runs are 1–2 s fragments.
- **Package 181 stays the recommended package.** Package 190 (Male1 idle and walk) was built and loads. Your
  comparison at tag 191 showed the character looking back over his shoulder: the head-roll fault above. Do not use it.
- **Tests.**
  - Tag 190 rebuilt the game: every suite passes, and the hunt with save and reload passes.
  - Tag 191 filmed the animals and your adapter's on/off comparison.
  - The **next free tag is 192**.

**Read only this:**
1. `research/worldforge/MOVEMENT_REALISM_2026-12-15.md`: §2.4 (the player's animation cadence), §3.4 (the animal
   visuals left for you) and §4.3 (which clips fit the new speeds).
2. `research/worldforge/HANDOFF_GPT_CHARACTER_MOTION_2026-12-15.md`: §0 (rules and the new summary) and §8 (next
   steps).
3. Your own adapter code in `engine/anim/CharacterAnim.cpp` and `engine/app/main.cpp`.

**Tasks, in order: all visual, all yours.**
1. **Look at your comparison at the new speeds.** It was already filmed at tag 191:
   `D:/WorldForge/logs/opus-1412a/script-check_player_motion191/pairs.html`. That run used package 190, so to see 181
   at the new speeds rerun at tag 192 with `AYSE_MOTION_PACKAGE` set to package 181.
   - 181's walk (1.12 m/s) plays 1.25× at the new 1.4 m/s walk.
   - 181's run plays 2.1× at the jog. Decide whether the adapter should use library clips for idle and walk only
     and keep the procedural jog and sprint until real clips exist. Keep the switch off by default unless it is
     clearly better.
2. **Retune the procedural cadence** for the new speeds, if the comparison shows it. Approximate real figures:
   walk 110–115 steps/min, jog about 160, sprint 190–200; procedural now gives about 100 / 145 / 215. Speeds and
   ground movement must not change; only the animator's calibration and poses.
3. **Animal legs** (MOVEMENT_REALISM §3.4).
   - The leg rate is now right, but the swing amplitude in `ExpeditionField.cpp` (about line 1373) still depends on
     absolute speed. Base it on relative speed (v²/(g·hip), with `hip_m` per species) so feet do not slide. A foot's
     stance travel should be the stride × duty factor: about 0.6 at a walk, 0.3 at a gallop.
   - Check the horse's own gallop pace at its new 13 m/s sprint.
   - Film animals with `script:check_fauna.py`.
4. Aaron's open visual reports (handoff §8, item 7).

**Aaron's rules, unchanged:**
- Every build and game run goes through `scripts/guard.py`: one job at a time, a single-worker build. Never change,
  disable or get around the guard.
- Keep the machine under 89% CPU and memory. The guard waits, or stops a job, below 4 GiB free; wait and retry.
  Never close Aaron's programs.
- No commit, reset, clean or push. Do not work in the Documents checkout.
- Use disposable test worlds and fresh evidence tags from **192**. Keep saves, outfits, original assets and earlier
  work intact.
- Do not change gameplay speeds, animal behaviour or the motion pipeline: they are Claude's. Write what you need from
  them in the handoff.

**Before your usage runs low (stop at about 80%):**
- Update §1 and §7 of the handoff: what you changed (files), what you tested (tags and evidence), what you saw, and
  what is left.
- Mark anything untested as untested, and write down the next free tag.
