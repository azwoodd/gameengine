# SPDX-License-Identifier: GPL-3.0-or-later
"""3D Viewport > Sidebar > WorldBuilder panels. Drawing only reads cached file state (services/world.py)."""
import time
from pathlib import Path

import bpy

from .. import properties
from ..services import publish, publish_log, tasks
from ..services import world as worldinfo
from ..services.identity import ASSET, PLACEMENT


class _Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "WorldBuilder"


def _world(context):
    root = properties.world_dir(context)
    if not root or not (Path(root) / "world.json").is_file():
        return None, None
    try:
        return root, worldinfo.world_info(root)
    except (OSError, ValueError):
        return root, None


def _task_box(layout):
    task = tasks.current()
    if task is None:
        return
    box = layout.box()
    row = box.row()
    icon = {"running": "SORTTIME", "done": "CHECKMARK", "failed": "ERROR", "cancelled": "CANCEL"}.get(task.state, "INFO")
    row.label(text=f"{task.title}: {task.state}", icon=icon)
    if task.running:
        row.operator("bobbin.cancel_task", text="", icon="CANCEL")
        if task.progress is not None:
            if hasattr(box, "progress"):
                box.progress(factor=float(task.progress), text=f"{task.progress * 100:.0f}%")
            else:
                box.label(text=f"{task.progress * 100:.0f}%")
    if task.message:
        for line in task.message.splitlines()[-3:]:
            box.label(text=line[:120])


class BOBBIN_PT_project(_Base, bpy.types.Panel):
    bl_label = "Bobbin Mill"
    bl_idname = "BOBBIN_PT_project"

    def draw(self, context):
        layout = self.layout
        p = properties.prefs()
        col = layout.column(align=True)
        if isinstance(p, bpy.types.AddonPreferences):
            col.prop(p, "engine_dir")
            col.prop(p, "gis_python")
        else:
            col.label(text=f"Engine (BOBBIN_ENGINE_DIR): {p.engine_dir or 'not set'}")
        layout.prop(context.scene.bobbin_world, "world_dir")
        layout.operator("bobbin.select_studio_entity", icon="RESTRICT_SELECT_OFF")
        layout.operator("bobbin.apply_studio_edits", icon="ORIENTATION_GLOBAL")
        layout.operator("bobbin.open_studio_session", icon="BLENDER")
        layout.operator("bobbin.import_studio_preview", icon="IMPORT")
        layout.operator("bobbin.apply_studio_preview", icon="CHECKMARK")
        layout.operator("bobbin.source_status", icon="VIEWZOOM")
        layout.operator("bobbin.refresh_explorer_names", icon="FILE_REFRESH")
        from ..services import mcp_inbox
        layout.operator("bobbin.mcp_inbox", icon="LINKED" if mcp_inbox.state["on"] else "UNLINKED",
                        text="Engine MCP: accepting requests" if mcp_inbox.state["on"] else "Accept Engine MCP Requests",
                        depress=mcp_inbox.state["on"])
        from ..services import source_status
        st = source_status.last
        if st["revision"]:
            box = layout.box()
            box.label(text=f"{st['world']} @ {st['revision'][:12]}", icon="WORLD")
            for key, n in st["counts"].items():
                if n:
                    box.label(text=f"{n} {key}", icon="ERROR" if key == "other world" else "DOT")
            obj = context.active_object
            if obj is not None and obj.name in st["objects"]:
                box.label(text=f"{obj.name}: {st['objects'][obj.name]}")
        row = layout.row(align=True)
        row.operator("bobbin.check_project", icon="CHECKMARK")
        row.operator("bobbin.check_gis_python", text="GIS Python", icon="SCRIPT")
        row.operator("bobbin.install_gis_packages", text="", icon="IMPORT")
        row.operator("bobbin.refresh", text="", icon="FILE_REFRESH")
        _task_box(layout)


