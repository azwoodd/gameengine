# WorldForge foundation (M1a): planet addressing, stable IDs, synthetic terrain tiles, world store.
# Standalone: no renderer, physics, SDL or fetched dependency. SQLite is vendored (public domain).
set(WF_REPO "${CMAKE_CURRENT_SOURCE_DIR}/../..")

add_library(forge_sqlite3 STATIC "${WF_REPO}/third_party/sqlite/sqlite3.c")
target_include_directories(forge_sqlite3 PUBLIC "${WF_REPO}/third_party/sqlite")
target_compile_definitions(forge_sqlite3 PRIVATE SQLITE_THREADSAFE=1 SQLITE_DQS=0 SQLITE_OMIT_LOAD_EXTENSION)
if(MSVC)
  target_compile_options(forge_sqlite3 PRIVATE /W0)
else()
  target_compile_options(forge_sqlite3 PRIVATE -w)
endif()

add_library(bobbin_forge STATIC
  geo/Geodesy.cpp geo/Frames.cpp geo/CubeTile.cpp geo/Hash.cpp
  terrain/SyntheticHeight.cpp terrain/BakedHeight.cpp terrain/TileMesh.cpp terrain/TerrainEdits.cpp terrain/MeshCache.cpp
  store/Ops.cpp store/WorldStore.cpp
  runtime/BrushStroke.cpp runtime/EditJournal.cpp runtime/TileStreamer.cpp
)
target_include_directories(bobbin_forge PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/..")
find_package(Threads REQUIRED)
target_link_libraries(bobbin_forge PRIVATE forge_sqlite3 PUBLIC Threads::Threads)
target_compile_features(bobbin_forge PUBLIC cxx_std_20)
if(MSVC)
  target_compile_options(bobbin_forge PRIVATE /W4 /permissive- /utf-8)
else()
  target_compile_options(bobbin_forge PRIVATE -Wall -Wextra)
endif()

# M2 offline bridge. Opt in explicitly, without changing the engine or default builds.
add_executable(worldforge_lattice EXCLUDE_FROM_ALL
  "${WF_REPO}/tools/worldforge_bake/lattice.cpp")
target_link_libraries(worldforge_lattice PRIVATE bobbin_forge)
target_compile_features(worldforge_lattice PRIVATE cxx_std_20)
if(MSVC)
  target_compile_options(worldforge_lattice PRIVATE /W4 /permissive- /utf-8)
endif()

# Headless tree identity and interaction proof (M3/M4 preparation). Linked only by forge_tests: the
# runtime, launchers and every playable build are unchanged.
add_library(forge_trees STATIC
  ecology/NaturalSite.cpp ecology/TreeStand.cpp
  gameplay/Uuid7.cpp gameplay/Timber.cpp gameplay/TreeInteraction.cpp
)
target_link_libraries(forge_trees PUBLIC bobbin_forge)
if(MSVC)
  target_compile_options(forge_trees PRIVATE /W4 /permissive- /utf-8)
else()
  target_compile_options(forge_trees PRIVATE -Wall -Wextra)
endif()

# Headless systems for Codex to integrate (item wheel and later checkpoints). Linked only by forge_tests.
add_library(forge_systems STATIC
  gameplay/ItemWheel.cpp gameplay/Survival.cpp gameplay/MapView.cpp gameplay/Carpentry.cpp
  gameplay/Items.cpp gameplay/Forage.cpp gameplay/Campfire.cpp gameplay/TreeFall.cpp gameplay/Haul.cpp gameplay/RopeLine.cpp gameplay/Archery.cpp
  gameplay/Handwork.cpp gameplay/Groundwork.cpp gameplay/Framing.cpp gameplay/Joints.cpp gameplay/Species.cpp gameplay/Wildlife.cpp gameplay/FieldState.cpp gameplay/Camp.cpp gameplay/Field.cpp gameplay/FieldLife.cpp gameplay/Fixtures.cpp
  gameplay/Blazes.cpp
)
target_link_libraries(forge_systems PUBLIC forge_trees)

# Trial storage for the field systems. Linked only by forge_tests until the save scope is approved (D-32).
add_library(forge_field_store STATIC EXCLUDE_FROM_ALL store/FieldStore.cpp)
target_link_libraries(forge_field_store PUBLIC forge_systems PRIVATE forge_sqlite3)
if(MSVC)
  target_compile_options(forge_field_store PRIVATE /W4 /permissive- /utf-8)
endif()
if(MSVC)
  target_compile_options(forge_systems PRIVATE /W4 /permissive- /utf-8)
else()
  target_compile_options(forge_systems PRIVATE -Wall -Wextra)
endif()

add_executable(forge_tests
  "${WF_REPO}/tests/forge/forge_tests.cpp"
  "${WF_REPO}/tests/forge/test_geo.cpp"
  "${WF_REPO}/tests/forge/test_tiles.cpp"
  "${WF_REPO}/tests/forge/test_terrain.cpp"
  "${WF_REPO}/tests/forge/test_store.cpp"
  "${WF_REPO}/tests/forge/test_runtime.cpp"
  "${WF_REPO}/tests/forge/test_tree_sites.cpp"
  "${WF_REPO}/tests/forge/test_tree_interaction.cpp"
  "${WF_REPO}/tests/forge/TreeStore.cpp"
  "${WF_REPO}/tests/forge/test_tree_store.cpp"
  "${WF_REPO}/tests/forge/test_item_wheel.cpp"
  "${WF_REPO}/tests/forge/test_survival.cpp"
  "${WF_REPO}/tests/forge/test_map_view.cpp"
  "${WF_REPO}/tests/forge/test_carpentry.cpp"
  "${WF_REPO}/tests/forge/test_field_resources.cpp"
  "${WF_REPO}/tests/forge/test_archery.cpp"
  "${WF_REPO}/tests/forge/test_field_timber.cpp"
  "${WF_REPO}/tests/forge/test_field_wildlife.cpp"
  "${WF_REPO}/tests/forge/test_field.cpp"
  "${WF_REPO}/tests/forge/test_field_wood.cpp"
  "${WF_REPO}/tests/forge/test_field_handling.cpp"
  "${WF_REPO}/tests/forge/test_field_lashing.cpp"
  "${WF_REPO}/tests/forge/test_field_fixtures.cpp"
  "${WF_REPO}/tests/forge/test_field_fire.cpp"
  "${WF_REPO}/tests/forge/test_field_grow.cpp"
  "${WF_REPO}/tests/forge/test_field_cloth.cpp"
  "${WF_REPO}/tests/forge/test_field_joints.cpp"
  "${WF_REPO}/tests/forge/test_field_stump.cpp"
  "${WF_REPO}/tests/forge/test_field_ground.cpp"
  "${WF_REPO}/tests/forge/test_field_stack.cpp"
  "${WF_REPO}/tests/forge/test_field_camps.cpp"
  "${WF_REPO}/tests/forge/test_inland_reach.cpp"
  "${WF_REPO}/tests/forge/test_field_example.cpp"
  "${WF_REPO}/tests/forge/test_field_store.cpp"
)
target_link_libraries(forge_tests PRIVATE bobbin_forge forge_trees forge_systems forge_field_store forge_sqlite3)  # tests craft hostile save files
if(MSVC)
  target_compile_options(forge_tests PRIVATE /W4 /permissive- /utf-8)
endif()
add_test(NAME forge_tests COMMAND forge_tests --golden "${WF_REPO}/tests/forge/golden/m1a_golden.txt")
