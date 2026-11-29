# Windows quick start

Extract the starter contents into the intended gameengine project directory. The supplied research PDF is included under docs/research/. The source tree has no requirement for a matching drive letter.

1. Open an x64 Visual Studio Developer PowerShell at the repository root. Check `python --version`, `cl`, `cmake --version` and `ninja --version`. Use a real Python 3.12+ installation. Running the fast Python tests requires no downloaded packages.
2. Run `python -B -m unittest discover -s tests -v` and `./scripts/check_schemas.ps1` (PowerShell 7.4+). A native-reader test skips until the executable exists.
3. Run `./scripts/build.ps1` and repeat the Python suite. The executable `build/windows/bobbin.exe fixtures/golden/wedge.mesh` prints four vertices and twelve indices. The Blender exporter may split vertices at face boundaries.
4. To inspect the source fixture run `python tools/assetc/assetc.py inspect fixtures/golden/source.json`. To stage the first mesh run `python tools/assetc/assetc.py compile fixtures/golden/source.json out-demo` with a new, empty destination name.
5. To exercise revision selection run `python tools/assetc/revision.py demo-store none --source fixtures/golden/source.json`. The returned active digest is the expected parent for the next publish or rollback. Use only a private local store. No process watches or activates the store yet.
6. In Blender 5.3 use Preferences → Get Extensions → menu → Install from Disk, selecting packages/WorldBuilder_Starter_v0.2.zip. Select two local objects sharing mesh data and choose WorldBuilder → Assign Missing IDs in the 3D View sidebar. Inspect each object's bobbin_placement_id and the mesh's bobbin_asset_id. Disable and remove via Preferences if required.
7. Run `python geo_worker/grid.py 0 0` and `python geo_worker/grid.py 1 0` for the two source windows. The null height origin is intentional.

For an independent clean reproduction of the Blender smoke, use the guard with Blender's absolute executable path followed by --background --factory-startup --threads 2 --python-exit-code 1 --python tests/blender_smoke.py. The script uses a temporary GLB and exits without saving the scene.

For the audited v0.1 Git checkout, use the v0.2 delivery bundle with scripts/update-checkout.ps1. It checks local changes and remote identity before fast-forwarding, then pushes and compares the remote commit. The starter ZIP is the independent audit snapshot. Keep the previous release available for comparison.
