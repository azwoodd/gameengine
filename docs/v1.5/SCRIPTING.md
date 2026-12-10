# Gameplay scripts (V1.5 foundation)

Put `*.lua` files in `<world>/scripts/`. They run in the game, and in Studio only while playing. **F7** reloads them.
Messages and errors go to the runtime log (lines starting `script`).

```lua
-- shop_hours.lua
local window = world.find("Window plane out")        -- readable name from WorldBuilder -> placement id, or nil

function on_hour(h)
  world.set_window_picture(window, h >= 17 and "cafe" or "office")
end

world.on_interact(window, 3, function()               -- the interact key within 3 m
  log("knock knock", world.position(window))
end)
```

| Call | Meaning |
| --- | --- |
| `world.find(name)` | placement id for a readable name (ids stay the same across publishes) |
| `world.position(id)` | x, y, z in engine metres, or nil |
| `world.set_window_picture(id, picture)` | show a window picture while running; `""` removes it; never saved |
| `world.on_interact(id, radius_m, fn)` | called when the player presses interact within reach |
| `log(...)` | write to the runtime log |
| `on_load()`, `on_update(dt)`, `on_hour(h)` | define these to be called |

## Limits (safety)
Only Lua's base, table, string and math libraries are built in: no files, processes, modules, `load` or bytecode. Each
file has its own state, 8 MB of memory and 200,000 instructions per call; 64 files of up to 256 KB. A script that
errors or overruns is switched off and the others keep running. Do not treat this as a boundary for hostile code: long
pattern matches inside `string.find` are not interrupted.

Tests: `studio_catalogue_tests` (ctest). Existing gameplay is unchanged: with no `scripts` folder nothing runs.
