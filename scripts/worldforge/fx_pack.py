"""Pack the Unity Labs CC0 fire and smoke flipbooks (assets/incoming/fire-flipbooks-unity-cc0-2026-12-15) into one
2048 square atlas for the game's flipbook sprites, with its mip chain, in a new folder. The originals are read only.

python fx_pack.py EXTRACTED_DIR DEST_DIR

Layout (pixels, x y w h; frames left to right, then top to bottom), as engine/app/ExpeditionArt.cpp kFx expects:
  Flame02 16x4       0    0 2048 1024   campfire flames
  WispySmoke01 8x8   0 1024 1024 1024   smoke
  Flame03 16x4    1024 1024 1024  512   torch flame
  CandleSmoke 20x4 1024 1536 1024  512   thin smoke
Flames are colour on black (drawn glowing); smoke is grey with alpha (drawn blended).
"""
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image

SHEETS = [('Flame02-flipbooks/Flame02_16x4.tga', 0, 0), ('WispySmoke01-flipbooks/WispySmoke01_8x8.tga', 0, 1024),
          ('Flame03-flipbooks/Flame03_16x4.tga', 1024, 1024), ('CandleSmoke01-flipbooks/CandleSmoke01_20x4.tga', 1024, 1536)]


def pack(src, dest):
    dest.mkdir(parents=True, exist_ok=False)
    atlas = Image.new('RGBA', (2048, 2048), (0, 0, 0, 0))
    for name, x, y in SHEETS:
        with Image.open(src / name) as im:
            atlas.paste(im.convert('RGBA'), (x, y))
    with (dest / 'fx.rgba').open('xb') as out:
        im = atlas
        while True:
            out.write(im.tobytes())
            if im.width == 1:
                break
            im = im.resize((im.width // 2,) * 2, Image.Resampling.BOX)
    atlas.save(dest / 'fx-preview.png')
    digest = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(dest.iterdir())}
    (dest / 'index.json').write_text(json.dumps(digest, indent=2))
    print('fx atlas', digest['fx.rgba'])


if __name__ == '__main__':
    pack(*map(Path, sys.argv[1:3]))
