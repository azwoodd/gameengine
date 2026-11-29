@echo off
rem Bobbin Mill V1.0 development preview - starts the Castlefield world.
rem Requires a GPU driver with Vulkan 1.1+ (NVIDIA GTX 900 series or newer, AMD GCN or newer, Intel Gen9+).
setlocal
set "HERE=%~dp0"
cd /d "%HERE%"
"%HERE%bin\BobbinMill.exe" --world "%HERE%worlds\castlefield" --data "%HERE%data" --log "%HERE%bobbin_log.txt" %*
if errorlevel 1 (
  echo.
  echo Bobbin Mill exited with an error. See "%HERE%bobbin_log.txt" and docs\QUICKSTART_WINDOWS.md.
  pause
)
endlocal