class BOBBIN_PT_author(_Base, bpy.types.Panel):
    """V1.2 Blender-first authoring: every button here has a working publish and runtime path."""
    bl_label = "Author"
    bl_parent_id = "BOBBIN_PT_project"

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.operator("bobbin.new_world", icon="FILE_NEW")
        col.operator("bobbin.create_test_world", icon="WORLD")
        play = layout.row()
        play.scale_y = 1.4
        play.enabled = not tasks.busy()
        play.operator("bobbin.publish_and_play", text="Publish & Play", icon="PLAY").scope = "ALL"
        layout.label(text="Real-world project (EA LiDAR + Overture, EPSG:27700):")
        from ..operators.project_area import draw_area
        draw_area(layout, context)
        row = layout.row(align=True)
        row.operator("bobbin.new_geo_project", icon="WORLD")
        row.operator("bobbin.acquire_geo", text="Acquire Data", icon="IMPORT")
        layout.label(text="Real-world data (OpenStreetMap export):")
        layout.operator("bobbin.osm_block", icon="WORLD_DATA")
        row = layout.row(align=True)
        row.operator("bobbin.import_osm", icon="IMPORT")
        row.operator("bobbin.roads_from_selected", text="Roads From Curves", icon="CURVE_PATH")
        layout.label(text="Roads (draw a curve along the road centre):")
        row = layout.row(align=True)
        row.operator("bobbin.road_from_curve", icon="CURVE_PATH")
        row.operator("bobbin.rebuild_roads", text="Rebuild All", icon="FILE_REFRESH")
        row = layout.row(align=True)
        row.operator("bobbin.audit_roads", icon="VIEWZOOM")
        row.operator("bobbin.ground_patch", text="Ground Layer", icon="MOD_FLUIDSIM")
        row.operator("bobbin.rebuild_ground_patches", text="", icon="FILE_REFRESH")
        row = layout.row(align=True)
        row.operator("bobbin.add_marking_range", text="Marking Range", icon="IPO_LINEAR")
        row.operator("bobbin.road_section", text="Cross-Section Change", icon="MOD_LENGTH")
        row.operator("bobbin.road_edge_curves", text="Edge Curves", icon="CURVE_BEZCURVE")
        row = layout.row(align=True)
        row.operator("bobbin.road_crossing", text="Crossing", icon="STRANDS")
        row.operator("bobbin.road_dropped_kerb", text="Dropped Kerb", icon="TRIA_DOWN_BAR")
        row.operator("bobbin.roundabout", text="Roundabout", icon="MESH_CIRCLE")
        row = layout.row(align=True)
        row.operator("bobbin.repair_alignment", icon="MOD_SMOOTH")
        row.operator("bobbin.restore_alignment", text="Restore", icon="LOOP_BACK")
        layout.operator("bobbin.conform_terrain", text="Conform Terrain (selected tiles)", icon="MOD_DISPLACE")
        layout.label(text="Gameplay features at the 3D cursor:")
        row = layout.row(align=True)
        row.operator("bobbin.create_spawn", text="Spawn", icon="EMPTY_SINGLE_ARROW")
        row.operator("bobbin.add_vehicle", text="Vehicle", icon="AUTO")
        row = layout.row(align=True)
        row.operator("bobbin.make_water", icon="MOD_OCEAN")
        row.operator("bobbin.add_water_exit", icon="EMPTY_SINGLE_ARROW")
        layout.label(text="Vehicles from your own models:")
        layout.operator("bobbin.create_vehicle_template", icon="AUTO")
        row = layout.row(align=True)
        row.operator("bobbin.set_vehicle_part", text="Set As Body").part = "BODY"
        row.operator("bobbin.set_vehicle_part", text="Set As Wheels").part = "WHEEL"
        layout.label(text="Player character (standard humanoid):")
        row = layout.row(align=True)
        row.operator("bobbin.create_humanoid_template", text="Humanoid", icon="ARMATURE_DATA")
        row.operator("bobbin.fit_rig_to_mesh", text="Fit Rig to Mesh", icon="MOD_ARMATURE")
        row.operator("bobbin.map_bone_names", text="Map Names", icon="SORTALPHA")
        row = layout.row(align=True)
        row.operator("bobbin.validate_humanoid", text="Validate", icon="CHECKMARK")
        row.operator("bobbin.publish_character", text="Publish Character", icon="EXPORT")
        obj = context.active_object
        if obj is None:
            return
        b = obj.bobbin
        if b.role == "WATER":
            box = layout.box()
            box.label(text=f"Water body: {obj.name}", icon="MOD_OCEAN")
            box.prop(b, "water_depth")
            exits = [c for c in obj.children if c.bobbin.role == "WATER_EXIT"]
            box.label(text=f"Surface Z {obj.matrix_world.translation.z:.2f} m, {len(exits)} exit(s)")
        elif b.role == "VEHICLE":
            box = layout.box()
            box.label(text=f"Vehicle: {obj.name}", icon="AUTO")
            box.prop(b, "vehicle_definition", text="Dynamics from" if any(
                c.bobbin.role == "VEHICLE_BODY" for c in obj.children_recursive) else "Definition")
            parts = {}
            for c in obj.children_recursive:
                parts[c.bobbin.role] = parts.get(c.bobbin.role, 0) + 1
            if parts.get("VEHICLE_BODY") or parts.get("VEHICLE_WHEEL"):
                box.prop(b, "vehicle_drive")
                box.label(text=f"Template: {parts.get('VEHICLE_BODY', 0)} body, {parts.get('VEHICLE_WHEEL', 0)} wheels, "
                               f"{parts.get('VEHICLE_SEAT', 0)} seat, {parts.get('VEHICLE_EXIT', 0)} exits")
            box.label(text="Heading: the empty's +Y axis (green arrow)")
        elif b.role in {"VEHICLE_BODY", "VEHICLE_WHEEL", "VEHICLE_SEAT", "VEHICLE_EXIT", "VEHICLE_COM"}:
            layout.label(text=f"{b.role.replace('_', ' ').title()} of {obj.parent.name if obj.parent else '?'}", icon="AUTO")
        elif obj.type == "ARMATURE":
            box = layout.box()
            box.label(text=f"Character rig: {obj.name}", icon="ARMATURE_DATA")
            box.prop(b, "animation_source")
            action = obj.animation_data.action if obj.animation_data else None
            if action is not None:
                row = box.row()
                row.label(text=f"Action: {action.name}" + ("  (clean-up on)" if action.get("bobbin_cleanup") and
                                                           '"enabled": true' in action["bobbin_cleanup"] else ""))
                row.operator("bobbin.motion_cleanup", text="", icon="MOD_SMOOTH")
        elif b.role == "WATER_EXIT":
            layout.label(text="Water exit: keep it on the bank at ground height", icon="INFO")


