# SPDX-License-Identifier: GPL-3.0-or-later
"""Humanoid characters (V1.2, docs/v1.2/HUMANOID_STANDARD.md): standard rig template, validation, bone-name
mapping from Mixamo/Rigify, and publishing the player character (skeleton + animation clips) to
<world>/characters/player/, which the runtime loads at start-up."""
import json
import math
import os
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

from .. import properties
from ..services import humanoid as H
from ..services import motion_cleanup as MC
from ..services import scene as scenesvc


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
        arm = build_standard_armature(context, {n: Vector(h) for n, _, h in H.STANDARD}, context.scene.cursor.location)
        clips = _starter_actions(arm) if self.starter_clips else []
        self.report({"INFO"}, f"Standard humanoid added ({len(H.STANDARD)} bones, {len(clips)} starter clips)")
        return {"FINISHED"}


def build_standard_armature(context, heads, location, name="bobbin humanoid"):
    """The standard armature with bone heads at `heads` (armature space), placed at `location`."""
    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    arm.location = location
    context.collection.objects.link(arm)
    for o in context.selected_objects:
        o.select_set(False)
    arm.select_set(True)
    context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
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
    return arm


class BOBBIN_OT_fit_rig_to_mesh(bpy.types.Operator):
    """Rig the selected humanoid mesh (facing -Y, metres, T- or A-pose, legs apart): find its joints from its
    shape, build the standard armature there and bind the mesh with automatic weights. Check the joints and the
    weights (Weight Paint) before publishing; starter clips are added so Publish Character works at once"""
    bl_idname = "bobbin.fit_rig_to_mesh"
    bl_label = "Fit Rig to Mesh"
    bl_options = {"REGISTER", "UNDO"}
    starter_clips: bpy.props.BoolProperty(name="Starter clips", default=True)

    def execute(self, context):
        from ..services import rig_fit
        mesh_obj = context.active_object
        if mesh_obj is None or mesh_obj.type != "MESH":
            self.report({"ERROR"}, "Select the character mesh")
            return {"CANCELLED"}
        if mesh_obj.find_armature() is not None:
            self.report({"ERROR"}, f"{mesh_obj.name} is already rigged ({mesh_obj.find_armature().name})")
            return {"CANCELLED"}
        mw = mesh_obj.matrix_world
        world = [mw @ v.co for v in mesh_obj.data.vertices]
        if not world:
            self.report({"ERROR"}, "The mesh has no vertices")
            return {"CANCELLED"}
        xs, ys = [v.x for v in world], [v.y for v in world]
        origin = Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(v.z for v in world)))
        try:
            fit = rig_fit.fit_landmarks([tuple(v - origin) for v in world])
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        problems = H.validate_skeleton([{"name": n, "parent": p, "head": fit[n]} for n, p, _ in H.STANDARD])
        if problems:
            self.report({"ERROR"}, "fitted joints are not a valid standard rig: " + "; ".join(problems)
                        + " (is the mesh facing -Y with its left on +X?)")
            return {"CANCELLED"}
        if context.object and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for o in context.selected_objects:
            o.select_set(False)
        arm = build_standard_armature(context, {n: Vector(h) for n, h in fit.items()}, origin,
                                      name=f"{mesh_obj.name} rig")
        clips = _starter_actions(arm) if self.starter_clips else []
        for o in context.selected_objects:
            o.select_set(False)
        mesh_obj.select_set(True)
        arm.select_set(True)
        context.view_layer.objects.active = arm
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
        filled = fill_missing_weights(mesh_obj, arm)
        self.report({"WARNING"} if filled else {"INFO"},
                    f"Rigged {mesh_obj.name}: {len(fit)} joints fitted, automatic weights"
                    + (f"; {filled} vertices the heat weighting missed were given their nearest bone - check them in "
                       "Weight Paint" if filled else "") + f"; {len(clips)} starter clips")
        return {"FINISHED"}


