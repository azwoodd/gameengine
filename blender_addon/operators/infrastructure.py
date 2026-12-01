# SPDX-License-Identifier: GPL-3.0-or-later
"""Modular infrastructure in Blender (V1.4 brief §14-§15): templates generated from the component profiles,
registration of user-modelled assets (validated against the profile, no JSON editing), an infrastructure library
browser, placement with connector and curve snapping, replacement of placeholders, and repeated-placement preview.
The contract and its checks are services/infra_contract.py (pure)."""
import json
import math
import re
from pathlib import Path
import time
import uuid

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty, StringProperty
from mathutils import Matrix, Vector

from .. import properties
from ..services import infra_contract as IC

ASSET_PROP = "bobbin_infra_asset"          # JSON metadata on the registered root
ASSET_ID = "bobbin_infra_asset_id"
TEMPLATE_PROP = "bobbin_infra_template"    # profile id on a template collection / root
SLOT_COLOURS = [(0.42, 0.45, 0.5, 1), (0.71, 0.33, 0.04, 1), (0.15, 0.39, 0.92, 1), (0.02, 0.59, 0.41, 1),
                (0.49, 0.23, 0.93, 1), (0.86, 0.15, 0.15, 1)]
_cache = {"profiles": None, "engine": None}


def profiles():
    engine = properties.engine_dir()
    if _cache["engine"] != engine or _cache["profiles"] is None:
        try:
            _cache["profiles"] = IC.load_profiles(engine)
            _, _cache["register"] = IC.load_register(engine)
        except (OSError, ValueError):
            _cache["profiles"], _cache["register"] = {}, {}
        _cache["engine"] = engine
    return _cache["profiles"]


def register_map():
    profiles()
    return _cache.get("register", {})


def _profile_items(self, context):
    ps = profiles()
    _profile_items.cache = [(pid, f"{p['title']}", f"{p['family']} / {p['kind']}: {p['use'][:200]}")
                            for pid, p in sorted(ps.items(), key=lambda kv: (kv[1]["family"], kv[0]))] \
        or [("", "(no profiles: set the engine location)", "")]
    return _profile_items.cache


def library_dir():
    pref = getattr(properties.prefs(), "infra_library", "") if properties.prefs() else ""
    if pref:
        return Path(bpy.path.abspath(pref))
    if bpy.data.filepath:
        return Path(bpy.data.filepath).parent
    return Path(bpy.utils.user_resource("CONFIG", path="bobbin_worldbuilder", create=True)) / "infrastructure"


# ---- templates -----------------------------------------------------------------------------------------------
def _material(name, k):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = SLOT_COLOURS[k % len(SLOT_COLOURS)]
    return mat


def _sweep_mesh(name, cs, length, slots):
    """Extrude the cross-section (X-Z) along +Y by `length`; closed sections get end caps."""
    pts = cs["points"]
    n = len(pts)
    verts = [(x, 0.0, z) for x, z in pts] + [(x, length, z) for x, z in pts]
    faces, mats = [], []
    segs = n if cs["closed"] else n - 1
    for k in range(segs):
        a, b = k, (k + 1) % n
        faces.append((a, b, b + n, a + n))
        mats.append(slots.index(cs["slots"][k]))
    if cs["closed"]:
        faces.append(tuple(reversed(range(n))))
        mats.append(mats[0])
        faces.append(tuple(range(n, 2 * n)))
        mats.append(mats[0])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for f, m in zip(mesh.polygons, mats):
        f.material_index = m
    # consistent outward winding whatever the order of the section points
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ngons = [f for f in bm.faces if len(f.verts) > 4]   # end caps: triangulated so tangents can be computed
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _box_mesh(name, size, origin_bottom=True):
    sx, sy, sz = size
    z0 = 0.0 if origin_bottom else -sz
    v = [(x, y, z) for z in (z0, z0 + sz) for y in (0.0, sy) for x in (-sx / 2, sx / 2)]
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(v, [], f)
    mesh.update()
    return mesh


def _world_uvs(mesh, prof):
    """A world-metre UV map (u across/around, v along +Y) so templates start with valid UVs at the slot scale."""
    rep = next((s.get("metres_per_repeat") for s in prof["material_slots"] if s.get("metres_per_repeat")), 1.0)
    uv = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        n = poly.normal
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if abs(n.z) > 0.7:
                u, v = co.x, co.y
            elif abs(n.x) > abs(n.y):
                u, v = co.y, co.z
            else:
                u, v = co.x, co.z
            uv.data[li].uv = (u / rep, v / rep)


