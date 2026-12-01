"""Dataset provenance for a geographic world, and the publication gate (AC-23).

  python -B geo_worker/provenance.py build    --world worlds/castlefield   # from data/cache indices
  python -B geo_worker/provenance.py validate --world worlds/castlefield   # exit 1 + reasons if not publishable

validate() refuses publication when any dataset lacks a licence, attribution, coverage bounds that
contain every acquisition chunk context, a CRS, a vertical datum or a SHA-256 digest (and, when the
cached file is present, when the digest does not match it).
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

REQUIRED = ("provider", "dataset", "version", "licence", "attribution", "crs", "vertical_datum",
            "coverage_bounds", "acquired", "source_url", "sha256")
LICENCES = {"OGL-UK-3.0", "ODbL-1.0", "CDLA-Permissive-2.0", "CC-BY-4.0", "CC0-1.0"}

EA_ATTRIBUTION = ("\u00a9 {credit} Contains Environment Agency information licensed under the Open "
                  "Government Licence v3.0.")
OSM_ATTRIBUTION = "© OpenStreetMap contributors, available under the Open Database Licence (ODbL) v1.0."


def build(world_dir):
    import rasterio
    import numpy as np
    from rasterio.windows import from_bounds
    from acquire import load_world, acquisition_bounds
    world, geo = load_world(world_dir)
    box = acquisition_bounds(world, geo)
    datasets = []
    import geocache
    ea = geocache.ea_index(world_dir)       # V1.4: this project's tiles; V1.3 projects: the shared index
    for role, prod in sorted(ea["products"].items()):
        for t in prod["tiles"]:
            tif = ROOT / t["geotiff"]
            with rasterio.open(tif) as ds:
                b = ds.bounds
                w = from_bounds(*box, transform=ds.transform)
                a = ds.read(1, window=w, masked=True)
                nod = float(np.ma.count_masked(a) / a.size * 100)
                crs = f"EPSG:{ds.crs.to_epsg()}"
                nodata = ds.nodata
                tr = list(ds.transform)[:6]
            meta = json.loads(json.dumps(t["members"]))
            xml = next((tif.parent / m for m in t["members"] if m.endswith(".tif.xml")), None)
            credit = "Environment Agency copyright and/or database right."
            if xml and xml.exists():
                m = re.search(r"<idCredit>([^<]*)</idCredit>", xml.read_text(errors="replace", encoding="utf-8"))
                if m:
                    credit = m.group(1).strip()
            datasets.append({
                "key": f"ea_{role}",
                "provider": "Environment Agency (Defra Data Services Platform)",
                "dataset": prod["label"],
                "product_id": prod["product"],
                "version": f"{prod['year']} composite, 1 m, tile {t['tile_label']} (survey flown 2020-02-05..2020-03-10)",
                "licence": "OGL-UK-3.0",
                "licence_url": "http://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
                "attribution": EA_ATTRIBUTION.format(credit=credit),
                "crs": crs,
                "vertical_datum": "Ordnance Datum Newlyn (OSGM15/OSTN15), metres; vertical accuracy +/-15 cm RMSE (EA metadata)",
                "coverage_bounds": [b.left, b.bottom, b.right, b.top],
                "coverage_crs": crs,
                "nodata_value": nodata,
                "nodata_percent_in_acquisition_area": round(nod, 4),
                "raster_transform": tr,
                "acquired": ea["acquired"],
                "source_url": t["uri"],
                "catalogue_search": ea["search_url"],
                "file": t["archive"],
                "sha256": t["archive_sha256"],
                "bytes": t["archive_bytes"],
                "members_sha256": meta,
            })
    release = geo["overture_release"]
    for d in geocache.overture_dirs(world_dir, geo).values():
        sel = json.loads((d / "selection.json").read_text(encoding="utf-8"))
        fc = json.loads((d / "features.geojson").read_text(encoding="utf-8"))
        lic = {}
        for f in fc["features"]:
            for s in f["properties"].get("sources") or []:
                lic.setdefault(s.get("dataset") or "unknown", set()).add(s.get("license") or "unknown")
        lic = {k: sorted(v) for k, v in sorted(lic.items())}
        flat = sorted({x for v in lic.values() for x in v})
        theme_licence = "ODbL-1.0" if sel["theme"] in ("buildings", "transportation", "base") else None
        from acquire import bng_to_wgs84_bbox
        datasets.append({
            "key": f"overture_{sel['theme']}_{sel['type']}",
            "provider": "Overture Maps Foundation",
            "dataset": f"Overture {sel['theme']}/{sel['type']}",
            "version": f"release {release}",
            "licence": theme_licence,
            "licence_note": "Overture attribution page lists Buildings, Transportation and Base themes as ODbL; "
                            "per-source licences found in this extract: " + json.dumps(lic),
            "source_licences": flat,
            "attribution": f"© Overture Maps Foundation ({release}); {OSM_ATTRIBUTION}"
                           + (" Includes Microsoft ML building footprints (ODbL)." if "Microsoft ML Buildings" in lic else ""),
            "crs": "OGC:CRS84 (WGS84 lon/lat); converted to EPSG:27700 with pyproj Helmert (OSTN15 grid unavailable) "
                   f"plus measured alignment offset {geo.get('vector_alignment_offset_m')} m",
            "vertical_datum": "not applicable (2D vector data; heights from EA LIDAR)",
            "coverage_bounds": sel["bbox_bng"],
            "coverage_crs": "EPSG:27700",
            "coverage_bounds_wgs84": sel["bbox_wgs84"],
            "nodata_percent_in_acquisition_area": None,
            "feature_count": sel["features"],
            "acquired": sel["acquired"],
            "source_url": f"{sel['bucket']}/release/{release}/theme={sel['theme']}/type={sel['type']}/",
            "source_files": [{"key": x["key"], "etag": x["etag"], "row_groups": x["row_groups"]} for x in sel["selected"]],
            "file": str((d / "features.geojson").relative_to(ROOT)),
            "sha256": sel["features_sha256"],
        })
    osm = ROOT / "data/cache/osm/attempt.json"
    unavailable = []
    if osm.exists():
        a = json.loads(osm.read_text(encoding="utf-8"))
        if a.get("status") != "ok":
            unavailable.append({"provider": "OpenStreetMap via Overpass", "url": a["url"], "status": a["status"],
                                "error": a.get("error"), "attempted": a.get("attempted"),
                                "consequence": "Overture used instead (contains OSM-derived ODbL data)"})
    prov = {"version": 1, "world": world["id"], "crs": world["crs"], "h0": world["h0"],
            "h0_reason": geo.get("h0_reason"), "acquisition_bounds_bng": box,
            "acquisition_chunks": geo["acquire_chunks"], "datasets": datasets, "unavailable": unavailable,
            "notes": ["No dataset here is an exact survey of buildings or roads; generated geometry is an estimate "
                      "(see per-record confidence in chunk.json)."]}
    (Path(world_dir) / "provenance.json").write_text(json.dumps(prov, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return prov


def validate(prov, required_bounds=None, check_files=True):
    """Return a list of reasons publication must be refused (empty list = publishable)."""
    bad = []
    if not isinstance(prov, dict) or not prov.get("datasets"):
        return ["no datasets recorded"]
    for d in prov["datasets"]:
        name = d.get("key") or d.get("dataset") or "<unnamed>"
        for k in REQUIRED:
            v = d.get(k)
            if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, list) and not v):
                bad.append(f"{name}: missing {k}")
        if d.get("licence") and d["licence"] not in LICENCES:
            bad.append(f"{name}: unrecognised licence {d['licence']!r}")
        if d.get("sha256") and not re.fullmatch(r"[0-9a-f]{64}", str(d["sha256"])):
            bad.append(f"{name}: malformed sha256")
        cb = d.get("coverage_bounds")
        if isinstance(cb, list) and len(cb) == 4 and required_bounds:
            for rb in required_bounds:
                if not (cb[0] <= rb[0] and cb[1] <= rb[1] and cb[2] >= rb[2] and cb[3] >= rb[3]):
                    bad.append(f"{name}: coverage {cb} does not contain required {rb}")
        elif cb is not None and (not isinstance(cb, list) or len(cb) != 4):
            bad.append(f"{name}: malformed coverage_bounds")
        if check_files and d.get("file") and d.get("sha256"):
            from acquire import sha256_file
            path = ROOT / d["file"]
            if path.exists() and sha256_file(path) != d["sha256"]:
                # V1.3: providers re-pack downloads (the EA zips differ byte-wise on every request). The archive is
                # accepted when every recorded member - the data actually used - still has its recorded digest.
                if not _members_match(path, d.get("members_sha256")):
                    bad.append(f"{name}: cached file digest mismatch ({d['file']})")
    return bad


def _members_match(archive, members):
    """True when the archive contains exactly the recorded members with the recorded SHA-256 digests."""
    import hashlib
    import zipfile
    if not members:
        return False
    try:
        with zipfile.ZipFile(archive) as z:
            names = {Path(i.filename).name: i for i in z.infolist() if not i.is_dir()}
            if set(names) != set(members):
                return False
            return all(hashlib.sha256(z.read(names[n])).hexdigest() == members[n] for n in members)
    except (OSError, zipfile.BadZipFile):
        return False


def required_contexts(world_dir, chunks=None):
    from acquire import load_world
    from grid import bounds
    world, geo = load_world(world_dir)
    return [bounds(world, i, j)["context"] for i, j in (chunks or geo["acquire_chunks"])]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["build", "validate"])
    p.add_argument("--world", default=str(ROOT / "worlds/castlefield"))
    p.add_argument("--file", help="validate this provenance file instead of <world>/provenance.json")
    a = p.parse_args(argv)
    if a.command == "build":
        prov = build(a.world)
        print(json.dumps({"datasets": len(prov["datasets"]), "unavailable": len(prov["unavailable"])}))
        return 0
    path = Path(a.file) if a.file else Path(a.world) / "provenance.json"
    prov = json.loads(path.read_text(encoding="utf-8"))
    bad = validate(prov, required_contexts(a.world))
    print(json.dumps({"publishable": not bad, "reasons": bad}, indent=1))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
