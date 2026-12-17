You are taking over all Free World development from Claude, whose weekly usage has run out. That includes gameplay,
construction, visuals and animation.

Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`

Read `research/worldforge/HANDOFF_FOR_CODEX_2026-12-16_EVENING.md` first, then `research/worldforge/DEV_STATUS.md` and
`research/worldforge/BETA_WORK_BOARD_2026-12-16.md`.

The playable build is tag 297. All checks pass on it: 160 forge field tests, 557 runtime checks, and the in-game bed,
tarp, old Niagara save, fixtures on a tree and on the cabin wall, winch, fire and torch-on-horseback checks. The next
free evidence tag is 301.

Priorities, in order:

1. A creative item catalogue: choose items and set counts, beyond the fixed refill.
2. Embers from a carried torch that can set cloth, tents and dry ground alight, without burning a camp down on a walk
   through it.
3. Third-playtest leftovers:
   - heaving a log of any size by one end, and holding the raised end while walking backwards;
   - the stuck carry preview;
   - the bow arm passing through the body;
   - the snow look and deeper drifts;
   - one radial menu (`RADIAL_MENU_DESIGN_2026-12-15.md`).
4. Black bears read as lone cubs. Decide on adult size and/or sow-and-cub groups (the handoff explains why).
5. Player-built ladders, hinges and joinery.
6. Then the Niagara visual pilot (M2), only on Aaron's go-ahead.

Measure and reproduce before changing anything. Keep everything that already works.

- Use `scripts/guard.py` through `D:/WorldForge/logs/opus-1412a/run.ps1` for every build and game run: one job at a
  time, single-worker builds, below 89% CPU and memory.
- Use disposable worlds and fresh tags. Preserve all assets, saves and uncommitted work.
- Never reset, clean, commit or push.
- Inspect your own screenshots, and keep the handoff and DEV_STATUS current with tested results.
