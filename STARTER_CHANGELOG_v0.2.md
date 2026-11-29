# Bobbin Mill starter v0.2 · 29 November 2026

| Finding | User-visible change | Compatibility |
|---|---|---|
| A01 | Out-of-extent positions and invalid grids fail before a cell key is created. | Existing Castlefield and large-world fixtures retain their keys. Native keys now use int32. |
| A02 | Ingestion enforces one reachable untransformed mesh, rejects deformation and unsupported extensions, and checks accessor alignment. | Original OWPK/GEO1 wire layout and golden mesh/DDS files preserved. |
| A03 | The G0 candidate check precedes minimal G1 collision validation, then G2 integrates a physics world. | No dependency version change or full physics implementation. |
| A04 | Make Unique deliberately forks mesh identity. Conflicting mesh UUIDs are diagnosed. Scoped revision updates preserve unrelated records and require explicit deletion. | Old store snapshots can be verified and rolled back. For edits, publish a complete v2 snapshot first. See docs/ASSET_PIPELINE.md. |
| A05 | CPU-cap readback, measured group time, a descendant count limit, cancellable workers and cleanup before unlocking. | Same RAM reserve, 60% ceiling and two build jobs. Rerun both guard suites before expensive work. |
| A06 | 25 individual acceptance criteria supplement the original 79 gate rows. | No new V1 development gate or mandatory stretch features. |

The corrected extension is packages/WorldBuilder_Starter_v0.2.zip. The original extension and historical evidence remain available. New Windows test runs are under docs/evidence/v0.2/. See AUDIT_CORRECTION_REPORT.md for actual results and limits. The repository retains its existing visibility and licensing strategy.
