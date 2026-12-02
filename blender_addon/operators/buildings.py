# SPDX-License-Identifier: GPL-3.0-or-later
"""Replace a generated building with an authored one, and undo it (V1.4 brief §27)."""
import json

import bpy

from .. import properties
from ..services import replacements as RP
from ..services.common import new_uuid
from ..services.identity import ASSET, PLACEMENT
from .railway import published_placements


def _generated(obj):
    return obj is not None and obj.type == "MESH" and obj.get(PLACEMENT) and \
        (obj.get("bobbin_record_id") or obj.get("osm_id") or obj.get(RP.REPLACED_BY))


def mark_reference(obj):
    """Show a replaced generated building as a modelling reference (wireframe, never published)."""
    obj.bobbin.role = "REFERENCE"
    obj.display_type = "WIRE"
    obj.hide_render = True


class BOBBIN_OT_building_replace(bpy.types.Operator):
    """Replace the active generated building (from geographic data or OSM) with the other selected objects - your
    finished building. The generated volume stays as a wireframe reference for modelling (never published); the
    replacement is linked to it; publishing removes the generated building (a delta tombstone, and full snapshots
    leave it out) and never publishes both"""
    bl_idname = "bobbin.building_replace"
    bl_label = "Replace Building"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        gen = context.active_object
        if not _generated(gen):
            self.report({"ERROR"}, "Make the generated building (from geographic data or OSM) the active object")
            return {"CANCELLED"}
        root = properties.world_dir(context)
        if not root:
            self.report({"ERROR"}, "Choose the world folder first")
            return {"CANCELLED"}
        reps = [o for o in context.selected_objects if o is not gen and o.type == "MESH" and o.bobbin.role == "NONE"]
        if not reps:
            self.report({"ERROR"}, "Also select your finished building (one or more mesh objects)")
            return {"CANCELLED"}
        pid = gen[PLACEMENT]
        for o in reps:
            if not o.get(PLACEMENT):
                o[PLACEMENT] = new_uuid()
            if o.data.get(ASSET) is None:
                o.data[ASSET] = new_uuid()
            o[RP.REPLACES] = pid
        by = sorted({o[PLACEMENT] for o in reps} | set(json.loads(gen.get(RP.REPLACED_BY, "[]"))))
        gen[RP.REPLACED_BY] = json.dumps(by)
        mark_reference(gen)
        doc = RP.add(RP.load(root), pid, gen.name, gen.get("bobbin_record_id") or gen.get("osm_id"), by)
        RP.save(root, doc)
        stones = context.scene.bobbin_world.deletions
        tomb = pid in published_placements(context) and not any(s.target == pid for s in stones)
        if tomb:
            s = stones.add()
            s.target, s.kind, s.label = pid, "placement", f"{gen.name} (replaced)"
        self.report({"INFO"}, f"{gen.name} replaced by {len(reps)} object(s); kept as a wireframe reference"
                              + ("; the next publish removes it" if tomb else ""))
        return {"FINISHED"}


class BOBBIN_OT_building_restore(bpy.types.Operator):
    """Undo Replace Building for the active generated building (or for the building an active replacement
    replaces): the generated building is published again; the replacement objects stay as ordinary objects"""
    bl_idname = "bobbin.building_restore"
    bl_label = "Restore Generated Building"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        root = properties.world_dir(context)
        a = context.active_object
        if a is None or not root:
            self.report({"ERROR"}, "Select a replaced generated building or its replacement")
            return {"CANCELLED"}
        pid = a.get(PLACEMENT) if a.get(RP.REPLACED_BY) else a.get(RP.REPLACES)
        doc = RP.load(root)
        if not pid or pid not in doc["replaced"]:
            self.report({"ERROR"}, f"{a.name} is not part of a building replacement")
            return {"CANCELLED"}
        RP.remove(doc, pid)
        RP.save(root, doc)
        gen = next((o for o in bpy.data.objects if o.get(PLACEMENT) == pid), None)
        if gen is not None:
            gen.bobbin.role = "NONE"
            gen.display_type = "TEXTURED"
            gen.hide_render = False
            if RP.REPLACED_BY in gen:
                del gen[RP.REPLACED_BY]
        for o in bpy.data.objects:
            if o.get(RP.REPLACES) == pid:
                del o[RP.REPLACES]
        stones = context.scene.bobbin_world.deletions
        for k in reversed(range(len(stones))):
            if stones[k].target == pid:
                stones.remove(k)
        self.report({"INFO"}, "generated building restored" + ("" if gen is not None else
                                                               " (load its chunk to see it)"))
        return {"FINISHED"}


classes = (BOBBIN_OT_building_replace, BOBBIN_OT_building_restore)
