# Bobbin Mill V1.1 — Windows quick start (development preview)

1. Extract `Engine_V1.1.zip` anywhere (paths with spaces are fine). No installer, no Visual Studio,
   Python or Blender is needed to play.
2. Double-click `Launch_Game.cmd`. You spawn on the Rochdale Canal towpath in Castlefield,
   Manchester (generated from Environment Agency LIDAR 2022 and OpenStreetMap-derived Overture data).
3. Click inside the window to capture the mouse; `Tab`/`Esc` releases it.

Requirements: Windows 10/11 x64, a GPU and driver with Vulkan 1.1 or newer (any recent NVIDIA, AMD or
Intel driver installs `vulkan-1.dll`), 8 GB RAM. This preview binary uses Diligent's **Vulkan** backend
because it was cross-compiled without MSVC (see docs/decisions/REGISTER.md ADR-012). The D3D11/D3D12
build is produced from `source/` with Visual Studio (see `docs/BUILD_WINDOWS.md`).

Useful options (append to the command line or to `Launch_Game.cmd`):
`--width 1920 --height 1080`, `--fullscreen`, `--no-vsync`, `--time 21` (time of day), `--lod-error 2`
(more aggressive LOD), `--world worlds\synthetic` (benchmark city).

If the window does not open, read `bobbin_log.txt` next to the launcher. Common causes: no Vulkan
driver (update the GPU driver), or the world folder was moved without its `store\` directory.
