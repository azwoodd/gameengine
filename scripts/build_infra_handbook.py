#!/usr/bin/env python3
"""Generate the infrastructure modelling handbook and the dimension register (V1.4 brief §30, §31) from the
machine-readable data, so documentation and data never disagree:

  data/infrastructure/dimensions.json        -> docs/v1.4/DIMENSION_REGISTER.md
  data/infrastructure/profiles/*.json        -> docs/v1.4/handbook/INFRASTRUCTURE_HANDBOOK.md
                                                 docs/v1.4/handbook/img/<profile>.svg (cross-sections, plans)

    python3 scripts/build_infra_handbook.py          # write
    python3 scripts/build_infra_handbook.py --check  # exit 1 if the committed files are out of date
"""
import argparse
import html
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "infrastructure"
OUT = ROOT / "docs" / "v1.4"
HB = OUT / "handbook"

FAMILY_ORDER = ["road", "kerb", "pavement", "marking", "railway", "sleeper", "ballast", "turnout", "tram", "viaduct",
                "steel_bridge", "concrete_bridge", "canal", "towpath", "retaining_wall", "pedestrian", "scale"]
FAMILY_TITLE = {"road": "Roads", "kerb": "Kerbs", "pavement": "Pavements", "marking": "Road markings",
                "railway": "Railway track", "sleeper": "Sleepers", "ballast": "Ballast", "turnout": "Railway turnouts",
                "tram": "Tramway", "viaduct": "Brick viaducts", "steel_bridge": "Steel bridges",
                "concrete_bridge": "Concrete bridges", "canal": "Canal walls", "towpath": "Towpaths",
                "retaining_wall": "Retaining walls", "pedestrian": "Pedestrian infrastructure",
                "scale": "Scale references", "datum": "Project datum", "masonry": "Masonry"}
SLOT_COLOURS = ["#6b7280", "#b45309", "#2563eb", "#059669", "#7c3aed", "#dc2626"]


def fmt(v, unit):
    if v is None:
        return "-"
    if isinstance(v, dict):
        return ", ".join(f"{k} {fmt(x, unit)}" for k, x in v.items())
    if isinstance(v, list):
        return " x ".join(fmt(x, unit) for x in v)
    if unit == "m" and isinstance(v, (int, float)):
        return f"{v * 1000:.1f} mm" if abs(v) < 1 else f"{v:g} m"
    if unit == "ratio" and isinstance(v, (int, float)):
        return f"{v:.4g}" + (f" (1 in {1 / v:.4g})" if v else "")
    return f"{v} {unit or ''}".strip()


def register_md(doc):
    lines = ["# Dimension source register (V1.4)", "",
             "Generated from `data/infrastructure/dimensions.json` by `scripts/build_infra_handbook.py`. "
             "WorldBuilder and the component profiles read the JSON; edit it there, then regenerate.", "",
             "**Read the category and status before relying on a value.** The brief asks that assumptions are "
             "never presented as verified standards:", ""]
    for k, v in doc["categories"].items():
        lines.append(f"* **{k}**: {v}")
    lines += [""]
    for k, v in doc["statuses"].items():
        lines.append(f"* status **{k}**: {v}")
    lines += ["", f"> {doc['note']}", ""]
    fams = {}
    for d in doc["dimensions"]:
        fams.setdefault(d["family"], []).append(d)
    for fam in sorted(fams, key=lambda f: (FAMILY_ORDER.index(f) if f in FAMILY_ORDER else 99, f)):
        lines += [f"## {FAMILY_TITLE.get(fam, fam.title())}", "", "| Key | Value | Category | Status | Sources | Note |",
                  "|---|---|---|---|---|---|"]
        for d in fams[fam]:
            src = ", ".join(f"[{s}]" for s in d["sources"])
            val = fmt(d["value"], d["unit"])
            if d.get("range"):
                val += f" (range {fmt(d['range'][0], d['unit'])} - {fmt(d['range'][1], d['unit'])})"
            lines.append(f"| `{d['key']}` | {val} | {d['category']} | {d['status']} | {src} | {d['note']} |")
        lines.append("")
    lines += ["## Sources", ""]
    for k, s in doc["sources"].items():
        lines.append(f"* [{k}] {s['title']}" + (f" - <{s['url']}>" if s.get("url") else ""))
    return "\n".join(lines) + "\n"