def fill_missing_weights(mesh_obj, arm):
    """Give every vertex without a deform weight its nearest bone (Publish Character needs every vertex
    weighted; Blender's heat weighting leaves vertices out on non-manifold or overlapping meshes)."""
    names = [b.name for b in arm.data.bones if b.use_deform]
    groups = {g.index: g.name for g in mesh_obj.vertex_groups}
    mw, aw = mesh_obj.matrix_world, arm.matrix_world
    segs = [(n, aw @ arm.data.bones[n].head_local, aw @ arm.data.bones[n].tail_local) for n in names]
    filled = 0
    for v in mesh_obj.data.vertices:
        if any(groups.get(g.group) in names and g.weight > 1e-6 for g in v.groups):
            continue
        p = mw @ v.co
        best, best_d = None, None
        for n, a, b in segs:
            ab = b - a
            t = max(0.0, min(1.0, (p - a).dot(ab) / max(ab.dot(ab), 1e-12)))
            d = (a + ab * t - p).length
            if best_d is None or d < best_d:
                best, best_d = n, d
        vg = mesh_obj.vertex_groups.get(best) or mesh_obj.vertex_groups.new(name=best)
        vg.add([v.index], 1.0, "REPLACE")
        filled += 1
    return filled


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
    """Rename Mixamo ('mixamorig:Hips' ...), Rigify deform (DEF-...) or motion-capture BVH (CMU-style) bones of the
    active armature to the standard names, and add a root bone at the origin when the rig has none"""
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


def skinned_objects(arm):
    """Mesh objects deformed by `arm` through an Armature modifier."""
    return sorted((o for o in bpy.data.objects if o.type == "MESH"
                   and any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)), key=lambda o: o.name)


def _principled(mat):
    rgba, metallic, rough = [0.8, 0.8, 0.8, 1.0], 0.0, 0.6
    if mat is not None:
        rgba = list(mat.diffuse_color)
        if mat.use_nodes and mat.node_tree:
            b = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if b is not None:
                rgba = list(b.inputs["Base Color"].default_value)
                metallic = float(b.inputs["Metallic"].default_value)
                rough = float(b.inputs["Roughness"].default_value)
    return rgba, metallic, rough


def export_skinned(arm, order):
    """SKM1 bytes for every mesh skinned to `arm` (bind pose = the meshes' base geometry), one submesh per
    (object, material). Vertices are split per corner where UV or normal differ. Returns None without meshes."""
    objs = skinned_objects(arm)
    if not objs:
        return None, {}
    joint = {n: i for i, n in enumerate(order)}
    to_arm = arm.matrix_world.inverted()
    verts, indices, subs = [], [], []
    for obj in objs:
        mesh = obj.data
        M = to_arm @ obj.matrix_world
        N = M.to_3x3().inverted().transposed()
        mesh.calc_loop_triangles()
        uv_name = mesh.uv_layers.active.name if mesh.uv_layers.active is not None else None
        tangents = False
        if uv_name is not None:
            try:
                mesh.calc_tangents(uvmap=uv_name)
                tangents = True
            except RuntimeError:
                tangents = False  # n-gons: tangents fall back to a perpendicular of the normal
        # calc_tangents() reallocates the mesh's layers: a UV layer reference taken before it reads stale data
        # (found by tests/blender_character.py - textured characters came out with 0/1/2 UVs). Fetch it after.
        uv_layer = mesh.uv_layers.get(uv_name) if uv_name is not None else None
        groups = {g.index: g.name for g in obj.vertex_groups}
        weights = []
        for v in mesh.vertices:
            pairs = [(g.weight, joint[groups[g.group]]) for g in v.groups if groups.get(g.group) in joint and g.weight > 1e-4]
            if not pairs:
                raise ValueError(f"{obj.name}: vertex {v.index} has no bone weights (weight-paint it, or parent with "
                                 "Automatic Weights)")
            weights.append(pairs)
        by_slot = {}
        for tri in mesh.loop_triangles:
            by_slot.setdefault(tri.material_index, []).append(tri)
        for slot, tris in sorted(by_slot.items()):
            mat = mesh.materials[slot] if slot < len(mesh.materials) else None
            first = len(indices)
            cache = {}
            for tri in tris:
                for li in tri.loops:
                    loop = mesh.loops[li]
                    vi = loop.vertex_index
                    uv = tuple(uv_layer.data[li].uv) if uv_layer is not None else (0.0, 0.0)
                    n = (N @ Vector(loop.normal)).normalized()
                    key = (vi, round(uv[0], 5), round(uv[1], 5), round(n.x, 3), round(n.y, 3), round(n.z, 3))
                    if key not in cache:
                        p = M @ mesh.vertices[vi].co
                        if tangents:
                            t = (M.to_3x3() @ Vector(loop.tangent)).normalized()
                            sign = float(loop.bitangent_sign)
                        else:
                            t = n.orthogonal().normalized()
                            sign = 1.0
                        pairs = weights[vi]
                        cache[key] = len(verts)
                        # glTF/runtime UVs: v down (1 - v); flipping v flips the bitangent sign.
                        verts.append({"p": H.point_to_runtime(list(p)), "n": H.point_to_runtime(list(n)),
                                      "t": H.point_to_runtime(list(t)) + [-sign], "uv": [uv[0], 1.0 - uv[1]],
                                      "joints": [j for _, j in pairs], "weights": [w for w, _ in pairs]})
                    indices.append(cache[key])
            rgba, metallic, rough = _principled(mat)
            images = {}
            if mat is not None:
                const, images, img_problems = scenesvc.analyse_custom_material(mat)
                if img_problems:
                    raise ValueError("; ".join(img_problems))
                # glTF rule (V1.3): the factors stay on the material and multiply the ORM texture; a channel without
                # a map is 1 in the texture. V1.2 moved the factors into unlinked channels and set them to 1, which
                # dropped a factor applied to a linked map (Math Multiply from the glTF importer).
                rgba, metallic, rough = const["base_color"], const["metallic"], const["roughness"]
            subs.append({"first": first, "count": len(indices) - first, "rgba": rgba, "metallic": metallic, "roughness": rough,
                         "images": images})
        if tangents:
            mesh.free_tangents()
    return H.pack_skm1(order, verts, indices, subs), {"vertices": len(verts), "triangles": len(indices) // 3,
                                                      "materials": len(subs), "objects": [o.name for o in objs],
                                                      "images": [s_["images"] for s_ in subs]}


