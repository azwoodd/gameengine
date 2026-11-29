<#
.SYNOPSIS
  Test A: starts the precompiled game in a window for a fixed time (default 20 s), then reports the exit code,
  its meaning and the renderer/adapter lines from the log. Writes validation_evidence\launch\.
  Stops the game itself after -TimeoutSec. Closing the window early is safe.
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\Run-LaunchCheck.ps1
#>
param([string]$Root, [string]$Engine, [string]$World, [int]$Seconds = 20, [int]$Width = 1280, [int]$Height = 720,
      [string]$Backend = '', [int]$TimeoutSec = 180)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
$exe = Find-Engine $Root $Engine
if (-not $World) { $World = Join-Path $Root 'worlds\castlefield' }
$out = Get-EvidenceDir $Root 'launch'
$stem = Join-Path $out 'launch'
$log = "$stem.log.txt"
$argList = @('--world', $World, '--width', "$Width", '--height', "$Height", '--duration', "$Seconds",
             '--report', $stem, '--log', $log)
$data = Join-Path $Root 'data'
if (Test-Path -LiteralPath $data) { $argList = @('--data', $data) + $argList }
if ($Backend) { $argList += @('--backend', $Backend) }

Write-Host "Starting $exe for $Seconds s (window $Width x $Height). Do not touch it; it closes by itself."
$code = Invoke-Bounded $exe $argList $TimeoutSec $Root
$meaning = Get-ExitMeaning $code
Write-Host "Exit code $code : $meaning"

$interesting = @()
if (Test-Path -LiteralPath $log) {
    $interesting = @(Select-String -LiteralPath $log -Pattern 'vulkan|adapter|driver|device|backend|renderer|error|fail' |
                     Select-Object -First 40 | ForEach-Object { $_.Line })
    $interesting | ForEach-Object { Write-Host "  log: $_" }
} else {
    Write-Warning "No log written at $log (the process may not have started: check antivirus / SmartScreen)."
}
$launcherLog = Join-Path $Root 'bobbin_log.txt'
if (Test-Path -LiteralPath $launcherLog) { Copy-Item -LiteralPath $launcherLog -Destination (Join-Path $out 'bobbin_log.txt') -Force }

if ($code -eq 5) {
    Write-Host ''
    Write-Host 'Renderer initialisation failed. For the Vulkan preview this usually means:'
    Write-Host '  1. The GPU driver is old or was installed without Vulkan: install the current driver from the GPU vendor.'
    Write-Host '  2. A Remote Desktop session or a display attached to a different GPU: run locally on the monitor attached to the GPU.'
    Write-Host '  3. An overlay/capture tool injecting a Vulkan layer: close overlays and retry.'
    Write-Host "  Send $log and validation_evidence\system\system_info.json (Collect-SystemInfo.ps1)."
}
Write-Json ([ordered]@{ exit_code = $code; meaning = $meaning; seconds = $Seconds; resolution = "${Width}x${Height}";
                        backend = $(if ($Backend) { $Backend } else { 'default' }); engine = (Protect-Text $exe);
                        report = $(if (Test-Path -LiteralPath "$stem.json") { 'launch.json' } else { $null });
                        log_lines = @($interesting | ForEach-Object { Protect-Text $_ }) }) (Join-Path $out 'launch_result.json')
Write-Host "Written: $out"
if ($code -ne 0) { exit 1 }
exit 0
