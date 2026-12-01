# V1.4 performance evidence

**Status: PARTIAL.** The numbers that do not depend on GPU speed are measured here, in the Linux container with
Vulkan through Mesa lavapipe:

- draw calls;
- instancing;
- triangles;
- resident memory;
- streaming stalls.

**What the timings here mean.** Lavapipe rasterises on the CPU. The CPU and GPU millisecond figures below are
therefore software-rendering times that only reflect this container, and they are recorded only for completeness.
Do not compare them with a real GPU.

**Real-GPU timings are NOT RUN.** They have to be measured on your PC; see "Controlled measurement on your PC"
below and `WINDOWS_PLAN.md` § 5.

## Measurement settings

Every run used these settings:

- `--report` JSON, `--no-vsync`, `--virtual-fps 30`;
- 800 × 450, Vulkan;
- adapter `llvmpipe (LLVM 20.1.2, 256 bits)`, Mesa 25.2.8.

The `draws` figure is the average number of main-pass draw calls per frame. It does not include shadow draws. One
call draws every instance of a mesh and material in view.

## 1. Instancing: repeated sleepers

The world is from `tests/blender_railway.py --keep`: double track along 307 m with a turnout. The camera is an
overview that shows the whole railway (`--camera 100 120 120 0 -28.6`); the image is
`docs/evidence/v1.4/bench_railway_overview_lavapipe.png`.

| Measure | Value |
| --- | --- |
| Published placements | 974 (946 of them one sleeper asset; 29 assets in total) |
| Main-pass draw calls per frame | **62.9** |
| Triangles per frame | 60 856 |
| Material changes per frame | 16.9 |
| Resident geometry | 3.46 MB |
| Streaming stalls | 0 |

Each sleeper is a placement of one shared asset, and the renderer draws every visible placement of a mesh in one
instanced call. So 974 placements cost about 63 draws, rather than about 974 plus the rails and ballast. The 63
draws come from the rail and ballast pieces (cut every 100 m and at chunk edges, each with its own materials) plus
one call per sleeper batch.

The railway tools keep this property: **Rebuild Railways** reuses the shared sleeper mesh, and so do sleeper swaps
from the browser. Repeat Along Curve and kerbs along Road Edge Curves likewise link one mesh.

## 2. Proving ground

The proving ground has 23 bays and publishes 514 placements of 94 assets. 348 of the placements are one sleeper
asset.

With the elevated camera over the turnout and canal bays, a frame takes **16 draws** and 6 910 triangles, with 0
streaming stalls. Resident data is 2.32 MB of geometry and 0.48 MB of textures, and the peak working set is
255 MB.

## 3. Large-world scaling

The world is the synthetic 1 km × 1 km benchmark world: 16 chunks of 250 m (64 cells), 4 628 placements of 211
assets. The largest single asset has 1 600 placements. It was regenerated with `tools/synth/synthetic_world.py`
into a temporary folder and published with `tools/assetc/revision.py`.

Three views, from one street to the whole kilometre (2.2 s each, 67 frames):

| View | Camera | Draws | Triangles | Material changes | Meshes resident | Resident geometry | Peak working set | Streaming stalls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Low, over one street | `550 16 -300 0 -5` | 485 | 1.61 M | 23.8 | 208 | 54.7 MB | 817 MB | 0 |
| Elevated, about a quarter of the world | `500 130 -250 0 -30` | 651 | 1.69 M | 23.8 | 200 | 52.6 MB | 791 MB | 0 |
| Overview, all 16 chunks | `500 710 200 0 -45` | 605 | 1.54 M | 12.0 | 110 | 27.8 MB | 693 MB | 0 |

Images: `docs/evidence/v1.4/bench_synth_{low,elevated,overview}_lavapipe.png`.

**What this shows.**

- **Bounded cost.** Going from one street to the whole kilometre does not multiply the work. Draws stay between 485
  and 651 for 4 628 placements, and triangles stay between 1.5 and 1.7 M. Shared assets are drawn instanced, and
  streaming keeps what is resident around the camera.
- **Overview.** In the overview, distant content is held at reduced detail: 110 meshes are resident instead of
  208, with half the resident geometry.
- **No stalls.** No view had a streaming stall.

**What this does not show.**

- **Frame times.** The frame times on lavapipe are 2.5–8 s and are software rasterisation. They say nothing about
  the user's GPU.
- **36-chunk Castlefield.** The 36-chunk Castlefield area could not be measured here. Only 2 of its chunks are in
  the repository; the full cache is on the user's PC. Measure it there with the same `--report` runs (see
  `WINDOWS_PLAN.md` § 5).

An earlier attempt with the camera at 1.7 m was discarded, because the camera was below the synthetic world's hills,
which are about 10 m high. Its numbers are not used.

## Controlled measurement on your PC

Use the same build, world revision, resolution, backend and camera, with vsync off:

```powershell
build\windows-runtime\engine\BobbinMill.exe --world C:\tmp\rail_world --backend d3d11 --width 1920 --height 1080 --no-vsync `
  --camera 100 120 120 0 -28.6 --duration 30 --benchmark railway_instancing --report bench\railway_d3d11
build\windows-runtime\engine\BobbinMill.exe --world worlds\synthetic --backend d3d11 --width 1920 --height 1080 --no-vsync `
  --camera 500 700 200 0 -45 --duration 30 --benchmark synth_overview --report bench\synth_overview_d3d11
python -B scripts\compare_benchmarks.py bench\railway_d3d11.json bench\railway_d3d12.json
```

Then repeat each run with `--backend d3d12`.

**Reading the results.** Read **GPU ms** and **CPU ms**, plus the per-pass split (shadows, scene,
transparent/UI). Do not read FPS. The draw and triangle counts should match the figures above, because they do not
depend on the GPU. If they differ, that is a finding in itself.

**Preparing the worlds.**

- **Railway world:** `tests\blender_railway.py -- --keep C:\tmp\rail_world` (see `WINDOWS_PLAN.md` § 2).
- **Synthetic world:**

  ```powershell
  python -B tools\synth\synthetic_world.py --out worlds\synthetic
  python -B tools\assetc\revision.py worlds\synthetic\store none --source worlds\synthetic\source\manifest.json
  ```
