"""Compile Aaron's local CC0 materials. Run under guard.py. No network access."""
import csv
import hashlib
import json
import tempfile
import finish_people as finish
from pathlib import Path

from PIL import Image, ImageStat

library = Path("D:/Downloads/CharacterTextures")
target = Path("D:/WorldForge/assets/people-materials-v1")
bodies = target.parent / "people-v2"
cloth = ("rough_linen", "denim_fabric_03", "poly_wool_herringbone",
         "hessian_230", "gingham_check", "brown_leather")
portraits = {
    "mskin12": "young_lightskinned_male_diffuse_Bronze.png",
    "mskin13": "old_eurasian_male_diffuse.png",
    "fskin12": "young_lightskinned_female_diffuse_freckles.png",
    "fskin13": "old_eurasian_female_diffuse.png",
    "mskin10_s": "Aksel_Skin_SPEC.png",
    "mskin11_s": "skin_male_african_middleage_SPEC.png",
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def resolve():
    with (library / "manifest.csv").open(encoding="utf-8-sig") as f:
        rows = {r["id"]: r for r in csv.DictReader(f) if r["status"] == "complete"}
    files = {}
    for group in (*cloth, "skins01", "skins02", "system_hair_materials01"):
        row = rows[group]
        if row["license"] != "CC0-1.0" or row["source"] != ("PolyHaven" if group in cloth else "MakeHuman"):
            raise ValueError("Unverified licence or source for " + group)
        folder = (library / row["folder"]).resolve()
        if not folder.is_relative_to(library.resolve()):
            raise ValueError(folder)
        files[group] = {p.name: p for p in folder.rglob("*.png")}
    result = {}
    for i, name in enumerate(cloth):
        result["thread" + str(i)] = [files[name][f"{name}_{key}_2k.png"] for key in
                                      ("albedo" if i == 5 else "diff", "nor_gl", "rough")]
    for name, filename in portraits.items():
        result[name] = [files["skins01" if name.startswith("f") else "skins02"][filename]]
    for name, source in {"short02": "short02_diffuse_mat_02.png", "short04": "short04_Brown.png",
                         "ponytail01": "ponytail01_Brown.png"}.items():
        result["fibre_"+name] = [files["system_hair_materials01"][source]]
    result["mskin10"] = [files["skins02"]["young_lightskinned_male_diffuse_Freckles.png"]]
    result["mskin10_n"] = [files["skins02"]["Aksel_Skin_NRM.png"]]
    result["sleeve"] = [result["thread0"][0]]
    for name in ("short01","short03"):
        result["fibre_"+name] = [bodies / (name+".rgba")]
    for part in ("fday","fskirt","mday"):
        result["tailor_"+part]=[bodies/(part+".rgba")]
    licences={k:(rows[k]["license"],rows[k]["source_page"]) for k in files}
    timber=Path("D:/Downloads/timberassets/wood")
    pins={"color":("","264e61b9f17d0e941e1ee11e727d6f015f68da554226e6e453fbbabe5cd31221"),
          "normal":("_n","c5a8ca952067c5a0badc0346e0ac24b0031868cf4ad50a11b01820e03e088c1c"),
          "roughness":("_orm","504a0c3eab14e352ea5aab94c13fd2ab5611d35bd005c0a7184273327aa332d4")}
    if all((timber/(k+".png")).exists() and digest(timber/(k+".png"))==v[1] for k,v in pins.items()):
        for k,(suffix,_) in pins.items():
            result["wood094"+suffix]=[timber/(k+".png")]
        licences["wood094"]=("CC0-1.0","https://ambientcg.com/view?id=Wood094")
    return result, licences


def load(path, size):
    with Image.open(path) as im:
        return im.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)


