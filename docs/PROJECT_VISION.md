# Project vision

A walking route should lead out of a fictional warehouse, along a real towpath and into a car across a streamed cell boundary. Designers extend the world one neighbouring 250 m tile at a time. This route ties publishing, streaming and gameplay to a single acceptance scene.

## Research basis

The following design notes come from physical page 2 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

The project is an independent open-world game engine and a Blender-first world development suite, designed
to make a recognisable British city playable at real geographical scale. The inspiration is the freedom and
seamless transitions of GTA, not a clone of Rockstar's code, file formats, assets or graphical fidelity. The engine
must run independently of Unreal, Unity and Godot. Its own runtime, world architecture, streaming, collections,
interiors, gameplay and compiler are the core intellectual property; focused open-source libraries are welcome.

Established requirements
• Start in Manchester: Castlefield or the docks, with Castlefield Basin preferred for the first test. Expand
  towards Cornbrook, Pomona Docks and Salford Quays. London is a future candidate, not a concurrent
  production commitment.
• Preserve 1:1 distances and a geographically consistent world. Generate terrain, roads, buildings and scenery
  from lawful data; edit and improve the results manually in Blender. Select a real-world origin and expand one
  chunk at a time.
• Use an independently installable Blender add-on. Publish directly to the engine; automate LODs, DDS
  conversion, collision, validation, placement and streamable packages. No repeated manual file conversion or
  position calculation.
• YMAP-inspired collections of props and MLO-inspired interiors with rooms and portals. Own open-world
  asset schemas, shared instances, incremental publishing and rollback.
• Support walking, running, climbing, swimming, cars, motorcycles, bicycles, boats, planes and helicopters over
  the long term. Prefer seamless transitions and convincing physical behaviour over AAA graphics.
• Target affordable gaming PCs: GTX 1660 / RTX 3050 class; 8 GB minimum RAM, 16 GB recommended. The
  development machine (Ryzen 7 5800X, RTX 3070 8 GB, 16 GB RAM, Windows) should have substantial
  headroom. Avoid mandatory ray tracing.
• Never rewrite functioning systems without a documented need; do not alter working TerrainFlow or
  AssetForge. Separate projects, stable interfaces and regression tests.

Development and handoff
Research first; consolidate a detailed prompt and specifications; use a new GPT chat to prepare a starter
repository ZIP; provide that ZIP and a comprehensive implementation prompt to Claude Code. Claude may use
bounded subagents, or work sequentially if needed. Deliver an installable Blender add-on ZIP and an engine ZIP,
then test Version 1 locally. This report is the portable source of project context, not a claim that code exists.

Evidence conventions
USER REQUIREMENT = explicit direction. RESEARCH FINDING = capability supported by documentation or
upstream source. PROPOSED = engineering choice requiring approval or validation. OPEN = unresolved. All
timings, frame rates, memory limits and workload estimates here are targets, not measured performance.
References are grouped at the end; source versions and licences must be pinned before implementation.