# ---- diagrams -------------------------------------------------------------------------------------------------
def svg_section(prof):
    cs = prof.get("cross_section")
    if not cs:
        return None
    pts = cs["points"]
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    w, h = max(xs) - min(xs) or 1.0, max(zs) - min(zs) or 0.2
    W, H, pad = 640, 320, 50
    s = min((W - 2 * pad) / w, (H - 2 * pad) / max(h, w * 0.08))
    ox, oz = pad - min(xs) * s, H - pad + min(zs) * s
    P = lambda x, z: (round(ox + x * s, 1), round(oz - z * s, 1))  # noqa: E731
    slots = list(dict.fromkeys(cs["slots"]))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           f'font-family="sans-serif" font-size="12">',
           f'<rect width="{W}" height="{H}" fill="#fbfbf8"/>',
           f'<text x="10" y="18" font-weight="bold">{html.escape(prof["title"])} - cross-section (X across, Z up, metres)</text>']
    if cs["closed"]:
        d = " ".join(f"{a},{b}" for a, b in (P(*p) for p in pts))
        out.append(f'<polygon points="{d}" fill="#e5e7eb" stroke="none"/>')
    segs = len(pts) - (0 if cs["closed"] else 1)
    for k in range(segs):
        a, b = P(*pts[k]), P(*pts[(k + 1) % len(pts)])
        col = SLOT_COLOURS[slots.index(cs["slots"][k]) % len(SLOT_COLOURS)]
        out.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" stroke="{col}" stroke-width="3"/>')
    o = P(0, 0)
    out.append(f'<circle cx="{o[0]}" cy="{o[1]}" r="5" fill="#dc2626"/>'
               f'<text x="{o[0] + 8}" y="{o[1] - 8}" fill="#dc2626">origin</text>')
    a, b = P(min(xs), min(zs)), P(max(xs), min(zs))
    out.append(f'<line x1="{a[0]}" y1="{H - 18}" x2="{b[0]}" y2="{H - 18}" stroke="#111"/>'
               f'<text x="{(a[0] + b[0]) / 2 - 30}" y="{H - 4}">{w * 1000:.0f} mm</text>')
    c, d2 = P(max(xs), min(zs)), P(max(xs), max(zs))
    out.append(f'<line x1="{W - 18}" y1="{c[1]}" x2="{W - 18}" y2="{d2[1]}" stroke="#111"/>'
               f'<text x="{W - 60}" y="{(c[1] + d2[1]) / 2}">{h * 1000:.0f} mm</text>')
    for n, sl in enumerate(slots):
        out.append(f'<rect x="12" y="{30 + n * 16}" width="12" height="4" fill="{SLOT_COLOURS[n % len(SLOT_COLOURS)]}"/>'
                   f'<text x="30" y="{36 + n * 16}">{html.escape(sl)}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def svg_plan(prof):
    """Plan view (X across, Y forward) with connectors, for components without a cross-section."""
    conns = prof["connectors"]
    pts = [c["position"] for c in conns] or [[0, 0, 0]]
    xs, ys = [p[0] for p in pts] + [0], [p[1] for p in pts] + [0]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    W, H, pad = 480, 360, 60
    s = (min(W, H) - 2 * pad) / span
    ox, oy = W / 2 - (min(xs) + max(xs)) / 2 * s, H / 2 + (min(ys) + max(ys)) / 2 * s
    P = lambda x, y: (round(ox + x * s, 1), round(oy - y * s, 1))  # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           f'font-family="sans-serif" font-size="12">', f'<rect width="{W}" height="{H}" fill="#fbfbf8"/>',
           f'<text x="10" y="18" font-weight="bold">{html.escape(prof["title"])} - plan (X across, Y forward)</text>']
    o = P(0, 0)
    out.append(f'<line x1="{o[0]}" y1="{o[1]}" x2="{o[0] + 40}" y2="{o[1]}" stroke="#dc2626" stroke-width="2"/>'
               f'<text x="{o[0] + 44}" y="{o[1] + 4}" fill="#dc2626">+X</text>'
               f'<line x1="{o[0]}" y1="{o[1]}" x2="{o[0]}" y2="{o[1] - 40}" stroke="#16a34a" stroke-width="2"/>'
               f'<text x="{o[0] - 8}" y="{o[1] - 46}" fill="#16a34a">+Y</text>'
               f'<circle cx="{o[0]}" cy="{o[1]}" r="5" fill="#111"/>')
    for c in conns:
        p = P(c["position"][0], c["position"][1])
        q = (round(p[0] + c["forward"][0] * 30, 1), round(p[1] - c["forward"][1] * 30, 1))
        out.append(f'<line x1="{p[0]}" y1="{p[1]}" x2="{q[0]}" y2="{q[1]}" stroke="#2563eb" stroke-width="3"/>'
                   f'<circle cx="{p[0]}" cy="{p[1]}" r="4" fill="#2563eb"/>'
                   f'<text x="{p[0] + 8}" y="{p[1] + 14}" fill="#2563eb">{html.escape(c["name"])}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


INTRO = """# Infrastructure modelling handbook (Bobbin Mill / WorldBuilder V1.4)

This handbook tells you exactly what to model so that WorldBuilder can assemble, adapt, place, validate and publish
your infrastructure. You model the geometry and materials; WorldBuilder never stretches what must keep its size.

* Component sheets below are generated from `data/infrastructure/profiles/*.json` (machine-readable, the same files
  WorldBuilder validates against). Every dimension cites `docs/v1.4/DIMENSION_REGISTER.md`: check its **category**
  and **status** - many values are configurable defaults or unverified pending the primary standards.
* Templates: **WorldBuilder > Infrastructure > Create Template** builds an editable Blender scene for any sheet
  (reference geometry, dimension guides, connector empties, a scale figure). Replace the reference geometry with
  yours, keep the empties, then **Register Asset**.

## 1. Units, axes, origin

| Rule | Value |
|---|---|
| Units | metres, 1:1 (Blender Unit Scale 1.0, never scale objects to fit - model at size) |
| Up | Blender **+Z** |
| Forward | **+Y** along the length of linear components (roads, rails, walls, decks) |
| Across | **+X** across the width (for kerbs and walls +X points away from the road / water) |
| Origin | as each sheet states (always on the connection or running surface, never the bounding-box centre by accident) |
| Transforms | apply rotation and scale (Ctrl+A) before registering; object scale must be 1 |

These match WorldBuilder's export: Blender +Z up / +Y forward become glTF +Y up / -Z forward automatically, so you
never author in glTF axes.

## 2. Naming

| What | Convention | Example |
|---|---|---|
| Asset object / collection | `<family>_<variant>_<version>` lower case | `kerb_hb2_worn_v2` |
| Connector empties | `CONN_<name>`; +Y of the empty = the connector direction, +Z up | `CONN_start`, `CONN_end` |
| Collision proxy | child mesh `COL_<name>` (when the sheet asks for a proxy) | `COL_pier_box` |
| LODs | children `LOD1_<name>`, `LOD2_<name>` (about 50 % and 20 % of the triangles) | `LOD1_sleeper` |
| Cross-section curve (sweeps) | child curve `PROFILE` in the X-Z plane | `PROFILE` |
| Materials | named after the sheet's material slots | `concrete`, `rail_head` |

## 3. Kinds of component

| Kind | What WorldBuilder does with it | Examples |
|---|---|---|
| sweep | extrudes your cross-section along a curve; length comes from the curve | rails, ballast, canal walls |
| deformable_section | rebuilds a surface between edges at any width; UVs stay in world metres | carriageway, footway, towpath |
| rigid_module | places whole copies end to end (fixed size, never scaled) | kerb units |
| instance | places many copies drawn with GPU instancing | sleepers, paving flags, bollards |
| assembly | builds a structure from parts and parameters (span, rise, pier positions) | viaduct span, girder span |
| junction | a parameterised or custom piece joining several connectors | turnouts, road junctions |

**Fixed vs adjustable.** A *fixed* dimension is the physical size of a product (kerb 125 x 255 x 915 mm, brick
215 x 102.5 x 65 mm, sleeper): WorldBuilder never scales it - a narrower road uses the same kerbs. An *adjustable*
dimension has a range; WorldBuilder rebuilds geometry for it (road width, wall height, span) and keeps texture
scale constant through world-metre UVs.

## 4. Connection points

Each connector is an empty `CONN_<name>` at the exact joint: position on the running surface / joint plane, +Y
pointing *out of* the component (the direction the next piece continues), +Z up. Two components connect when
their connectors have compatible types (listed on each sheet), opposite forward vectors and the same position.
Placement tools snap connector to connector.

## 5. Materials, UVs, texel density

* One material per slot named on the sheet; slots let WorldBuilder swap materials (weathered/new) without touching
  geometry.
* **world_metres** UVs: 1 UV unit = the slot's `metres_per_repeat`; textures keep physical scale whatever the
  length or width. Use for continuous surfaces (asphalt, ballast, brick walls).
* **trim**: a trim sheet strip (WorldBuilder > Atlas Regions > Add Trim Strips); faces keep their length along U.
* **unique**: an unwrapped asset with its own texture (sleepers, flags).
* Texel density targets on each sheet (px per metre) keep neighbouring assets consistent. Bricks and setts must
  never be stretched: their courses come from the texture scale, not the mesh.
* Use physically plausible PBR values; do not bake directional shadows into base colour. Variation (dirt, damp,
  wear) belongs in masks and the material's Surface variation settings.

## 6. Collision

Follow the sheet: `mesh` (exact surface - roads, walls, decks), `box`/`convex` (simple repeated units),
`proxy` (a child `COL_` mesh), `none` (decoration carried by another surface - rails, sleepers, flags).
Never let two collision surfaces overlap where a vehicle drives.

## 7. LODs

Repeated and distant components need LODs: children `LOD1_`, `LOD2_` at roughly 50 % and 20 % triangles, same
silhouette, same UV layout and materials. Sheets give suggested switch distances.

## 8. Export and registration

No manual export or JSON editing: select the asset (object or collection) and use **WorldBuilder >
Infrastructure > Register Asset**. WorldBuilder measures it, reads the connectors, collision and LOD children,
validates it against the sheet (dimensions, connectors, slots, UVs) and adds it to your infrastructure library
(`infrastructure_library.json` next to your kit .blend). Problems are listed with the fix; warnings are kept with
the asset. Registered assets can replace placeholders and reference geometry in the proving ground.

## 9. First-kit checklist

1. Kerb HB2 (rigid) with LOD1 - connectors start/end.
2. Footway surface material (600 mm flags, world metres 1.2 m).
3. Asphalt material (world metres 4 m) with a separate road-paint trim.
4. Running rail profile (PROFILE curve) and rail_head / rail_side materials.
5. Concrete sleeper (instance) with LOD1/LOD2 - rail-seat connectors.
6. Ballast material.
7. One masonry viaduct span kit: arch ring, spandrel, pier, parapet, coping (brick 215 x 65 courses).
8. Canal wall section with coping (PROFILE curve) and towpath setts material.
9. Scale check in the proving ground: person 1.75 m, car 4.2 m, at eye height and vehicle camera.
10. Visual approval in the engine by you - the automated checks never approve artwork.

---

# Component sheets
"""


def sheet(prof, register):
    pid = prof["id"]
    lines = [f"## {prof['title']} (`{pid}`)", "",
             f"**Family:** {FAMILY_TITLE.get(prof['family'], prof['family'])}  **Kind:** {prof['kind']}  "
             f"**Profile version:** {prof['version']}", "", prof["use"], "",
             f"**Origin:** {prof['frame']['origin']}. Axes: +Z up, +Y forward, +X across (metres).", ""]
    img = "img/" + pid + ".svg"
    lines += [f"![{pid}]({img})", ""]
    lines += ["| Dimension | Value | Fixed | Range | Register | Category / status |", "|---|---|---|---|---|---|"]
    for name, d in prof["dimensions"].items():
        ref = d.get("ref")
        reg = register.get(ref) if ref else None
        cat = f"{reg['category']} / {reg['status']}" if reg else ("-" if not ref else "missing!")
        rng = f"{fmt(d['range'][0], 'm' if name not in ('crossfall', 'inclination', 'batter', 'side_slope', 'crossing_angle') else 'ratio')} - " \
              f"{fmt(d['range'][1], 'm' if name not in ('crossfall', 'inclination', 'batter', 'side_slope', 'crossing_angle') else 'ratio')}" \
            if d.get("range") else "-"
        unit = "ratio" if name in ("crossfall", "inclination", "batter", "side_slope", "crossing_angle") else "m"
        val = fmt(d.get("value"), unit)
        note = f" ({d['note']})" if d.get("note") else ""
        lines.append(f"| {name}{note} | {val} | {'yes' if d['fixed'] else 'no'} | {rng} | "
                     f"{'`' + ref + '`' if ref else '-'} | {cat} |")
    lines.append("")
    if prof.get("cross_section"):
        cs = prof["cross_section"]
        lines += [f"**Cross-section** ({'closed' if cs['closed'] else 'open'}, X-Z metres): "
                  + ", ".join(f"({x:g}, {z:g})" for x, z in cs["points"]), ""]
    if prof["connectors"]:
        lines += ["| Connector | Position | Forward | Type | Joins |", "|---|---|---|---|---|"]
        for c in prof["connectors"]:
            note = f" ({c['note']})" if c.get("note") else ""
            lines.append(f"| `CONN_{c['name']}`{note} | {c['position']} | {c['forward']} | {c['type']} | "
                         f"{', '.join(c.get('compatible', [])) or '-'} |")
        lines.append("")
    lines += ["| Material slot | Purpose | UVs | Repeat | Texel density |", "|---|---|---|---|---|"]
    for s in prof["material_slots"]:
        lines.append(f"| `{s['name']}` | {s['purpose']} | {s['uv']} | "
                     f"{str(s['metres_per_repeat']) + ' m' if s.get('metres_per_repeat') else '-'} | "
                     f"{str(int(s['texel_density_px_per_m'])) + ' px/m' if s.get('texel_density_px_per_m') else '-'} |")
    lines.append("")
    col = prof["collision"]
    lods = ", ".join(f"{int(l['ratio'] * 100)} % at {l.get('distance_m', '?')} m" for l in prof["lods"]) or "none needed"
    stretch = ", ".join(prof["transforms"]["stretch"]) or "none (fixed size)"
    pl = prof["placement"]
    lines += [f"* **Collision:** {col['mode']}" + (f" - {col['note']}" if col.get("note") else ""),
              f"* **LODs:** {lods}",
              f"* **Permitted transformations:** WorldBuilder may adapt along {stretch}; mirror "
              f"{'allowed' if prof['transforms']['mirror'] else 'not allowed'}.",
              f"* **Placement:** {pl['mode']}" + (f", every {pl['spacing_m']} m" if pl.get("spacing_m") else "")
              + (f", aligned to {pl['align']}" if pl.get("align") else "")
              + (f", snaps to {', '.join(pl['snap'])}" if pl.get("snap") else "")]
    if prof.get("compatible_with"):
        lines.append(f"* **Works with:** {', '.join('`' + c + '`' for c in prof['compatible_with'])}")
    for n in prof.get("notes", []):
        lines.append(f"* {n}")
    return "\n".join(lines) + "\n"


def build():
    doc = json.loads((DATA / "dimensions.json").read_text(encoding="utf-8"))
    register = {d["key"]: d for d in doc["dimensions"]}
    profiles = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((DATA / "profiles").glob("*.json"))]
    profiles.sort(key=lambda p: (FAMILY_ORDER.index(p["family"]) if p["family"] in FAMILY_ORDER else 99, p["id"]))
    files = {OUT / "DIMENSION_REGISTER.md": register_md(doc)}
    body = [INTRO]
    fam = None
    for p in profiles:
        if p["family"] != fam:
            fam = p["family"]
            body.append(f"\n# {FAMILY_TITLE.get(fam, fam)}\n")
        body.append(sheet(p, register))
        files[HB / "img" / (p["id"] + ".svg")] = svg_section(p) or svg_plan(p)
    files[HB / "INFRASTRUCTURE_HANDBOOK.md"] = "\n".join(body)
    return files


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--check", action="store_true")
    args = a.parse_args(argv)
    files = build()
    stale = []
    for path, text in files.items():
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    if args.check and stale:
        print("out of date (run scripts/build_infra_handbook.py):\n  " + "\n  ".join(stale))
        return 1
    print(f"{len(files)} file(s) {'checked' if args.check else 'written'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