class BOBBIN_PT_identity(_Base, bpy.types.Panel):
    bl_label = "Identity"
    bl_parent_id = "BOBBIN_PT_project"

    def draw(self, context):
        layout = self.layout
        layout.label(text=f"Selected meshes: {sum(o.type == 'MESH' for o in context.selected_objects)}")
        layout.operator("bobbin.identify")
        layout.operator("bobbin.copied_placement")
        layout.operator("bobbin.make_unique")
        obj = context.active_object
        if obj is not None and obj.type == "MESH":
            layout.label(text=f"Placement: {str(obj.get(PLACEMENT, '-'))[:13]}")
            layout.label(text=f"Asset: {str(obj.data.get(ASSET, '-'))[:13]}")


class BOBBIN_PT_world(_Base, bpy.types.Panel):
    bl_label = "World"
    bl_parent_id = "BOBBIN_PT_project"

    def draw(self, context):
        layout = self.layout
        root, world = _world(context)
        if world is None:
            layout.label(text="Choose a world project folder (world.json)", icon="ERROR")
            return
        col = layout.column(align=True)
        col.label(text=f"CRS {world.get('crs')}  origin E {world.get('origin_e')} N {world.get('origin_n')}")
        col.label(text=f"H0 {world.get('h0')} m  chunk {world.get('chunk_m')} m  cell {world.get('cell_m')} m")
        col.label(text=f"World {str(world.get('id'))[:13]}")
        active = worldinfo.active(root)
        col.label(text=f"Active revision: {active[:16] if active != 'none' else 'none'}")
        ack = worldinfo.runtime_ack(root)
        if ack:
            when = time.strftime("%H:%M:%S", time.localtime(ack.get("mtime", 0)))
            col.label(text=f"Runtime ack: {str(ack.get('revision'))[:12]} {ack.get('state')} at {when}",
                      icon="CHECKMARK" if ack.get("revision") == active and ack.get("state") == "active" else "INFO")
            if ack.get("reason"):
                col.label(text=str(ack.get("reason"))[:100])
        else:
            col.label(text="Runtime ack: none")
        row = layout.row(align=True)
        if publish.engine_running():
            row.label(text="Engine running", icon="PLAY")
            row.operator("bobbin.stop_engine", icon="CANCEL")
        else:
            row.operator("bobbin.launch_engine", icon="PLAY")


STATE_ICONS = {"not_acquired": "BLANK1", "available": "RADIOBUT_OFF", "generating": "SORTTIME",
               "generated": "CHECKBOX_DEHLT", "loaded": "CHECKBOX_HLT", "modified": "GREASEPENCIL",
               "published": "WORLD", "failed": "ERROR", "locked": "LOCKED"}
GRID_MAX = 14


