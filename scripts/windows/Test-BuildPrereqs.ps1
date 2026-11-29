<#
.SYNOPSIS
  Test D: REPORTS whether this PC can build Bobbin Mill natively with MSVC. It never installs, downloads or
  changes anything. Writes validation_evidence\build\prereqs.{txt,json}. Exit 0 = all required items found.
  Run it in an "x64 Native Tools Command Prompt / Developer PowerShell for VS" so cl.exe is on PATH.
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\Test-BuildPrereqs.ps1
#>
param([string]$Root, [string]$BuildDrive)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
$out = Get-EvidenceDir $Root 'build'
$rows = New-Object System.Collections.Generic.List[object]
function Add-Row([string]$Item, [bool]$Ok, [string]$Found, [string]$Need) {
    $rows.Add([ordered]@{ item = $Item; ok = $Ok; found = (Protect-Text $Found); need = $Need })
}
function Get-ToolVersion([string]$Name, [string]$VersionArg, [string]$Pattern) {
    $ErrorActionPreference = 'Continue'
    $c = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $c) { return $null }
    $txt = (& $c.Source $VersionArg 2>&1 | Out-String)
    if ($txt -match $Pattern) { return @{ Path = $c.Source; Version = $Matches[1] } }
    return @{ Path = $c.Source; Version = '?' }
}

$ErrorActionPreference = 'Continue'   # native tools print banners to stderr; never treat that as fatal
# MSVC compiler: on PATH (developer shell) or discoverable with vswhere (read-only query).
$cl = Get-Command cl.exe -ErrorAction SilentlyContinue
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vsInfo = ''
if (Test-Path -LiteralPath $vswhere) {
    $vsInfo = (& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
               -property displayName 2>$null | Out-String).Trim()
}
if ($cl) {
    $clVer = ((& $cl.Source 2>&1 | Out-String) -split "`n" | Select-Object -First 1).Trim()
    Add-Row 'MSVC cl.exe (x64)' ($clVer -match 'x64') "$clVer" 'Visual Studio 2022+ "Desktop development with C++", x64 developer shell'
} else {
    Add-Row 'MSVC cl.exe (x64)' $false $(if ($vsInfo) { "not on PATH; installed: $vsInfo (open the x64 Developer PowerShell)" } else { 'not found' }) 'Visual Studio 2022+ "Desktop development with C++", x64 developer shell'
}
$sdk = $env:WindowsSdkDir
$sdkVer = $env:WindowsSDKVersion
if (-not $sdk) {
    $kits = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\Include'
    if (Test-Path -LiteralPath $kits) { $sdkVer = (Get-ChildItem -LiteralPath $kits -Directory | Sort-Object Name | Select-Object -Last 1).Name; $sdk = $kits }
}
Add-Row 'Windows 10/11 SDK' ([bool]$sdk) "$sdk $sdkVer" 'installed with the C++ workload'

$cm = Get-ToolVersion 'cmake.exe' '--version' 'cmake version (\d+\.\d+(\.\d+)?)'
Add-Row 'CMake >= 3.30' ($cm -and $cm.Version -ne '?' -and [version]$cm.Version -ge [version]'3.30') $(if ($cm) { "$($cm.Version) $($cm.Path)" } else { 'not found' }) '3.30 or newer (ozz-animation 0.17)'
$nj = Get-ToolVersion 'ninja.exe' '--version' '(\d+\.\d+(\.\d+)?)'
Add-Row 'Ninja' ([bool]$nj) $(if ($nj) { "$($nj.Version) $($nj.Path)" } else { 'not found' }) 'any recent (VS ships one in the developer shell)'
$git = Get-ToolVersion 'git.exe' '--version' 'git version (\S+)'
Add-Row 'Git' ([bool]$git) $(if ($git) { "$($git.Version) $($git.Path)" } else { 'not found' }) 'needed by scripts\fetch_deps.py'
$py = Find-Python
Add-Row 'Python >= 3.12' ([bool]$py) $(if ($py) { "$($py.Version) $($py.Exe)" } else { 'not found' }) 'python.org 3.12+'

$os = Get-CimInstance Win32_OperatingSystem
$freeGiB = [math]::Round($os.FreePhysicalMemory * 1KB / 1GB, 1)
Add-Row 'Free physical RAM >= 4 GiB' ($freeGiB -ge 4) "$freeGiB GiB free now" 'close other heavy applications (the guard stops below 4 GiB)'
if (-not $BuildDrive) { $BuildDrive = (Split-Path -Qualifier $Root) }
$disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$BuildDrive'"
$freeDisk = if ($disk) { [math]::Round($disk.FreeSpace / 1GB, 1) } else { 0 }
Add-Row "Free disk on $BuildDrive >= 20 GB" ($freeDisk -ge 20) "$freeDisk GB free" 'dependencies + build tree'
$src = if (Test-Path -LiteralPath (Join-Path $Root 'source\CMakePresets.json')) { Join-Path $Root 'source' } else { $Root }
Add-Row 'Source tree with CMakePresets.json' (Test-Path -LiteralPath (Join-Path $src 'CMakePresets.json')) $src 'Engine_V1.x\source or a git checkout'
$longPaths = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -ErrorAction SilentlyContinue).LongPathsEnabled
$rows.Add([ordered]@{ item = 'Long paths (information only)'; ok = $true; found = "LongPathsEnabled=$longPaths, source path length $($src.Length)"; need = 'keep the source path short (e.g. D:\bm\source) if the build reports path-too-long' })

$required = @($rows | Where-Object { -not $_.ok })
$lines = @($rows | ForEach-Object { '{0,-4} {1,-34} {2}   [{3}]' -f $(if ($_.ok) { 'OK' } else { 'NO' }), $_.item, $_.found, $_.need })
$lines += "RESULT: $(if ($required.Count -eq 0) { 'READY' } else { "NOT READY ($($required.Count) missing)" }) - nothing was installed or changed"
$lines | ForEach-Object { Write-Host $_ }
Set-Content -LiteralPath (Join-Path $out 'prereqs.txt') -Value ($lines -join "`r`n") -Encoding UTF8
Write-Json @{ items = $rows; ready = ($required.Count -eq 0) } (Join-Path $out 'prereqs.json')
if ($required.Count -ne 0) { exit 1 }
exit 0
