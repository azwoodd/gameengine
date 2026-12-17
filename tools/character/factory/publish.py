"""Publish only when every source that the runtime manifest references is present."""
from pathlib import Path
from recipes import core,root,plan

destination=root.parent/"assets/people-v2"
version=root/"published.json"


def signature():
    sources={}
    for mode in ("Characters","Clothes"):
        for job in plan("Both",mode):
            folder=core.destination(root,job)
            if not core.verify(folder,job):
                return None
            sources[str(folder.relative_to(root))]=core.digest(folder/"receipt.json")
    for module in ("compile_people.py","publish.py"):
        sources[module]=core.digest(Path(__file__).with_name(module))
    return core.recipe_hash(sources)


def current(key):
    try:
        report=core.read_json(version)
        if key!=report["source"] or core.digest(destination/"index.json")!=report["index"]:
            return False
        return all(core.digest(destination/name)==value for name,value in
                   core.read_json(destination/"index.json").items())
    except (OSError,ValueError,KeyError):
        return False


def publish(stage,key):
    manifest={p.name:core.digest(p) for p in stage.iterdir() if p.suffix in (".rgba",".skm")}
    if len(manifest)<175 or not key:
        raise ValueError("Missing character components")
    destination.mkdir(exist_ok=True)
    for name,value in manifest.items():
        target=destination/name
        if not target.exists() or core.digest(target)!=value:
            (stage/name).replace(target)
    core.write_json(destination/"index.json",manifest)
    core.write_json(version,dict(source=key,index=core.digest(destination/"index.json")))
