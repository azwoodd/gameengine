# Motion capture and motion matching — V1.2 research and plan (Phase E)

Status: **RESEARCH**. Nothing here is implemented yet beyond the target it depends on: the standard skeleton
and clip pipeline (`docs/v1.2/HUMANOID_STANDARD.md`), which every captured clip must end up on. No video was
recorded or processed in this session (no camera or user recordings were available).

## Licences (checked 2026-11-30; confirm the LICENSE files before adopting anything)

| Candidate | Use | Licence | Verified | Consequence |
|---|---|---|---|---|
| FreeMoCap (freemocap/freemocap) | Multi-camera markerless capture to 3D skeleton; Blender output | AGPL-3.0 (commercial licence available on request) | Web search (README badge, package listings); LICENSE file not opened | Use as a **separate offline tool** the user runs; do not link or embed it in Bobbin Mill or WorldBuilder. Its output (motion data the user recorded) belongs to the user |
| MediaPipe Pose (Google) | Single-camera 2D/3D landmarks | Apache-2.0 (from knowledge) | NOT verified this session | Usable as a library in a bounded offline worker |
| orangeduck/Motion-Matching | Reference implementation of motion matching / learned motion matching | Code believed MIT (from knowledge) | NOT verified (search found no licence text) | Study the design; re-implement from the published article if the code licence is not confirmed |
| LaFAN1 (Ubisoft) dataset used by that repo | Motion database | Believed CC BY-NC-ND 4.0 (non-commercial, no derivatives) | NOT verified | **Do not ship or derive clips from it** — the code licence and the data licence are separate |
| MPFB2 / MakeHuman | Blender-native human creator; reference human for the renderer | Code GPL-3.0; MakeHuman system assets CC0, some newer system materials CC-BY, third-party asset packs vary | Web search (makehumancommunity licence pages) | Good candidate for the reference human: use CC0 system assets, record any CC-BY attribution, check every third-party asset individually |

Sources: [freemocap on PyPI](https://pypi.org/project/freemocap), [freemocap on ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Ffreemocap%2Ffreemocap),
[MakeHuman licence](https://static.makehumancommunity.org/about/license.html), [MakeHuman asset packs](https://static.makehumancommunity.org/assets/assetpacks/index.html),
[asset pack FAQ](https://static.makehumancommunity.org/assets/assetpacks/faq.html), [MPFB2](https://github.com/makehumancommunity/mpfb2),
[Learned Motion Matching article](https://www.theorangeduck.com/page/learned-motion-matching).

## Recommended capture pipeline (no new AI model)

```
phone / webcams ──► FreeMoCap (offline, user's PC, bounded) ──► Blender (FreeMoCap add-on output armature)
   ──► WorldBuilder "Retarget To Standard" (planned) ──► clean-up in Blender (filter, ground, foot contacts)
   ──► actions named idle/walk/run/... ──► Publish Character (exists) ──► runtime clips (exists)
```

1. **Capture**: 2–4 synchronised cameras at 60 fps give far better depth than one; a single phone works for
   in-place clips. Record a calibration board (FreeMoCap's ChArUco flow) and a T-pose at the start.
2. **Reconstruction**: FreeMoCap runs pose estimation per camera and triangulates 3D landmarks. Run it as an
   external process from WorldBuilder only through the existing bounded task runner (one heavy job, timeout,
   cancel, memory guard on Windows) — never inside the engine.
3. **Retarget to the standard** (WorldBuilder, planned next): map landmark/armature joints to
   `bobbin_humanoid_v1` (a name map like the Mixamo one), transfer rotations relative to the rest pose, scale
   by leg length; constrain root height so the feet meet the ground.
4. **Clean-up tools** (planned, in Blender): low-pass/Butterworth filter on rotations (jitter), ground
   alignment, foot-contact detection (foot speed + height thresholds) with contact locking to remove sliding,
   loop detection (pose distance between candidate start/end frames), segment trimming.
5. **Publish**: the existing packer removes locomotion drift and records root speed; the runtime syncs gait.

Interchange format: the clip JSON already defined by the humanoid standard (per-frame local t/r/s on the
standard skeleton). BVH/FBX are import formats on the Blender side, not engine formats.

## Motion matching plan (runtime)

Introduce only after the captured database is broad (several minutes of varied locomotion).

1. **Database build (offline compiler step)**: for every clip frame, a feature vector — future trajectory
   positions/directions at +0.33/0.67/1.0 s (root space), left/right foot positions and velocities, hip
   velocity; normalised per feature group. Stored with the clips.
2. **Runtime search**: every 0.1–0.2 s (or on input change), query with the current pose features plus the
   desired trajectory from the character controller (physics stays authoritative; animation follows the
   capsule). Brute force over a few thousand frames is cheap; add a KD-tree/bounding-volume acceleration later.
3. **Transitions**: inertialisation (decaying offset from the old pose) instead of cross-fades; ozz blending
   remains for layered upper-body and state clips.
4. **Correction**: foot IK (two-bone) to planted contacts; root-motion warping only within what the capsule
   moved; never let animation move the capsule.
5. **Learned motion matching** (compressing the database with networks) is explicitly out of scope until the
   plain version runs well.

## Resource bounds for capture/processing
FreeMoCap/MediaPipe processing is CPU/GPU heavy: run one job at a time under `scripts/guard.py` on Windows,
with a timeout, cancel file and the 6 GiB commit cap; cap video resolution (1080p) and duration per clip
(≤ 2 min) in the WorldBuilder task; never start processing automatically in the background.