class BOBBIN_PT_chunks(_Base, bpy.types.Panel):
    bl_label = "Geo / Chunks"
    bl_parent_id = "BOBBIN_PT_project"

    def draw(self, context):
        from ..operators import chunk_manager as cmops
        from ..services import chunk_manager as CM
        from ..services import large_world as LW
        layout = self.layout
        root, world = _world(context)
        if world is None:
            layout.label(text="No world project", icon="ERROR")
            return
        s = context.scene.bobbin_world
        try:
            croot, cworld, geo, problems = cmops.world_context(context)
            rows, st, batch = cmops.manager_rows(context, croot, cworld, geo, detailed=False)
        except (ValueError, OSError) as error:   # e.g. an unreadable overrides.json: show it, keep the panel
            layout.label(text=str(error)[:120], icon="ERROR")
            layout.operator("bobbin.repair_text_encoding", icon="TOOL_SETTINGS")
            return
        listing = worldinfo.chunks(root)
        if any(c.get("error") for c in listing):
            for c in listing:
                if c.get("error"):
                    layout.label(text=f"c_{c['i']}_{c['j']}: {c['error'][:100]}", icon="ERROR")
            layout.operator("bobbin.repair_text_encoding", icon="TOOL_SETTINGS")
        sel = set(cmops.selection(context))
        keys = set(rows) | sel
        box = layout.box()
        if not keys:
            box.label(text="No acquired or generated chunks yet (Acquire Geographic Data)")
        else:
            i0, i1 = min(k[0] for k in keys), max(k[0] for k in keys)
            j0, j1 = min(k[1] for k in keys), max(k[1] for k in keys)
            if i1 - i0 >= GRID_MAX or j1 - j0 >= GRID_MAX:   # large worlds: centre the grid on the selected chunk
                ci, cj = s.chunk_i, s.chunk_j
                i0, i1 = ci - GRID_MAX // 2, ci + GRID_MAX // 2 - 1
                j0, j1 = cj - GRID_MAX // 2, cj + GRID_MAX // 2 - 1
                box.label(text=f"Showing I {i0}..{i1}, J {j0}..{j1} around the selected chunk", icon="INFO")
            for j in range(j1, j0 - 1, -1):          # north at the top
                row = box.row(align=True)
                row.label(text=f"{j:>3}")
                for i in range(i0, i1 + 1):
                    r = rows.get((i, j))
                    icon = STATE_ICONS[r["primary"]] if r else "BLANK1"
                    op = row.operator("bobbin.chunk_pick", text="", icon=icon, depress=(i, j) in sel)
                    op.i, op.j = i, j
            box.label(text="Shift-click adds to the selection. North is up, east is right.")
        legend = layout.column(align=True)
        legend.scale_y = 0.8
        for k in ("available", "generated", "loaded", "modified", "published", "failed"):
            n = sum(1 for r in rows.values() if r["primary"] == k)
            if n:
                legend.label(text=f"{CM.STATE_LABELS[k]}: {n}", icon=STATE_ICONS[k])
        for key in sorted(sel, key=lambda k: (k[1], k[0]))[:4]:
            r = rows.get(key)
            flags = ", ".join(CM.STATE_LABELS[f] for f in CM.STATES if r and f in r["flags"]) or "Not acquired"
            extra = f"  {r['mode']}, {r['placements']} placements" if r and r.get("mode") else ""
            layout.label(text=f"c_{key[0]}_{key[1]}: {flags}{extra}")
            if r and r.get("error"):
                layout.label(text=str(r["error"])[:110], icon="ERROR")
        if len(sel) > 4:
            layout.label(text=f"... {len(sel)} chunks selected")

        col = layout.column(align=True)
        row = col.row(align=True)
        row.prop(s, "range_i0")
        row.prop(s, "range_j0")
        row = col.row(align=True)
        row.prop(s, "range_i1")
        row.prop(s, "range_j1")
        row = col.row(align=True)
        row.operator("bobbin.chunk_select", text="Rectangle").what = "RECT"
        row.operator("bobbin.chunk_select", text="Missing").what = "MISSING"
        row.operator("bobbin.chunk_select", text="Loaded").what = "LOADED"
        row.operator("bobbin.chunk_select", text="", icon="X").what = "NONE"

        busy = tasks.busy()
        gen = layout.box()
        gen.label(text="Generate", icon="WORLD")
        gen.prop(s, "generation_mode")
        row = gen.row(align=True)
        row.enabled = not busy
        row.operator("bobbin.batch_generate", text="Selected").target = "SELECTION"
        row.operator("bobbin.batch_generate", text="All Missing").target = "MISSING"
        op = gen.operator("bobbin.batch_generate", text="Regenerate Selected...", icon="FILE_REFRESH")
        op.target, op.regenerate = "SELECTION", True
        text = LW.batch_status_text(batch)
        if text:
            gen.label(text=text, icon="SORTTIME" if batch.get("status") == "running" else "INFO")
        current = tasks.current()
        row = gen.row(align=True)
        if isinstance(current, LW.BatchTask) and current.running:
            row.operator("bobbin.batch_control", text="Pause", icon="PAUSE").action = "PAUSE"
            row.operator("bobbin.batch_control", text="Cancel", icon="CANCEL").action = "CANCEL"
        elif batch:
            if CM.resumable(batch):
                row.operator("bobbin.batch_control", text="Resume", icon="PLAY").action = "RESUME"
            if batch.get("failed"):
                row.operator("bobbin.batch_control", text="Retry Failed", icon="FILE_REFRESH").action = "RETRY"
            row.operator("bobbin.batch_control", text="Discard", icon="X").action = "DISCARD"
        if any(c["status"] == "complete" for c in listing):
            sizes = LW.chunk_disk_sizes(root, [(c["i"], c["j"]) for c in listing if c["status"] == "complete"][:8])
            missing = len(CM.missing(rows))
            if missing:
                sec, nb = CM.estimate(missing, (batch or {}).get("timings"), sizes)
                gen.label(text=f"{missing} missing chunk(s): {CM.describe_estimate(sec, nb)}")

        load = layout.box()
        load.label(text="Scene", icon="SCENE_DATA")
        row = load.row(align=True)
        row.enabled = not busy
        row.operator("bobbin.chunks_load", icon="IMPORT")
        row.operator("bobbin.chunks_unload", icon="EXPORT")
        row = load.row(align=True)
        row.enabled = not busy
        row.operator("bobbin.load_overview", icon="VIEW_ORTHO")
        row.prop(s, "overview_step", text="Grid m")
        row = load.row(align=True)
        row.enabled = not busy
        row.operator("bobbin.load_references", icon="CURVE_PATH")
        row.operator("bobbin.check_chunk_edits", icon="VIEWZOOM")
        cats = sorted({o.get("bobbin_reference_category") for o in bpy.data.objects
                       if o.get("bobbin_reference_category")})
        if cats:
            grid = load.grid_flow(columns=2, align=True)
            for cat in cats:
                visible = any(not o.hide_viewport for o in bpy.data.objects
                              if o.get("bobbin_reference_category") == cat)
                op = grid.operator("bobbin.reference_visibility", text=cat.replace("_", " "),
                                   icon="HIDE_OFF" if visible else "HIDE_ON", depress=visible)
                op.category, op.visible = cat, not visible
        if st["parked"]:
            load.label(text=f"{len(st['parked'])} chunk(s) parked with unpublished edits (Load to continue)",
                       icon="GREASEPENCIL")
        if st["modified"] - st["parked"]:
            load.label(text=f"{len(st['modified'] - st['parked'])} loaded chunk(s) with unpublished edits",
                       icon="GREASEPENCIL")

        exp = layout.box()
        exp.label(text="Expand World (adds the I/J rectangle above)", icon="FULLSCREEN_ENTER")
        exp.operator("bobbin.expand_world", icon="ADD")

        sub = layout.column(align=True)
        sub.enabled = not busy
        row = sub.row(align=True)
        row.prop(s, "chunk_i")
        row.prop(s, "chunk_j")
        sub.operator("bobbin.generate_chunk", icon="WORLD")
        row = sub.row(align=True)
        for d, icon in (("NORTH", "TRIA_UP"), ("EAST", "TRIA_RIGHT"), ("SOUTH", "TRIA_DOWN"), ("WEST", "TRIA_LEFT")):
            row.operator("bobbin.generate_adjacent", text=d[0], icon=icon).direction = d
        sub.operator("bobbin.load_chunk", icon="IMPORT")


