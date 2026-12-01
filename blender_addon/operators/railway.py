# SPDX-License-Identifier: GPL-3.0-or-later
"""Railway construction in Blender (V1.4 brief §18-§19): Railway From Curve turns an authored centreline into
track - rails swept from the rail profile (or a registered rail asset's cross-section) at the exact gauge,
sleepers every `spacing` metres as placements of one shared mesh (drawn instanced by the runtime), ballast swept
from its profile - in meshes cut at chunk edges and every 100 m. Parameters live on the curve; Rebuild applies a
new rail profile, sleeper type or spacing without redrawing the alignment. Generated objects keep their IDs across
rebuilds; published objects that a rebuild no longer needs are deleted with explicit tombstones.

Add Turnout builds a parametric turnout on a track at a distance from its start: the parent track is cut into
approach and straight-through tracks, a diverging alignment is added, and the turnout zone gets its own rails
(continuous stock rails, inner rails stopping at the crossing nose, check rails) and long bearers - not two
overlapping tracks. The railway graph (source/worldbuilder/railway_graph.json) records every track and its joins
for future train gameplay.
"""
import json
import math
from pathlib import Path
import uuid

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

from .. import properties
from ..services import railway as R
from ..services import world as worldinfo
from ..services.identity import ASSET, PLACEMENT

PARAMS = "bobbin_railway"            # JSON parameters on the alignment curve
RAIL_ID = "bobbin_railway_id"        # stable id of the alignment
PART = "bobbin_railway_part"         # generated object -> "<railway id>|<key>"
NS = uuid.UUID("6b0f8a52-2f0e-4d4f-9a55-6b6f62696e31")


def stable(*parts):
    return str(uuid.uuid5(NS, "|".join(str(p) for p in parts)))


def _profiles():
    from . import infrastructure as infra
    return infra.profiles()


def _rail_items(self, context):
    ps = _profiles()
    keys = sorted((k for k in ps if k.startswith("railway.rail_")), key=lambda k: (k != "railway.rail_60e2", k))
    _rail_items.cache = [(k, ps[k]["title"], ps[k]["use"][:120]) for k in keys] or [("railway.rail_60e2", "60E2", "")]
    return _rail_items.cache


def curve_points(obj):
    """World-space points of the evaluated curve (resolution as set on the curve)."""
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    mw = obj.matrix_world
    pts = [tuple(mw @ v.co) for v in mesh.vertices]
    ev.to_mesh_clear()
    # vertex order of an evaluated poly/bezier curve follows the spline; drop duplicates
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 1e-6:
            out.append(p)
    return out


def published_placements(context):
    root = properties.world_dir(context)
    if not root:
        return set()
    active = worldinfo.active(root)
    if active == "none":
        return set()
    index = worldinfo.read_index(root, active) or {}
    return {p["id"] for p in index.get("placements", [])}


def _collection(context, rid, name):
    for c in bpy.data.collections:
        if c.get(RAIL_ID) == rid:
            return c
    c = bpy.data.collections.new(f"railway {name}")
    c[RAIL_ID] = rid
    context.scene.collection.children.link(c)
    return c


def _library_material(name):
    from ..services import scene as scenesvc
    return scenesvc.ensure_library_material(name, properties.engine_dir())


def _mesh_object(coll, existing, key, rid, name, verts, faces, uvs, material, collision="mesh", shadow=True):
    obj = existing.pop(key, None)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    uv = mesh.uv_layers.new(name="UVMap")
    for poly, corner_uvs in zip(mesh.polygons, uvs):
        for li, c in zip(poly.loop_indices, corner_uvs):
            uv.data[li].uv = c
    mesh.materials.append(material)
    mesh.update()
    mesh[ASSET] = stable(rid, key, "asset", len(verts), round(sum(v[0] + v[1] + v[2] for v in verts[:50]), 3))
    mesh.bobbin.collision = collision
    mesh.bobbin.cast_shadow = shadow
    if obj is None:
        obj = bpy.data.objects.new(name, mesh)
        obj[PLACEMENT] = stable(rid, key, "placement")
        obj[PART] = f"{rid}|{key}"
        coll.objects.link(obj)
    else:
        old = obj.data
        obj.data = mesh
        if old.users == 0:
            bpy.data.meshes.remove(old)
    return obj


