"""Resolve authoring and context windows without importing a GIS runtime."""
import argparse
import json
from pathlib import Path

def bounds(world, east, north):
    width = world["chunk_m"]
    cell = world["cell_m"]
    numbers = [width,cell,world["buffer_m"],world["origin_e"],world["origin_n"]]
    if world["h0"] is not None:
        numbers.append(world["h0"])
    if not (all(type(n) in (int,float) for n in numbers) and type(east) is int and type(north) is int and
            all(-2**31 <= i < 2**31 for i in (east,north)) and
            1 <= cell <= 10000 and cell <= width <= 100000 and width % cell == 0 and
            0 <= world["buffer_m"] <= width and all(-2e9 <= world[k] <= 2e9 for k in ("origin_e","origin_n"))
            and (world["h0"] is None or -2e9 <= world["h0"] <= 2e9)):
        raise ValueError("unsupported world grid or tile index")
    if any(abs(edge) > 2e9 for index in (east,north) for edge in
           (index*width-world["buffer_m"], (index+1)*width+world["buffer_m"])):
        raise ValueError("buffered tile outside project extent")
    x = world["origin_e"] + east * width
    y = world["origin_n"] + north * width
    margin = world["buffer_m"]
    return {"crs":world["crs"],"tile":[east,north],"bounds":[x,y,x+width,y+width],
            "context":[x-margin,y-margin,x+width+margin,y+width+margin],
            "h0":world["h0"], "ownership":"half-open"}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("east", type=int)
    p.add_argument("north", type=int)
    args = p.parse_args()
    world = Path(__file__).resolve().parents[1]/"sample_worlds/castlefield.world.json"
    print(json.dumps(bounds(json.loads(world.read_text(encoding="utf-8")),args.east,args.north)))
