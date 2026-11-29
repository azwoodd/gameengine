# Release packaging

G7 creates Engine_V1.0.zip and WorldBuilder_V1.0.zip. Install each in a clean profile, verify all hashes and schema major, start engine disconnected, open/edit/republish a fixture, then verify rollback. Include notices and redistributable instructions, gate evidence and machine specifications. The present archive is the pre-production source starter.

## Research basis

The following design notes come from physical page 47 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Blender extension tooling supports building and validating a package with its manifest [88]. Use the installed
Blender version as the actual test target; 4.5 LTS can be an additional compatibility target only if tested. Microsoft
documents Visual C++ runtime deployment requirements [89]. Do not make the player install Visual Studio,
Python, Blender or GIS tooling merely to launch the runtime.

Engine_V1.0.zip
 Engine_V1.0/
   Launch_Game.cmd            # quoted paths; ordinary user
   bin/                       # runtime + required runtime DLLs
   tools/                     # asset compiler; optional geo setup
   worlds/                    # synthetic fixture + lawful demo data
   source/                    # project source + reproducible build setup
   docs/                      # quick start, build, controls, limitations
   tests/                     # reports, fixtures, benchmark routes
   LICENSES/                  # code/assets/data notices
   release_manifest.json      # versions, SHA-256, build/test status

WorldBuilder_V1.0.zip
 blender_manifest.toml
 __init__.py
 operators/ panels/ properties/ services/
 schemas/    resources/  LICENSES/
 README.md

The extension ZIP must be directly installable; do not hide it inside an extra archive. Engine/compiler discovery
through a file picker or project setting; never assume a fixed drive letter. External GIS worker is installed or
bootstrapped into its own environment with pinned wheels, not Blender global Python. Include lawful offline
synthetic fixture; provide clear acquisition path for real data that cannot be bundled. No keys, tokens, private
source files, caches or unrelated user files in either archive.

Release gate
Test on a clean Windows user profile with no compiler or existing add-on configuration. Extract to a path with
spaces; launch offline fixture; install extension; select engine path; publish fixture; verify revision
acknowledgement; test rollback and exit. Record exact OS, Blender, driver, build type and dependencies. CTest
reports (including JUnit where supported [90]) plus manual visual evidence and actual benchmark logs. If the
clean-machine test cannot be run, state that explicitly and label the package a development preview.
