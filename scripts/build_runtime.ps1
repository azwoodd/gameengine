# Full Windows build of the Bobbin Mill runtime (D3D11 + D3D12) and native asset tools with MSVC.
# Run in an x64 Developer PowerShell (Visual Studio 2022/2026) with CMake >= 3.30, Ninja and Python 3.12+.
# (scripts/windows/Enter-DevShell.ps1 opens an amd64 developer environment in the current PowerShell.)
# Every heavy step runs under scripts/guard.py (one heavy job, 2 build workers, 6 GiB job commit,
# 60% CPU, 4 GiB physical reserve). The starter probe build (scripts/build.ps1) is unchanged.
#
#   ./scripts/build_runtime.ps1               # 2 build workers (default)
#   ./scripts/build_runtime.ps1 -LowMemory    # 1 build worker: use when the guard stopped a build for memory
#   ./scripts/build_runtime.ps1 -Jobs 1 -SkipTools
#
# Native tools write progress (e.g. "Target processor: x86_64") to stderr. That is NOT a failure: only a
# non-zero process exit code stops the script (V1.2 Windows correction W04).
param([int]$Timeout = 3600, [int]$MemoryMiB = 6144, [int]$Jobs = 2, [switch]$LowMemory, [switch]$SkipTools,
      [switch]$SkipPythonTests)
$ErrorActionPreference = 'Stop'
if ($LowMemory) { $Jobs = 1 }
if ($Jobs -lt 1 -or $Jobs -gt 2) { throw '-Jobs must be 1 or 2 (resource policy: at most 2 build workers)' }
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $py = (Get-Command python.exe).Source
    $cmake = (Get-Command cmake.exe).Source
    $ctest = (Get-Command ctest.exe).Source
    $evidence = 'docs/evidence/v1.2/windows'
    New-Item -ItemType Directory -Force $evidence | Out-Null

    if ($env:VSCMD_ARG_TGT_ARCH -and $env:VSCMD_ARG_TGT_ARCH -ne 'x64') {
        throw "Developer shell targets '$($env:VSCMD_ARG_TGT_ARCH)', not x64. Run scripts/windows/Enter-DevShell.ps1 (amd64) first."
    }

    function Invoke-Native([string]$Name, [string]$Exe, [string[]]$Arguments, [switch]$Guarded) {
        # Native stderr must not become a terminating PowerShell error; the exit code decides.
        $log = Join-Path $evidence "$Name.txt"
        Write-Host "== $Name"
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            if ($Guarded) {
                & $py -B scripts/guard.py --timeout $Timeout --memory-mib $MemoryMiB -- $Exe @Arguments 2>&1 |
                    ForEach-Object { "$_" } | Tee-Object -FilePath $log
            } else {
                & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log
            }
            $code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $previous
        }
        if ($code -ne 0) {
            $why = if ($code -eq 125) { ' (guard stopped it: memory reserve, commit cap, timeout or cancel; try -LowMemory)' } else { '' }
            throw "$Name exited with $code$why. Log: $log"
        }
    }

    Invoke-Native 'guard-selftest' $py @('-B', 'scripts/guard_selftest.py')
    Invoke-Native 'guard-audit' $py @('-B', 'scripts/guard_audit.py')
    Invoke-Native 'fetch-deps' $py @('-B', 'scripts/fetch_deps.py')
    Invoke-Native 'configure' $cmake @('--preset', 'windows-runtime') -Guarded
    Invoke-Native 'build' $cmake @('--build', '--preset', 'windows-runtime', '--parallel', "$Jobs") -Guarded
    Invoke-Native 'ctest' $ctest @('--preset', 'windows-runtime') -Guarded
    if (-not $SkipTools) {
        Invoke-Native 'tools-configure' $cmake @('-S', 'tools/native', '-B', 'build/tools', '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release') -Guarded
        Invoke-Native 'tools-build' $cmake @('--build', 'build/tools', '--parallel', "$Jobs") -Guarded
    }
    if (-not $SkipPythonTests) {
        Invoke-Native 'python-tests' $py @('-B', '-m', 'unittest', 'discover', '-s', 'tests')
    }
    Write-Host "Runtime: build\windows-runtime\engine\BobbinMill.exe (default backend D3D11; --backend d3d12)"
    Write-Host "Logs: $evidence"
} finally {
    Pop-Location
}
