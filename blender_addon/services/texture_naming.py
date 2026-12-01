# SPDX-License-Identifier: GPL-3.0-or-later
"""Texture file naming profiles and DDS inspection (V1.4 Phase T). Pure Python (no bpy): tests/test_texture_naming.py.

Profiles decide a *suggested* role for each file; the import dialog shows the suggestion and the user can change
it. Nothing is forced:

  standard   Poly Haven / ambientCG / Quixel role words (diff, albedo, color, nor_gl, NormalGL, arm, orm, rough,
             metal, ao, ...). The V1.3 behaviour.
  legacy     game-style suffixes: no suffix or _d = base colour, _n = normal; _s and other ambiguous suffixes are
             NOT interpreted (role "unassigned" with a note) unless the user maps them (custom rules); e.g.
             im_road_001.dds, im_road_001_n.dds, im_road_001_s.dds form one set "im_road_001".
  auto       standard words first, then legacy suffixes (mixed folders).
  custom     the user's rules [{"suffix": "_s", "role": "specular"}, {"suffix": "_h", "role": "height"}], checked
             before the profile's own rules.

DDS headers are read without decoding pixels (format, size, mips, alpha), so browsing a large library is cheap.
"""
import re
import struct
from pathlib import Path

ROLES = ("base", "normal", "roughness", "metallic", "ao", "specular", "gloss", "orm", "opacity", "emission",
         "height", "detail_normal", "mask", "decal", "unassigned")
ROLE_LABELS = {"base": "Base colour", "normal": "Normal", "roughness": "Roughness", "metallic": "Metallic",
               "ao": "Ambient occlusion", "specular": "Specular", "gloss": "Glossiness", "orm": "Packed ORM/ARM",
               "opacity": "Opacity", "emission": "Emission", "height": "Height", "detail_normal": "Detail normal",
               "mask": "Material mask", "decal": "Decal", "unassigned": "Unassigned"}
# roles the runtime material can use directly (others need a conversion choice or stay unused)
SUPPORTED_ROLES = {"base", "normal", "roughness", "metallic", "ao", "gloss", "orm", "opacity", "emission"}
COLOR_ROLES = {"base", "emission", "decal"}          # sRGB; everything else is data (Non-Color)
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".dds"}
CONVERT_EXTS = {".tif", ".tiff", ".tga", ".bmp", ".exr", ".webp", ".hdr"}

STANDARD_WORDS = [
    ("normal", ("nor_gl", "normal_gl", "normalgl", "nrm_gl", "normal", "nrm", "nor", "norm")),
    ("normal_dx", ("nor_dx", "normal_dx", "normaldx", "nrm_dx")),
    ("orm", ("arm", "orm")),
    ("base", ("diff", "diffuse", "albedo", "basecolor", "base_color", "basecolour", "color", "colour", "col",
              "base")),
    ("ao", ("ao", "ambientocclusion", "ambient_occlusion", "occlusion", "occ")),
    ("roughness", ("rough", "roughness", "rgh")),
    ("metallic", ("metal", "metallic", "metalness", "mtl")),
    ("gloss", ("gloss", "glossiness")),
    ("opacity", ("opacity", "alpha")),
    ("emission", ("emission", "emissive")),
    ("height", ("disp", "displacement", "height", "bump")),
    ("specular", ("spec", "specular")),
    ("mask", ("mask", "idmap")),
    ("unassigned", ("preview", "translucency", "sss", "cavity")),
]
LEGACY_SUFFIXES = {"_d": "base", "_n": "normal", "_s": "unassigned", "_h": "unassigned", "_m": "unassigned",
                   "_a": "unassigned", "_e": "unassigned"}
LEGACY_NOTES = {"_s": "'_s' is ambiguous (specular, gloss or packed surface data): look at its channels and assign "
                      "a role - it is not used until you do",
                "_h": "'_h' is usually height: not used by the runtime material",
                "_m": "'_m' may be a material mask or metallic: assign its role",
                "_a": "'_a' may be alpha or AO: assign its role",
                "_e": "'_e' may be emission: assign its role"}
