# SPDX-License-Identifier: GPL-3.0-or-later
"""Bobbin Mill WorldBuilder: Blender-first world authoring and publishing for the Bobbin Mill engine."""
import bpy

from . import operators, panels, properties
from .services import tasks
from .services.identity import ASSET, PLACEMENT, identity_error, local_editable, owners, valid_id  # noqa: F401 (starter API)

classes = (*operators.classes, *panels.classes)


def register():
    properties.register()
    for cls in classes:
        bpy.utils.register_class(cls)
    operators.material_browser.register_props()
    operators.texture_import.register_props()
    operators.atlas.register_props()
    operators.project_area.register_props()
    operators.infrastructure.register_props()
    from .services import auto_identity
    auto_identity.register()


def unregister():
    from .services import mcp_inbox
    mcp_inbox.enable(False)
    tasks.shutdown()
    from .services import publish
    publish.stop_engine()
    from .services import auto_identity
    auto_identity.unregister()
    operators.infrastructure.unregister_props()
    operators.project_area.unregister_props()
    operators.atlas.unregister_props()
    operators.texture_import.unregister_props()
    operators.material_browser.unregister_props()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    properties.unregister()
