# G0 backend comparison (research p.65): identical scene, camera route, resolution and settings on
# D3D11 and D3D12. Warm-up 30 s is excluded, then 60 s measured, repeated 3 times per backend.
# Runs under the project's resource guard (same caps for both backends). Run from the Engine_V1.0 or
# repository root on the target PC with no other heavy applications open.
param(
  [string]$Engine = "bin\BobbinMill.exe",
  [string]$World = "worlds\castlefield",
  [string]$Route = "benchmarks\routes\castlefield_canal.json",
  [int]$Runs = 3,
  [int]$Width = 1920,
  [int]$Height = 1080,
  [string]$Out = "benchmarks\results\bakeoff"
)
$ErrorActionPreference = "Stop"
$exe = (Resolve-Path $Engine).Path
New-Item -ItemType Directory -Force $Out | Out-Null
foreach ($backend in @("d3d11", "d3d12")) {
  for ($i = 1; $i -le $Runs; $i++) {
    $stem = Join-Path $Out "$backend-run$i"
    Write-Host "== $backend run $i"
    python -B scripts\guard.py --timeout 300 --memory-mib 6144 -- $exe --world $World --backend $backend `
      --width $Width --height $Height --no-vsync --camera-route $Route --warmup 30 --duration 90 --report $stem --log "$stem.log"
    if ($LASTEXITCODE -ne 0) { Write-Warning "$backend run $i exited with $LASTEXITCODE (see $stem.log)" }
  }
}
python -B scripts\summarize_bakeoff.py $Out