RES_TOKEN = re.compile(r"^(\d+)k$")
NOISE = {"jpg", "png", "exr", "tif", "tiff", "dds", "lq", "hq"}


def _tokens(stem):
    return [t for t in re.split(r"[\s_\-.]+", stem.lower()) if t]


def classify_standard(filename):
    """(set name, role, resolution k) using PBR role words at the end of the name, or None."""
    clean, res = [], None
    for t in _tokens(Path(filename).stem):
        m = RES_TOKEN.match(t)
        if m:
            res = int(m.group(1))
        elif t not in NOISE:
            clean.append(t)
    for n in (3, 2, 1):
        if len(clean) <= n - 1 or len(clean) < n:
            continue
        tail = "_".join(clean[-n:])
        for role, words in STANDARD_WORDS:
            if tail in words or tail.replace("_", "") in words:
                if len(clean) == n:          # the whole name is a role word: no set name
                    return None
                return "_".join(clean[:-n]), role, res
    return None


def classify_legacy(filename, rules=None):
    """(set name, role, note): custom suffix rules first, then the legacy table; no suffix = base colour."""
    stem = Path(filename).stem
    low = stem.lower()
    for rule in rules or ():
        suf = rule.get("suffix", "").lower()
        if suf and low.endswith(suf) and len(low) > len(suf):
            role = rule.get("role", "unassigned")
            return stem[: len(stem) - len(suf)], role if role in ROLES else "unassigned", "custom rule " + suf
    for suf, role in LEGACY_SUFFIXES.items():
        if low.endswith(suf) and len(low) > len(suf):
            return stem[: len(stem) - len(suf)], role, LEGACY_NOTES.get(suf)
    return stem, "base", None


def classify(filename, profile="auto", rules=None):
    """{"set", "role", "note", "profile"} - a suggestion only."""
    if profile in ("standard", "auto"):
        c = classify_standard(filename)
        if c is not None:
            name, role, _ = c
            note = None
            if role == "normal_dx":
                role, note = "normal", "DirectX normal map (green points down): imported with the green flip"
            return {"set": name, "role": role, "note": note, "profile": "standard", "directx": note is not None}
        if profile == "standard":
            return None
    if profile in ("legacy", "auto", "custom"):
        name, role, note = classify_legacy(filename, rules)
        return {"set": name, "role": role, "note": note, "profile": "legacy", "directx": False}
    return None


# ---- DDS header ----------------------------------------------------------------------------------------------
FOURCC = {b"DXT1": "BC1", b"DXT2": "BC2", b"DXT3": "BC2", b"DXT4": "BC3", b"DXT5": "BC3", b"ATI1": "BC4",
          b"BC4U": "BC4", b"ATI2": "BC5", b"BC5U": "BC5", b"BC4S": "BC4_SNORM", b"BC5S": "BC5_SNORM"}
DXGI = {71: "BC1", 72: "BC1_SRGB", 74: "BC2", 75: "BC2_SRGB", 77: "BC3", 78: "BC3_SRGB", 80: "BC4", 81: "BC4_SNORM",
        83: "BC5", 84: "BC5_SNORM", 95: "BC6H_UF16", 96: "BC6H_SF16", 98: "BC7", 99: "BC7_SRGB", 28: "RGBA8",
        29: "RGBA8_SRGB", 87: "BGRA8", 91: "BGRA8_SRGB", 88: "BGRX8", 49: "RG8", 61: "R8", 65: "A8", 85: "B5G6R5",
        11: "RGBA16"}
SUPPORTED_DDS = {"BC1", "BC1_SRGB", "BC2", "BC2_SRGB", "BC3", "BC3_SRGB", "BC4", "BC4_SNORM", "BC5", "BC5_SNORM",
                 "BC7", "BC7_SRGB", "RGBA8", "RGBA8_SRGB", "BGRA8", "BGRA8_SRGB", "BGRX8", "RG8", "R8", "A8",
                 "B5G6R5", "RGBA16", "ARGB8", "XRGB8", "RGB8"}
ALPHA_FORMATS = {"BC2", "BC2_SRGB", "BC3", "BC3_SRGB", "BC7", "BC7_SRGB", "RGBA8", "RGBA8_SRGB", "BGRA8",
                 "BGRA8_SRGB", "A8", "RGBA16", "ARGB8"}
