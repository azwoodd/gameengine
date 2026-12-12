@echo off
setlocal
cd /d "%~dp0..\.."
set "PY=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
if not exist "%PY%" goto missing
echo Bobbin Mill / Expedition. Close the game before the 60 minute guard limit.
"%PY%" -B scripts\guard.py --timeout 3600 --memory-mib 4096 --cpu-percent 60 -- "%PY%" -I -B scripts\worldforge\expedition.py
if errorlevel 1 (
    echo The guard or expedition stopped. See the session log in D:\WorldForge\worlds.
    pause
    exit /b 1
)
exit /b 0
:missing
echo Local Python 3.14 is required.
pause
exit /b 1
