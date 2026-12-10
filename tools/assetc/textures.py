"""Source-v2 material -> DDS textures via bobbin_texc, with a content-hash cache.

Cache key = (compiler version, texc executable SHA-256 + --version, role, every input file's SHA-256 and map name,
all settings). Same input bytes and settings reuse the cached DDS without running the tool; a rebuilt tool or any
changed byte recompiles. Cached entries are re-hashed and re-validated on every hit.
"""
import hashlib
from pathlib import Path
import tempfile

from assetc import bounded, require, safe
from payloads import SRGB_FORMATS, validate_dds
from toolchain import COMPILER_VERSION, CompileError, cache_key, run_tool, tool_identity

TEXTURE_SOURCE_LIMIT = 256 << 20
ROLE_FORMATS = {"base": SRGB_FORMATS, "normal": {83}, "orm": {98}}


WINDOW_TYPES = ("residential", "living", "bedroom", "kitchen", "office", "shop", "cafe", "commercial")


def window_record(w):
    """V1.5: the validated, normalised `window` block of a material (same limits as the runtime's Revision.cpp)."""
    require(isinstance(w, dict) and set(w) - {"picture"} == {"type", "room_depth_m", "room_width_m", "room_height_m",
                                                             "lit_fraction", "seed", "mapping"},
            "window: type, room_depth_m, room_width_m, room_height_m, lit_fraction, seed, mapping (and picture)")
    require(w["type"] in WINDOW_TYPES, f"window type: one of {', '.join(WINDOW_TYPES)}")
    require(w["mapping"] in ("uv", "world"), "window mapping: uv or world")
    def num(key, lo, hi):
        v = float(w[key])
        require(lo <= v <= hi, f"window {key}: {lo}..{hi}")
        return round(v, 6)
    seed = w["seed"]
    require(isinstance(seed, int) and 0 <= seed <= 65535, "window seed: integer 0..65535")
    out = {"type": w["type"], "room_depth_m": num("room_depth_m", 1, 20), "room_width_m": num("room_width_m", 1, 20),
           "room_height_m": num("room_height_m", 2, 8), "lit_fraction": num("lit_fraction", 0, 1), "seed": seed,
           "mapping": w["mapping"]}
    if "picture" in w:      # the base texture is a picture (or a grid of pictures) seen behind the glass
        p = w["picture"]
        require(isinstance(p, dict) and set(p) == {"columns", "rows", "depth", "projection"},
                "window picture: columns, rows, depth, projection")
        for key in ("columns", "rows"):
            require(isinstance(p[key], int) and 1 <= p[key] <= 8, f"window picture {key}: integer 1..8")
        depth = float(p["depth"])
        require(0.1 <= depth <= 1.5, "window picture depth: 0.1..1.5")
        require(p["projection"] in ("dome", "flat"), "window picture projection: dome or flat")
        out["picture"] = {"columns": p["columns"], "rows": p["rows"], "depth": round(depth, 6),
                          "projection": p["projection"]}
    return out

def compile_texture(ctx, role, maps, settings):
    """maps: {map name: Path}; settings: dict of tool options. Returns (dds bytes, report)."""
    tool = ctx.tool("bobbin_texc")
    inputs = []
    for name in sorted(maps):
        data = bounded(maps[name], TEXTURE_SOURCE_LIMIT)
        inputs.append((name, hashlib.sha256(data).hexdigest()))
    settings = dict(settings, quality=ctx.texc_quality)
    key = cache_key("texture", COMPILER_VERSION, tool_identity(tool), role, inputs, settings)
    hit = ctx.cache_get("texture", key)
    if hit is not None:
        data, meta = hit
        info = validate_dds(data)
        if info["format"] in ROLE_FORMATS[role]:
            ctx.stats["texture_cache_hits"] += 1
            ctx.emit("texture", role=role, cache="hit", key=key)
            return data, dict(meta["report"], cache="hit")
    command = [tool, "--role", role, "--max-size", str(settings["max_size"]), "--quality", ctx.texc_quality,
               "--threads", str(ctx.texc_threads)]
    for name in sorted(maps):
        command += [f"--{name}", maps[name]]
    for option in ("alpha", "alpha_cutoff", "ao_const", "roughness_const", "metallic_const", "format", "ao_channel",
                   "roughness_channel", "metallic_channel", "normal_strength"):
        if option in settings:
            command += ["--" + option.replace("_", "-"), str(settings[option])]
    if settings.get("wrap") is False:  # V1.3 terrain splat: edge texels must not blend with the opposite edge
        command.append("--no-wrap")
    for flag in ("ao_invert", "roughness_invert", "metallic_invert", "normal_flip_green"):  # V1.4 (texc v3)
        if settings.get(flag):
            command.append("--" + flag.replace("_", "-"))
    if settings.get("normal_layout"):
        command += ["--normal-layout", settings["normal_layout"]]
    with tempfile.TemporaryDirectory(prefix="bobbin-tex-") as tmp:
        out = Path(tmp)/"out.dds"
        ctx.emit("texture", role=role, cache="miss", key=key)
        report = run_tool(command + ["--out", out], timeout=3600)
        data = out.read_bytes()
    info = validate_dds(data)
    if info["format"] not in ROLE_FORMATS[role] or report.get("sha256") != hashlib.sha256(data).hexdigest():
        raise CompileError(f"bobbin_texc produced an unexpected {role} texture")
    report.pop("sources", None)  # absolute paths do not belong in the cache metadata
    ctx.cache_put("texture", key, data, {"report": report, "inputs": inputs, "settings": settings})
    ctx.stats["texture_compiles"] += 1
    return data, dict(report, cache="miss")


