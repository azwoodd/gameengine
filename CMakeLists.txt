cmake_minimum_required(VERSION 3.24)
project(BobbinMill VERSION 1.0 LANGUAGES C CXX)

# Product target: Windows x64 (D3D11/D3D12 via Diligent). Linux x64 (Vulkan) is a development and CI
# host only; see docs/decisions/ADR-009-linux-dev-host.md.
if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
  message(FATAL_ERROR "Bobbin Mill requires a 64-bit toolchain")
endif()

option(BOBBIN_RUNTIME "Build the graphical runtime and native tools (needs scripts/fetch_deps.py)" OFF)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(MSVC)
  set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreadedDLL")
endif()

enable_testing()

# --- v0.1/v0.2 contract probe (unchanged; MSVC/Windows SDK only: it uses BCRYPT_SHA256_ALG_HANDLE,
# which MinGW headers lack — cross builds use engine/app/probe.cpp, bobbin_probe) ---------------
if(WIN32 AND MSVC)
  add_executable(bobbin engine/main.cpp)
  target_compile_features(bobbin PRIVATE cxx_std_20)
  target_link_libraries(bobbin PRIVATE bcrypt)
  add_test(NAME mesh_fixture COMMAND bobbin "${CMAKE_CURRENT_SOURCE_DIR}/fixtures/golden/wedge.mesh")
endif()
add_executable(coordinate_test tests/coordinates.cpp)
target_compile_features(coordinate_test PRIVATE cxx_std_20)
add_test(NAME coordinates COMMAND coordinate_test "${CMAKE_CURRENT_SOURCE_DIR}/fixtures/golden/coordinates.tsv")

# WorldForge foundation library and tests. Standalone (no fetched dependencies), so it builds in every
# preset; see research/worldforge/M1A_PROPOSAL.md.
add_subdirectory(engine/forge)

if(BOBBIN_RUNTIME)
  include(cmake/Dependencies.cmake)
  add_subdirectory(engine)
endif()
