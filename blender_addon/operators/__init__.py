# SPDX-License-Identifier: GPL-3.0-or-later
from . import assets, authoring, chunks, identity, interiors, project, publish

classes = (*identity.classes, *project.classes, *chunks.classes, *assets.classes, *interiors.classes,
           *publish.classes, *authoring.classes)
