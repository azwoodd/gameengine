"""V1.4 defect U01: UTF-8 text I/O everywhere, per-chunk error reporting and safe repair of cp1252 files.

Fixtures use curly apostrophes, accented and non-Latin names, a Unicode world path and Windows (CRLF) newlines."""
import ast
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))


def load(name):
    spec = importlib.util.spec_from_file_location(f"wb_addon.services.{name}", ROOT / f"blender_addon/services/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


common = load("common")
world = load("world")
TR = load("text_repair")

NAMES = {"apostrophe": "Merchant’s Warehouse", "accent": "Café Rouge, Rue de l’Église", "cjk": "曼彻斯特运河",
         "greek": "Οδός", "emoji_free_symbols": "£ € ° ½"}


def chunk_doc(i, j, names):
    return {"chunk": [i, j], "status": "complete", "world": "w", "bounds_bng": [0, 0, 250, 250],
            "records": [{"id": f"r{k}", "kind": "building", "meta": {"name": n}, "placement": {"id": f"p{k}"}}
                        for k, n in enumerate(names)]}


def write_chunk(root, i, j, data):
    d = root / "source" / "chunks" / f"c_{i}_{j}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "chunk.json").write_bytes(data)
    return d / "chunk.json"


class StaticGuard(unittest.TestCase):
    """Every text read/write in the pipelines names its encoding (V1.3 relied on the Windows code page)."""

    def test_no_locale_dependent_text_io(self):
        problems = []
        for folder in ("geo_worker", "tools/assetc", "blender_addon", "scripts"):
            for path in sorted((ROOT / folder).rglob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue
                    kws = {k.arg for k in node.keywords}
                    f = node.func
                    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                    if name == "read_text" and isinstance(f, ast.Attribute) and not node.args and "encoding" not in kws:
                        problems.append(f"{path.relative_to(ROOT)}:{node.lineno} read_text()")
                    if name == "write_text" and isinstance(f, ast.Attribute) and len(node.args) == 1 and \
                            "encoding" not in kws and not (isinstance(f.value, ast.Name) and f.value.id == "diagnostics"):
                        problems.append(f"{path.relative_to(ROOT)}:{node.lineno} write_text()")
                    if name == "open" and isinstance(f, ast.Name) and "encoding" not in kws:
                        mode = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else \
                            next((k.value.value for k in node.keywords if k.arg == "mode" and isinstance(k.value, ast.Constant)), "r")
                        if "b" not in mode:
                            problems.append(f"{path.relative_to(ROOT)}:{node.lineno} open(mode={mode!r})")
        self.assertEqual(problems, [])


class Reading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Mänchester 曼彻斯特 world"

    def tearDown(self):
        self.tmp.cleanup()

    def test_utf8_crlf_and_bom_read_exactly(self):
        text = json.dumps(chunk_doc(0, 0, NAMES.values()), indent=1, ensure_ascii=False).replace("\n", "\r\n")
        write_chunk(self.root, 0, 0, text.encode("utf-8"))
        write_chunk(self.root, 1, 0, b"\xef\xbb\xbf" + text.encode("utf-8"))
        for c in world.chunks(self.root):
            self.assertEqual(c["status"], "complete", c)
            self.assertEqual(c["placements"], len(NAMES))
        doc = common.read_json(self.root / "source/chunks/c_1_0/chunk.json")
        self.assertEqual([r["meta"]["name"] for r in doc["records"]], list(NAMES.values()))

    def test_one_cp1252_chunk_reports_its_error_and_others_still_list(self):
        latin = [NAMES["apostrophe"], NAMES["accent"], NAMES["emoji_free_symbols"]]
        good = json.dumps(chunk_doc(0, 0, NAMES.values()), ensure_ascii=False).encode("utf-8")
        bad_text = json.dumps(chunk_doc(1, 0, latin), indent=1, ensure_ascii=False).replace("\n", "\r\n")
        write_chunk(self.root, 0, 0, good)
        bad = write_chunk(self.root, 1, 0, bad_text.encode("cp1252"))
        listing = {c["name"]: c for c in world.chunks(self.root)}
        self.assertEqual(listing["c_0_0"]["status"], "complete")
        self.assertEqual(listing["c_1_0"]["status"], "unreadable")
        self.assertIn("Repair Text Encoding", listing["c_1_0"]["error"])
        self.assertIn("0x92", listing["c_1_0"]["error"])          # the curly apostrophe, as on the user's PC
        with self.assertRaises(common.TextEncodingError):
            common.read_json(bad)

        found = TR.scan(self.root)
        self.assertEqual([(p.name, k) for p, k in found], [("chunk.json", "cp1252")])
        repaired, messages = TR.repair_all(self.root)
        self.assertEqual(repaired, 1, messages)
        self.assertEqual(bad.read_bytes().decode("utf-8"), bad_text)                  # exact text, CRLF kept
        self.assertEqual(json.loads(bad.read_bytes()), json.loads(bad_text))           # ids, names, refs
        self.assertEqual((bad.parent / "chunk.json.cp1252.bak").read_bytes(), bad_text.encode("cp1252"))
        world.clear_cache()
        self.assertEqual({c["name"]: c["status"] for c in world.chunks(self.root)},
                         {"c_0_0": "complete", "c_1_0": "complete"})
        self.assertEqual(TR.repair_all(self.root), (0, []))                           # idempotent

    def test_unrepairable_files_are_left_untouched(self):
        undefined = b'{"name": "x\x81y"}'                    # 0x81 is undefined in cp1252
        p = write_chunk(self.root, 0, 0, undefined)
        not_json = self.root / "source" / "notes.json"
        not_json.write_bytes("{broken: ’".encode("cp1252"))
        repaired, messages = TR.repair_all(self.root)
        self.assertEqual(repaired, 0)
        self.assertEqual(p.read_bytes(), undefined)
        self.assertEqual(len(messages), 2)
        self.assertTrue(any("neither UTF-8" in m for m in messages), messages)
        self.assertTrue(any("does not parse" in m for m in messages), messages)
        self.assertFalse(list(self.root.rglob("*.bak")))

    def test_backups_are_never_overwritten(self):
        p = write_chunk(self.root, 0, 0, json.dumps({"n": "’"}, ensure_ascii=False).encode("cp1252"))
        (p.parent / "chunk.json.cp1252.bak").write_bytes(b"earlier backup")
        changed, _ = TR.repair(p)
        self.assertTrue(changed)
        self.assertEqual((p.parent / "chunk.json.cp1252.bak").read_bytes(), b"earlier backup")
        self.assertTrue((p.parent / "chunk.json.cp1252.1.bak").is_file())


if __name__ == "__main__":
    unittest.main()
