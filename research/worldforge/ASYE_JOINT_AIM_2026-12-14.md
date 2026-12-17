# Free World | Joint targeting | 14 December 2026

Read this before ASYE_ROAMING_2026-12-14.md (including the construction baseline at the end), ASYE_COMPANIONS_2026-12-14.md and earlier notes. Use C:/Users/Work/.codex/worktrees/worldforge/gameengine. Keep all previous work, untracked files, assets, saves and logs. No commit or cleanup. Keep the existing resource guard and one job at a time. Use the build and test limits in ASYE_ROAMING. The owner limited this pass to job 1, joint targeting, then a handoff. Trailer remains paused. No character overhaul or cave work in this pass.

## How to test

Launch scripts/worldforge/play_survival.cmd. Set a sawn board against posts, cycle F in preview to Brace, then place. With hammer or rope, point at the rail close to the intended support and press F. The green ring previews the joint. The prior two nails or two cord charge, separate F inputs and 60 second brace remain. The assisted and pinned build modes are unchanged.

ExpeditionTimber.cpp projects the camera ray onto the focused member using aimRank. Field.cpp uses the closest eligible support contact within 200 mm along the member of the sighted point, falling back to hand proximity outside that window. A direct hit on a paid contact is refused. Preview.support and Order.other lock the chosen support through job completion and the existing field plan validates it again. Existing Secure journal records retain the same upper-word support ID. ExpeditionArt.cpp draws the preview ring. Expedition.cpp exposes joint_target and secured diagnostics plus a script-only sight command that turns the camera without selecting an ID.

Limits include approximate axis-based targeting, the requirement to target the rail rather than just the upright, and no individual nail depth, new physics, hinge or damage model. Prioritise testing closely spaced rails, oblique views, overlapping supports, mixed cord and nails, and support removal during a job before broadening this. Preserve the existing controls. The next proposed feature after job 1 is progressive individual nail insertion. Keep the current two-nail cost per completed joint and plan backwards-compatible interrupted work and material accounting before changing persistence.

## Evidence

D:/WorldForge/logs/joint-aim-1412a. Compare against D:/WorldForge/logs/construction-baseline-1412a. Run scripts/worldforge/check_timber.py OUT aimed with a fresh output directory. This variant uses the existing sawn-board fixture and aims from the left side at the right joint. It checks the actual paid support, repeats F without spending, then reloads to complete the other joint and checks persistence.

Build linked FreeWorld.exe. Passed 427 runtime checks, 111 field cases, aimed, joints, slats, lash, guard selftest and all five guard audits. The final aimed rerun (marker.log) also checks a rendered first-person preview on the opposite side after reload. Inspected marker/joint-preview.png, turquoise ring clearly visible at the left support. Actual first contact was rail 25 and right post 28 from x -0.55. Nail count 32 then 30, still 30 on repeat, then 28 after fixing the other side. All tests used disposable worlds, scripted positioning and key inputs. No manual mouse test or full Forge suite this pass. git diff --check reported only inherited CRLF warnings. End of job 1.
