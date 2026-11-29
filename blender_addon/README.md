# Bobbin Mill WorldBuilder 1.0

Blender extension (Blender 4.5 LTS and 5.x) for authoring and publishing Bobbin Mill worlds. Full guide:
`docs/WORLDBUILDER_V1.md` in the engine source.

## Install

Edit > Preferences > Get Extensions > (menu) Install from Disk..., choose `WorldBuilder_V1.0.zip`, or from a shell:

    blender --command extension install-file --repo user_default --enable WorldBuilder_V1.0.zip

## Set up

1. Preferences > Add-ons > Bobbin Mill WorldBuilder: set **Engine location** (the folder containing
   `tools/assetc/revision.py`, `geo_worker/` and the runtime in `bin/` or `build/`) and, for chunk generation only,
   **GIS Python** (an external Python with numpy + shapely; Blender's own Python runs the asset compiler).
   Native compiler tools are found through the tools-dir preference, `BOBBIN_TOOLS_DIR`, `engine/build/tools` or
   `engine/tools/bin`.
2. 3D Viewport > Sidebar > WorldBuilder: choose the **World project** folder (`world.json`, `source/`, `store/`) and
   press **Check Project**.

## Panels

Identity (Assign Missing IDs, Identify Copied Placement, Make Unique), World (CRS, origin, H0, chunk/cell sizes,
active revision, runtime acknowledgement, launch engine), Geo / Chunks (status, generate, generate adjacent, load),
Assets / Collections, Interiors, Publish, Revisions (rollback), Diagnostics, and a list of features that are
not available in V1.

Licence: GPL-3.0-or-later (`LICENSES/GPL-3.0-or-later.txt`).
