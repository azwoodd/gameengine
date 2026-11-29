"""Resolve authoring and context windows without importing a GIS runtime."""
import argparse
import json
from pathlib import Path

def bounds(world, east, north):
    width = world["chunk_m"]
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
    print(json.dumps(bounds(json.loads(world.read_text()),args.east,args.north)))
