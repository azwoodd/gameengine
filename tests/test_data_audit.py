"""Rebuild GLB metadata around the unmodified golden BIN to test ingest failures."""
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest

from tools.assetc.assetc import cell, compile_fixture, read_mesh
from geo_worker.grid import bounds

ROOT=Path(__file__).resolve().parents[1]
G=ROOT/"fixtures/golden"

class AuditData(unittest.TestCase):
    def test_glb_variants(self):
        blob=(G/"wedge.glb").read_bytes()
        size=struct.unpack_from("<I",blob,12)[0]
        mutations=[
            ("empty scene",lambda m:m["scenes"][0].update(nodes=[])),
            ("second scene",lambda m:m["scenes"].append({"nodes":[0]})),
            ("morph",lambda m:m["meshes"][0]["primitives"][0].update(targets=[{"POSITION":0}])),
            ("weights",lambda m:m["nodes"][0].update(weights=[1])),
            ("transform",lambda m:m["nodes"][0].update(translation=[1,0,0])),
            ("unaligned",lambda m:m["bufferViews"][0].update(byteOffset=1)),
            ("count",lambda m:m["accessors"][0].update(count=65536)),
            ("fractional offset",lambda m:m["accessors"][0].update(byteOffset=0.5)),
            ("type",lambda m:m["meshes"][0]["primitives"][0].update(mode=1)),
            ("required extension",lambda m:m.update(extensionsRequired=["VENDOR_unknown"])),
            ("missing position",lambda m:m["meshes"][0]["primitives"][0]["attributes"].pop("POSITION")),
            ("external image",lambda m:m["images"][0].update(uri="other.png")),
            ("skin",lambda m:m.update(skins=[{}])),
        ]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"variant.glb"
            for name,alter in mutations:
                meta=json.loads(blob[20:20+size])
                alter(meta)
                raw=json.dumps(meta).encode()
                raw+=b" "*(-len(raw)%4)
                tail=blob[20+size:]
                p.write_bytes(struct.pack("<4sIII4s",b"glTF",2,20+len(raw)+len(tail),len(raw),b"JSON")+raw+tail)
                with self.subTest(name=name), self.assertRaises(ValueError):
                    read_mesh(p)
            data=bytearray(blob)
            meta=json.loads(blob[20:20+size])
            view=meta["bufferViews"][meta["accessors"][1]["bufferView"]]
            struct.pack_into("<H",data,28+size+view.get("byteOffset",0),65535)
            p.write_bytes(data)
            with self.assertRaisesRegex(ValueError,"indices"):
                read_mesh(p)

    def test_coordinates(self):
        for value in (math.nan,math.inf,-math.inf,1e308,-2000000001,2000000001):
            with self.subTest(value=value), self.assertRaises(ValueError):
                cell([0,value,0],125)
        for value in (-125.,125.):
            for n in (math.nextafter(value,-math.inf),value,math.nextafter(value,math.inf)):
                self.assertEqual(cell([n,0,-n],125),[math.floor(n/125)]*2)
        self.assertEqual(cell([-2e9,0,-2e9],1),[-2000000000,2000000000])
        for size in (0,1e-300,math.nan,10001):
            with self.assertRaises(ValueError):
                cell([0,0,0],size)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"wedge.glb").write_bytes((G/"wedge.glb").read_bytes())
            s=json.loads((G/"source.json").read_text(encoding="utf-8"))
            for field,value in [("position_m",[1e308,0,0]),("rotation_xyzw",[0,0,0,0]),("scale",math.inf)]:
                source=json.loads(json.dumps(s))
                source["placements"][0][field]=value
                (p/"source.json").write_text(json.dumps(source), encoding="utf-8", newline="\n")
                with self.assertRaises(ValueError):
                    compile_fixture(p/"source.json")

    def test_grid(self):
        w=json.loads((ROOT/"sample_worlds/castlefield.world.json").read_text(encoding="utf-8"))
        for k,v in [("chunk_m",0),("cell_m",0),("chunk_m",251),("buffer_m",-1),("h0",math.nan)]:
            with self.assertRaises(ValueError):
                bounds({**w,k:v},0,0)
        with self.assertRaises(ValueError):
            bounds(w,2**31,0)
