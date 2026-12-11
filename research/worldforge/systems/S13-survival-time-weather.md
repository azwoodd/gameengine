# S13 — Survival stats, time, weather

Status: Proposed (concise). The **world clock** part is needed in M4; the rest in M7.

- **Player experience:** day and night, weather that matters (rain, cold), hunger, thirst, rest and health.
- **First demo:** M4: one authoritative game clock (game time, time-scale setting). M7: needs, health, simple weather states (clear, cloud, rain, fog) affecting temperature and visibility. **Later:** seasons, climate from S1 fields.
- **Data model:** clock in the save (S6 `meta`/player); needs on the player record; weather as a deterministic function of (world seed, region, game time) so it can be computed for any time without simulation.
- **Integration:** existing lighting (`Lighting` sun, wetness, volumetric clouds: Confirmed in `Renderer.hpp`) driven by clock and weather.
- **Tests:** clock persistence; weather determinism; needs decay curves.
- **Manual assets:** none beyond UI.
- **Dependencies:** S6, S16. Feeds S7, S11, S12.
- **Out of scope:** physically simulated weather.
