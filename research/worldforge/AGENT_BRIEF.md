# Agent brief: the new game and its world technology

You are picking up a new game project built on **BobbinMill**, Aaron Wood's own C++ open-world engine.
Your first job is **planning, not building**. Read this file fully, then the other three files in this folder.

## 1. The game (Aaron's vision, 2026-12-11)

These are Aaron's ideas, summarised. Nothing below is final except where it says "decided".

- **Premise:** the player lives in a world **overrun by vegetation**. They clear land, grow food, gather materials, hunt, survive, build, fight in PvE and perhaps trade with NPCs.
- **Inspirations:**
  - Minecraft: freedom, building, survival;
  - Cities: Skylines: drawing roads and infrastructure, settlements developing;
  - Far Cry 5 and Ghost Recon Wildlands: procedural natural world, open-world feel;
  - Red Dead Redemption: immersion;
  - Anno and Transport Fever: production and transport, long term.
- **Example content Aaron gave:**
  - a starting area with some buildings, some cleared land and essentials;
  - camps and ruins overgrown with vegetation that players clear and repair;
  - an overgrown railway track that players clear, then build a rail cart to travel faster.
- **Geography:** Earth's natural landscape (real elevation, rivers, lakes, coastlines) **without real civilisation**: no real towns, roads or buildings are imported. Entirely fictional seeds must also be possible. The long-term ambition is a whole traversable planet. That is an architectural direction, **not** an implementation task.
- **Era:**
  - undecided; fictional, inspired by early industrialisation through about the 1920s–1950s;
  - the world-generation architecture must not hard-code an era;
  - eras are data (asset kits, recipes, tech rules); implement only one.
- **The player builds the world:**
  - claim land; lay tracks and upgrade them to roads; junctions, bridges, railways;
  - reshape terrain within limits;
  - design unique buildings (footprint, floors, rooms, entrances, windows, roof, materials), extend and demolish them;
  - farms, workshops, settlements.

  All changes persist across streaming and saves. Players are **not** limited to a few predefined buildings or fixed slots.
- **Construction:** players can build by hand, hire workers, or plan strategically, all from the **same** building definitions and construction stages. There is no nail-by-nail simulation.
- **Later, a living civilisation:** NPC economy, settlement growth, simulation level of detail. **Don't build it yet**, but don't design anything that prevents it.
- **Look:**
  - beautiful, believable nature;
  - grounded, perhaps slightly stylised;
  - not GTA VI fidelity;
  - Aaron approves visual quality; an AI screenshot check is **never** enough to call something finished.
- **How it gets made:**
  - Aaron is a solo developer with a limited AI plan (Claude and GPT, rate-limited);
  - world generation does the bulk;
  - Blender is for manual assets and edits;
  - a CodeWalker-like editor (BobbinMill **Studio**, already exists) is for editing the starting world;
  - procedural systems adapt around those manual changes.