class BOBBIN_PT_assets(_Base, bpy.types.Panel):
    bl_label = "Assets / Collections"
    bl_parent_id = "BOBBIN_PT_project"

    def draw(self, context):
        layout = self.layout
        layout.operator("bobbin.mark_asset", icon="ASSET_MANAGER")
        layout.operator("bobbin.mark_world_collection", icon="OUTLINER_COLLECTION")
        # V1.3: imported models (a root Empty with many meshes) are prepared and given collision as a whole.
        box = layout.box()
        box.label(text="Imported model", icon="IMPORT")
        row = box.row(align=True)
        row.operator("bobbin.prepare_imported", text="Inspect", icon="VIEWZOOM").inspect_only = True
        row.operator("bobbin.prepare_imported", text="Prepare", icon="CHECKMARK").inspect_only = False
        row = box.row(align=True)
        row.operator_menu_enum("bobbin.set_collision", "mode", text="Collision for All", icon="MOD_PHYSICS")
        row.operator("bobbin.show_collision", text="", icon="SHADING_SOLID").off = False
        row.operator("bobbin.show_collision", text="", icon="MATERIAL").off = True
        selected = [o for o in context.selected_objects]
        if selected:
            from ..operators.prepare import hierarchy, world_meshes
            meshes = world_meshes(hierarchy(context))
            counts = {}
            for m in meshes:
                counts[m.data.bobbin.collision] = counts.get(m.data.bobbin.collision, 0) + 1
            box.label(text=f"{len(meshes)} mesh(es) under the selection: " +
                           (", ".join(f"{n} {k}" for k, n in sorted(counts.items())) or "none"))
        from ..operators.prepare import BOBBIN_OT_prepare_imported as _prep
        if _prep.last is not None:
            for line in _prep.last.text().splitlines()[:8]:
                box.label(text=line[:90])
        obj = context.active_object
        if obj is not None and obj.type == "MESH" and obj.bobbin.role == "NONE":
            box = layout.box()
            box.label(text=f"Asset (mesh {obj.data.name}, shared by {obj.data.users} users)")
            a = obj.data.bobbin
            box.prop(a, "collision")
            box.prop(a, "cast_shadow")
            box.prop(a, "streaming")
            row = box.row()
            row.prop(a, "lod_enabled")
            sub = row.row()
            sub.enabled = a.lod_enabled
            sub.prop(a, "lod_ratios", text="")
            sub = box.row()
            sub.enabled = a.lod_enabled
            sub.prop(a, "lod_max_error")
            mat = obj.active_material
            box.label(text="Material slot mapping")
            for k, slot in enumerate(obj.material_slots):
                m = slot.material
                lib = (m.bobbin.library or "(name match / custom PBR)") if m else "EMPTY"
                box.label(text=f"{k}: {m.name if m else '-'} -> {lib}")
            if mat is not None:
                box.prop(mat.bobbin, "library")
                if not mat.bobbin.library:
                    box.prop(mat.bobbin, "surface")
                    box.prop(mat.bobbin, "alpha")
                box.prop(mat.bobbin, "tile_size")
        layout.operator("bobbin.assign_library_material", icon="MATERIAL")
        layout.operator("bobbin.refresh_library_previews", icon="TEXTURE")
        layout.operator("bobbin.fit_uvs", icon="UV")
        layout.operator("bobbin.paint_terrain_layers", icon="BRUSH_DATA")
        row = layout.row(align=True)
        row.operator("bobbin.building_replace", icon="HOME")
        row.operator("bobbin.building_restore", text="Restore", icon="LOOP_BACK")
        row = layout.row(align=True)
        row.operator("bobbin.decal", icon="IMAGE_PLANE")
        row.operator("bobbin.decal_reproject", text="Re-project", icon="FILE_REFRESH")
        layout.operator("bobbin.validate_materials", icon="CHECKMARK")
        layout.operator("bobbin.delete_from_world", icon="TRASH")
        n = len(context.scene.bobbin_world.deletions)
        if n:
            layout.label(text=f"{n} pending deletion(s), published by the next delta", icon="INFO")


