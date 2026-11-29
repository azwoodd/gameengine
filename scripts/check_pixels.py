"""Optional independent DDS decoder check. Requires Pillow with BC5/BC7 support."""
from pathlib import Path
from PIL import Image

base = Path(__file__).resolve().parents[1]/"fixtures/golden/maps"
for name, channels in [("base",3),("orm",3),("normal",2)]:
    with Image.open(base/(name+".png")) as src, Image.open(base/(name+".dds")) as dds:
        for a,b in zip(src.getdata(),dds.getdata(),strict=True):
            if max(abs(x-y) for x,y in zip(a[:channels],b[:channels])) > 2:
                raise ValueError(f"{name} failed byte-level colour check: {a}, {b}")
    print(f"PASS {name} decoded channels {channels}")
