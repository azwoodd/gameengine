<#
.SYNOPSIS
    Refuse to start heavy work (build, Blender, GPU test) when whole-machine CPU or memory load is already high.
.DESCRIPTION
    V1.5 workstation rule: the machine must not exceed 89% CPU or memory. Heavy jobs start only below
    -CeilingPercent (default 80, leaving headroom for the job itself); scripts/guard.py then enforces its own
    4 GiB free-memory floor, job commit cap, 60% job CPU cap, sampled 89% whole-system CPU ceiling and
    one-heavy-job lock while the job runs. Lower the job cap if the whole-system ceiling stops a build.
    Exit 0 = clear to start, 1 = busy.
#>
param([int]$CeilingPercent = 80, [int]$Samples = 3)
$os = Get-CimInstance Win32_OperatingSystem
$memLoad = [math]::Round(100 * (1 - $os.FreePhysicalMemory / $os.TotalVisibleMemorySize), 1)
$cpu = (Get-Counter '\Processor(_Total)\% Processor Time' -SampleInterval 1 -MaxSamples $Samples).CounterSamples |
    Measure-Object -Property CookedValue -Average
$cpuLoad = [math]::Round($cpu.Average, 1)
$freeGiB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
Write-Output ("preflight: cpu {0}% | memory {1}% ({2} GiB free) | ceiling {3}%" -f $cpuLoad, $memLoad, $freeGiB, $CeilingPercent)
if ($cpuLoad -ge $CeilingPercent -or $memLoad -ge $CeilingPercent) { Write-Output 'preflight: BUSY - not starting heavy work'; exit 1 }
exit 0