class BOBBIN_PT_material_browser(_Base, bpy.types.Panel):
    bl_label = "Material Browser"
    bl_parent_id = "BOBBIN_PT_project"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        from ..operators.material_browser import BOBBIN_OT_check_textures, browser_entries
        layout = self.layout
        b = context.window_manager.bobbin_browser
        layout.prop(b, "source", expand=True)
        row = layout.row(align=True)
        row.prop(b, "category", text="")
        row.prop(b, "search", text="", icon="VIEWZOOM")
        if b.source == "USER":
            row = layout.row(align=True)
            row.operator("bobbin.browser_rescan", icon="FILE_REFRESH")
            row.operator("bobbin.import_pbr_folder", icon="FILE_FOLDER")
            if not properties.prefs().texture_libraries:
                layout.label(text="Add your texture folders in the add-on preferences", icon="INFO")
        layout.template_icon_view(b, "choice", show_labels=True, scale=6.0, scale_popup=5.0)
        entry = next((e for e in browser_entries(context) if e["id"] == b.choice), None)
        if entry is not None:
            box = layout.box()
            box.label(text=entry["name"], icon="MATERIAL")
            details = [entry.get("provider", "")]
            if entry.get("tile_m"):
                details.append(f"{entry['tile_m']} m repeat")
            if entry.get("max_size"):
                details.append(f"max {entry['max_size']} px")
            if entry.get("licence"):
                details.append(entry["licence"])
            box.label(text=" | ".join(d for d in details if d)[:100])
            if entry.get("use"):
                box.label(text=entry["use"][:100])
        row = layout.row(align=True)
        row.operator("bobbin.browser_assign", icon="CHECKMARK")
        row.operator("bobbin.replace_material", icon="FILE_REFRESH")
        mat = context.object.active_material if context.object else None
        if mat is not None:
            box = layout.box()
            box.label(text=f"Active: {mat.name} ({mat.users} user(s))", icon="SHADING_TEXTURE")
            if not mat.bobbin.library:
                box.prop(mat.bobbin, "max_size")
            box.prop(mat.bobbin, "tile_size")
            box.operator("bobbin.material_variation", icon="DUPLICATE")
            col = box.column(align=True)
            col.label(text="Surface variation (world space, in the engine)")
            row = col.row(align=True)
            row.prop(mat.bobbin, "var_macro", text="Macro")
            row.prop(mat.bobbin, "var_wear", text="Wear")
            row = col.row(align=True)
            row.prop(mat.bobbin, "var_damp", text="Damp")
            row.prop(mat.bobbin, "var_detail", text="Detail")
            row = col.row(align=True)
            row.prop(mat.bobbin, "var_scale", text="Patch m")
            row.prop(mat.bobbin, "var_seed")
            col = box.column(align=True)                           # V1.5 native Window material
            col.prop(mat.bobbin, "window")
            if mat.bobbin.window:
                col.prop(mat.bobbin, "window_picture")
                col.prop(mat.bobbin, "window_mapping")
                if mat.bobbin.window_picture:
                    col.prop(mat.bobbin, "window_projection")
                    row = col.row(align=True)
                    row.prop(mat.bobbin, "window_columns", text="Across")
                    row.prop(mat.bobbin, "window_rows", text="Down")
                    col.prop(mat.bobbin, "window_curve")
                else:
                    col.prop(mat.bobbin, "window_type")
                    row = col.row(align=True)
                    row.prop(mat.bobbin, "window_width", text="W")
                    row.prop(mat.bobbin, "window_height", text="H")
                    row.prop(mat.bobbin, "window_depth", text="D")
                row = col.row(align=True)
                row.prop(mat.bobbin, "window_lit")
                row.prop(mat.bobbin, "window_seed")
        layout.operator("bobbin.assign_window_material", icon="MOD_LATTICE")
        row = layout.row(align=True)
        row.operator("bobbin.merge_duplicate_materials", icon="AUTOMERGE_ON")
        row.operator("bobbin.check_textures", icon="VIEWZOOM")
        for level, message in BOBBIN_OT_check_textures.last[:8]:
            layout.label(text=message[:110], icon="ERROR" if level == "ERROR" else "INFO")


