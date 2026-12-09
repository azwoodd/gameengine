<#
.SYNOPSIS
    Register the BobbinMill engine MCP server with Claude Code for one world (project scope: .mcp.json here).
.EXAMPLE
    .\scripts\windows\Register-BobbinMcp.ps1 -World C:\worlds\Castlefield-V15-Test             # read-only
    .\scripts\windows\Register-BobbinMcp.ps1 -World C:\worlds\Castlefield-V15-Test -AllowWrite # Studio + WorldBuilder
    .\scripts\windows\Register-BobbinMcp.ps1 -World ... -PrintOnly                             # show, change nothing
    Re-running replaces the existing 'bobbinmill' entry. Remove with: claude mcp remove bobbinmill -s project
#>
param([Parameter(Mandatory)][string]$World, [switch]$AllowWrite, [switch]$PrintOnly, [string]$Name = 'bobbinmill',
      [ValidateSet('project', 'local', 'user')][string]$Scope = 'project')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$world = (Resolve-Path $World).Path
if (-not (Test-Path "$world\world.json") -or -not (Test-Path "$world\store\active")) { throw "Not a published world: $world" }
$catalogue = "$root\build\windows-runtime\engine\bobbin_catalogue.exe"
$studio = "$root\build\windows-runtime\engine\BobbinMill.exe"
if (-not (Test-Path $catalogue)) { throw "Build the runtime first: $catalogue" }
$python = (& python -c "import sys; print(sys.executable)").Trim()   # the real interpreter, not the Store alias
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $python)) { throw "Python 3.11+ is needed on PATH" }
$serverArgs = @('-B', "$root\tools\studio_mcp\server.py", '--world', $world, '--catalogue', $catalogue)
if ($AllowWrite) { $serverArgs += @('--allow-write', '--studio-exe', $studio) }
$cmd = @('mcp', 'add', $Name, '--scope', $Scope, '--transport', 'stdio', '--', $python) + $serverArgs
Write-Output ("claude " + (($cmd | ForEach-Object { if ($_ -match '\s') { "`"$_`"" } else { $_ } }) -join ' '))
if ($PrintOnly) { exit 0 }
Set-Location $root
& claude mcp remove $Name --scope $Scope 2>$null | Out-Null
& claude @cmd
exit $LASTEXITCODE
