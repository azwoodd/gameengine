# Provider acquisition worksheet

| Input | Open and select | Required local evidence |
|---|---|---|
| EA DTM and DSM | [DTM 1 m](https://www.data.gov.uk/dataset/01b3ee39-da3f-47b6-83da-dc98e73a461f/lidar-composite-digital-terrain-model-dtm-1m) and [DSM catalogue](https://dsp.environment.data.gov.uk/dataset/9ba4d5ac-d596-445a-9056-dae3ddec0178). The latter timed out on recheck. Use the official survey download index, select both products and the grid square covering the buffered pair of tiles. | Actual product, file IDs, survey vintage, licence, GeoTIFF affine transform, EPSG and vertical datum, masks and SHA. Read only intersecting windows. |
| OS | [OS Open Roads](https://www.ordnancesurvey.co.uk/products/os-open-roads) and [OpenData products](https://www.ordnancesurvey.co.uk/products/open-data). Select product, edition and grid region, then inspect layer coverage. | Native IDs, geometry type, edition, OGL wording, absent widths/buildings and confidence. |
| OSM | [Greater Manchester extract](https://download.geofabrik.de/europe/united-kingdom/england/greater-manchester.html). Select dated snapshot, clip offline using the context box transformed to lon/lat. | PBF timestamp, ODbL notice, original node/way/relation keys and hash. |
| Overture | [Downloader](https://docs.overturemaps.org/getting-data/overturemaps-py/), [attribution](https://docs.overturemaps.org/attribution/). Fix release first, query buildings or transportation by transformed bounds. | Release and theme, source attribution, IDs, CRS, coverage and feature count. |

Prefer local-file import. Keep original elevation immutable, lock H0 only after inspecting real elevations. Vectors alone cannot establish a canal bed depth, a bridge soffit or an exact roof. Keep the baseline geometry and an override layer; flag missing measurements in Blender.

Alternative official DSM index checked during preparation: https://www.data.gov.uk/dataset/cf3f1137-c12b-44a1-a835-e80fe4a60b92/lidar-composite-digital-surface-model-dsm-1m