class BOBBIN_PT_interiors(_Base, bpy.types.Panel):
    bl_label = "Interiors"
    bl_parent_id = "BOBBIN_PT_project"

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.operator("bobbin.create_room", icon="CUBE")
        col.operator("bobbin.create_portal", icon="MESH_PLANE")
        col.operator("bobbin.make_door", icon="MOD_ARRAY")
        col.operator("bobbin.create_spawn", icon="EMPTY_SINGLE_ARROW")
        obj = context.active_object
        if obj is not None:
            b = obj.bobbin
            box = layout.box()
            box.prop(b, "role")
            if b.role in {"ROOM", "PORTAL"}:
                box.prop(b, "interior_shell")
            if b.role == "PORTAL":
                for side in ("a", "b"):
                    row = box.row(align=True)
                    row.prop(b, f"{side}_outside")
                    sub = row.row()
                    sub.enabled = not getattr(b, f"{side}_outside")
                    sub.prop(b, f"room_{side}", text="")
                row = box.row()
                row.prop(b, "see")
                row.prop(b, "walk")
            if obj.type == "MESH" and b.role == "NONE":
                box.prop(b, "is_door")
                if b.is_door:
                    box.prop(b, "hinge")
                    box.prop(b, "door_portal")
                    box.prop(b, "open_deg")
                    box.prop(b, "door_open")
        row = layout.row(align=True)
        row.operator("bobbin.validate_interiors", icon="CHECKMARK")
        row.operator("bobbin.export_interiors", icon="EXPORT")


class BOBBIN_PT_publish(_Base, bpy.types.Panel):
    bl_label = "Publish"
    bl_parent_id = "BOBBIN_PT_project"

    def draw(self, context):
        layout = self.layout
        s = context.scene.bobbin_world
        layout.prop(s, "publish_mode")
        layout.prop(s, "publish_collection")
        layout.prop(s, "wait_for_ack")
        col = layout.column(align=True)
        col.enabled = not tasks.busy()
        col.operator("bobbin.publish", text="Publish Collection", icon="OUTLINER_COLLECTION").scope = "COLLECTION"
        op = col.operator("bobbin.publish", text="Publish Selected (Delta)", icon="RESTRICT_SELECT_OFF")
        op.scope, op.mode = "SELECTED", "DELTA"
        col.operator("bobbin.publish", text="Publish All", icon="EXPORT").scope = "ALL"
        col.operator("bobbin.publish_and_play", text="Publish & Play", icon="PLAY").scope = "ALL"
        last = publish.last
        if last["status"]:
            box = layout.box()
            box.label(text=f"Status: {last['status']}", icon={"active": "CHECKMARK", "failed": "ERROR",
                                                                  "rejected": "ERROR", "cancelled": "CANCEL"}.get(last["status"], "INFO"))
            # V1.3: the whole message, wrapped to the panel width (V1.2 cut it at 280 characters).
            width = max(30, int(context.region.width / 7.5)) if context.region else 60
            entry = last.get("entry") or {}
            text = last["message"]
            if entry.get("problems"):
                text += "\n" + "\n".join("- " + p for p in entry["problems"])
            col = box.column(align=True)
            for line in publish_log.wrap_lines(text, width):
                col.label(text=line)
            if last["summary"]:
                box.label(text=", ".join(f"{k} {v}" for k, v in last["summary"].items())[:120])
            if entry.get("stages"):
                box.label(text="Stages (s): " + ", ".join(f"{k} {v}" for k, v in entry["stages"].items()), icon="TIME")
            if last.get("objects"):
                shown = ", ".join(last["objects"][:4]) + (f" +{len(last['objects']) - 4}" if len(last["objects"]) > 4 else "")
                box.label(text=f"Concerns: {shown}", icon="OBJECT_DATA")
            row = box.row(align=True)
            if last.get("objects"):
                row.operator("bobbin.select_affected", icon="RESTRICT_SELECT_OFF")
            if entry:
                row.operator("bobbin.copy_publish_report", icon="COPYDOWN")
            row.operator("bobbin.open_publish_log", text="Log", icon="FILE_FOLDER")
        for task in tasks.watchers():
            layout.label(text=f"{task.title}: {task.message}", icon="SORTTIME")