def _dim(prof, *names, default=1.0):
    for n in names:
        d = prof["dimensions"].get(n)
        if d and isinstance(d.get("value"), (int, float)):
            return float(d["value"])
        if d and d.get("ref") and isinstance(register_map().get(d["ref"], {}).get("value"), list):
            vals = register_map()[d["ref"]]["value"]
            return float(vals[0])
    return default


def reference_size(prof):
    """(x, y, z) extent for a reference block of a component without a cross-section."""
    reg = register_map()
    for n in ("size",):
        d = prof["dimensions"].get(n)
        if d and d.get("ref") and isinstance(reg.get(d["ref"], {}).get("value"), list):
            v = reg[d["ref"]]["value"]
            if len(v) == 3:
                return (v[1], v[0], v[2]) if prof["family"] == "scale" else (v[0], v[1], v[2])
            if len(v) == 2:
                return (v[0], v[1], _dim(prof, "thickness", default=0.05))
    if prof["family"] in ("sleeper",):
        return (_dim(prof, "length"), _dim(prof, "width"), _dim(prof, "depth"))
    if prof["family"] == "scale" and "height" in prof["dimensions"]:
        h = _dim(prof, "height")
        return (0.45, 0.25, h)
    span = _dim(prof, "span", default=4.0)
    width = _dim(prof, "deck_width", "width", default=3.0)
    depth = _dim(prof, "girder_depth", "deck_depth", "height", default=1.0)
    return (width, span, depth)


def build_template(context, prof, length=None):
    """Collection 'TEMPLATE <id>' with reference geometry, PROFILE curve, CONN_ empties, guides and a scale figure.
    Returns the root object."""
    pid = prof["id"]
    coll = bpy.data.collections.new(f"TEMPLATE {pid}")
    coll[TEMPLATE_PROP] = pid
    context.scene.collection.children.link(coll)
    slots = [s["name"] for s in prof["material_slots"]]
    mats = [_material(s, k) for k, s in enumerate(slots)]
    cs = prof.get("cross_section")
    if cs:
        L = length or (_dim(prof, "length", default=4.0) if prof["kind"] == "rigid_module" else 4.0)
        mesh = _sweep_mesh(f"{pid}_reference", cs, L, slots)
    else:
        size = reference_size(prof)
        mesh = _box_mesh(f"{pid}_reference", size, origin_bottom=prof["family"] not in ("sleeper", "pavement"))
        L = size[1]
    for m in mats:
        mesh.materials.append(m)
    _world_uvs(mesh, prof)
    root = bpy.data.objects.new(f"{prof['family']}_{pid.split('.')[-1]}_v1", mesh)
    root[TEMPLATE_PROP] = pid
    coll.objects.link(root)
    if cs:   # the cross-section as an editable curve in the X-Z plane
        curve = bpy.data.curves.new("PROFILE", "CURVE")
        curve.dimensions = "3D"
        sp = curve.splines.new("POLY")
        sp.points.add(len(cs["points"]) - 1)
        for p, (x, z) in zip(sp.points, cs["points"]):
            p.co = (x, 0.0, z, 1.0)
        sp.use_cyclic_u = cs["closed"]
        pobj = bpy.data.objects.new("PROFILE", curve)
        pobj.parent = root
        coll.objects.link(pobj)
    for c in prof["connectors"]:
        e = bpy.data.objects.new(IC.CONNECTOR_PREFIX + c["name"], None)
        e.empty_display_type = "SINGLE_ARROW"
        e.empty_display_size = 0.4
        pos = list(c["position"])
        if pos[1] == 1 and prof["kind"] in ("sweep", "deformable_section"):
            pos[1] = L
        fwd, up = Vector(c["forward"]).normalized(), Vector(c["up"]).normalized()
        x = fwd.cross(up).normalized()
        e.matrix_world = Matrix((x, fwd, up)).transposed().to_4x4()   # columns: +X, +Y = forward, +Z = up
        e.matrix_world.translation = pos
        # single-arrow empties draw along +Z: show the forward direction with a child arrow-less marker instead
        e.empty_display_type = "ARROWS"
        e.parent = root
        e.matrix_parent_inverse = root.matrix_world.inverted()
        coll.objects.link(e)
    # dimension guide (wire box) and label
    bb = [Vector(v) for v in root.bound_box]
    lo = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
    hi = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
    gmesh = _box_mesh("GUIDE_bounds", tuple(hi - lo), origin_bottom=True)
    guide = bpy.data.objects.new("GUIDE_bounds", gmesh)
    guide.location = ((lo.x + hi.x) / 2, lo.y, lo.z)
    guide.display_type = "WIRE"
    guide.hide_render = True
    guide.bobbin.role = "REFERENCE"
    guide.hide_select = True
    coll.objects.link(guide)
    text = bpy.data.curves.new("GUIDE_label", "FONT")
    dims = ", ".join(f"{n} {d['value']:g}" for n, d in prof["dimensions"].items() if isinstance(d.get("value"), (int, float)))
    text.body = f"{prof['title']}\n{dims}\n+Y forward  +X across  +Z up (metres)"
    text.size = max(0.08, min(0.4, (hi - lo).length * 0.05))
    label = bpy.data.objects.new("GUIDE_label", text)
    label.location = (hi.x + 0.3, lo.y, hi.z + 0.2)
    label.rotation_euler = (math.radians(90), 0, 0)
    label.bobbin.role = "REFERENCE"
    label.hide_select = True
    coll.objects.link(label)
    # scale figure (1.75 m)
    fig = bpy.data.objects.new("GUIDE_person_1.75m", _box_mesh("GUIDE_person", (0.45, 0.25, 1.75)))
    fig.location = (lo.x - 1.0, lo.y, 0.0)
    fig.display_type = "WIRE"
    fig.bobbin.role = "REFERENCE"
    fig.hide_select = True
    coll.objects.link(fig)
    return root


