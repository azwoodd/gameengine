"""V1.5 real-asset Studio <-> WorldBuilder round trip on a COPIED world (one fresh Blender per phase).

  set BOBBIN_ENGINE_DIR=<this checkout>
  blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
      --python tests/blender_studio_roundtrip_real.py -- PHASE WORLD WORKDIR PLACEMENT [BLEND]

WORLD must be a disposable copy: it is written (studio_sessions/, source/worldbuilder state, store revisions).
The world's own .blend is opened but never saved; scene copies go to WORKDIR. Phases, in order:

  candidates  dry-run the real planner ("Publish Selected", no export) per static building: which are in sync
  export      Studio selection packet -> Select Studio Entity -> isolated session (interactive launch suppressed)
  edit        the session bootstrap in a fresh Blender; raise the roof by +3 m; save edit.blend
  apply       authoring scene: import preview, explicit apply, review the Delta plan (exactly this building),
              export its GLB; nothing is published; writes applied.blend (that object only) + plan.json
  transform   (instead of export/edit/apply) authoring scene: Apply Studio edits from the store/studio_edits.json
              Studio wrote (move/rotate/scale staged with the gizmos), review the Delta plan (exactly this
              placement, no asset); writes applied.blend + plan.json
  publish     light scene holding only the applied building (the authoring scene plus a running engine would
              cross the 4 GiB guard floor on a 16 GB machine): the Publish Selected operator, the same Delta
              document as the authoring-scene plan, index diff against the parent, runtime ack
  rollback    light scene: WorldBuilder rollback to the parent revision, runtime ack

BOBBIN_EXPECT_ACK=1 makes publish/rollback wait for the running engine's store/runtime_ack.json.
"""
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ARGS = sys.argv[sys.argv.index("--") + 1:]
PHASE, WORLD, WORK, PLACEMENT = ARGS[0], Path(ARGS[1]).resolve(), Path(ARGS[2]).resolve(), ARGS[3]
BLEND = Path(ARGS[4]).resolve() if len(ARGS) > 4 else WORLD / "Castlefield_V14_LAG_Review.blend"
RAISE_M = 3.0
T0 = time.time()


def memory_mib():
    """Current and peak working set of this Blender process (Windows), for resource evidence."""
    try:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), ("peak_ws", ctypes.c_size_t),
                        ("ws", ctypes.c_size_t), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t), ("c", ctypes.c_size_t),
                        ("d", ctypes.c_size_t), ("pagefile", ctypes.c_size_t), ("peak_pagefile", ctypes.c_size_t)]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        info = ctypes.windll.psapi.GetProcessMemoryInfo
        info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        info(current(), ctypes.byref(c), c.cb)
        return f"ws {c.ws >> 20} MiB, peak ws {c.peak_ws >> 20} MiB"
    except Exception as exc:  # non-Windows or restricted
        return f"memory unavailable ({exc})"


def note(message):
    print(f"[{time.time() - T0:6.1f}s] {message} | {memory_mib()}", flush=True)


def check(value, message):
    if not value:
        raise AssertionError(message)
    note("PASS: " + message)


def active():
    return (WORLD / "store" / "active").read_text(encoding="utf-8").strip()


def index(digest):
    return json.loads((WORLD / "store" / "revisions" / digest).read_bytes())


def record(name, data):
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / f"{name}.json").write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def wait_ack(revision, timeout):
    path = WORLD / "store" / "runtime_ack.json"
    end = time.time() + timeout
    while time.time() < end:
        try:
            ack = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ack = {}
        if ack.get("revision") == revision and ack.get("state") in ("active", "rejected"):
            return ack
        time.sleep(0.25)
    return None


def target_world():
    from blender_addon.properties import world_dir
    settings = bpy.context.scene.bobbin_world
    settings.world_dir = str(WORLD)  # never let a copied scene write into the world it was copied from
    settings.wait_for_ack = False    # the test waits for the ack itself
    check(Path(world_dir()).resolve() == WORLD, "WorldBuilder targets the copied world only")


