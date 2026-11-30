# SPDX-License-Identifier: GPL-3.0-or-later
"""Humanoid characters (V1.2, docs/v1.2/HUMANOID_STANDARD.md): standard rig template, validation, bone-name
mapping from Mixamo/Rigify, and publishing the player character (skeleton + animation clips) to
<world>/characters/player/, which the runtime loads at start-up."""
import math
import os
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

from .. import properties
from ..services import humanoid as H


def _armature(context):
    obj = context.active_object
    return obj if obj is not None and obj.type == "ARMATURE" else None


def _bones(arm):
    return [{"name": b.name, "parent": b.parent.name if b.parent else None, "head": tuple(b.head_local)}
            for b in arm.data.bones]


def _starter_actions(arm):
    """Original procedural starter clips (idle, walk, run, seated) keyed on the template's pose bones, so a new
    template publishes a working character straight away. Replace them with captured or library clips."""
    fps = bpy.context.scene.render.fps
    made = []
    pb = arm.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"

    def key(name, frames, poser):
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        arm.animation_data_create()
        arm.animation_data.action = act
        for k in range(frames + 1):
            for b in pb:
                b.rotation_euler = (0, 0, 0)
                b.location = (0, 0, 0)
            poser(k / frames)
            for b in pb:
                b.keyframe_insert("rotation_euler", frame=k + 1)
                b.keyframe_insert("location", frame=k + 1)
        made.append(act)

    def walk_like(amp_thigh, amp_knee, amp_arm, drift_mps, period_frames):
        def poser(u):
            ph = 2 * math.pi * u
            # Bone-local X is the hinge axis for these vertically built bones; +X bends a leg back.
            pb["thigh_l"].rotation_euler.x = -amp_thigh * math.sin(ph)
            pb["thigh_r"].rotation_euler.x = amp_thigh * math.sin(ph)
            pb["calf_l"].rotation_euler.x = amp_knee * max(0.0, math.cos(ph))
            pb["calf_r"].rotation_euler.x = amp_knee * max(0.0, -math.cos(ph))
            pb["upperarm_l"].rotation_euler.x = amp_arm * math.sin(ph)
            pb["upperarm_r"].rotation_euler.x = -amp_arm * math.sin(ph)
            # pose-bone location is in bone space: the pelvis bone points up, so local Y = up, local Z = forward (-Y)
            pb["pelvis"].location = (0.0, 0.02 * math.cos(2 * ph), drift_mps * u * period_frames / fps)
        return poser

    key("idle", 72, lambda u: setattr(pb["spine_02"].rotation_euler, "x", 0.03 * math.sin(2 * math.pi * u)))
    key("walk", 30, walk_like(0.45, 0.5, 0.3, 1.4, 30))
    key("run", 20, walk_like(0.8, 1.1, 0.5, 4.2, 20))

    def seated(u):
        for side in "lr":
            pb[f"thigh_{side}"].rotation_euler.x = -1.57
            pb[f"calf_{side}"].rotation_euler.x = 1.0
            pb[f"upperarm_{side}"].rotation_euler.x = -0.9
        pb["pelvis"].location = (0.0, -0.42, 0.0)
    key("seated", 1, seated)
    arm.animation_data.action = made[0]
    return made


class BOBBIN_OT_create_humanoid_template(bpy.types.Operator):
    """Add the standard Bobbin humanoid armature (1.80 m, faces -Y, metres) at the 3D cursor with starter idle /
    walk / run / seated clips. Fit your character mesh to it, or retarget clips onto it"""
    bl_idname = "bobbin.create_humanoid_template"
    bl_label = "Humanoid Template"
    bl_options = {"REGISTER", "UNDO"}
    starter_clips: bpy.props.BoolProperty(name="Starter clips", default=True)

    def execute(self, context):
        data = bpy.data.armatures.new("bobbin humanoid")
        arm = bpy.data.objects.new("bobbin humanoid", data)
        arm.location = context.scene.cursor.location
        context.collection.objects.link(arm)
        for o in context.selected_objects:
            o.select_set(False)
        arm.select_set(True)
        context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="EDIT")
        heads = {n: Vector(h) for n, _, h in H.STANDARD}
        children = {}
        for n, p, _ in H.STANDARD:
            if p:
                children.setdefault(p, []).append(n)
        edit = {}
        for n, p, h in H.STANDARD:
            eb = data.edit_bones.new(n)
            eb.head = heads[n]
            kids = children.get(n, [])
            # Vertical bones (legs, spine) keep their tail straight up/down so bone-local X is the hinge axis.
            if n in ("root",):
                eb.tail = heads[n] + Vector((0, 0.15, 0))
            elif len(kids) == 1 and (heads[kids[0]] - heads[n]).length > 0.02:
                eb.tail = heads[kids[0]]
            elif n == "head":
                eb.tail = heads[n] + Vector((0, 0, 0.2))
            elif n.startswith("ball"):
                eb.tail = heads[n] + Vector((0, -0.06, 0))
            elif n.startswith("hand"):
                eb.tail = heads[n] + (heads[n] - heads[p]).normalized() * 0.15
            else:
                eb.tail = heads[n] + Vector((0, 0, 0.1))
            eb.roll = 0.0
            if p:
                eb.parent = edit[p]
                eb.use_connect = False
            edit[n] = eb
        bpy.ops.object.mode_set(mode="OBJECT")
        clips = _starter_actions(arm) if self.starter_clips else []
        self.report({"INFO"}, f"Standard humanoid added ({len(H.STANDARD)} bones, {len(clips)} starter clips)")
        return {"FINISHED"}


