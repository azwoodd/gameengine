# V1.2 brief — summary (user's development brief, 2026-11-30)

Authoritative direction for V1.2, condensed for the next agent:

- Preserve V1.1; targeted, evidence-backed changes only; no engine replacement; verify licences.
- Windows fixes found on the PC must be integrated (see `WINDOWS_CORRECTIONS.md`).
- Gameplay defects found in real play (see `GAMEPLAY_DEFECTS.md`): vehicle duplication/glitching, easy
  rollover and instability, wheel/body misalignment, driver through the roof, driving through water,
  trapped in vehicle in water; swimming backwards.
- Architecture: **WorldBuilder (Blender) authors the world and assets and is the source of truth**;
  **Bobbin Mill is the runtime**; the offline compiler + revision store is the bridge. Engine must not
  decide how permanent buildings/roads/terrain are built. Castlefield stays as a regression fixture only.
- Phases (dependency order): A stabilisation → B WorldBuilder authoring/publishing workflow + separate
  Blender-authored test world → C functional vehicle template + custom vehicle models → D standard
  humanoid rig + external characters + animation clips → E motion-capture research/prototype →
  F rendering quality. Prefer complete vertical slices over partial features.
- Resource policy: one heavy job, ≤ 2 build workers, guard limits unchanged, single-worker option.
- Do not modify TerrainFlow or AssetForge. Do not claim Windows/GPU/interactive testing not performed.
- Deliverables: V1.2 branch with milestone commits, status docs, Windows correction register, gameplay
  defect register, test evidence with PASS/PARTIAL/BLOCKED/NOT RUN, build/launch and WorldBuilder setup
  instructions, continuation brief, and Engine_V1.2.zip / WorldBuilder_V1.2.zip if verifiable.
