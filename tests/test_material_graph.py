"""V1.3 material graph analysis (blender_addon/services/material_graph.py) on duck-typed node graphs shaped like
the ones Blender's glTF importer builds (no Blender needed).

    python3 -B -m unittest tests.test_material_graph -v
"""
import importlib.util
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_material_graph", ROOT / "blender_addon/services/material_graph.py")
MG = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = MG
spec.loader.exec_module(MG)


# ---- a tiny stand-in for bpy node trees ---------------------------------------------------------------
class Link:
    def __init__(self, from_node, from_socket):
        self.from_node, self.from_socket = from_node, from_socket


class Socket:
    def __init__(self, name, default=0.0, kind="VALUE"):
        self.name, self.default_value, self.type = name, default, kind
        self.links = []

    @property
    def is_linked(self):
        return bool(self.links)


class Sockets(list):
    def __getitem__(self, key):
        if isinstance(key, (int, slice)):
            return list.__getitem__(self, key)
        for s in self:
            if s.name == key:
                return s
        raise KeyError(key)


class Node:
    def __init__(self, type_, inputs=(), outputs=(), **attrs):
        self.type = type_
        self.inputs = Sockets(Socket(*i) if isinstance(i, tuple) else Socket(i) for i in inputs)
        self.outputs = Sockets(Socket(o) for o in outputs)
        for k, v in attrs.items():
            setattr(self, k, v)


def link(src, out_name, dst, in_name):
    out = src.outputs[out_name]
    dst.inputs[in_name].links.append(Link(src, out))


class Image:
    def __init__(self, name):
        self.name = name


def bsdf():
    return Node("BSDF_PRINCIPLED", [("Base Color", (0.8, 0.8, 0.8, 1.0), "RGBA"), ("Metallic", 0.0), ("Roughness", 0.5),
                                    ("Alpha", 1.0), ("Normal", (0, 0, 0), "VECTOR"), ("Emission Color", (1, 1, 1, 1), "RGBA"),
                                    ("Emission Strength", 0.0)], ["BSDF"])


def material(name, b, extra=()):
    out = Node("OUTPUT_MATERIAL", ["Surface"], [], is_active_output=True)
    link(b, "BSDF", out, "Surface")
    tree = types.SimpleNamespace(nodes=[out, b, *extra])
    return types.SimpleNamespace(name=name, node_tree=tree, use_nodes=True, metallic=0.0, roughness=0.4,
                                 diffuse_color=(0.8, 0.8, 0.8, 1.0))


def tex(image, uv=None):
    n = Node("TEX_IMAGE", [("Vector", (0, 0, 0), "VECTOR")], ["Color", "Alpha"], image=image, projection="FLAT")
    if uv is not None:
        u = Node("UVMAP", [], ["UV"], uv_map=uv)
        link(u, "UV", n, "Vector")
    return n


def separate(image_node):
    s = Node("SEPARATE_COLOR", [("Color", (0, 0, 0, 1), "RGBA")], ["Red", "Green", "Blue"], mode="RGB")
    link(image_node, "Color", s, "Color")
    return s


def multiply(value):
    m = Node("MATH", [("Value", 0.5), ("Value_001", value)], ["Value"], operation="MULTIPLY", use_clamp=False)
    m.inputs[1].name = "Value"
    return m


