# Video to motion: research and workflow (V1.4 brief §29)

**Status: research and workflow.** No pose estimator is built into Bobbin Mill or WorldBuilder, and none is
added in V1.4. This session recorded and processed no video: there was no camera, no user recording and no GPU.
Everything from **step 4** onwards exists and is tested on Linux with Blender 5.3 (`tests/blender_mocap.py`,
`tests/test_motion_cleanup.py`, `tests/test_humanoid.py`). **Steps 1–3 rely on external tools** that you run
yourself; their claims below come from web searches only (see *Sources*), not from running them.

## The pipeline

```
video (phone / webcams)
  │ 1 capture          you: lighting, framing, T-pose, calibration
  ▼
external pose tool     2 reconstruction: FreeMoCap, Rokoko Vision, or a research model
  │ 3 export           BVH (preferred) or FBX: a skeleton with one action per take
  ▼
Blender 5.3 + WorldBuilder
  │ 4 import           File › Import › Motion Capture (.bvh) / FBX
  │ 5 map              Map Bone Names (Mixamo, Rigify DEF-, CMU-style BVH)          [exists]
  │ 6 retarget         the armature becomes the Animation source of a standard
  │                    humanoid (bobbin_humanoid_v1); armature-space retargeting      [exists]
  │ 7 clean up         Motion Clean-up: smooth, foot plants locked, ground, loop     [exists]
  │ 8 preview          play the standard humanoid in Blender's viewport
  ▼
  9 publish            Publish Character: clips idle / walk / run (+ jump, fall,
                       land, swim, seated), root drift removed, sliding reported      [exists]
  ▼
Bobbin Mill            10 runtime: clip playback, gait sync, foot IK                  [exists]
```

## 1. Capture

These are recommendations, not measured results:

- **Camera.** Hold it still on a tripod, at hip height, with the whole body in frame for the entire take. Shoot at
  60 fps if the camera can. Motion blur ruins limb detection, so use bright, even lighting.
- **Clothing.** Wear fitted clothing that contrasts with the background. Loose coats hide the knees and hips.
- **Start of each take.** Stand in a T-pose or A-pose for one second, so the retarget has a reference pose.
- **Locomotion.** Walk across the frame and back, filmed side-on, for the walk and run cycles. Film in-place
  actions (idle, jump) facing the camera at about 30°.
- **More cameras give better depth.** One camera has to guess depth. FreeMoCap triangulates from 2–4
  synchronised cameras with a ChArUco calibration board, which gives far better depth.
- **Short takes.** Keep each take to 2 minutes or less, recorded at 1080p. Longer or larger takes make
  reconstruction slower and heavier on memory.

## 2. Reconstruction: candidate tools

| Tool | What it does | Licence (as reported, not verified from the LICENSE file) | How to use it with Bobbin Mill |
| --- | --- | --- | --- |
| FreeMoCap | Multi-camera markerless capture to a 3D skeleton, with a Blender output path | AGPL-3.0; a commercial licence is offered on request | Install and run it as a **separate program**. Do not embed or link it in WorldBuilder or the engine. The motion you record is your data |
| Rokoko Vision (Rokoko) | Browser-based capture from one camera (two on paid plans) | Proprietary service. The free tier offers FBX export, and BVH needs a paid plan. Processing limits differ between Rokoko's own pages. The terms for commercial use of **your own captures** were not found | Read Rokoko's terms before using captures in a released game |
| MediaPipe Pose Landmarker (Google) | 33 landmarks per frame from one camera, in image and metric "world" coordinates | Believed to be Apache-2.0, but the search did not confirm the model card | Landmarks are not a skeleton. A converter would have to fit joint rotations; none exists here |
| WHAM (CVPR 2024) | One video to world-grounded 3D body motion (SMPL), using camera motion from SLAM | Not established. Its README defers to a License section. One third-party listing says MIT, but this is unconfirmed. It needs the **SMPL** body model | Research use. See the SMPL row |
| GVHMR | One video to world-grounded motion (SMPL) | Appears to be non-commercial; not confirmed | Research use only |
| SMPL / SMPL-X body models (Max Planck) | Body model required by WHAM, GVHMR and similar tools | **SMPL-Body** is CC BY 4.0 (attribution, without the shape blendshapes). The full SMPL and SMPL-X models are licensed for research; commercial use needs a paid licence (Max Planck Innovation / Meshcapade) | Do not ship SMPL meshes or parameters. Retargeted joint rotations on your own skeleton are a separate question; ask the licensor before commercial use |

**Recommendation for this project.** Start with FreeMoCap, run as a separate program, with two or more cameras.
Rokoko Vision is a quick single-camera alternative once its terms suit you. Treat the SMPL-based research models
as research until their licences, and SMPL's, are confirmed for your use.

## 3. Export

| Format | Notes |
| --- | --- |
| BVH (preferred) | Imported by Blender's built-in BVH importer. Mixamo-style and CMU-style joint names are mapped automatically (step 5) |
| FBX | Imported by Blender's FBX importer. Mixamo-named rigs map automatically. Other rigs need their bones renamed, or a name map added to `services/humanoid.py` |

