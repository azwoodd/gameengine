# Bobbin Mill offline asset tools: bobbin_meshtool (meshoptimizer) and bobbin_texc (DirectXTex + stb_image).
#
#   cmake -S tools/native -B build/tools -G Ninja -DCMAKE_BUILD_TYPE=Release
#   cmake --build build/tools -j2
#
# Standalone project: it does not depend on the engine build. It uses the pinned sources in
# third_party/checkouts (never modified). On non-Windows hosts DirectXTex requires the DirectXMath and
# DirectX-Headers CMake packages; both are header-only and are configured and installed once, at configure
# time, into a build-local prefix (${CMAKE_BINARY_DIR}/prefix).
cmake_minimum_required(VERSION 3.24)
project(bobbin_tools VERSION 1.0.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
# Dynamic CRT (/MD, /MDd) on MSVC, matching the engine build.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>DLL")
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

set(BOBBIN_TP "${CMAKE_CURRENT_SOURCE_DIR}/../../third_party/checkouts" CACHE PATH "Pinned third-party checkouts")
get_filename_component(BOBBIN_TP "${BOBBIN_TP}" ABSOLUTE)
# DirectXMath and DirectX-Headers are only needed where DirectXTex requires them as CMake packages
# (MinGW and non-Windows hosts; DirectXTex CMakeLists: find_package(... REQUIRED) under MINGW OR NOT WIN32).
# MSVC builds use the copies in the Windows SDK, matching dependencies/pins.json "platforms": ["linux"]
# (V1.2 Windows correction W05: the unconditional check broke native MSVC configuration).
set(bobbin_tool_deps meshoptimizer DirectXTex stb)
if(MINGW OR NOT WIN32)
  list(APPEND bobbin_tool_deps DirectXMath DirectX-Headers)
endif()
foreach(dep ${bobbin_tool_deps})
  if(NOT EXISTS "${BOBBIN_TP}/${dep}")
    message(FATAL_ERROR "Missing pinned checkout ${BOBBIN_TP}/${dep} (run: python -B scripts/fetch_deps.py)")
  endif()
endforeach()

# ---- meshoptimizer ---------------------------------------------------------------------------------
set(MESHOPT_INSTALL OFF CACHE BOOL "" FORCE)
set(MESHOPT_BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
add_subdirectory("${BOBBIN_TP}/meshoptimizer" "${CMAKE_BINARY_DIR}/tp/meshoptimizer" EXCLUDE_FROM_ALL)

# ---- DirectXMath / DirectX-Headers packages (non-Windows only) -------------------------------------
if(MINGW OR NOT WIN32)
  set(BOBBIN_DX_PREFIX "${CMAKE_BINARY_DIR}/prefix")
  # Cross builds: configure the header packages for the target too (no WSL stubs on MinGW).
  set(bobbin_dep_toolchain "")
  if(CMAKE_TOOLCHAIN_FILE)
    set(bobbin_dep_toolchain "-DCMAKE_TOOLCHAIN_FILE=${CMAKE_TOOLCHAIN_FILE}")
  endif()
  foreach(dep DirectXMath DirectX-Headers)
    set(stamp "${BOBBIN_DX_PREFIX}/.${dep}.installed")
    if(NOT EXISTS "${stamp}")
      message(STATUS "Installing header package ${dep} into ${BOBBIN_DX_PREFIX}")
      set(dep_build "${CMAKE_BINARY_DIR}/prefix-build/${dep}")
      execute_process(
        COMMAND "${CMAKE_COMMAND}" -S "${BOBBIN_TP}/${dep}" -B "${dep_build}" -G "${CMAKE_GENERATOR}"
                "-DCMAKE_INSTALL_PREFIX=${BOBBIN_DX_PREFIX}" -DCMAKE_BUILD_TYPE=Release
                "-DCMAKE_C_COMPILER=${CMAKE_C_COMPILER}" "-DCMAKE_CXX_COMPILER=${CMAKE_CXX_COMPILER}"
                ${bobbin_dep_toolchain}
                -DBUILD_TESTING=OFF -DDXHEADERS_BUILD_TEST=OFF -DDXHEADERS_BUILD_GOOGLE_TEST=OFF
                -DDXHEADERS_INSTALL=ON
        RESULT_VARIABLE rc OUTPUT_VARIABLE out ERROR_VARIABLE out)
      if(NOT rc EQUAL 0)
        message(FATAL_ERROR "Configuring ${dep} failed:\n${out}")
      endif()
      execute_process(COMMAND "${CMAKE_COMMAND}" --build "${dep_build}" --target install -j 2
                      RESULT_VARIABLE rc OUTPUT_VARIABLE out ERROR_VARIABLE out)
      if(NOT rc EQUAL 0)
        message(FATAL_ERROR "Installing ${dep} failed:\n${out}")
      endif()
      file(TOUCH "${stamp}")
    endif()
  endforeach()
  list(PREPEND CMAKE_PREFIX_PATH "${BOBBIN_DX_PREFIX}")
  set(directxmath_DIR "${BOBBIN_DX_PREFIX}/share/directxmath" CACHE PATH "" FORCE)
  set(directx-headers_DIR "${BOBBIN_DX_PREFIX}/share/directx-headers" CACHE PATH "" FORCE)
endif()

# ---- DirectXTex (CPU paths only) -------------------------------------------------------------------
set(BUILD_TOOLS OFF CACHE BOOL "" FORCE)
set(BUILD_SAMPLE OFF CACHE BOOL "" FORCE)
set(BUILD_DX11 OFF CACHE BOOL "" FORCE)
set(BUILD_DX12 OFF CACHE BOOL "" FORCE)
set(BC_USE_OPENMP OFF CACHE BOOL "" FORCE)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(ENABLE_OPENEXR_SUPPORT OFF CACHE BOOL "" FORCE)
set(ENABLE_LIBJPEG_SUPPORT OFF CACHE BOOL "" FORCE)
set(ENABLE_LIBPNG_SUPPORT OFF CACHE BOOL "" FORCE)
set(BUILD_TESTING OFF CACHE BOOL "" FORCE)
add_subdirectory("${BOBBIN_TP}/DirectXTex" "${CMAKE_BINARY_DIR}/tp/DirectXTex" EXCLUDE_FROM_ALL)
if(NOT WIN32)
  # DirectXMath includes <sal.h>, which only the Windows SDK (and MinGW) ship; supply empty annotation macros.
  target_include_directories(DirectXTex SYSTEM PUBLIC "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/compat>")
endif()

# ---- tools -----------------------------------------------------------------------------------------
find_package(Threads REQUIRED)

function(bobbin_tool name)
  add_executable(${name} ${ARGN})
  target_include_directories(${name} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
  if(MSVC)
    target_compile_options(${name} PRIVATE /W4 /permissive- /utf-8 /EHsc)
    target_compile_definitions(${name} PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN _CRT_SECURE_NO_WARNINGS)
  else()
    target_compile_options(${name} PRIVATE -Wall -Wextra)
  endif()
  set_target_properties(${name} PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")
endfunction()

bobbin_tool(bobbin_meshtool src/meshtool.cpp)
target_link_libraries(bobbin_meshtool PRIVATE meshoptimizer)

bobbin_tool(bobbin_texc src/texc.cpp src/stb_impl.cpp)
target_include_directories(bobbin_texc PRIVATE "${BOBBIN_TP}/stb")
target_link_libraries(bobbin_texc PRIVATE DirectXTex Threads::Threads)