class FactorTests(unittest.TestCase):
    def test_direct_texture_means_factor_one(self):
        # V1.2 defect A05: factors came from the viewport display (0 / 0.4) whenever a texture was linked.
        b = bsdf()
        mr = tex(Image("mr"))
        sep = separate(mr)
        link(sep, "Blue", b, "Metallic")
        link(sep, "Green", b, "Roughness")
        a = MG.analyse(material("Direct", b))
        self.assertEqual(a.problems, [])
        self.assertEqual((a.metallic, a.roughness), (1.0, 1.0))
        self.assertEqual(a.textures["metallic"].channel, "B")
        self.assertEqual(a.textures["roughness"].channel, "G")

    def test_metallic_factor_multiply_node(self):
        # The Frame2/Wood1/Brickwall case from the Sketchfab building: glTF importer's Math Multiply for
        # metallicFactor and roughnessFactor between Separate Color and the BSDF.
        b = bsdf()
        mr = tex(Image("mr"))
        sep = separate(mr)
        m1, m2 = multiply(0.0), multiply(0.8)
        link(sep, "Blue", m1, "Value")
        link(sep, "Green", m2, "Value")
        link(m1, "Value", b, "Metallic")
        link(m2, "Value", b, "Roughness")
        a = MG.analyse(material("Frame2", b, [mr, sep, m1, m2]))
        self.assertEqual(a.problems, [])
        self.assertAlmostEqual(a.metallic, 0.0)
        self.assertAlmostEqual(a.roughness, 0.8)
        self.assertIn("metallic", a.textures)

    def test_base_colour_factor_mix_multiply(self):
        b = bsdf()
        img = tex(Image("albedo"))
        mix = Node("MIX", [("Factor", 1.0), ("A", (1, 1, 1, 1), "RGBA"), ("B", (0.5, 0.25, 1.0, 1.0), "RGBA")], ["Result"],
                   blend_type="MULTIPLY", data_type="RGBA")
        link(img, "Color", mix, "A")
        link(mix, "Result", b, "Base Color")
        a = MG.analyse(material("Tinted", b))
        self.assertEqual(a.problems, [])
        self.assertEqual(a.base_color, [0.5, 0.25, 1.0, 1.0])
        self.assertEqual(a.textures["base"].channel, "RGB")

    def test_constants_without_textures(self):
        b = bsdf()
        b.inputs["Metallic"].default_value = 0.3
        b.inputs["Roughness"].default_value = 0.7
        a = MG.analyse(material("Plain", b))
        self.assertEqual((a.metallic, a.roughness), (0.3, 0.7))
        self.assertEqual(a.textures, {})

    def test_normal_strength_and_alpha(self):
        b = bsdf()
        img = tex(Image("albedo"))
        link(img, "Color", b, "Base Color")
        link(img, "Alpha", b, "Alpha")
        nimg = tex(Image("normal"))
        nm = Node("NORMAL_MAP", [("Strength", 0.6), ("Color", (0.5, 0.5, 1, 1), "RGBA")], ["Normal"], space="TANGENT", uv_map="")
        link(nimg, "Color", nm, "Color")
        link(nm, "Normal", b, "Normal")
        a = MG.analyse(material("Leaf", b))
        self.assertEqual(a.problems, [])
        self.assertTrue(a.alpha_from_texture)
        self.assertAlmostEqual(a.normal_strength, 0.6)
        self.assertTrue(any("normal strength" in n for n in a.notes))


class LayoutTests(unittest.TestCase):
    def test_orm_with_occlusion_is_used_as_is(self):
        b = bsdf()
        orm = tex(Image("orm"))
        sep = separate(orm)
        link(sep, "Blue", b, "Metallic")
        link(sep, "Green", b, "Roughness")
        group = Node("GROUP", [("Occlusion", 1.0)], [], node_tree=types.SimpleNamespace(name="glTF Material Output"))
        sep2 = separate(orm)
        link(sep2, "Red", group, "Occlusion")
        a = MG.analyse(material("Orm", b, [group]))
        plan, problems = MG.texture_plan(a)
        self.assertEqual(problems, [])
        self.assertIsNotNone(plan["orm"])
        self.assertEqual(plan["channels"], {"ao": None, "roughness": None, "metallic": None})

    def test_metallic_roughness_without_occlusion_uses_channels(self):
        # glTF metallicRoughness: R is unspecified. Using it as AO would darken the material arbitrarily.
        b = bsdf()
        mr = tex(Image("mr"))
        sep = separate(mr)
        link(sep, "Blue", b, "Metallic")
        link(sep, "Green", b, "Roughness")
        plan, problems = MG.texture_plan(MG.analyse(material("Mr", b)))
        self.assertEqual(problems, [])
        self.assertIsNone(plan["orm"])
        self.assertEqual(plan["channels"]["roughness"].channel, "G")
        self.assertEqual(plan["channels"]["metallic"].channel, "B")
        self.assertIsNone(plan["channels"]["ao"])

    def test_textures_on_different_uv_maps_are_reported(self):
        b = bsdf()
        link(tex(Image("albedo"), uv="UVMap"), "Color", b, "Base Color")
        nm = Node("NORMAL_MAP", [("Strength", 1.0), ("Color", (0.5, 0.5, 1, 1), "RGBA")], ["Normal"], space="TANGENT", uv_map="")
        link(tex(Image("n"), uv="UVMap.001"), "Color", nm, "Color")
        link(nm, "Normal", b, "Normal")
        plan, problems = MG.texture_plan(MG.analyse(material("TwoUV", b)))
        self.assertTrue(any("different UV maps" in p for p in problems))

    def test_shared_non_primary_uv_map(self):
        b = bsdf()
        link(tex(Image("albedo"), uv="UVMap.002"), "Color", b, "Base Color")
        plan, problems = MG.texture_plan(MG.analyse(material("Uv2", b)))
        self.assertEqual(problems, [])
        self.assertEqual(plan["uv_map"], "UVMap.002")

    def test_mapping_transform_recorded_and_applied(self):
        b = bsdf()
        img = tex(Image("albedo"))
        mapping = Node("MAPPING", [("Vector", (0, 0, 0), "VECTOR"), ("Location", (0.25, 0.5, 0)), ("Rotation", (0, 0, 0)),
                                   ("Scale", (2.0, 3.0, 1))], ["Vector"], vector_type="POINT")
        link(mapping, "Vector", img, "Vector")
        link(img, "Color", b, "Base Color")
        a = MG.analyse(material("Tiled", b))
        self.assertEqual(a.problems, [])
        t = a.textures["base"].transform
        self.assertEqual(t["scale"], [2.0, 3.0])
        self.assertEqual(MG.mapping_apply([(1.0, 1.0)], t), [(2.25, 3.5)])
        inv = dict(t, type="TEXTURE")
        u, v = MG.mapping_apply(MG.mapping_apply([(0.3, 0.7)], t), inv)[0]
        self.assertAlmostEqual(u, 0.3)
        self.assertAlmostEqual(v, 0.7)

    def test_unsupported_node_is_a_problem_not_a_substitution(self):
        b = bsdf()
        noise = Node("TEX_NOISE", [], ["Fac", "Color"])
        link(noise, "Fac", b, "Roughness")
        a = MG.analyse(material("Noisy", b))
        self.assertTrue(any("TEX_NOISE" in p for p in a.problems))

    def test_not_principled(self):
        emission = Node("EMISSION", [], ["Emission"])
        out = Node("OUTPUT_MATERIAL", ["Surface"], [], is_active_output=True)
        link(emission, "Emission", out, "Surface")
        mat = types.SimpleNamespace(name="Glow", node_tree=types.SimpleNamespace(nodes=[out, emission]), use_nodes=True)
        a = MG.analyse(mat)
        self.assertTrue(any("Principled" in p for p in a.problems))


