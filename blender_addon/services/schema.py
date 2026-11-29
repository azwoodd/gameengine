# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal JSON-schema checker for the keywords used by the bundled schemas (schemas/*.json).
Used as a pre-flight check before handing a manifest to tools/assetc/revision.py, which re-checks everything."""
import json
import math
from pathlib import Path

from .common import valid_uuid

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas"
_loaded = {}

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def load(name):
    if name not in _loaded:
        _loaded[name] = json.loads((SCHEMA_DIR / name).read_text("utf8"))
    return _loaded[name]


def _type_ok(value, kind):
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, TYPES[kind])


def errors(value, schema, where="$", out=None, limit=50):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if "const" in schema and value != schema["const"]:
        out.append(f"{where}: must equal {schema['const']!r}")
        return out
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{where}: must be one of {schema['enum']}")
        return out
    kinds = schema.get("type")
    if kinds is not None:
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not any(_type_ok(value, k) for k in kinds):
            out.append(f"{where}: expected {'/'.join(kinds)}")
            return out
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            out.append(f"{where}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            out.append(f"{where}: above maximum {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            out.append(f"{where}: must be > {schema['exclusiveMinimum']}")
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            out.append(f"{where}: must be < {schema['exclusiveMaximum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 1 << 30):
            out.append(f"{where}: string length out of range")
        if schema.get("format") == "uuid" and not valid_uuid(value):
            out.append(f"{where}: not a canonical UUID")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 1 << 30):
            out.append(f"{where}: {len(value)} items, allowed {schema.get('minItems', 0)}..{schema.get('maxItems', 'any')}")
        if "items" in schema:
            for i, item in enumerate(value):
                errors(item, schema["items"], f"{where}[{i}]", out, limit)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                out.append(f"{where}: missing {key}")
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                errors(item, props[key], f"{where}.{key}", out, limit)
            elif extra is False:
                out.append(f"{where}: unexpected field {key}")
            elif isinstance(extra, dict):
                errors(item, extra, f"{where}.{key}", out, limit)
    return out


def check_source_v2(manifest):
    return errors(manifest, load("source.v2.schema.json"))
