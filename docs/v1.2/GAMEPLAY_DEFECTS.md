# Bobbin Mill V1.2 — gameplay defect register

Source: native Windows play-testing of V1.1 on the development PC (D3D11 and D3D12, RTX 3070). Each defect
was traced to a root cause in code or data, fixed with a targeted change, and covered by a regression test
that **fails on the V1.1 behaviour** (a reproducer) and passes now. Evidence: Linux container, headless
physics and route runs (`docs/evidence/v1.2/`). **Nothing here has been re-checked visually on Windows yet**;
each entry lists the interactive check still needed.

Status: PASS = fixed, regression test passes in the container; PARTIAL = fixed in the container, the
visual or interactive part is still to be confirmed on Windows; OPEN = not fixed.

| ID | Observed on Windows | Root cause (found in V1.1 code/data) | Fix | Regression evidence | Status |
|---|---|---|---|---|---|
| V01 | Vehicle geometry duplicated / glitching while moving; wheels misaligned with the body | `Game::render` drew the body **interpolated** between physics ticks but the wheels at the **current** tick (`GetWheelWorldTransform`). At 176 FPS against 60 Hz physics, the wheels jumped ahead of the body by up to one tick (0.33 m at 72 km/h) between ticks, so they appeared detached or doubled | Wheels are drawn as `wheel_local (GetWheelLocalTransform) × interpolated body`, so they are rigidly attached to the drawn body | `runtime_tests` "vehicle geometry + render transforms": local×body equals Jolt's world wheel transform (error 8e-8) while driving and steering | PARTIAL (visual confirmation on Windows) |
| V02 | Driver glitching / lagging relative to the car | The driver was placed at the seat **before** the physics step (fixed tick runs before `physics.step`), so the drawn driver lagged the car by one tick, and the drawn character stayed upright (yaw only) when the car pitched or rolled | The seated character is drawn from the interpolated vehicle transform (full rotation) plus the seat offset; the logical position is updated after `store_previous()` | Same test (seated character in vehicle frame) | PARTIAL (visual) |
| V03 | Car tips over too easily; unstable after tipping | (a) Geometry: centre of mass 0.70 m above the tyre contact patch with 0.78 m half-track → static stability factor 1.11 below the tyres' peak lateral grip (1.32), i.e. the car rolled before it slid; body floated 0.55 m above the ground. (b) Jolt `mMaxPitchRollAngle` = 60° then **held** the car at exactly 60° (uprightness 0.49 in the reproducer) — on its side, or hanging over a canal edge. (c) No recovery. (d) Spawn sampled one ground point; a lower body clipped the towpath edge | New hatchback data: origin on the ground, body 0.18–1.48 m, CoM 0.55 m, track 1.52 m (SSF 1.38 > grip 1.2), wheels in arches. Anti-roll bars data-driven, default 2500 N/m (Jolt's impulse-based bar is unstable above ~6000 N/m: it flipped the car at spawn on a 5° slope — measured, capped at 5000). Pitch/roll limit now data-driven, default off. `R` / gamepad Back recovers an overturned car (wheel spin and engine RPM reset). Spawn height from the highest ground under every wheel and body corner | `runtime_tests` "vehicle stability": full-lock turn at 36 and 53 km/h with full throttle — V1.1 rolls to the limit (0.49) at 1.2–1.6 g; V1.2 holds 1.00 at its 1.21 g grip limit. "vehicle slope spawn" 5/10/15° settle upright. "vehicle recovery": on its side → upright within 0.05 m, drives again | PARTIAL (handling feel needs play-testing) |
| V04 | Seated character protrudes through the roof | Seat 0.95 m in a body whose roof was 1.25 m, with a 0.78 m seated torso and head; placeholder body boxes ignored the wheel positions | Seat moved to a real hip point (0.52 m); seated pose with thighs forward and shins to the pedals; placeholder body generated from the definition (`placeholder_body_boxes`) inside the collision box with wheel arches | "vehicle geometry": every seated body part inside the cabin box (head 1.43 m below roof panel 1.44 m; feet above the underbody); body boxes clear of the wheels; V1.1 seat puts the head through the roof (reproducer) | PARTIAL (visual) |
| V05 | Vehicles can drive through water | No vehicle–water interaction existed | `Vehicle::apply_water` every tick for every vehicle: box-volume buoyancy acting above the CoM (righting), immersion-scaled drag and angular damping, engine floods and stalls when water reaches `wading_depth` (data-driven) | "vehicle water + exits": into 1 m deep water at speed — V1.1 travels 91.5 m, V1.2 2.9 m, floods, stays upright. Route `castlefield_exit_blocked`: car driven off the towpath floods | PASS (container) |
| V06 | Player trapped in a vehicle in water (all exits "unsafe") | Exit validation rejected every marker over water and offered no alternative | Dry exits still preferred; if none, `find_water_exit` places the player as a swimmer at swim height beside an exit marker or above the roof, only on a free capsule. On dry land with geometry blocking every exit the exit is still refused (AC-09 kept) | "vehicle water + exits" (water exit free capsule; boxed-in dry car refuses). New route `castlefield_canal_exit`: car in the canal floods → exit into water → swim round the car → climb out on the south bank | PASS (container) |
| C01 | Swimming appears backwards | Animation pose authoring error, not movement or skeleton: character space faces −Z and positive X rotation tilts the torso backwards, but the swim clip used pelvis +70°, so the figure lay on its back moving feet-first | Swim pose: pelvis −70° (prone, head leading), neck/head extended, shoulders in flexion (reach ahead, pull under the chest), anatomical elbow/knee flexion kept | `runtime_tests` "swim orientation": head 0.59 m ahead of the pelvis, feet 0.83/0.91 m behind, chest facing down; swimming forward moves −Z and faces the direction of travel | PARTIAL (visual) |

Other V1.1 issues found while fixing these:
- `to_vehicle` route action derived the door position from the seat height (would teleport underground
  with a realistic seat); it now uses the first exit marker.
- Edge inputs other than jump/interact were lost on frames without a fixed tick (above 60 FPS most frames
  have none); the new recover input is carried like jump/interact.
- Running the route runner without `--out` overwrites committed V1 evidence; V1.2 evidence goes to
  `docs/evidence/v1.2/routes/`.

## Interactive checks still needed on Windows (in order)
1. Drive the hatchback on the Castlefield towpath at 30–60 km/h in both backends: wheels stay in the arches,
   no doubled geometry, the driver is inside the cabin with the head below the roof.
2. Hard cornering at full lock: the car slides or spins but does not roll. Report the feel (too grippy /
   too loose) — the tyre and anti-roll values are data in `data/vehicles/hatchback.json`.
3. Push the car onto its side against a wall (or drive off a ledge); press R: it stands on its wheels.
4. Drive into the canal: the car slows and stalls; press E: you leave into the water and can swim out.
5. Swim in the canal: the figure is face-down, head forward, in the direction of travel.

## Known limitations (not fixed)
- `recover()` does not search for free space; recovering next to a wall can overlap it (Jolt pushes it out).
- Buoyancy is a single box volume; there is no wave/flow model and no splash effect.
- The placeholder car and humanoid are still boxes; Phase C/D replace them with authored assets.