def _sleeper_mesh(params):
    """The sleeper mesh: a registered sleeper asset's data, else a placeholder at the profile's dimensions."""
    from . import infrastructure as infra
    aid = params.get("sleeper_asset")
    if aid:
        src = next((o for o in bpy.data.objects if o.get(infra.ASSET_ID) == aid and o.type == "MESH"), None)
        if src is not None:
            return src.data
    prof = _profiles().get(params.get("sleeper_profile", "sleeper.concrete"))
    L = prof["dimensions"]["length"]["value"]
    W = prof["dimensions"]["width"]["value"]
    D = prof["dimensions"]["depth"]["value"]
    name = f"{prof['id']} placeholder"
    mesh = bpy.data.meshes.get(name)
    if mesh is None:
        v = [(x, y, z) for z in (-D, 0.0) for y in (-W / 2, W / 2) for x in (-L / 2, L / 2)]
        f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(v, [], f)
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (co.x, co.y + co.z)
        mesh.materials.append(_library_material("concrete"))
        mesh[ASSET] = stable("sleeper-placeholder", prof["id"])
        mesh.bobbin.collision = "none"
    return mesh


def _rail_section(params):
    """(points, closed, head width) of the rail cross-section: a registered rail asset's PROFILE, else the profile."""
    from . import infrastructure as infra
    aid = params.get("rail_asset")
    if aid:
        src = next((o for o in bpy.data.objects if o.get(infra.ASSET_ID) == aid), None)
        if src is not None and src.get(infra.ASSET_PROP):
            meta = json.loads(src[infra.ASSET_PROP])
            if meta.get("cross_section"):
                xs = [p[0] for p in meta["cross_section"]]
                return meta["cross_section"], True, (max(xs) - min(xs)) * 0.48
    prof = _profiles()[params.get("rail_profile", "railway.rail_60e2")]
    return prof["cross_section"]["points"], prof["cross_section"]["closed"], prof["dimensions"]["head_width"]["value"]


def build(context, curve, params):
    """(Re)build the railway generated from `curve`. Returns a report dict."""
    rid = curve.get(RAIL_ID) or str(uuid.uuid4())
    curve[RAIL_ID] = rid
    curve[PARAMS] = json.dumps(params, sort_keys=True)
    coll = _collection(context, rid, curve.name)
    existing = {o[PART].split("|", 1)[1]: o for o in coll.objects if str(o.get(PART, "")).startswith(rid + "|")}
    pts = curve_points(curve)
    if len(pts) < 2:
        raise ValueError(f"{curve.name}: the curve has no length")
    section, closed, head = _rail_section(params)
    p = dict(R.DEFAULTS, **params, rail_head=head)
    chunk_m = None
    root = properties.world_dir(context)
    if root and (Path(root) / "world.json").is_file():
        chunk_m = json.loads((Path(root) / "world.json").read_text(encoding="utf-8")).get("chunk_m")
    tracks = R.layout(pts, p)
    rail_mat, ballast_mat = _library_material("metal"), _library_material("gravel")
    ballast_prof = _profiles()["ballast.profile"]
    sleeper_mesh = _sleeper_mesh(params)
    report = {"tracks": len(tracks), "rails": 0, "ballast": 0, "sleepers": 0, "segments": 0}
    cuts = []
    for c0, c1 in params.get("cuts", []):           # turnout zones: no plain rails/sleepers there
        cuts.append((float(c0), float(c1)))

    def in_cut(s):
        return any(a <= s <= b for a, b in cuts)
    for ti, t in enumerate(tracks):
        centre = R.insert_grid_points(t["centre"], chunk_m) if chunk_m else t["centre"]
        s_centre = R.lengths(centre)
        for si, (a, b) in enumerate(R.segments(centre, p["segment_m"], chunk_m)):
            mid = (s_centre[a] + s_centre[b]) / 2
            if params.get("ballast", True):
                cs = ballast_prof["cross_section"]
                # crest 30 mm below the sleeper tops (sleepers sit in the ballast)
                v, f, uv = R.sweep(centre[a:b + 1], [(x, z - 0.03) for x, z in cs["points"]], False, uv_repeat=2.0)
                _mesh_object(coll, existing, f"t{ti}/ballast/{si}", rid, f"{curve.name} ballast {ti}.{si}", v, f, uv,
                             ballast_mat, "mesh", False)
                report["ballast"] += 1
            for ri, rail in enumerate(t["rails"]):
                line = R.insert_grid_points(rail, chunk_m) if chunk_m else rail
                lo, hi = centre[a], centre[b]
                # the rail piece beside this centre segment (nearest points to the segment ends)
                ia = min(range(len(line)), key=lambda k: math.dist(line[k][:2], lo[:2]))
                ib = min(range(len(line)), key=lambda k: math.dist(line[k][:2], hi[:2]))
                if ib <= ia:
                    continue
                piece = line[ia:ib + 1]
                # V1.4: clipped exactly at the turnout zone boundaries (a short plain stretch between two zones,
                # e.g. a crossover link, keeps its rails even when no sample point falls inside it)
                for run_i, keep in enumerate(_outside(piece, s_centre[a], cuts)):
                    sect = [(x * (1 if ri == 1 else -1), z) for x, z in section]
                    v, f, uv = R.sweep(keep, sect if ri == 1 else list(reversed(sect)), closed, uv_repeat=2.0)
                    key = f"t{ti}/rail{ri}/{si}" + (f".{run_i}" if run_i else "")
                    _mesh_object(coll, existing, key, rid, f"{curve.name} rail {ti}.{ri}.{si}", v, f, uv, rail_mat,
                                 "none", True)
                    report["rails"] += 1
            report["segments"] += 1
        for k, (pos, yaw, along) in enumerate(R.sleeper_frames(t["centre"], p["spacing"])):
            if in_cut(along):
                continue
            key = f"t{ti}/sleeper/{k}"
            obj = existing.pop(key, None)
            if obj is None:
                obj = bpy.data.objects.new(f"{curve.name} sleeper {ti}.{k}", sleeper_mesh)
                obj[PLACEMENT] = stable(rid, key, "placement")
                obj[PART] = f"{rid}|{key}"
                coll.objects.link(obj)
            elif obj.data != sleeper_mesh:
                obj.data = sleeper_mesh
            obj.location = pos
            obj.rotation_euler = (0.0, 0.0, yaw)
            report["sleepers"] += 1
    report["tombstoned"] = _retire(context, existing)
    report["validation"] = R.validate(pts, p)
    write_graph(context)
    return report


