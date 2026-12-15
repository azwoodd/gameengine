"""Guarded character pack and disposable wardrobe checks for run.ps1."""
from pathlib import Path
import runpy
import sys

factory = Path(__file__).resolve().parents[2] / "tools/character/factory"
sys.path.insert(0, str(factory))
if "patterns" in sys.argv:
    import tempfile
    import json
    import overnight as jobs
    from unittest.mock import patch
    with tempfile.TemporaryDirectory(dir=jobs.home/"Factory") as temp:
        root=Path(temp)
        with patch.multiple(jobs, drafts=root/"patterns",pack=root/"outfits",book=root/"outfits/collection.json"):
            jobs.run("draft")
            jobs.run("make",1)
            first=json.loads(jobs.book.read_bytes())
            jobs.run("make")
            full=jobs.book.read_bytes()
            catalog=json.loads(full)
            for sex in jobs.sexes:
                assert len(catalog[sex])==36
                assert first[sex]==catalog[sex][:3]
                assert [row["slot"] for row in catalog[sex]]==list(range(3,39))
            jobs.run()
            assert jobs.book.read_bytes()==full
            path=jobs.pack/(catalog["female"][0]["upper"]+".skm")
            path.write_bytes(b"interrupted")
            jobs.make(12)
            assert jobs.digest(path.read_bytes())==path.stem
            assert jobs.book.read_bytes()==full
            print("Full library, resume, stable slots, deduplication and recovery passed")
    jobs.run("both",1)
elif "materials" in sys.argv:
    import character_maps
    character_maps.bake()
    character_maps.bake()  # verify receipts and the duplicate-free fast path
    import json
    import numpy as np
    import finish_people
    for name in json.loads((character_maps.target / "index.json").read_bytes()):
        path = character_maps.target / name
        if name.endswith(".rgba"):
            size = 512 if name == "locks.rgba" else 2048 if "skin" in name and not name.endswith(("_s.rgba","_n.rgba")) else 1024
            assert path.stat().st_size == 4*(4*size*size-1)//3, name
        elif name.endswith(".skm"):
            head, vertices, triangles = finish_people.read(path)
            assert triangles.max() < len(vertices) and np.isfinite(vertices["v"]).all()
            assert np.allclose(vertices["w"].sum(axis=1), 1., atol=.001)
            if name.endswith("_body.skm"):
                original,points,faces=finish_people.read(character_maps.bodies/(name[0]+"body.skm"))
                assert len(triangles)>len(faces)
                assert np.array_equal(points["w"],vertices["w"])
                assert np.array_equal(points["j"],vertices["j"])
                assert np.array_equal(points["v"][:,10:],vertices["v"][:,10:])
                if name[1]=="0":
                    chest=vertices["v"][np.unique(triangles),:3]
                    assert ((abs(chest[:,0])<.045)&(chest[:,1]<1.5)&(chest[:,1]>1.4)&(chest[:,2]<-.06)).any()
            if name.startswith("cut_"):
                source = character_maps.bodies / name[4:]
                original, points, faces = finish_people.read(source)
                if name.endswith("eyes_hd.skm"):
                    assert 0 < len(triangles) < len(faces)
                    assert not (vertices["v"][triangles,10:]>.87).all(axis=2).any()
                else:
                    assert original == head and np.array_equal(faces, triangles)
                for attr in ("j", "w"):
                    assert np.array_equal(points[attr], vertices[attr])
                assert np.array_equal(points["v"][:,10:], vertices["v"][:,10:])
    print("Verified mip chains, mesh indices, weights, UVs and skeletons")
else:
    runpy.run_path(str(factory / "check_game.py"), run_name="__main__")
