"""Convert a tileable laid-rope material into the one file the rope renderer reads.

usage: python -I -B rope_pack.py {jute|plain} SOURCE_FOLDER OUTPUT_FOLDER

The source photographs show many strands lying side by side on a slant. The engine models the three strands of a
rope and maps one strand of the picture on each, so the pack states where a groove lies, the step to the next
strand and the direction along it. Originals are only read. Output folder must not exist.
"""
import hashlib, json, struct, sys
from math import pi, sqrt
from pathlib import Path
import numpy as np
from PIL import Image

kind, source, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
assert not out.exists(), out
ROUND = 2*pi/3  # one strand's share of the girth, in rope radii


def picture(name, size, mode="RGB"):
    return np.asarray(Image.open(source/name).convert(mode).resize(size, Image.LANCZOS)).astype("f4")/255


def grey16(name, size):
    a = np.asarray(Image.open(source/name)).astype("f4")
    a = (a-a.min())/(a.max()-a.min())
    return np.asarray(Image.fromarray(a).resize(size, Image.LANCZOS))


if kind == "jute":     # TextureCan fabrics_0066: 8 strands each way, up and to the right, rope axis up the picture
    size, lay = (1024, 1024), 6.4
    color, normal = picture("fabrics_0066_color_2k.jpg", size), picture("fabrics_0066_normal_opengl_2k.png", size)
    rough, ao = (picture("fabrics_0066_%s_2k.jpg" % n, size, "L") for n in ("roughness", "ao"))
    scale = (1/8)/ROUND
    length = scale*sqrt(1+(2*pi/lay)**2)/sqrt(2)
    origin, across, along, upright = (.36/8, 0), (1/8, 0), (length, -length), 1
    licence = "TextureCan, Jute / Hemp / Sisal Rope (Fabrics 0066), free for commercial use, texturecan.com/details/424"
elif kind == "plain":  # ambientCG Rope001: 7 strands down, 8 along, down and to the right, rope axis along it
    size, lay = (1024, 512), 8.6
    color, normal = picture("Rope001_2K-PNG_Color.png", size), picture("Rope001_2K-PNG_NormalGL.png", size)
    rough = picture("Rope001_2K-PNG_Roughness.png", size, "L")
    ao = .3+.7*np.clip(grey16("Rope001_2K-PNG_Displacement.png", size)*1.35, 0, 1)
    length = (1024/7)/ROUND*sqrt(1+(2*pi/lay)**2)/sqrt(2048**2+(1024*8/7)**2)
    origin, across, along, upright = (0, 0), (0, 1/7), (length, length*8/7), 0
    licence = "ambientCG, Rope001, CC0 1.0, ambientcg.com"
else:
    raise SystemExit(__doc__)

linear = np.where(color <= .04045, color/12.92, ((color+.055)/1.055)**2.4)
normal = normal*2-1
orm = np.stack([ao, rough, np.zeros_like(ao)], -1)


def half(a):
    h, w = a.shape[:2]
    h2, w2 = max(h//2, 1), max(w//2, 1)
    return a[:h2*2 if h > 1 else 1, :w2*2 if w > 1 else 1].reshape(h2, h//h2, w2, w//w2, 3).mean((1, 3))


def chain(a, encode):
    data = b""
    while True:
        rgb = np.clip(encode(a)*255+.5, 0, 255).astype("u1")
        data += np.dstack([rgb, np.full(rgb.shape[:2], 255, "u1")]).tobytes()
        if a.shape[:2] == (1, 1):
            return data
        a = half(a)


srgb = lambda a: np.where(a <= .0031308, a*12.92, 1.055*np.clip(a, 0, 1)**(1/2.4)-.055)
unit = lambda a: a/np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-6)*.5+.5
blob = b"ASYROPE1"+struct.pack("<2I8f", *size, lay, *origin, *across, *along, upright)
blob += chain(linear, srgb)+chain(normal, unit)+chain(orm, lambda a: a)
out.mkdir(parents=True)
(out/"rope.asy").write_bytes(blob)
(out/"index.json").write_text(json.dumps({"rope.asy": hashlib.sha256(blob).hexdigest()}), "utf-8")
(out/"SOURCE.txt").write_text(licence+"\n", "utf-8")
print(kind, size, "lay", lay, "along", along, len(blob))
