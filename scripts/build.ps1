# Run in x64 Developer PowerShell with CMake and Ninja on PATH.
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
    foreach ($step in @(
        @{exe=$cmake; arguments=@('--preset','windows')},
        @{exe=$cmake; arguments=@('--build','--preset','windows')},
        @{exe=$ctest; arguments=@('--preset','windows')}
    )) {
        $arguments = $step.arguments
        & $py -B scripts/guard.py --timeout 300 -- $step.exe @arguments
        if ($LASTEXITCODE) { throw "Guarded tool exited with $LASTEXITCODE" }
    }
} finally {
    Pop-Location
}
