"""Engine MCP server: protocol and argument checks without a world or engine (python -m unittest)."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "studio_mcp"))
import bridge  # noqa: E402
import server  # noqa: E402


class FakeBridge:
    root = Path(".")

    def status(self):
        return {"desired_revision": "0" * 64}

    def search(self, kind, query="", limit=50):
        return {"kind": kind, "query": query, "limit": limit}

    def entity(self, placement_id):
        return {"placement": {"id": placement_id}}


def run(tools, *messages):
    out = io.StringIO()
    server.serve(tools, "test", io.BytesIO("".join(json.dumps(m) + "\n" for m in messages).encode()), out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


class ServerTests(unittest.TestCase):
    def test_read_only_tool_set(self):
        names = {t["name"] for t in server.tools_for(FakeBridge(), allow_write=False)}
        self.assertEqual(names, {"world_status", "world_search", "world_inspect_entity"})

    def test_write_tools_have_no_shell_or_code(self):
        names = {t["name"] for t in server.tools_for(FakeBridge(), allow_write=True)}
        self.assertTrue({"studio_stage_transform", "worldbuilder_publish_selected", "worldbuilder_rollback"} <= names)
        for bad in ("shell", "exec", "python", "eval", "run", "script", "file"):
            self.assertFalse([n for n in names if bad in n], bad)

    def test_handshake_list_call_and_errors(self):
        tools = server.tools_for(FakeBridge(), allow_write=False)
        r = run(tools,
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "world_search", "arguments": {"kind": "assets", "query": "mill"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                 "params": {"name": "world_search", "arguments": {"kind": "files"}}},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                 "params": {"name": "world_inspect_entity", "arguments": {"placement_id": "../../etc"}}},
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "shell", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 7, "method": "resources/list"})
        self.assertEqual([m["id"] for m in r], [1, 2, 3, 4, 5, 6, 7])        # notification got no answer
        self.assertEqual(r[0]["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(len(r[1]["result"]["tools"]), 3)
        self.assertEqual(r[2]["result"]["structuredContent"]["query"], "mill")
        self.assertTrue(r[3]["result"]["isError"] and r[4]["result"]["isError"])
        self.assertEqual(r[5]["error"]["code"], -32602)
        self.assertEqual(r[6]["error"]["code"], -32601)

    def test_extra_arguments_refused(self):
        sch = server.schema({"a": server.N}, ["a"])
        with self.assertRaises(ValueError):
            server.check_args(sch, {"a": 1, "b": 2})
        with self.assertRaises(ValueError):
            server.check_args(sch, {"a": True})
        with self.assertRaises(ValueError):
            server.check_args(server.schema({"v": server.VEC3}), {"v": [1, 2]})
        with self.assertRaises(ValueError):
            server.check_args(server.schema({"v": server.VEC3}), {"v": [1, "x", 2]})


class StepTests(unittest.TestCase):
    def test_whitelist(self):
        self.assertEqual(bridge._check_step({"do": "frame"})["do"], "frame")
        for bad in ({"do": "quit"}, {"do": "click"}, {"do": "key", "key": "Delete"}, {"do": "drag"}, "frame"):
            with self.assertRaises(ValueError):
                bridge._check_step(bad)

    def test_outputs_are_bare_names(self):
        bridge._check_step({"do": "screenshot", "path": "ok-1.png"})
        for path in ("../x.png", "C:/x.png", "a/b.png", "x.jpg", ".png"):
            with self.assertRaises(ValueError):
                bridge._check_step({"do": "screenshot", "path": path})


A, B_ID = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


class Recorder(FakeBridge):
    def __init__(self):
        self.studio_calls, self.wb_calls = [], []

    def studio(self, steps, timeout=60.0):
        self.studio_calls.append([bridge._check_step(dict(s)) for s in steps])
        return {"failed": False}

    def worldbuilder(self, kind, args=None, timeout=600.0):
        self.wb_calls.append((kind, args))
        return {"ok": True}


def call(recorder, name, arguments):
    tools = server.tools_for(recorder, allow_write=True)
    r = run(tools, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
    return r[0]["result"]


class GroupToolTests(unittest.TestCase):
    def test_select_a_group_in_one_step(self):
        recorder = Recorder()
        self.assertFalse(call(recorder, "studio_select", {"placement_ids": [A, B_ID]}).get("isError"))
        self.assertEqual(recorder.studio_calls[0][0], {"do": "select", "placements": [A, B_ID], "delay": 0.1})
        self.assertEqual(recorder.studio_calls[0][1]["do"], "inspect")

    def test_a_full_group_of_256_fits(self):
        ids = [f"00000000-0000-4000-8000-{i:012d}" for i in range(256)]
        self.assertFalse(call(Recorder(), "studio_select", {"placement_ids": ids}).get("isError"))

    def test_select_needs_exactly_one_form(self):
        for args in ({}, {"placement_id": A, "placement_ids": [B_ID]}):
            self.assertTrue(call(Recorder(), "studio_select", args)["isError"])

    def test_group_transform_selects_the_whole_group_first(self):
        recorder = Recorder()
        call(recorder, "studio_stage_transform", {"placement_ids": [A, B_ID], "translate": [1, 0, 0]})
        steps = recorder.studio_calls[0]
        self.assertEqual([s["do"] for s in steps], ["select", "transform", "edits"])
        self.assertEqual(steps[0]["placements"], [A, B_ID])

    def test_drop_to_ground(self):
        recorder = Recorder()
        call(recorder, "studio_drop_to_ground", {})
        self.assertEqual(recorder.studio_calls[0][0]["do"], "drop_to_ground")

    def test_session_import_and_apply(self):
        recorder = Recorder()
        call(recorder, "worldbuilder_import_session", {"session": A})
        call(recorder, "worldbuilder_apply_session", {"session": A})
        self.assertEqual(recorder.wb_calls, [("import_session", {"session": A}), ("apply_session", {"session": A})])
        self.assertTrue(call(Recorder(), "worldbuilder_import_session", {"session": "../x"})["isError"])
        self.assertTrue({"import_session", "apply_session"} <= bridge.WB_KINDS)


class NameSearchTests(unittest.TestCase):
    def test_find_placements_by_readable_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "source" / "worldbuilder"
            folder.mkdir(parents=True)
            (folder / "names.json").write_text(json.dumps({"version": 1, "placements": {
                A: {"name": "1830 Warehouse | roof", "collection": "Context"}, B_ID: {"name": "Canal wall"}}}),
                encoding="utf-8")
            found = bridge.find_names(Path(tmp), "warehouse", 10)
            self.assertEqual(found, {"matches": 1, "entries": [
                {"id": A, "name": "1830 Warehouse | roof", "collection": "Context"}]})
            self.assertEqual(bridge.find_names(Path(tmp), "", 1)["matches"], 2)
            self.assertEqual(len(bridge.find_names(Path(tmp), "", 1)["entries"]), 1)
        self.assertEqual(bridge.find_names(Path("no-such-world"), "x", 10), {"matches": 0, "entries": []})


if __name__ == "__main__":
    unittest.main()
