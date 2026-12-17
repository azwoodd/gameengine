# Claude Opus | Free World on Asye | 14 December 2026

Read this first, then [nails, wolves and load sharing](ASYE_NAILS_AND_WOLVES_2026-12-14.md), ASYE_JOINT_AIM_2026-12-14.md, ASYE_ROAMING_2026-12-14.md, ASYE_COMPANIONS_2026-12-14.md, ASYE_MOTION_WATER_2026-12-14.md, ASYE_FACE_RAILS_2026-12-14.md, ASYE_ALPHA_FENCE_2026-12-14.md, NEXT_AGENT_FREE_WORLD_ALPHA.md, ASYE_GITHUB_TRIALS.md, ASYE_FREE_BUILDING.md, ASYE_WATER_REPLACEMENT.md, FREE_WORLD_2026-12-14.md and NEXT_AGENT_WILDLIFE_ATLAS.md in this directory. Newest evidence takes precedence. The owner asked for this handoff as usage was running low. The previous note is cumulative. The final status here supersedes its earlier pending checks.

## Protect the workspace

Use **C:/Users/Work/.codex/worktrees/worldforge/gameengine** only. Do not work in Documents. Confirm working directory before editing. Preserve all untracked and tracked changes, player saves, assets, build.log and prior logs. Extensive inherited work is uncommitted, including entire sources. Do not reset, clean, stash, commit, push or publish. Launcher scripts/worldforge/play_survival.cmd. No pending build or test. No production edits after the successful build14 link. Build15 updated a test only.

Free World is an original, always free open-world survival and construction game with real geography and free placement of individual materials. Prioritise playable survival, creative building and believable physical interactions. No trailer, cave pass, replacement characters or riding animation overhaul now. Aaron plans a separate character/clothing/mocap pipeline. Preserve predictive geographic streaming, terrain readiness, legacy journals, core survival, vegetation and companions. Inspect existing code and evidence before implementing. Use real owner-supplied assets. Never remove gameplay to increase performance.

## Current verified checkpoint

Evidence **D:/WorldForge/logs/resume-1412b**. FreeWorld.exe and the BobbinMill.exe test copy in build/windows-runtime/engine have matching SHA-256 98D1FD596412B469895A465F31EE7EDB68B79000DA25567E62A9929145C9B0A9. Earlier pass D:/WorldForge/logs/nail-drive-1412a. Earlier comparison D:/WorldForge/logs/joint-aim-1412a and construction-baseline-1412a. The new evidence folder contains before.txt from the start of this continuation.

- Original baseline 427 runtime / 111 field. Interrupted pass 427 / 114. Current **427 runtime checks and 117 field tests, zero failures** in runtime15.log and field15.log. Guard selftest6 and all five audit7 cases passed. Git diff --check passed with inherited CRLF warnings. No full Forge suite or unscripted playthrough this continuation.
- Final executable passed aimed15, drive15, range15, pointer15 and pack15. Includes aiming across the rail without duplicate spending, six strikes, partial and seated reloads, two withdrawals back to original stock, horse taming, riding, lead, release, hitch, reload and untie, pack/chest pointer transfers and predator/prey response. Inspect drive15/nail-start.png and nail-seated.png, range15/lead.png and hitch.png, pointer15/transfer.png and pack.png. These are disposable worlds using real gameplay inputs with scripted positioning. The pointer route injects relative movements, not a physical mouse test.
- Immediately preceding load-sharing build passed joints13, slats13, lash13, drive13. Rerun joints, slats and lash on the final executable when continuing. Earlier build4 passed offer11 (wolf), stream12 alps (including airborne banks), wild12 (meat, farms and chests), gather12 (pickup) and drive11. Inspect offer11/offer.png, stream12/banks.png and gather12/reach.png. No later changes to those animal or water systems. The new third joint and loading have native coverage only. A rendered three-post route would be valuable.
- The companion handoff lists early failures. Do not mistake them for final status. Builds 2 and 3 and several test attempts hit physical memory pressure. Wait for the system to recover. Never lower the floor or disable guard. One prior launcher log recorded 91.2% whole-system CPU and guard exit 125. No proven cause for the VS Code report. Preserve launcher logs. See the companion note for measured frame spikes and foreground versus background pacing.

