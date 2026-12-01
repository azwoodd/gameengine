"""MSH2/COL1/DDS semantic validators, the shaded GLB profile, tangent/normal generation, LODs and coordinates."""
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools/assetc"))
GOLDEN = ROOT/"fixtures/golden"

from assetc import basis, cell, compile_placement, validate_payload  # noqa: E402
from glbwrite import grid, uv_sphere, write_glb  # noqa: E402
from mesh2 import (assemble_msh2, compile_collision, generate_tangents, prepare_primitive, read_glb2,  # noqa: E402
                   smooth_normals)
from payloads import validate_col1, validate_dds, validate_msh2  # noqa: E402
from toolchain import Context, tools_available  # noqa: E402

NATIVE = tools_available()
SKIP = "native tools not built: cmake -S tools/native -B build/tools -G Ninja && cmake --build build/tools -j2"


# ---- synthetic payload builders ----------------------------------------------------------------------
def quad_vertices(n=2):
    p, nr, uv, idx = grid(n, 1.0)
    t = np.tile([1.0, 0, 0, 1.0], (len(p), 1))
    return np.concatenate([p, nr, t, uv], axis=1).astype(np.float32), idx.astype(np.uint32)


def msh2(lods=None, slots=(0,), vertices=None, indices=None):
    v, i = quad_vertices()
    vertices = v if vertices is None else vertices
    indices = i if indices is None else indices
    lods = lods or [(0.0, [(0, len(indices))])]
    return bytearray(assemble_msh2(vertices, indices, list(slots), lods))


def two_lod_mesh():
    v, i = quad_vertices()
    both = np.concatenate([i, i[:6]])
    return msh2([(0.0, [(0, len(i))]), (0.25, [(len(i), 6)])], indices=both)


VERTEX0 = 64 + 4 + 8 + 8  # one submesh, one LOD


def patched(data, offset, fmt, *values):
    data = bytearray(data)
    struct.pack_into(fmt, data, offset, *values)
    return bytes(data)


def col1_mesh():
    v, i = quad_vertices()
    return compile_collision("mesh", "cobble", v, i, [(0, len(i))])


def dds(fmt=99, width=8, height=8, mips=4, *, data_delta=0, **fields):
    from payloads import DDS_FORMATS, dds_mip_bytes
    header = bytearray(148)
    struct.pack_into("<4s7I", header, 0, b"DDS ", 124, fields.get("flags", 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000),
                     height, width, 0, fields.get("depth", 0), mips)
    struct.pack_into("<II4s", header, 76, fields.get("pf_size", 32), 0x4, fields.get("fourcc", b"DX10"))
    struct.pack_into("<II", header, 108, 0x1000, fields.get("caps2", 0))
    struct.pack_into("<5I", header, 128, fmt, fields.get("dimension", 3), fields.get("misc", 0),
                     fields.get("array", 1), fields.get("misc2", 0))
    sized = fmt if fmt in DDS_FORMATS else 99
    return bytes(header) + b"\0"*max(0, dds_mip_bytes(sized, max(width, 1), max(height, 1),
                                                       max(1, min(mips, 13))) + data_delta)


