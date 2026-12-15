# Local generation only. Invoke from the launcher in D:\WorldForge.
param([ValidateSet('both','draft','make','stop')][string]$Mode='both')
$ErrorActionPreference='Stop'
$root='D:\WorldForge\Factory'
$stopFile=Join-Path $root 'stop-wardrobe'
$log=Join-Path $root 'wardrobe.log'
if ($Mode -eq 'stop') {
    Set-Content -LiteralPath $stopFile -Value 'stop'
    Write-Output 'Stop requested. Completed outfits remain installed.'
    exit 0
}
$repo=(Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$py=Join-Path $HOME 'AppData\Local\Python\pythoncore-3.14-64\python.exe'
$guard=Join-Path $repo 'scripts\guard.py'
$generator=Join-Path $PSScriptRoot 'overnight.py'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:PYTHONUTF8='1'
$lease=[System.IO.File]::Open((Join-Path $root 'wardrobe.lock'),'OpenOrCreate','ReadWrite','None')
Push-Location -LiteralPath $repo
try {
    if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile }
    "Starting $Mode at $(Get-Date)" | Tee-Object -FilePath $log -Append
    $waited=$false
    while ($true) {
        if (Test-Path -LiteralPath $stopFile) { Write-Output 'Stopped.'; exit 0 }
        $busy=Get-CimInstance Win32_Process -Filter "Name='python.exe' or Name='cl.exe' or Name='link.exe' or Name='ninja.exe' or Name='FreeWorld.exe' or Name='BobbinMill.exe' or Name='forge_tests.exe' or Name='runtime_tests.exe'" |
            Where-Object { $_.Name -ne 'python.exe' -or $_.CommandLine -match 'guard\.py' }
        if ($busy -or (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory -lt 4915200) {
            if (!$waited) { Write-Output 'Waiting for the game or build to close and enough free memory.'; $waited=$true }
            Start-Sleep -Seconds 8
            continue
        }
        & $py -B $guard --timeout 1800 --cpu-percent 20 --memory-mib 1100 --cancel-file $stopFile -- $py -B $generator $Mode | Tee-Object -FilePath $log -Append
        $result=$LASTEXITCODE
        if (Test-Path -LiteralPath $stopFile) { Write-Output 'Stopped. Run again to resume.'; exit 0 }
        if ($result -eq 0) {
            if ($Mode -eq 'draft') { Write-Output 'Patterns ready. Run stage 2 when you want to install the looks.' }
            else { Write-Output 'Done. Start Free World and open P, W, Outfit.' }
            exit 0
        }
        if ($result -ne 125) { throw "Wardrobe job failed ($result). See $log" }
        Write-Output 'Resource guard paused the job. Trying again in 30 seconds.'
        Start-Sleep -Seconds 30
    }
} finally {
    Pop-Location
    $lease.Dispose()
}
