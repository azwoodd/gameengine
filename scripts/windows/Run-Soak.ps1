<#
.SYNOPSIS
  Test F: rendered streaming soak along a looping camera route, with --report.
  Stages: Smoke (60 s) -> Ten (10 min) -> Thirty (30 min). A stage only starts after the previous stage of the
  same world passed (override with -Force). Worlds: castlefield (castlefield_canal.json route) or synthetic
  (synthetic_rapid_loop.json). Results: validation_evidence\soak\<world>-<stage>.{json,csv,log,result.json}.

  To stop early: close the game window (the engine then ends normally and still writes its report), or press
  Ctrl+C in this console (the run is terminated; guarded runs are cleaned up by the guard's Job Object; no report).
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\Run-Soak.ps1 -Stage Smoke
  ... -Stage Ten ;  ... -Stage Thirty ;  ... -World synthetic -Stage Smoke
#>
param([ValidateSet('Smoke', 'Ten', 'Thirty')][string]$Stage = 'Smoke',
      [ValidateSet('castlefield', 'synthetic')][string]$World = 'castlefield',
      [string]$Root, [string]$Engine, [string]$Backend = '', [int]$Width = 1920, [int]$Height = 1080,
      [switch]$NoGuard, [switch]$Force)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
$exe = Find-Engine $Root $Engine
$worldDir = Join-Path $Root "worlds\$World"
if (-not (Test-Path -LiteralPath (Join-Path $worldDir 'store\active'))) { throw "$worldDir has no store\active" }
$routeName = $(if ($World -eq 'castlefield') { 'castlefield_canal.json' } else { 'synthetic_rapid_loop.json' })
$route = Find-FirstPath $Root @("tests\benchmarks\routes\$routeName", "benchmarks\routes\$routeName") $routeName
$seconds = @{ Smoke = 60; Ten = 600; Thirty = 1800 }[$Stage]
$previous = @{ Smoke = $null; Ten = 'Smoke'; Thirty = 'Ten' }[$Stage]
$out = Get-EvidenceDir $Root 'soak'

if ($previous -and -not $Force) {
    $prev = Join-Path $out ("{0}-{1}.result.json" -f $World, $previous.ToLower())
    $ok = $false
    if (Test-Path -LiteralPath $prev) { $ok = ((Get-Content -LiteralPath $prev -Raw | ConvertFrom-Json).result -eq 'PASS') }
    if (-not $ok) { throw "Run -Stage $previous -World $World first and make sure it passed ($prev). Use -Force to override." }
}

$stem = Join-Path $out ("{0}-{1}" -f $World, $Stage.ToLower())
foreach ($f in @("$stem.json", "$stem.csv")) { if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f } }
$argList = @('--world', $worldDir, '--width', "$Width", '--height', "$Height", '--camera-route', $route,
             '--duration', "$seconds", '--benchmark', "soak-$World-$($Stage.ToLower())", '--report', $stem, '--log', "$stem.log")
$data = Join-Path $Root 'data'
if (Test-Path -LiteralPath $data) { $argList = @('--data', $data) + $argList }
if ($Backend) { $argList += @('--backend', $Backend) }
Write-Host "Soak $Stage ($seconds s) on $World along $routeName. Leave the PC alone; close the window to stop early."
$started = Get-Date
$r = Invoke-EngineRun -Root $Root -Exe $exe -ArgList $argList -TimeoutSec ($seconds + 300) -NoGuard:$NoGuard
$elapsed = [math]::Round(((Get-Date) - $started).TotalSeconds, 1)

$result = [ordered]@{ world = $World; stage = $Stage; planned_s = $seconds; elapsed_s = $elapsed; exit_code = $r.ExitCode;
                      meaning = (Get-ExitMeaning $r.ExitCode); guarded = $r.Guarded; report = $null; result = 'FAIL'; reasons = @() }
if (Test-Path -LiteralPath "$stem.json") {
    $rep = Get-Content -LiteralPath "$stem.json" -Raw | ConvertFrom-Json
    $result.report = (Split-Path -Leaf "$stem.json")
    $a = $rep.assets
    $result.sim_seconds = $rep.sim_seconds
    $result.adapter = $rep.adapter
    $result.driver = $rep.driver
    $result.assets = $a
    if ($rep.PSObject.Properties.Name -contains 'metrics') { $result.metrics = $rep.metrics }
    if ($a.meshes_failed -or $a.collisions_failed -or $a.textures_failed) { $result.reasons += 'asset load failures in report' }
    if ([double]$rep.sim_seconds -lt ($seconds - 1)) { $result.reasons += "ended early at $($rep.sim_seconds) s (window closed?)" }
} else { $result.reasons += 'no report written' }
if ($r.ExitCode -ne 0) { $result.reasons += "exit $($r.ExitCode): $($result.meaning)" }
if ($result.reasons.Count -eq 0) { $result.result = 'PASS' }
Write-Json $result "$stem.result.json"
Write-Host "$($result.result): $World $Stage, exit $($r.ExitCode), $elapsed s. $($result.reasons -join '; ')"
Write-Host "Written: $stem.result.json (+ .json/.csv report, .log)"
if ($result.result -ne 'PASS') { exit 1 }
exit 0
