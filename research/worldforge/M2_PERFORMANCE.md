# M2 performance against matched M1b settings (RTX 3070 only)

Claude Code, 2026-12-12. This covers Codex M2 §3: compare timings, RAM, VRAM, jitter and streaming against matched M1b settings, on the RTX 3070 only. These figures say nothing about GTX 1660 or RTX 3050 hardware.

## Setup

- **Runner:** `scripts/worldforge/m2_perf.py`. It calls `m1b_perf.run` unchanged.
  - 1600 × 900, no vsync, per-frame trace.
  - Each engine run is guarded separately: 4,096 MiB, 60 % CPU, 1,200 s.
- **Build:** `build/windows-runtime/engine/BobbinMill.exe`, built from `e6d2925`, the last engine change. Checkout `ac402f7`.
- **Worlds:** each run starts on a fresh world. Same day, same machine, one run at a time.
  - **M:** the synthetic M1b world.
  - **L:** Loweswater, built from the verified production pack of bake D (manifest `e5475677…`), anchored at spawn candidate 1.
- **Routes:**
  - **A:** edit and walk. M1b's route A (130 s) or Loweswater's route A (125 s).
  - **E:** the M1b soak, 300 s: 24 jumps of 900 m around the anchor in three loops. The moves are relative to the anchor, so the same file drives both worlds.
- **Conditions:** the southern canopy transfer was paused throughout. About 5.4–5.6 GiB of physical memory was free.
- **Jitter** comes from the trace: SD of frame time, mean absolute difference between successive frames, and p99 − p50.
- **Outputs:** `D:\WorldForge\tests\m2-perf-20261212\d3d11\perf.json` (SHA-256 `9ca83c1d46891cac0eba83b29cb503f3fdb76dc4a15af919068b4fba688a9aa5`) and `…\d3d12\perf.json` (`0f4ed579fc3af38185f200adad2776c14e7598e723a196fc8c4a854435ff0abb`). Logs `m2-perf-d3d11` [5ce1f16c] and `m2-perf-d3d12` [2f3a8132].

## Frames and memory

| Backend | Run | Exit | FPS | Frame p50 / p95 / p99 / max (ms) | > 33 / > 50 ms | Jitter SD / successive / p99 − p50 (ms) | Peak commit (MB) | Working set (MB) | GPU local (MB) |
|---|---|---|---|---|---|---|---|---|---|
| D3D11 | M-A | 0 | 359.7 | 2.58 / 5.32 / 5.63 / 29.8 | 0 / 0 | 2.43 / 4.83 / 3.06 | 411.2 | 170.6 | 224.0 |
| D3D11 | L-A | 0 | 359.8 | 2.10 / 5.32 / 5.36 / 84.4 | 1 / 1 | 2.49 / 4.90 / 3.26 | 434.5 | 211.7 | 209.8 |
| D3D11 | M-E | 0 | 359.7 | 2.43 / 5.32 / 5.41 / 250.0 | 1 / 1 | 2.57 / 4.90 / 2.99 | 411.9 | 178.6 | 222.8 |
| D3D11 | L-E | **10** | 360.0 | 2.42 / 5.33 / 5.37 / 16.6 | 0 / 0 | 2.46 / 4.91 / 2.95 | 453.3 | 230.9 | 209.8 |
| D3D12 | M-A | 0 | 358.5 | 3.04 / 5.04 / 5.26 / 211.7 | 2 / 1 | 2.37 / 4.27 / 2.23 | 547.5 | 348.6 | 236.5 |
| D3D12 | L-A | 0 | 359.6 | 2.83 / 5.07 / 5.29 / 33.1 | 0 / 0 | 2.20 / 4.36 / 2.46 | 576.6 | 387.6 | 219.9 |
| D3D12 | M-E | 0 | 359.1 | 2.92 / 5.05 / 5.30 / 26.4 | 0 / 0 | 2.19 / 4.30 / 2.38 | 550.7 | 369.2 | 235.4 |
| D3D12 | L-E | **10** | 359.2 | 2.96 / 5.07 / 5.34 / 22.0 | 0 / 0 | 2.20 / 4.33 / 2.38 | 607.6 | 429.6 | 222.3 |

- **Against the recorded M1b runs** (2026-12-11, `evidence/m1b/perf-*.json`), today's synthetic runs reproduce them:
  - D3D11: p95 5.31–5.33 ms against today's 5.32 ms; commit 409–413 MB against 411–412 MB.
  - D3D12: p95 5.05–5.06 ms against today's 5.04–5.05 ms; commit 547–555 MB against 548–551 MB.
  
  The machine state is therefore comparable, with one difference:

  | Measure | M1b reference (both backends) | Today |
  |---|---|---|
  | Frames over 33 ms | 0 | Up to 2 per run, synthetic runs included |
  | Maximum frame | 16–29 ms | |

  So the isolated stalls are a property of today's machine state, not of the Loweswater world.
