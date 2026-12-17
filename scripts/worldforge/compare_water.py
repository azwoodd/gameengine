"""Matched frames and frame timings for guarded lighting routes."""
import csv, json, sys
from pathlib import Path
from PIL import Image
import numpy as np
out=Path(sys.argv[1])
out.mkdir()
candidate=sys.argv[2]
stats={}
for label in ("sun","away","dusk","river","surf"):
    sheet=Image.new("RGB",(1200,450))
    for i,tag in enumerate(("364" if label in ("river","surf") else "363",candidate)):
        folder,=out.parent.glob("script-check_beach_water-film-*"+tag)
        with (folder/(label+".csv")).open() as f:
            samples=[r for r in csv.DictReader(f) if float(r["t"])>=9]
        values={}
        for key in ("cpu_ms","gpu_ms","working_set","vram_local"):
            xs=[float(r[key]) for r in samples]
            values[key]=np.round(np.percentile(xs,[50,95,99,100]),2).tolist()
        print(label,tag,len(samples),values)
        stats[label+tag]=values
        with Image.open(folder/(label+".jpg")) as frames:
            for col,j in enumerate([0,4,8]):
                x,y=(j%3)*400,(j//3)*225
                sheet.paste(frames.crop((x,y,x+400,y+225)),(col*400,i*225))
    sheet.save(out/(label+".jpg"),quality=96)
(out/"stats.json").write_text(json.dumps(stats,indent=2))