class BOBBIN_OT_infra_template(bpy.types.Operator):
    """Create an editable template for a component profile: reference geometry at the exact dimensions, the
    cross-section curve (sweeps), CONN_ connector empties, material slots, a dimension guide and a 1.75 m person.
    Replace the reference geometry with yours, keep the empties, then Register Asset"""
    bl_idname = "bobbin.infra_template"
    bl_label = "Create Template"
    bl_options = {"REGISTER", "UNDO"}
    profile: EnumProperty(name="Component", items=_profile_items)
    save_to: StringProperty(name="Save .blend to", subtype="DIR_PATH", default="",
                            description="Optional: also write the template as <folder>/<profile>.blend")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=460)

    def execute(self, context):
        prof = profiles().get(self.profile)
        if prof is None:
            self.report({"ERROR"}, "Unknown component profile (check the engine location)")
            return {"CANCELLED"}
        root = build_template(context, prof)
        if self.save_to:
            folder = Path(bpy.path.abspath(self.save_to))
            folder.mkdir(parents=True, exist_ok=True)
            coll = root.users_collection[0]
            bpy.data.libraries.write(str(folder / f"{prof['id']}.blend"), {coll, *coll.all_objects}, fake_user=True)
        for o in context.selected_objects:
            o.select_set(False)
        root.select_set(True)
        context.view_layer.objects.active = root
        self.report({"INFO"}, f"Template {prof['id']}: model over the reference '{root.name}', keep the CONN_ empties")
        return {"FINISHED"}


# ---- registration ------------------------------------------------------------------------------------------
def _parts(root):
    kids = list(root.children_recursive)
    meshes = [root] if root.type == "MESH" else []
    meshes += [k for k in kids if k.type == "MESH" and not k.name.startswith((IC.COLLISION_PREFIX, IC.LOD_PREFIX, "GUIDE_"))
               and k.bobbin.role != "REFERENCE"]
    conns = [k for k in kids if k.type == "EMPTY" and k.name.startswith(IC.CONNECTOR_PREFIX)]
    cols = [k for k in kids if k.name.startswith(IC.COLLISION_PREFIX)]
    lods = sorted(k.name for k in kids if k.name.startswith(IC.LOD_PREFIX))
    prof_curve = next((k for k in kids if k.type == "CURVE" and k.name.startswith(IC.PROFILE_CURVE)), None)
    return meshes, conns, cols, lods, prof_curve


