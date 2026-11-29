# Shared helpers for the Bobbin Mill Windows validation scripts (dot-sourced; not run directly).
# Windows PowerShell 5.1 compatible. Nothing here installs software or changes machine settings.

$script:EngineExitMeaning = @{
    0   = 'ok';
    10  = 'script expectations failed';
    2   = 'usage error (bad command-line option)';
    3   = 'no world found (pass --world, folder must contain store\active)';
    4   = 'SDL initialisation / window creation failed';
    5   = 'renderer initialisation failed (for the Vulkan preview: no usable Vulkan 1.1 device or driver)';
    6   = 'cannot activate world (store damaged or incomplete)';
    125 = 'guard blocked the run (timeout, < 4 GiB free physical memory, cancel file, or guard error)';
    -1  = 'timed out and was stopped by the validation script'
}

function Get-ExitMeaning([int]$Code) {
    if ($script:EngineExitMeaning.ContainsKey($Code)) { return $script:EngineExitMeaning[$Code] }
    return 'unexpected exit code (crash or external termination)'
}

function Find-BobbinRoot([string]$Root) {
    # Explicit -Root wins. Otherwise: the nearest folder above this script or the current directory that
    # holds release_manifest.json (extracted Engine_V1.x), then the nearest that holds tests\routes (source).
    if ($Root) { return (Resolve-Path -LiteralPath $Root).Path }
    $starts = @($PSScriptRoot, (Get-Location).Path)
    foreach ($marker in @('release_manifest.json', 'tests\routes')) {
        foreach ($s in $starts) {
            $d = Get-Item -LiteralPath $s
            while ($d) {
                if (Test-Path -LiteralPath (Join-Path $d.FullName $marker)) { return $d.FullName }
                $d = $d.Parent
            }
        }
    }
    throw 'Cannot find the Engine_V1.x folder (release_manifest.json) or a source checkout (tests\routes). Pass -Root.'
}

function Test-IsRelease([string]$Root) { return (Test-Path -LiteralPath (Join-Path $Root 'release_manifest.json')) }

function Find-Engine([string]$Root, [string]$Engine) {
    if ($Engine) { return (Resolve-Path -LiteralPath $Engine).Path }
    foreach ($rel in @('bin\BobbinMill.exe', 'build\windows-runtime\engine\BobbinMill.exe')) {
        $p = Join-Path $Root $rel
        if (Test-Path -LiteralPath $p) { return $p }
    }
    throw "BobbinMill.exe not found under $Root (bin\ or build\windows-runtime\engine\). Pass -Engine."
}

function Find-FirstPath([string]$Root, [string[]]$Candidates, [string]$What) {
    foreach ($rel in $Candidates) {
        $p = Join-Path $Root $rel
        if (Test-Path -LiteralPath $p) { return $p }
    }
    throw "$What not found under $Root (tried: $($Candidates -join ', '))"
}

function Get-EvidenceDir([string]$Root, [string]$Sub) {
    $d = Join-Path $Root 'validation_evidence'
    if ($Sub) { $d = Join-Path $d $Sub }
    New-Item -ItemType Directory -Force -Path $d | Out-Null
    return $d
}

function Find-Python {
    # Returns @{ Exe; Args; Version } for Python >= 3.12, or $null. Never installs anything.
    $ErrorActionPreference = 'Continue'   # Windows PowerShell 5.1 turns native stderr into terminating errors under Stop
    $cands = @()
    $py = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($py) { $cands += , @($py.Source, @()) }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) { $cands += , @($launcher.Source, @('-3')) }
    foreach ($c in $cands) {
        try {
            $v = & $c[0] @($c[1]) -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $v) {
                $ver = [version]($v | Select-Object -First 1).Trim()
                if ($ver -ge [version]'3.12') { return @{ Exe = $c[0]; Args = $c[1]; Version = $ver.ToString() } }
            }
        } catch { }
    }
    return $null
}

