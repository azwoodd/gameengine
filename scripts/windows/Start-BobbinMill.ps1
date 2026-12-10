param([ValidateSet('Studio','Game','Explorer','Both')][string]$Mode='Studio',
      [Parameter(Mandatory)][string]$World,
      [ValidateSet('d3d11','d3d12')][string]$Backend='d3d11',
      [string]$GeoPreview='', [switch]$EnableMcp, [switch]$DryRun)
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot\..\..").Path
$worldPath=(Resolve-Path -LiteralPath $World).Path
if(-not (Test-Path "$worldPath\store\active")){throw 'Choose a published world folder.'}
$exe="$root\build\windows-runtime\engine\BobbinMill.exe"
$argsList=@('--world',$worldPath,'--backend',$Backend)
if($Mode -eq 'Explorer'){$exe="$root\build\windows-runtime\engine\BobbinMillExplorer.exe";$argsList=@("$worldPath\store",$Backend)}
else {
 if($Mode -eq 'Studio' -or $Mode -eq 'Both'){$argsList+='--studio'}
 if($EnableMcp){if($Mode -ne 'Studio' -and $Mode -ne 'Both'){throw 'MCP requires Studio'};$argsList+='--studio-inbox'}
 if($GeoPreview){$argsList+=@('--geo-preview',(Resolve-Path -LiteralPath $GeoPreview).Path)}
 $session=Join-Path $root ('build\sessions\'+(Get-Date -Format 'yyyyMMdd-HHmmss'))
 $argsList+=@('--settings',"$session\settings.json",'--log',"$session\runtime.log")
}
if(-not (Test-Path $exe)){throw "Missing build: $exe"}
if($DryRun){@{executable=$exe;arguments=$argsList;timeout=3600}|ConvertTo-Json -Depth 4;return}
Set-Location $root
& powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\Test-Preflight.ps1"
if($LASTEXITCODE -ne 0){throw 'Computer busy; try again after closing heavy applications.'}
if($session){New-Item -ItemType Directory -Force $session | Out-Null}
if($Mode -eq 'Both'){
 $exe=(Get-Command powershell.exe).Source
 $argsList=@('-NoProfile','-ExecutionPolicy','Bypass','-File',"$PSScriptRoot\Run-Pair.ps1",'-World',$worldPath,'-Backend',$Backend,'-Session',$session)
 if($GeoPreview){$argsList+=@('-GeoPreview',(Resolve-Path -LiteralPath $GeoPreview).Path)}
 if($EnableMcp){$argsList+='-EnableMcp'}
}
& python -B scripts/guard.py --cpu-percent 40 --timeout 3600 -- $exe @argsList
exit $LASTEXITCODE