def compile_character_textures(images_per_submesh, folder, tools_dir, max_size=2048):
    """Compile each submesh's image textures with bobbin_texc into <folder>/textures/ (content-addressed names,
    so unchanged images are not recompiled). Returns [{"base"|"normal"|"orm": "textures/....dds"}] per submesh."""
    import hashlib
    import subprocess
    import sys as _sys
    exe = Path(tools_dir) / ("bobbin_texc.exe" if _sys.platform == "win32" else "bobbin_texc")
    if not exe.is_file():
        raise ValueError(f"bobbin_texc not found in {tools_dir}: build the native tools to publish textured characters")
    out_dir = Path(folder) / "textures"
    out_dir.mkdir(parents=True, exist_ok=True)
    result = []
    for images in images_per_submesh:
        entry = {}
        jobs = []
        if "base" in images:
            jobs.append(("base", ["--role", "base", "--base", images["base"]], [images["base"]]))
        if "normal" in images:
            strength = ["--normal-strength", f"{images['_normal_strength']:.4f}"] if "_normal_strength" in images else []
            jobs.append(("normal", ["--role", "normal", "--normal", images["normal"], *strength], [images["normal"]]))
        if "orm" in images:
            jobs.append(("orm", ["--role", "orm", "--orm", images["orm"]], [images["orm"]]))
        elif any(r in images for r in ("ao", "roughness", "metallic")):
            args = ["--role", "orm"]
            channels = images.get("_channels", {})
            for role in ("ao", "roughness", "metallic"):
                if role in images:
                    args += [f"--{role}", images[role]]
                    if channels.get(role, 0):
                        args += [f"--{role}-channel", str(channels[role])]
                else:
                    args += [f"--{role}-const", "1.0"]
            jobs.append(("orm", args, [images[r] for r in ("ao", "roughness", "metallic") if r in images]))
        for role, args, sources in jobs:
            h = hashlib.sha256(f"{role}:{max_size}:{' '.join(a for a in args if not Path(a).is_absolute())}".encode())
            for src in sources:
                h.update(Path(src).read_bytes())
            name = f"{h.hexdigest()[:24]}_{role}.dds"
            target = out_dir / name
            if not target.is_file():
                tmp = out_dir / f".{name}.tmp"
                run = subprocess.run([str(exe), *args, "--out", str(tmp), "--max-size", str(max_size)],
                                     capture_output=True, text=True, timeout=600)
                if run.returncode != 0:
                    raise ValueError(f"texture compile failed ({role}, {Path(sources[0]).name}): "
                                     f"{(run.stderr or run.stdout).strip()[-300:]}")
                os.replace(tmp, target)
            entry[role] = f"textures/{name}"
        result.append(entry)
    return result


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
    source = arm.bobbin.animation_source
    if source is not None and source != arm:
        # V1.3: the source rig expressed in the character's armature space. Blender's BVH importer (and other
        # mocap imports) keep the capture's Y-up space inside the armature and rotate the object instead; V1.2
        # compared the two armature spaces directly, so such a source retargeted with a near-zero pelvis height
        # (huge travel scale) and wrong rotations.
        to_tgt = [list(r) for r in (arm.matrix_world.inverted() @ source.matrix_world)]
        src_bones = [dict(b, head=tuple(to_tgt[i][0] * b["head"][0] + to_tgt[i][1] * b["head"][1] +
                                        to_tgt[i][2] * b["head"][2] + to_tgt[i][3] for i in range(3)))
                     for b in _bones(source)]
        sp = H.validate_animation_source(src_bones)
        if sp:
            raise ValueError(f"animation source {source.name}: " + "; ".join(sp))
        src_rest = {b.name: H.matmul(to_tgt, [list(row) for row in b.matrix_local]) for b in source.data.bones}
        src_order = [n for n in order if n in src_rest]
    states, clips, cleanup_reports = {}, {}, {}
    for action in bpy.data.actions:
        state = action.get("bobbin_state") or action.name.lower()
        if state not in H.STATES or state in states:
            continue
        if source is not None and source != arm:
            # Shared animation library: play the source rig's action on this character's proportions.
            sampled = [{n: H.matmul(to_tgt, m) for n, m in f.items()} for f in sample_action(context, source, action, src_order)]
            frames = H.retarget_frames(order, parents, src_rest, sampled, rest)
        else:
            frames = sample_action(context, arm, action, order)
        settings = cleanup_settings(action)
        if settings is not None:   # V1.3: motion-capture clean-up on the retargeted frames (action unchanged)
            frames, cleanup_reports[state] = MC.cleanup(frames, order, parents, fps, rest, settings)
        clips[state] = H.clip_record(state, fps, frames, order, parents, in_place=True, loop=state not in ("jump", "land"))
        states[state] = state
    doc = H.character_document(skeleton, clips, states)
    skm, skin_info = export_skinned(arm, order)
    folder = Path(folder)
    (folder / "clips").mkdir(parents=True, exist_ok=True)
    if skin_info and any(skin_info["images"]):
        from ..services import paths
        _, info = paths.engine_report(properties.engine_dir(), properties.prefs().tools_dir)
        if not info.get("tools"):
            raise ValueError("native tools (bobbin_texc) not found: needed for textured characters")
        doc["materials"] = compile_character_textures(skin_info["images"], folder, info["tools"])
    skin_info = {k: v for k, v in (skin_info or {}).items() if k != "images"}
    if skm is not None:
        tmp = folder / ".body.skm.tmp"
        tmp.write_bytes(skm)
        os.replace(tmp, folder / "body.skm")
    elif (folder / "body.skm").exists():
        (folder / "body.skm").unlink()  # no skinned mesh any more: the runtime draws bone segments
    for state, clip in clips.items():
        tmp = folder / "clips" / f".{state}.json.tmp"
        tmp.write_text(H.dumps(clip), encoding="utf-8")
        os.replace(tmp, folder / "clips" / f"{state}.json")
    tmp = folder / ".character.json.tmp"
    tmp.write_text(H.dumps(doc), encoding="utf-8")
    os.replace(tmp, folder / "character.json")
    return {"joints": len(order), "clips": sorted(clips), "speeds": {s: c["root_speed_mps"] for s, c in clips.items()},
            "skin": skin_info, "cleanup": cleanup_reports}