class BOBBIN_OT_validate_humanoid(bpy.types.Operator):
    """Check the active armature against the Bobbin humanoid standard (names, hierarchy, metres, facing -Y)"""
    bl_idname = "bobbin.validate_humanoid"
    bl_label = "Validate Humanoid"

    def execute(self, context):
        arm = _armature(context)
        if arm is None:
            self.report({"ERROR"}, "Select an armature")
            return {"CANCELLED"}
        problems = H.validate_skeleton(_bones(arm))
        if abs(arm.scale[0] - 1) > 1e-4 or abs(arm.scale[1] - 1) > 1e-4 or abs(arm.scale[2] - 1) > 1e-4:
            problems.append("the armature object is scaled; apply scale (Ctrl+A) so the rig is in metres")
        BOBBIN_OT_validate_humanoid.last = problems
        for p in problems:
            self.report({"ERROR"}, p)
        if problems:
            return {"CANCELLED"}
        self.report({"INFO"}, f"{arm.name}: valid bobbin_humanoid_v1 rig")
        return {"FINISHED"}


BOBBIN_OT_validate_humanoid.last = []


class BOBBIN_OT_map_bone_names(bpy.types.Operator):
    """Rename Mixamo ('mixamorig:Hips' ...) or Rigify deform (DEF-...) bones of the active armature to the
    standard names, and add a root bone at the origin when the rig has none"""
    bl_idname = "bobbin.map_bone_names"
    bl_label = "Map Bone Names"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = _armature(context)
        if arm is None:
            self.report({"ERROR"}, "Select an armature")
            return {"CANCELLED"}
        renamed = 0
        for b in arm.data.bones:
            target = H.map_name(b.name)
            if target and target != b.name and target not in arm.data.bones:
                b.name = target  # Blender renames the vertex groups and action channels with it
                renamed += 1
        added = False
        if "root" not in arm.data.bones and "pelvis" in arm.data.bones:
            bpy.ops.object.mode_set(mode="EDIT")
            eb = arm.data.edit_bones.new("root")
            eb.head, eb.tail = (0, 0, 0), (0, 0.15, 0)
            arm.data.edit_bones["pelvis"].parent = eb
            bpy.ops.object.mode_set(mode="OBJECT")
            added = True
        self.report({"INFO"}, f"Renamed {renamed} bone(s){', added root' if added else ''}; run Validate Humanoid")
        return {"FINISHED"}


def sample_action(context, arm, action, order):
    """Per-frame armature-space pose matrices for `order` bones over the action's frame range."""
    scene = context.scene
    arm.animation_data_create()
    previous, frame0 = arm.animation_data.action, scene.frame_current
    arm.animation_data.action = action
    start, end = (int(round(v)) for v in action.frame_range)
    frames = []
    try:
        for f in range(start, end + 1):
            scene.frame_set(f)
            frames.append({n: [list(row) for row in arm.pose.bones[n].matrix] for n in order})
    finally:
        arm.animation_data.action = previous
        scene.frame_set(frame0)
    return frames


def publish_character(context, arm, folder):
    """Validate, sample every action named after a gameplay state, pack and write the character package."""
    problems = H.validate_skeleton(_bones(arm))
    if problems:
        raise ValueError("; ".join(problems))
    bones = _bones(arm)
    rest = {b.name: [list(row) for row in b.matrix_local] for b in arm.data.bones}
    skeleton = H.skeleton_record(bones, rest)
    order = [j["name"] for j in skeleton["joints"]]
    parents = {b["name"]: b["parent"] for b in bones}
    fps = context.scene.render.fps / context.scene.render.fps_base
    states, clips = {}, {}
    for action in bpy.data.actions:
        state = action.get("bobbin_state") or action.name.lower()
        if state not in H.STATES or state in states:
            continue
        frames = sample_action(context, arm, action, order)
        clips[state] = H.clip_record(state, fps, frames, order, parents, in_place=True, loop=state not in ("jump", "land"))
        states[state] = state
    doc = H.character_document(skeleton, clips, states)
    folder = Path(folder)
    (folder / "clips").mkdir(parents=True, exist_ok=True)
    for state, clip in clips.items():
        tmp = folder / "clips" / f".{state}.json.tmp"
        tmp.write_text(H.dumps(clip), encoding="utf-8")
        os.replace(tmp, folder / "clips" / f"{state}.json")
    tmp = folder / ".character.json.tmp"
    tmp.write_text(H.dumps(doc), encoding="utf-8")
    os.replace(tmp, folder / "character.json")
    return {"joints": len(order), "clips": sorted(clips), "speeds": {s: c["root_speed_mps"] for s, c in clips.items()}}


class BOBBIN_OT_publish_character(bpy.types.Operator):
    """Publish the active standard armature and its actions named idle / walk / run (required) and jump / fall /
    land / swim / seated (optional) as this world's player character (<world>/characters/player/). The engine
    loads it when it starts"""
    bl_idname = "bobbin.publish_character"
    bl_label = "Publish Character"

    def execute(self, context):
        arm = _armature(context)
        world = properties.world_dir(context)
        if arm is None or not world or not (Path(world) / "world.json").is_file():
            self.report({"ERROR"}, "Select the character armature and set the world project")
            return {"CANCELLED"}
        try:
            info = publish_character(context, arm, Path(world) / "characters" / "player")
        except (ValueError, KeyError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        speeds = ", ".join(f"{s} {v:.2f} m/s" for s, v in info["speeds"].items() if v > 0.05)
        self.report({"INFO"}, f"Character published: {info['joints']} joints, clips {', '.join(info['clips'])}"
                              f"{' (' + speeds + ')' if speeds else ''}; restart the engine to load it")
        return {"FINISHED"}


classes = (BOBBIN_OT_create_humanoid_template, BOBBIN_OT_validate_humanoid, BOBBIN_OT_map_bone_names,
           BOBBIN_OT_publish_character)