def open_scene(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    note(f"opened {path.name}; scene world_dir was {bpy.context.scene.bobbin_world.world_dir!r}")
    target_world()


def light_scene():
    """Factory scene emptied of its default objects, pointed at the copied world."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    target_world()


def find_original():
    from blender_addon.services.identity import PLACEMENT as PKEY
    hits = [o for o in bpy.data.objects if o.get(PKEY) == PLACEMENT]
    check(len(hits) == 1, f"exactly one object carries placement {PLACEMENT}")
    return hits[0]


def select_only(objects):
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0] if objects else None


def mesh_summary(obj):
    from blender_addon.services.identity import ASSET
    from blender_addon.services.scene import fingerprint
    zs = [v.co.z for v in obj.data.vertices]
    return {"object": obj.name, "mesh": obj.data.name, "asset": obj.data.get(ASSET), "users": obj.data.users,
            "vertices": len(obj.data.vertices), "z_min": min(zs), "z_max": max(zs),
            "fingerprint": fingerprint(obj.data, obj), "collision": obj.data.bobbin.collision,
            "materials": [m.name if m else None for m in obj.data.materials],
            "collections": [c.name for c in obj.users_collection],
            "matrix_world": [list(r) for r in obj.matrix_world]}


def review_plan(plan, asset_before, transform=False):
    """The Delta must hold exactly the edited object: one new asset and its placement (a geometry edit) or only
    its placement (a transform edit), nothing else."""
    summary = plan.get("summary") or {}
    note(f"delta plan summary {summary}; notes {plan.get('notes')}")
    check(not plan.get("nothing") and plan["mode"] == "DELTA", "a Delta with changes is planned")
    ops = plan["document"]["operations"]
    check(summary.get("deletes", 0) == 0 and summary.get("features", 0) == 0 and summary.get("collections", 0) == 0,
          "plan has no deletions, feature or collection changes")
    check(summary.get("materials", 0) == 0, "plan changes no material")
    if transform:
        check(summary.get("assets", 0) == 0 and summary.get("placements") == 1, "plan changes exactly one placement, no asset")
        placement = next(op["value"] for op in ops if op["kind"] == "placement")
        check(placement["id"] == PLACEMENT and placement["asset"] == asset_before,
              "the placement is the Studio selection and keeps its asset")
        return None, placement
    check(summary.get("assets") == 1 and summary.get("placements") == 1, "plan changes exactly one asset and one placement")
    asset = next(op["value"] for op in ops if op["kind"] == "asset")
    placement = next(op["value"] for op in ops if op["kind"] == "placement")
    check(placement["id"] == PLACEMENT and placement["asset"] == asset["id"] != asset_before,
          "the placement is the Studio selection and points at its new unique asset")
    return asset, placement


import blender_addon  # noqa: E402  (registered from this checkout, outside the user's add-on profile)
blender_addon.register()
from blender_addon.services import publish, tasks  # noqa: E402
from blender_addon.services import studio_sessions as S  # noqa: E402

before_active = active()
note(f"phase {PHASE}; active revision {before_active[:12]}; engine dir {os.environ.get('BOBBIN_ENGINE_DIR')}")

if PHASE == "candidates":
    open_scene(BLEND)
    from blender_addon.services.identity import ASSET as AKEY, PLACEMENT as PKEY
    from blender_addon.operators.studio_sessions import source_object
    usable = []
    for o in sorted(bpy.context.scene.objects, key=lambda o: o.name):
        if not o.get(PKEY) or o.type != "MESH" or o.children or o.bobbin.is_door:
            continue
        try:
            source_object(bpy.context, {"placement": o[PKEY], "asset": o.data.get(AKEY)})
        except (ValueError, KeyError, AttributeError):
            continue
        usable.append(o)
    note(f"{len(usable)} static placements accepted by the isolated-session operators")
    by_mesh = {}
    for o in usable:
        by_mesh.setdefault(o.data.name, []).append(o)
    dry = (patch("blender_addon.services.scene.export_mesh", side_effect=RuntimeError("dry run")),
           patch("blender_addon.services.manifest.State.save"))  # dry: no GLB export, publish state untouched
    for p in dry:
        p.start()
    # One planner pass over every usable placement: the meshes it would have to re-export are out of sync.
    select_only(usable)
    misses = set()
    try:
        publish.prepare_publish(bpy.context, "SELECTED", None, "DELTA")
    except publish.PublishError as error:
        misses = {m[5:].split(": GLB export failed")[0] for m in error.problems if "dry run" in m}
        others = [m for m in error.problems if "dry run" not in m]
        note(f"{len(misses)} mesh(es) differ from their published export; {len(others)} other problem(s) {others[:3]}")
    old = index(before_active)
    placed = {pl["id"]: pl for pl in old["placements"]}
    rows = []
    for o in usable:
        zs = [v.co.z for v in o.data.vertices]
        rows.append({"placement": o[PKEY], "object": o.name, "asset": o.data.get(AKEY),
                     "cache_hit": o.data.name not in misses, "published": o[PKEY] in placed,
                     "mesh_users": o.data.users, "vertices": len(o.data.vertices), "height": max(zs) - min(zs),
                     "location": list(o.matrix_world.translation),
                     "materials": [m.name if m else None for m in o.data.materials]})
    pool = [r for r in rows if r["cache_hit"] and r["published"] and r["height"] >= 4.0]
    pool.sort(key=lambda r: -r["height"])
    note(f"{len(pool)} published placements with unchanged meshes and height >= 4 m "
         f"({sum(r['mesh_users'] > 1 for r in pool)} with shared meshes)")
    good = []
    shared = [r for r in pool if r["mesh_users"] > 1][:6]
    for r in [r for r in pool if r["mesh_users"] == 1][:8] + shared:  # confirm each with the real planner alone
        select_only([next(o for o in usable if o[PKEY] == r["placement"])])
        try:
            plan = publish.prepare_publish(bpy.context, "SELECTED", None, "DELTA")
            r["in_sync"], r["why"] = bool(plan.get("nothing")), plan.get("summary")
        except publish.PublishError as error:
            r["in_sync"], r["why"] = False, error.problems[:2]
        note(f"  {r['placement']} {r['object']!r} users={r['mesh_users']} h={r['height']:.1f} "
             f"at {[round(v) for v in r['location']]} {r['materials']} in_sync={r['in_sync']} {r['why']}")
        if r["in_sync"]:
            good.append(r)
    for p in dry:
        p.stop()
    record("candidates", {"misses": sorted(misses), "pool": pool, "verified": good})
    check(good, "at least one real published asset is in sync with the active revision")

elif PHASE == "probe":  # what a Publish Selected of the unedited placement would contain (state not saved)
    open_scene(BLEND)
    obj = find_original()
    select_only([obj])
    with patch("blender_addon.services.manifest.State.save"):
        plan = publish.prepare_publish(bpy.context, "SELECTED", None, "DELTA")
    ops = (plan.get("document") or {}).get("operations", [])
    note(f"probe {PLACEMENT}: nothing={plan.get('nothing')} summary={plan.get('summary')}")
    old = index(before_active)
    for op in ops:
        value = op.get("value", {})
        note(f"  op {op['kind']}: {json.dumps(value)[:300]}")
        if op["kind"] == "asset" and value.get("id") in old["assets"]:
            note(f"  published asset record: {json.dumps(old['assets'][value['id']])[:300]}")
    record("probe", {"summary": plan.get("summary"), "operations": ops, "notes": plan.get("notes")})

elif PHASE == "export":
    open_scene(BLEND)
    packet = json.loads((WORLD / "store" / "studio_selection.json").read_text(encoding="utf-8"))
    check(packet["placement"] == PLACEMENT and packet["revision"] == before_active,
          "Studio selection packet names this placement on the active revision")
    check(bpy.ops.bobbin.select_studio_entity() == {"FINISHED"}, "WorldBuilder Select Studio Entity")
    obj = bpy.context.view_layer.objects.active
    check(obj is not None and obj == find_original(), "the selected object is the Studio placement")
    record("source", mesh_summary(obj))
    with patch("blender_addon.operators.studio_sessions.subprocess.Popen") as launch:
        check(bpy.ops.bobbin.open_studio_session() == {"FINISHED"}, "isolated session exported")
        check(launch.call_count == 1 and "--disable-autoexec" in launch.call_args.args[0],
              "one separate Blender launch requested, project scripts disabled")
    session = max(S.session_parent(WORLD).iterdir(), key=lambda p: p.stat().st_mtime)
    check((session / "source.blend").is_file(), f"session source library written ({session.name})")
    (WORK / "session.txt").write_text(str(session), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(WORK / "main.blend"), copy=True)
    check(active() == before_active, "export publishes nothing")

elif PHASE == "edit":
    session = Path((WORK / "session.txt").read_text(encoding="utf-8").strip())
    from blender_addon.services import studio_session_bootstrap
    sys.argv = [sys.argv[0], "--", str(session)]
    studio_session_bootstrap.main()
    obj = bpy.data.objects[S.EDITABLE_NAME]
    check(tuple(obj.location) == (0, 0, 0), "isolated editable has a local origin")
    guide = bpy.data.objects.get("BM_GREEN_ENVELOPE_REFERENCE")
    check(guide is not None and guide.hide_select and guide.hide_render, "green guide present, locked, not rendered")
    top = max(v.co.z for v in obj.data.vertices)
    raised = 0
    for v in obj.data.vertices:
        if v.co.z > top - 0.01:
            v.co.z += RAISE_M
            raised += 1
    obj.data.update()
    check(raised >= 1, f"raised {raised} roof vertices by {RAISE_M} m (local top {top:.2f} -> {top + RAISE_M:.2f})")
    bpy.ops.wm.save_as_mainfile(filepath=str(session / "edit.blend"))
    record("edit", {"session": str(session), "raised_vertices": raised, "old_top": top, "new_top": top + RAISE_M})

elif PHASE == "apply":
    session = Path((WORK / "session.txt").read_text(encoding="utf-8").strip())
    open_scene(WORK / "main.blend")
    original = find_original()
    src = mesh_summary(original)
    neighbours = [o for o in bpy.data.objects if o.type == "MESH" and o.data == original.data and o != original]
    others = {o.name: o.matrix_world.copy() for o in bpy.data.objects if o.type == "MESH" and o != original}
    check(bpy.ops.bobbin.import_studio_preview(filepath=str(session / "edit.blend")) == {"FINISHED"},
          "edited session imported as a preview")
    check(active() == before_active, "preview import publishes nothing")
    check(bpy.ops.bobbin.apply_studio_preview("EXEC_DEFAULT") == {"FINISHED"}, "preview explicitly applied")
    after = mesh_summary(original)
    check(after["asset"] != src["asset"] and after["fingerprint"] != src["fingerprint"], "unique asset with edited geometry")
    check(abs(after["z_max"] - (src["z_max"] + RAISE_M)) < 1e-3 and abs(after["z_min"] - src["z_min"]) < 1e-3,
          "roof raised by exactly 3 m in place, base unchanged")
    for key in ("collections", "collision", "materials", "matrix_world"):
        if after[key] != src[key]:
            note(f"DIFF {key}: before {src[key]} after {after[key]}")
    check(after["collections"] == src["collections"] and after["collision"] == src["collision"]
          and after["materials"] == src["materials"] and after["matrix_world"] == src["matrix_world"],
          "transform, collections, collision setting and materials preserved")
    check(all(n.data.get("bobbin_asset_id") is not None for n in neighbours) and
          all(n.data != original.data for n in neighbours), f"{len(neighbours)} shared-mesh neighbour(s) keep the old mesh")
    previews = [o for o in bpy.data.objects if o.get("studio_session")]
    moved = [n for n, m in others.items() if n in bpy.data.objects and bpy.data.objects[n].matrix_world != m
             and not bpy.data.objects[n].get("studio_session")]
    check(not moved, "no other object moved")
    for o in previews:  # the reference preview has served its purpose
        bpy.data.objects.remove(o, do_unlink=True)
    check([o.name for o in bpy.context.selected_objects] == [original.name], "apply leaves exactly the original selected")
    plan = publish.prepare_publish(bpy.context, "SELECTED", None, "DELTA")  # exports the GLB, publishes nothing
    asset, placement = review_plan(plan, src["asset"])
    check(active() == before_active, "plan review publishes nothing")
    record("apply", {"source": src, "after": after, "neighbours": [n.name for n in neighbours]})
    record("plan", {"summary": plan["summary"], "notes": plan["notes"], "document": plan["document"]})
    # Only the applied object and what it uses (a full 100 MB scene copy would cross the guard's memory floor).
    bpy.data.libraries.write(str(WORK / "applied.blend"), {original}, path_remap="ABSOLUTE", fake_user=True)

elif PHASE == "transform":
    from blender_addon.services.studio_sync import read_edits, runtime_close
    from blender_addon.services.manifest import compile_placement
    from blender_addon.operators.studio_sync import runtime_transform
    packet = read_edits(WORLD)  # what Studio wrote; same validation as the operator
    check([e["placement"] for e in packet["edits"]] == [PLACEMENT], "Studio sent exactly this placement")
    edit = packet["edits"][0]
    open_scene(BLEND)
    original = find_original()
    src = mesh_summary(original)
    check(runtime_close(runtime_transform(original), edit["before"]), "scene object sits at the transform Studio edited from")
    others = {o.name: o.matrix_world.copy() for o in bpy.data.objects if o != original}
    check(bpy.ops.bobbin.apply_studio_edits() == {"FINISHED"}, "Apply Studio edits")
    check(active() == before_active, "applying edits publishes nothing")
    after = mesh_summary(original)
    check(runtime_close(runtime_transform(original), edit["after"]), "object now at the staged runtime transform")
    check(after["fingerprint"] == src["fingerprint"] and after["asset"] == src["asset"] and after["materials"] == src["materials"]
          and after["collections"] == src["collections"], "geometry, asset, materials and collections untouched")
    moved = [n for n, m in others.items() if n in bpy.data.objects and bpy.data.objects[n].matrix_world != m]
    check(not moved, f"no other object moved ({len(others)} checked)")
    check([o.name for o in bpy.context.selected_objects] == [original.name], "exactly the edited object is selected")
    plan = publish.prepare_publish(bpy.context, "SELECTED", None, "DELTA")
    _, placement = review_plan(plan, src["asset"], transform=True)
    compiled = compile_placement(placement, 1.0)
    check(runtime_close({"runtime_m": compiled["runtime_m"], "rotation_xyzw": compiled["rotation_xyzw"],
                         "scale": compiled["scale"]}, edit["after"]), "planned placement record = the Studio edit")
    check(plan["exported"] == 0, "nothing exported (transform only)")
    check(active() == before_active, "plan review publishes nothing")
    record("apply", {"mode": "transform", "source": src, "after": after, "edit": edit})
    record("plan", {"summary": plan["summary"], "notes": plan["notes"], "document": plan["document"]})
    bpy.data.libraries.write(str(WORK / "applied.blend"), {original}, path_remap="ABSOLUTE", fake_user=True)

elif PHASE == "publish":
    light_scene()
    reviewed = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
    apply_doc = json.loads((WORK / "apply.json").read_text(encoding="utf-8"))
    name = apply_doc["after"]["object"]
    with bpy.data.libraries.load(str(WORK / "applied.blend"), link=False) as (available, incoming):
        check(name in available.objects, f"applied object {name!r} in applied.blend")
        incoming.objects = [name]
    obj = incoming.objects[0]
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.update()  # evaluate matrix_world of the appended object before it is published
    select_only([obj])
    light = mesh_summary(obj)
    check(light["fingerprint"] == apply_doc["after"]["fingerprint"], "light scene holds the applied geometry")
    transform = apply_doc.get("mode") == "transform"
    check(light["matrix_world"] == apply_doc["after"]["matrix_world"], "light scene holds the reviewed placement transform")
    plan = publish.prepare_publish(bpy.context, "SELECTED", None, "DELTA")
    review_plan(plan, apply_doc["source"]["asset"], transform)
    if plan["document"] != reviewed["document"]:
        record("plan_light", {"summary": plan["summary"], "document": plan["document"]})
        for mine, theirs in zip(plan["document"]["operations"], reviewed["document"]["operations"]):
            for key in sorted(set(mine["value"]) | set(theirs["value"])):
                if mine["value"].get(key) != theirs["value"].get(key):
                    note(f"DIFF {mine['kind']}.{key}: light {mine['value'].get(key)} reviewed {theirs['value'].get(key)}")
    check(plan["document"] == reviewed["document"], "Delta document identical to the authoring-scene plan")
    check(plan["exported"] == 0, "GLB comes from the reviewed export (cache hit)")
    t = time.time()
    check(bpy.ops.bobbin.publish(scope="SELECTED", mode="DELTA") == {"FINISHED"}, "Publish Selected (Delta) started")
    tasks.run_until_idle(900)
    new = active()
    record("publish", {"before": before_active, "after": new, "seconds": time.time() - t, "last": dict(publish.last)})
    check(new != before_active and len(new) == 64, f"Delta published: {before_active[:12]} -> {new[:12]}")
    (WORK / "rollback_to.txt").write_text(before_active, encoding="utf-8")
    # Index diff: only the Studio placement changed and one asset was added; every other record is identical.
    old, cur = index(before_active), index(new)
    old_p, cur_p = {p["id"]: p for p in old["placements"]}, {p["id"]: p for p in cur["placements"]}
    changed = sorted(pid for pid in old_p.keys() | cur_p.keys() if old_p.get(pid) != cur_p.get(pid))
    check(changed == [PLACEMENT], f"only the Studio placement changed among {len(cur_p)} placements")
    if transform:
        check(set(cur["assets"]) == set(old["assets"]) and cur_p[PLACEMENT]["asset"] == old_p[PLACEMENT]["asset"],
              "no asset added; the placement keeps its asset")
        e = apply_doc["edit"]["after"]
        n = cur_p[PLACEMENT]
        check(max(abs(a - b) for a, b in zip(n["runtime_m"], e["runtime_m"])) < 1e-3 and abs(n["scale"] - e["scale"]) < 1e-5,
              f"published runtime transform = the Studio edit ({n['runtime_m']}, scale {n['scale']})")
    else:
        check(set(cur["assets"]) - set(old["assets"]) == {cur_p[PLACEMENT]["asset"]}, "exactly one asset added")
    check(all(cur["assets"].get(a) == r for a, r in old["assets"].items()),
          f"all {len(old['assets'])} prior asset records unchanged (old asset kept for other users and rollback)")
    for key in ("materials", "features", "collections"):
        check(old.get(key) == cur.get(key), f"{key} unchanged")
    record("index_diff", {"changed_placements": changed, "old": old_p[PLACEMENT], "new": cur_p[PLACEMENT],
                          "asset": cur["assets"][cur_p[PLACEMENT]["asset"]]})
    if os.environ.get("BOBBIN_EXPECT_ACK") == "1":
        ack = wait_ack(new, float(os.environ.get("BOBBIN_ACK_TIMEOUT", "180")))
        record("ack", {"ack": ack, "seconds_after_publish": time.time() - t})
        check(ack is not None and ack.get("state") == "active", f"running engine acknowledged {new[:12]}: {ack}")

elif PHASE == "rollback":
    light_scene()
    target = (WORK / "rollback_to.txt").read_text(encoding="utf-8").strip()
    check(target != before_active, f"rolling back {before_active[:12]} -> {target[:12]}")
    t = time.time()
    check(bpy.ops.bobbin.rollback("EXEC_DEFAULT", digest=target) == {"FINISHED"}, "rollback started")
    tasks.run_until_idle(600)
    check(active() == target, "parent revision active again")
    check((WORLD / "store" / "revisions" / before_active).is_file(), "the edited revision stays in the store (re-selectable)")
    if os.environ.get("BOBBIN_EXPECT_ACK") == "1":
        ack = wait_ack(target, float(os.environ.get("BOBBIN_ACK_TIMEOUT", "180")))
        record("rollback_ack", {"ack": ack, "seconds": time.time() - t})
        check(ack is not None and ack.get("state") == "active", f"running engine acknowledged the rollback: {ack}")
else:
    raise ValueError("unknown phase " + PHASE)
note(f"PASS: phase {PHASE}")
