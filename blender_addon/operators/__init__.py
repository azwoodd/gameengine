# SPDX-License-Identifier: GPL-3.0-or-later
from . import (atlas, assets, authoring, buildings, character, chunk_manager, chunks, decals, geo, identity, infrastructure, interiors, material_browser, osm, prepare, project, project_area, railway,
               publish, road_engineering, roads, structures, terrain, texture_import, uv, studio_sync, studio_sessions)

classes = (*identity.classes, *project.classes, *chunks.classes, *assets.classes, *interiors.classes,
           *publish.classes, *authoring.classes, *character.classes, *roads.classes, *osm.classes,
           *prepare.classes, *uv.classes, *geo.classes, *terrain.classes, *material_browser.classes,
           *texture_import.classes, *atlas.classes,
           *chunk_manager.classes, *project_area.classes,
           *infrastructure.classes, *railway.classes,
           *structures.classes, *decals.classes, *buildings.classes, *studio_sync.classes, *studio_sessions.classes,
           *road_engineering.classes)