def compile_material(ctx, root, material):
    """Return (runtime material record without digests, {role: dds payload})."""
    textures = material.get("textures") or {}
    size = material.get("max_size", 1024)
    path = lambda key: safe(root, textures[key]) if textures.get(key) else None  # noqa: E731
    out = {}
    base = path("base")
    if base is not None:
        settings = {"max_size": size, "alpha": material["alpha"]}
        if material["alpha"] == "mask":
            settings["alpha_cutoff"] = material["alpha_cutoff"]
        out["base"] = compile_texture(ctx, "base", {"base": base}, settings)[0]
    normal = path("normal")
    if normal is not None:
        settings = {"max_size": size}
        strength = float(material.get("normal_strength", 1.0))
        if strength != 1.0:  # V1.3 ADR-022 (only written when not 1: older cache keys are unchanged)
            settings["normal_strength"] = strength
        nopt = material.get("normal_options") or {}      # V1.4: DirectX normals, explicit layouts (DXT5nm)
        if nopt.get("flip_green"):
            settings["normal_flip_green"] = True
        if nopt.get("layout") and nopt["layout"] != "auto":
            settings["normal_layout"] = nopt["layout"]
        out["normal"] = compile_texture(ctx, "normal", {"normal": normal}, settings)[0]
    orm = path("orm")
    channels = {k: path(k) for k in ("ao", "roughness", "metallic") if textures.get(k)}
    if orm is not None:
        require(not channels, "material textures: orm excludes separate ao/roughness/metallic maps")
        osettings = {"max_size": size}
        for role, op in (material.get("channel_ops") or {}).items():   # V1.4: inverted channels of a packed map
            if op.get("invert"):
                osettings[f"{role}_invert"] = True
        out["orm"] = compile_texture(ctx, "orm", {"orm": orm}, osettings)[0]
    elif channels:
        # The runtime multiplies the ORM texture by the material's roughness/metallic factors (glTF), so a channel
        # without a map is 1, not the factor: V1.2 wrote the factor here and the shader applied it twice
        # (roughness 0.5 became 0.25; V1.3 defect A06).
        settings = {"max_size": size, "ao_const": 1.0, "roughness_const": 1.0, "metallic_const": 1.0}
        for role, channel in (material.get("channels") or {}).items():
            require(role in channels, f"material channels: {role} has no {role} map")
            if int(channel) != 0:
                settings[f"{role}_channel"] = int(channel)
        for role, op in (material.get("channel_ops") or {}).items():   # V1.4: e.g. gloss -> roughness
            require(role in channels, f"material channel_ops: {role} has no {role} map")
            if op.get("invert"):
                settings[f"{role}_invert"] = True
        out["orm"] = compile_texture(ctx, "orm", channels, settings)[0]
    terrain = material.get("terrain")
    if terrain:  # V1.3 ADR-024: layered terrain - the splat weights compile like ORM data (BC7, linear)
        layers, tiles = terrain["layers"], terrain["tile_m"]
        require(1 <= len(layers) <= 4 and len(tiles) == len(layers), "terrain: one tile size per layer (1-4 layers)")
        require(material["id"] not in layers, "terrain: a terrain material cannot be its own layer")
        splat = safe(root, terrain["splat"]) if terrain.get("splat") else None
        require(splat is not None or len(layers) == 1, "terrain: several layers need a splat image")
        if splat is not None:
            out["splat"] = compile_texture(ctx, "orm", {"orm": splat}, {"max_size": max(size, 1024), "wrap": False})[0]
    record = {k: material[k] for k in ("name", "base_color", "metallic", "roughness", "alpha", "alpha_cutoff",
                                       "surface")}
    if terrain:
        record["terrain"] = {"layers": list(terrain["layers"]), "tile_m": [float(t) for t in terrain["tile_m"]]}
    if material.get("variation"):  # V1.4 Phase T.7: procedural world-space surface variation (runtime shader)
        v = material["variation"]
        record["variation"] = {k: round(min(max(float(v[k]), 0.0), 1.0), 6) for k in ("macro", "wear", "damp", "detail")}
        record["variation"]["scale_m"] = round(min(max(float(v["scale_m"]), 0.5), 500.0), 6)
        record["variation"]["seed"] = int(v["seed"]) & 0xFFFF
    if material.get("window"):  # V1.5 native interior-mapped Window material (runtime shader, no textures)
        record["window"] = window_record(material["window"])
        require(record["alpha"] == "opaque", "window materials are opaque (the glass is shaded, not blended)")
        require("picture" not in record["window"] or "base" in out, "window picture needs a base colour image")
    if material.get("uv_transforms"):  # V1.4: per-texture UV transforms (only when the textures' transforms differ)
        record["uv_transforms"] = {k: [[float(x) for x in row] for row in m] for k, m in material["uv_transforms"].items()}
    if material.get("emissive"):  # V1.2 ADR-021: optional, only written when non-zero (older records unchanged)
        record["emissive"] = float(material["emissive"])
    return record, out