## Implemented gameplay

- B with timber, F cycles preview to Brace, place. Hammer 3, sight rail at post, LMB three times per nail, two nails per joint. Hits 1 and 4 debit one each. F retains quick fixing of untouched joints. C with hammer withdraws the last individually driven nail including from a finished pair. First pull releases that support. Last support released gives a new 60-second brace. Other paid supports survive. Partial work is saved but contributes no added strength. Quick, assisted and legacy points lack individual extraction records. Do not reinterpret legacy journals. Aim is constrained along the member axis. No arbitrary transverse face coordinates yet.
- More than two supports may now be fastened to a rail. Directly sight each additional one after the first two. Loads on three or more distinct timber bearings split across successive simply supported bays with end overhangs. Mixed, coincident and uplift cases retain previous estimate. No dynamic fracture or stiffness solver. See engine/forge/gameplay/{Field,FieldState,Framing}.cpp, engine/app/Expedition{Timber,Art}.cpp and tests/forge/test_field_{timber,lashing}.cpp.
- Raw meat earned by dressing game, empty hands 0, crouch still facing a wild wolf within 7 m. One wolf cautiously approaches for up to 9 seconds, then 15 s cooldown. F within 3 m consumes one meat on success. Other wolves remain dangerous. LMB stay/follow. The stay state works, visual sitting is limited. Existing pursuit has personal speed and alert delay, short bursts and last-seen memory. Pack15 still shows three wolves pursuing by the same sampled instant, so tune individuality further. Keep wolves and bears dangerous.
- Earlier work in this tree already added horse water crossing/shore seeking, slower leading and same-session roaming, automatic deep-water dismount, mouse pack and chest controls, provisional pickup reach, fewer generated camps and wildlife territories and independent riverbank variation. Do not redo these from scratch. Check actual travel spacing against the requested 10–15 minutes between camps. The aerial Alps view shows variable edges but fairly straight overall drainage. The separate InlandReach experiment is not the runtime water system.

## Immediate next work | fix the horse rope attachment

I stopped at inspection when asked to hand off. **No head attachment edit was made.** The current final screenshot D:/WorldForge/logs/resume-1412b/range15/lead.png confirms a visible lead from the glove, but it terminates inside the shoulder. Earlier range4/lead.png had a coil hiding most of it. Equip 9, F near a tame horse to lead, E to release, LMB near a trunk, timber or ground log to hitch. LMB with rope unties. A hitched horse currently saves a waiting position and recomputes nearest anchor each frame. It does not save a physical knot or anchor identity.