class MSH2Validator(unittest.TestCase):
    def test_valid(self):
        info = validate_msh2(msh2())
        self.assertEqual((info["vertices"], info["indices"], info["lods"]), (9, 24, 1))
        self.assertEqual(validate_payload(bytes(two_lod_mesh()))["lods"], 2)

    def test_malformed(self):
        good = bytes(msh2())
        two = bytes(two_lod_mesh())
        lod1 = 64 + 4 + 8 + 8
        cases = {
            "magic": b"MSH3" + good[4:],
            "version": patched(good, 4, "<I", 2),
            "zero vertices": patched(good, 8, "<I", 0),
            "vertex limit": patched(good, 8, "<I", 1_048_577),
            "index limit": patched(good, 12, "<I", 8_388_609),
            "too few indices": patched(good, 12, "<I", 2),
            "zero submeshes": patched(good, 16, "<I", 0),
            "65 submeshes": patched(good, 16, "<I", 65),
            "zero LODs": patched(good, 20, "<I", 0),
            "nine LODs": patched(good, 20, "<I", 9),
            "flags": patched(good, 24, "<I", 1),
            "reserved 28": patched(good, 28, "<I", 1),
            "reserved 60": patched(good, 60, "<I", 1),
            "huge counts": patched(good, 8, "<II", 0xffffffff, 0xffffffff),
            "truncated": good[:-1],
            "trailing": good + b"\0\0\0\0",
            "nan aabb": patched(good, 32, "<f", math.nan),
            "inf radius": patched(good, 56, "<f", math.inf),
            "min > max": patched(good, 32, "<f", 5.0),
            "radius too small": patched(good, 56, "<f", 0.1),
            "slot 64": patched(good, 64, "<I", 64),
            "LOD0 error": patched(good, 68, "<f", 0.5),
            "LOD reserved": patched(good, 72, "<I", 1),
            "range outside buffer": patched(good, 76, "<II", 3, 24),
            "range not triangles": patched(good, 76, "<II", 0, 23),
            "LOD0 empty submesh": patched(good, 76, "<II", 0, 0),
            "nonfinite vertex": patched(good, VERTEX0 + 4, "<f", math.nan),
            "position outside aabb": patched(good, VERTEX0, "<f", 3.0),
            "normal not unit": patched(good, VERTEX0 + 12, "<3f", 0, 0.5, 0),
            "tangent not unit": patched(good, VERTEX0 + 24, "<3f", 2, 0, 0),
            "tangent w": patched(good, VERTEX0 + 36, "<f", 0.5),
            "index range": good[:-4] + struct.pack("<I", 9),
            "decreasing error": patched(two, lod1, "<f", -0.0 - 1.0),
            "negative error": patched(two, lod1, "<f", -1e-3),
            "LOD1 range outside": patched(two, lod1 + 8, "<II", 28, 6),
        }
        # A decreasing error needs three LODs to be distinct from "negative": build one explicitly.
        v, i = quad_vertices()
        three = msh2([(0.0, [(0, 24)]), (0.5, [(24, 6)]), (0.25, [(24, 6)])],
                     indices=np.concatenate([i, i[:6]]))
        cases["non-monotonic errors"] = bytes(three)
        for name, payload in cases.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_payload(payload)