Neither the FreeMoCap Blender output armature nor Rokoko's skeleton naming was tested in this session. If Map
Bone Names reports unmapped core joints, rename the bones in Blender. Alternatively, send the joint list so a map
can be added (one dict, the same as for `CMU_BVH`).

## 4–9. In Blender: the tools that exist

All of these steps are in the WorldBuilder **Author** panel:

- the buttons **Humanoid**, **Map Names** and **Publish Character**;
- with an armature selected, the *Character rig* box, which holds **Animation source** and the Motion Clean-up
  button.

They were added in V1.2 and V1.3, and are covered by `docs/v1.2/HUMANOID_STANDARD.md`.

1. **Import** the BVH or FBX. Keep Blender's defaults: Z up, metres. If the importer scaled the rig, apply the
   scale.
2. **Map Bone Names.** Renames known joints to the standard (`pelvis`, `thigh_l`, `calf_l` …). Extra joints (for
   example `LHipJoint`, `LowerBack`) are left alone.
3. **Animation source.** On the standard humanoid (made with Humanoid Template or Fit Rig to Mesh), set the
   imported armature as the **Animation source**. Retargeting runs in armature space, relative to the rest poses,
   so different proportions are handled. The source needs only the core joints (`SOURCE_CORE`).
4. **Name the actions.** Use `idle`, `walk` and `run` (required), and optionally `jump`, `fall`, `land`, `swim`
   and `seated`. One action per take.
5. **Motion Clean-up** on each action. It is applied at publish, and your action is never changed:
   - **Smooth (frames):** Gaussian smoothing of local rotations and of the pelvis path, for jitter.
   - **Lock planted feet:** a foot counts as planted when it is within the plant height of its lowest point and
     slower than the plant speed. Planted feet are pinned using two-bone IK. Use speed 0 for treadmill or
     in-place takes.
   - **Feet on the ground:** the planted ball height is moved onto the floor (z = 0).
   - **Trim to a loop:** cuts the take at the two best-matching frames near its ends.
6. **Preview** in the viewport: play the timeline with the standard humanoid selected. Watch for:
   - knees popping;
   - feet crossing;
   - spine jitter that remains (raise Smooth);
   - feet lifting during a plant (raise Plant height).
7. **Publish Character.** Writes `<world>/characters/player/`:
   - the skeleton and the clips (root drift removed, root speed recorded);
   - a report of foot sliding before and after clean-up.
8. **Runtime.** The engine plays the clips and synchronises gait to speed, with foot IK on the ground. Physics
   stays authoritative: animation never moves the capsule.

## Quality checks before accepting a clip

| Check | Where | Pass |
| --- | --- | --- |
| All core joints mapped | Map Bone Names report | no unmapped core joints |
| Foot sliding | Publish Character report | well below the raw value. A planted foot should move by centimetres, not decimetres |
| Loop seam | Viewport, with loop trimming on | no visible pop at the wrap |
| Ground contact | Viewport side view | balls on z = 0 during plants, no floating or sinking |
| In game | Walk and run in the engine | no visible sliding at normal speeds. This needs your **visual approval**; it is not claimed here |

## What is not done (honest list)

- **No pose estimation from video inside WorldBuilder.** It is not done, and it is not planned without a
  licence-clean model.
- **No landmark-to-rotation solver** (MediaPipe-style points to joint rotations).
- **No hand or face capture.** Finger joints are optional in the standard, and no facial rig exists.
- **No motion matching.** The plan for it is in `docs/v1.2/MOTION_RESEARCH.md`.
- **Not run:** no real video has been processed. FreeMoCap and Rokoko export naming is untested, and clip quality
  on Windows has not been checked.

## Sources (web search, 2026-12-02; open each LICENSE or terms page before relying on it)

- [freemocap on PyPI](https://pypi.org/project/freemocap/1.1.1);
  [CG Channel on FreeMoCap](https://www.cgchannel.com/?p=128818)
- [Rokoko Vision](https://www.rokoko.com/products/video); [Rokoko pricing](https://rokoko.com/pricing/);
  [CG Channel on Rokoko Vision](https://www.cgchannel.com/2023/09/check-out-free-browser-based-ai-mocap-tool-rokoko-vision/)
- [MediaPipe Pose Landmarker guide](https://ai.google.dev/mediapipe/solutions/vision/pose_landmarker)
- [WHAM repository](https://github.com/yohanshin/WHAM); [WHAM paper](https://arxiv.org/abs/2312.07531);
  [WHAM project page](https://wham.is.tue.mpg.de/)
- [GVHMR paper](https://arxiv.org/html/2409.06662v1)
- [SMPL licence](https://smpl.is.tue.mpg.de/license.html); [SMPL-X model licence](https://smpl-x.is.tue.mpg.de/modellicense.html);
  [Meshcapade body models](https://meshcapade.com/assets/body-models)
- [OpenCap Monocular](https://github.com/utahmobl/opencap-monocular): a WHAM-based project under the PolyForm
  Noncommercial licence, an example of downstream terms
