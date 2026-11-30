<#
.SYNOPSIS
  Opens an x64 (amd64 host and target) Visual Studio developer environment in the CURRENT PowerShell session.
  Finds Visual Studio with vswhere (read-only); no installation path is hard-coded and nothing is installed or
  changed outside this PowerShell process. V1.2 Windows correction W03: some "Developer PowerShell" shortcuts
  open an x86 target, which builds the wrong architecture.
.EXAMPLE
  . .\scripts\windows\Enter-DevShell.ps1
  .\scripts\windows\Test-BuildPrereqs.ps1
#>
param([string]$InstallationPath)
$ErrorActionPreference = 'Stop'
if ($env:VSCMD_ARG_TGT_ARCH -eq 'x64' -and $env:VSCMD_ARG_HOST_ARCH -eq 'x64') {
    Write-Host 'Already in an x64 developer environment.'
    return
}
if (-not $InstallationPath) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) { throw "vswhere.exe not found ($vswhere). Install Visual Studio 2022+ Build Tools with the C++ workload, or pass -InstallationPath." }
    $InstallationPath = (& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | Select-Object -First 1)
    if (-not $InstallationPath) { throw 'No Visual Studio installation with the x64 C++ tools (Microsoft.VisualStudio.Component.VC.Tools.x86.x64) was found.' }
}
$launch = Join-Path $InstallationPath 'Common7\Tools\Launch-VsDevShell.ps1'
if (-not (Test-Path -LiteralPath $launch)) { throw "Launch-VsDevShell.ps1 not found under $InstallationPath" }
$here = Get-Location
& $launch -Arch amd64 -HostArch amd64 -SkipAutomaticLocation
Set-Location $here
Write-Host "Developer environment: target=$($env:VSCMD_ARG_TGT_ARCH) host=$($env:VSCMD_ARG_HOST_ARCH) ($InstallationPath)"
if ($env:VSCMD_ARG_TGT_ARCH -ne 'x64') { throw 'The developer environment does not target x64.' }
