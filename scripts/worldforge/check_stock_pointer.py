"""The pack and the chest by mouse: clicks, drags, halves, the quick bar, dropping, and places kept. Disposable game."""
import json
from pathlib import Path
import sys
import tempfile

import check_survival as trial

NAIL=136
out = Path(sys.argv[1])
out.mkdir()


def cell(i, side=0, chest=False):
    """The middle of a cell. Pointer places are measured from the middle of the screen."""
    left=(10 if side else -530) if chest else -260
    return f"{left+22+80*(i%6)+38} {145+84+80*(i//6)+38}"


def belt(i):
    return f"{(i-4.5)*83:.1f} 995"


with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="stock-pointer-") as tmp:
    world = Path(tmp)
    trial.inputs("holme", world)

    def visit(name, inputs, end, render=False):
        delay = 0 if render else 360
        actions = [dict(t0=t+delay, t1=t+delay+.1, action="camp "+op) for t, op in inputs]
        return trial.play(world, out, name, actions, end+delay, render, 12)

    def nails(state): return dict(next(c for c in state["camps"] if c[0]==box[0])[9]).get(NAIL,0)

    start = visit("find", [(3,"ready"),(4,"seek 104"),(5.2,"key e"),(13,"ready")], 14)
    box = next(c for c in start["camps"] if c[1]==3)
    total=dict(box[9])[NAIL]
    approach = f"ground {box[2]/1000} {box[4]/1000}"
    open_box = [(3,"ready"),(4,approach),(5.5,"key f"),(5.8,"ready")]
    looked = visit("look", open_box, 6.5)
    chest=[c for c in looked["places"]["chest"]]
    at=next(i for i,c in enumerate(chest) if c[0]==NAIL)
    print("CHEST",chest[:6],"nails in cell",at,flush=True)
    # Half the nails by right drag into pack cell 14, then one more with the wheel onto the same cell.
    take = visit("transfer", open_box+[
        (6,f"pointer {cell(at,1,True)} 3 {cell(14,0,True)}"),(6.8,f"pointer {cell(at,1,True)} 1 {cell(14,0,True)} -40"),
        (7.6,f"pointer {cell(14,0,True)} 1 {cell(27,0,True)}"),(8.4,"ready")], 9, True)
    want=(total+1)//2+1
    print("TOOK",take["pack"].get("Iron nail"),"of",total,take["places"]["pack"][14],take["places"]["pack"][27],flush=True)
    assert take["chest_id"]==box[0] and take["pack"]["Iron nail"]==want and nails(take)==total-want
    assert take["places"]["pack"][27]==[NAIL,want] and not take["places"]["pack"][14][1]
    # Split in the pack, put one part on quick slot 5, and leave the places to be found again.
    split = visit("split", [(3,"ready"),(4,"key i"),(4.6,f"pointer {cell(27)} 3 {cell(8)}"),(5.2,f"pointer {cell(8)} 1 {belt(4)}"),
                            (5.8,"ready"),(6,"key i"),(6.6,"ready")], 7.4)
    assert split["places"]["pack"][8]==[NAIL,(want+1)//2] and split["places"]["pack"][27]==[NAIL,want//2]
    assert split["places"]["belt"][4]==NAIL and split["pack"]==take["pack"] and not split["book_open"]
    again = visit("again", [(3,"ready"),(4,"key i"),(4.6,f"pointer {cell(8)} 1"),(5.2,"ready")], 6, True)
    assert again["restored"] and again["places"]==split["places"] and again["stock_row"]==8 and again["book_open"]
    # Off the pack and onto the ground, then the rest back into the chest by double click.
    drop = visit("drop", [(3,"ready"),(4,"key i"),(4.6,f"pointer {cell(8)} 1 420 400"),(6,"ready")], 7)
    left=want//2
    print("DROPPED",drop["pack"].get("Iron nail"),"left",flush=True)
    assert drop["pack"]["Iron nail"]==left and drop["places"]["pack"][27]==[NAIL,left]
    back = visit("return", open_box+[(6,f"pointer {cell(27,0,True)} 1"),(6.2,f"pointer {cell(27,0,True)} 1"),(7.2,"pointer 505 165 1"),(8,"ready")], 9)
    assert not back["book_open"] and not back["pack"].get("Iron nail") and nails(back)==total-want+left
    print("PASS mouse: drag, half, wheel, split, quick bar, drop, double click, close, and places kept over a reload")