class COL1Validator(unittest.TestCase):
    def test_valid_kinds(self):
        v, i = quad_vertices()
        self.assertEqual(validate_col1(col1_mesh())["kind"], "mesh")
        box = compile_collision("box", "grass", v, i, [(0, len(i))])
        self.assertAlmostEqual(validate_col1(box)["half_extents"][1], 1e-3)  # flat mesh: 1 mm minimum
        p, n, uv, idx = uv_sphere(8, 16)
        sv = np.concatenate([p, n, np.tile([1.0, 0, 0, 1], (len(p), 1)), uv], axis=1).astype(np.float32)
        hull = validate_col1(compile_collision("convex", "metal", sv, idx, [(0, len(idx))]))
        self.assertTrue(4 <= hull["points"] <= 256)
        with self.assertRaisesRegex(ValueError, "three-dimensional"):
            compile_collision("convex", "metal", v, i, [(0, len(i))])

    def test_compiler_removes_degenerate_triangles(self):
        v, i = quad_vertices()
        extra = np.array([0, 0, 1, 2, 2, 2], dtype=np.uint32)  # repeated index; collapsed triangle
        both = np.concatenate([i, extra])
        info = validate_col1(compile_collision("mesh", "default", v, both, [(0, len(both))]))
        self.assertEqual(info["indices"], 24)

    def test_malformed(self):
        good = col1_mesh()
        vc = struct.unpack_from("<I", good, 12)[0]
        box = struct.pack("<4s5I3f3f4I", b"COL1", 1, 3, 0, 0, 2, -1, -1, -1, 1, 1, 1, 0, 0, 0, 0)
        box += struct.pack("<6f", 1, 1, 1, 0, 0, 0)
        self.assertEqual(validate_col1(box)["kind"], "box")
        pts = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], np.float32)
        convex = struct.pack("<4s5I3f3f4I", b"COL1", 1, 2, 4, 0, 0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0) + pts.tobytes()
        self.assertEqual(validate_col1(convex)["points"], 4)
        indices_at = 64 + 12*vc
        cases = {
            "magic": b"COL2" + good[4:],
            "version": patched(good, 4, "<I", 2),
            "kind": patched(good, 8, "<I", 4),
            "surface": patched(good, 20, "<I", 12),
            "reserved": patched(good, 60, "<I", 1),
            "nan aabb": patched(good, 24, "<f", math.nan),
            "min > max": patched(good, 24, "<f", 9.0),
            "truncated": good[:-1],
            "trailing": good + b"\0"*4,
            "two vertices": patched(good, 12, "<I", 2),
            "index count not triangles": patched(good, 16, "<I", 23),
            "huge counts": patched(good, 12, "<II", 0xffffffff, 0xffffffff),
            "nonfinite vertex": patched(good, 64, "<f", math.inf),
            "vertex outside aabb": patched(good, 64, "<f", -5.0),
            "index range": patched(good, indices_at, "<I", vc),
            "repeated index": patched(good, indices_at, "<3I", 0, 0, 1),
            "collinear triangle": patched(good, indices_at, "<3I", 0, 1, 2),
            "convex three points": patched(convex, 12, "<I", 3)[:-12],
            "convex 257 points": patched(convex, 12, "<I", 257),
            "convex with indices": patched(convex, 16, "<I", 3),
            "box zero half extent": patched(box, 64, "<f", 0.0),
            "box with vertices": patched(box, 12, "<I", 1),
            "box disagrees with aabb": patched(box, 76, "<f", 0.5),
            "box nan centre": patched(box, 80, "<f", math.nan),
        }
        for name, payload in cases.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_payload(payload)


class DDSValidator(unittest.TestCase):
    def test_golden_and_synthetic_valid(self):
        for name, fmt in [("base", 99), ("normal", 83), ("orm", 98)]:
            info = validate_payload((GOLDEN/"maps"/(name + ".dds")).read_bytes())
            self.assertEqual((info["format"], info["width"], info["mips"]), (fmt, 4, 3))
        for fmt in (71, 72, 77, 78, 80, 83, 95, 98, 99, 28, 29):
            self.assertEqual(validate_dds(dds(fmt))["mips"], 4)
        self.assertEqual(validate_dds(dds(99, 4096, 1, 13))["mips"], 13)
        self.assertEqual(validate_dds(dds(83, 6, 10, 2))["height"], 10)   # partial chain, odd sizes
        self.assertEqual(validate_dds(dds(99, 8, 8, 0, flags=0x1007))["mips"], 1)

    def test_malformed(self):
        good = dds()
        cases = {
            "magic": b"DDS_" + good[4:],
            "header size": patched(good, 4, "<I", 123),
            "missing flags": patched(good, 8, "<I", 0x1),
            "volume flag": patched(good, 8, "<I", 0x1007 | 0x800000),
            "no DX10": dds(fourcc=b"DXT5"),
            "pixel format size": dds(pf_size=24),
            "cube caps": dds(caps2=0x200 | 0xFC00),
            "format not allowed": dds(87),
            "BC2 not allowed": dds(74),
            "1D texture": dds(dimension=2),
            "3D texture": dds(dimension=4),
            "cube misc": dds(misc=4),
            "array of two": dds(array=2),
            "misc2": dds(misc2=8),
            "zero width": dds(width=0, mips=1),
            "too wide": dds(99, 8192, 4, 1),
            "too many mips": dds(99, 8, 8, 5),
            "short data": dds(data_delta=-1),
            "long data": dds(data_delta=16),
            "short header": good[:100],
        }
        for name, payload in cases.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_payload(payload)