def _station_of(line, p):
    """Station (m along `line`) of the plan projection of point p onto it."""
    best, s0 = (math.inf, 0.0), 0.0
    for a, b in zip(line, line[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        L = math.sqrt(L2)
        t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
        d = math.hypot(p[0] - a[0] - dx * t, p[1] - a[1] - dy * t)
        if d < best[0]:
            best = (d, s0 + t * L)
        s0 += L
    return best[1]


def _outside(line, s0, cuts, min_len=0.05):
    """Runs of the polyline `line` (starting at station s0) outside every cut interval, with the boundary points
    interpolated exactly. Runs shorter than min_len are dropped."""
    ss = [s0 + v for v in R.lengths(line)]
    marks = sorted({c for a, b in cuts for c in (a, b) if ss[0] < c < ss[-1]})
    pts, st = [], []                                    # the line with points inserted at every cut boundary
    for i in range(len(line)):
        if i:
            for c in marks:
                if ss[i - 1] < c < ss[i]:
                    t = (c - ss[i - 1]) / (ss[i] - ss[i - 1])
                    pts.append(tuple(line[i - 1][k] + (line[i][k] - line[i - 1][k]) * t for k in range(3)))
                    st.append(c)
        pts.append(tuple(line[i]))
        st.append(ss[i])
    runs, cur = [], []
    for i in range(len(pts) - 1):
        mid = (st[i] + st[i + 1]) / 2
        if any(a <= mid <= b for a, b in cuts):
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
            continue
        if not cur:
            cur = [pts[i]]
        cur.append(pts[i + 1])
    if len(cur) >= 2:
        runs.append(cur)
    return [r for r in runs if R.lengths(r)[-1] >= min_len]


def _retire(context, leftovers):
    """Remove generated objects a rebuild no longer needs; published ones get an explicit tombstone."""
    published = published_placements(context)
    stones = context.scene.bobbin_world.deletions
    n = 0
    for obj in leftovers.values():
        pid = obj.get(PLACEMENT)
        if pid in published and not any(s.target == pid for s in stones):
            s = stones.add()
            s.target, s.kind, s.label = pid, "placement", obj.name
            n += 1
        mesh = obj.data if obj.type == "MESH" else None
        bpy.data.objects.remove(obj)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    return n


def railways():
    return [o for o in bpy.data.objects if o.type == "CURVE" and o.get(PARAMS)]


def _at(line, s, d):
    """The point at distance d along a polyline with cumulative lengths s."""
    for k in range(len(line) - 1):
        if s[k] <= d <= s[k + 1]:
            f = 0.0 if s[k + 1] == s[k] else (d - s[k]) / (s[k + 1] - s[k])
            return tuple(line[k][j] + (line[k + 1][j] - line[k][j]) * f for j in range(3))
    return line[-1] if d > s[-1] / 2 else line[0]


def write_graph(context):
    """Railway graph of every track centreline in source/worldbuilder/railway_graph.json: tracks are split at their
    turnout toes, so a turnout is a node joining the approach, the straight-through track and the branch."""
    tracks = {}
    for c in railways():
        params = json.loads(c[PARAMS])
        pts = curve_points(c)
        toes = sorted(t["at"] for t in params.get("turnouts", []))
        for ti, t in enumerate(R.layout(pts, dict(R.DEFAULTS, **params, step=0.5))):
            centre = t["centre"]
            s = R.lengths(centre)
            cuts = [0.0] + toes + [s[-1]]
            for n, (a, b) in enumerate(zip(cuts, cuts[1:])):
                inner = [p for p, sv in zip(centre, s) if a + 1e-6 < sv < b - 1e-6]
                piece = [_at(centre, s, a)] + inner + [_at(centre, s, b)]
                if len(piece) >= 2 and b - a > 1e-6:
                    tracks[f"{c[RAIL_ID]}:{ti}:{n}"] = piece
    g = R.graph(tracks, [])
    root = properties.world_dir(context)
    if root and (Path(root) / "world.json").is_file():
        path = Path(root) / "source" / "worldbuilder" / "railway_graph.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(g, indent=1), encoding="utf-8", newline="\n")
    return g


class _Params:
    tracks: IntProperty(name="Tracks", default=1, min=1, max=4)
    track_centres: FloatProperty(name="Track centres (m)", default=3.4, min=2.5, max=10.0,
                                 description="Unverified default: check local measurements / Network Rail standards")
    gauge: FloatProperty(name="Gauge (m)", default=1.435, min=0.6, max=1.7, precision=3,
                         description="Between the inner running faces (standard gauge 1.435 m)")
    spacing: FloatProperty(name="Sleeper spacing (m)", default=0.65, min=0.4, max=1.2)
    cant: FloatProperty(name="Cant (m)", default=0.0, min=0.0, max=0.2, precision=3)
    rail_profile: EnumProperty(name="Rail", items=_rail_items)
    ballast: BoolProperty(name="Ballast", default=True)

    def params(self):
        return {"tracks": self.tracks, "track_centres": self.track_centres, "gauge": self.gauge,
                "spacing": self.spacing, "cant": self.cant, "rail_profile": self.rail_profile,
                "ballast": self.ballast}


class BOBBIN_OT_railway_from_curve(_Params, bpy.types.Operator):
    """Build railway track along the active curve (its points give the alignment and the rail-level elevations:
    nothing is draped on the terrain). The chosen sleeper asset (Infrastructure browser) replaces the placeholder"""
    bl_idname = "bobbin.railway_from_curve"
    bl_label = "Railway From Curve"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        curve = context.active_object
        if curve is None or curve.type != "CURVE":
            self.report({"ERROR"}, "Make the alignment curve the active object")
            return {"CANCELLED"}
        params = self.params()
        b = getattr(context.window_manager, "bobbin_infra", None)
        if b is not None and b.choice:
            from . import infrastructure as infra
            a = next((x for x in infra.library_assets() if x["asset_id"] == b.choice), None)
            if a and a["family"] == "sleeper":
                params["sleeper_asset"] = a["asset_id"]
            if a and a["family"] == "railway" and a.get("cross_section"):
                params["rail_asset"] = a["asset_id"]
        try:
            rep = build(context, curve, params)
        except (ValueError, KeyError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        for p in rep["validation"]["problems"]:
            self.report({"WARNING"}, p)
        self.report({"INFO"}, f"{curve.name}: {rep['tracks']} track(s), {rep['sleepers']} sleepers (one shared mesh), "
                              f"{rep['rails']} rail pieces in {rep['segments']} segment(s); min radius "
                              f"{rep['validation']['min_radius_m']:.0f} m")
        return {"FINISHED"}


class BOBBIN_OT_railway_rebuild(bpy.types.Operator):
    """Rebuild every railway from its alignment and stored parameters (after editing curves, or to apply a new
    rail/sleeper asset); objects keep their IDs, removed published pieces are tombstoned"""
    bl_idname = "bobbin.railway_rebuild"
    bl_label = "Rebuild Railways"
    bl_options = {"REGISTER", "UNDO"}
    sleeper_from_browser: BoolProperty(name="Use the chosen sleeper asset", default=False)

    def execute(self, context):
        n = 0
        aid = None
        if self.sleeper_from_browser:
            from . import infrastructure as infra
            b = context.window_manager.bobbin_infra
            a = next((x for x in infra.library_assets() if x["asset_id"] == b.choice), None)
            aid = a["asset_id"] if a and a["family"] == "sleeper" else None
        for c in railways():
            params = json.loads(c[PARAMS])
            if aid:
                params["sleeper_asset"] = aid
            build(context, c, params)
            n += 1
        self.report({"INFO"}, f"{n} railway(s) rebuilt")
        return {"FINISHED"}


def _rail_lines(centre, gauge, head):
    off = R.rail_offset(gauge, head)
    return R.offset(centre, off), R.offset(centre, -off)


def _intersection(l1, l2):
    """First plan intersection of two polylines: (point, s1, s2) or None."""
    s1 = R.lengths(l1)
    s2 = R.lengths(l2)
    for i in range(len(l1) - 1):
        a, b = l1[i], l1[i + 1]
        for j in range(len(l2) - 1):
            c, d = l2[j], l2[j + 1]
            den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
            if abs(den) < 1e-12:
                continue
            t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
            u = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den
            if 0 <= t <= 1 and 0 <= u <= 1:
                p = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
                return p, s1[i] + math.dist(a, p), s2[j] + math.dist(c, p)
    return None


def _clip(line, s0, s1):
    s = R.lengths(line)
    out = []
    for k, p in enumerate(line):
        if s0 <= s[k] <= s1:
            out.append(p)
    return out


def make_turnout(context, curve, at_req, hand, n, radius, branch_len=40.0, link=None, reverse=False,
                 branch=None, div_limit=None):
    """Add a turnout on the single-track railway `curve`, toe at `at_req` metres along it. hand: which side the
    branch leaves to, seen along the direction of travel through the turnout. reverse=True: the turnout faces the
    other way (toe at at_req, travel towards the curve's start) - a trailing turnout, e.g. the second half of a
    crossover. link: the diverging centreline in world space (default: the standard lead + `branch_len` straight);
    branch: an existing railway object to use as the branch (e.g. a crossover link) instead of creating one.
    div_limit: the turnout's rails on the diverging route stop this far along it (a crossover's two turnouts
    meet at the middle of the link instead of overlapping). Returns a summary dict; raises ValueError."""
    params = json.loads(curve[PARAMS])
    if params.get("tracks", 1) != 1:
        raise ValueError("Turnouts are placed on single-track alignments (use one alignment per track)")
    pts = R.resample(curve_points(curve), 0.5)
    if reverse:
        pts = pts[::-1]
    s = R.lengths(pts)
    L = s[-1]
    at_local = L - at_req if reverse else at_req
    if not 0 <= at_local < L - 5:
        raise ValueError(f"the toe must be at least 5 m before the end of {curve.name} in the turnout's direction")
    k = min(range(len(pts)), key=lambda i: abs(s[i] - at_local))
    if abs(s[k] - at_local) > 1e-3:                     # put the toe exactly where it was asked for
        i = max(0, min(len(pts) - 2, next((j for j in range(len(s) - 1) if s[j + 1] >= at_local), len(s) - 2)))
        t = (at_local - s[i]) / max(1e-9, s[i + 1] - s[i])
        pts.insert(i + 1, tuple(pts[i][c] + (pts[i + 1][c] - pts[i][c]) * t for c in range(3)))
        s = R.lengths(pts)
        k = i + 1
    toe = pts[k]
    at_local = s[k]
    at = L - at_local if reverse else at_local          # in the curve's own direction
    tx, ty = R.plan_tangents(pts)[k]
    yaw = math.atan2(-tx, ty)
    cy, sy = math.cos(yaw), math.sin(yaw)

    def world(p):
        return (toe[0] + p[0] * cy - p[1] * sy, toe[1] + p[0] * sy + p[1] * cy, toe[2] + p[2])
    if link is None:
        geo = R.turnout(n, radius, hand, 0.5, straight_m=branch_len)
        link = [world(p) for p in geo["diverging"]]
    div = R.resample(link, 0.5)                         # even spacing along lead and tail
    if branch is None:
        cu = bpy.data.curves.new(f"{curve.name} branch", "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("POLY")
        sp.points.add(len(div) - 1)
        for q, co in zip(sp.points, div):
            q.co = (*co, 1.0)
        branch = bpy.data.objects.new(f"{curve.name} branch", cu)
        context.scene.collection.objects.link(branch)
        bparams = dict(params, cuts=[], turnouts=[])
    else:
        bparams = json.loads(branch[PARAMS])
    # turnout zone: toe .. a little past the crossing nose
    gauge, head = params.get("gauge", 1.435), _rail_section(params)[2]
    straight_centre = pts[k:]
    sl, sr = _rail_lines(straight_centre, gauge, head)
    dl, dr = _rail_lines(div, gauge, head)
    inner_s, inner_d = (sl, dr) if hand == "left" else (sr, dl)
    outer_s, outer_d = (sr, dl) if hand == "left" else (sl, dr)
    hit = _intersection(inner_s, inner_d)
    if hit is None:
        raise ValueError("the branch does not cross the straight rails (branch too short)")
    nose, s_is, s_id = hit
    zone_end = s_is + 4.0
    div_end = s_id + 4.0 if div_limit is None else min(s_id + 4.0, div_limit)
    # parent and branch keep plain track outside the zone
    params["cuts"] = params.get("cuts", []) + [[at - zone_end, at] if reverse else [at, at + zone_end]]
    build(context, curve, params)
    Lb = R.lengths(R.resample(curve_points(branch), 0.5))[-1]
    branch_reversed = branch.get("bobbin_turnout_of") is not None and \
        math.dist(curve_points(branch)[-1][:2], toe[:2]) < math.dist(curve_points(branch)[0][:2], toe[:2])
    bcut = [Lb - div_end, Lb] if branch_reversed else [0.0, div_end]
    bparams["cuts"] = bparams.get("cuts", []) + [bcut]
    build(context, branch, bparams)
    rid = curve[RAIL_ID]
    coll = _collection(context, rid, curve.name)
    existing = {}
    section, closed, _ = _rail_section(params)
    rail_mat = _library_material("metal")
    tid = f"turnout/{at:.1f}"
    gap = 0.08                                        # flangeway gap before the nose (visual)
    pieces = {"stock_straight": _clip(outer_s, 0, zone_end), "stock_diverging": _clip(outer_d, 0, div_end),
              "inner_straight_switch": _clip(inner_s, 0, s_is - gap),
              "inner_diverging_switch": _clip(inner_d, 0, min(s_id - gap, div_end)),
              "nose_straight": _clip(inner_s, s_is, zone_end), "nose_diverging": _clip(inner_d, s_id, div_end)}
    cr = R.rail_offset(gauge, head) - 0.044 - head           # check rails 44 mm flangeway inside the stock rails
    for name, src, sign in (("check_straight", straight_centre, -1 if hand == "left" else 1),
                            ("check_diverging", div, 1 if hand == "left" else -1)):
        line = R.offset(src, sign * cr)
        s_line = R.lengths(line)
        centre_s = s_is if name == "check_straight" else s_id
        hi = centre_s + 2.5 if name == "check_straight" else min(centre_s + 2.5, div_end)
        pieces[name] = [p for p, sv in zip(line, s_line) if centre_s - 2.5 <= sv <= hi]
    made = 0
    for name, line in pieces.items():
        if len(line) < 2:
            continue
        v, f, uv = R.sweep(line, section, closed, uv_repeat=2.0)
        _mesh_object(coll, existing, f"{tid}/{name}", rid, f"{curve.name} turnout {name}", v, f, uv, rail_mat,
                     "none", True)
        made += 1
    # long bearers across both routes every sleeper spacing through the zone
    spacing = params.get("spacing", 0.65)
    k_b = 0
    d = spacing / 2
    side = -1.0 if hand == "left" else 1.0
    while d < zone_end:
        c = pts[min(len(pts) - 1, k + int(round(d / 0.5)))]
        lateral = R.plan_distance(c, div) if d > 1 else 0.0
        length = 2.6 + math.ceil(lateral / 0.5) * 0.5        # bearer lengths in 0.5 m steps: shared meshes
        o = bpy.data.objects.new(f"{curve.name} bearer {k_b}", _bearer_mesh(length))
        shift = side * (length - 2.6) / 2
        o.location = (c[0] + shift * cy, c[1] + shift * sy, c[2])
        o.rotation_euler = (0, 0, yaw)
        o[PLACEMENT] = stable(rid, tid, "bearer", k_b)
        o[PART] = f"{rid}|{tid}/bearer/{k_b}"
        coll.objects.link(o)
        k_b += 1
        d += spacing
    params["turnouts"] = params.get("turnouts", []) + [{"at": at, "branch": None}]
    branch[PARAMS] = json.dumps(bparams, sort_keys=True)
    if branch.get("bobbin_turnout_of") is None:
        branch["bobbin_turnout_of"] = rid
    params["turnouts"][-1]["branch"] = branch[RAIL_ID]
    curve[PARAMS] = json.dumps(params, sort_keys=True)
    write_graph(context)
    return {"at": at, "made": made, "bearers": k_b, "nose_m": s_is, "branch": branch, "zone_m": zone_end,
            "angle": math.atan(1.0 / n)}


class BOBBIN_OT_railway_turnout(bpy.types.Operator):
    """Add a turnout on the active railway (single track) at a distance from its start: the diverging track gets
    its own alignment, the turnout zone its own rails (stock rails continuous, inner rails stopping at the crossing
    nose, check rails) and long bearers; the plain track's rails and sleepers are removed there"""
    bl_idname = "bobbin.railway_turnout"
    bl_label = "Add Turnout"
    bl_options = {"REGISTER", "UNDO"}
    at: FloatProperty(name="Toe at (m from start)", default=20.0, min=0.0)
    hand: EnumProperty(name="Hand", items=[("left", "Left", ""), ("right", "Right", "")])
    n: FloatProperty(name="Crossing 1 in", default=9.25, min=6.0, max=30.0,
                     description="Unverified configurable options 8 / 9.25 / 15 (see the dimension register)")
    radius: FloatProperty(name="Lead radius (m)", default=245.0, min=80.0, max=2000.0)
    branch: FloatProperty(name="Branch length (m)", default=40.0, min=5.0, max=1000.0)

    def execute(self, context):
        curve = context.active_object
        if curve is None or not curve.get(PARAMS):
            self.report({"ERROR"}, "Make a railway alignment (Railway From Curve) the active object")
            return {"CANCELLED"}
        try:
            r = make_turnout(context, curve, self.at, self.hand, self.n, self.radius, self.branch)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"turnout 1 in {self.n:g} {self.hand} at {r['at']:.1f} m: {r['made']} rail pieces, "
                              f"{r['bearers']} bearers; crossing nose {r['nose_m']:.1f} m from the toe")
        return {"FINISHED"}


class BOBBIN_OT_railway_crossover(bpy.types.Operator):
    """Add a single crossover between two parallel single-track railways: a facing turnout on the active track
    and a trailing turnout on the other, joined by one link track (stock, switch, nose and check rails and long
    bearers in both turnout zones). Both tracks are split where the link joins them, so the railway graph connects
    them for future train movement"""
    bl_idname = "bobbin.railway_crossover"
    bl_label = "Add Crossover"
    bl_options = {"REGISTER", "UNDO"}
    at: FloatProperty(name="First toe at (m along the active track)", default=20.0, min=0.0)
    n: FloatProperty(name="Crossing 1 in", default=9.25, min=6.0, max=30.0,
                     description="Unverified configurable options 8 / 9.25 / 15 (see the dimension register)")
    radius: FloatProperty(name="Lead radius (m)", default=245.0, min=80.0, max=2000.0)

    def execute(self, context):
        a = context.active_object
        others = [o for o in context.selected_objects if o is not a and o.get(PARAMS) and o.get(RAIL_ID)]
        if a is None or not a.get(PARAMS) or len(others) != 1:
            self.report({"ERROR"}, "Select two single-track railways (Railway From Curve); the active one gets the "
                                   "facing turnout")
            return {"CANCELLED"}
        b = others[0]
        pa = R.resample(curve_points(a), 0.5)
        sa = R.lengths(pa)
        k = min(range(len(pa)), key=lambda i: abs(sa[i] - self.at))
        toe, (tx, ty) = pa[k], R.plan_tangents(pa)[k]
        pb = R.resample(curve_points(b), 0.5)
        tb = R.plan_tangents(pb)
        j = min(range(len(pb)), key=lambda i: math.dist(pb[i][:2], toe[:2]))
        if abs(tx * tb[j][0] + ty * tb[j][1]) < 0.995:
            self.report({"ERROR"}, f"{a.name} and {b.name} are not parallel at {sa[k]:.0f} m (a crossover joins "
                                   "parallel tracks)")
            return {"CANCELLED"}
        centres = R.plan_distance(toe, pb)
        side = (pb[j][0] - toe[0]) * -ty + (pb[j][1] - toe[1]) * tx      # + = the other track is on the left
        try:
            geo = R.crossover(self.n, self.radius, centres, 0.5)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        yaw = math.atan2(-tx, ty)
        cy, sy = math.cos(yaw), math.sin(yaw)
        sgn = 1.0 if side > 0 else -1.0
        local = [(sgn * (x - centres / 2), y, z) for x, y, z in geo["link"]]   # from this track (x=0) to the other
        link = [(toe[0] + x * cy - y * sy, toe[1] + x * sy + y * cy, toe[2]) for x, y, _ in local]
        # heights: follow each track's rail level across (linear from one track to the other)
        end_b = min(pb, key=lambda q: math.dist(q[:2], link[-1][:2]))
        link = [(x, y, toe[2] + (end_b[2] - toe[2]) * t / max(1, len(link) - 1)) for t, (x, y, _) in enumerate(link)]
        try:
            half = R.lengths(R.resample(link, 0.5))[-1] / 2
            r1 = make_turnout(context, a, sa[k], "left" if side > 0 else "right", self.n, self.radius, link=link,
                              div_limit=half)
            # the trailing turnout on the other track: toe where the link joins it, facing back towards the first
            sb = R.lengths(pb)
            jb = min(range(len(pb)), key=lambda i: math.dist(pb[i][:2], link[-1][:2]))
            at_b = _station_of(pb, link[-1])            # exactly where the link joins (not the nearest sample)
            same_dir = (tx * tb[jb][0] + ty * tb[jb][1]) > 0
            back = list(reversed(link))
            t_travel = (-tb[jb][0], -tb[jb][1]) if same_dir else tb[jb]
            d_link = (back[3][0] - back[0][0], back[3][1] - back[0][1])
            hand_b = "left" if t_travel[0] * d_link[1] - t_travel[1] * d_link[0] > 0 else "right"
            r2 = make_turnout(context, b, at_b, hand_b, self.n, self.radius, link=back, reverse=same_dir,
                              branch=r1["branch"], div_limit=half)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        link_obj = r1["branch"]
        link_obj["bobbin_crossover"] = json.dumps({"from": a[RAIL_ID], "to": b[RAIL_ID]})
        link_obj.name = f"{a.name} crossover {b.name}"
        self.report({"INFO"}, f"crossover 1 in {self.n:g} across {centres:.2f} m track centres: toes at "
                              f"{r1['at']:.1f} m on {a.name} and {r2['at']:.1f} m on {b.name}; link "
                              f"{R.lengths(link)[-1]:.1f} m")
        return {"FINISHED"}


def _bearer_mesh(length=2.6):
    """A placeholder bearer of `length` m (one shared mesh per length step) for turnout zones."""
    name = f"turnout bearer {length:.1f}"
    mesh = bpy.data.meshes.get(name)
    if mesh is not None:
        return mesh
    L, W, D = length, 0.285, 0.21
    v = [(x, y, z) for z in (-D, 0.0) for y in (-W / 2, W / 2) for x in (-L / 2, L / 2)]
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(v, [], f)
    mesh.uv_layers.new(name="UVMap")
    mesh.materials.append(_library_material("concrete"))
    mesh[ASSET] = stable("turnout-bearer", f"{length:.1f}")
    mesh.bobbin.collision = "none"
    return mesh


classes = (BOBBIN_OT_railway_from_curve, BOBBIN_OT_railway_rebuild, BOBBIN_OT_railway_turnout,
           BOBBIN_OT_railway_crossover)
