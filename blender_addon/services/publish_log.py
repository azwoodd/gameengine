# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent publish log and readable diagnostics (V1.3, brief §14). Pure Python (no bpy).

Every publish attempt - refused before compiling, failed, cancelled or published - is appended to
<world>/source/worldbuilder/publish-log.jsonl with its full error text, the asset/material it concerns, the Blender
objects involved, per-stage timings and compile statistics. The full compiler output of the last runs is kept in
<world>/source/worldbuilder/logs/. V1.2 showed only 280 characters of the message (often progress JSON) and the
user had to read Python task objects to find the compiler error."""
import json
import re
import textwrap
import time
from pathlib import Path

LOG_NAME = "publish-log.jsonl"
MAX_LOG_BYTES = 4 << 20       # the JSONL file is trimmed to its newest half beyond this
KEEP_OUTPUT_FILES = 20        # full compiler output files kept in logs/
_MESH = re.compile(r"\bmesh (.+?)(?: slot \d+)?:")
_MATERIAL = re.compile(r"\bmaterial (.+?)(?: (?:Base Color|Metallic|Roughness|Alpha|Normal|Occlusion))?:")


def wb_dir(root):
    return Path(root) / "source" / "worldbuilder"


def append(root, entry):
    """Append one entry (dict) to the world's publish log. Never raises (logging must not break publishing)."""
    try:
        path = wb_dir(root) / LOG_NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(entry, sort_keys=True, default=str) + "\n"
        if path.is_file() and path.stat().st_size + len(line) > MAX_LOG_BYTES:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines(True)
            path.write_text("".join(lines[len(lines) // 2:]), encoding="utf-8")
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
        return path
    except OSError:
        return None


def read(root, limit=50):
    path = wb_dir(root) / LOG_NAME
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def save_output(root, stamp, stdout_lines, stderr_lines):
    """Write the compiler's full stdout/stderr to logs/publish-<stamp>.log; keep the newest KEEP_OUTPUT_FILES."""
    try:
        folder = wb_dir(root) / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"publish-{stamp}.log"
        path.write_text("== stdout ==\n" + "\n".join(stdout_lines) + "\n== stderr ==\n" + "\n".join(stderr_lines) + "\n",
                        encoding="utf-8")
        files = sorted(folder.glob("publish-*.log"))
        for old in files[:-KEEP_OUTPUT_FILES]:
            old.unlink()
        return path
    except OSError:
        return None


def names_in_problems(problems):
    """(mesh names, material names) mentioned by gather/validation problems ("mesh X slot k: ...",
    "material Y Metallic: ...")."""
    meshes, materials = set(), set()
    for p in problems:
        for m in _MESH.finditer(p):
            meshes.add(m.group(1))
        for m in _MATERIAL.finditer(p):
            materials.add(m.group(1))
    return meshes, materials


def stage_durations(marks, started, finished):
    """marks: {event name: (first monotonic time, last monotonic time)} from the progress stream -> seconds per
    stage: preflight (start .. preflight passed), textures (first .. last texture event), meshes (first .. last
    asset event), finish (last event .. end) and total."""
    out = {"total": round(max(0.0, finished - started), 3)}
    pre = marks.get("preflight passed")
    if pre:
        out["preflight"] = round(pre[0] - started, 3)
    for key, name in (("texture", "textures"), ("asset", "meshes")):
        if key in marks:
            first, last = marks[key]
            out[name] = round(max(0.0, last - first), 3)
    return out


def report_text(entry):
    """Plain-text diagnostic report for the clipboard / bug reports."""
    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(entry.get("time", time.time())))
    lines = [f"WorldBuilder publish report ({entry.get('worldbuilder', '?')}, Blender {entry.get('blender', '?')})",
             f"time: {when}", f"world: {entry.get('world', '?')}",
             f"mode: {entry.get('mode', '?')} scope: {entry.get('scope', '?')}",
             f"status: {entry.get('status', '?')} (exit {entry.get('exit')})"]
    if entry.get("revision"):
        lines.append(f"revision: {entry['revision']}")
    if entry.get("message"):
        lines.append("message:")
        lines += ["  " + l for l in textwrap.wrap(str(entry["message"]), 110) or [""]]
    for p in entry.get("problems", [])[:200]:
        lines.append("  - " + str(p))
    subject = entry.get("subject")
    if subject:
        lines.append(f"concerns: {subject.get('kind')} {subject.get('id')}" + (f" ({subject['name']})" if subject.get("name") else ""))
    if entry.get("objects"):
        lines.append("Blender objects: " + ", ".join(entry["objects"][:50]))
    if entry.get("materials"):
        lines.append("Blender materials: " + ", ".join(entry["materials"][:50]))
    if entry.get("stages"):
        lines.append("stages (s): " + ", ".join(f"{k} {v}" for k, v in entry["stages"].items()))
    if entry.get("stats"):
        lines.append("compile: " + ", ".join(f"{k} {v}" for k, v in sorted(entry["stats"].items())))
    if entry.get("summary"):
        lines.append("summary: " + ", ".join(f"{k} {v}" for k, v in entry["summary"].items()))
    if entry.get("output_file"):
        lines.append(f"full compiler output: {entry['output_file']}")
    if entry.get("stderr_tail"):
        lines.append("last compiler lines:")
        lines += ["  " + l for l in entry["stderr_tail"][-15:]]
    return "\n".join(lines) + "\n"


def wrap_lines(text, width=60, limit=14):
    """Lines for the Blender panel (labels do not wrap)."""
    lines = []
    for para in str(text).splitlines() or [""]:
        lines += textwrap.wrap(para, width) or [""]
    if len(lines) > limit:
        lines = lines[:limit - 1] + [f"... {len(lines) - limit + 1} more line(s): use Copy Report"]
    return lines
