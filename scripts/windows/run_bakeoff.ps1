<#
.SYNOPSIS
  Test E: GPU backend comparison. Wraps the method of scripts\backend_bakeoff.ps1 (same route, resolution,
  warm-up 30 s excluded, 60 s measured, 3 runs per backend, --no-vsync) and adds Vulkan.
  Backends (default): precompiled preview (bin\BobbinMill.exe in a release) -> vulkan only;
  MSVC build -> d3d11, d3d12, vulkan. Results: validation_evidence\bakeoff\<mode>-<W>x<H>\ + summary.json.

  Guarded (default) runs go through guard.py, which caps the job at 60 % CPU: frame times are then NOT
  representative of the PC. For gameplay benchmarks use -NoGuard (unguarded: no CPU/memory cap, still
  bounded by a timeout). Never compare guarded and unguarded numbers with each other.
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\run_bakeoff.ps1 -NoGuard
  ... -Engine "source\build\windows-runtime\engine\BobbinMill.exe" -World worlds\castlefield -NoGuard
#>
param([string]$Root, [string]$Engine, [string]$World, [string]$Route, [string[]]$Backends,
      [int]$Runs = 3, [int]$Width = 1920, [int]$Height = 1080, [int]$Warmup = 30, [int]$Duration = 90,
      [switch]$Fullscreen, [switch]$NoGuard, [string]$Out)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
$exe = Find-Engine $Root $Engine
if (-not $World) { $World = Join-Path $Root 'worlds\castlefield' } else { $World = (Resolve-Path -LiteralPath $World).Path }
if (-not $Route) { $Route = Find-FirstPath $Root @('tests\benchmarks\routes\castlefield_canal.json', 'benchmarks\routes\castlefield_canal.json') 'castlefield_canal.json' }
else { $Route = (Resolve-Path -LiteralPath $Route).Path }
$precompiled = (Test-IsRelease $Root) -and ($exe -ieq (Join-Path $Root 'bin\BobbinMill.exe'))
if (-not $Backends) { $Backends = $(if ($precompiled) { @('vulkan') } else { @('d3d11', 'd3d12', 'vulkan') }) }
if ($precompiled -and ($Backends | Where-Object { $_ -ne 'vulkan' })) {
    Write-Warning 'The precompiled preview contains only the Vulkan backend; d3d11/d3d12 runs are expected to fail (exit 5).'
}
$mode = $(if ($NoGuard) { 'unguarded' } else { 'guarded' })
if (-not $Out) { $Out = Get-EvidenceDir $Root ("bakeoff\{0}-{1}x{2}" -f $mode, $Width, $Height) }
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$timeout = $Duration + 210   # generous: world load + shader compilation + report

$runsInfo = @()
foreach ($backend in $Backends) {
    for ($i = 1; $i -le $Runs; $i++) {
        $stem = Join-Path $Out "$backend-run$i"
        $argList = @('--world', $World, '--backend', $backend, '--width', "$Width", '--height', "$Height", '--no-vsync',
                     '--camera-route', $Route, '--warmup', "$Warmup", '--duration', "$Duration", '--benchmark', 'bakeoff',
                     '--report', $stem, '--log', "$stem.log")
        $data = Join-Path $Root 'data'
        if (Test-Path -LiteralPath $data) { $argList = @('--data', $data) + $argList }
        if ($Fullscreen) { $argList += '--fullscreen' }
        Write-Host "== $backend run $i of $Runs ($mode, ${Width}x${Height})"
        $r = Invoke-EngineRun -Root $Root -Exe $exe -ArgList $argList -TimeoutSec $timeout -NoGuard:$NoGuard
        $m = Get-ExitMeaning $r.ExitCode
        if ($r.ExitCode -ne 0) { Write-Warning "$backend run $i exited with $($r.ExitCode): $m (see $stem.log)" }
        $runsInfo += [ordered]@{ backend = $backend; run = $i; exit_code = $r.ExitCode; meaning = $m; guarded = $r.Guarded;
                                 report = (Test-Path -LiteralPath "$stem.json") }
    }
}
Write-Json ([ordered]@{ mode = $mode; resolution = "${Width}x${Height}"; fullscreen = [bool]$Fullscreen;
                        warmup_s = $Warmup; duration_s = $Duration; route = (Split-Path -Leaf $Route);
                        world = (Split-Path -Leaf $World); engine = (Protect-Text $exe); precompiled_preview = $precompiled;
                        cpu_cap_note = $(if ($NoGuard) { 'no cap' } else { 'guard.py 60 % CPU job cap: not representative' });
                        runs = $runsInfo }) (Join-Path $Out 'bakeoff_runs.json')

$py = Find-Python
$sum = $null
foreach ($c in @('tools\scripts\summarize_bakeoff.py', 'scripts\summarize_bakeoff.py')) {
    if (Test-Path -LiteralPath (Join-Path $Root $c)) { $sum = Join-Path $Root $c; break }
}
if ($py -and $sum -and @($runsInfo | Where-Object { $_.report }).Count -gt 0) {
    $ErrorActionPreference = 'Continue'
    & $py.Exe @($py.Args) -B $sum $Out 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath (Join-Path $Out 'summary.txt')
} else {
    Write-Warning 'No summary: needs Python 3.12+ and at least one report. The per-run JSON reports are still in the folder.'
}
Write-Host "Results: $Out"