**Interpretation (Proposed, needs Aaron's confirmation):**
- "Overrun by vegetation", ruins and an overgrown railway suggest an earlier, roughly industrial-era civilisation that has gone, with nature having taken the land back.
- That gives cheap, believable procedural "civilisation": ruins and remnants, where decay hides imperfection.
- It also gives the core verbs: **clear, gather, repair, build, travel**.
- The lore is Aaron's to decide.

**The key technical insight:**
- Almost every player verb (felling, clearing, farming, building, repairing, clearing track) **changes a generated world and must persist**.
- So persistent editing of generated content is the foundation, and the vegetation system is the game's identity.
- Plan those two first.

## 2. What already exists (details in ENGINE_AUDIT.md)

**The engine (Confirmed):**
- C++ with SDL3, Dear ImGui, Diligent (D3D11 and D3D12), Jolt Physics 5.6 (double precision) and ozz-animation.
- Streams 125 m cells from immutable, offline-compiled **revisions**.
- Has a character, a drivable vehicle, traffic and pedestrians on authored roads, interiors, water and saves.
- Has a Studio editor with gizmos and scripted UI tests.

**Offline tools (Confirmed):**
- `geo_worker`: Python; deterministic geographic world generation with versioned recipes and stable IDs.
- `assetc`: compiler and content-addressed revision store.
- A Blender add-on called WorldBuilder that publishes.

**Previous project (paused):** a 1:1 Greater Manchester / Castlefield world. **That work is paused by Aaron's decision; don't continue it.** The new game must not use Manchester for testing or for its visual direction.

## 3. Rules you must follow

**Protected; never modify:**
- the original V1.4 checkout `C:\Users\Work\Documents\Codex\2026-12-01\can\BobbinMill-V1.4` (it has Aaron's uncommitted edits);
- the original Castlefield Blender project, the Castlefield published world, and `Castlefield_Cleanup.blend@`;
- the copied Castlefield review scene's ~356 unpublished LAG material changes: never "Publish All", never revert them;
- every Manchester world under `C:\Users\Work\Documents\Codex\2026-12-09\referenced-chatgpt-conversation-this-is-an\work\` (`Greater-Manchester-V15-*`, `Castlefield-V15-Test`) and the launch kit in `...\outputs\BobbinMill-Tonight`.

**Repository:**
- `github.com/azwoodd/gameengine`. Current development worktree: `C:\Users\Work\.codex\worktrees\bobbinmill-v15\gameengine`, branch `bobbinmill/v1.5`.
- Don't reset, clean or overwrite that worktree. `D:\Projects\Aarons Brain\Projects\gameengine` holds only older clones.
- When Aaron approves the first implementation milestone, create a **new branch and git worktree** from `bobbinmill/v1.5` (proposed name `worldforge/main`), and use **separate world directories** (for example `...\work\WorldForge-<region>`).
- Fast-forward pushes only; never rewrite history.

**Machine resources (Aaron uses the PC while you work):**
- The machine is a Ryzen 7 5800X with 16 GB RAM and an RTX 3070. Whole-machine CPU and RAM must stay **below 89%**.
- Run every heavy job (builds, generation, publishing, engine test runs) through `scripts/guard.py`: one job at a time, 1 build worker, at least 4 GiB free RAM, 60% job CPU cap.
- The guard caps a job at 3600 s by design. Don't raise it; make long jobs resumable.
- Never run anything heavy beside a guarded job: a side probe once pushed the machine to 92% and the guard killed the main job.
- Builds need the x64 Visual Studio shell (`scripts/windows/Enter-DevShell.ps1`). Tests: `python -B -m unittest discover -s tests -v`; build: `scripts/build.ps1`. See the repo's `CLAUDE.md`.

**Licences (Confirmed, see RESEARCH.md):**
- **LAG:**
  - the Blender road add-on used for Castlefield is a *Personal Edition* licence: personal and non-commercial work only, with commercial production and redistribution reserved;
  - the game must not ship LAG code or LAG-generated content without written terms;
  - reimplement road geometry from first principles (geo_worker already has our own road and grading code).
- **FABDEM** (bare-earth DEM) is CC BY-NC-SA, non-commercial. Don't use it for the game.
- **Shadertoy** code defaults to CC BY-NC-SA 3.0. Implement from published descriptions; don't copy code.
- **Downloads:** ask Aaron first, with file name, source and size. Never download global datasets wholesale.
- **New dependencies:** justify each and review its licence.

**Engineering:**
- **Don't rewrite working systems; extend them.** The offline revision pipeline stays for authored hero content, and the runtime world layer goes beside it (see ARCHITECTURE.md).
- Keep DX11 and DX12 working. The target is GTX 1660 / RTX 3050 at 1080p, 60 fps. No ray tracing as a baseline: the 1660 has no RT cores.
- Test-first for code. Measure; never assume performance.

**Aaron's vault (`D:\Projects\Aarons Brain\AGENTS.md`):**
- Establish the source of truth before claiming anything.
- Label facts Confirmed, Inferred, Proposed, Superseded or Unknown.
- Never invent metrics or results.
- Record significant decisions in `01 Registries\Decision Register.md` (the next ID after `DEC-2026-0011`). Use ISO dates.

## 4. Working on a small AI budget

- **One milestone at a time.** Each has a short written plan, tests first, measurable acceptance checks, and a **handoff note** so that Claude or GPT can resume cold.
- **Keep a ledger** per milestone: steps done, commits, decisions taken and why.
- **Prefer cheap, automatic verification:**
  - unit tests;
  - determinism hashes;
  - metric scripts;
  - the existing Studio automation and screenshot routes.

  Avoid long interactive sessions.
- **Read narrowly.** ENGINE_AUDIT.md lists exactly which files matter.
- **Ask Aaron only** for decisions that change what gets built, and batch visual approvals.
- **When budget runs low,** stop at a clean commit and write the handoff before anything else.

## 5. Your first job: the planning phase

Produce these, and get Aaron's agreement, **before any engine change**:

1. `research/worldforge/MASTER_PLAN.md` (Aaron may also want a PDF export), containing:
   - the agreed vision and first-demo scope;
   - architecture decisions (from ARCHITECTURE.md §15);
   - milestones with acceptance criteria;
   - the manual asset list and who makes each item;
   - risks;
   - an estimated AI-session budget per milestone.
2. `research/worldforge/systems/Sxx-<name>.md`, one per system in §6, using this template:
   - purpose and what the player experiences;
   - first-demo scope vs later;
   - **data model**: authoritative records vs derived, regenerable caches;
   - algorithms, with references;
   - integration points (exact files and modules);
   - persistence: what is saved, IDs, migration;
   - performance budget;
   - tests and **measurable** acceptance criteria;
   - manual assets and who makes them;
   - dependencies on other systems;
   - risks;
   - explicitly out of scope.
3. Settle the decisions in §8 with Aaron, one question at a time, each with your recommendation.
4. Propose the **first isolated implementation milestone** (we suggest M1 below) and wait for approval.

## 6. Systems to plan

| ID | System | Key questions the plan must answer |
|---|---|---|
| S1 | Region data pipeline (`geo_worker` extension) | Which datasets (RESEARCH.md §C)? Reprojection to the region frame; "de-civilising" the DEM (reservoirs, cuttings); hydrology; tile formats; provenance; download budget |
| S2 | Runtime terrain | Heightfield tiles, LOD and crack-free seams, Jolt `HeightFieldShape` collision, edit operations (stamps and brushes), overhang meshes (bridges, tunnels) |
| S3 | Ecology and overgrowth generation | Ecology maps → species density rules; deterministic placement with **stable site IDs**; undergrowth; rocks; how much overgrowth |
| S4 | Nature rendering | Instanced foliage at overgrown density on a GTX 1660; LODs and impostors; wind; alpha-to-coverage; foliage shadow budget; per-cell static instance buffers |
| S5 | Terrain materials | More than 4 layers (texture arrays), rule-driven weights, macro variation, cliffs, paths worn by players |
| S6 | World state and persistence | Entity records, operation log, deltas against generated layers, tombstones, versioning and migration, crash recovery, save size limits |
| S7 | Clearing and regrowth | Clearing masks and succession over game time (grass → bramble → scrub → saplings → woodland); maintenance; individual felled trees |
| S8 | Gathering, items, inventory, crafting, tools | Item definitions as data; harvest yields from generated objects; tool tiers |
| S9 | Buildings, ruins, construction and repair | Grid-based plans, one material kit, roofs, openings, interiors, condition (ruin → repaired), construction stages, bill of materials |
| S10 | Networks: paths, roads, rail, rail cart | Node and segment graph, profiles, grade limits, terrain conforming, junctions, small bridges, overgrown-track clearing, a spline-following rail cart |
| S11 | Farming | Fields on cleared land, soil from ecology layers, crop growth as a function of time |
| S12 | Wildlife, hunting, PvE | Species from ecology layers, behaviour state machines, quadruped animation assets (**major asset risk**), population as regional numbers |
| S13 | Survival stats, time, weather | Needs, health, day and night, weather states, the effect of temperature and rain |
| S14 | Camps and traders | A few fixed trader NPCs, prices from supply, simple inventories |
| S15 | Starting-world authoring | Studio and Blender workflow for the start area; authored content as protected entities that generators respect |
| S16 | Light, atmosphere, water | Sky and ambient, aerial perspective, water for lakes and streams, the existing AO and clouds |
| S17 | Tests and tooling | Determinism and seam checks, performance capture, screenshot routes, Aaron's visual approval gates |
| S18 | Scale and planet addressing | Global cell IDs, region frames, crossing between regions. Design only until M8 |

## 7. Proposed roadmap (refine it; challenge it if research says otherwise)

Every milestone works in its own world directory, and every one keeps Castlefield and Manchester untouched.

| Milestone | Result | Acceptance (Proposed, made concrete in the plans) |
|---|---|---|
| **M0 Plan** | MASTER_PLAN and the system plans | Aaron approves |
| **M1 Ground** | A ~2×2 km real region (candidate: Loweswater, Lake District) baked from *global-resolution* data (Copernicus 30 m + hydrology) with procedural detail. Runtime heightfield terrain with collision. Walkable | Two bakes give byte-identical hashes. 0 mm edge mismatch between neighbouring tiles at the same LOD, and no visible LOD cracks. Low-pass (≥60 m) height RMSE ≤ 4 m against EA 1 m LiDAR (validation only). ≥90% of generated stream length within 30 m of mapped streams. p95 frame ≤ 16.7 ms at the 1660-class preset. Game RAM ≤ 4 GB. Aaron walks it |
| **M2 Overgrowth** | A 250×250 m reference tile: ecology maps, trees, shrubs, undergrowth, grass, rocks and materials | Aaron approves against an agreed reference-photo set. Frame budget held. Placement deterministic |
| **M3 Persistence and clearing** | World store; fell trees, clear areas, regrowth over game time; gather wood and fibre | 1,000 scripted random edits → save → restart → identical world-state hash. Crash during save recovers the last complete save. A cleared area stays cleared after unload and reload. Regrowth follows the planned timeline. A generator version bump loses no player edit |
| **M4 Ruins and building** | Building generator v1 (grid plans, one kit), ruin and repair stages, start area authored in Studio and Blender, generators respecting it | Invalid plans rejected with reasons. Every generated building is watertight with collision. Repairs persist. Authored content is never overwritten by regeneration |
| **M5 Tracks and rail** | Paths and roads drawn by the player, terrain conforming, an overgrown rail line cleared and repaired, a rail cart | Grade limits enforced. No terrain gaps at the road edge. Clearing and repairs persist. The cart runs end to end |
| **M6 Survival slice** | Needs, crafting, one farm plot, one prey and one predator species, hunting | A 30-minute scripted loop runs without errors; Aaron plays it |
| **M7 Camp and trader** | Integrated demo, the "is it fun?" session | Aaron's 30–60 minute play test, with notes recorded |
| **M8 Scale-out** | A neighbouring region added without corrupting edits; generator upgrade; crossing between two region frames | No player entity lost or moved. Seamless crossing |
| Later | NPC settlement growth, economy, simulation level of detail, more biomes and eras | — |

**Notes on the order:**
- Design S6 (persistence) during M0. IDs and edit rules shape the S2 and S3 generators, even though S6 is built in M3.
- Vegetation (M2) comes before buildings because it's the game's identity and the biggest performance risk.
- "Is it fun?" is the biggest product risk. Consider a crude, greybox gather → clear → build loop straight after M3, before investing in M4–M5 polish.

## 8. Decisions only Aaron can make (ask one at a time, with your recommendation)

1. **First region:** real Earth geography (recommended: Loweswater valley, Lake District, RESEARCH.md §D) or a fictional seed?
2. **Lore:** why the world is overgrown, and when the ruins date from (this sets the ruin kit and the rail era).
3. **Player technology in the first demo:** recommended is hand tools → timber and stone building → rail cart. No engines yet.
4. **PvE scope:** wildlife only at first (recommended) or human enemies too?
5. **Tree, plant and animal assets:** buy licensed packs, or make them? What budget? (Animals with animation are the largest asset risk.)
6. **Commercial intent:** this sets the licence policy for every dataset and asset.
7. **Save store technology:** SQLite (recommended: public domain, single file, R-tree spatial index) or custom files?
8. **Reference look:** 5–10 reference photos or places that define "beautiful" for the first tile.
9. **Confirm:** single-player only, and GTX 1660 / RTX 3050 at 1080p 60 fps as the target.
10. A working name for the game.

## 9. Don't

- Don't build a voxel world. Heightfield terrain plus explicit meshes for overhangs is enough and fits the engine.
- Don't run global erosion simulation at runtime, or download planet-scale data.
- Don't build a free-form CAD building editor. Use grid-snapped plans (see ARCHITECTURE.md).
- Don't build a full agent-based economy or GPU-driven everything before measuring the CPU baseline.
- Don't push runtime edits through the offline `assetc` revision store. It re-verifies the whole store per transaction (about 5 minutes measured), so it's unusable at play time.
- Don't call anything visual "finished" without Aaron's approval.
