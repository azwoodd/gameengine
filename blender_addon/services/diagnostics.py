# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene diagnostics: identity, scale, materials, world bounds, collections and the portal graph."""
from pathlib import Path

import bpy

from . import interiors as interior_records
from . import materials as matlib
from . import paths
from . import world as worldinfo
from .identity import ASSET, PLACEMENT, identity_error, local_editable, owners
from .scene import (DOOR_ID, FEATURE_ID, INTERIOR_ID, bobbin_collections, interior_features, is_placement_candidate,
                    mesh_material_problems, scale_problem)

LIMIT = 2_000_000_000


def run(context, engine_dir, world_dir):
    report = paths.Report()
    scene = context.scene
    names = set(matlib.library_names(engine_dir))
    objects = list(scene.objects)
    placements = [o for o in objects if is_placement_candidate(o)]
    missing = [o.name for o in placements if PLACEMENT not in o or ASSET not in o.data]
    if missing:
        report.error(f"{len(missing)} mesh object(s) without IDs (select them, Assign Missing IDs): "
                     + ", ".join(sorted(missing)[:8]) + (" ..." if len(missing) > 8 else ""))
    for obj in placements:
        if not local_editable(obj):
            report.error(f"{obj.name}: linked or library-override data; make it local before publishing")
            continue
        if PLACEMENT in obj and ASSET in obj.data:
            error = identity_error([obj])
            if error:
                report.error(error)
        problem = scale_problem(obj)
        if problem:
            report.error(problem)
        groups = bobbin_collections(obj)
        if len(groups) > 1:
            report.error(f"{obj.name}: in several world collections ({', '.join(c.name for c in groups)})")
    seen_meshes = set()
    for obj in placements:
        mesh = obj.data
        if mesh in seen_meshes or not local_editable(obj):
            continue
        seen_meshes.add(mesh)
        for problem in mesh_material_problems(mesh, names):
            report.error(problem)
        users = [o for o in placements if o.data == mesh]
        if len({tuple((m.type, m.name) for m in u.modifiers) for u in users}) > 1:
            report.warning(f"mesh {mesh.name}: users have different modifier stacks; only one stack is exported")
    for key, label in ((FEATURE_ID, "feature"), (DOOR_ID, "door"), (INTERIOR_ID, "interior")):
        for value, blocks in owners(bpy.data.objects, key).items():
            if len(blocks) > 1:
                report.error(f"{label} ID {value[:8]} is shared by {', '.join(b.name for b in blocks)} (copied "
                             "object): delete the copy's custom property '" + key + "' to give it a new ID")
    if world_dir:
        world = worldinfo.world_info(world_dir)
        bounds = worldinfo.world_bounds(world_dir, world) if world else None
        margin = float((world or {}).get("buffer_m", 0) or 0)
        if bounds is None:
            report.info("World extent unknown (no generated chunks or geo.json acquisition chunks): bounds not checked")
        for obj in objects:
            loc = obj.matrix_world.translation
            if max(abs(v) for v in loc) > LIMIT:
                report.error(f"{obj.name}: position outside the supported world (+-2e9 m)")
            elif bounds and is_placement_candidate(obj) and not (
                    bounds[0] - margin <= loc.x <= bounds[2] + margin and bounds[1] - margin <= loc.y <= bounds[3] + margin):
                report.warning(f"{obj.name}: at ({loc.x:.1f}, {loc.y:.1f}) outside the world bounds "
                               f"x {bounds[0]:.0f}..{bounds[2]:.0f}, y {bounds[1]:.0f}..{bounds[3]:.0f} (+{margin:.0f} m)")
    problems = []
    ints, doors = interior_features(scene, None, problems)
    for p in problems:
        report.error(p)
    if ints or doors:
        scene_ids = {o[PLACEMENT] for o in placements if isinstance(o.get(PLACEMENT), str)}
        for p in interior_records.validate(ints, doors, scene_ids):
            report.error(p)
        if not problems:
            report.info(f"Portal graph: {len(ints)} interior(s), {sum(len(i['rooms']) for i in ints)} rooms, "
                        f"{sum(len(i['portals']) for i in ints)} portals, {len(doors)} doors checked")
    for stone in scene.bobbin_world.deletions:
        report.info(f"pending deletion: {stone.kind} {stone.target[:8]} ({stone.label}) - published by the next delta")
    if report.ok:
        report.info(f"{len(placements)} placements, {len(seen_meshes)} assets checked: no blocking problems")
    return report


def write_text(report, name="WorldBuilder Diagnostics"):
    text = bpy.data.texts.get(name) or bpy.data.texts.new(name)
    text.clear()
    text.write("\n".join(report.lines()) + "\n")
    return text
