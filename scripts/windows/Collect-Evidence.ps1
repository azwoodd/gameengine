<#
.SYNOPSIS
  Gathers everything the independent audit needs into ONE zip next to the Engine folder:
  validation_evidence\ (system info, layout check, launch, routes, bake-off, soak, build, notes), the game logs,
  WorldBuilder runtime acknowledgements and (if present) the MSVC build logs. Text files are copied with the
  Windows user name, profile path and computer name replaced. Saves and world data are not included.
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\Collect-Evidence.ps1
#>
param([string]$Root, [string[]]$Extra)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
$evidence = Get-EvidenceDir $Root ''
$stamp = (Get-Date).ToString('yyyyMMdd-HHmm')
$stage = Join-Path ([System.IO.Path]::GetTempPath()) "bobbin_evidence_$stamp"
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage | Out-Null
$textExt = @('.txt', '.log', '.json', '.csv', '.md', '.xml')
$copied = New-Object System.Collections.Generic.List[string]

function Copy-Evidence([string]$Src, [string]$RelDst) {
    if (-not (Test-Path -LiteralPath $Src)) { return }
    $dst = Join-Path $stage $RelDst
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    $item = Get-Item -LiteralPath $Src
    if ($item.Length -gt 200MB) { Write-Warning "Skipping $RelDst ($([math]::Round($item.Length / 1MB)) MB)"; return }
    if ($textExt -contains $item.Extension.ToLowerInvariant()) {
        $t = [System.IO.File]::ReadAllText($item.FullName)
        [System.IO.File]::WriteAllText($dst, (Protect-Text $t))
    } else {
        Copy-Item -LiteralPath $Src -Destination $dst -Force
    }
    $copied.Add($RelDst)
}

Get-ChildItem -LiteralPath $evidence -Recurse -File | ForEach-Object {
    Copy-Evidence $_.FullName (Join-Path 'validation_evidence' $_.FullName.Substring($evidence.Length).TrimStart('\'))
}
foreach ($n in @('bobbin_log.txt', 'bobbin_synthetic_log.txt')) { Copy-Evidence (Join-Path $Root $n) "game_logs\$n" }
foreach ($w in @('castlefield', 'synthetic')) {
    $wd = Join-Path $Root "worlds\$w"
    Copy-Evidence (Join-Path $wd 'worldbuilder-engine.log') "worlds\$w\worldbuilder-engine.log"
    Copy-Evidence (Join-Path $wd 'store\runtime_ack.json') "worlds\$w\runtime_ack.json"
    Copy-Evidence (Join-Path $wd 'store\active') "worlds\$w\store_active.txt"
    $revs = Join-Path $wd 'store\revisions'
    if (Test-Path -LiteralPath $revs) {
        $list = @(Get-ChildItem -LiteralPath $revs -File | Sort-Object LastWriteTime | ForEach-Object { "$($_.LastWriteTime.ToString('s'))  $($_.Name)" })
        $p = Join-Path $stage "worlds\$w\revisions_list.txt"
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $p) | Out-Null
        Set-Content -LiteralPath $p -Value ($list -join "`r`n") -Encoding UTF8
    }
}
foreach ($src in @((Join-Path $Root 'source'), $Root)) {
    $wl = Join-Path $src 'docs\evidence\v1\windows'
    if (Test-Path -LiteralPath $wl) {
        Get-ChildItem -LiteralPath $wl -File | ForEach-Object { Copy-Evidence $_.FullName "msvc_build\$($_.Name)" }
        break
    }
}
foreach ($x in @($Extra | Where-Object { $_ })) {
    $xi = Get-Item -LiteralPath $x
    Copy-Evidence $xi.FullName "extra\$($xi.Name)"
}
if (Test-Path -LiteralPath (Join-Path $Root 'release_manifest.json')) {
    $m = Get-Content -LiteralPath (Join-Path $Root 'release_manifest.json') -Raw | ConvertFrom-Json
    Set-Content -LiteralPath (Join-Path $stage 'release_identity.txt') -Encoding UTF8 `
        -Value "version $($m.version)`r`ncommit $($m.commit)`r`nbuilt_with $($m.built_with)"
}
Set-Content -LiteralPath (Join-Path $stage 'collected_files.txt') -Value ($copied -join "`r`n") -Encoding UTF8

$zip = Join-Path (Split-Path -Parent $Root) "validation_evidence_$stamp.zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip
Remove-Item -LiteralPath $stage -Recurse -Force
Write-Host "$($copied.Count) files collected."
Write-Host "Send this file: $zip  ($([math]::Round((Get-Item -LiteralPath $zip).Length / 1MB, 1)) MB)"
