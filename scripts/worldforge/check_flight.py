"""Guarded disposable flight close-up. Supply an existing same-pin render log and fresh output."""
import math
import sys
from pathlib import Path
import re
import film_alpha

log=Path(sys.argv[3])
m=re.search(r'flight centre ([-.\d]+) ([-.\d]+) ([-.\d]+) radius ([.\d]+) speed ([.\d]+) phase ([.\d]+)',log.read_text(errors='replace'))
if not m: raise ValueError("Render a Holme Wood test with flight-v1 first")
x,y,z,r,v,phase=map(float,m.groups())
# Track the bird from its side and above, allowing for initial streaming time.
cams=[]
for i in range(31):
    t=i/10
    a=phase+(t+3.6)*v/r
    xx=x+r*math.cos(a)
    zz=z+r*math.sin(a)
    yy=y+1.65*math.sin(3*a)
    cams.append((t,xx+6*math.cos(a),yy+2,zz+6*math.sin(a),90-math.degrees(a),-18))
sys.argv.append('flight')
film_alpha.shoot('flight',12,4,3,cams=cams,fov=36)