def measure(root, profile_id):
    """Asset metadata (infrastructure_asset.v1) measured from the root object and its children, in the root's
    frame, plus the number of UV maps."""
    inv = root.matrix_world.inverted()
    meshes, conns, cols, lods, pcurve = _parts(root)
    pts = []
    slots, uv = [], 99
    for m in meshes:
        mw = inv @ m.matrix_world
        pts += [tuple(mw @ v.co) for v in m.data.vertices]
        slots += [s.material.name for s in m.material_slots if s.material]
        uv = min(uv, len(m.data.uv_layers))
    size, lo, hi = IC.measured_size(pts)
    connectors = []
    for e in conns:
        mw = inv @ e.matrix_world
        fwd = (mw.to_3x3() @ Vector((0, 1, 0))).normalized()
        up = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()
        connectors.append({"name": re.sub(r"\.\d{3,}$", "", e.name[len(IC.CONNECTOR_PREFIX):]), "position": [round(v, 5) for v in mw.translation],
                           "forward": [round(v, 5) for v in fwd], "up": [round(v, 5) for v in up],
                           "type": e.get("bobbin_connector_type", "unspecified")})
    prof = profiles().get(profile_id, {})
    pc = {c["name"]: c for c in prof.get("connectors", [])}
    for c in connectors:            # the profile names the type of known connectors
        if c["name"] in pc:
            c["type"] = pc[c["name"]]["type"]
    asset = {"version": 1, "asset_id": root.get(ASSET_ID) or str(uuid.uuid4()), "name": root.name,
             "profile": profile_id, "profile_version": prof.get("version", 1),
             "asset_version": 1, "family": prof.get("family", "architecture"), "kind": prof.get("kind", "rigid_module"),
             "tags": [], "favourite": False, "dimensions": {"size": size, "min": lo, "max": hi},
             "connectors": connectors, "material_slots": sorted(set(slots)),
             "collision": {"mode": "proxy", "proxy": cols[0].name} if cols else
             {"mode": prof.get("collision", {}).get("mode", "mesh"), "proxy": None},
             "lods": lods, "spacing_m": prof.get("placement", {}).get("spacing_m"),
             "source": {"blend": bpy.data.filepath or "(unsaved)", "datablock": root.name, "type": "object"},
             "registered": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if pcurve is not None and pcurve.data.splines:
        asset["cross_section"] = [[round(p.co.x, 5), round(p.co.z, 5)] for p in pcurve.data.splines[0].points]
    return asset, (uv if uv != 99 else 0), bool(pts)


class BOBBIN_OT_infra_register(bpy.types.Operator):
    """Register the active object (with its CONN_, COL_, LOD and PROFILE children) as an infrastructure asset:
    WorldBuilder measures it, validates it against the component profile and adds it to the infrastructure
    library and the Blender asset browser - no JSON editing"""
    bl_idname = "bobbin.infra_register"
    bl_label = "Register Asset"
    bl_options = {"REGISTER", "UNDO"}
    profile: EnumProperty(name="Component", items=_profile_items)
    tags: StringProperty(name="Tags", default="", description="Comma-separated, e.g. castlefield, weathered")

    def invoke(self, context, event):
        root = context.active_object
        if root is not None and (root.get(TEMPLATE_PROP) or (root.get(ASSET_PROP) and "profile" in json.loads(root[ASSET_PROP]))):
            pid = root.get(TEMPLATE_PROP) or json.loads(root[ASSET_PROP])["profile"]
            if pid in profiles():
                self.profile = pid
        return context.window_manager.invoke_props_dialog(self, width=420)

    def execute(self, context):
        root = context.active_object
        if root is None:
            self.report({"ERROR"}, "Select the asset's root object")
            return {"CANCELLED"}
        prof = profiles().get(self.profile)
        if prof is None:
            self.report({"ERROR"}, "Choose the component profile")
            return {"CANCELLED"}
        if any(abs(s - 1.0) > 1e-4 for s in root.matrix_world.to_scale()):
            self.report({"ERROR"}, f"{root.name} is scaled {tuple(round(s, 4) for s in root.matrix_world.to_scale())}: "
                                   "model at full size and apply scale (Ctrl+A) - fixed dimensions must never be scaled")
            return {"CANCELLED"}
        asset, uv, has_geo = measure(root, prof["id"])
        prior = json.loads(root[ASSET_PROP]) if root.get(ASSET_PROP) else None
        if prior:
            asset["asset_version"] = prior.get("asset_version", 1) + (0 if prior.get("dimensions") == asset["dimensions"] else 1)
            asset["favourite"] = prior.get("favourite", False)
            asset["tags"] = prior.get("tags", [])
        if self.tags.strip():
            asset["tags"] = sorted({t.strip() for t in self.tags.split(",") if t.strip()})
        problems, warnings = IC.asset_findings(asset, prof, uv_layers=uv, has_geometry=has_geo)
        if problems:
            for p in problems[:12]:
                self.report({"ERROR"}, p)
            BOBBIN_OT_infra_register.last = (problems, warnings)
            return {"CANCELLED"}
        asset["validation"] = {"problems": [], "warnings": warnings}
        root[ASSET_ID] = asset["asset_id"]
        root[ASSET_PROP] = json.dumps(asset, sort_keys=True)
        lib = library_dir()
        doc = IC.load_library(lib)
        try:
            how = IC.upsert(doc, asset)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        IC.save_library(lib, doc)
        try:                                   # Blender asset browser entry (thumbnail generated by Blender)
            root.asset_mark()
            for t in [prof["family"], prof["id"], *asset["tags"]]:
                if t not in root.asset_data.tags:
                    root.asset_data.tags.new(t)
            root.asset_data.description = prof["title"]
        except (AttributeError, RuntimeError):
            pass
        BOBBIN_OT_infra_register.last = ([], warnings)
        for w in warnings[:6]:
            self.report({"WARNING"}, w)
        self.report({"INFO"}, f"{asset['name']} {how} (v{asset['asset_version']}, {prof['id']}) in {IC.library_index_path(lib)}")
        return {"FINISHED"}


BOBBIN_OT_infra_register.last = ([], [])


# ---- browser and placement ---------------------------------------------------------------------------------
class BobbinInfraBrowser(bpy.types.PropertyGroup):
    search: StringProperty(name="Search", default="", options={"TEXTEDIT_UPDATE"})
    family: EnumProperty(name="Family", default="ALL", items=[("ALL", "All", "")] + [
        (f, f.replace("_", " ").title(), "") for f in ("road", "kerb", "pavement", "marking", "railway", "sleeper",
                                                       "ballast", "turnout", "viaduct", "steel_bridge",
                                                       "concrete_bridge", "canal", "towpath", "retaining_wall",
                                                       "street_furniture", "architecture")])
    favourites: BoolProperty(name="Favourites only", default=False)
    choice: StringProperty(name="Asset", default="")
    spacing: FloatProperty(name="Spacing (m)", default=0.0, min=0.0, max=1000.0,
                           description="0 = the profile's spacing")


def library_assets():
    return IC.load_library(library_dir())["assets"]


def browser_assets(context):
    b = context.window_manager.bobbin_infra
    return IC.filter_assets(library_assets(), b.search, None if b.family == "ALL" else b.family, b.favourites)


def _find_source(asset):
    """The asset's root object: in this file, else appended from its .blend (once)."""
    obj = next((o for o in bpy.data.objects if o.get(ASSET_ID) == asset["asset_id"] and o.library is None), None)
    if obj is not None:
        return obj
    blend = asset["source"]["blend"]
    if not blend or not Path(blend).is_file():
        raise RuntimeError(f"{asset['name']}: source {blend!r} not found")
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        dst.objects = [asset["source"]["datablock"]]
    obj = dst.objects[0]
    if obj is None:
        raise RuntimeError(f"{asset['name']}: {asset['source']['datablock']} not in {blend}")
    return obj


def place_copy(context, src, matrix):
    """A linked copy of the asset (shared mesh data = one asset, many placements), with its connector empties."""
    obj = src.copy()
    obj.matrix_world = matrix
    for k in (ASSET_PROP,):
        if k in obj:
            del obj[k]
    obj["bobbin_infra_instance_of"] = src.get(ASSET_ID, "")
    context.scene.collection.objects.link(obj)
    for child in src.children:
        if child.name.startswith(IC.CONNECTOR_PREFIX):
            e = child.copy()
            e.parent = obj
            context.scene.collection.objects.link(e)
    return obj


def connector_matrix(obj, name):
    e = next((c for c in obj.children if re.sub(r"\.\d{3,}$", "", c.name) == IC.CONNECTOR_PREFIX + name), None)
    return e.matrix_world.copy() if e is not None else None


def align_to_connector(moving, conn_moving, target_matrix):
    """World matrix for `moving` so that its connector (world matrix conn_moving) sits on target_matrix facing it:
    positions equal, forward opposite, up equal."""
    flip = Matrix.Rotation(math.pi, 4, "Z")            # turn round: forward -> -forward, up kept
    want = target_matrix @ flip
    local = conn_moving.inverted() @ moving.matrix_world   # moving's frame relative to its connector
    return want @ local


class BOBBIN_OT_infra_place(bpy.types.Operator):
    """Place the chosen infrastructure asset at the 3D cursor (or snapped to the active object's connector)"""
    bl_idname = "bobbin.infra_place"
    bl_label = "Place"
    bl_options = {"REGISTER", "UNDO"}
    snap_connector: StringProperty(name="Snap my connector", default="start")
    to_connector: StringProperty(name="to the active object's connector", default="end")

    def execute(self, context):
        b = context.window_manager.bobbin_infra
        asset = next((a for a in library_assets() if a["asset_id"] == b.choice), None)
        if asset is None:
            self.report({"ERROR"}, "Choose an asset in the browser")
            return {"CANCELLED"}
        try:
            src = _find_source(asset)
        except RuntimeError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        target = context.active_object
        obj = place_copy(context, src, Matrix.Translation(context.scene.cursor.location))
        context.view_layer.update()                  # children's world matrices follow the new parent
        snapped = ""
        if target is not None and target is not obj:
            tm = connector_matrix(target, self.to_connector)
            cm = connector_matrix(obj, self.snap_connector)
            if tm is not None and cm is not None:
                obj.matrix_world = align_to_connector(obj, cm, tm)
                context.view_layer.update()
                snapped = f", {self.snap_connector} -> {target.name}.{self.to_connector}"
        for o in context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        self.report({"INFO"}, f"Placed {asset['name']}{snapped}")
        return {"FINISHED"}


class BOBBIN_OT_infra_replace(bpy.types.Operator):
    """Replace the selected objects (placeholders, blockouts or older versions) with the chosen asset, keeping
    their transforms and placement IDs"""
    bl_idname = "bobbin.infra_replace"
    bl_label = "Replace Selected"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        b = context.window_manager.bobbin_infra
        asset = next((a for a in library_assets() if a["asset_id"] == b.choice), None)
        targets = [o for o in context.selected_objects if o.type == "MESH" and o.get(ASSET_ID) != (asset or {}).get("asset_id")]
        if asset is None or not targets:
            self.report({"ERROR"}, "Choose an asset and select the objects to replace")
            return {"CANCELLED"}
        src = _find_source(asset)
        for o in targets:
            o.data = src.data
            o["bobbin_infra_instance_of"] = asset["asset_id"]
        self.report({"INFO"}, f"{len(targets)} object(s) now use {asset['name']} (transforms and IDs kept)")
        return {"FINISHED"}


def curve_samples(curve_obj, step):
    """[(point, tangent)] every `step` metres along the first spline of a curve (evaluated mesh)."""
    deps = bpy.context.evaluated_depsgraph_get()
    ev = curve_obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    mw = curve_obj.matrix_world
    pts = [mw @ v.co for v in mesh.vertices]
    ev.to_mesh_clear()
    if len(pts) < 2:
        return []
    out, carry = [], 0.0
    for a, b in zip(pts, pts[1:]):
        seg = (b - a).length
        if seg < 1e-9:
            continue
        t = (b - a) / seg
        d = carry
        while d <= seg:
            out.append((a + t * d, t))
            d += step
        carry = d - seg
    return out


def frame_on(point, tangent):
    fwd = tangent.normalized()
    up = Vector((0, 0, 1))
    x = fwd.cross(up)
    if x.length < 1e-6:
        x = Vector((1, 0, 0))
    x.normalize()
    up = x.cross(fwd).normalized()
    m = Matrix((x, fwd, up)).transposed().to_4x4()
    m.translation = point
    return m


class BOBBIN_OT_infra_snap_curve(bpy.types.Operator):
    """Move the selected placements onto the nearest point of the active curve, facing along it (+Y = tangent)"""
    bl_idname = "bobbin.infra_snap_curve"
    bl_label = "Snap to Curve"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        curve = context.active_object
        if curve is None or curve.type != "CURVE":
            self.report({"ERROR"}, "Make the curve the active object")
            return {"CANCELLED"}
        samples = curve_samples(curve, 0.05)
        moved = 0
        for o in context.selected_objects:
            if o is curve:
                continue
            p, t = min(samples, key=lambda s: (s[0] - o.matrix_world.translation).length)
            o.matrix_world = frame_on(p, t)
            moved += 1
        self.report({"INFO"}, f"{moved} object(s) snapped to {curve.name}")
        return {"FINISHED"}


class BOBBIN_OT_infra_repeat(bpy.types.Operator):
    """Preview repeated placement: copies of the chosen asset along the active curve at its spacing (linked mesh
    data, one asset; sleepers and kerbs publish as many placements of one asset)"""
    bl_idname = "bobbin.infra_repeat"
    bl_label = "Repeat Along Curve"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        b = context.window_manager.bobbin_infra
        asset = next((a for a in library_assets() if a["asset_id"] == b.choice), None)
        curve = context.active_object
        if asset is None or curve is None or curve.type != "CURVE":
            self.report({"ERROR"}, "Choose an asset and make a curve the active object")
            return {"CANCELLED"}
        step = b.spacing or asset.get("spacing_m") or asset["dimensions"]["size"][1] or 1.0
        samples = curve_samples(curve, step)
        if len(samples) > 20000:
            self.report({"ERROR"}, f"{len(samples)} copies: shorten the curve or increase the spacing")
            return {"CANCELLED"}
        src = _find_source(asset)
        coll = bpy.data.collections.new(f"repeat {asset['name']}")
        context.scene.collection.children.link(coll)
        for p, t in samples:
            obj = src.copy()
            obj.matrix_world = frame_on(p, t)
            if ASSET_PROP in obj:
                del obj[ASSET_PROP]
            obj["bobbin_infra_instance_of"] = asset["asset_id"]
            coll.objects.link(obj)
        self.report({"INFO"}, f"{len(samples)} x {asset['name']} every {step:.3f} m along {curve.name} (shared mesh)")
        return {"FINISHED"}


class BOBBIN_OT_infra_favourite(bpy.types.Operator):
    """Mark or unmark the chosen asset as a favourite"""
    bl_idname = "bobbin.infra_favourite"
    bl_label = "Favourite"

    def execute(self, context):
        b = context.window_manager.bobbin_infra
        lib = library_dir()
        doc = IC.load_library(lib)
        for a in doc["assets"]:
            if a["asset_id"] == b.choice:
                a["favourite"] = not a.get("favourite")
                IC.save_library(lib, doc)
                return {"FINISHED"}
        return {"CANCELLED"}


class BOBBIN_OT_infra_choose(bpy.types.Operator):
    """Choose this asset"""
    bl_idname = "bobbin.infra_choose"
    bl_label = "Choose"
    asset_id: StringProperty()

    def execute(self, context):
        context.window_manager.bobbin_infra.choice = self.asset_id
        return {"FINISHED"}


class BOBBIN_PT_infrastructure(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "WorldBuilder"
    bl_label = "Infrastructure"
    bl_parent_id = "BOBBIN_PT_project"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        b = context.window_manager.bobbin_infra
        row = layout.row(align=True)
        row.operator("bobbin.infra_template", icon="FILE_NEW")
        row.operator("bobbin.infra_register", icon="ASSET_MANAGER")
        row = layout.row(align=True)
        row.operator("bobbin.proving_ground", icon="OUTLINER_COLLECTION")
        row.operator("bobbin.proving_validate", icon="CHECKMARK")
        rep = BOBBIN_OT_proving_validate.last
        if rep:
            layout.label(text=f"Report: {rep['summary']['errors']} errors, {rep['summary']['warnings']} warnings",
                         icon="ERROR" if rep["errors"] else "CHECKMARK")
        problems, warnings = BOBBIN_OT_infra_register.last
        for p in problems[:5]:
            layout.label(text=p[:110], icon="ERROR")
        for w in warnings[:3]:
            layout.label(text=w[:110], icon="INFO")
        rail = layout.box()
        rail.label(text="Railways (draw the centreline curve at rail level)", icon="CURVE_PATH")
        row = rail.row(align=True)
        row.operator("bobbin.railway_from_curve", icon="MOD_ARRAY")
        row.operator("bobbin.railway_rebuild", icon="FILE_REFRESH")
        rail.operator("bobbin.railway_turnout", icon="SPLIT_HORIZONTAL")
        rail.operator("bobbin.railway_crossover", icon="ARROW_LEFTRIGHT")
        st = layout.box()
        st.label(text="Structures (active = alignment; also select what it crosses)", icon="MOD_BUILD")
        row = st.row(align=True)
        row.operator("bobbin.viaduct", icon="MOD_ARRAY")
        row.operator("bobbin.bridge", icon="MOD_LATTICE")
        row.operator("bobbin.canal_wall", icon="MOD_SOLIDIFY")
        box = layout.box()
        box.label(text=f"Library: {library_dir()}"[:100], icon="FILE_FOLDER")
        row = box.row(align=True)
        row.prop(b, "family", text="")
        row.prop(b, "search", text="", icon="VIEWZOOM")
        row.prop(b, "favourites", text="", icon="SOLO_ON")
        assets = browser_assets(context)
        if not assets:
            box.label(text="No registered assets yet (Create Template, model, Register Asset)")
        for a in assets[:30]:
            row = box.row(align=True)
            chosen = a["asset_id"] == b.choice
            op = row.operator("bobbin.infra_choose", text=a["name"][:40], depress=chosen,
                              icon="SOLO_ON" if a.get("favourite") else "OBJECT_DATA")
            op.asset_id = a["asset_id"]
            size = a["dimensions"]["size"]
            row.label(text=f"{a['profile']}  {size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} m  v{a['asset_version']}")
        chosen = next((a for a in assets if a["asset_id"] == b.choice), None)
        if chosen:
            for w in chosen.get("validation", {}).get("warnings", [])[:3]:
                box.label(text=w[:110], icon="INFO")
            row = box.row(align=True)
            row.operator("bobbin.infra_place", icon="PIVOT_CURSOR")
            row.operator("bobbin.infra_replace", icon="FILE_REFRESH")
            row.operator("bobbin.infra_favourite", text="", icon="SOLO_ON")
            row = box.row(align=True)
            row.operator("bobbin.infra_repeat", icon="MOD_ARRAY")
            row.prop(b, "spacing")
            box.operator("bobbin.infra_snap_curve", icon="CURVE_PATH")


classes = (BobbinInfraBrowser, BOBBIN_OT_infra_template, BOBBIN_OT_infra_register, BOBBIN_OT_infra_place,
           BOBBIN_OT_infra_replace, BOBBIN_OT_infra_snap_curve, BOBBIN_OT_infra_repeat, BOBBIN_OT_infra_favourite,
           BOBBIN_OT_infra_choose)
panel_classes = (BOBBIN_PT_infrastructure,)


def register_props():
    bpy.types.WindowManager.bobbin_infra = PointerProperty(type=BobbinInfraBrowser)


def unregister_props():
    if hasattr(bpy.types.WindowManager, "bobbin_infra"):
        del bpy.types.WindowManager.bobbin_infra


# ---- proving ground ---------------------------------------------------------------------------------------
class BOBBIN_OT_proving_ground(bpy.types.Operator):
    """Build the infrastructure proving ground: test bays (roads with the V1.3 road tools, rail/bridge/canal
    placeholders from the component profiles, pending bays labelled), scale references and five fixed comparison
    cameras per bay with the matching engine --camera arguments (text 'proving_ground.json')"""
    bl_idname = "bobbin.proving_ground"
    bl_label = "Create Proving Ground"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from ..services import proving_ground as PG
        from ..services import scene as scenesvc
        engine = properties.engine_dir()
        if not engine:
            self.report({"ERROR"}, "Set the engine location")
            return {"CANCELLED"}
        try:
            summary = PG.build(context, engine, scenesvc.ensure_library_material)
        except (ValueError, RuntimeError, KeyError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        counts = {}
        for b in summary["bays"]:
            counts[b["status"]] = counts.get(b["status"], 0) + 1
        self.report({"INFO"}, f"Proving ground: {len(summary['bays'])} bays ({counts}); cameras in "
                              f"'{PG.CAM_COLLECTION}', engine views in the text 'proving_ground.json'")
        return {"FINISHED"}


class BOBBIN_OT_proving_validate(bpy.types.Operator):
    """Validate the proving ground: dimensions of registered assets, scale, materials, collision and open
    connectors; writes the text 'Proving Ground Report'. Automated checks never approve artwork"""
    bl_idname = "bobbin.proving_validate"
    bl_label = "Validation Report"

    def execute(self, context):
        from ..services import proving_ground as PG
        rep = PG.validate(context, properties.engine_dir())
        text = bpy.data.texts.get("Proving Ground Report") or bpy.data.texts.new("Proving Ground Report")
        text.clear()
        text.write(json.dumps(rep, indent=1))
        BOBBIN_OT_proving_validate.last = rep
        self.report({"WARNING"} if rep["errors"] else {"INFO"},
                    f"{rep['summary']['errors']} error(s), {rep['summary']['warnings']} warning(s), "
                    f"{rep['summary']['open_connectors']} open connector(s) - see 'Proving Ground Report'")
        return {"FINISHED"}


BOBBIN_OT_proving_validate.last = None
classes = classes + (BOBBIN_OT_proving_ground, BOBBIN_OT_proving_validate)
