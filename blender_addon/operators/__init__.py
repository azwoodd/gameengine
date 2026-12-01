# SPDX-License-Identifier: GPL-3.0-or-later
from . import assets, authoring, character, chunks, geo, identity, interiors, osm, prepare, project, publish, roads, terrain, uv

classes = (*identity.classes, *project.classes, *chunks.classes, *assets.classes, *interiors.classes,
           *publish.classes, *authoring.classes, *character.classes, *roads.classes, *osm.classes,
           *prepare.classes, *uv.classes, *geo.classes, *terrain.classes)