class GLBProfile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, patch=None, prims=None, name="m.glb"):
        p, n, uv, i = grid(2)
        prims = prims or [dict(positions=p, normals=n, uv=uv, indices=i, material=0),
                          dict(positions=p + [0, 1, 0], uv=uv, indices=i, material=1)]
        return write_glb(self.dir/name, prims, meta_patch=patch)

    def test_multi_primitive_and_ignorable_extensions(self):
        def ext(meta):
            meta["extensionsUsed"] = ["KHR_materials_emissive_strength", "KHR_texture_transform"]
            meta["materials"][0]["extensions"] = {"KHR_materials_emissive_strength": {"emissiveStrength": 2}}
            meta["materials"][1]["pbrMetallicRoughness"]["baseColorTexture"] = {
                "index": 0, "extensions": {"KHR_texture_transform": {"scale": [2, 2]}}}
        prims, count = read_glb2(self.write(ext))
        self.assertEqual((len(prims), count, [p["material"] for p in prims]), (2, 2, [0, 1]))
        self.assertIsNone(prims[1]["normals"])

    def test_rejections(self):
        p, n, uv, i = grid(2)
        mutations = {
            "skin": lambda m: m.update(skins=[{"joints": [0]}]),
            "animation": lambda m: m.update(animations=[{"channels": [], "samplers": []}]),
            "required ignorable": lambda m: m.update(extensionsRequired=["KHR_texture_transform"]),
            "draco used": lambda m: m.update(extensionsUsed=["KHR_draco_mesh_compression"]),
            "node extension": lambda m: m["nodes"][0].update(extensions={"KHR_materials_variants": {}}),
            "material vendor ext": lambda m: m["materials"][0].update(extensions={"VENDOR_x": {}}),
            "translation": lambda m: m["nodes"][0].update(translation=[1, 0, 0]),
            "two nodes": lambda m: m["nodes"].append({"mesh": 0}),
            "children": lambda m: m["nodes"][0].update(children=[0]),
            "morph": lambda m: m["meshes"][0]["primitives"][0].update(targets=[{"POSITION": 0}]),
            "mesh weights": lambda m: m["meshes"][0].update(weights=[1]),
            "lines": lambda m: m["meshes"][0]["primitives"][0].update(mode=1),
            "joints": lambda m: m["meshes"][0]["primitives"][0]["attributes"].update(JOINTS_0=0),
            "third uv set": lambda m: m["meshes"][0]["primitives"][0]["attributes"].update(TEXCOORD_2=0),
            "missing position": lambda m: m["meshes"][0]["primitives"][0]["attributes"].pop("POSITION"),
            "external image": lambda m: m.update(images=[{"uri": "x.png"}]),
            "external buffer": lambda m: m["buffers"][0].update(uri="x.bin"),
            "bad material": lambda m: m["meshes"][0]["primitives"][0].update(material=7),
            "normalized float": lambda m: m["accessors"][0].update(normalized=True),
            "sparse": lambda m: m["accessors"][0].update(sparse={"count": 1}),
            "count mismatch": lambda m: m["accessors"][1].update(count=3),
            "index stride": lambda m: m["bufferViews"][3].update(byteStride=4),
            "range": lambda m: m["accessors"][0].update(count=10),
            "second scene": lambda m: m["scenes"].append({"nodes": [0]}),
        }
        for name, alter in mutations.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                read_glb2(self.write(alter, name=name.replace(" ", "_") + ".glb"))
        with self.assertRaisesRegex(ValueError, "TEXCOORD_2, TEXCOORD_3"):  # V1.3: the message names them
            read_glb2(self.write(lambda m: m["meshes"][0]["primitives"][0]["attributes"].update(TEXCOORD_3=0, TEXCOORD_2=0),
                                 name="uv23.glb"))
        bad = p.copy()
        bad[0, 0] = math.nan
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            read_glb2(self.write(prims=[dict(positions=bad, indices=i)]))
        with self.assertRaisesRegex(ValueError, "indices"):
            read_glb2(self.write(prims=[dict(positions=p, indices=np.array([0, 1, 99]))]))


