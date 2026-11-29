# SPDX-License-Identifier: GPL-3.0-or-later
"""Interior / portal / door feature records and portal-graph validation (pure Python, no bpy).

Records follow docs/ASSET_CONTRACT_V1.md section 2 and fixtures/golden/interior.json: rooms and portals are
expressed in the shell placement's local runtime frame (Y up); door hinges in the door placement's local
runtime frame."""
import math

from .common import basis, valid_uuid

OUTSIDE = "outside"


def local_runtime(point_local_authoring):
    """Shell/door-local authoring point (+Z up) to local runtime axes (+Y up, -Z north)."""
    return [round(v, 6) + 0.0 for v in basis(point_local_authoring)]


def bounds_of(points):
    lo = [min(p[i] for p in points) for i in range(3)]
    hi = [max(p[i] for p in points) for i in range(3)]
    return [[round(v, 6) + 0.0 for v in lo], [round(v, 6) + 0.0 for v in hi]]


def _planarity(polygon):
    """Largest distance (m) of a vertex from the plane through the first three."""
    if len(polygon) < 4:
        return 0.0
    a, b, c = polygon[0], polygon[1], polygon[2]
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
    length = math.sqrt(sum(x * x for x in n))
    if length < 1e-12:
        return float("inf")
    return max(abs(sum((p[i] - a[i]) * n[i] for i in range(3))) / length for p in polygon[3:])


def validate(interiors, doors, placements):
    """Validate the portal graph. interiors/doors: feature records; placements: set of placement UUIDs.
    Returns a list of problems (empty when valid)."""
    problems = []
    ids = {}

    def claim(key, what):
        if not valid_uuid(key):
            problems.append(f"{what} has an invalid UUID {key!r}")
        elif key in ids:
            problems.append(f"{what} reuses UUID {key} (already used by {ids[key]})")
        else:
            ids[key] = what

    door_ids = {d.get("id") for d in doors}
    portal_owner = {}
    for interior in interiors:
        name = f"interior {interior.get('id')}"
        claim(interior.get("id"), name)
        if interior.get("shell") not in placements:
            problems.append(f"{name}: shell placement {interior.get('shell')} is not a published/scene placement")
        rooms = interior.get("rooms", [])
        if len(rooms) < 2:
            problems.append(f"{name}: needs at least 2 rooms (has {len(rooms)}; schema minimum)")
        room_ids = set()
        for room in rooms:
            claim(room.get("id"), f"room {room.get('id')}")
            room_ids.add(room.get("id"))
            lo, hi = room.get("bounds", [[0, 0, 0], [0, 0, 0]])
            if not all(a < b for a, b in zip(lo, hi)):
                problems.append(f"room {room.get('id')}: bounds min must be below max on every axis")
        portals = interior.get("portals", [])
        if not portals:
            problems.append(f"{name}: needs at least 1 portal")
        for portal in portals:
            pname = f"portal {portal.get('id')}"
            claim(portal.get("id"), pname)
            portal_owner[portal.get("id")] = portal
            ends = {portal.get("a"), portal.get("b")}
            for end in (portal.get("a"), portal.get("b")):
                if end != OUTSIDE and end not in room_ids:
                    problems.append(f"{pname}: end {end!r} is not a room of {name} or 'outside'")
            if portal.get("a") == portal.get("b"):
                problems.append(f"{pname}: both ends are {portal.get('a')!r}")
            if ends == {OUTSIDE}:
                problems.append(f"{pname}: connects outside to outside")
            polygon = portal.get("polygon", [])
            if not 3 <= len(polygon) <= 16:
                problems.append(f"{pname}: polygon needs 3..16 vertices (has {len(polygon)})")
            elif _planarity(polygon) > 0.01:
                problems.append(f"{pname}: polygon is not planar (deviation {_planarity(polygon):.3f} m)")
            if portal.get("door") is not None and portal.get("door") not in door_ids:
                problems.append(f"{pname}: door {portal.get('door')} is not a door feature")
        reachable = {OUTSIDE}
        changed = True
        while changed:
            changed = False
            for portal in portals:
                a, b = portal.get("a"), portal.get("b")
                if portal.get("walk") or portal.get("see"):
                    if (a in reachable) != (b in reachable):
                        reachable |= {a, b}
                        changed = True
        for room in room_ids - reachable:
            problems.append(f"room {room}: not connected to outside through any portal")
    for door in doors:
        dname = f"door {door.get('id')}"
        claim(door.get("id"), dname)
        if door.get("placement") not in placements:
            problems.append(f"{dname}: placement {door.get('placement')} is not a placement")
        portal = door.get("portal")
        if portal is not None:
            if portal not in portal_owner:
                problems.append(f"{dname}: portal {portal} does not exist")
            elif portal_owner[portal].get("door") != door.get("id"):
                problems.append(f"{dname}: portal {portal} does not name this door (door-portal binding mismatch)")
        if not -180 <= door.get("open_deg", 0) <= 180:
            problems.append(f"{dname}: open_deg must be within [-180, 180]")
    for pid, portal in portal_owner.items():
        door = portal.get("door")
        if door is not None:
            match = next((d for d in doors if d.get("id") == door), None)
            if match is not None and match.get("portal") != pid:
                problems.append(f"portal {pid}: its door {door} is bound to portal {match.get('portal')}")
    return problems
