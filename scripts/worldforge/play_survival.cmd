@echo off
setlocal
cd /d "%~dp0..\.."
set "PY=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
if not exist "%PY%" goto missing
echo Free World / Asye Game Engine. Close the game before the 60 minute guard limit.
set "LOGDIR=D:\WorldForge\logs\play"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
:picklog
set "SESSION=%LOGDIR%\guard-%RANDOM%-%RANDOM%.log"
if exist "%SESSION%" goto picklog
echo Launch %DATE% %TIME%>"%SESSION%"
if errorlevel 1 goto nolog
echo Session record "%SESSION%"
"%PY%" -B scripts\guard.py --timeout 3600 --memory-mib 4096 --cpu-percent 60 -- "%PY%" -I -B scripts\worldforge\expedition.py >>"%SESSION%" 2>&1
set "RESULT=%ERRORLEVEL%"
>>"%SESSION%" echo End %DATE% %TIME% exit %RESULT%
if not "%RESULT%"=="0" (
    type "%SESSION%"
    findstr /c:"physical memory pressure" "%SESSION%" >nul && (
        echo.
        echo The safety guard closed the game: the whole computer fell below 4 GB of free memory,
        echo or the 60 minutes were up. The game's own use is logged every 30 s as "memory:" above.
        echo Closing other programs before playing leaves it more room.
    )
    echo See "%SESSION%" and the trip log in D:\WorldForge\worlds.
    pause
    exit /b 1
)
exit /b 0
:nolog
echo Could not write the session record. Starting with console output only.
"%PY%" -B scripts\guard.py --timeout 3600 --memory-mib 4096 --cpu-percent 60 -- "%PY%" -I -B scripts\worldforge\expedition.py
exit /b %ERRORLEVEL%
:missing
echo Local Python 3.14 is required.
pause
exit /b 1
