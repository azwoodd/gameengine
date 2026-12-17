# GitHub follow-up and small experiments | 14 December 2026

Read first alongside [the build plan](ASYE_FREE_BUILDING.md) and [the water replacement plan](ASYE_WATER_REPLACEMENT.md). This updates the earlier shortlist. Two standalone research probes ran, with no changes to engine code, game data, installed dependencies or saves. Results establish feasibility in narrow cases. Neither prototype has run inside Asye.

## What to try first

| Need | First choice | Decision after inspection |
|---|---|---|
| Inland flow that responds to a new channel | [FluxCell](https://github.com/uihilab/fluxcell/tree/c62d8118839831529399b33815bac52a94738f55) | Use the tested CPU reference as a numerical comparison for a small native implementation. It now takes precedence over starting with a pipe model by default. |
| Visible water | [tuxalin/water-shader HLSL](https://github.com/tuxalin/water-shader/tree/5370b57f2384cdac460c9f704e6380e71b778359/shaders/hlsl) | First D3D11 rendering experiment. Test depth, absorption and shore foam on the new joined mesh. Shader repository inspected, no visual or performance comparison yet. |
| Fast, deliberate placement | [Sawhorse inference](https://github.com/sawhorse3d/sawhorse/tree/eb922b080d663f873d67e7977b4e8933a3af0f58/crates/inference/src) | Use its separation of picking and inference as a design reference in C++. No Rust or CAD application dependency needed. |
| Structural load distribution | [Gustave lower-level solver](https://github.com/vsaulue/Gustave/tree/35abc08226dbbe540c25b27cb61a2d04c0a6dc69/components/core/include/gustave/core/solvers) | Optional offline comparison after point joints exist. Retain our own anchor locations, bending and moving bodies. Avoid its cube-world API for timber. |

## A tangible building loop

The goal is for intention to take fewer actions than fighting a transform widget. The player points at real wood. Precision controls stay available for unusual pieces. The shape, weight, length and inventory identity of each piece survive. No global voxel grid.

**One rail.** Carry a board and click the near post face at the desired height. A visible small clamp holds that contact. Aim at the second post. The rail rotates about the first contact, showing both overhangs, gap and contact quality. Offer three solutions when appropriate, level, follow the two picked heights, or align to the face. Wheel slides stock along its length. Flip changes which face is out. Confirm pins the actual pose. Choose hammer, nail mode, click the two indicated contacts. Let the player move on immediately or deliberately release it loose. In a cluttered corner, cycle visible candidate pairs and show their outlines. Unrelated camp prompts should not take input while placing.

**One fence run.** After the first bay, remember its axis, heights and intervals in a temporary local guide. Point to the next post or bend. Preview repeated placements against the actual wood pile. A repeat consumes a different valid piece, never duplicates stock. Space evenly along a selected span, offer a shorter last bay and show missing lengths in advance. A different route along a hillside can follow grade or step down while keeping rails level. No need to select a fence recipe.

**One house.** A sill defines local axes. Adjacent boards suggest flush edge and end alignment. Save guide marks for sill and lintel heights. Reserve empty openings for windows or a door. A rectangular opening can remain open, take a shutter or receive a hinged leaf. A stair helper measures rise and run between two chosen landings, previews the repeated physical treads and nearest matching stock, checks headroom using the actual character capsule and rejects an impossible run. Guides cost nothing and collide with nothing. The physical pieces are independently removable. This is the path from a single contact to freeform architecture.

### Evidence behind the controls

Sawhorse's [pick.rs](https://github.com/sawhorse3d/sawhorse/blob/eb922b080d663f873d67e7977b4e8933a3af0f58/crates/inference/src/pick.rs) handles visibility, depth and screen-space proximity. [infer.rs](https://github.com/sawhorse3d/sawhorse/blob/eb922b080d663f873d67e7977b4e8933a3af0f58/crates/inference/src/infer.rs) and [lib.rs](https://github.com/sawhorse3d/sawhorse/blob/eb922b080d663f873d67e7977b4e8933a3af0f58/crates/inference/src/lib.rs) separate inferred alignments and priority. Adapt priority to the task. An endpoint can win when spanning. In nail mode the exact visible face hit wins, with no automatic jump to a corner. Use camera depth to convert a small pixel radius into a bounded world tolerance. Keep the previous candidate until it clearly loses. Display its joint and gap before consuming inventory.

[BenchUp](https://github.com/zerobuck3d/benchup) is worth studying for board-to-board joinery and exact assemblies. [Timberframe Studio](https://github.com/takzen/timberframe-studio) is a useful plan-view reference for lines, post points and copy operations. [ImGuizmo](https://github.com/CedricGuillemet/ImGuizmo) suits a developer precision mode in the existing Dear ImGui overlay. Restrict it to translation and rotation, convert camera-relative matrices explicitly, and test against the pinned ImGui version. Keep the ordinary interaction focused on faces and contacts.

### Standalone placement result

[placement_probe.mjs](placement_probe.mjs) uses two contact points and a reference face. The line between contact points defines the long axis. Project the face normal perpendicular to that axis and complete an orthogonal frame. A 2,000 mm rail spanning 1,750 mm leaves 125 mm at each end. Moving the pivot should change the split of those 250 mm, never the length. A short rail gets a clear rejection. In the game, offset from the support plane by the stock's actual half-thickness and resolve non-coplanar contacts before confirming. A nearly parallel reference normal needs a retained face or an explicit alternative. The probe rejects this ambiguity.

Across 1,000 synthetic orientations including vertical, maximum length error was 6.83e-13 mm or less, and maximum anchor round-trip error was below 5.22e-13 mm in JS double precision. Seven synthetic contact interval checks covered a valid pair, missing, same, gapped, shallow or obstructed backing and insufficient reach. These tests use supplied hit intervals. Real tapered mesh ray casts, near-parallel continuity, millimetre serialization, stock consumption, camera motion and user comfort remain untested.

**Next C++ test.** At identical camera positions turn the preview through vertical, select an off-centre anchor, vary roll, serialize its two endpoints plus orientation, then compare the selected contact after reload. Include a near post blocking a far one. Capture a mouse-only run by a first-time player. Proposed usability targets are a first fence bay in under two minutes with stock ready, a repeat bay in under 30 seconds and zero accidental debits. Record time, cancelled drags and wrong target selections. These are targets, not results.

### Why a structural library alone cannot solve this

Gustave's [Node](https://github.com/vsaulue/Gustave/blob/35abc08226dbbe540c25b27cb61a2d04c0a6dc69/components/core/include/gustave/core/solvers/structure/Node.hpp) carries mass and foundation status. [Link](https://github.com/vsaulue/Gustave/blob/35abc08226dbbe540c25b27cb61a2d04c0a6dc69/components/core/include/gustave/core/solvers/structure/Link.hpp) has node IDs, normal and directional conductivities. With one node per board and equal link properties, moving a nail from the centre to the end gives identical inputs. A simple experiment should change only the anchor offset. A 10 kg virtual load supported at a horizontal arm of 0.1 versus 1.0 m has gravitational moments of 9.81 versus 98.1 N m. Require the game's deflection or failure ordering to distinguish them. Retain actual lever arms and centre of mass. Compare a multi-node model with the current Framing.cpp beam logic before adopting any extra solver. Use Jolt for active motion. A stable component that merely unloads must keep its joints.

## Actual water trial

[FluxCell probe](fluxcell_probe.mjs) ran on Node 20.20.2 with the MIT CPU ReferenceSolver. Source, licence, exact revision and logs live in D:/WorldForge/logs/free-world-1797205217536/flux-research. Only [reference.mjs](https://github.com/uihilab/fluxcell/blob/c62d8118839831529399b33815bac52a94738f55/src/reference.mjs), [model.mjs](https://github.com/uihilab/fluxcell/blob/c62d8118839831529399b33815bac52a94738f55/src/model.mjs) and [LICENSE](https://github.com/uihilab/fluxcell/blob/c62d8118839831529399b33815bac52a94738f55/LICENSE) were fetched. No NPM install. Do not bundle the project's terrain or logo. The GPU implementation uses WebGPU/WGSL. It does not directly run as HLSL in Asye.

The fixture has 48 by 32 cells at 0.5 m, closed walls, a stepped 118 m³ reservoir and two empty receiving channels. It rests for four simulated seconds, opens a north cut for three, then compares two branches for seven more seconds. Both begin at exactly the same water state. The intervention raises the first opening to 1.8 m while lowering a second opening to 0.5 m. Each edit rebuilds the CPU solver with the previous depth and momenta. The [API](https://github.com/uihilab/fluxcell/blob/c62d8118839831529399b33815bac52a94738f55/docs/API.md) describes bed editing, but the retrieved CPU reference lacks a setBed method. Preserve forcing, time and accounting externally for a real adapter. This closed test has no rain, boundary flows or external forcing. A JSON round trip of bed, state and time after two seconds of diversion tests five more seconds of continuation.

| State | North channel m³ | South channel m³ | Other downstream cells m³ |
|---|---:|---:|---:|
| Closed, four seconds | 0 | 0 | 0 |
| North open, three seconds | 6.916 | 0 | 0 |
| No intervention, seven more seconds | 25.283 | 0 | 0 |
| Diverted, seven more seconds | 7.635 | 15.958 | 0 |
| Raised all the way to 3 m instead | 7.569 | 15.957 | 0.080 |

These numbers are stored volumes, not flow rates. Water already in the first channel stays there. All depths stayed finite and nonnegative. Maximum absolute total-volume error was below 3e-13 m³, closed-state drift zero and resumed versus uninterrupted final state difference zero for this fixture. There were 1,779 combined solver steps including control and replay. This is a tiny accuracy check, not a real-time performance measurement, game save test or proof of frame-rate independence.

**The failed first trial matters.** The initial no-spill assertion failed when a wet plug was raised to 3 m in one edit. A depth-preserving edit can raise the free surface above neighbouring banks. The original failure is preserved in full-raise.log. The separate high case now confirms spill as a regression observation. The default fixture retains the strict no-spill assertion with a lower dam still above the original 1.5 m waterline. Before implementing terrain dumping, compare gradual fill in small increments with an explicit volume-displacement step into adjacent accessible cells. Measure added kinetic energy, volume error, edge discharge and maximum water height. A high instantaneous edit must not launch implausible water jets or erase trapped water.

### Other genuinely useful candidates

- [lisyarus/webgpu-shallow-water](https://github.com/lisyarus/webgpu-shallow-water/tree/d73d987ddb5db03a8c0563b5172d3c330e89fffd) is the recommended simpler comparison. Editable terrain, staggered face flows and donor outflow scaling directly match the earlier pipe proposal. Run identical fixtures against the native implementation. Prefer the simpler approach only if it also passes still-water, dry ridge, dam break and tile-boundary gates.
- [mujoco-water](https://github.com/stanbot8/mujoco-water/blob/main/include/mjwater/shallow_water.h) is an unusually relevant C++20 lead. Its shallow-water header and immediate types, grid and grid_ops headers use ordinary C++ in the inspected paths. Do a compile-only isolation test before adding any MuJoCo dependency. Inspect HLLFlux and the bathymetry source carefully. For a resting 1 m versus 0.5 m depth step with equal water surface, zero momentum and piecewise constant traces, its HLL mass term evaluates to about 0.783 m²/s per unit width rather than zero. The inspected bed source adjusts momentum, and negative depth is clipped. This is a source-level concern, not a run of that library. Require a stepped lake and a dry ridge test before reuse.
- [SimpleHydrology](https://github.com/weigert/SimpleHydrology) is an upstream terrain-generation reference for stream and pool formation. Consider it for plausible headwaters and the initial river corridor, never as the authority that resets an edited channel.
- [nikolai3d/waterfall](https://github.com/nikolai3d/waterfall) demonstrates localized 3D particle waterfalls with obstacle interaction. Study its impact silhouette and spray. First ship a discharge-driven lip sheet and local particles with a single downstream volume transfer. A costly local 3D solver is a later visual option only.

### First graphics spike

The shader candidate's [water.fx](https://github.com/tuxalin/water-shader/blob/5370b57f2384cdac460c9f704e6380e71b778359/shaders/hlsl/water.fx) and [water includes](https://github.com/tuxalin/water-shader/tree/5370b57f2384cdac460c9f704e6380e71b778359/shaders/hlsl/water) separate depth, radiance, foam, waves and displacement. Its README expects scene reflection and refraction inputs with depth. Check individual include licences and texture rights before importing. Start with new inputs in Renderer.cpp and engine/render/Shaders.hpp, keeping Asye's projection, sky and weather. First render only the opaque depth and thickness debug views. Then add colour extinction and sky reflection, then foam driven by shore distance and velocity. Disable ocean displacement in narrow streams. Bind real flow vectors from a recorded test fixture before the native solver exists. Keep the rendering test independent of the simulation choice. Require a side-by-side capture at the player's river at 20:54, bright noon and a lake confluence, with a GPU time comparison. No visual parity claim is justified yet.

## Reproduce on this machine

Use the worktree and PowerShell setup in [the prior checkpoint](FREE_WORLD_2026-12-14.md). The lab is external to Git. If missing, restore the three pinned files above as flat files beside each other. Run one job at a time.

```powershell
$lab="D:/WorldForge/logs/free-world-1797205217536/flux-research"
$py="$env:LOCALAPPDATA/Python/pythoncore-3.14-64/python.exe"
$node=(Get-Command node).Source
$probe="$PWD/research/worldforge/fluxcell_probe.mjs"
& $py -B scripts/guard.py --timeout 90 --cpu-percent 30 --memory-mib 600 -- $node --experimental-permission --allow-fs-read="$lab" --allow-fs-read="$probe" "$probe" "$lab/reference.mjs"
& $py -B scripts/guard.py --timeout 90 --cpu-percent 30 --memory-mib 600 -- $node --experimental-permission --allow-fs-read="$lab" --allow-fs-read="$probe" "$probe" "$lab/reference.mjs" high
& $py -B scripts/guard.py --timeout 60 --cpu-percent 30 --memory-mib 600 -- $node "$PWD/research/worldforge/placement_probe.mjs"
```

The passing logs are test.log, high.log and placement.log. Leave original evidence intact. The next useful integration is a tiny C++ field test comparing volume histories with these runs and a two-face mouse placement test with real split timber. Do not add a JS runtime to the shipped game.
