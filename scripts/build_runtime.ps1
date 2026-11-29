# Full Windows build of the Bobbin Mill runtime (D3D11 + D3D12) and native asset tools with MSVC.
# Run in an x64 Developer PowerShell (Visual Studio 2022/2026) with CMake >= 3.30, Ninja and Python 3.12+.
# Every heavy step runs under scripts/guard.py (one heavy job, 2 build workers, 6 GiB job commit,
# 60% CPU, 4 GiB physical reserve). The starter probe build (scripts/build.ps1) is unchanged.
param([int]$Timeout = 3600, [int]$MemoryMiB = 6144)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $py = (Get-Command python.exe).Source
    $cmake = (Get-Command cmake.exe).Source
    $ctest = (Get-Command ctest.exe).Source
    & $py -B scripts/guard_selftest.py
    if ($LASTEXITCODE) { throw 'Guard self-test failed' }
    & $py -B scripts/guard_audit.py
    if ($LASTEXITCODE) { throw 'Guard assurance tests failed' }
    & $py -B scripts/fetch_deps.py
    if ($LASTEXITCODE) { throw 'Dependency fetch/verification failed' }
    New-Item -ItemType Directory -Force docs/evidence/v1/windows | Out-Null
    foreach ($step in @(
        @{name='configure'; exe=$cmake; arguments=@('--preset','windows-runtime')},
        @{name='build'; exe=$cmake; arguments=@('--build','--preset','windows-runtime')},
        @{name='ctest'; exe=$ctest; arguments=@('--preset','windows-runtime')},
        @{name='tools-configure'; exe=$cmake; arguments=@('-S','tools/native','-B','build/tools','-G','Ninja','-DCMAKE_BUILD_TYPE=Release')},
        @{name='tools-build'; exe=$cmake; arguments=@('--build','build/tools','-j','2')}
    )) {
        $arguments = $step.arguments
        Write-Host "== $($step.name)"
        & $py -B scripts/guard.py --timeout $Timeout --memory-mib $MemoryMiB -- $step.exe @arguments 2>&1 |
            Tee-Object "docs/evidence/v1/windows/$($step.name).txt"
        if ($LASTEXITCODE) { throw "Guarded $($step.name) exited with $LASTEXITCODE" }
    }
    & $py -B -m unittest discover -s tests 2>&1 | Tee-Object docs/evidence/v1/windows/python-tests.txt
    Write-Host "Runtime: build\windows-runtime\engine\BobbinMill.exe (default backend D3D11; --backend d3d12)"
} finally {
    Pop-Location
}
