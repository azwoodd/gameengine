# Test and benchmark plan

Fast tests run via python -B -m unittest discover -s tests -v. Native CTest reads the same OWPK bytes as the Python reader. The Blender smoke must run in a factory-startup child, via the guard, with --python-exit-code 1. See tests/blender_smoke.py. The tiny Windows guard self-test takes about three seconds. Recheck on the developer machine after any OS or toolchain change.

Use benchmarks/routes.json and schemas/benchmark.schema.json for target measurements. Capture PresentMon frame intervals, internal CPU timers, GPU timestamp queries, DXGI adapter budget/current usage and Windows process counters. Average FPS = presented frames / elapsed time. Report nearest-rank P50/95/99 and strictly-greater hitch counts. Log warm-up separately, fix scene revision, route seed, geometry/material counts, resolution and quality. Distinguish cold disk, warm cache and runs under debugger. Investigate monotonic retained growth or over 5% settled growth after matched loops. Save raw per-frame samples beside the summary, include failing runs and explain all configuration changes.

## Collision dependency order

G0 prepares the Jolt candidate, checks the licence, compiler and build options and records the sample build. Lock only dependencies exercised by that gate. G1 extends the lock after constructing a minimal Jolt shape from the fixture and comparing coordinates, bounds and support points. G2 adds the physics world, simulation, queries, dynamic bodies and streamed collision ownership. Ozz animation enters G6. Navigation, extra audio and Lua follow mandatory gates when needed.
