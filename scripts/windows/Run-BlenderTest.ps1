<#
.SYNOPSIS
    Run one background Blender test script with an isolated profile, after the resource preflight and inside
    scripts/guard.py (never touches the user's Blender preferences or installed add-ons).
.EXAMPLE
    .\scripts\windows\Run-BlenderTest.ps1 -Test tests\blender_studio_edits.py "$env:TEMP\bm-edits-$(Get-Random)"
    Arguments after the named parameters are passed to the test script.
#>
[CmdletBinding(PositionalBinding = $false)]
param([Parameter(Mandatory)][string]$Test, [string]$Profile = '',
      [string]$Blender = 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe', [int]$Timeout = 1800,
      [Parameter(ValueFromRemainingArguments)][string[]]$Arguments = @())
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $root
& powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\Test-Preflight.ps1"
if ($LASTEXITCODE -ne 0) { throw 'System busy; not starting Blender.' }
if (-not $Profile) { $Profile = "$root\build\blender-test-profile" }
New-Item -ItemType Directory -Force "$Profile\config", "$Profile\scripts", "$Profile\ext" | Out-Null
$env:BLENDER_USER_CONFIG = "$Profile\config"; $env:BLENDER_USER_SCRIPTS = "$Profile\scripts"
$env:BLENDER_USER_EXTENSIONS = "$Profile\ext"; $env:BOBBIN_ENGINE_DIR = $root
$ErrorActionPreference = 'Continue'
& python -B scripts/guard.py --timeout $Timeout -- $Blender --background --factory-startup --disable-autoexec `
    --python-exit-code 1 --python (Resolve-Path $Test).Path -- @Arguments 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
Write-Output "blender test exit: $code"
exit $code