class BOBBIN_PT_revisions(_Base, bpy.types.Panel):
    bl_label = "Revisions"
    bl_parent_id = "BOBBIN_PT_project"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        root, world = _world(context)
        if world is None:
            layout.label(text="No world project", icon="ERROR")
            return
        s = context.scene.bobbin_world
        layout.prop(s, "show_all_revisions")
        revisions = worldinfo.all_revisions(root) if s.show_all_revisions else worldinfo.chain(root, 50)
        active = worldinfo.active(root)
        if not revisions:
            layout.label(text="No revisions in the store")
        for rev in revisions[:50]:
            box = layout.box()
            row = box.row()
            row.label(text=f"{rev['digest'][:16]}{'  (active)' if rev['digest'] == active else ''}",
                      icon="CHECKMARK" if rev["digest"] == active else "DOT")
            if rev["digest"] != active:
                row.operator("bobbin.rollback", text="Roll back", icon="LOOP_BACK").digest = rev["digest"]
            if rev.get("missing"):
                box.label(text="index missing or unreadable", icon="ERROR")
                continue
            box.label(text=f"v{rev['version']}  {rev['time_text']}  parent {str(rev['parent'])[:12]}")
            box.label(text=f"{rev['assets']} assets, {rev['materials']} materials, {rev['placements']} placements, "
                           f"{rev['collections']} collections")


class BOBBIN_PT_diagnostics(_Base, bpy.types.Panel):
    bl_label = "Diagnostics"
    bl_parent_id = "BOBBIN_PT_project"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        from ..operators.publish import BOBBIN_OT_diagnostics
        layout = self.layout
        layout.operator("bobbin.diagnostics", icon="VIEWZOOM")
        for level, message in BOBBIN_OT_diagnostics.last[:12]:
            layout.label(text=message[:110], icon={"ERROR": "ERROR", "WARNING": "ERROR"}.get(level, "INFO"))
        if len(BOBBIN_OT_diagnostics.last) > 12:
            layout.label(text="... see the 'WorldBuilder Diagnostics' text")


class BOBBIN_PT_not_v1(_Base, bpy.types.Panel):
    bl_label = "Not available in V1"
    bl_parent_id = "BOBBIN_PT_project"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column(align=True)
        for text in ("Terrain sculpting: use Blender's own sculpt tools (Conform and Paint Terrain Layers handle roads and materials)",
                     "Railway curve tools: not available yet (roads: Road From Curve)",
                     "Navigation meshes: not available (traffic lanes come from roads)", "DDS profile/bake controls: not available in V1",
                     "Collision/LOD preview overlays: not available in V1", "Engine spawn-at-cursor: not available in V1",
                     "Chunk lock/unlock editing (use source/overrides.json): not available in V1"):
            col.label(text=text, icon="INFO")


from ..operators import atlas as _atlas, infrastructure as _infrastructure, texture_import as _texture_import  # noqa: E402

classes = (BOBBIN_PT_project, BOBBIN_PT_author, BOBBIN_PT_identity, BOBBIN_PT_world, BOBBIN_PT_chunks, BOBBIN_PT_assets,
           BOBBIN_PT_material_browser, *_texture_import.panel_classes, *_atlas.panel_classes, *_infrastructure.panel_classes, BOBBIN_PT_interiors, BOBBIN_PT_publish, BOBBIN_PT_revisions, BOBBIN_PT_diagnostics, BOBBIN_PT_not_v1)