function ConvertTo-ArgString([string[]]$ArgList) {
    # Quote each argument per the CommandLineToArgvW rules so paths with spaces survive.
    $parts = foreach ($a in $ArgList) {
        if ($a -ne '' -and $a -notmatch '[\s"]') { $a; continue }
        $s = '"'
        $bs = 0
        foreach ($ch in $a.ToCharArray()) {
            if ($ch -eq '\') { $bs++; continue }
            if ($ch -eq '"') { $s += ('\' * (2 * $bs + 1)) + '"' } else { $s += ('\' * $bs) + $ch }
            $bs = 0
        }
        $s + ('\' * (2 * $bs)) + '"'
    }
    return ($parts -join ' ')
}

function Invoke-Bounded([string]$Exe, [string[]]$ArgList, [int]$TimeoutSec, [string]$WorkDir) {
    # Runs a process with inherited console, waits at most TimeoutSec, stops it on timeout. Returns exit code
    # (-1 on timeout). Ctrl+C in the console reaches the child as well.
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.Arguments = ConvertTo-ArgString $ArgList
    $psi.UseShellExecute = $false
    if ($WorkDir) { $psi.WorkingDirectory = $WorkDir }
    $p = [System.Diagnostics.Process]::Start($psi)
    if (-not $p.WaitForExit($TimeoutSec * 1000)) {
        Write-Warning "Timed out after $TimeoutSec s; stopping $Exe (pid $($p.Id))"
        try { $p.Kill() } catch { }
        $p.WaitForExit(10000) | Out-Null
        return -1
    }
    return $p.ExitCode
}

function Protect-Text([string]$Text) {
    # Remove the Windows user name, profile path and computer name from collected text.
    if (-not $Text) { return $Text }
    $pairs = @()
    if ($env:USERPROFILE) { $pairs += , @($env:USERPROFILE, '%USERPROFILE%') }
    if ($env:USERNAME) { $pairs += , @($env:USERNAME, '<user>') }
    if ($env:COMPUTERNAME) { $pairs += , @($env:COMPUTERNAME, '<computer>') }
    foreach ($p in $pairs) {
        if ($p[0].Length -ge 2) { $Text = [regex]::Replace($Text, [regex]::Escape($p[0]), $p[1], 'IgnoreCase') }
    }
    return $Text
}

function Write-Json($Object, [string]$Path) {
    $Object | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $Path -Encoding UTF8
}

function Invoke-EngineRun([string]$Root, [string]$Exe, [string[]]$ArgList, [int]$TimeoutSec, [switch]$NoGuard,
                          [int]$MemoryMiB = 6144) {
    # Guarded (default): python -B guard.py --timeout T --memory-mib M -- EXE ARGS (Job Object: 6 GiB commit cap,
    # 60 % CPU cap, stops below 4 GiB free RAM). -NoGuard: the engine runs directly, bounded only by TimeoutSec.
    if ($NoGuard) {
        Write-Host "UNGUARDED run (no CPU/memory cap), timeout $TimeoutSec s"
        return @{ ExitCode = (Invoke-Bounded $Exe $ArgList $TimeoutSec $Root); Guarded = $false }
    }
    $py = Find-Python
    if (-not $py) { throw 'Guarded runs need Python 3.12+ (python.exe or py.exe). Install it, or pass -NoGuard for an unguarded run.' }
    $guard = Find-FirstPath $Root @('tools\scripts\guard.py', 'scripts\guard.py', 'source\scripts\guard.py') 'guard.py'
    if ($TimeoutSec -gt 3600) { throw 'guard.py accepts at most 3600 s' }
    $gArgs = @($py.Args) + @('-B', $guard, '--timeout', "$TimeoutSec", '--memory-mib', "$MemoryMiB", '--', $Exe) + $ArgList
    Write-Host "Guarded run (guard.py: $MemoryMiB MiB job commit, 60 % CPU cap), timeout $TimeoutSec s"
    return @{ ExitCode = (Invoke-Bounded $py.Exe $gArgs ($TimeoutSec + 60) $Root); Guarded = $true }
}