1. Inspect ExpeditionArt.cpp around 828 and 1124. Both hitched and led ropes use a fixed yaw-only offset {0,1.46,-.56}. ExpeditionField.cpp around 635–699 actually draws the horse with interpolated position, wrapped yaw, floor pitch and roll and the animated skin matrix. Expedition::draw calls drawField after drawing the cables. Do not read the prior frame's shared Figure pose. It is reused by multiple horses. Factor the gait frame choice and body transform into shared helpers, then derive the attachment using the same frame's head matrix and body transform for both ropes. Use engine row-vector order. Check Math.hpp and the skinning path. Avoid hardcoded screen offsets.
2. Original D:/Downloads/sleipner-horse-standard.glb skin indices 40–42 Neck1–3, 43 Head, 115 Jaw. scripts/worldforge/range_pack.py bakes 440 frames by 116 matrices in D:/WorldForge/assets/range-v1/horse.anim. Converted mesh already applies scale and basis. Read-only guarded probe D:/WorldForge/logs/resume-1412b/muzzle.py measured vertices weighted to head/jaw. Near bind-space z=-1.60 m, y spans about 1.405–1.809 m and half-width is .086 m. At z=-1.65, y spans 1.41–1.707 with .089 m half-width. Use the data to fit a visible lead knot or halter and validate side, front and walking views. Measure rather than guessing final position. Preserve originals. No Blender work required.
3. Also fix misleading hitch feedback when horse is more than 3.5 m from handler. ExpeditionField::wildKeys can advertise hitch based on hitchPoint near the horse, but FieldLife::command_pet refuses at this handler distance and the message currently implies save failure. Keep transaction and reach checks. Test cancelling, mounting, out-of-reach and moved/removed anchors. Later persist a specific anchor safely across reloads. Rerun check_range.py and field tests and inspect actual frames.
4. Continue job 3 with a rendered three-post fixture, oblique surface picking and support removal. Then persistent damage and cutting/weakening, moving hinges and gates. Continue geographical animal variety using the 72 supplied GLBs in D:/Downloads/animals, pursuit and temperament, survival balance, more natural river reaches and vegetation. Keep real geographical streaming. Avoid claims of full water simulation, complete species coverage or finished structural physics.

## Guarded reproduction

Run commands sequentially in VS18 x64 developer PowerShell in the worktree. Use a new directory for each run. Absolute Python matters because sandbox LOCALAPPDATA may be remapped. If using a plain PowerShell session, import the VS DevShell module first as shown. Check each exit code and stop on error.

~~~powershell
Set-Location 'C:/Users/Work/.codex/worktrees/worldforge/gameengine'
$vs='C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools'
Import-Module "$vs/Common7/Tools/Microsoft.VisualStudio.DevShell.dll"
Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64'
$cmake="$vs/Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe"
$py='C:/Users/Work/AppData/Local/Python/pythoncore-3.14-64/python.exe'
$env:LINK='/CGTHREADS:1'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:GDAL_CACHEMAX='64'
$env:PROJ_NETWORK='OFF'
$out='D:/WorldForge/logs/opus-'+(Get-Date -Format yyyyMMddHHmmss)
New-Item -ItemType Directory $out -ErrorAction Stop
& $py -B scripts/guard.py --timeout 900 --cpu-percent 32 --memory-mib 1450 -- $cmake --build --preset windows-runtime --parallel 1 --target BobbinMill forge_tests runtime_tests
if ($LASTEXITCODE) { throw 'Build stopped' }
& $py -B scripts/guard.py --timeout 900 --cpu-percent 35 --memory-mib 1220 -- "$PWD/build/windows-runtime/engine/forge/forge_tests.exe" --tmp "$out/field-temp" --golden "$PWD/tests/forge/golden/m1a_golden.txt" --filter field_
if ($LASTEXITCODE) { throw 'Field tests stopped' }
& $py -B scripts/guard.py --timeout 900 --cpu-percent 35 --memory-mib 1220 -- "$PWD/build/windows-runtime/engine/runtime_tests.exe"
if ($LASTEXITCODE) { throw 'Runtime tests stopped' }
& $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_range.py "$out/range"
if ($LASTEXITCODE) { throw 'Horse test stopped' }
foreach ($view in 'drive','aimed','joints','slats','lash') {
    & $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_timber.py "$out/$view" $view
    if ($LASTEXITCODE) { throw "Stopped at $view" }
}
& $py -B scripts/guard_selftest.py
if ($LASTEXITCODE) { throw 'Guard self-test stopped' }
& $py -B scripts/guard_audit.py
git diff --check
~~~

Use the same offline script limits for check_pet.py OUT offer, check_pack_response.py OUT, check_stock_pointer.py OUT, check_stream.py OUT alps, check_wildlife.py OUT and check_gather_reach.py OUT. Use fresh disposable worlds. Do not run concurrent heavy workloads. Update the handoff again before usage runs low.
