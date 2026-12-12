@echo off
setlocal
set "WORLD=D:\WorldForge\worlds\loweswater-nature"
if not exist "%WORLD%\nature\manifest.json" goto missing
if not exist "%WORLD%\world.json" goto missing
if exist "%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe" set "PATH=%LOCALAPPDATA%\Python\pythoncore-3.14-64;%PATH%"
echo Loweswater nature pilot. F1 diagnostics, B brush. Exit before the 60 minute guard limit.
powershell.exe -NoProfile -File "%~dp0run_worldforge.ps1" -World "%WORLD%" -Backend d3d11
if errorlevel 1 (
    echo Guard or engine stopped. See the session log in "%WORLD%\logs".
    pause
    exit /b 1
)
exit /b 0
:missing
echo The Loweswater pilot is missing. See research\worldforge\LOWESWATER_VISUAL_PLAN.md.
pause
exit /b 1
