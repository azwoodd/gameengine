"""Package a reviewed Git index, verify every archive member and emit audit sidecars."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "STARTER_FILE_MANIFEST.json"
REPORT = "AUDIT_CORRECTION_REPORT.md"
ZIP = "OpenWorldEngine_Starter_v0.2.zip"

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main(out):
    # Stage reviewed files first. Read exact index bytes so checkout EOL cannot cause drift.
    names = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().split("\0")
    files = {}
    for name in sorted(filter(None,names)):
        p = PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name:
            raise ValueError("unsafe Git index path")
        if name != MANIFEST:
            files[name]=subprocess.check_output(["git","show",":"+name],cwd=ROOT)
    manifest = dict(version=1,algorithm="SHA-256",excluded=[MANIFEST],
                    note="Manifest excludes itself. ZIP and final checksum are external sidecars.",
                    files=[dict(path=k,size=len(v),sha256=sha(v)) for k,v in files.items()])
    files[MANIFEST]=(json.dumps(manifest,indent=2)+"\n").encode()
    out.mkdir(exist_ok=True,parents=True)
    with zipfile.ZipFile(out/ZIP,"w") as z:
        for name,data in sorted(files.items()):
            member=zipfile.ZipInfo(name,(2026,11,29,0,0,0))
            member.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(member,data)
    with zipfile.ZipFile(out/ZIP) as z:
        assert z.testzip() is None and len(z.namelist())==len(files)
        assert set(z.namelist())==set(files)
        for name,data in files.items():
            if z.read(name)!=data:
                raise ValueError("archive content mismatch: "+name)
    for name in (REPORT,MANIFEST):
        (out/name).write_bytes(files[name])
    (out/"STARTER_CHECKSUMS.txt").write_bytes((sha((out/ZIP).read_bytes())+"  "+ZIP+"\n").encode())
    for name,source in [("WorldBuilder_Starter_v0.2.zip","packages/WorldBuilder_Starter_v0.2.zip"),
                        ("STARTER_CHANGELOG_v0.2.md","STARTER_CHANGELOG_v0.2.md"),
                        ("Update-BobbinMill.ps1","scripts/update-checkout.ps1")]:
        (out/name).write_bytes(files[source])
    with (out/"STARTER_CHECKSUMS.txt").open("ab") as stream:
        name="WorldBuilder_Starter_v0.2.zip"
        stream.write((sha((out/name).read_bytes())+"  "+name+"\n").encode())
    print(f"Verified {len(files)} files and ZIP CRCs. SHA-256 {sha((out/ZIP).read_bytes())}")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    main(p.parse_args().output.resolve())
