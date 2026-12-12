# Survival state | units, rules and a save proposal

**Status: prototype, headless.** `engine/forge/gameplay/Survival.*` is linked by `forge_tests` and `map_probe` only. Nothing is saved. D-32 covers trees, wood and huts, so saving health, needs, time or food needs Aaron's approval first. Camp v1 is unchanged.

## Units

| Value | Unit | Notes |
| --- | --- | --- |
| Meters | milli-points, 0 to 100,000 | 100 is best for all four. Hunger 100 means well fed. Show `Meter::shown()`, which rounds up, so 0 appears only at zero. |
| Rates | milli-points per game hour | Exact integers. 216,000,000 internal units to a point, so no rounding drift. |
| Time | 60 Hz ticks, 30 game seconds per real second | A 48-minute day, the same as the live `Game::clock_rate`. One game hour is 7,200 ticks. |
| Date | Gregorian calendar, provisional start 1 May of year 1, 08:00 | `day` is the HUD's "Day 4". The landing day is 1. It changes at midnight, not 24 hours after landing. |
| Temperature | tenths of a degree C | Invented from a seed. Not a forecast, and not the climate of the pin. |
| Bearings | degrees clockwise from north | Minus the camera yaw. Minimap x is right and y is down, in map radii. |

## Provisional rates, points per game hour

| Effort | Hunger | Thirst | Energy |
| --- | ---: | ---: | ---: |
| Rest | −1.5 | −2.5 | +12 |
| Still | −2 | −3.5 | +4 |
| Walk | −3 | −5 | −1.5 |
| Run | −6 | −10 | −20 |
| Work | −6 | −9 | −12 |

Health falls by 2 an hour at zero hunger and 5 at zero thirst, added together. It recovers by 1.5 an hour, or 5 at rest, while hunger and thirst are both at least 40. Rest gives no energy at zero hunger or thirst. These are my test values. None has been playtested.

## Using an item

A use has a request number, takes time, and spends one unit at completion together with its effect. An accepted number is never accepted again, also after a cancel or a restart. A cancel on the completing tick wins. If the store refuses the spend, there is no effect. The library defines no food, drink or bandage. Those exist in the test fixtures only.

## Decisions for Aaron

1. What happens at zero health. The prototype reports `collapsed` and leaves the rest open.
2. Whether time passes while the game is closed. The prototype assumes it does not.
3. The start date, the day length and the rates above.
4. Whether cold and rain should affect health. They do not yet.

## Save proposal, not implemented

1. Add a new versioned store beside `camp-v1.sqlite`, or a camp v2 with an explicit migration. Never add new operations to camp v1, because the current reader rejects what it does not know.
2. Save `Survival::State` (tick, elapsed time, four levels, last request, active use) with a format version and a hash of the rules, consumables, climate and seed. Refuse a mismatch instead of reinterpreting it. `restore()` already rejects out-of-range and inconsistent states.
3. Commit the spent unit, its request number and the resulting state in one transaction. Saving them apart could duplicate or lose food after a crash.
4. Write the state at each completed use, at shutdown and at most every 30 real seconds. A crash then loses at most 30 seconds of hunger, and never an item.
5. Derive the clock and weather from the saved elapsed time and seed. Do not store them.
