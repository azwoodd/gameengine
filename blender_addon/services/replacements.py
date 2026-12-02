# SPDX-License-Identifier: GPL-3.0-or-later
"""Authored building replacements (V1.4 brief §27). Generated geographic buildings stay in the scene as modelling
references while the user builds the finished building; the two are associated, and only one is ever published.

The world keeps a registry in source/worldbuilder/replacements.json:
  {"version": 1, "replaced": {<generated placement id>: {"name", "record", "by": [<replacement placement ids>]}}}
- full snapshots leave registered generated placements out of the base manifest;
- a delta removes an already-published generated placement with an ordinary tombstone;
- loading a chunk shows a replaced building as a wireframe REFERENCE (never published);
- publishing refuses when a replaced building would be published together with its replacement.
"""
from pathlib import Path

from .common import read_json, write_json

REPLACED_BY = "bobbin_replaced_by"    # on the generated object: JSON list of replacement placement ids
REPLACES = "bobbin_replaces"          # on each replacement object: the generated placement id


def path(world_dir):
    return Path(world_dir) / "source" / "worldbuilder" / "replacements.json"


def load(world_dir):
    doc = read_json(path(world_dir), None) if world_dir else None
    if not isinstance(doc, dict) or not isinstance(doc.get("replaced"), dict):
        doc = {"version": 1, "replaced": {}}
    return doc


def save(world_dir, doc):
    p = path(world_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_json(p, doc)


def add(doc, generated_pid, name, record, by):
    doc["replaced"][generated_pid] = {"name": name, "record": record, "by": sorted(set(by))}
    return doc


def remove(doc, generated_pid):
    return doc["replaced"].pop(generated_pid, None)


def excluded(doc):
    """Generated placement ids that must not be published (a full snapshot leaves them out of the base)."""
    return set(doc.get("replaced", {}))


def conflicts(doc, published_pids):
    """Problems: a replaced generated building that would be published (alongside its replacement)."""
    out = []
    for pid, entry in sorted(doc.get("replaced", {}).items()):
        if pid in published_pids:
            out.append(f"{entry.get('name') or pid[:8]}: this generated building was replaced by an authored "
                       "building but is a normal object again, so both would be published - make it a Reference "
                       "again, or use Restore Generated Building to undo the replacement")
    return out
