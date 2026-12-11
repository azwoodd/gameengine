# S11 — Farming

Status: Proposed (concise; expanded before M7).

- **Player experience:** clear and plough a field, plant, tend and harvest; soil quality matters.
- **First demo (M7):** one field entity, 2–3 crops, growth as a function of game time and soil/climate fields. **Later:** livestock, irrigation, seasons, workers.
- **Data model:** field entity (polygon on cleared land, soil value sampled from S1 fields), plantings with planted_at; crop definitions as data.
- **Algorithm:** analytic growth stage from elapsed game time × modifiers (soil, weather from S13); no per-frame simulation; crop visuals as instanced cards (S4).
- **Integration:** `engine/forge/gameplay/Farming.*`; S7 clearing kind "ploughed".
- **Persistence:** field entity, plantings.
- **Tests:** accelerated-time growth curve; save/restart; crops cannot be planted on uncleared ground.
- **Manual assets:** crop cards per growth stage (owner approves).
- **Dependencies:** S7, S8, S13, S6.
- **Out of scope:** economy, crop disease.
