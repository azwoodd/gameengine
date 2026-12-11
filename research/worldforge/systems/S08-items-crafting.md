# S8 — Gathering, items, inventory, crafting, tools

Status: Proposed (concise; expanded before M4/M7).

- **Player experience:** fell trees for logs, cut fibre from bracken, pick stones; carry them; craft tools and building materials; better tools work faster.
- **First demo:** M4 greybox: logs, sticks, fibre, stone; axe and knife. M7: crafting recipes, tool tiers. **Later:** production chains, workshops.
- **Data model:** item definitions as data (JSON: id, name, mass, stack size, tags, era); recipes as data; inventories on the player record and on entities (S6). Harvest yields defined per species/object type in S3 tables. Era-specific items live in era bundles (A10).
- **Algorithms:** simple deterministic yields (optionally seeded by site ID); timed actions; tool tier multipliers.
- **Integration:** new `engine/forge/gameplay/Items.*`; UI via existing ImGui for the greybox; interaction via `Game`/`Character`.
- **Persistence:** inventories and dropped items as S6 records.
- **Budget:** negligible CPU; dropped items capped per tile.
- **Tests:** item/recipe schema validation; yield determinism; inventory save/restart equality; recipe graph has no unreachable items.
- **Manual assets:** item icons (owner or simple generated icons for greybox), tool meshes (owner).
- **Dependencies:** S6, S3, S7.
- **Risks:** UI design effort → greybox UI first; owner decides final UX.
- **Out of scope:** economy, durability systems unless approved.
