# Studio and Explorer side by side. Started by Start-BobbinMill.ps1 -Mode Both INSIDE scripts/guard.py, so both are
# in one guarded job (CPU and memory caps, whole-system ceiling, one hour). Do not run it on its own.
param([Parameter(Mandatory)][string]$World, [string]$Backend = 'd3d11', [string]$GeoPreview = '',
      [Parameter(Mandatory)][string]$Session, [switch]$EnableMcp)
$ErrorActionPreference = 'Stop'
$engine = (Resolve-Path "$PSScriptRoot\..\..\build\windows-runtime\engine").Path
$studio = @('--world', "`"$World`"", '--backend', $Backend, '--studio',
            '--settings', "`"$Session\settings.json`"", '--log', "`"$Session\runtime.log`"")
if ($EnableMcp) { $studio += '--studio-inbox' }
if ($GeoPreview) { $studio += @('--geo-preview', "`"$GeoPreview`"") }
$a = Start-Process "$engine\BobbinMill.exe" -ArgumentList $studio -NoNewWindow -PassThru
$b = Start-Process "$engine\BobbinMillExplorer.exe" -ArgumentList @("`"$World\store`"", $Backend) -NoNewWindow -PassThru
Wait-Process -Id $a.Id, $b.Id
