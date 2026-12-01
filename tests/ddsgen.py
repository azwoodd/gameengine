"""Synthetic DDS writer for tests (V1.4 Phase T). Original content only - no game textures.

Writes legacy-FourCC DDS (DXT1, DXT5, ATI1, ATI2 - the layouts most existing game libraries use), DX10-header DDS
(BC1/BC3/BC4/BC5/BC6H and RGBA8 / RGBA8_SRGB), and legacy uncompressed A8R8G8B8, from a pixel function
pixel(x, y) -> (r, g, b, a) in 0..255. Block encoders are simple (min/max endpoints): exact for blocks of one
colour, approximate otherwise - enough for tests that compare means.
"""
import struct

DDSD = 0x1 | 0x2 | 0x4 | 0x1000
DDPF_FOURCC, DDPF_RGB, DDPF_ALPHA = 0x4, 0x40, 0x1
DXGI = {"BC1": 71, "BC1_SRGB": 72, "BC3": 77, "BC4": 80, "BC5": 83, "BC6H": 95, "BC7": 98, "RGBA8": 28,
        "RGBA8_SRGB": 29}


def header(w, h, pf, linear=0, mips=1):
    hdr = struct.pack("<4sIIIIIII", b"DDS ", 124, DDSD | (0x20000 if mips > 1 else 0), h, w, linear, 0, mips)
    hdr += b"\x00" * 44
    hdr += pf
    hdr += struct.pack("<IIIII", 0x1000, 0, 0, 0, 0)
    return hdr


def pf_fourcc(code):
    return struct.pack("<II4s5I", 32, DDPF_FOURCC, code, 0, 0, 0, 0, 0)


def dx10(fmt):
    return struct.pack("<5I", fmt, 3, 0, 1, 0)


def _blocks(w, h, pixel):
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            yield [pixel(bx + i % 4, by + i // 4) for i in range(16)]


def _565(c):
    return ((c[0] * 31 + 127) // 255) << 11 | ((c[1] * 63 + 127) // 255) << 5 | ((c[2] * 31 + 127) // 255)


def _from565(v):
    return (((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31)


def bc1_block(px):
    lum = lambda c: c[0] * 3 + c[1] * 6 + c[2]  # noqa: E731
    hi, lo = max(px, key=lum), min(px, key=lum)
    c0, c1 = _565(hi), _565(lo)
    if c0 < c1:
        c0, c1 = c1, c0
    if c0 == c1:
        return struct.pack("<HHI", c0, c1, 0)
    e0, e1 = _from565(c0), _from565(c1)
    pal = [e0, e1, tuple((2 * a + b) // 3 for a, b in zip(e0, e1)), tuple((a + 2 * b) // 3 for a, b in zip(e0, e1))]
    idx = 0
    for i, p in enumerate(px):
        k = min(range(4), key=lambda j: sum((p[c] - pal[j][c]) ** 2 for c in range(3)))
        idx |= k << (2 * i)
    return struct.pack("<HHI", c0, c1, idx)


def bc4_block(vals):
    a0, a1 = max(vals), min(vals)
    if a0 == a1:
        return struct.pack("<BB6s", a0, a1, b"\x00" * 6)
    pal = [a0, a1] + [((7 - k) * a0 + k * a1) // 7 for k in range(1, 7)]
    bits = 0
    for i, v in enumerate(vals):
        bits |= min(range(8), key=lambda j: abs(v - pal[j])) << (3 * i)
    return struct.pack("<BB", a0, a1) + bits.to_bytes(6, "little")


def encode(w, h, pixel, fmt):
    out = bytearray()
    for b in _blocks(w, h, pixel):
        if fmt in ("BC1", "BC1_SRGB", "DXT1"):
            out += bc1_block(b)
        elif fmt in ("BC3", "DXT5"):
            out += bc4_block([p[3] for p in b]) + bc1_block(b)
        elif fmt in ("BC4", "ATI1"):
            out += bc4_block([p[0] for p in b])
        elif fmt in ("BC5", "ATI2"):
            out += bc4_block([p[0] for p in b]) + bc4_block([p[1] for p in b])
        else:
            raise ValueError(fmt)
    return bytes(out)


def write(path, w, h, pixel, fmt):
    """fmt: DXT1 DXT5 ATI1 ATI2 (legacy FourCC), BC1 BC1_SRGB BC3 BC4 BC5 RGBA8 RGBA8_SRGB BC6H (DX10),
    or ARGB8 (legacy uncompressed with masks)."""
    if fmt in ("DXT1", "DXT5", "ATI1", "ATI2"):
        data = header(w, h, pf_fourcc(fmt.encode())) + encode(w, h, pixel, fmt)
    elif fmt in ("RGBA8", "RGBA8_SRGB"):
        px = b"".join(bytes(pixel(x, y)) for y in range(h) for x in range(w))
        data = header(w, h, pf_fourcc(b"DX10")) + dx10(DXGI[fmt]) + px
    elif fmt == "ARGB8":
        pf = struct.pack("<II4s5I", 32, DDPF_RGB | DDPF_ALPHA, b"\x00" * 4, 32, 0x00FF0000, 0x0000FF00, 0x000000FF,
                         0xFF000000)
        px = b"".join(struct.pack("<BBBB", p[2], p[1], p[0], p[3]) for y in range(h) for x in range(w)
                      for p in [pixel(x, y)])
        data = header(w, h, pf) + px
    elif fmt == "BC6H":
        data = header(w, h, pf_fourcc(b"DX10")) + dx10(DXGI[fmt]) + b"\x00" * (16 * (w // 4) * (h // 4))
    else:
        data = header(w, h, pf_fourcc(b"DX10")) + dx10(DXGI[fmt]) + encode(w, h, pixel, fmt)
    with open(path, "wb") as f:
        f.write(data)
    return path
