# Copy this script beside the delivered .bundle or supply -Bundle explicitly.
[CmdletBinding()]
param(
    [string]$Project = 'D:\Projects\Aarons Brain\Projects\gameengine\BobbinMill',
    [string]$Bundle = (Join-Path $PSScriptRoot 'BobbinMill_v0.2.bundle')
)
$ErrorActionPreference = 'Stop'
function Run-Git {
    & git @args
    if ($LASTEXITCODE -ne 0) { throw "Git stopped at '$($args[0])'. Review its message above." }
}
$Bundle = (Resolve-Path -LiteralPath $Bundle).Path
Push-Location -LiteralPath $Project
try {
    $root = Run-Git rev-parse --show-toplevel
    if ([IO.Path]::GetFullPath($root) -ne (Get-Location).Path) { throw 'Expected a Git checkout at the exact project path.' }
    if (Run-Git status --porcelain) { throw 'The D: checkout has local changes. Commit or stash them before retrying.' }
    $url = Run-Git remote get-url --push origin
    if ($url -notmatch '^(https://github\.com/|git@github\.com:)azwoodd/gameengine(\.git)?/?$') {
        throw "Unexpected origin push URL: $url"
    }
    Run-Git bundle verify $Bundle
    Run-Git fetch origin
    Run-Git switch main
    Run-Git fetch $Bundle refs/heads/audit/starter-v0.2
    $target = Run-Git rev-parse FETCH_HEAD
    $base = '26dbdfbaddb5c54870b0d0dce91cbb14d7f1bf1f'
    $remoteTip = Run-Git rev-parse refs/remotes/origin/main
    if ($remoteTip -ne $base -and $remoteTip -ne $target) { throw 'GitHub main has advanced. Review the changes before merging.' }
    Run-Git merge-base --is-ancestor HEAD $target
    Run-Git merge --ff-only $target
    Run-Git push origin main
    $published = Run-Git ls-remote origin refs/heads/main
    if (($published -split '\s+')[0] -ne $target) { throw 'Remote verification failed.' }
    Write-Output "D: checkout and GitHub main verified at $target"
} finally {
    Pop-Location
}
