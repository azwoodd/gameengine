"""Window faces -> windows, each with one upright 0..1 UV square (so each window holds exactly one interior)."""
from collections import Counter
import zlib

from mathutils import Vector


def windows(faces, matrix):
    """Group bmesh faces: faces that touch (two corners within 1 mm) in one plane are one window, whether or not
    the mesh shares their vertices. Returns [(faces, world points per face, world normal)]."""
    normals = matrix.to_3x3().inverted_safe().transposed()
    info = []
    for face in faces:
        points = [matrix @ loop.vert.co for loop in face.loops]
        info.append((face, points, (normals @ face.normal).normalized(),
                     {tuple(round(c, 3) for c in p) for p in points}))
    corners = {}
    for index, (_, _, _, keys) in enumerate(info):
        for key in keys:
            corners.setdefault(key, []).append(index)
    parent = list(range(len(info)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for index, (_, points, normal, keys) in enumerate(info):
        shared = Counter(other for key in keys for other in corners[key] if other > index)
        for other, count in shared.items():
            if count >= 2 and normal.dot(info[other][2]) > 0.999 and abs((info[other][1][0] - points[0]).dot(normal)) < 1e-3:
                parent[root(other)] = root(index)
    groups = {}
    for index, item in enumerate(info):
        groups.setdefault(root(index), []).append(item)
    return [([i[0] for i in items], [i[1] for i in items], items[0][2]) for _, items in sorted(groups.items())]


def fit(window, layer):
    """Map the window's own rectangle to 0..1: u to the right seen from outside, v up."""
    faces, points, normal = window
    up = Vector((0, 0, 1)) - normal * normal.z
    if up.length < 0.1:                       # a skylight: "up" is north
        up = Vector((0, 1, 0)) - normal * normal.y
    up.normalize()
    right = up.cross(normal).normalized()
    us = [p.dot(right) for face in points for p in face]
    vs = [p.dot(up) for face in points for p in face]
    width, height = max(us) - min(us), max(vs) - min(vs)
    if width < 1e-5 or height < 1e-5:
        return
    for face, corners in zip(faces, points):
        for loop, p in zip(face.loops, corners):
            loop[layer].uv = ((p.dot(right) - min(us)) / width, (p.dot(up) - min(vs)) / height)


def mix(found, choices):
    """One choice per window: neighbours along a row get different ones, and the same selection always gets the same
    result (the starting point comes from where the first window is)."""
    centres = [sum((p for face in w[1] for p in face), Vector()) / sum(len(face) for face in w[1]) for w in found]
    order = sorted(range(len(found)), key=lambda i: (round(centres[i].z, 1), round(centres[i].x, 1), round(centres[i].y, 1)))
    start = centres[order[0]]
    offset = zlib.crc32(f"{start.x:.1f},{start.y:.1f},{start.z:.1f}".encode())
    out = [None] * len(found)
    for rank, index in enumerate(order):
        out[index] = choices[(offset + rank) % len(choices)]
    return out
