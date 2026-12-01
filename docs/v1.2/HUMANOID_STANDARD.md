# Bobbin humanoid standard v1 (`bobbin_humanoid_v1`)

One skeleton for the player, NPCs and every animation clip, so characters share one animation library and
captured motion (Phase E) has a fixed target. Implemented in `blender_addon/services/humanoid.py`
(authoritative table), the WorldBuilder **Author** panel, and the runtime `CharacterAnimator::load_package`.

## Skeleton

23 bones, UE-mannequin-style names (familiar to most tools; names only, no third-party data):

```
root (ground, between the feet)
└ pelvis
  ├ spine_01 ─ spine_02 ─ spine_03 ─┬ neck_01 ─ head
  │                                 ├ clavicle_l ─ upperarm_l ─ lowerarm_l ─ hand_l
  │                                 └ clavicle_r ─ upperarm_r ─ lowerarm_r ─ hand_r
  ├ thigh_l ─ calf_l ─ foot_l ─ ball_l
  └ thigh_r ─ calf_r ─ foot_r ─ ball_r
```

Optional extra bones are allowed (exported, not required): fingers (`thumb_*`, `index_*`, `middle_*`,
`ring_*`, `pinky_*`), twist bones (`*_twist*`), `ik_*`, `attach_*` (props, weapons).

## Conventions (Blender side)

| Item | Rule | Checked by Validate Humanoid |
|---|---|---|
| Units | metres; apply object scale | height 1.2–2.4 m, unscaled armature object |
| Facing | the character faces **−Y** (Blender front view looks at its face) | toes (ball) ahead of the ankles |
| Sides | `_l` bones on **+X** (the character's left) | hands/thighs on the right sides |
| Origin | `root` at the armature origin, on the ground between the feet | root within 5 cm of the origin |
| Rest pose | A-pose or T-pose; the rest pose is the bind pose | — |
| Bone roll/orientation | free (the exporter uses full bone matrices) | — |

## Runtime frame

The runtime character space faces **−Z**, +Y up, +X is the character's right. Export conjugates every joint
matrix by P: (x, y, z) → (−x, z, y), a proper rotation (180° about the vertical + Z-up→Y-up). Nothing is
mirrored, so the character's left stays its left, and it faces forward, not backwards (V1.2 defect C01 was
this class of error). Verified: Blender pose positions equal the exported data within 7e-6 m
(`tests/blender_character.py`), and Python forward kinematics equal ozz sampling within 0.4 mm (ozz's own
quantisation; `runtime_tests` "character package").

## Clips and states

Actions named `idle`, `walk`, `run` (required) and `jump`, `fall`, `land`, `swim`, `seated` (optional) — or
any action with a custom property `bobbin_state` — are sampled at the scene frame rate over the action's
frame range. Walk/run cycles should start at the same foot contact (left heel strike) because they share one
gait phase, and loop seamlessly (first frame = last frame).

* **In place.** Locomotion is physics-driven, so horizontal travel is removed: the root's, or the pelvis's
  when the root is static (Mixamo-style "hips move forward" clips). Only the straight start→end trend is
  removed; sway is kept. The travel speed is recorded (`root_speed_mps`) and the runtime plays walk/run at
  `character speed / clip speed`, so feet do not slide.
* Missing optional states fall back to idle; without a `seated` clip the driver is hidden in vehicles.

## Shared animation library (retargeting)

Set **Animation source** on a character's armature (Author panel, with the armature active) to another
standard rig — e.g. your library rig, a Mixamo rig after Map Names, or a capture rig. Publish Character then
plays that rig's actions on this character: each bone's rotation is transferred relative to the two rigs'
rest poses (so different bone rolls do not matter), the character keeps its own bone lengths, and the hip
travel/bob is scaled by the ratio of pelvis heights (so gait speed scales too). Rigs with different rest
poses work too (a T-pose library on an A-pose character, or the reverse): each character bone is first turned
onto the source rig's rest direction, so arms point where the source's point (`retarget_frames(align_rest=True)`,
tests/test_humanoid.py `test_t_pose_animation_on_a_pose_rig`). Bones only the character has follow their parent.
Verified: a 0.85x character plays a 1.4 m/s walk at 1.19 m/s with its own bone lengths
(`tests/blender_character.py`, `tests/test_humanoid.py` Retarget).

