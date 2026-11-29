# SPDX-License-Identifier: GPL-3.0-or-later
"""Chunk generation (external geo_worker) and chunk loading."""
import bpy
from bpy.props import EnumProperty, IntProperty

from .. import properties
from ..services import paths, publish, scene as scenesvc, tasks
from ..services import world as worldinfo

OFFSETS = {"NORTH": (0, 1), "EAST": (1, 0), "SOUTH": (0, -1), "WEST": (-1, 0)}


def _start_generation(op, context, i, j):
    try:
        publish.start_generation(context, i, j)
    except (publish.PublishError, RuntimeError) as error:
        for p in getattr(error, "problems", [str(error)]):
            op.report({"ERROR"}, p)
        return {"CANCELLED"}
    op.report({"INFO"}, f"Generating chunk ({i}, {j}) in the background")
    return {"FINISHED"}


class BOBBIN_OT_generate_chunk(bpy.types.Operator):
    """Run geo_worker generate.py + assemble.py for chunk (I, J) in a background process (cancellable).
    A completed chunk is never overwritten: the worker's refusal is reported"""
    bl_idname = "bobbin.generate_chunk"
    bl_label = "Generate Chunk"
    i: IntProperty(name="I")
    j: IntProperty(name="J")

    def invoke(self, context, event):
        self.i, self.j = context.scene.bobbin_world.chunk_i, context.scene.bobbin_world.chunk_j
        return self.execute(context)

    def execute(self, context):
        return _start_generation(self, context, self.i, self.j)


class BOBBIN_OT_generate_adjacent(bpy.types.Operator):
    """Generate the chunk north/east/south/west of the selected chunk (+Y is north, +X east)"""
    bl_idname = "bobbin.generate_adjacent"
    bl_label = "Generate Adjacent Chunk"
    direction: EnumProperty(items=[(k, k.title(), "") for k in OFFSETS])

    def execute(self, context):
        s = context.scene.bobbin_world
        di, dj = OFFSETS[self.direction]
        return _start_generation(self, context, s.chunk_i + di, s.chunk_j + dj)


class BOBBIN_OT_load_chunk(bpy.types.Operator):
    """Import the chunk's GLBs as objects in a per-chunk collection with the manifest placements
    (shared assets become linked mesh data); runs in small steps so the UI stays responsive"""
    bl_idname = "bobbin.load_chunk"
    bl_label = "Load Chunk Into Scene"
    i: IntProperty(name="I")
    j: IntProperty(name="J")

    def invoke(self, context, event):
        self.i, self.j = context.scene.bobbin_world.chunk_i, context.scene.bobbin_world.chunk_j
        return self.execute(context)

    def execute(self, context):
        root = properties.world_dir(context)
        report, world = paths.world_report(root)
        if not report.ok:
            for m in report.lines():
                self.report({"ERROR"}, m)
            return {"CANCELLED"}
        scene, engine = context.scene, properties.engine_dir()
        i, j = self.i, self.j
        task = tasks.StepTask(f"Load chunk ({i}, {j})",
                              lambda t: scenesvc.load_chunk_steps(t, scene, root, world, i, j, engine))
        try:
            tasks.start(task)
        except RuntimeError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


classes = (BOBBIN_OT_generate_chunk, BOBBIN_OT_generate_adjacent, BOBBIN_OT_load_chunk)
