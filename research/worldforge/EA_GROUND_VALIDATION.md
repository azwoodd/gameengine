# Loweswater M2 ground validation, 12 December 2026

**The current terrain passes the 60 m accuracy check. The streams and local ground texture of the geometry still fail their targets.** The engine seam defect is fixed. Use the existing two-tile pack for visual comparison. Keep M2 open for the failed checks.

## Inputs and measurement

The owner approved the four unsized Survey deliveries in D-30. The acquisition tool accepts only those four direct HTTPS URLs. It checks content type, exact attachment name, a 110,000,000-byte ceiling per ZIP, all member CRCs, one TIFF, float32 heights, 5,000 by 5,000 metres, pixel size, position and CRS. It records SHA-256 on receipt and rechecks on reuse. The provider supplied no pre-transfer digest. The requests used the existing no-redirect handler.

| EA Composite 2022 1 m | Bytes | SHA-256 |
|---|---:|---|
| NY12sw DTM | 79,621,476 | 4afa7940eb216fd8c6ff7f354c348216718a8eb0bf5df08d260435c7093538ee |
| NY12sw first return | 80,260,783 | 1da72fe01a633f42ca870f300ce59ceb1d3de55bbc9024644629c7548fa95e70 |
| NY11nw DTM | 81,281,556 | f464fe1d06d80d9ef4ce005de5a2a91d4511150b206d2976332e29750e9468d5 |
| NY11nw first return | 81,566,054 | e7aa5a16f160741d05272a62d79fc4da401ff020f5bf9905ae148831277fa573 |

The 2 km play square and filter margin lie inside NY12sw. The southern pair was verified and kept for later out-of-area checks. No southern samples count towards play accuracy. The comparison transforms canonical ellipsoid foot points using inverse OSTN15 and the British National Grid projection. OSGM15 converts EA ODN heights to ellipsoid heights. The ETRS89 and WGS84 positions are treated as coincident at this accuracy. Each metric compares the same locations on both surfaces. The production bake's existing grid-free operation stays unchanged.

- Ground pack SHA-256 is `c11b4e53095d02b6ddc0a379f0ee4a8e685e0b81ed10b6c4f7fd91f5cd5c73bd`.
- Analysis SHA-256 is `c2a6956be8e043de13130d10c21a508094719648e217acf7b8218a56a7abef16`.
- The report is `D:\WorldForge\tests\ea-ground-b1.json`, SHA-256 `d790f67e690975874d113a63d7f1a3702fd0a705c7886848d53e55a836d7fa4c`.

## Results

The Gaussian filter has a half-power wavelength of 60 m. Linearity allows filtering the signed difference directly. No outlier or human-feature exclusions enter headline accuracy.

| Check | Result |
|---|---|
| Full play square, 3,464,061 paired samples | **PASS** 3.0913 m RMSE against 4 m, mean +1.0268 m, absolute error p95 7.9623 m |
| Land only, 2,920,819 samples | 3.3518 m RMSE, mean +1.2133 m |
| Lake interior, 475 analysis cells | −0.0161 m mean bias, 0.0474 m RMSE. This measures the surface only. |
| Stream alignment | **FAIL** 25.5% of model length within 30 m of OS against 90%. Retain the full network and the 90,000 m² initiation threshold. |
| Holme Wood, 600 corrected cells with valid EA support | Mean bias +12.71 m before and +6.11 m after correction. RMSE 14.15 → 7.44 m. |
| Matched route E with canonical double positions | **PASS** 0.0105414 mm maximum seam on both backends against 0.1 mm. Previous maximum 0.11608 mm. |

**Calibration and holdout.** At each analysis cell average 900 matched first-return minus terrain samples, clipped below at zero. Split Holme Wood at easting 312245 m. Require both canopy estimates to be at least 5 m and a valid correction. On 271 western cells the median raw surface bias divided by measured canopy height saturates the allowed upper bound of 1.0. On 231 eastern cells the current α of 0.53233 gives 9.59 m RMSE. Applying the candidate to Meta canopy gives 4.38 m RMSE and +1.76 m mean bias. Saturation, different observation dates and the limited geographic split make this a candidate only. No production constant or save identity changed. Require a separate full bake, open-ground and other-woodland checks, and repeat the drainage and relief tests before promoting it.

### Paired roughness

Ratios are baked divided by measured. The target is 0.6–1.5. The slope columns use RMS differences along both canonical axes, divided by chord length. Walkability is RMS change in slope per metre. Residual is the RMS height after subtracting a 30 m Gaussian trend. Spectra compare median log power slopes over 4–30 m on overlapping 48 by 48 sample windows with at least 60% class share. Windows are correlated. A dash means no uncontaminated patch was available.

| Class | 2 m | 5 m | 10 m | Walkability | Residual | Spectrum | Windows |
|---|---:|---:|---:|---:|---:|---:|---:|
| Channel | 1.032 | 1.050 | 1.064 | 0.174 | 0.805 | 2.276 | 105 |
| Shore | 1.332 | 1.329 | 1.308 | 0.261 | 1.278 | — | 0 |
| Wet | 0.684 | 0.767 | 0.836 | 0.077 | 0.807 | — | 0 |
| Rocky | 1.042 | 1.042 | 1.036 | 0.095 | 0.542 | — | 0 |
| Woodland | 1.003 | 1.010 | 1.015 | 0.189 | 1.013 | 2.290 | 34 |
| Steep | 0.981 | 0.985 | 0.987 | 0.090 | 0.433 | 1.985 | 92 |
| Valley | 0.896 | 0.992 | 1.066 | 0.122 | 0.483 | 2.304 | 174 |
| Rolling | 0.977 | 0.985 | 0.991 | 0.130 | 0.531 | 2.133 | 469 |

The feature screen rejects built-up cells and narrow linear ridges and incisions at two scales with a buffer. It excludes 1,011,395 land samples from roughness. It can remove natural edges and miss human artefacts. Wet ground is represented by very little data. Never fit rock, shore or wet spectra from these empty sets. The results support preserving broad slopes while testing zero-mean detail on rolling and steep slopes first. Do not add uniform noise to every class or copy the LiDAR surface.

## Reproduction

Run from the WorldForge worktree under the existing guard, one command at a time, with single-threaded numerical libraries, disabled PROJ networking and the absolute Python executable. Use a fresh report path. The EA tool verifies existing files on rerun.

```text
python -I -B scripts/worldforge/fetch_ea_validation.py
python -I -B tests/test_worldforge_m2_acquisition.py
python -I -B tools/worldforge_bake/check_ea.py
python -I -B tools/worldforge_bake/validate_ea.py --bake D:\WorldForge\tests\m2-ground-south-C --exe build\windows\engine\forge\worldforge_lattice.exe --out D:\WorldForge\tests\ea-ground-repeat.json
```
