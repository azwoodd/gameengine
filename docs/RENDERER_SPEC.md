# Renderer selection and first frame

Record an adapter LUID, driver, feature level, shader model and OS build. Fix a 1080p viewport, shader sources, lights, shadows, texture set, camera replay and instance counts. Alternate backend run order across at least three warm runs per backend and capture a cold traversal separately. Reject visual mismatches before comparing frame intervals. Select by stability, budget compliance and P99 stalls, then implementation cost when results overlap. Keep captures and rejected results in the gate record.

## Research basis

The following design notes come from physical page 65 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Diligent’s abstraction is valuable, but it does not erase backend differences. Microsoft documents explicit resource
state, synchronization and memory responsibilities in D3D12. Diligent exposes synchronization, tracked state and
native resource access. Treat its upstream sample and lifetime guidance as part of the integration contract
[118–121].

G0 comparison: bounded experiment
 Stage                          Required procedure

 Smoke                          Compile official sample(s) against both backends at the same pinned revision. Record adapter,
                                driver, feature level, shader model, resource binding tier and local memory budget. Verify
                                resize, alt-tab, device failure handling.

 Comparable test                Use one small textured instanced scene, fixed camera path, same native 1080p, lighting,
                                shadows, LOD and texture settings. Warm up 30 s; measure 60 s × 3, record cold load
                                separately. Disable VSync for throughput comparison; test capped 60 separately.

 Evidence                       CPU/GPU times, median and p95/p99 frame intervals, VRAM CurrentUsage/Budget, process
                                working set and private commit; errors and visual screenshots. Report hardware and exact
                                settings.

 Selection                      Choose D3D12 if robust and meaningfully beneficial for our target; otherwise D3D11 is a valid
                                simpler V1. If only RTX 3070 available, document choice as provisional for minimum GPU; no
                                claims of verified compatibility.

Implementation boundaries
• Begin with forward opaque rendering, PBR, depth, shadows, instancing and transparent water/glass. Add
Forward+ only after profiling local-light cost. CPU culling is a valid baseline; compute culling must win on measured
scenes.
• Use one render submission owner and bounded upload queues. Track resource lifetimes until GPU completion;
no releasing or recycling in-flight descriptors, buffers or textures. Respect Diligent’s actual backend-specific
contract; do not call native APIs casually.
• Use budget-aware asset residency, real mip allocation changes and staging headroom. Target no synchronous
asset I/O on the normal frame path. Record pressure events and lower distant quality before collision safety is
threatened.
Do not set D3D12 as a mandatory feature set simply because the GPU supports the API. Query hardware tiers; no optional
shader/feature dependency until verified. [119, 122]