TWO_CHANNEL = {"BC5", "BC5_SNORM", "RG8"}


def dds_info(path):
    """{"width", "height", "mips", "format", "alpha" (True/False/"maybe"), "channels", "supported", "problem"} from
    the header only, or None when the file is not a DDS."""
    with open(path, "rb") as f:
        head = f.read(148)
    if len(head) < 128 or head[:4] != b"DDS ":
        return None
    size, flags, h, w, _pitch, depth, mips = struct.unpack_from("<7I", head, 4)
    pf_flags, fourcc, rgb_bits, rmask, gmask, bmask, amask = struct.unpack_from("<I4sIIIII", head, 80)
    caps2 = struct.unpack_from("<I", head, 112)[0]
    fmt = None
    if pf_flags & 0x4:                       # FOURCC
        if fourcc == b"DX10" and len(head) >= 148:
            dxgi, dim, misc, array, _ = struct.unpack_from("<5I", head, 128)
            fmt = DXGI.get(dxgi, f"DXGI {dxgi}")
            if dim != 3 or array != 1 or misc & 0x4:
                return {"width": w, "height": h, "mips": mips or 1, "format": fmt, "alpha": False, "channels": 0,
                        "supported": False, "problem": "cube maps, volumes and arrays are not material textures"}
        else:
            fmt = FOURCC.get(fourcc, fourcc.decode("latin-1", "replace").strip("\x00") or "unknown FourCC")
    elif pf_flags & 0x40:                    # RGB
        fmt = "ARGB8" if (pf_flags & 0x1 and rgb_bits == 32) else "XRGB8" if rgb_bits == 32 else "RGB8" \
            if rgb_bits == 24 else "B5G6R5" if rgb_bits == 16 else f"RGB{rgb_bits}"
    elif pf_flags & 0x2:
        fmt = "A8"
    elif pf_flags & 0x20000:
        fmt = "R8"
    if caps2 & 0x200:
        return {"width": w, "height": h, "mips": mips or 1, "format": fmt, "alpha": False, "channels": 0,
                "supported": False, "problem": "cube maps are not material textures"}
    supported = fmt in SUPPORTED_DDS
    alpha = True if fmt in ALPHA_FORMATS else "maybe" if fmt in ("BC1", "BC1_SRGB") else False
    channels = 2 if fmt in TWO_CHANNEL else 1 if fmt in ("BC4", "BC4_SNORM", "R8", "A8") else 4 if alpha is True else 3
    problem = None
    if not supported:
        problem = (f"{fmt} is HDR - not supported for material textures" if fmt and fmt.startswith("BC6H")
                   else f"DDS format {fmt} is not supported (BC1-BC5, BC7, 8-bit RGBA)")
    return {"width": w, "height": h, "mips": mips or 1, "format": fmt, "alpha": alpha, "channels": channels,
            "supported": supported, "problem": problem}


def bc3_normal_layout(path, blocks=64):
    """"ag" when a BC3 (DXT5) normal map looks like DXT5nm (X in alpha, colour channels unused: little blue), "rgb"
    when its colour endpoints carry a Z (a normal stored as plain RGB: high blue), None when undecided. Reads only
    the first `blocks` blocks of the top mip."""
    with open(path, "rb") as f:
        head = f.read(148)
        if len(head) < 128 or head[:4] != b"DDS ":
            return None
        start = 148 if head[84:88] == b"DX10" else 128
        f.seek(start)
        data = f.read(16 * blocks)
    blues, alphas = [], []
    for k in range(len(data) // 16):
        b = data[16 * k:16 * k + 16]
        alphas += [b[0], b[1]]
        for c in struct.unpack_from("<2H", b, 8):      # colour endpoints (RGB 5:6:5)
            blues.append((c & 0x1F) / 31.0)
    if not blues:
        return None
    mean_blue = sum(blues) / len(blues)
    if mean_blue > 0.6:
        return "rgb"
    if mean_blue < 0.25:
        return "ag"
    return None


def suggested_colorspace(role):
    return "sRGB" if role in COLOR_ROLES else "Non-Color"
