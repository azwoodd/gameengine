"""Compile the sewn survival garments for the game and publish survival.json beside collection.json.

usage: survival_pack.py [STAGING]   (local Python 3.14 under scripts/guard.py; NumPy, SciPy, Pillow)

Each piece becomes its own 17-joint SKM1 with one section, a 1024 base texture in pattern space (the
fabric's measured colour, seams and stitching) and a 1024 detail tile packed like the existing fabric
pack (normal xy, relative luminance, roughness) from the real CC0 scans in D:/Downloads/CharacterTextures.
UVs are rescaled so one unit is ATLAS metres of cloth: the shader tiles detail kind k at ATLAS/tile[k],
so every weave appears at its real size. Pieces:
  undershirt  linen, the reference body's own torso eased out 7 mm, so no gap ever shows the void
  smock       OpenSew hooded smock (survival.py), loose hem that sways in game
  trousers    OpenSew work trousers (survival.py)
  bag/harness canvas rucksack and leather straps (survival_bag.py), when present
Files are content addressed. The 72 pattern looks in collection.json are never touched."""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.spatial.transform import Rotation

staging = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("D:/WorldForge/Factory/Staging/survival-v2")
exports = Path("D:/WorldForge/Factory/Exports")
pack = Path("D:/WorldForge/assets/wardrobe-v1")
textures = Path("D:/Downloads/CharacterTextures/Surface_Materials")
ATLAS = 2.4  # metres of cloth per UV unit; must match Shaders.hpp (scanned fabric kinds)

# kind (surface tag 16 + kind/10, tile table in Shaders.hpp), scan, metres one scan covers (measured
# from its weave), and a weathering factor for the base colour.
FABRICS = {
    "loden": (0, "wool_felt/PolyHaven/knitted_fleece/2k/maps/knitted_fleece_{}_2k.png", .50, 1.0),
    "canvas": (1, "denim_canvas/PolyHaven/hessian_380/2k/maps/hessian_380_{}_2k.png", .35, .66),
    "tweed": (2, "wool_felt/PolyHaven/poly_wool_herringbone/2k/maps/poly_wool_herringbone_{}_2k.png", .25, .78),
    "buckskin": (3, "leather_hide/ambientCG/Leather004/2K-PNG/maps/Leather004_2K-PNG_{}.png", .50, .58),
    "harness": (4, "leather_hide/PolyHaven/fabric_leather_01/2k/maps/fabric_leather_01_{}_2k.png", .50, .9),
    "linen": (5, "cotton_linen/PolyHaven/rough_linen/2k/maps/rough_linen_{}_2k.png", .30, .92),
}
MAPS = {"PolyHaven": ("diff", "nor_gl", "rough"), "ambientCG": ("Color", "NormalGL", "Roughness")}
LOOKS = [  # name, smock, trousers, bag
    ("Trapper / loden and canvas", "loden", "canvas", "canvas"),
    ("Drover / tweed and buckskin", "tweed", "buckskin", "canvas"),
]

mapping = {"Root": 0, "pelvis": 0, "spine_01": 1, "spine_02": 1, "spine_03": 2, "neck_01": 3, "head": 4}
for side, arm, leg in [("l", 5, 11), ("r", 8, 14)]:
    for key, j in (("clavicle", 2), ("upperarm", arm), ("lowerarm", arm + 1), ("hand", arm + 2),
                   ("thigh", leg), ("calf", leg + 1), ("foot", leg + 2), ("ball", leg + 2)):
        mapping[key + "_" + side] = j


def digest(data):
    return hashlib.sha256(data).hexdigest()


def put(data, suffix):
    name = digest(data)
    path = pack / (name + suffix)
    if not (path.is_file() and digest(path.read_bytes()) == name):
        temp = path.with_suffix(path.suffix + ".partial")
        temp.write_bytes(data)
        os.replace(temp, path)
    return name


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)


def mips(im):
    out, size = bytearray(), im.size[0]
    im = im.convert("RGBA")
    while size:
        out += im.tobytes()
        size //= 2
        if size:
            im = im.resize((size, size), Image.Resampling.BOX)
    return bytes(out)


