"""V1.5: Audit Roads on an existing world's .blend, read-only (the file is opened, audited, never saved).

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_road_audit_world.py <file.blend> <report.json>

Writes the findings report to report.json (outside the world). Used on the disposable Castlefield V1.5 test copy.
"""
import json
import os
from pathlib import Path
import sys
import time

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
blend, report = sys.argv[sys.argv.index("--") + 1:][:2]
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.operators import road_engineering as RE  # noqa: E402
from blender_addon.services import road_audit as A  # noqa: E402

before = os.stat(blend).st_mtime_ns
bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
t0 = time.time()
roads, rails, water, ground, profiles, parts, notes = RE.gather(bpy.context)
findings = A.audit(roads, rails, water, ground, RE.config(), profiles) + A.deck_collision(parts)
doc = {"version": 1, "blend": Path(blend).name, "seconds": round(time.time() - t0, 2), "roads": len(roads),
       "rails": len(rails), "water": len(water), "bridge_joints": len(profiles), "bridge_parts": len(parts),
       "terrain_objects": sum(1 for o in bpy.context.scene.objects if RE._is_terrain(o)), "notes": notes,
       "summary": A.summary(findings), "findings": findings}
Path(report).write_text(json.dumps(doc, indent=1), encoding="utf-8")
assert os.stat(blend).st_mtime_ns == before, "the audited file must not change"
print(f"PASS: audited {len(roads)} roads, {len(rails)} railways, {len(water)} water bodies, {len(profiles)} bridge "
      f"joints in {doc['seconds']} s: {json.dumps(doc['summary'])}")
print("PASS: file unchanged (never saved)")
blender_addon.unregister()
