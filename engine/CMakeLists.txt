# Bobbin Mill runtime. bobbin_core has no graphics dependency (headless tests, tools); bobbin_runtime
# adds the Diligent renderer, SDL input and gameplay.
add_library(bobbin_core STATIC
  core/Core.cpp core/Math.cpp core/Settings.cpp
  assets/Payloads.cpp
  world/Revision.cpp
  world/WindowPictures.cpp
  script/ScriptHost.cpp
)
target_include_directories(bobbin_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_include_directories(bobbin_core PRIVATE "${BOBBIN_TP}/stb")
target_link_libraries(bobbin_core PRIVATE bobbin_lua)
target_link_libraries(bobbin_core PUBLIC bobbin_json)
target_compile_features(bobbin_core PUBLIC cxx_std_20)
if(WIN32)
  target_compile_definitions(bobbin_core PUBLIC NOMINMAX WIN32_LEAN_AND_MEAN _CRT_SECURE_NO_WARNINGS)
  target_link_libraries(bobbin_core PUBLIC psapi dbghelp)
endif()

add_library(bobbin_runtime STATIC
  physics/Physics.cpp
  world/AssetManager.cpp world/World.cpp world/CandidatePrep.cpp
  render/Renderer.cpp
  anim/CharacterAnim.cpp
  anim/SkinnedMesh.cpp
  gameplay/Input.cpp gameplay/Character.cpp gameplay/Vehicle.cpp gameplay/CameraRig.cpp
  gameplay/Interiors.cpp gameplay/Water.cpp gameplay/Save.cpp gameplay/Game.cpp gameplay/Traffic.cpp gameplay/Pedestrians.cpp
  app/Diagnostics.cpp app/Benchmark.cpp
)
target_link_libraries(bobbin_runtime PUBLIC bobbin_core Jolt ozz_animation ozz_animation_offline ozz_base bobbin_imgui
  SDL3::SDL3-static Diligent-GraphicsTools Diligent-Common)
if(WIN32 AND NOT MINGW)
  target_link_libraries(bobbin_runtime PUBLIC Diligent-GraphicsEngineD3D11-static Diligent-GraphicsEngineD3D12-static dxgi)
elseif(WIN32)
  target_link_libraries(bobbin_runtime PUBLIC Diligent-GraphicsEngineVk-static dxgi)
else()
  target_link_libraries(bobbin_runtime PUBLIC Diligent-GraphicsEngineVk-static)
endif()
if(TARGET volk::volk_headers)
  target_link_libraries(bobbin_runtime PRIVATE volk::volk_headers)  # Vulkan memory-budget/driver queries
endif()

add_executable(BobbinMill app/main.cpp app/WorldForgeRuntime.cpp app/WorldForgePack.cpp app/WorldForgeNature.cpp app/Vista.cpp)  # WorldForge: opt-in (--worldforge)
# Preserve the established build target and diagnostic scripts during the rename.
set_target_properties(BobbinMill PROPERTIES OUTPUT_NAME FreeWorld)
add_custom_command(TARGET BobbinMill POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy_if_different "$<TARGET_FILE:BobbinMill>"
          "$<TARGET_FILE_DIR:BobbinMill>/BobbinMill${CMAKE_EXECUTABLE_SUFFIX}")
target_sources(BobbinMill PRIVATE app/FieldAudio.cpp app/Expedition.cpp app/ExpeditionGround.cpp app/ExpeditionSurvival.cpp app/ExpeditionCamp.cpp app/ExpeditionTimber.cpp app/ExpeditionJoinery.cpp app/ExpeditionField.cpp app/ExpeditionBow.cpp app/ExpeditionArt.cpp app/ExpeditionHud.cpp app/ExpeditionStore.cpp)
target_link_libraries(BobbinMill PRIVATE bobbin_runtime bobbin_forge forge_systems forge_sqlite3)
set(expedition_icons "${CMAKE_CURRENT_SOURCE_DIR}/../scripts/worldforge/art/items.png")
set_property(TARGET BobbinMill APPEND PROPERTY LINK_DEPENDS "${expedition_icons}")
add_custom_command(TARGET BobbinMill POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy_if_different "${expedition_icons}" "$<TARGET_FILE_DIR:BobbinMill>/expedition-items.png")
# the six built-in window rooms, next to the executable
add_custom_command(TARGET BobbinMill POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy_directory "${CMAKE_CURRENT_SOURCE_DIR}/../blender_addon/textures/window"
          "$<TARGET_FILE_DIR:BobbinMill>/window_pictures")
target_include_directories(BobbinMill PRIVATE "${BOBBIN_TP}/stb")
if(WIN32)
  # Console subsystem keeps logs visible during development; Launch_Game.cmd starts it normally.
  set_target_properties(BobbinMill PROPERTIES VS_DEBUGGER_WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}")
endif()

# Headless probe for revision stores (no GPU): validates every object and reports a JSON summary.
add_executable(bobbin_probe app/probe.cpp)
target_link_libraries(bobbin_probe PRIVATE bobbin_runtime)

add_executable(runtime_tests ../tests/native/runtime_tests.cpp)
target_link_libraries(runtime_tests PRIVATE bobbin_runtime forge_systems)
add_test(NAME runtime_tests COMMAND runtime_tests "${CMAKE_SOURCE_DIR}")

add_executable(streaming_tests ../tests/native/streaming_tests.cpp)
target_link_libraries(streaming_tests PRIVATE bobbin_runtime)
add_test(NAME streaming_tests COMMAND streaming_tests "${CMAKE_SOURCE_DIR}")

# V1.5 metadata-only explorer and catalogue tests. No renderer or physics linkage.
add_executable(bobbin_catalogue studio/catalogue_main.cpp)
target_link_libraries(bobbin_catalogue PRIVATE bobbin_core)
add_executable(studio_catalogue_tests ../tests/native/studio_catalogue_tests.cpp)
target_link_libraries(studio_catalogue_tests PRIVATE bobbin_core)
add_test(NAME studio_catalogue_tests COMMAND studio_catalogue_tests)

# Native independent metadata explorer; GPU used only to present UI.
add_executable(BobbinMillExplorer studio/explorer_main.cpp)
target_link_libraries(BobbinMillExplorer PRIVATE bobbin_runtime)
target_include_directories(BobbinMillExplorer PRIVATE "${BOBBIN_TP}/stb")  # V1.5: --screenshot evidence

# WorldForge M1b measurement (not a test): terrain collision, mesh versus heightfield. Physics is unchanged.
add_executable(worldforge_collision_bench ../tests/native/worldforge_collision_bench.cpp)
target_link_libraries(worldforge_collision_bench PRIVATE bobbin_runtime bobbin_forge)

# WorldForge M2 pack reader and terrain identity. No renderer or physics linkage.
add_executable(worldforge_pack_tests ../tests/native/worldforge_pack_tests.cpp app/WorldForgePack.cpp)
target_link_libraries(worldforge_pack_tests PRIVATE bobbin_core bobbin_forge)
add_test(NAME worldforge_pack_tests COMMAND worldforge_pack_tests "${CMAKE_BINARY_DIR}/worldforge_pack_tests.scratch")

# Test the production writer in a dedicated process. SQLite hooks live only in the probe.
add_executable(camp_probe ../tests/native/camp_probe.cpp app/ExpeditionStore.cpp)
target_link_libraries(camp_probe PRIVATE bobbin_core forge_trees forge_sqlite3)

# HUD bearings against the real CameraRig. Headless, no physics world or renderer.
add_executable(map_probe ../tests/native/map_probe.cpp gameplay/CameraRig.cpp)
target_link_libraries(map_probe PRIVATE bobbin_core forge_systems)

# Tree placement seen from two neighbouring landings, for scripts/worldforge/check_landing.py. Headless.
add_executable(landing_probe ../tests/native/landing_probe.cpp app/ExpeditionStore.cpp app/WorldForgePack.cpp)
target_link_libraries(landing_probe PRIVATE bobbin_core forge_trees forge_sqlite3)