def transforms_for(sex):
    # As compile_people.py: rotate each limb of the MPFB bind pose into the 17-joint runtime rest pose.
    skel = json.loads((exports / sex / "reference/adult/skeleton.json").read_bytes())

    def joint(name):
        return np.array(skel[name]["bind"])[[0, 2, 1], 3] * [-1, 1, 1]
    s = 1.51 / joint("upperarm_l")[1]
    t = [(np.eye(3), s, np.zeros(3), np.zeros(3))] * 17
    for side, sign, arm, leg in [("l", -1, 5, 11), ("r", 1, 8, 14)]:
        for first, names, x, ys in [(arm, ["upperarm", "lowerarm", "hand"], .216, [1.51, 1.22, .96]),
                                    (leg, ["thigh", "calf", "foot"], .1, [.92, .48, .06])]:
            origins = [joint(b + "_" + side) for b in names]
            for k, origin in enumerate(origins):
                if k < 2:
                    axis = origins[k + 1] - origin
                    rot = Rotation.align_vectors([0, -1, 0], unit(axis))[0].as_matrix()
                    scale = (ys[k] - ys[k + 1]) / np.linalg.norm(axis)
                else:
                    rot, scale = np.eye(3), s
                t[first + k] = (rot, scale, origin, np.array([sign * x, ys[k], 0]))
    return t


def read_glb(path):
    blob = path.read_bytes()
    size = struct.unpack_from("<I", blob, 12)[0]
    g = json.loads(blob[20:20 + size])
    data = blob[28 + size:]
    part = g["meshes"][0]["primitives"][0]

    def values(i, width):
        a = g["accessors"][i]
        v = g["bufferViews"][a["bufferView"]]
        typ = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        return np.frombuffer(data, typ, width * a["count"],
                             v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, width)
    at = part["attributes"]
    bones = [g["nodes"][i]["name"] for i in g["skins"][0]["joints"]]
    ids = np.array([mapping.get(b, 7 if b.endswith("_l") else 10) for b in bones])[values(at["JOINTS_0"], 4)]
    p = values(at["POSITION"], 3) * [-1, 1, -1]
    w = np.zeros((len(p), 17))
    np.add.at(w, (np.arange(len(p))[:, None], ids), values(at["WEIGHTS_0"], 4))
    return dict(p=p.astype(float), n=values(at["NORMAL"], 3) * [-1, 1, -1], uv=values(at["TEXCOORD_0"], 2).astype(float),
                faces=values(part["indices"], 1).reshape(-1, 3).astype(np.int64), w=w)


def metres_per_uv(m):
    a, b, c = m["faces"].T
    area3 = np.linalg.norm(np.cross(m["p"][b] - m["p"][a], m["p"][c] - m["p"][a]), axis=1).sum() / 2
    du, dv = m["uv"][b] - m["uv"][a], m["uv"][c] - m["uv"][a]
    area2 = np.abs(du[:, 0] * dv[:, 1] - du[:, 1] * dv[:, 0]).sum() / 2
    return float(np.sqrt(area3 / max(area2, 1e-12)))


def undershirt(sex, s):
    """The reference body's torso, eased out 7 mm: a linen shirt worn under the smock."""
    m = read_glb(exports / sex / "reference/adult/asset.glb")
    y = m["p"][:, 1] * s
    top = m["w"].argmax(1)
    keep = (y > .86) & (y < 1.49) & np.isin(top, [0, 1, 2, 3])
    faces = m["faces"][keep[m["faces"]].all(1)]
    used = np.unique(faces)
    remap = np.full(len(m["p"]), -1)
    remap[used] = np.arange(len(used))
    shirt = {k: m[k][used] for k in ("p", "n", "uv", "w")}
    shirt["faces"] = remap[faces]
    shirt["p"] = shirt["p"] + unit(shirt["n"]) * .007
    return shirt


