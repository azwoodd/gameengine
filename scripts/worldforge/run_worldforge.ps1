<#
.SYNOPSIS
  WorldForge M1b launcher: starts BobbinMill.exe in WorldForge mode on the synthetic planet-terrain world.
  Existing launchers, worlds and settings are not touched: the world folder holds its own save (saves\),
  cache (cache\), settings (config\) and logs (logs\). A new folder is created on first launch.

.EXAMPLE
  .\scripts\worldforge\run_worldforge.ps1                      # D3D11, 1600x900, guarded (60% CPU cap)
  .\scripts\worldforge\run_worldforge.ps1 -Backend d3d12
  .\scripts\worldforge\run_worldforge.ps1 -NoGuard             # uncapped CPU: representative frame rates

  Guarded sessions end after -TimeoutMinutes (default 60; the guard allows at most 3600 s, so 1-60). The guard
  stops the engine abruptly at that limit: edits already shown as saved are kept, edits still pending are lost
  (the same as a crash). Quit with Esc or close the window before then; use -NoGuard for longer sessions.

  In game: WASD move, Shift run, Space jump, mouse look, Tab frees the cursor, F1 diagnostics.
  B toggles the terrain brush; hold the left mouse button on the ground to edit; 1 Raise, 2 Lower, 3 Flatten,
  4 Smooth; [ and ] change the radius. Edits are saved in the background; closing the window saves the rest.
#>
param([string]$World = 'D:\WorldForge\worlds\synthetic-m1b',
      [ValidateSet('d3d11', 'd3d12')][string]$Backend = 'd3d11',
      [int]$Width = 1600, [int]$Height = 900, [switch]$NoGuard,
      [ValidateRange(1, 60)][int]$TimeoutMinutes = 60,  # scripts/guard.py accepts --timeout 1-3600 s
      [string[]]$Extra = @())
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$exe = Join-Path $root 'build\windows-runtime\engine\BobbinMill.exe'
if (-not (Test-Path $exe)) { throw "Engine not built: $exe (see research/worldforge/MILESTONE_LEDGER.md, M1b Reproduce)" }
New-Item -ItemType Directory -Force (Join-Path $World 'logs') | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$log = Join-Path $World "logs\session-$stamp.log"
$engineArgs = @('--worldforge', $World, '--backend', $Backend, '--width', "$Width", '--height', "$Height",
                '--report', (Join-Path $World "logs\session-$stamp"), '--log', $log) + $Extra
Write-Host "WorldForge: $World ($Backend). Log: $log"
if ($NoGuard) {
    & $exe @engineArgs
} else {
    $py = (Get-Command python.exe).Source
    & $py -B (Join-Path $root 'scripts\guard.py') --timeout ($TimeoutMinutes * 60) --memory-mib 4096 -- $exe @engineArgs
}
$code = $LASTEXITCODE
Write-Host "Engine exited with $code"
exit $code
