<#
.SYNOPSIS
  Test B (automated part): runs the six scripted Castlefield routes headless with Python 3.12+ and saves the
  console output plus per-route reports to validation_evidence\routes\. Exit code is run_routes.py's
  (0 all six passed, 1 a route failed/errored, 2 setup problem).
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\Run-Routes.ps1
  ... -Engine "build\windows-runtime\engine\BobbinMill.exe"   (MSVC build, from a source checkout)
#>
param([string]$Root, [string]$Engine, [int]$RouteTimeoutSec = 300)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
$py = Find-Python
if (-not $py) { throw 'Python 3.12 or newer was not found on PATH (python.exe or py.exe). Install it from python.org, then rerun.' }
$runner = Find-FirstPath $Root @('tools\scripts\run_routes.py', 'scripts\run_routes.py') 'run_routes.py'
$exe = Find-Engine $Root $Engine
$out = Get-EvidenceDir $Root 'routes'
$argList = @($py.Args) + @('-B', $runner, '--root', $Root, '--engine', $exe, '--out', $out, '--timeout', "$RouteTimeoutSec")
Write-Host "Python $($py.Version): $($py.Exe) $($argList -join ' ')"
$ErrorActionPreference = 'Continue'   # run_routes.py diagnostics go to stderr
$text = & $py.Exe @argList 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
$text | ForEach-Object { Write-Host $_ }
Set-Content -LiteralPath (Join-Path $out 'routes-windows.txt') -Encoding UTF8 `
    -Value (Protect-Text ((@("python $($py.Version)", "exit code $code") + $text) -join "`r`n"))
Write-Host "Written: $(Join-Path $out 'routes-windows.txt') and summary.json"
exit $code
