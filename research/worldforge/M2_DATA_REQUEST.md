# M2 — consolidated dataset download approval request (M2-D2)

**Approved 2026-12-11 for 1-9 plus O1, subject to the listed limits. See D-20.** The research used only web pages, public bucket listings and HTTP HEAD requests (metadata only), on 2026-12-11. This is a licence summary for the owner's decision, not legal advice.

## Region and extents (M2-D1, approved: Loweswater 2 × 2 km)

**2026-12-12 adjustment within the approved allowance.** The table below preserves the original request. Use BNG E 311300–313300 and N 520450–522450 for play, centred on (312300, 521450), a shift of 269.26 m. The 500 m blend and the original 8.4 km analysis window stay fixed in size. All 689 sampled lake cells now fall inside play. See [measurements](MILESTONE_LEDGER.md).

Coordinates are in British National Grid (EPSG:27700), with WGS84 converted by pyproj.

| Extent | BNG (E, N) | WGS84 | Purpose |
|---|---|---|---|
| Playable region | 311 200–313 200, 520 200–522 200 (centre NY 122 212) | centre 54.5784 N, 3.3599 W | Baked real terrain. The centre may move by up to 500 m after the first bake, to put the lake and Holme Wood fully inside; that will be recorded |
| Blend band | 500 m around the region | — | Real terrain blends into the synthetic planet |
| Analysis window | 308 000–316 400, 517 000–525 400 (8.4 × 8.4 km) | 54.540–54.617 N, 3.424–3.296 W | Hydrology needs the whole upstream catchment (Blake Fell, Burnbank Fell, Carling Knott); classification and validation statistics |

## Requested downloads

**P = production:** the data shapes the terrain shipped in the game, so its notices must appear in the game's credits and documentation.
**V = validation only:** the data never enters game files or the repository; it stays in `D:\WorldForge\downloads\` and only measured statistics are recorded.

| # | Dataset and version | Official source | Exact files | Size | Use |
|---|---|---|---|---|---|
| 1 | **Copernicus DEM GLO-30** (Copernicus WorldDEM-30, 2021 release as distributed on AWS; tile objects dated 2022-05-09) | ESA / Copernicus, distributed on the Registry of Open Data on AWS, `s3://copernicus-dem-30m` (no account) | Folder `Copernicus_DSM_COG_10_N54_00_W004_00_DEM/`: `…_DEM.tif` 15 250 864 B; `AUXFILES/…_WBM.tif` (water body mask) 101 862 B; `…_EDM.tif` 146 759 B; `…_FLM.tif` 144 770 B; `…_HEM.tif` (height error) 15 896 861 B; `Copernicus_DSM_10_N54_00_W004_00.xml` 44 711 B; `INFO/eula_F.pdf` 117 522 B (no previews) | **31.7 MB** (listed sizes) | **P**: large-scale landform, lake mask |
| 2 | **EGM2008 geoid**, 2.5′ grid (NGA), PROJ packaging | `https://cdn.proj.org/us_nga_egm08_25.tif` | That file | **80.6 MB** (80 585 622 B, HEAD) | **P**: converts GLO-30 heights (EGM2008) to WGS84 ellipsoid heights |
| 3 | **ESA WorldCover 10 m 2021 v200** | ESA, `s3://esa-worldcover` (no account) | `v200/2021/map/ESA_WorldCover_10m_2021_v200_N54W006_Map.tif` | **39.1 MB** (39 101 570 B, listing) | **P**: land-cover mask for canopy correction, water, wetland, bare rock |
| 4 | **Meta / WRI High Resolution Canopy Height Maps v1** (global, `alsgedi_global_v6_float`) | Meta Data for Good + WRI, `s3://dataforgood-fb-data` (no account) | `forests/v1/alsgedi_global_v6_float/chm/031311031.tif` (quadkey selected for the window, southern coverage requires verification) 164 740 478 B; cloud mask `…/msk/031311031.tif.msk` 6 126 889 B; imagery-date polygons `…/metadata/031311031.geojson` 38 629 966 B | **209.5 MB** (listing) | **P**: canopy height for removing tree canopy from the surface model |
| 5 | **EA LIDAR Composite DTM 1 m, 2022** | Environment Agency, Defra Survey Data Download (`environment.data.gov.uk/survey`) | 5 km tiles NY1020 (= NY12SW: the region and lake) and NY1015 (= NY11NW: steep fell sides and scree to the south) | Not published. Bound: 5 000 × 5 000 × 4 B = 95 MiB per tile uncompressed; **cap 2 × 110 MB** | **V**: height accuracy, roughness statistics, lake and stream checks |
| 6 | **EA LIDAR Composite first-return DSM 1 m, 2022** | Same portal | Same two tiles | Same bound; **cap 2 × 110 MB** | **V**: measured canopy height (DSM − DTM) to check the canopy correction under Holme Wood |
| 7 | **OSGM15** geoid (ODN heights) | Ordnance Survey via PROJ, `https://cdn.proj.org/uk_os_OSGM15_GB.tif` | That file | **1.5 MB** (1 540 925 B, HEAD) | **V**: put the LiDAR (ODN) on the same ellipsoid as the bake |
| 8 | **OSTN15** horizontal transformation | Ordnance Survey via PROJ, `https://cdn.proj.org/uk_os_OSTN15_NTv2_OSGBtoETRS.tif` | That file | **3.0 MB** (3 035 814 B, HEAD) | **V**: exact BNG ↔ ETRS89 positions for comparisons |
| 9 | **OS Open Rivers** (latest six-monthly release) | Ordnance Survey Data Hub (no registration) | GB GeoPackage | **≈ 54 MB** (data.gov.uk record, which may be out of date); **cap 80 MB** | **V**: stream network check |
| O1 *(optional)* | **BGS Geology 625k (DiGMapGB-625)** | British Geological Survey | GB bedrock and superficial deposits, GeoPackage | Not published; **cap 200 MB** | **V**: checks whether the slope- and land-cover-based rock and scree classes agree with mapped geology. Not used in production, because the production pipeline must work where no geological map exists |