def garment_mesh(m, piece, sex, mpu):
    p, w = m["p"], m["w"].copy()
    tr = transforms_for(sex)
    s = tr[0][1]
    if piece == "smock":
        # Below the hips a smock hangs like a short skirt: blend from the pelvis towards the nearer
        # thigh (as compile_people.py does for long skirts) so a stride never tears the hem, and let
        # the game sway what hangs free.
        y, x = p[:, 1] * s, p[:, 0] * s
        hang = np.clip((1.0 - y) / .16, 0, 1)
        leg = .45 * np.clip((1.0 - y) / .3, 0, 1)
        t = np.clip(.5 + x * 2.3, 0, 1)
        skirt = np.zeros_like(w)
        skirt[:, 0] = 1 - leg
        skirt[:, 11] = leg * (1 - t)
        skirt[:, 14] = leg * t
        w = w * (1 - hang[:, None]) + skirt * hang[:, None]
    w /= w.sum(1, keepdims=True)
    pos = np.zeros_like(p)
    norm = np.zeros_like(p)
    for j in range(17):
        rot, scale, src, dst = tr[j]
        pos += w[:, j, None] * (((p - src) @ rot.T) * scale + dst)
        norm += w[:, j, None] * (m["n"] @ rot.T)
    n = unit(norm)
    uv = m["uv"] * (mpu / ATLAS)
    if uv.max() > 1 or uv.min() < 0:
        raise ValueError(f"{piece}: pattern does not fit the {ATLAS} m atlas ({uv.min()}, {uv.max()})")
    faces = m["faces"]
    a, b, c = faces.T
    e1, e2 = pos[b] - pos[a], pos[c] - pos[a]
    u, v = (uv[b] - uv[a]).T
    x, y = (uv[c] - uv[a]).T
    hand = np.sign(u * y - v * x)[:, None]
    t = np.zeros_like(pos)
    bit = np.zeros_like(pos)
    for idx in (a, b, c):
        np.add.at(t, idx, hand * (e1 * y[:, None] - e2 * v[:, None]))
        np.add.at(bit, idx, hand * (e1 * x[:, None] - e2 * u[:, None]))
    t -= n * (n * t).sum(1)[:, None]
    bad = np.linalg.norm(t, axis=1) < 1e-9
    t[bad] = np.cross(np.eye(3)[np.abs(n[bad]).argmin(1)], n[bad])
    tangents = unit(t)
    signs = np.where((np.cross(n, tangents) * bit).sum(1) < 0, -1, 1)
    buf = np.empty(len(pos), dtype=[("base", "<f4", 12), ("j", "<u2", 4), ("w", "<f4", 4)])
    buf["base"] = np.column_stack((pos, n, tangents, signs, uv))
    buf["j"] = np.argsort(-w, axis=1)[:, :4]
    buf["w"] = np.take_along_axis(w, buf["j"].astype(np.int64), axis=1)
    buf["w"] /= buf["w"].sum(1, keepdims=True)
    if not (np.isfinite(buf["base"]).all() and np.allclose(buf["w"].sum(1), 1, atol=.001)):
        raise ValueError(f"{piece}: invalid vertex data")
    lo, hi = pos.min(0), pos.max(0)
    if not (.1 < hi[1] - lo[1] < 1.9 and -.05 < lo[1] and hi[1] < 1.95 and np.abs(pos[:, [0, 2]]).max() < .8):
        raise ValueError(f"{piece}: outside the runtime body {lo} {hi}")
    print(f"  {piece}: {len(pos)} vertices, {len(faces)} triangles, y {lo[1]:.3f}-{hi[1]:.3f}", flush=True)
    out = struct.pack("<4s7I", b"SKM1", 1, len(pos), faces.size, 1, 17, 0, 0)
    out += b"".join(struct.pack("32s", f"field_{j}".encode()) for j in range(17))
    out += struct.pack("<II6f", 0, faces.size, 1, 1, 1, 1, 0, .8)
    out += buf.tobytes() + faces.astype("<u4").tobytes()
    return out, uv, faces


def scan(fabric, key):
    pattern = FABRICS[fabric][1]
    source = "PolyHaven" if "PolyHaven" in pattern else "ambientCG"
    path = textures / pattern.format(MAPS[source][("diff", "nor_gl", "rough").index(key)])
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def detail(fabric):
    diffuse, normal, rough = [Image.open(scan(fabric, k)).convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS)
                              for k in ("diff", "nor_gl", "rough")]
    luma = diffuse.convert("L")
    mean = max(1., float(np.asarray(luma, dtype=float).mean()))
    luma = luma.point([max(0, min(255, round(128 * i / mean))) for i in range(256)])
    return Image.merge("RGBA", (*normal.split()[:2], luma, rough.getchannel("R")))


