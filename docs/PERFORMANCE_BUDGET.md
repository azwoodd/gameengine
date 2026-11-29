# Frame and residency budgets

Benchmark low at native 1920×1080 on an actual 8 GiB/1660 or 3050-class system. Target 60 FPS, 2–3 GiB private commit and about 3 GiB local VRAM subject to DXGI budget. The 3070 profile targets 3–4 GiB private commit and 5–6 GiB VRAM. Record separate CPU/GPU times and local/shared allocations. Loop ten-minute routes and a 30-minute soak. Investigate over 5% settled growth, any monotonic growth, missing collision and any hitch over 100 ms.

## Research basis

The following design notes come from physical page 72 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

The primary target is affordable gaming PCs, not obsolete hardware. NVIDIA lists different desktop RTX 3050
configurations [130]; laptop variants and thermals also vary. Profile a 4 GB VRAM pressure case without claiming it
represents every card. The baseline target is native 1080p, 60 FPS on low settings; 8 GB system RAM, 16 GB
recommended.

 Metric                           Proposed target / measurement

 Minimum profile                  GTX 1660 / RTX 3050 class. 2–3 GiB game private commit target; approximately 3 GiB local
                                  VRAM target subject to budget. Record working set separately, GPU allocations and shared
                                  memory; test 8 GB actual system RAM.

 Development profile              Ryzen 7 5800X, RTX 3070 8 GB, 16 GB. 3–4 GiB game RAM and 5–6 GiB VRAM ambition;
                                  1440p high-quality with 100+ FPS aspirational, not a release guarantee.

 Frame times                      At 60 FPS 16.67 ms/frame; report median, p95, p99 and average FPS, plus counts >33.3 /
                                  50 / 100 ms. Log streaming-specific stalls. Use PresentMon + internal timers, compare same
                                  settings and path.

 Memory stress                    Repeated 10-minute route and 30-minute soak; measure baseline, peak, after unload,
                                  settled after warm-up. Proposed stop condition: no monotonic retained growth across
                                  repeated identical loops; investigate >5% settled increase.

 Failure tolerance                Missing/corrupt payload, exhausted staging, failed compiler, rapid turns and cold reads.
                                  Keep last valid world, preserve collision, avoid unbounded retries. Record any
                                  placeholder/LOD fallback visibly in telemetry.

How to interpret results
Run a representative synthetic city benchmark plus actual Castlefield route; record population, prop count,
geometry, materials, shadow settings and assets. Do not lower scene complexity just to claim success. DXGI
exposes local budget and current use [122]; respect the OS-reported budget rather than nominal VRAM. CTest
resource scheduling can prevent multiple declared GPU tests competing [131], but only when configured.
Neither limiting RAM on the RTX 3070 nor using a software adapter establishes minimum-GPU performance. Require eventual real
hardware testing; G7 report may list this as unverified if hardware unavailable.
