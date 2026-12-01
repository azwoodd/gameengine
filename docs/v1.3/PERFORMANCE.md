# V1.3 performance investigation (brief §3, §15)

Status: **PARTIAL**. The telemetry defects are fixed and verified on Linux (Vulkan/lavapipe, headless). The
measurement that settles the 176 FPS vs 89 FPS question has to run on the user's Windows PC with a real GPU.
It is **NOT RUN**: this container has no GPU and no Windows.

## What was reported
The simple development world showed about 176–181 FPS. One screenshot taken after a detailed Sketchfab building
was imported showed 89 FPS. Neither was a controlled measurement.

## Findings (from the code, verified where possible)

1. **The FPS counter is display-paced by default.** Presentation uses `Present(vsync ? 1 : 0)` and vsync is on
   by default, so the counter shows the presentation rate, not the engine's speed:
   * 176–181 FPS is a 180 Hz refresh rate (or close to it). The engine was idle-waiting for the display. Its
     real frame time was below 5.6 ms, by an unknown margin.
   * With vsync, a frame that takes even slightly longer than one refresh (5.56 ms at 180 Hz) waits for the next
     refresh. The rate then drops to refresh/2 = **90 FPS**, or alternates between the two. 89 FPS is exactly
     that pattern.

   So "89 vs 176" does **not** show a 50 % slowdown. A frame time going from about 5.0 ms to about 5.8 ms (a
   ~15 % cost from the building) would produce the same two readings.
2. **`--no-vsync` was ignored after the first frame (defect P02, fixed).** The main loop copied the saved
   `settings.json` value into the renderer every frame ("settings are the single source of truth"). This
   silently re-enabled vsync, so any benchmark run with `--no-vsync` was still display-paced. The command line
   now wins for that run; the saved setting is not changed.
3. **GPU frame time included CPU time (defect P03, fixed). This is very likely the "D3D11 GPU timing
   discrepancy".**
   * The cause: the GPU duration query began in `begin_frame`, before the CPU had built the frame (world culling,
     streaming, game render, ImGui).
   * Why D3D11 showed it: D3D11 executes commands as soon as they are flushed, so the measured span included the
     GPU sitting idle while the CPU worked. "GPU ms" therefore followed the frame time.
   * The fix: the query now starts with the frame's first GPU command (the shadow pass) and ends after the UI.
   * New per-pass GPU times: shadows / scene (opaque, mask, sky, water) / transparent + UI.
   * Verified on lavapipe: shadows 18.7 + scene 339.7 + transparent/UI 0.2 = 358.5 ms of a 360.3 ms GPU frame, so
     the passes account for the whole span.
4. **Ambient traffic and pedestrians are cheap on the CPU.** Headless, Castlefield, 60 Hz, 1802 frames, same
   route, Linux container (clang release, 4 cores):

   | Configuration | CPU mean | CPU p50 | CPU p95 |
   |---|---|---|---|
   | Without traffic and pedestrians | 0.19 ms | 0.14 ms | 0.20 ms |
   | `--traffic 12 --pedestrians 16` | 0.63 ms | 0.55 ms | 0.84 ms |

   That is +0.44 ms per frame, which does not explain a halving at 180 Hz on its own. Rendering cost is not
   included in these numbers.
5. **What a detailed imported building costs is now visible without a GPU profiler.** Every frame records draws,
   triangles, material changes, pipeline changes and mesh binds, plus shadow draws (each caster is drawn again
   per cascade, up to 3). An imported building has one draw per material slot, uses separate submeshes, and is
   not instanced. It adds its triangles 1 + up to 3 times (shadow cascades).

## Telemetry added
* **HUD:** `FPS (vsync)  CPU x ms  GPU y ms`. With vsync on, the label says the FPS is display-paced.
* **F1 diagnostics:**
  * GPU frame split into shadows / scene / transparent + UI;
  * material changes, pipeline changes, mesh binds;
  * vsync state.
* **`--report STEM` JSON:**
  * `vsync`;
  * CPU and GPU frame ms (mean, p50, p95);
  * per-pass GPU ms;
  * draws, triangles, material changes (averages over the run);
  * the frame-interval percentiles (as before).
  * The CSV gains per-frame columns for the passes, triangles and material changes.
* **`scripts/compare_benchmarks.py BEFORE.json AFTER.json`:** a side-by-side table with percentage changes and
  what bounds each run (CPU, GPU, or display when vsync is on). It refuses to compare runs that differ in
  backend, resolution, vsync, adapter or world.

## Controlled measurement on the user's PC (to settle the question)
Use the same build, world revision, resolution, backend and camera. Vsync off. One run with the building and one
without (unpublish it, or use the revision before it):

```powershell
build\windows\engine\BobbinMill.exe --world worlds\TestWorld --backend d3d11 --width 1920 --height 1080 --no-vsync `
  --camera X Y Z YAW PITCH --duration 30 --warmup 10 --benchmark with_building --report bench\with_building
python -B scripts\compare_benchmarks.py bench\without_building.json bench\with_building.json
```

Read GPU ms and CPU ms, not FPS. Repeat with `--backend d3d12`. If GPU ms rises sharply, the next step is
the pass breakdown: shadows mean too many shadow casters or triangles; scene means pixel or vertex cost.

## Note on V1.3 anti-aliasing
V1.3 renders the scene with 4x MSAA by default (DEFECTS Q01). That costs GPU time. When comparing with V1.2
numbers, pass `--msaa 1`; or set `"msaa": 1` in settings.json.

## Not done
GPU-side optimisation (instancing of unique meshes, shadow caster LOD, GPU culling) was not attempted. Without
measurements on the target GPU it would be guesswork, and the brief says not to assume the building alone
caused the drop.
