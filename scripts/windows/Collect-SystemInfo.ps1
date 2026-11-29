<#
.SYNOPSIS
  Records OS build, CPU, RAM, GPU name/driver and (if installed) `vulkaninfo --summary` into
  validation_evidence\system\. Reads only; installs nothing. No user name, computer name or serial numbers.
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\scripts\windows\Collect-SystemInfo.ps1
#>
param([string]$Root, [int]$VulkanInfoTimeoutSec = 60)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
$Root = Find-BobbinRoot $Root
$out = Get-EvidenceDir $Root 'system'

$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$cpu = @(Get-CimInstance Win32_Processor)
$gpus = @(Get-CimInstance Win32_VideoController)
$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction SilentlyContinue
$ubr = if ($cv -and ($cv.PSObject.Properties.Name -contains 'UBR')) { $cv.UBR } else { $null }
$disp = if ($cv -and ($cv.PSObject.Properties.Name -contains 'DisplayVersion')) { $cv.DisplayVersion } else { $null }
$py = Find-Python

$info = [ordered]@{
    collected_utc = (Get-Date).ToUniversalTime().ToString('s') + 'Z'
    os = [ordered]@{ caption = $os.Caption; version = $os.Version; build = $os.BuildNumber; ubr = $ubr;
                     display_version = $disp; architecture = $os.OSArchitecture }
    cpu = @($cpu | ForEach-Object { [ordered]@{ name = $_.Name.Trim(); cores = $_.NumberOfCores; threads = $_.NumberOfLogicalProcessors } })
    ram = [ordered]@{ total_gib = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1);
                      free_gib_now = [math]::Round($os.FreePhysicalMemory * 1KB / 1GB, 1) }
    gpus = @($gpus | ForEach-Object { [ordered]@{ name = $_.Name; driver_version = $_.DriverVersion;
              driver_date = if ($_.DriverDate) { $_.DriverDate.ToString('yyyy-MM-dd') } else { $null };
              video_processor = $_.VideoProcessor;
              adapter_ram_note = 'Win32_VideoController.AdapterRAM is capped at 4 GiB; see vulkaninfo for real VRAM';
              current_resolution = "$($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution)";
              refresh_hz = $_.CurrentRefreshRate } })
    powershell = $PSVersionTable.PSVersion.ToString()
    python = if ($py) { $py.Version } else { 'not found (>= 3.12 needed only for routes, guard and builds)' }
    vulkan_loader = (Test-Path -LiteralPath (Join-Path $env:SystemRoot 'System32\vulkan-1.dll'))
    vulkaninfo = 'not run'
}

$vi = Get-Command vulkaninfo.exe -ErrorAction SilentlyContinue
if (-not $vi) { $vi = Get-Command vulkaninfoSDK.exe -ErrorAction SilentlyContinue }
if ($vi) {
    $viOut = Join-Path $out 'vulkaninfo-summary.txt'
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $vi.Source
    $psi.Arguments = '--summary'
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $stdout = $p.StandardOutput.ReadToEndAsync()
    $stderr = $p.StandardError.ReadToEndAsync()
    if ($p.WaitForExit($VulkanInfoTimeoutSec * 1000)) {
        Set-Content -LiteralPath $viOut -Value (Protect-Text ($stdout.Result + $stderr.Result)) -Encoding UTF8
        $info.vulkaninfo = "exit $($p.ExitCode), see vulkaninfo-summary.txt"
    } else {
        try { $p.Kill() } catch { }
        $info.vulkaninfo = "timed out after $VulkanInfoTimeoutSec s"
    }
} else {
    $info.vulkaninfo = 'vulkaninfo not on PATH (optional; it ships with the Vulkan SDK and some drivers)'
}

$notes = Join-Path (Get-EvidenceDir $Root '') 'notes.txt'
if (-not (Test-Path -LiteralPath $notes)) {
    $template = @(
        'Bobbin Mill Windows validation notes. Write PASS / FAIL / NOT RUN after each line, plus what you saw.',
        '', 'A1 layout check:', 'A2 Launch_Game.cmd window opens, world visible:', 'A3 Run-LaunchCheck exit code:',
        '', 'B1 walk (WASD) and look (mouse):', 'B2 run (Shift):', 'B3 jump (Space) and land:',
        'B4 car: enter (E), drive (W/S/A/D), handbrake (Space), exit (E):', 'B5 exit refused while car is over water (if tried):',
        'B6 swim in canal, climb out (Space / keep moving at a low bank or steps):', 'B7 doors open/close (E):',
        'B8 walk into the warehouse, through the interior door, no loading screen:', 'B9 quick save F5, move away, quick load F9 returns you:',
        'B10 automated routes (Run-Routes.ps1) RESULT line:', 'B11 frame rate feel / stutter / visual problems:',
        '', 'C1 WorldBuilder installed (Blender version):', 'C2 project opened, Check Project result:', 'C3 prop moved and published, revision:',
        'C4 engine showed the new revision (runtime ack "active"):', 'C5 roll back, engine followed:', 'C6 (optional) neighbouring chunk generated:',
        '', 'D1 prerequisites READY:', 'D2 build_runtime.ps1 result:', '', 'E bake-off mode (guarded/unguarded) and summary:',
        '', 'F soak: smoke / 10 min / 30 min results:', '', 'Anything else:')
    Set-Content -LiteralPath $notes -Value ($template -join "`r`n") -Encoding UTF8
    Write-Host "Notes template created: $notes"
}

$json = Join-Path $out 'system_info.json'
Write-Json $info $json
Write-Host "System information written to $json"
$info.gpus | ForEach-Object { Write-Host "  GPU: $($_.name)  driver $($_.driver_version) ($($_.driver_date))" }
Write-Host "  OS:  $($info.os.caption) build $($info.os.build).$($info.os.ubr)   RAM: $($info.ram.total_gib) GiB"
