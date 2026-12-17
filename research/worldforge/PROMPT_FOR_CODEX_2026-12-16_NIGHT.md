Free World is yours again while Claude's weekly usage recovers. Worktree:
C:\Users\Work\.codex\worktrees\worldforge\gameengine

Read research/worldforge/HANDOFF_FOR_CODEX_2026-12-16_NIGHT.md first (sections A to H hold the detail
for every item below), then the beta spec D:/Downloads/Free_World_Ayse_Engine_Final_Alpha_to_Beta_Master_Specification.md
sections F, I5.1 to I5.4 and I10. Build 324 is playable and tested (163 field tests, 557 runtime
checks, check_bucket and check_fire pass at tag 326). Next free tag is 327.

GOAL: get Free World to beta properly. Work in the order below. The hardest, foundational systems
come first, because everything later builds on them. Pair each hard system with the small fixes listed
beside it: do the small fixes first, as warm-ups in the same files, so Aaron sees playable improvements
early while the big work lands. The easier, self-contained work comes last.

STAGE 1: hard foundations, each with its quick wins

1. Real water (hardest, and it unlocks the most). Build the local shallow-water grid the spec describes
   (I5.1, I5.3: depth and flux on the current ground, wet and dry fronts, one authoritative water query
   that buckets, rivers, fire dousing and drinking all read; build it in the I10 order and pass its
   tests). Then make buckets truly move water (I5.4): take a finite volume from a source, put the same
   volume on the ground or into other water, so pours wet the ground, pool, run downhill, soak in, and
   enough pours make a pool. Fix the river gaps as part of this.
   Quick wins first (handoff E, G):
   - keep the bucket in his hands while scooping and pouring (today it jumps to a floating spot in front
     of the feet);
   - add one general support query so a bucket or anything else set down rests on planks, logs and
     built surfaces instead of sinking into them.

2. One general rope-and-load system (handoff A, H.6). The hoist becomes a craftable fixture the player
   places on anything solid enough (tree, beam, wall, post); its drum visibly winds the rope; rope ties
   to any tieable thing (logs, a bucket's handle, more later) and the other end to the hoist; cranking
   lifts it. Generalise today's log-only slung loads (Fixtures.cpp belay and take_line). Place hoists,
   pulley blocks and torch holders with one build-mode preview on the real surface hit (turn, nudge,
   green or red, LMB to fix), saved exactly, coming down when the host goes.
   Quick wins first (handoff H.3, H.4):
   - torches and pulley blocks sink into trees and round cabin logs: sit them on the real surface;
   - pin the torch flame's base to the burning head so only the top trails.

3. Terrain editing (handoff F, beta spec F, systems/S02-runtime-terrain.md). A shovel digs and fills
   soil, the pickaxe cuts rock. The real terrain shape, collision and level of detail change, the
   removed material becomes items you can carry, and every edit updates the water grid, so a ditch
   diverts a stream and a hole becomes a pond. Fix the SetHeights clamp first. Leave caves and tunnels
   (bounded local voxels or signed-distance fields, not a voxel world) until digging and water work
   together.
   Quick win first: when Aaron's game is next stopped by the guard, read the new "memory:" lines in
   its log and say whether the game grows near water or the machine ran short.

STAGE 2: medium systems built on stage 1

   Start stage 2 with this: animal-against-animal chases (handoff I). White wolves, deer and hares
   still run at "hyper speed" when chasing each other: the 15 December pacing only applied when a
   person was involved, so predator and prey both sprint flat out the whole chase. Measure fox–hare
   and wolf–deer chases first, then give each animal its own real gaits, with sprinting limited by
   breath. The outcome follows from speed and stamina: a slower hare is caught, dies, lies as a
   carcass like a player's kill, and the hunter eats it. Smooth the choppy turns too.
   Alongside it, a quick fix (handoff J): walking up a steep slope or the roof pitch, a knee can still
   bend backwards. Reproduce it from the side on steep slopes, extend the runtime knee test to cover
   them, then apply or rework the prepared foot-placement patch named in the handoff.

4. Rope burns (handoff D): fire catches rope, burns along it, and a burned-through rope disappears and
   lets go of what it held (lashings, ladders, hoist lines, tows). Saved through reload.
5. Player-built climbable ladders (handoff B): rope with log, split-log or plank rungs, and rigid
   ladders. The hoist can raise and lower them, and whether one can be climbed is judged generally from
   what was built (rung spacing, strength, top secured), not from one fixed ladder.
6. Every visible part real (handoff H.1). Camp plans stay as the easy way to build, but every
   component a structure shows (door leaf, shutters, hinges, bolts, latches, window frames, roof boards,
   winch parts, ladder rungs and more later) must also be a real item, made with effort from in-game
   materials by crafting or on the saw bench, then carried and fitted by hand. A structure built from
   those parts must work like the blueprint one, and the blueprint must use up the same parts or
   materials. Build it as one general parts system, not code per part.
7. Cloth as a real sheet (handoff L): lay it out, drape it, pick it up by a corner or edge and move it,
   tie rope anywhere along its edges to trees, beams or logs, and peg it to the ground, so players can
   make their own tents, awnings and covers as well as using the plans. It settles under gravity and
   wind, sheds rain, gives shelter where it really covers, can burn, and comes down when a fixing goes.
   Build it on the rope-and-load system from stage 1.
8. Smoke meets the world (handoff H.5): it gathers under roofs, spreads along them and leaves through
   openings, without passing through walls, roofs or trees.

STAGE 3: easier, self-contained work

9. Fall damage by impact speed: none for short drops, injury for medium ones, death for high ones,
   softened by deep water, saved through reload.
10. Sitting on logs, stumps, benches and steps, either way round, when the height suits (0.3 to 0.6 m).
11. A tipped bucket stays on its side through a save.
12. Hold to keep working the ground (handoff K): hold the button and walk to lay a path, clear weeds,
    till or rake patch after patch at the tool's real pace, each patch still its own saved order.
13. Then the rest of research/worldforge/BETA_WORK_BOARD_2026-12-16.md. The M2 Niagara visual pilot
    still needs Aaron's go-ahead before it starts.

HOW TO WORK
- Before changing anything, measure and reproduce it. Build each feature as a general system that
  queries the world, not one item at a time, so later content works by itself.
- One item at a time, with a done check: engine tests, the runtime suite, an in-game scripted check with
  rendered stills that you actually look at, and a save and reload. Then update the handoff with the
  tested result, the evidence tag and what is left, and only then move on. Keep the game playable after
  every item.
- When an item is too big for one pass, land a playable slice of it and record exactly where it stands.
- Keep Aaron's resource guard and the 89% whole-machine ceiling: one guarded heavy job at a time,
  single-worker compiles, disposable test worlds, original assets and saves untouched. Never reset,
  clean, commit or push.

The folder is free for Codex.