class VertexAttributes(unittest.TestCase):
    def test_tangent_convention(self):
        p, n, uv, i = grid(3)                 # XZ plane, +Y normal; u = x, v = z (v grows towards +Z)
        tri = i.reshape(-1, 3).astype(np.int64)
        t = generate_tangents(p, n, uv, tri)
        np.testing.assert_allclose(t[:, :3], np.tile([1, 0, 0], (len(p), 1)), atol=1e-9)
        # B = w * cross(N, T) = (0,0,-1) must point towards decreasing v (-Z here): w = +1.
        self.assertTrue((t[:, 3] == 1).all())
        mirrored = uv.copy()
        mirrored[:, 0] = 1 - mirrored[:, 0]   # mirrored u: T = -X, cross(N,T) = +Z points to increasing v
        t = generate_tangents(p, n, mirrored, tri)
        np.testing.assert_allclose(t[:, :3], np.tile([-1, 0, 0], (len(p), 1)), atol=1e-9)
        self.assertTrue((t[:, 3] == -1).all())
        flipped = uv.copy()
        flipped[:, 1] = 1 - flipped[:, 1]     # v grows towards -Z: B = cross(N,T) points to increasing v
        self.assertTrue((generate_tangents(p, n, flipped, tri)[:, 3] == -1).all())

    def test_generated_normals_and_existing_tangents_kept(self):
        p, n, uv, i = uv_sphere(12, 24, 2.0)
        generated = smooth_normals(p, i.reshape(-1, 3).astype(np.int64))
        used = np.unique(i)  # unreferenced seam/pole vertices are dropped by bobbin_meshtool
        self.assertGreater(float(np.min(np.sum(generated[used]*n[used], axis=1))), 0.99)
        tangents = np.tile([0.0, 0, 1, -1], (len(p), 1))
        vertices, _ = prepare_primitive(dict(positions=p.astype(np.float32), normals=n, tangents=tangents, uv=uv,
                                             indices=i.astype(np.int64)))
        np.testing.assert_array_equal(vertices[:, 6:10], tangents.astype(np.float32))
        with self.assertRaisesRegex(ValueError, "TANGENT w"):
            prepare_primitive(dict(positions=p, normals=n, tangents=np.tile([0.0, 0, 1, 0.2], (len(p), 1)),
                                   uv=uv, indices=i.astype(np.int64)))

    def test_zero_length_tangents_regenerated_only_where_invalid(self):
        # V1.3 defect A04 (Sketchfab building: "zero-length TANGENT"): exporters write (0,0,0,w) on degenerate UV
        # triangles. Those vertices get generated tangents; every valid tangent is kept bit for bit.
        p, n, uv, i = grid(3)
        tri = i.reshape(-1, 3).astype(np.int64)
        tangents = np.tile([1.0, 0, 0, 1], (len(p), 1))
        tangents[[0, 4]] = [0.0, 0.0, 0.0, 0.0]
        notes = []
        vertices, _ = prepare_primitive(dict(positions=p.astype(np.float32), normals=n, tangents=tangents, uv=uv,
                                             indices=i.astype(np.int64)), notes)
        self.assertEqual(notes, [2])
        expected = generate_tangents(p, n.astype(np.float64), uv.astype(np.float64), tri)
        np.testing.assert_allclose(vertices[[0, 4], 6:10], expected[[0, 4]], atol=1e-6)
        keep = [k for k in range(len(p)) if k not in (0, 4)]
        np.testing.assert_array_equal(vertices[keep, 6:10], tangents[keep].astype(np.float32))
        self.assertTrue(np.isfinite(vertices).all())
        lengths = np.linalg.norm(vertices[:, 6:9], axis=1)
        np.testing.assert_allclose(lengths, 1.0, atol=1e-6)


