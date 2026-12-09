<#
.SYNOPSIS
    V1.5 Phase A gate on a COPIED world: Studio selection -> WorldBuilder isolated Blender session -> geometry edit
    -> preview/apply -> Publish Selected (Delta) with Studio running -> runtime ack + hot reload -> rollback.
.DESCRIPTION
    The world is written (studio_sessions/, WorldBuilder state, new store revisions, then a rollback), so it must
    be a disposable copy: create an empty file named BOBBINMILL_TEST_COPY in its root to allow this script.
    The world's .blend is opened but never saved; working files go to -Work.

    Stages (default All = Select, Prepare, Live):
      Candidates  dry-run the real publisher to list placements whose meshes are in sync with the active revision
                  (an edit of anything else would also publish the scene's other unpublished work)
      Select      Studio selects -Placement, inspects it and sends it to WorldBuilder (store/studio_selection.json)
      Prepare     Blender: export session, edit (+3 m on the top vertices), preview + apply + plan review
      Live        ONE guarded job tree: Studio runs the hot-reload script while a light Blender publishes the
                  reviewed Delta and then rolls it back (Studio and a full-scene Blender together would cross the
                  guard's 4 GiB free-memory floor on a 16 GB machine; the Delta document must equal the reviewed one)
    Evidence: -Work\*.json, -Work\*.log, -Work\studio-select\, -Work\studio-live\ (results.json, screenshots).
.EXAMPLE
    .\scripts\windows\Run-StudioRoundTrip.ps1 -World C:\worlds\Castlefield-V15-Test -Placement b61a4d97-83d7-41ca-9a9b-8a5742a91bfd
#>
param([Parameter(Mandatory)][string]$World, [string]$Placement = '', [string]$Blend = '', [string]$Work = '',
      [string]$Blender = 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe',
      [ValidateSet('d3d11', 'd3d12')][string]$Backend = 'd3d11',
      [ValidateSet('All', 'Candidates', 'Select', 'Prepare', 'Live', 'LiveInner')][string]$Stage = 'All')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $root
$World = (Resolve-Path $World).Path
if (-not (Test-Path "$World\BOBBINMILL_TEST_COPY")) {
    throw "$World is not marked as a disposable test copy (create an empty BOBBINMILL_TEST_COPY file in a COPY of the world)"
}
if (-not $Blend) {
    $blends = @(Get-ChildItem $World -Filter *.blend -File | Where-Object Extension -eq '.blend')
    if ($blends.Count -ne 1) { throw "Pass -Blend: $($blends.Count) .blend files in $World" }
    $Blend = $blends[0].FullName
}
if ($Stage -ne 'Candidates' -and -not $Placement) { throw 'Pass -Placement (see -Stage Candidates)' }
if (-not $Work) { $Work = "$root\build\roundtrip\" + $(if ($Placement) { $Placement.Substring(0, 8) } else { 'candidates' }) }
New-Item -ItemType Directory -Force $Work, "$Work\profile\config", "$Work\profile\scripts", "$Work\profile\ext" | Out-Null
$exe = "$root\build\windows-runtime\engine\BobbinMill.exe"

function Assert-Clear { & powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\Test-Preflight.ps1"; if ($LASTEXITCODE -ne 0) { throw 'System busy; not starting.' } }

function Invoke-Phase([string]$Phase, [switch]$Inner) {
    # Isolated Blender profile: never touches the user's preferences or installed add-ons.
    $env:BLENDER_USER_CONFIG = "$Work\profile\config"; $env:BLENDER_USER_SCRIPTS = "$Work\profile\scripts"
    $env:BLENDER_USER_EXTENSIONS = "$Work\profile\ext"; $env:BOBBIN_ENGINE_DIR = $root
    $env:BOBBIN_EXPECT_ACK = if ($Inner) { '1' } else { '0' }
    $cmd = @($Blender, '--background', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1',
             '--python', "$root\tests\blender_studio_roundtrip_real.py", '--', $Phase, $World, $Work, $(if ($Placement) { $Placement } else { 'none' }), $Blend)
    Remove-Item "$Work\$Phase.log" -ErrorAction SilentlyContinue
    $ErrorActionPreference = 'Continue'
    if ($Inner) { & $cmd[0] $cmd[1..($cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" } | ForEach-Object { Add-Content -Encoding utf8 "$Work\$Phase.log" $_; if ($_ -match 'PASS|Error|Traceback|assert|DIFF') { Write-Host $_ } } }
    else {
        Assert-Clear
        & python -B scripts/guard.py --timeout 1800 -- @cmd 2>&1 | ForEach-Object { "$_" } | ForEach-Object { Add-Content -Encoding utf8 "$Work\$Phase.log" $_; if ($_ -match 'PASS|Error|Traceback|assert|DIFF|"event"|  [0-9a-f]{8}-') { Write-Host $_ } }
    }
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    Write-Host "blender phase $Phase exit: $code"
    if ($code -ne 0) { throw "phase $Phase failed (see $Work\$Phase.log)" }
}

function Write-StudioScript([string]$Template, [string]$Path) {
    $revision = (Get-Content "$World\store\active" -Raw).Trim()
    $text = (Get-Content "$root\tests\studio\$Template" -Raw).Replace('{{PLACEMENT}}', $Placement).Replace('{{REVISION}}', $revision)
    New-Item -ItemType Directory -Force (Split-Path $Path) | Out-Null
    [IO.File]::WriteAllText($Path, $text)
    return $Path
}

if ($Stage -eq 'Candidates') { Invoke-Phase candidates; exit 0 }

if ($Stage -in 'All', 'Select') {
    $script = Write-StudioScript 'roundtrip_select.json' "$Work\studio-select\script.json"
    & powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\Run-StudioScript.ps1" -World $World -Script $script `
        -OutDir "$Work\studio-select" -Backend $Backend -Timeout 300
    if ($LASTEXITCODE -ne 0) { throw 'Studio selection failed' }
}
if ($Stage -in 'All', 'Prepare') { foreach ($p in 'export', 'edit', 'apply') { Invoke-Phase $p } }
if ($Stage -in 'All', 'Live') {
    Assert-Clear
    $inner = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $PSCommandPath, '-Stage', 'LiveInner', '-World', $World,
               '-Placement', $Placement, '-Blend', $Blend, '-Work', $Work, '-Blender', $Blender, '-Backend', $Backend)
    $ErrorActionPreference = 'Continue'
    & python -B scripts/guard.py --timeout 1800 -- "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" @inner 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    Write-Output "live round trip exit: $code"
    exit $code
}
if ($Stage -ne 'LiveInner') { exit 0 }

# ---- LiveInner: runs inside the guard's job object (every child below inherits its limits) -------------------
$out = "$Work\studio-live"
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
$script = Write-StudioScript 'roundtrip_hot_reload.json' "$out\script.json"
$waits = @(); $i = 0
foreach ($s in (Get-Content -Raw $script | ConvertFrom-Json).steps) { if ($s.do -eq 'wait_revision') { $waits += $i }; $i++ }
if ($waits.Count -ne 2) { throw 'hot-reload script needs exactly two wait_revision steps' }
$results = "$out\results.json"
$studio = Start-Process -FilePath $exe -PassThru -ArgumentList @('--studio', '--world', $World, '--backend', $Backend,
    '--width', '1280', '--height', '720', '--settings', "$out\settings.json", '--studio-script', $script,
    '--studio-results', $results, '--report', "$out\report", '--log', "$out\runtime.log")

function Wait-Steps([int]$n, [int]$timeout) {
    $end = (Get-Date).AddSeconds($timeout)
    while ((Get-Date) -lt $end) {
        if ($studio.HasExited) { throw "Studio exited (code $($studio.ExitCode)) before step $n" }
        $r = $null
        try { $r = Get-Content -Raw $results -ErrorAction Stop | ConvertFrom-Json } catch { }
        if ($r) {
            if ($r.failed) { throw "Studio step failed: $(($r.steps | Select-Object -Last 1 | ConvertTo-Json -Compress -Depth 4))" }
            if (@($r.steps).Count -ge $n) { return }
        }
        Start-Sleep -Milliseconds 500
    }
    throw "Studio did not reach step $n within $timeout s"
}
try {
    Wait-Steps $waits[0] 240
    Write-Host 'studio is waiting on the original revision: publishing'
    Invoke-Phase publish -Inner
    Wait-Steps $waits[1] 300
    Write-Host 'studio captured the edited revision: rolling back'
    Invoke-Phase rollback -Inner
    if (-not $studio.WaitForExit(240000)) { throw 'Studio did not finish its script' }
} finally {
    if (-not $studio.HasExited) { Stop-Process -Id $studio.Id -Force; Write-Host 'stopped studio' }
}
$r = Get-Content -Raw $results | ConvertFrom-Json
Write-Host "studio exit $($studio.ExitCode); failed=$($r.failed) completed=$($r.completed) steps=$(@($r.steps).Count)"
if ($r.failed -or -not $r.completed -or $studio.ExitCode -ne 0) { exit 1 }
exit 0