- **Loweswater against synthetic:**
  - **Frame time and jitter:** the same, within 0.03 ms at p95.
  - **Peak commit:** 23–57 MB higher.
  - **Working set:** 39–61 MB higher.
  - **GPU local memory:** 13–16 MB lower, from fewer loaded tiles.
- **Long frames:**
  - **Count:** each world has at most two frames over 33 ms per run.
  - **Not WorldForge work:** the per-frame WorldForge time never exceeded 8.7 ms.
  - **Worst cases are synthetic:** the largest stalls are on the synthetic world (250 ms on D3D11 M-E, 212 ms on D3D12 M-A). On Loweswater the worst is 84 ms (D3D11 L-A, one frame at 45.6 s).
  - **Cause unknown:** these are single, isolated stalls, not P-008's once-per-second status-file flush, which WorldForge mode no longer performs. They were not diagnosed. The cause lies outside WorldForge's per-frame work, perhaps in the OS, the driver or disk I/O. They are not specific to Loweswater. The M1b runs of 2026-12-11 had none.

## WorldForge timings and streaming (ms; p50 / p95 / max)

| Backend | Run | Tile mesh build | Render and shape build | GPU upload | Edit → visible | Edit → durable | Tiles built | Max loaded | Max GPU (MB) | Max journal queue |
|---|---|---|---|---|---|---|---|---|---|---|
| D3D11 | M-A | 9.13 / 10.45 / 14.73 | 25.7 / 28.1 / 35.9 | 0.39 / 1.07 / 29.1 | 45.9 / 86.0 / 90.3 | 30.0 / 37.1 / 42.3 | 517 | 103 | 117.1 | 1 |
| D3D11 | L-A | 2.53 / 9.60 / 11.08 | 25.3 / 30.6 / 36.1 | 0.43 / 1.18 / 3.17 | 34.4 / 37.9 / 83.7 | 30.0 / **146.3** / 282.0 | 272 | 89 | 101.2 | 3 |
| D3D11 | M-E | 8.80 / 9.24 / 13.57 | 24.3 / 25.2 / 29.3 | 0.35 / 0.93 / 3.22 | — | — | 1,733 | 102 | 115.9 | 0 |
| D3D11 | L-E | 4.84 / 9.60 / 11.14 | 24.0 / 25.4 / 30.4 | 0.35 / 0.91 / 5.98 | — | — | 1,570 | 91 | 103.4 | 0 |
| D3D12 | M-A | 8.96 / 9.71 / 13.80 | 24.8 / 26.5 / 30.5 | 1.53 / 1.82 / 3.85 | 42.8 / 83.7 / 85.1 | 29.7 / 36.8 / 40.6 | 521 | 103 | 117.1 | 1 |
| D3D12 | L-A | 2.40 / 9.34 / 10.21 | 24.1 / 25.0 / 29.4 | 1.53 / 1.93 / 2.73 | 35.9 / 36.6 / 37.3 | 30.9 / **62.0** / 272.5 | 272 | 89 | 101.2 | 3 |
| D3D12 | M-E | 8.83 / 9.27 / 13.73 | 24.4 / 25.6 / 29.6 | 1.59 / 1.90 / 3.79 | — | — | 1,733 | 102 | 115.9 | 0 |
| D3D12 | L-E | 4.76 / 9.68 / 13.52 | 24.1 / 25.8 / 31.8 | 1.59 / 1.93 / 3.54 | — | — | 1,570 | 91 | 103.4 | 0 |

- **Streaming is cheaper on baked ground.** The median tile mesh build is 2.4–4.8 ms against 8.8–9.1 ms: inside the pack, a tile reads stored heights instead of evaluating the synthetic generator. p95 and max are similar, because tiles outside the pack region still use the generator.
- **Bounded and settled.** In both worlds, loaded tiles and GPU bytes stay bounded and settle, and the queue drains (soak `max_waiting` 73 on Loweswater, 84 synthetic).
- **Edits become visible sooner on Loweswater:** p95 36.6–37.9 ms against 83.7–86.0 ms.
- **Durable saves have a longer tail on Loweswater:** p95 62–146 ms and max 272–282 ms, against 37 ms on synthetic. The median is unchanged at 30 ms. The tail varies between runs: this morning's Loweswater A runs had p95 4,470 ms (D3D11) and 324 ms (D3D12), while the southern transfer was writing to the same hard disk. The saves are durable: every run committed all its edits, and the restart identity checks pass. Not diagnosed. Both worlds save to D: (a SATA hard disk). A per-op journal profile would show whether Loweswater ops are larger.

## Failure: tile seam check in the Loweswater soak