CLEANUP = "bobbin_cleanup"   # on an action: motion clean-up settings (JSON), applied by Publish Character


def cleanup_settings(action):
    raw = action.get(CLEANUP)
    if not raw:
        return None
    try:
        doc = json.loads(raw)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) and doc.get("enabled", True) else None


class BOBBIN_OT_motion_cleanup(bpy.types.Operator):
    """Motion capture clean-up for the active armature's action, applied when the character is published (the
    action itself is not changed): smooth jitter, pin planted feet (no sliding), put the feet on the ground, trim
    to a seamless loop. Untick Enabled to publish the raw motion again"""
    bl_idname = "bobbin.motion_cleanup"
    bl_label = "Motion Clean-up"
    bl_options = {"REGISTER", "UNDO"}
    enabled: bpy.props.BoolProperty(name="Enabled", default=True)
    smooth: bpy.props.IntProperty(name="Smooth (frames)", default=5, min=0, max=31,
                                  description="Gaussian window over joint rotations; 0 = off")
    foot_lock: bpy.props.BoolProperty(name="Lock planted feet", default=True)
    ground: bpy.props.BoolProperty(name="Feet on the ground", default=True)
    loop: bpy.props.BoolProperty(name="Trim to a loop", default=False)
    height_tol: bpy.props.FloatProperty(name="Plant height (m)", default=0.04, min=0.005, max=0.3)
    speed_tol: bpy.props.FloatProperty(name="Plant speed (m/s)", default=0.25, min=0.0, max=3.0,
                                       description="0 = height only (treadmill / in-place captures)")

    def invoke(self, context, event):
        action = self._action(context)
        if action is not None and action.get(CLEANUP):
            try:
                for k, v in json.loads(action[CLEANUP]).items():
                    if hasattr(self, k) and k != "speed_tol":
                        setattr(self, k, v)
                    elif k == "speed_tol":
                        self.speed_tol = 0.0 if v is None else v
            except (ValueError, TypeError):
                pass
        return context.window_manager.invoke_props_dialog(self)

    @staticmethod
    def _action(context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE" or not arm.animation_data:
            return None
        return arm.animation_data.action

    def execute(self, context):
        action = self._action(context)
        if action is None:
            self.report({"ERROR"}, "Select an armature with an active action (e.g. an imported BVH)")
            return {"CANCELLED"}
        action[CLEANUP] = json.dumps({"enabled": self.enabled, "smooth": self.smooth, "foot_lock": self.foot_lock,
                                      "ground": self.ground, "loop": self.loop, "height_tol": self.height_tol,
                                      "speed_tol": self.speed_tol if self.speed_tol > 0 else None})
        self.report({"INFO"}, f"{action.name}: clean-up {'on' if self.enabled else 'off'}; applied at Publish Character")
        return {"FINISHED"}


class BOBBIN_OT_publish_character(bpy.types.Operator):
    """Publish the active standard armature and its actions named idle / walk / run (required) and jump / fall /
    land / swim / seated (optional) as this world's player character (<world>/characters/player/). A running
    engine reloads it within a second"""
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
        skin = info["skin"]
        mesh = (f"; skinned mesh {skin['vertices']} vertices from {', '.join(skin['objects'])}" if skin
                else "; no skinned mesh (bone segments are drawn)")
        for state, rep in sorted(info.get("cleanup", {}).items()):
            before = max(rep.get("slide_before_m", {}).values() or [0.0])
            after = max(rep.get("slide_after_m", {}).values() or [0.0])
            self.report({"INFO"}, f"Clean-up {state}: {sum(rep.get('contacts', {}).values())} foot plant(s), sliding "
                                  f"{before * 100:.1f} -> {after * 100:.1f} cm, frames {rep['frames_in']} -> "
                                  f"{rep['frames_out']}" + (f", ground {rep['ground_shift_m']:+.3f} m"
                                                            if "ground_shift_m" in rep else ""))
        self.report({"INFO"}, f"Character published: {info['joints']} joints, clips {', '.join(info['clips'])}"
                              f"{' (' + speeds + ')' if speeds else ''}{mesh}; a running engine reloads it within a second")
        return {"FINISHED"}


classes = (BOBBIN_OT_create_humanoid_template, BOBBIN_OT_fit_rig_to_mesh, BOBBIN_OT_validate_humanoid,
           BOBBIN_OT_map_bone_names,
           BOBBIN_OT_publish_character, BOBBIN_OT_motion_cleanup)
