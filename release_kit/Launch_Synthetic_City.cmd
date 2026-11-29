@echo off
rem Synthetic 1 km2 benchmark city (NOT real geography).
setlocal
set "HERE=%~dp0"
cd /d "%HERE%"
"%HERE%bin\BobbinMill.exe" --world "%HERE%worlds\synthetic" --data "%HERE%data" --log "%HERE%bobbin_synthetic_log.txt" %*
if errorlevel 1 pause
endlocal