@unittest.skipUnless(NATIVE, SKIP)
class LODGeneration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.ctx = Context(cache=self.dir/"cache")

    def test_lods_reduce_and_errors_increase(self):
        from mesh2 import compile_asset
        p, n, uv, i = uv_sphere(32, 64)
        gp, gn, guv, gi = grid(24, 4.0, z=-1.0, offset=(-2, -2))
        path = write_glb(self.dir/"two.glb", [dict(positions=p, normals=n, uv=uv, indices=i, material=0),
                                              dict(positions=gp, normals=gn, uv=guv, indices=gi, material=1)])
        asset = {"materials": ["a", "b"], "lod": {"ratios": [0.5, 0.25, 0.125], "max_error": 0.05},
                 "collision": "mesh"}
        mesh, col, report = compile_asset(self.ctx, path, asset, "stone")
        info = validate_msh2(mesh)
        self.assertEqual(info["slots"], [0, 1])
        counts = [sum(c for _, c in ranges) for _, ranges in info["lod_table"]]
        errors = [e for e, _ in info["lod_table"]]
        self.assertEqual(len(counts), 4, report)
        self.assertEqual(errors[0], 0)
        for a, b in zip(counts, counts[1:]):
            self.assertLessEqual(b, 0.9*a)
        self.assertEqual(errors, sorted(errors))
        self.assertGreater(errors[-1], 0)
        self.assertLessEqual(errors[-1], 0.05*report["scale_m"] + 1e-6)
        # Open borders and the material boundary stay locked: every perimeter vertex of the grid survives.
        verts = np.frombuffer(mesh, "<f4", count=12*info["vertices"],
                              offset=64 + 8 + 4*(8 + 16)).reshape(-1, 12)
        indices = np.frombuffer(mesh, "<u4", offset=64 + 8 + 4*(8 + 16) + 48*info["vertices"])
        first, count = info["lod_table"][1][1][1]
        used = verts[np.unique(indices[first:first + count]), :3]
        edge = gp[(np.isclose(np.abs(gp[:, 0]), 2)) | (np.isclose(np.abs(gp[:, 2]), 2))]
        for point in edge:
            self.assertTrue(np.isclose(used, point, atol=1e-6).all(axis=1).any(), point)
        self.assertEqual(validate_col1(col)["kind"], "mesh")
        # Same inputs: served from the cache without running the tool.
        again = compile_asset(self.ctx, path, asset, "stone")
        self.assertEqual((again[0], again[2]["cache"]), (mesh, "hit"))

    def test_no_copy_lods(self):
        from mesh2 import compile_asset
        p, n, uv, i = grid(1)  # one quad: every vertex is on the locked border
        path = write_glb(self.dir/"quad.glb", [dict(positions=p, normals=n, uv=uv, indices=i)])
        mesh, _, report = compile_asset(self.ctx, path, {"materials": ["a"], "collision": "none",
                                                         "lod": {"ratios": [0.5, 0.25], "max_error": 0.5}}, "default")
        self.assertEqual(validate_msh2(mesh)["lods"], 1)
        self.assertIn("less than 10%", report["stopped"])

    def test_compile_v2_cli(self):
        sys.path.insert(0, str(ROOT/"tests"))
        from test_revision_v3 import make_inputs, source_document
        make_inputs(self.dir)
        (self.dir/"world.json").write_text(json.dumps(source_document()), encoding="utf-8", newline="\n")
        cmd = [sys.executable, "-B", str(ROOT/"tools/assetc/assetc.py"), "compile-v2", str(self.dir/"world.json"),
               str(self.dir/"out"), "--cache-dir", str(self.dir/"cache")]
        run = subprocess.run(cmd, capture_output=True, timeout=600)
        self.assertEqual(run.returncode, 0, run.stdout)
        index = json.loads((self.dir/"out/index.json").read_text(encoding="utf-8"))
        self.assertEqual(index["version"], 3)
        from assetc import unwrap
        for path in (self.dir/"out/objects").iterdir():
            validate_payload(unwrap(path.read_bytes(), 64 << 20))
        self.assertEqual(subprocess.run(cmd, capture_output=True, timeout=600).returncode, 1)  # staging reused
        missing = subprocess.run(cmd[:5] + [str(self.dir/"out2"), "--tools-dir", str(self.dir/"none"),
                                            "--cache-dir", str(self.dir/"cold")], capture_output=True, timeout=600)
        self.assertEqual(missing.returncode, 6, missing.stdout)
        self.assertIn(b"BOBBIN_TOOLS_DIR", missing.stdout)