def compile_map(paths):
    if len(paths) == 1:
        spec = "_SPEC" in paths[0].name
        return load(paths[0], 1024 if spec else 2048).convert("RGBA")
    # Store tangent-space xy, relative luminance and roughness. Dyeing retains
    # local variation while keeping collars, buttons and baked folds in the base UV.
    diffuse, normal, rough = [load(p, 1024) for p in paths]
    luma = diffuse.convert("L")
    mean = ImageStat.Stat(luma).mean[0]
    luma = luma.point([max(0, min(255, round(128 * i / max(1, mean)))) for i in range(256)])
    return Image.merge("RGBA", (*normal.split()[:2], luma, rough.getchannel("R")))


def bake():
    maps, licences = resolve()
    target.mkdir(exist_ok=True)
    manifest = target / "index.json"
    receipt = target / "sources.json"
    inputs = {str(p): digest(p) for paths in maps.values() for p in paths}
    inputs.update({name:digest(bodies/name) for name in finish.components()})
    inputs["finish"] = digest(Path(finish.__file__))
    models=target.parents[1]/"Factory/Exports"
    for sex in ("male","female"):
        inputs[sex]=digest(models/sex/"reference/adult/asset.glb")
        inputs[sex+"-bind"]=digest(bodies/(sex[0]+"body.skm"))
    inputs["compiler"] = digest(Path(__file__))
    if receipt.exists() and manifest.exists():
        previous = json.loads(receipt.read_bytes())
        if previous.get("inputs") == inputs and previous.get("manifest") == digest(manifest):
            if all((target / p).is_file() and digest(target / p) == key
                   for p, key in json.loads(manifest.read_bytes()).items()):
                print("Character material pack verified, no changes")
                return
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        stage = Path(tmp)
        hashes = {}
        for sex in ("male","female"):
            for suit in range(3):
                out=stage/(sex[0]+str(suit)+"_body.skm")
                finish.coverage(bodies/(sex[0]+"body.skm"),models/sex/"reference/adult/asset.glb",suit,out)
                hashes[out.name]=digest(out)
        for name in finish.components():
            source=bodies/name
            if source.stem.endswith("eyes_hd"):
                out=stage/("cut_"+name)
                finish.eyes(source,out)
            elif source.stem[1:] in finish.styles:
                if source.stem.endswith(("short02","short03")):
                    cut=stage/("cut_"+name)
                    finish.tailor(source,cut)
                    hashes[cut.name]=digest(cut)
                    source=cut
                out=stage/(Path(name).stem+"_locks.skm")
                finish.locks(source,out)
            else:
                out=stage/("cut_"+name)
                finish.tailor(source,out)
            hashes[out.name]=digest(out)
        maps["locks"]=[]
        for name, paths in maps.items():
            if name.startswith("wood094"):
                image=finish.wood_image(paths[0])
            elif name.startswith("tailor_"):
                image=finish.cloth_base(paths[0])
            elif name in ("mskin10","mskin10_n","mskin10_s"):
                image=finish.portrait(paths[0])
            elif name=="sleeve":
                image=finish.sleeve(paths[0])
            elif name=="locks":
                image=finish.lock_image()
            elif name.startswith("fibre_"):
                image=finish.hair_image(paths[0])
            else:
                image=compile_map(paths)
            out = stage / (name + ".rgba")
            with out.open("wb") as f:
                while True:
                    f.write(image.tobytes())
                    if image.width == 1:
                        break
                    n = image.width // 2
                    image = image.resize((n, n), Image.Resampling.BOX)
            hashes[out.name] = digest(out)
            print(name, flush=True)
        for name, key in hashes.items():
            if not (target / name).exists() or digest(target / name) != key:
                (stage / name).replace(target / name)
        (stage / manifest.name).write_text(json.dumps(hashes, indent=2))
        (stage / manifest.name).replace(manifest)
        (stage / receipt.name).write_text(json.dumps(dict(inputs=inputs, licences=licences,
                                                         manifest=digest(manifest)), indent=2))
        (stage / receipt.name).replace(receipt)


if __name__ == "__main__":
    bake()
