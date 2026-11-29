# SPDX-License-Identifier: GPL-3.0-or-later
"""Starter v0.2 identity system (unchanged behaviour): asset UUIDs on Mesh datablocks, placement UUIDs on
Objects. The custom-property keys below are part of the world format and must never change."""
import uuid
import bpy

PLACEMENT = "bobbin_placement_id"
ASSET = "bobbin_asset_id"


def owners(blocks, field):
    result = {}
    for block in blocks:
        value = block.get(field)
        if isinstance(value, str):
            result.setdefault(value, []).append(block)
    return result


def local_editable(obj):
    return (obj.type == "MESH" and obj.library is None and obj.data.library is None
            and obj.override_library is None and obj.data.override_library is None)


def valid_id(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def identity_error(objects):
    placements = owners(bpy.data.objects, PLACEMENT)
    assets = owners(bpy.data.meshes, ASSET)
    for obj in objects:
        if not local_editable(obj):
            return "Use local editable mesh data; create a local copy of linked or overridden data first."
        for block, field in ((obj, PLACEMENT), (obj.data, ASSET)):
            if field in block and not valid_id(block[field]):
                return f"{block.name}: invalid {field}. Repair the custom property before publishing."
        placement = obj.get(PLACEMENT)
        asset = obj.data.get(ASSET)
        if placement in assets or asset in placements:
            return f"{obj.name}: asset and placement UUIDs must be distinct."
        if len(placements.get(placement, [])) > 1:
            return f"{obj.name}: select just the copied object and use Identify Copied Placement."
        if len(assets.get(asset, [])) > 1:
            return f"{obj.data.name}: distinct meshes share an asset ID. Select the variant and use Make Unique."
    return None
