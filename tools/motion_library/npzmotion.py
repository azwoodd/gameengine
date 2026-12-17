"""Reads the .npz motion that blender_dump.py writes from an FBX file into the same (Skeleton, rot, pos, rest, fps,
units_to_m) that asfamc.load returns, so bvh.convert does the rest. Leaf bones get an end joint at their tail
(named <bone>_end), as BVH end sites; the end joint turns with its bone. A leaf named ...Nub (3ds Max's end
marker) already is the end site, and its tail points anywhere, so it gets none.
"""
import numpy as np

import bvh


def load(path):
    with np.load(path, allow_pickle=False) as z:
        names = [str(n) for n in z["names"]]
        parents = [int(p) for p in z["parents"]]
        rest, rot, pos = z["rest"].astype(float), z["rot"].astype(float), z["pos"].astype(float)
        tail_rest, tail, fps = z["tail_rest"].astype(float), z["tail"].astype(float), float(z["fps"])
    J = len(names)
    if not (rest.shape == (J, 3) and rot.shape[1:] == (J, 3, 3) and pos.shape == rot.shape[:2] + (3,)
            and len(rot) >= 2 and np.isfinite(rot).all() and np.isfinite(pos).all() and fps > 0):
        raise bvh.BvhError("malformed motion dump")
    if any(p >= i for i, p in enumerate(parents)) or sum(p < 0 for p in parents) != 1:
        raise bvh.BvhError("bones are not listed parents first under one root")
    sk = bvh.Skeleton()
    for i, (n, p) in enumerate(zip(names, parents)):
        sk.add(n, p)
        sk.offsets[i] = rest[i] - (rest[p] if p >= 0 else 0)
    has_child = {p for p in parents if p >= 0}
    leaves = [i for i in range(J) if i not in has_child and not names[i].lower().endswith("nub")]
    rest_all, rot_all, pos_all = [rest], [rot], [pos]
    for i in leaves:
        e = sk.add(names[i] + "_end", i, end=True)
        sk.offsets[e] = tail_rest[i] - rest[i]
        rest_all.append(tail_rest[i][None])
        rot_all.append(rot[:, i][:, None])
        pos_all.append(tail[:, i][:, None])
    return (sk, np.concatenate(rot_all, axis=1), np.concatenate(pos_all, axis=1), np.concatenate(rest_all),
            fps, 1.0)
