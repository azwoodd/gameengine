<#
.SYNOPSIS
  Checks an extracted Engine_V1.x folder: the expected top-level files exist, and every file listed in
  release_manifest.json is present with the recorded size and SHA-256. Optionally checks the downloaded
  ZIPs against SHA256SUMS.txt. Writes validation_evidence\layout\layout_check.{txt,json}. Exit 0 = all good.
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\Test-ReleaseLayout.ps1
  ... -SumsFile "C:\Downloads\SHA256SUMS.txt"   (also verifies Engine_V1.0.zip / WorldBuilder_V1.0.zip next to it)
#>
param([string]$Root, [string]$SumsFile)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
if (-not (Test-IsRelease $Root)) { throw "$Root has no release_manifest.json: run this inside the extracted Engine_V1.x folder" }
$out = Get-EvidenceDir $Root 'layout'
$lines = New-Object System.Collections.Generic.List[string]
$problems = 0

$expected = @('Launch_Game.cmd', 'Launch_Synthetic_City.cmd', 'bin\BobbinMill.exe', 'bin\bobbin_probe.exe',
              'worlds\castlefield\store\active', 'worlds\synthetic\store\active', 'data',
              'tests\routes', 'tests\benchmarks\routes\castlefield_canal.json',
              'tests\benchmarks\routes\synthetic_rapid_loop.json', 'tools\scripts\run_routes.py',
              'tools\scripts\guard.py', 'docs\QUICKSTART_WINDOWS.md', 'docs\CONTROLS.md', 'LICENSES\NOTICE.md')
foreach ($rel in $expected) {
    if (Test-Path -LiteralPath (Join-Path $Root $rel)) { $lines.Add("OK       $rel") }
    else { $lines.Add("MISSING  $rel"); $problems++ }
}

$manifest = Get-Content -LiteralPath (Join-Path $Root 'release_manifest.json') -Raw | ConvertFrom-Json
$checked = 0; $missing = 0; $mismatch = 0
foreach ($f in $manifest.files) {
    $p = Join-Path $Root ($f.path -replace '/', '\')
    $checked++
    if (-not (Test-Path -LiteralPath $p)) { $missing++; $lines.Add("MISSING  $($f.path)"); continue }
    $len = (Get-Item -LiteralPath $p).Length
    $h = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($len -ne [int64]$f.bytes -or $h -ne $f.sha256) {
        $mismatch++
        $lines.Add("CHANGED  $($f.path) (bytes $len vs $($f.bytes), sha256 $h vs $($f.sha256))")
    }
}
$problems += $missing + $mismatch

$zipResults = @()
if ($SumsFile) {
    $sumsDir = Split-Path -Parent (Resolve-Path -LiteralPath $SumsFile).Path
    foreach ($l in Get-Content -LiteralPath $SumsFile) {
        if ($l -notmatch '^([0-9a-fA-F]{64})\s+\*?(.+)$') { continue }
        $zip = Join-Path $sumsDir $Matches[2].Trim()
        if (-not (Test-Path -LiteralPath $zip)) { $lines.Add("ZIP-ABSENT $($Matches[2])"); continue }
        $zh = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
        $ok = ($zh -eq $Matches[1].ToLowerInvariant())
        if (-not $ok) { $problems++ }
        $zipResults += [ordered]@{ file = $Matches[2].Trim(); ok = $ok; sha256 = $zh }
        $lines.Add(("{0} {1} {2}" -f ($(if ($ok) { 'ZIP-OK  ' } else { 'ZIP-BAD ' }), $Matches[2].Trim(), $zh)))
    }
}

$summary = [ordered]@{ root_name = (Split-Path -Leaf $Root); version = $manifest.version; commit = $manifest.commit;
    built_with = $manifest.built_with; manifest_files = $checked; missing = $missing; changed = $mismatch;
    expected_paths_missing = @($lines | Where-Object { $_ -like 'MISSING  *' }).Count - $missing;
    zips = $zipResults; problems = $problems; result = $(if ($problems -eq 0) { 'PASS' } else { 'FAIL' }) }
$lines.Insert(0, "Release layout check: version $($manifest.version) commit $($manifest.commit); $checked manifest files, $missing missing, $mismatch changed")
$lines.Add("RESULT: $($summary.result) ($problems problems)")
Set-Content -LiteralPath (Join-Path $out 'layout_check.txt') -Value (Protect-Text ($lines -join "`r`n")) -Encoding UTF8
Write-Json $summary (Join-Path $out 'layout_check.json')
$lines | Select-Object -Last 15 | ForEach-Object { Write-Host $_ }
Write-Host "Written: $(Join-Path $out 'layout_check.txt')"
if ($problems -ne 0) { exit 1 }
exit 0
