"""Serve small WGS84 survey pages inside the existing guarded atlas process."""
import hashlib
import json
import shutil
import struct
import threading
import time
from tempfile import NamedTemporaryFile
from pathlib import Path

import expedition_ground as earth


class VerifiedSurveys:
    """Reuse validation within one trip. Never retain open rasters or GDAL arrays."""
    def __init__(self):
        self.files={}

    @staticmethod
    def stamp(paths):
        out=[]
        for p in paths:
            if p.resolve(strict=True)!=p:
                raise ValueError("Unexpected raster path")
            s=p.stat()
            out.append((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns))
        return tuple(out)

    def sources(self,y,x,online):
        key=(y,x)
        if key in self.files:
            result,paths,stamp=self.files[key]
            if self.stamp(paths)==stamp:
                return result
        result=earth.sources(y,x,online)
        paths=result[:2]
        if key!=(54,-4):
            paths=(*paths,paths[0].parent/"source.json")
        if len(self.files)>=12:
            self.files.clear()
        self.files[key]=(result,paths,self.stamp(paths))
        return result

    def geoid(self):
        path=earth.LOCAL/"2"/"us_nga_egm08_25.tif"
        current=self.stamp([path])
        if self.files.get("geoid")!=current:
            earth.checked(path,earth.GEOID)
            self.files["geoid"]=current
        return path


def publish(folder, pin, key, online, verified=None):
    target = folder / ("%d_%d.bin" % key)
    if target.exists():
        return
    if shutil.disk_usage(folder).free < 10_000_000_000:
        raise ValueError("Insufficient disk space for surveys")
    dem, habitat, _ = earth.grid(*pin, online, page=key, verified=verified)
    assert dem.shape == (129,129) and habitat.shape == (257,257,4)
    payload = struct.pack("<ii2d", *key, *pin) + dem.tobytes() + habitat.tobytes()
    with NamedTemporaryFile(dir=folder, delete=False) as f:
        f.write(hashlib.sha256(payload).digest())
        f.write(payload)
    Path(f.name).rename(target)


STEPS = (32, 64, 128)   # metres between the posts of each ring of far land (engine/app/Vista.hpp)


def publish_vista(folder, pin, key, online, verified=None):
    """One page of far land: 128 posts a side and one over each edge, heights and cover."""
    level, i, j = key
    target = folder / ("%d_%d_%d.bin" % key)
    if target.exists():
        return
    if shutil.disk_usage(folder).free < 10_000_000_000:
        raise ValueError("Insufficient disk space for surveys")
    dem, cover, _ = earth.grid(*pin, online, page=(i,j), verified=verified, step=STEPS[level], border=True)
    assert dem.shape == (131,131) and cover.shape == (131,131,4)
    payload = struct.pack("<iii2d", *key, *pin) + dem.tobytes() + cover.tobytes()
    with NamedTemporaryFile(dir=folder, delete=False) as f:
        f.write(hashlib.sha256(payload).digest())
        f.write(payload)
    Path(f.name).rename(target)


def next_vista(world, pin, online, verified, retry):
    """The first page of far land still asked for. Never more than one, so the ground underfoot goes first."""
    want, pages = world/"cache"/"survey-v1"/"vista.txt", world/"terrain"/"vista-v1"
    if (not want.is_file() or want.stat().st_size>4096 or want.resolve()!=want or not pages.is_dir()
            or pages.resolve()!=pages):
        return False
    for line in want.read_text(encoding="ascii").splitlines()[:80]:
        key = tuple(map(int,line.split()))
        if len(key)!=3 or not 0<=key[0]<3 or max(map(abs,key[1:]))>1024 or retry.get(key,0)>time.monotonic():
            continue
        if (pages/("%d_%d_%d.bin"%key)).exists():
            continue
        try:
            publish_vista(pages,pin,key,online,verified)
            return True
        except Exception as exc:
            retry[key]=time.monotonic()+300
            with (want.parent/"survey.log").open("a",encoding="utf8") as log:
                print(time.ctime(),"vista",key,exc,file=log)
            return True
    return False


def serve(world, stop, online=False):
    folder = world/"cache"/"survey-v1"
    anchor = json.loads((world/"world.json").read_bytes())["anchor"]
    pin = anchor["lat_deg"],anchor["lon_deg"]
    pages = world/"terrain"/"survey-v1"
    pending = folder/"want.txt"
    retry = {}
    verified=VerifiedSurveys()
    delay=.1
    while not stop.wait(delay):
        delay=.15
        try:
            if (not pending.is_file() or pending.stat().st_size>2048 or not pages.is_dir()
                    or pages.resolve()!=pages or folder.resolve()!=folder):
                if folder.resolve()==folder and next_vista(world,pin,online,verified,retry):
                    delay = .03
                continue
            busy = False
            lines = pending.read_text(encoding="ascii").splitlines()
            for line in lines[:16]:
                key = tuple(map(int,line.split()))
                if len(key)!=2 or max(map(abs,key))>1024 or retry.get(key,0)>time.monotonic():
                    continue
                if (pages/("%d_%d.bin"%key)).exists():
                    continue
                busy = True
                try:
                    # Preserve existing cache-only worlds, including exact heights after a source update.
                    source=folder/("%d_%d.bin"%key)
                    if source.is_file() and source.resolve()==source and source.stat().st_size==56+129*129*4+257*257*4:
                        raw=source.read_bytes()
                        if raw[32:56]==struct.pack("<ii2d",*key,*pin) and hashlib.sha256(raw[32:]).digest()==raw[:32]:
                            with NamedTemporaryFile(dir=pages,delete=False) as f:
                                f.write(raw)
                            Path(f.name).rename(pages/source.name)
                            continue
                    publish(pages,pin,key,online,verified)
                    delay=.015
                except Exception as exc:
                    retry[key]=time.monotonic()+60
                    with (folder/"survey.log").open("a",encoding="utf8") as log:
                        print(time.ctime(),key,exc,file=log)
                break  # Pick up a changed direction before starting another page.
            if not busy and next_vista(world,pin,online,verified,retry):
                delay = .03
        except (OSError,ValueError):
            continue


def start(world, online=False):
    stop=threading.Event()
    worker=threading.Thread(target=serve,args=(world,stop,online),daemon=True,name="Survey")
    worker.start()
    return stop,worker