- **What failed.** On both backends, the L-E run ends with `wf expect_consistent` failing, which gives exit 10. Every other condition holds: no ground holes, nothing below ground, no missing tiles, no forced groups.
- **The measurement:**

  | Run | Maximum current seam gap | Limit |
  |---|---|---|
  | L-E (Loweswater soak) | 0.116 mm (`1.1608e-4` m), deterministic on D3D11 and D3D12 | 0.1 mm |
  | L-A (Loweswater route A) | 0.095 mm | |
  | Synthetic runs | 0.029 mm | |

- **Cause (from reading the code).** Each border vertex is stored as the tile's double-precision offset plus the vertex's float32 position (`engine/app/WorldForgeRuntime.cpp:314`). The soak visits fell tiles with more relief, so their vertex coordinates are larger and float32 rounding reaches about 0.12 mm.
- **Physical effect:** none visible or walkable. Still, it fails the engine's own consistency limit.
- **Not done:** the limit was not relaxed, and the engine was not changed.
- **Possible fixes, needing an engine change and a rebuild:**
  - express vertex positions relative to the tile centre, or another bounded origin;
  - or make shared border vertices bit-identical between neighbouring tiles.
  
  Then re-run L-E on both backends.

## Re-run on the pack with both canopy tiles (2026-12-12, 13:01–13:31)

- **Setup:** the same runner and settings, on pack `c11b4e53…` (`D:\WorldForge\tests\m2-ground-south-C`) with the same anchor.
- **Outputs:**
  - `D:\WorldForge\tests\m2-perf-south-C\d3d11\perf.json`, SHA-256 `3002b2f0bfe5edcab44a80314e6b0339d8f9d14ab1e773d99b169e361743b55b`, log `m2-perf-south-C-d3d11` [2202d032];
  - `…\d3d12\perf.json`, SHA-256 `6aa43f7ecebb210925960e0b75911ec8f7e19dadb35f82075dabd3569906236d`, log `m2-perf-south-C-d3d12` [8a744961].

| Backend | Run | Exit | p50 / p95 / p99 / max (ms) | > 33 / > 50 ms | Peak commit (MB) | GPU local (MB) | Edit → durable p50 / p95 / max (ms) |
|---|---|---|---|---|---|---|---|
| D3D11 | M-A | 0 | 2.75 / 5.30 / 5.51 / 21.7 | 0 / 0 | 409.3 | 224.0 | 28.8 / 37.1 / 48.0 |
| D3D11 | L-A | 0 | 2.52 / 5.34 / 5.63 / 23.6 | 0 / 0 | 434.5 | 209.8 | 28.8 / 121.4 / 268.0 |
| D3D11 | M-E | 0 | 2.54 / 5.31 / 5.36 / 58.6 | 1 / 1 | 412.7 | 222.8 | — |
| D3D11 | L-E | **10** | 2.71 / 5.32 / 5.59 / 250.0 | 1 / 1 | 454.0 | 209.8 | — |
| D3D12 | M-A | 0 | 3.06 / 5.05 / 5.25 / 156.7 | 2 / 1 | 551.2 | 236.5 | 27.9 / 35.9 / 206.7 |
| D3D12 | L-A | 0 | 2.99 / 5.02 / 5.28 / 36.7 | 1 / 0 | 588.2 | 219.9 | 28.1 / 39.5 / 57.3 |
| D3D12 | M-E | 0 | 2.92 / 5.05 / 5.25 / 192.1 | 5 / 5 | 549.9 | 235.4 | — |
| D3D12 | L-E | **10** | 2.93 / 5.06 / 5.17 / 107.8 | 14 / 1 | 599.8 | 222.3 | — |

- **Seam check still fails (FAIL).** L-E ends with the same seam gap on both backends: 0.11608 mm, identical to the northern-only runs. It is deterministic and independent of the canopy data, which fits the float32 explanation above.
- **Frame times and memory:** the same as on the northern-only pack.
- **The durable-save tail is not specific to Loweswater.** It varies from run to run and backend to backend:
  - this time the D3D12 Loweswater p95 was 39.5 ms, while the synthetic D3D12 run reached a 207 ms maximum;
  - only D3D11 Loweswater repeated a long tail (p95 121 ms).
  
  Treat it as intermittent fsync latency on the hard disk until a journal profile says otherwise.
- **Long frames vary between runs too.** D3D12 L-E had 14 frames over 33 ms, and M-E had 5 over 50 ms. The cause is still undiagnosed.

## Reproduce

```
python -B scripts/worldforge/m2_perf.py --pack D:\WorldForge\tests\<bake>\pack --anchor 54.57750791559553 -3.351243678446849 --out D:\WorldForge\tests\<fresh> --backend d3d11
```

Run `d3d12` the same way. Each backend takes about 15 minutes. Pause other disk-heavy jobs first.