## Automatic rigging (V1.3)
**Fit Rig to Mesh** (Author panel) rigs a humanoid mesh by itself. The mesh must face -Y, be in metres, and be in a T-
or A-pose with the legs apart. The tool finds the joints from the mesh's shape, builds the standard armature there,
binds the mesh with automatic weights, and adds starter clips. Check the joint positions and Weight Paint before
publishing. Vertices the automatic weighting missed get their nearest bone, and the tool says how many.

## Motion capture (V1.3)
The path is: *File › Import › Motion Capture (.bvh)* (or FreeMoCap's output) → **Map Bone Names** (CMU/BVH names) →
set it as the character's **Animation source** → name its action after a state (walk, run …).

**Motion Clean-up** (the button beside the action in the Author panel) is applied at **Publish Character**. The
action itself is not changed. It does four things:
* smooths jitter;
* pins planted feet, with no sliding: two-bone IK, lowering the hips if a straight leg cannot reach;
* puts the feet on the ground;
* optionally trims the clip to a seamless loop.

The publish report gives the foot plants found and the sliding before and after.

Mocap rigs may have extra joints (LHipJoint, LowerBack, Neck1, fingers): they are ignored. A floating BVH rest pose
(hips at the origin) is handled. Details: `blender_addon/services/motion_cleanup.py`, `docs/v1.3/DEFECTS.md` F01.

## Package (`<world>/characters/player/`)

`character.json` (version 1: skeleton joints with local rest t/r/s in the runtime frame, parents first; clip
list) and `clips/<state>.json` (per frame, per joint: t3 r4 s3). The runtime loads
`<world>/characters/player`, else `<data>/characters/player`, at start-up; on any error it logs the reason
and keeps the built-in procedural character. Size limits: 4 MiB skeleton, 64 MiB per clip, 2400 frames.
A running engine checks `character.json` once a second and reloads the package when WorldBuilder republishes it (`tests/test_character_hot_reload.py`).

## Workflow in WorldBuilder

1. **Humanoid** — adds the standard armature at the cursor with original starter clips (idle/walk/run/seated)
   so publishing works immediately.
2. For a Mixamo or Rigify rig: **Map Names** renames bones (`mixamorig:Hips` → `pelvis`, `DEF-thigh.L` →
   `thigh_l`, …) and adds a `root` if missing. **Validate** lists what is still wrong.
3. Name your actions after the states (or set `bobbin_state`), **Publish Character**; a running engine reloads it within a second.

## Skinned mesh (ADR-018)

Meshes with an Armature modifier targeting the published armature are exported by **Publish Character** to
`body.skm` (SKM1: header, joint names, per-material submeshes with constant base colour/metallic/roughness,
72-byte vertices = position/normal/tangent/uv + 4 joint indices + 4 weights, indices; all in the runtime
character frame, bind pose = the mesh's base geometry). Every vertex needs at least one bone weight. The
runtime skins it on the CPU each frame and draws it with the normal PBR pipeline; without `body.skm` the bone
segments are drawn. Verified: Blender's own armature deformation equals our skinning within 6e-6 m; ozz
sampling within 0.34 mm. Evidence image: `docs/evidence/v1.2/skinned-character-devworld-vulkan-lavapipe.png`
(software Vulkan; Windows D3D not yet seen).

**Textures**: a Principled BSDF with image textures on Base Color, Roughness/Metallic (or a packed ORM
through Separate Color) and a tangent-space Normal Map is compiled by `bobbin_texc` into `textures/*.dds`
(content-addressed, unchanged images are not recompiled) and listed per material in `character.json`;
factors follow glTF (white base factor when textured; a channel without an image is baked into the ORM).
Evidence: `docs/evidence/v1.2/textured-skinned-character-vulkan-lavapipe.png`.

## Not yet (next steps, in order)

1. GPU skinning for crowds; character LODs.
2. IK-based contact preservation after retargeting (rest-pose differences are aligned since V1.2). (Foot IK exists since V1.2: two-bone leg IK onto ray-cast ground with a
   lowered pelvis, smoothed; since V1.2 the feet also tilt to the ground normal, at most 30 degrees.)
3. Character LODs, attachment points, collision capsule fitted from the skeleton.
4. Reference human: MakeHuman/MPFB2 assets (CC0 per MakeHuman's licence statement — to be verified before
   use; the asset host was not reachable from the cloud container) mapped to this skeleton.
