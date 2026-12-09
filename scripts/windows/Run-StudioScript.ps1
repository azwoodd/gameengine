<#
.SYNOPSIS
    Run a Studio command script (tests/studio/*.json) against a world, under preflight + scripts/guard.py.
.EXAMPLE
    .\scripts\windows\Run-StudioScript.ps1 -World C:\worlds\Castlefield-V15-Test -Script tests\studio\phase_a_castlefield.json -OutDir build\runtime-evidence\phaseA-d3d11
    Writes OutDir\results.json (every step, pass/fail, details), screenshots/inspections named by the script,
    report.json/csv telemetry and runtime.log. Exit 0 only when every step passed.
.EXAMPLE
    .\scripts\windows\Run-StudioScript.ps1 -World C:\worlds\Test -Inbox -OutDir build\runtime-evidence\mcp
    No script: Studio serves engine MCP requests (store\studio_inbox) until it is closed. -AllowQuit (tests only)
    lets a request close it.
#>
param([Parameter(Mandatory)][string]$World, [string]$Script = '', [Parameter(Mandatory)][string]$OutDir,
      [ValidateSet('d3d11', 'd3d12', 'vulkan')][string]$Backend = 'd3d11', [int]$Timeout = 600, [string]$GeoPreview = '',
      [switch]$Inbox, [switch]$AllowQuit)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $root
& powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\Test-Preflight.ps1"
if ($LASTEXITCODE -ne 0) { throw 'System busy; not launching.' }
$exe = "$root\build\windows-runtime\engine\BobbinMill.exe"
if (-not (Test-Path $exe)) { throw "Build the runtime first: $exe" }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$out = (Resolve-Path $OutDir).Path
$extra = @(); if ($GeoPreview) { $extra = @('--geo-preview', (Resolve-Path $GeoPreview).Path) }
if ($Script) { $extra += @('--studio-script', (Resolve-Path $Script).Path, '--studio-results', "$out\results.json") }
elseif (-not $Inbox) { throw 'Give -Script, or -Inbox to serve engine MCP requests.' }
if ($Inbox) { $extra += '--studio-inbox'; if ($AllowQuit) { $extra += '--studio-inbox-allow-quit' } }
$ErrorActionPreference = 'Continue'
& python -B scripts/guard.py --timeout $Timeout -- $exe --studio --world $World --backend $Backend --width 1280 --height 720 `
    --settings "$out\settings.json" --report "$out\report" --log "$out\runtime.log" @extra 2>&1 | ForEach-Object { "$_" } | Where-Object { $_ -match '"event"' }
$code = $LASTEXITCODE
Get-Content "$out\runtime.log" -ErrorAction SilentlyContinue | Select-String -Pattern 'studio step|studio:|error' | ForEach-Object { $_.Line }
Write-Output "studio exit: $code"
exit $code