def base(fabric, uv, faces):
    """Pattern-space base: measured cloth colour, faint mottling at true scale, seams and stitching."""
    size = 1024
    _, _, tile, shade_factor = FABRICS[fabric]
    colour = np.asarray(Image.open(scan(fabric, "diff")).convert("RGB").resize((64, 64), Image.Resampling.BOX),
                        dtype=float)
    mean = colour.reshape(-1, 3).mean(0) * shade_factor
    reps = max(1, round(ATLAS / tile))
    mottle = Image.fromarray(np.clip(colour, 0, 255).astype("uint8")).resize((size // reps + 1,) * 2,
                                                                              Image.Resampling.BICUBIC)
    m = np.tile(np.asarray(mottle, dtype=float), (reps + 1, reps + 1, 1))[:size, :size]
    m = m / m.reshape(-1, 3).mean(0)
    rgb = mean * (1 + .35 * (m - 1))
    shade = Image.new("L", (size, size), 255)
    draw = ImageDraw.Draw(shade)
    # Island boundaries in UV are the cut edges of the pattern: darken them and run a stitch line inside.
    key = np.round(uv * 8192).astype(np.int64)
    edges = {}
    for f in faces:
        for i in range(3):
            a, b = f[i], f[(i + 1) % 3]
            ka, kb = tuple(key[a]), tuple(key[b])
            e = (ka, kb) if ka < kb else (kb, ka)
            edges.setdefault(e, []).append((a, b, f[(i + 2) % 3]))
    px = uv * size  # glTF UVs start at the image's top left, as the game samples them
    for users in edges.values():
        if len(users) != 1:
            continue
        a, b, c = users[0]
        pa, pb, pc = px[a], px[b], px[c]
        draw.line([tuple(pa), tuple(pb)], fill=150, width=3)
        d = pb - pa
        length = np.linalg.norm(d)
        if length < 1e-6:
            continue
        normal = np.array([-d[1], d[0]]) / length
        if np.dot(pc - pa, normal) < 0:
            normal = -normal
        inset = normal * 4.5
        for k in range(int(length // 4)):
            if k % 2 == 0:
                s0 = pa + d * (k * 4 / length) + inset
                s1 = pa + d * (min(length, k * 4 + 2.6) / length) + inset
                draw.line([tuple(s0), tuple(s1)], fill=118, width=1)
    shade = shade.filter(ImageFilter.GaussianBlur(.7))
    rgb = rgb * (np.asarray(shade, dtype=float)[:, :, None] / 255)
    return Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"))


def main():
    pack.mkdir(parents=True, exist_ok=True)
    book = {"version": 1, "atlas_m": ATLAS, "male": [], "female": []}
    details = {f: put(mips(detail(f)), ".rgba") for f in FABRICS}
    for sex in ("male", "female"):
        folder = staging / sex
        if not (folder / "smock/asset.glb").is_file():
            continue
        print(sex, flush=True)
        s = transforms_for(sex)[0][1]
        pieces = {}
        shirt = undershirt(sex, s)
        pieces["undershirt"] = garment_mesh(shirt, "undershirt", sex, metres_per_uv(shirt))
        for piece in ("smock", "trousers", "bag", "harness"):
            if not (folder / piece / "asset.glb").is_file():
                continue
            pattern = json.loads((folder / piece / "pattern.json").read_bytes())
            pieces[piece] = garment_mesh(read_glb(folder / piece / "asset.glb"), piece, sex, pattern["metres_per_uv"])
        for i, (title, top, bottom, bag) in enumerate(LOOKS):
            garments = []
            for piece, fabric in (("undershirt", "linen"), ("trousers", bottom), ("smock", top),
                                  ("bag", bag), ("harness", "harness")):
                if piece not in pieces:
                    continue
                data, uv, faces = pieces[piece]
                garments.append(dict(part=piece, mesh=put(data, ".skm"), base=put(mips(base(fabric, uv, faces)), ".rgba"),
                                     detail=details[fabric], kind=FABRICS[fabric][0], fabric=fabric,
                                     loose=1 if piece == "smock" else 0))
            book[sex].append(dict(name=title, starter=i == 0, suit=0, coat=6, lower=5, weave=0, hat=0,
                                  garments=garments))
        print(sex, "survival looks", [r["name"] for r in book[sex]], "pieces", list(pieces), flush=True)
    if not book["male"] and not book["female"]:
        raise SystemExit("Nothing sewn in " + str(staging))
    data = (json.dumps(book, indent=2) + "\n").encode()
    temp = pack / "survival.json.partial"
    temp.write_bytes(data)
    os.replace(temp, pack / "survival.json")
    print("published", pack / "survival.json")


if __name__ == "__main__":
    main()
