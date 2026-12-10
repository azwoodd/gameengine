# Third-party sources come only from third_party/checkouts (scripts/fetch_deps.py, dependencies/lock.json).
# Nothing is downloaded at configure time. Options below are recorded in dependencies/lock.json.
set(BOBBIN_TP "${CMAKE_SOURCE_DIR}/third_party/checkouts")
foreach(dep DiligentCore SDL JoltPhysics meshoptimizer imgui json ozz-animation)
  if(NOT EXISTS "${BOBBIN_TP}/${dep}")
    message(FATAL_ERROR "Missing ${dep}. Run: python -B scripts/fetch_deps.py")
  endif()
endforeach()

set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)

# ---- Diligent Core: one primary backend per platform plus the G0 comparison backend ----------------
set(DILIGENT_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(DILIGENT_INSTALL_CORE OFF CACHE BOOL "" FORCE)
set(DILIGENT_NO_ARCHIVER ON CACHE BOOL "" FORCE)
set(DILIGENT_NO_OPENGL ON CACHE BOOL "" FORCE)
set(DILIGENT_NO_METAL ON CACHE BOOL "" FORCE)
set(DILIGENT_NO_WEBGPU ON CACHE BOOL "" FORCE)
if(WIN32 AND NOT MINGW)
  set(DILIGENT_NO_VULKAN ON CACHE BOOL "" FORCE)
  set(DILIGENT_NO_DIRECT3D11 OFF CACHE BOOL "" FORCE)
  set(DILIGENT_NO_DIRECT3D12 OFF CACHE BOOL "" FORCE)
else()
  # Linux dev builds and MinGW cross-builds (Diligent's D3D backends need ATL, which MinGW lacks).
  set(DILIGENT_NO_VULKAN OFF CACHE BOOL "" FORCE)
endif()
if(MINGW)
  # Diligent only detects MinGW from the generator name; with Ninja tell it explicitly (disables the
  # ATL-dependent DXC wrapper; HLSL is compiled to SPIR-V with glslang).
  set(MINGW_BUILD TRUE CACHE INTERNAL "Building with MinGW")
endif()
add_subdirectory("${BOBBIN_TP}/DiligentCore" "${CMAKE_BINARY_DIR}/tp/DiligentCore" EXCLUDE_FROM_ALL)

# ---- SDL3: window, input, gamepad ------------------------------------------------------------------
set(SDL_SHARED OFF CACHE BOOL "" FORCE)
set(SDL_STATIC ON CACHE BOOL "" FORCE)
set(SDL_TEST_LIBRARY OFF CACHE BOOL "" FORCE)
set(SDL_TESTS OFF CACHE BOOL "" FORCE)
set(SDL_EXAMPLES OFF CACHE BOOL "" FORCE)
set(SDL_INSTALL OFF CACHE BOOL "" FORCE)
set(SDL_CAMERA OFF CACHE BOOL "" FORCE)
set(SDL_GPU OFF CACHE BOOL "" FORCE)
set(SDL_RENDER OFF CACHE BOOL "" FORCE)
set(SDL_DIALOG OFF CACHE BOOL "" FORCE)
set(SDL_TRAY OFF CACHE BOOL "" FORCE)
add_subdirectory("${BOBBIN_TP}/SDL" "${CMAKE_BINARY_DIR}/tp/SDL" EXCLUDE_FROM_ALL)

# ---- Jolt Physics: double-precision positions, conservative CPU features, dynamic CRT -------------
set(DOUBLE_PRECISION ON CACHE BOOL "" FORCE)
set(USE_STATIC_MSVC_RUNTIME_LIBRARY OFF CACHE BOOL "" FORCE)
set(INTERPROCEDURAL_OPTIMIZATION OFF CACHE BOOL "" FORCE)
set(ENABLE_ALL_WARNINGS OFF CACHE BOOL "" FORCE)
set(ENABLE_INSTALL OFF CACHE BOOL "" FORCE)
set(OVERRIDE_CXX_FLAGS OFF CACHE BOOL "" FORCE)
set(USE_SSE4_1 ON CACHE BOOL "" FORCE)
set(USE_SSE4_2 ON CACHE BOOL "" FORCE)
set(USE_AVX OFF CACHE BOOL "" FORCE)
set(USE_AVX2 OFF CACHE BOOL "" FORCE)
set(USE_AVX512 OFF CACHE BOOL "" FORCE)
set(USE_F16C OFF CACHE BOOL "" FORCE)
set(USE_FMADD OFF CACHE BOOL "" FORCE)
set(USE_LZCNT OFF CACHE BOOL "" FORCE)
set(USE_TZCNT OFF CACHE BOOL "" FORCE)
set(CPP_RTTI_ENABLED ON CACHE BOOL "" FORCE)
set(CPP_EXCEPTIONS_ENABLED ON CACHE BOOL "" FORCE)
set(DEBUG_RENDERER_IN_DEBUG_AND_RELEASE ON CACHE BOOL "" FORCE)
set(PROFILER_IN_DEBUG_AND_RELEASE OFF CACHE BOOL "" FORCE)
set(GENERATE_DEBUG_SYMBOLS OFF CACHE BOOL "" FORCE)
# Jolt 5.6 GPU compute (hair) backends are not used; they would also compile shaders into the source tree.
set(JPH_USE_DX12 OFF CACHE BOOL "" FORCE)
set(JPH_USE_VK OFF CACHE BOOL "" FORCE)
set(JPH_USE_MTL OFF CACHE BOOL "" FORCE)
set(JPH_USE_CPU_COMPUTE OFF CACHE BOOL "" FORCE)
add_subdirectory("${BOBBIN_TP}/JoltPhysics/Build" "${CMAKE_BINARY_DIR}/tp/Jolt" EXCLUDE_FROM_ALL)

# ---- meshoptimizer (offline LOD tool) --------------------------------------------------------------
add_subdirectory("${BOBBIN_TP}/meshoptimizer" "${CMAKE_BINARY_DIR}/tp/meshoptimizer" EXCLUDE_FROM_ALL)

# ---- ozz-animation runtime + offline builders (procedural clips are built at load) -----------------
set(ozz_build_tools OFF CACHE BOOL "" FORCE)
set(ozz_build_fbx OFF CACHE BOOL "" FORCE)
set(ozz_build_gltf OFF CACHE BOOL "" FORCE)
set(ozz_build_data OFF CACHE BOOL "" FORCE)
set(ozz_build_samples OFF CACHE BOOL "" FORCE)
set(ozz_build_howtos OFF CACHE BOOL "" FORCE)
set(ozz_build_tests OFF CACHE BOOL "" FORCE)
set(ozz_build_msvc_rt_dll ON CACHE BOOL "" FORCE)
add_subdirectory("${BOBBIN_TP}/ozz-animation" "${CMAKE_BINARY_DIR}/tp/ozz" EXCLUDE_FROM_ALL)

# ---- Dear ImGui (core + SDL3 platform backend; rendering backend is ours on Diligent) ----------------
# Lua for sandboxed gameplay scripts: only the core and the safe libraries are built (no io, os, package or debug).
set(BOBBIN_LUA_FILES lapi lauxlib lbaselib lcode lctype ldebug ldo ldump lfunc lgc llex lmathlib lmem lobject lopcodes
  lparser lstate lstring lstrlib ltable ltablib ltm lundump lvm lzio)
list(TRANSFORM BOBBIN_LUA_FILES PREPEND "${BOBBIN_TP}/Lua/")
list(TRANSFORM BOBBIN_LUA_FILES APPEND ".c")
add_library(bobbin_lua STATIC ${BOBBIN_LUA_FILES})
target_include_directories(bobbin_lua PUBLIC "${BOBBIN_TP}/Lua")

set(IMGUI_DIR "${BOBBIN_TP}/imgui")
add_library(bobbin_imgui STATIC
  ${IMGUI_DIR}/imgui.cpp ${IMGUI_DIR}/imgui_draw.cpp ${IMGUI_DIR}/imgui_tables.cpp
  ${IMGUI_DIR}/imgui_widgets.cpp ${IMGUI_DIR}/backends/imgui_impl_sdl3.cpp)
target_include_directories(bobbin_imgui PUBLIC ${IMGUI_DIR} ${IMGUI_DIR}/backends)
target_link_libraries(bobbin_imgui PUBLIC SDL3::SDL3-static)

# ---- nlohmann/json (header only) ---------------------------------------------------------------------
add_library(bobbin_json INTERFACE)
target_include_directories(bobbin_json INTERFACE "${BOBBIN_TP}/json/single_include")
