from pathlib import Path
import sys
root=Path("D:/WorldForge/Factory")
package=root/"Tools/bobbinmill_character_factory"
sys.path.insert(0,str(package))
import core
def fits():
    for j in core.read_json(package/"catalog.json")["jobs"]:
        if j["category"]=="fit_bodies":
            yield dict(body=j["body"], category=j["category"], id=j["id"], macro=j["macro"],
                       revision=1, required_files=["fit.npz","metadata.json","validation.json"])
def drafts():
    for sex in ["male","female"]:
        for name,preset,ease,slots in [
            ("work_trousers","TROUSERS",.12,["lower"]),
            ("sack_jacket","JACKET",.15,["outer"]),
            ("walking_skirt","SKIRT",.055,["lower"]),
            ("long_dress","DRESS",.12,["upper","lower"])]:
            if sex=="male" and preset in ("DRESS","SKIRT"):
                continue
            yield dict(category="drafts",body=sex,id=name,preset=preset,ease=ease,slots=slots,
                       revision=2,required_files=["metadata.json","validation.json","asset.glb","source.blend","pattern.json"])
def bodies():
    for sex in ["male","female"]:
        yield dict(body=sex,category="reference",id="adult",macro={"gender":float(sex=="male")},
                   revision=1, required_files=["asset.glb","source.blend","metadata.json",
                       "validation.json","skeleton.json","morphs.json","licence.json"])

def plan(selection, mode):
    from itertools import chain
    from fabrics import recipe
    jobs = chain([recipe()],drafts(),garments()) if mode == "Clothes" else chain(bodies(), fits(), appearance(), details())
    unique = {}
    for job in jobs:
        if job["body"]!="shared" and selection.lower() not in ("both", job["body"]):
            continue
        path = core.destination(root,job)
        if path in unique and unique[path]!=job:
            raise ValueError(f"Conflicting recipes for {path}")
        unique[path]=job
    return list(unique.values())


data=root/"profile/extensions/.user/user_default/mpfb/data"

def appearance():
    for sex in ("male","female"):
        components = [str(p.relative_to(data).as_posix()) for slot in ("hair","eyebrows")
                      for p in sorted((data/slot).glob("*/*.mhclo"))]
        required = ["metadata.json","validation.json"]+[Path(path).stem+".glb" for path in components]
        yield dict(body=sex,category="appearance",id="hair_and_brows",components=components,
                   revision=1,required_files=required)
        skins = [p for p in sorted((data/"skins").glob("*/*.mhmat")) if p.stem.endswith(("_"+sex,"_"+sex+"2"))]
        yield textures(sex,"skins",skins)
    yield textures("shared","eyes",sorted((data/"eyes").rglob("*.mhmat")))


def textures(sex,slot,materials):
    images={}
    for mat in materials:
        tex=next(line.split()[1] for line in mat.read_text().splitlines() if line.startswith("diffuseTexture "))
        path=mat.parent/tex
        images.setdefault(core.digest(path),str(path.relative_to(data).as_posix()))
    return dict(body=sex,category="textures",id=slot,images=images,revision=1,
                required_files=["metadata.json","validation.json"]+[Path(p).name for p in images.values()])


def details():
    for sex in ("male","female"):
        names=["lashes","eyes_hd"]
        if sex=="male":
            names+=["scruff","beard","moustache"]
        yield dict(body=sex,category="details",id="portrait",revision=1,
                   required_files=["metadata.json","validation.json"]+[n+".glb" for n in names])

def garments():
    for sex in ("male","female"):
        items={"shoes":"shoes04","hat":"fedora01"}
        if sex=="male":
            items.update(day="male_casualsuit01",formal="toigo_male_suit_3",double="toigo_male_double-breasted_suit")
        else:
            items.update(day="female_elegantsuit01",formal="toigo_female_double-breasted_suit",
                         double="toigo_female_suit",skirt="toigo_long_full_skirt")
        yield dict(body=sex,category="tailored",id="clothing",items=items,revision=1,
                   required_files=["metadata.json","validation.json"]+[n+".glb" for n in items])