class Coordinates(unittest.TestCase):
    def test_placement_basis_and_cells_match_golden_table(self):
        from v3 import compile_feature
        for line in (GOLDEN/"coordinates.tsv").read_text(encoding="utf-8").splitlines():
            x, y, z, rx, ry, rz, e, n = map(float, line.split())
            placement = compile_placement({"id": "x", "asset": "y", "position_m": [x, y, z],
                                           "rotation_xyzw": [0, 0, 0, 1], "scale": 1}, 125)
            self.assertEqual(placement["runtime_m"], [rx, ry, rz])
            self.assertEqual(placement["owner_cell"], [e, n])
            self.assertEqual(cell(basis([x, y, z]), 125), [e, n])
            spawn = compile_feature("spawns", {"id": "c3f17fdb-d51c-4dd2-8500-0000000000aa", "position_m": [x, y, z],
                                               "yaw_deg": 0}, GOLDEN)
            self.assertEqual(spawn["position_m"], [rx, ry, rz])
            water = compile_feature("water", {"id": "c3f17fdb-d51c-4dd2-8500-0000000000ab",
                                              "polygon_m": [[x, y], [x + 1, y], [x, y + 1]],
                                              "surface_z_m": z, "bottom_z_m": z - 1, "exits": [[x, y, z]]}, GOLDEN)
            self.assertEqual(water["polygon_m"][0], [rx, rz])
            self.assertEqual(water["surface_y_m"], ry)
            self.assertEqual(water["exits_m"], [[rx, ry, rz]])

    def test_golden_placements_unchanged(self):
        expected = json.loads((GOLDEN/"expected.json").read_text(encoding="utf-8"))["placements"]
        source = json.loads((GOLDEN/"source.json").read_text(encoding="utf-8"))
        self.assertEqual([compile_placement(p, source["cell_m"]) for p in source["placements"]], expected)


if __name__ == "__main__":
    unittest.main()


class Preflight(unittest.TestCase):
    """V1.3 brief §14: mesh problems are found before any texture is compiled, and name the asset."""

    def test_mesh_problem_reported_before_textures(self):
        import v3
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p, n, uv, i = grid(2)
            write_glb(root/"bad.glb", [dict(positions=p, normals=n, uv=uv, indices=i, material=0)],
                      meta_patch=lambda m: m["meshes"][0]["primitives"][0]["attributes"].update(TEXCOORD_3=0))
            mid = "22222222-2222-4222-8222-222222222222"
            # The material's texture does not exist: compiling it first would fail on the material instead.
            material = {"id": mid, "name": "never compiled", "base_color": [1, 1, 1, 1], "metallic": 0, "roughness": 1,
                        "alpha": "opaque", "alpha_cutoff": 0.5, "surface": "default", "textures": {"base": "missing.png"}}
            asset = {"id": "11111111-1111-4111-8111-111111111111", "glb": "bad.glb", "materials": [mid],
                     "collision": "none", "lod": None, "cast_shadow": True}
            document = {"version": 2, "id": "33333333-3333-4333-8333-333333333333", "cell_m": 125,
                        "materials": [material], "assets": [asset], "placements": []}
            events = []
            ctx = Context(cache=root/"cache", progress=events.append)
            with self.assertRaises(ValueError) as caught:
                v3.compile_source(ctx, root/"manifest.json", document)
            self.assertTrue(str(caught.exception).startswith(f"asset {asset['id']}: unsupported vertex attributes TEXCOORD_3"),
                            str(caught.exception))
            self.assertEqual(caught.exception.subject, {"kind": "asset", "id": asset["id"], "name": None})
            self.assertFalse(any(e.get("event") == "texture" for e in events))