if __name__ == "__main__":
    unittest.main()


class FloorFixture(unittest.TestCase):
    """V1.4 brief §6: the user's imported "Floor" material (Object_12 / Object_8.001): base colour through an
    explicit UVMap + Mapping (scale 2.4887924, offset -1.4887923), roughness = G of a metallic-roughness image on
    the implicit active UV map with no transform. V1.3 refused it; the workaround dropped the roughness texture."""

    MAPPING = {"type": "POINT", "location": (0.0, -1.4887923), "rotation": 0.0, "scale": (2.4887924, 2.4887924)}

    def analysis(self):
        a = MG.Analysis()
        a.textures["base"] = MG.TexRef("base.png", "RGB", uv_map="UVMap", transform=dict(self.MAPPING))
        a.textures["roughness"] = MG.TexRef("mr.png", "G", uv_map=None, transform=None)
        a.textures["metallic"] = MG.TexRef("mr.png", "B", uv_map=None, transform=None)
        return a

    def test_gltf_matrix_of_the_floor_mapping(self):
        m = MG.gltf_matrix(self.MAPPING)
        # in glTF UV space (v down) the Blender offset cancels against the v flip: a pure 2.4887924 scale
        self.assertAlmostEqual(m[0][0], 2.4887924, places=6)
        self.assertAlmostEqual(m[1][1], 2.4887924, places=6)
        self.assertAlmostEqual(m[0][2], 0.0, places=6)
        self.assertAlmostEqual(m[1][2], 0.0, places=6)
        self.assertEqual((m[0][1], m[1][0]), (0.0, 0.0))
        # same sample point as Blender: for a glTF uv, map to Blender, apply the node, map back
        for u, v in ((0.1, 0.2), (0.7, 0.9)):
            bu, bv = MG.mapping_apply([(u, 1 - v)], self.MAPPING)[0]
            self.assertAlmostEqual(m[0][0] * u + m[0][1] * v + m[0][2], bu, places=6)
            self.assertAlmostEqual(m[1][0] * u + m[1][1] * v + m[1][2], 1 - bv, places=6)

    def test_plan_keeps_the_roughness_texture(self):
        plan, problems = MG.texture_plan(self.analysis())
        self.assertEqual(problems, [])
        self.assertEqual(plan["uv_map"], "UVMap")                  # implicit == the explicit map
        self.assertIsNone(plan["transform"])                        # nothing baked: transforms differ
        self.assertEqual(sorted(plan["texture_transforms"]), ["base"])
        self.assertEqual(plan["channels"]["roughness"].channel, "G")

    def test_genuinely_different_maps_and_split_orm_transforms_are_reported(self):
        a = self.analysis()
        a.textures["roughness"].uv_map = "UVMap.001"
        self.assertTrue(any("different UV maps" in p for p in MG.texture_plan(a)[1]))
        a = self.analysis()
        a.textures["roughness"].transform = {"type": "POINT", "location": (0.5, 0), "rotation": 0, "scale": (1, 1)}
        self.assertTrue(any("ORM" in p for p in MG.texture_plan(a)[1]))

    def test_shared_transform_still_bakes(self):
        a = self.analysis()
        a.textures["roughness"].transform = dict(self.MAPPING)
        a.textures["metallic"].transform = dict(self.MAPPING)
        plan, problems = MG.texture_plan(a)
        self.assertEqual(problems, [])
        self.assertEqual(plan["transform"], self.MAPPING)
        self.assertEqual(plan["texture_transforms"], {})
