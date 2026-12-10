"""Art template, converter and built-in interiors for the Window material's half-sphere (needs numpy and Pillow).

    python scripts/window_fisheye.py template <out.png> [--size 1024]
        The guide to paint over (or to give an image generator): straight lines in the room are drawn curved.
    python scripts/window_fisheye.py convert <picture.png> <out.png> [--size 1024]
        Warps an ordinary square room picture to fit the dome. The middle two thirds of the picture is what you see
        looking straight in; the outer band is only revealed from the sides.
    python scripts/window_fisheye.py rooms <folder> [--size 768]
        The six interiors that ship with WorldBuilder.

The engine unwraps the half-sphere like a fisheye lens: the middle of the image is straight ahead and the rim of the
circle is the edge of the dome (engine/render/Shaders.hpp, WindowShade). DOME_RADIUS and LENS must match the shader.
Window coordinates below are -1..1 across the window (x right, y up).
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

DOME_RADIUS = 1.5      # dome radius in window half-widths
LENS = 0.5             # how strong the fisheye is (smaller = the straight-on view fills more of the circle)


def window_points(size):
    """For every pixel of a fisheye image: the window point (x, y) that shows it, and the radius in the circle."""
    axis = (np.arange(size) + 0.5) / size * 2.0 - 1.0
    a, b = np.meshgrid(axis, -axis)
    r = np.hypot(a, b)
    angle = np.minimum(r, 1.0) * np.pi / 2.0
    distance = DOME_RADIUS * LENS * np.sin(angle) / np.sqrt(np.cos(angle) ** 2 + (LENS * np.sin(angle)) ** 2)
    reach = distance / np.maximum(r, 1e-9)
    return a * reach, b * reach, r


def fisheye_pixel(x, y, size):
    """The pixel of the fisheye image shown at window point (x, y)."""
    d = np.hypot(x, y)
    if d < 1e-9:
        return size / 2.0, size / 2.0
    r = np.arctan2(d, LENS * np.sqrt(max(DOME_RADIUS ** 2 - d * d, 0.0))) / (np.pi / 2.0)
    return (x / d * r * 0.5 + 0.5) * size, (0.5 - y / d * r * 0.5) * size


def convert(source, size):
    """An ordinary picture covering window -R..R (R = DOME_RADIUS) -> the fisheye image the dome expects."""
    side = min(source.size)
    left, top = (source.width - side) // 2, (source.height - side) // 2
    src = np.asarray(source.convert("RGB").crop((left, top, left + side, top + side)), dtype=np.float32)
    x, y, _ = window_points(size * 2)                    # 2x supersampling
    u = np.clip((x / DOME_RADIUS * 0.5 + 0.5) * side - 0.5, 0, side - 1)
    v = np.clip((0.5 - y / DOME_RADIUS * 0.5) * side - 0.5, 0, side - 1)
    u0, v0 = np.floor(u).astype(int), np.floor(v).astype(int)
    u1, v1 = np.minimum(u0 + 1, side - 1), np.minimum(v0 + 1, side - 1)
    fu, fv = (u - u0)[..., None], (v - v0)[..., None]
    out = ((src[v0, u0] * (1 - fu) + src[v0, u1] * fu) * (1 - fv) +
           (src[v1, u0] * (1 - fu) + src[v1, u1] * fu) * fv)
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)


def template(size):
    s = size * 2
    x, y, r = window_points(s)
    out = np.zeros((s, s, 3), np.float32)
    out[:] = (222, 214, 204)                                             # side walls
    reach = 0.65 + (np.abs(y) - 0.55) * (DOME_RADIUS - 0.65) / (DOME_RADIUS - 0.55)      # the corner lines below
    floor = (y < -0.55) & (np.abs(x) <= reach)
    ceiling = (y > 0.55) & (np.abs(x) <= reach)
    back = (np.abs(x) <= 0.65) & (np.abs(y) <= 0.55)
    out[floor] = (214, 184, 150)
    out[ceiling] = (204, 220, 238)
    out[back] = (244, 236, 214)
    seen = np.maximum(np.abs(x), np.abs(y)) <= 1.0
    out[~seen] *= 0.72                                                   # only revealed from the sides
    pixel = 2.0 / s * DOME_RADIUS * LENS * np.pi / 2.0                    # window units per pixel near the middle
    grid = (np.abs(x / 0.25 - np.round(x / 0.25)) * 0.25 < pixel) | (np.abs(y / 0.25 - np.round(y / 0.25)) * 0.25 < pixel)
    out[grid] *= 0.82
    edge = ((np.abs(np.abs(x) - 0.65) < pixel * 2) & (np.abs(y) <= 0.55)) | \
           ((np.abs(np.abs(y) - 0.55) < pixel * 2) & (np.abs(x) <= 0.65))
    t = (np.abs(x) - 0.65) / (DOME_RADIUS - 0.65)                        # room corners running out to the viewer
    corner = (t >= 0) & (np.abs(np.abs(y) - (0.55 + t * (DOME_RADIUS - 0.55))) < pixel * 2.5)
    out[edge | corner] = (90, 70, 50)
    frame = np.abs(np.maximum(np.abs(x), np.abs(y)) - 1.0) < pixel * 3
    out[frame] = (205, 50, 45)
    out[r > 1.0] = (36, 36, 36)                                          # never seen
    image = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)
    draw = ImageDraw.Draw(image)

    def label(text, wx, wy, px=size // 44, colour=(40, 30, 20)):
        try:
            font = ImageFont.truetype("arialbd.ttf", px)
        except OSError:
            font = ImageFont.load_default()
        draw.text(fisheye_pixel(wx, wy, size), text, font=font, fill=colour, anchor="mm")

    label("BACK WALL", 0, 0)
    label("CEILING", 0, 0.78)
    label("FLOOR", 0, -0.78)
    label("LEFT WALL", -0.84, 0)
    label("RIGHT WALL", 0.84, 0)
    label("red line = window edge, looking straight in", 0, -0.93, size // 60, (150, 20, 20))
    label("darker band: only seen from the side", 0, -1.2, size // 60)
    draw.text((size / 2, size - size // 40), "black corners are never seen", fill=(190, 190, 190), anchor="mm")
    return image


# ---------------------------------------------------------------------------------------------------- built-ins
def room(kind, size=1536):
    """An ordinary one-point-perspective illustration covering window -R..R, ready for convert()."""
    image = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(image)
    R = DOME_RADIUS

    def p(x, y):
        return ((x / R * 0.5 + 0.5) * size, (0.5 - y / R * 0.5) * size)

    def poly(colour, *points):
        d.polygon([p(*q) for q in points], fill=colour)

    def box(colour, x0, y0, x1, y1, radius=0.0):
        a, b = p(x0, y1), p(x1, y0)
        d.rounded_rectangle([a, b], radius=radius / R * 0.5 * size, fill=colour)

    def disc(colour, x, y, rx, ry=None):
        ry = rx if ry is None else ry
        d.ellipse([p(x - rx, y + ry), p(x + rx, y - ry)], fill=colour)

    wall, side, floor, ceiling = {
        "living": ("#d9b98c", "#c4a376", "#8c5c3c", "#efe6d4"),
        "bedroom": ("#a9b6c9", "#95a2b6", "#7c6450", "#e9e7ee"),
        "kitchen": ("#e3ddc8", "#cfc8b2", "#6f7076", "#f1efe6"),
        "office": ("#c7ccd1", "#b2b8be", "#4a4f5a", "#e8eaec"),
        "shop": ("#eee9df", "#d9d3c6", "#9a9288", "#f6f4ef"),
        "cafe": ("#7d5a45", "#6b4c3a", "#4e3626", "#d9cbb5"),
    }[kind]
    board = tuple(int(int(floor[i:i + 2], 16) * 0.82) for i in (1, 3, 5))
    bx, by0, by1 = 0.72, -0.55, 0.68
    d.rectangle([0, 0, size, size], fill=side)
    poly(ceiling, (-R, R), (R, R), (bx, by1), (-bx, by1))
    poly(floor, (-R, -R), (R, -R), (bx, by0), (-bx, by0))
    box(wall, -bx, by0, bx, by1)
    for t in (-0.72, -0.36, 0.0, 0.36, 0.72):                              # floor boards
        d.line([p(t, by0), p(t * R / bx, -R)], fill=board, width=4)

    if kind == "living":
        box("#6b4430", -0.55, 0.12, -0.02, 0.52)
        box("#8fc0d6", -0.50, 0.16, -0.07, 0.48)
        box("#5f8f58", -0.50, 0.16, -0.07, 0.25)
        disc("#ffe08a", -0.18, 0.39, 0.045)
        box("#6d4a33", 0.20, -0.55, 0.62, 0.42)
        for row in range(4):
            for i in range(5):
                box(["#b5483b", "#3d6b73", "#e0a83a", "#55708f", "#d8d0c0"][(i + row) % 5],
                    0.235 + i * 0.07, -0.47 + row * 0.22, 0.29 + i * 0.07, -0.32 + row * 0.22)
        box("#35605b", -0.62, -0.38, 0.14, -0.14, 0.08)
        box("#3f6f6a", -0.66, -0.62, 0.18, -0.30, 0.06)
        box("#2c4f4b", -0.74, -0.68, -0.60, -0.26, 0.06)
        box("#2c4f4b", 0.12, -0.68, 0.26, -0.26, 0.06)
        box("#e0a83a", -0.55, -0.32, -0.36, -0.17, 0.04)
        box("#b5483b", -0.10, -0.32, 0.09, -0.17, 0.04)
        poly("#b03f3a", (-0.55, -0.74), (0.45, -0.74), (0.62, -0.98), (-0.74, -0.98))
        box("#3a2a20", 0.755, -0.70, 0.775, 0.12)
        poly("#ffe0a0", (0.70, 0.10), (0.83, 0.10), (0.88, -0.08), (0.65, -0.08))
    elif kind == "bedroom":
        box("#5d4535", -0.42, -0.40, 0.42, 0.02, 0.10)
        box("#ece8e2", -0.46, -0.66, 0.46, -0.24, 0.06)
        box("#c8574c", -0.48, -0.74, 0.48, -0.44, 0.05)
        box("#ffffff", -0.34, -0.30, -0.06, -0.14, 0.05)
        box("#ffffff", 0.06, -0.30, 0.34, -0.14, 0.05)
        for x in (-0.60, 0.50):
            box("#6b4b38", x, -0.58, x + 0.13, -0.32)
            poly("#ffe3ac", (x + 0.03, -0.12), (x + 0.10, -0.12), (x + 0.13, -0.26), (x, -0.26))
            box("#3a2a20", x + 0.058, -0.32, x + 0.072, -0.25)
        box("#f3efe6", -0.24, 0.14, 0.24, 0.50)
        disc("#d98c6a", -0.06, 0.30, 0.09)
        disc("#6f8f9f", 0.07, 0.35, 0.07)
        box("#7a5a44", -1.10, -0.95, -0.82, 0.30)
    elif kind == "kitchen":
        for i in range(5):
            box("#4f7a72", -0.70 + i * 0.28, 0.24, -0.44 + i * 0.28, 0.62)
            box("#4f7a72", -0.70 + i * 0.28, -0.55, -0.44 + i * 0.28, -0.14)
            box("#e8d9b0", -0.58 + i * 0.28, 0.27, -0.55 + i * 0.28, 0.36)
        box("#8a6a48", -0.72, -0.15, 0.72, -0.07)
        for i in range(14):
            box("#d4d0bf", -0.70 + i * 0.10, -0.06, -0.605 + i * 0.10, 0.22)
        box("#2f3034", -0.14, -0.53, 0.14, -0.15)
        box("#6d6f75", -0.10, -0.46, 0.10, -0.24)
        disc("#b8bcc2", 0.0, -0.01, 0.08, 0.06)
        disc("#d9584a", -0.46, -0.02, 0.06)
        box("#a57c52", -0.40, -0.82, 0.40, -0.74)
        box("#7c5a3a", -0.34, -1.05, -0.28, -0.82)
        box("#7c5a3a", 0.28, -1.05, 0.34, -0.82)
        disc("#e5b13d", 0.12, -0.70, 0.07, 0.045)
    elif kind == "office":
        box("#9fc3de", -0.62, 0.02, -0.10, 0.52)
        for x in (-0.45, -0.28):
            box("#7d8f9d", x, 0.02, x + 0.015, 0.52)
        box("#f5f6f7", 0.10, 0.08, 0.58, 0.46)
        for i, h in enumerate((0.10, 0.17, 0.13, 0.24)):
            box("#3f7fbf", 0.16 + i * 0.10, 0.12, 0.22 + i * 0.10, 0.12 + h)
        for x in (-0.55, 0.12):
            box("#25272c", x + 0.10, -0.20, x + 0.36, -0.02, 0.02)
            box("#58a6d8", x + 0.12, -0.18, x + 0.34, -0.04)
            box("#25272c", x + 0.215, -0.27, x + 0.245, -0.20)
            box("#b58a5e", x, -0.32, x + 0.46, -0.26)
            box("#7a7f88", x + 0.03, -0.62, x + 0.07, -0.32)
            box("#7a7f88", x + 0.39, -0.62, x + 0.43, -0.32)
            box("#2d3a52", x + 0.14, -0.66, x + 0.32, -0.40, 0.07)
        for x in (-0.55, 0.0, 0.55):
            poly("#ffffff", (x - 0.14, 0.86), (x + 0.14, 0.86), (x + 0.18, 0.98), (x - 0.18, 0.98))
    elif kind == "shop":
        goods = ["#c8473d", "#2f6f9f", "#e0a43a", "#4f8a52", "#7a4f8f", "#e8e2d4"]
        for row in range(4):
            yy = -0.42 + row * 0.26
            box("#8c7a66", -0.68, yy - 0.04, 0.68, yy)
            for i in range(14):
                box(goods[(i * 3 + row) % 6], -0.65 + i * 0.094, yy, -0.59 + i * 0.094, yy + 0.10 + 0.05 * ((i + row) % 3), 0.01)
        box("#3b4a5a", -0.20, -0.78, 0.55, -0.36)
        box("#d9c7a8", -0.24, -0.38, 0.59, -0.31)
        box("#22252b", 0.20, -0.31, 0.40, -0.17, 0.02)
        for x in (-1.05, 0.82):
            box("#6f5d4c", x, -0.90, x + 0.22, 0.34)
            for row in range(4):
                box(goods[(row * 2 + 1) % 6], x + 0.03, -0.78 + row * 0.27, x + 0.19, -0.62 + row * 0.27)
    else:  # cafe
        box("#1f2a24", -0.55, 0.14, 0.12, 0.54)
        for row, w in enumerate((0.50, 0.40, 0.46, 0.32)):
            box("#d8e0d4", -0.50, 0.44 - row * 0.08, -0.50 + w, 0.465 - row * 0.08)
        box("#3f2c1f", 0.18, -0.55, 0.68, -0.12)
        box("#c9a878", 0.15, -0.13, 0.71, -0.07)
        box("#b9bec4", 0.32, -0.07, 0.56, 0.16, 0.03)
        for x in (-0.46, 0.14):
            disc("#caa46f", x, -0.48, 0.19, 0.045)
            box("#2a1d14", x - 0.018, -0.88, x + 0.018, -0.50)
            disc("#f2ede4", x - 0.06, -0.43, 0.032)
            for sx in (-0.30, 0.22):
                box("#4a2f22", x + sx, -0.70, x + sx + 0.09, -0.62)
                box("#4a2f22", x + sx + (0.0 if sx < 0 else 0.07), -0.62, x + sx + (0.02 if sx < 0 else 0.09), -0.38)
        for x in (-0.35, 0.0, 0.35):
            d.line([p(x, 1.0), p(x, 0.70)], fill="#2a1d14", width=5)
            disc("#ffd98a", x, 0.66, 0.055)

    if kind in ("living", "bedroom"):                      # curtains just inside the window edges
        colour, shade = ("#9d3f3a", "#84332f") if kind == "living" else ("#4d5f80", "#3f4e6a")
        for sign in (-1, 1):
            poly(colour, (sign * 1.12, 1.15), (sign * 0.80, 1.15), (sign * 0.90, -1.15), (sign * 1.12, -1.15))
            poly(shade, (sign * 0.93, 1.15), (sign * 0.90, 1.15), (sign * 0.97, -1.15), (sign * 1.00, -1.15))
    return image


KINDS = ("living", "bedroom", "kitchen", "office", "shop", "cafe")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("template", "convert", "rooms"))
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--size", type=int)
    args = parser.parse_args()
    if args.command == "template":
        args.paths[0].parent.mkdir(parents=True, exist_ok=True)
        template(args.size or 1024).save(args.paths[0])
    elif args.command == "convert":
        if len(args.paths) != 2:
            parser.error("convert needs the picture and the output file")
        args.paths[1].parent.mkdir(parents=True, exist_ok=True)
        with Image.open(args.paths[0]) as source:
            convert(source, args.size or 1024).save(args.paths[1])
    else:
        args.paths[0].mkdir(parents=True, exist_ok=True)
        for kind in KINDS:
            convert(room(kind), args.size or 768).save(args.paths[0] / f"{kind}.png", optimize=True)
    print("written")


if __name__ == "__main__":
    main()
