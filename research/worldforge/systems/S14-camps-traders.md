# S14 — Camps and traders

Status: Proposed (concise; expanded before M7).

- **Player experience:** a few camps with traders who buy and sell basic goods.
- **First demo (M7):** 1–2 fixed trader NPCs with simple inventories; prices react to supply. **Later:** NPC settlements, economy simulation with LOD (baseline ARCHITECTURE §12 hooks).
- **Data model:** camp entities (L3 template), trader inventories and price state as S6 records; NPC state computable from schedules at any time t.
- **Integration:** `engine/forge/gameplay/Trade.*`; existing character and animation for NPCs; Lua scripting (`engine/script/*`) for simple dialogue.
- **Tests:** trade transactions persist; price bounds; inventory conservation.
- **Manual assets:** camp props, trader character variant (owner).
- **Dependencies:** S8, S6, S15.
- **Out of scope:** agent-based economy, factions.