**Totals:**
- Production: about **361 MB**.
- Validation: at most **about 520 MB** with the caps (O1 adds at most 200 MB).
- Disk: extracted and working storage under **2 GB** on `D:` (267 GB free).
- Cost: no fees; no accounts. If any source turns out to need an account or registration, I stop and ask.

**How downloads would run:**
- one file at a time, by a script that writes `D:\WorldForge\downloads\m2\manifest.json` (URL, date, size, SHA-256);
- an unpublished size is checked before the transfer completes, and the download is abandoned if it exceeds its cap;
- each provider's own record (EULA, metadata) is kept beside the data;
- no data is committed to git.

## Licence summary

| # | Licence | Commercial use | Redistribution / derivatives | Required notice | Other conditions |
|---|---|---|---|---|---|
| 1 | Copernicus WorldDEM-30 licence (Licensor: EU Copernicus programme; Provider: Airbus Defence and Space) | Permitted: free, worldwide, no time limit; "General Public" means any natural or legal person; there is no field-of-use restriction (Art. 3–5) | Reproduction, distribution, public communication, adaptation and combination granted (Art. 4) | Our terrain is modified, so: "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved" (Art. 6b) | Add the no-liability sentence "The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30" to our licence or notices if we distribute it (Art. 6c); no implied endorsement; no Airbus logos; anyone we let redistribute it is bound by the same terms (6e); provided "as is", with user indemnity (Art. 7) |
| 2 | Public domain (PROJ-data `copyright_and_licenses.csv`: copyright "Disclaimed") | Yes | Yes | None required; credit "EGM2008, NGA" as good practice | — |
| 3 | CC BY 4.0 | Yes ("without restriction of use") | Yes | "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium"; cite Zanaga et al. 2022, doi:10.5281/zenodo.7254221 | — |
| 4 | CC BY 4.0 (AWS registry entry; Meta states free for commercial use) | Yes | Yes | Credit Meta and World Resources Institute; cite Tolan et al. 2024 ("Very high resolution canopy height maps from RGB imagery…", Remote Sensing of Environment) | Built from Maxar imagery of mixed dates; the imagery date per area is in the metadata file and is recorded in the bake manifest |
| 5, 6 | Open Government Licence v3.0 (stated on the DSM pages; the DTM's catalogue record says "No Licence Provided", but the dataset page and Earth Engine apply OGL v3. To be confirmed on the download page) | Yes (OGL) | Yes (OGL), but V only: we do not redistribute it | "© Environment Agency copyright and/or database right 2022. All rights reserved." in validation reports | — |
| 7, 8 | BSD-2-Clause (Ordnance Survey, PROJ-data) | Yes | Yes | BSD notice if redistributed (V only: not redistributed) | — |
| 9 | Open Government Licence v3.0 (OS OpenData) | Yes | Yes (V only) | "Contains OS data © Crown copyright and database right [year]" | — |
| O1 | Open Government Licence | Yes | Yes (V only) | "Contains British Geological Survey materials © UKRI [year]" (wording to be confirmed on download) | — |

**Not requested, and why:**
- **FABDEM:** non-commercial licence; excluded earlier.
- **OpenStreetMap:** infrastructure; excluded earlier.
- **ETH Global Canopy Height 2020 (CC BY 4.0):** a good alternative to #4, but its tiles sit behind a share page rather than stable file URLs, so a scripted, hashed download is not possible today.
- **OS OpenMap Local:** lake outlines can be validated from the LiDAR itself, whose water surfaces are flat.
- **National LIDAR Programme:** the only Loweswater survey listed there is 2019, already within the 2022 composite.

## What the data contains that is not natural (documented, not imported)

The landscape we measure is shaped by people. The pipeline uses the data for landform only, and the records say where human influence remains.

| Source | Human influence in Loweswater | Handling |
|---|---|---|
| GLO-30 (surface model, radar, 2010–2015 acquisitions) | Includes the tops of trees and buildings (Loweswater village, farms) and plantation woodland (Holme Wood is a managed woodland); road and field-wall edges are below its 30 m resolution | Canopy removed with #3 and #4; isolated building-height bumps flagged with the WorldCover built-up class and replaced by surrounding ground; nothing human is reconstructed |
| WorldCover 2021 | Classes show *current* use: improved pasture, plantation and managed forest, built-up, crops. "Grassland" here is grazed farmland, not natural meadow | Used only as a mask for canopy and water; not used as a "natural vegetation" map. Pre-human vegetation is an M3 design question |
| Meta canopy height | Measures present-day trees, including plantations and field-boundary trees | Used only to remove canopy height |
| EA LiDAR DTM | The ground model still contains walls, field drains, road cuttings, embankments, quarry scars and drainage ditches | Validation statistics are computed per terrain class, with linear human features masked out. LiDAR detail is a check on *natural* roughness, not a target to copy |
| OS Open Rivers | Includes modified and straightened watercourses and drains | Compared with derived streams, with any mismatch explained rather than forced to fit |
| Lake levels | Loweswater's level is close to natural, but outflow channels in the area are managed; to be checked rather than assumed | The lake level is taken from the measured data, not from records of control structures |

## Owner decision

Items 1-9 and O1 approved. Validation items 5–9 are needed before any accuracy or realism claim.

On 2026-12-12 the owner approved a conditional exception (D-28). Only if verified raster 031311031 shows a southern gap, item 4 may also include the following exact keys under the same AWS prefix, CC BY 4.0 and canopy-correction purpose. The cap is 257,776,506 bytes in total.

| Additional key | Bytes |
|---|---:|
| chm/031311033.tif | 215,758,038 |
| msk/031311033.tif.msk | 6,215,877 |
| metadata/031311033.geojson | 35,802,591 |
