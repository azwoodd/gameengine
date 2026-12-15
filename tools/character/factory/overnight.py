"""Two stages for the guarded Free World wardrobe launcher. All lengths in millimetres."""
from pathlib import Path
import hashlib
import json
import os
import struct
import sys

import numpy as np
from finish_people import read, unit

home = Path("D:/WorldForge")
drafts = home / "Factory/Patterns-1900"
pack = home / "assets/wardrobe-v1"
source = home / "assets/people-materials-v1"
book = pack / "collection.json"
sexes = ("male", "female")
families = ("day", "formal", "double")
names = (
    (("Mill hand","Quarryman","Wheelwright","Farmhand"),
     ("Stationmaster","Clerk","Surveyor","Sunday suit"),
     ("Harbour master","Merchant","Conductor","Winter town")),
    (("Market day","Dairy maid","Field skirt","Garden blouse"),
     ("Telegraphist","Schoolmistress","Travel suit","Bookkeeper"),
     ("Promenade","Visiting coat","Autumn walk","Town morning")))
# Additional half-width at chest, waist, sleeve, knee, cuff, skirt flare,
# followed by vertical shift of the hem. These are grading points, not scales.
grades = (
    (7, 5, 5, 6, 4, 18, -8),
    (12, 10, 9, 11, 8, 48, 4),
    (3, -3, 3, 2, -3, -34, 18),
    (9, -1, 6, 7, 11, 65, 10))
# coat, lower, cloth and hat indices, matching Wardrobe.hpp
palettes = (
    ((0,5,1,0),(4,6,0,1),(5,7,3,0)),
    ((6,6,2,1),(7,5,2,0),(3,6,0,1)),
    ((5,5,2,1),(0,6,2,0),(6,7,0,1)))
colour_names = ("Indigo","Madder","Oat","Moss","Cream","Umber","Charcoal","Slate","Plum","Rust")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def put(path, data):
    if path.is_file() and digest(path.read_bytes()) == digest(data):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".partial")
    temp.write_bytes(data)
    os.replace(temp, path)
    return True


def encode(data):
    return (json.dumps(data, sort_keys=True, indent=2)+"\n").encode()


def ids(limit):
    # Interleave sexes and styles. Published slot numbers are append-only.
    for i in range(min(limit,12)):
        for sex in sexes:
            yield sex, i%3, i//3


def base(sex, family):
    return source / ("cut_" + sex[0] + family + ".skm")


def panels(sex, suit, grade):
    chest, waist, arm, knee, cuff, flare, hem = grades[grade]
    # Horizontal stations (distance below shoulder or waistband, half-width).
    # Both pattern edges are drafted in 2D. Stage two transfers the seam
    # differences onto the already sewn, weighted template at each station.
    female = sex=="female"
    bust = 224 if female else 245
    middle = 165 if female else 209
    front = [[0,137,0],[70,211,chest*.6],[194,bust,chest],[352,middle,waist],[546,212,waist*.65]]
    sleeve = [[0,95,0],[95,125,arm],[203,120,arm],[330,105,arm*.6],[500,78,arm*.25],[566,69,0]]
    panels = {"bodice":front, "sleeve":sleeve}
    if female and suit!=1:
        panels["skirt"] = [[0,174,0],[112,228,flare*.11],[430,302,flare*.49],[804,407,flare]]
    else:
        panels["trousers"] = [[0,141,0],[183,157,knee*.45],[451,120,knee],[765,106,cuff],[847,103,cuff]]
    return panels, hem


def design(sex, suit, grade):
    pattern, hem = panels(sex,suit,grade)
    return {"version":1,"body":sex,"suit":suit,"grade":grade,"units":"mm",
            "name":names[sexes.index(sex)][suit][grade],
            "panels":pattern,"hem_raise_mm":hem,
            "columns":["drop","template_half_width","seam_change"]}


def diagram(recipe):
    out=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2100 1200">',
         '<rect width="2100" height="1200" fill="#faf5e8"/>',
         f'<text x="60" y="70" font-size="37">{recipe["name"]} / {recipe["body"]} / game pattern in mm</text>']
    for (label,rows),x in zip(recipe["panels"].items(),(360,909,1580)):
        out.append(f'<text x="{x}" y="138" text-anchor="middle" font-size="28">{label}</text>')
        for k,colour in ((0,"#ae9779"),(1,"#12424a")):
            points=[]
            for sign in (-1,1):
                for drop,half,shift in rows[::(-sign)]:
                    dy=recipe["hem_raise_mm"] if label in ("skirt","trousers") and drop==rows[-1][0] else 0
                    points.append(f"{x+sign*(half+k*shift)},{190+drop-dy*k}")
            out.append(f'<polygon points="{" ".join(points)}" fill="none" stroke="{colour}" stroke-width="3"/>')
    out.append('<text x="60" y="1150" font-size="26">Template in tan / graded edge in blue. Game fitting guide only.</text></svg>')
    return "".join(out).encode()


def key(sex,suit,grade):
    return drafts / f"{sex}-{suit}-{grade}.json"


def draft(limit):
    count=0
    for sex,suit,grade in ids(limit):
        recipe=design(sex,suit,grade)
        dest=key(sex,suit,grade)
        count+=put(dest,encode(recipe))
        put(dest.with_suffix(".svg"),diagram(recipe))
    print(f"{count} new or changed patterns. Drafts ready in {drafts}",flush=True)


def remap(p,recipe,skirt=False):
    x,y,z=p.T
    side=np.sign(x)
    ax=np.abs(x)
    def ease(t):
        t=np.clip(t,0.,1.)
        return t*t*(3-2*t)
    def seam(name,drop):
        points=np.array(recipe["panels"][name],dtype=float)
        return np.interp(drop*1000,points[:,0],points[:,2])*.001
    hem=recipe["hem_raise_mm"]*.001
    if skirt:
        distance=1.07-y
        width=seam("skirt",distance)
        angle=np.arctan2(x,z+.044)
        folds=.008*ease(distance/.45)*np.cos((12+recipe["grade"]*2)*angle+distance)
        change=width+folds
        return p+np.stack([change*np.sin(angle),hem*ease(distance/.84)*2.7,
                           change*.78*np.cos(angle)],axis=1)
    sleeve=ease((ax-.15)/.05)*ease((y-.9)/.08)
    arm=seam("sleeve",1.53-y)*sleeve
    top=seam("bodice",1.57-y)*ease((y-.94)/.16)*(1-sleeve)
    dx=top*np.clip(ax/.15,0,1)+arm*np.clip((ax-.213)/.065,-1,1)
    dz=top*np.clip(z/.12,-1,1)*.66+arm*np.clip(z/.062,-1,1)
    dy=np.zeros_like(y)
    if "trousers" in recipe["panels"]:
        lower=seam("trousers",.93-y)*ease((.86-y)/.18)
        dx+=lower*np.clip((ax-.10)/.058,-1,1)
        dz+=lower*np.clip(z/.055,-1,1)
        dy=hem*ease((.27-y)/.19)
    return p+np.stack([side*dx,dy,dz],axis=1)


def build_piece(path, recipe, skirt=False):
    header,pts,tris=read(path)
    v=pts["v"]
    p=v[:,:3].astype(float)
    def position(q):
        return remap(q,recipe,skirt)
    eps=.00005
    jac=np.stack([(position(p+e)-position(p-e))/(2*eps) for e in np.eye(3)*eps],axis=2)
    v[:,:3]=position(p)
    if not (np.linalg.det(jac)>.18).all():
        raise ValueError(f"Folded panel in {path}")
    v[:,3:6]=unit(np.einsum("nji,nj->ni",np.linalg.inv(jac),v[:,3:6]))
    v[:,6:9]=unit(np.einsum("nij,nj->ni",jac,v[:,6:9]))
    if not np.isfinite(v).all() or np.linalg.norm(v[:,:3]-p,axis=1).max()>.11:
        raise ValueError(f"Unsafe fit in {path}")
    if pts["j"].max()>16 or not np.allclose(pts["w"].sum(axis=1),1,atol=.001) or tris.max()>=len(v):
        raise ValueError(f"Invalid game rig in {path}")
    a,b,c=tris.T
    # Reject flipped surface patches of meaningful area.
    def normals(q):
        return np.cross(q[b]-q[a],q[c]-q[a])
    if np.any((normals(p)*normals(v[:,:3])).sum(axis=1)<-1e-10):
        raise ValueError(f"Inverted triangles in {path}")
    result=header+pts.tobytes()+tris.tobytes()
    name=digest(result)
    put(pack/(name+".skm"),result)
    return name


def make(limit):
    original=json.loads(book.read_bytes()) if book.exists() else {"version":1,"male":[],"female":[]}
    if original.get("version")!=1:
        raise ValueError("Unknown collection, leaving it untouched")
    total=0
    for sex,suit,grade in ids(limit):
        path=key(sex,suit,grade)
        if not path.exists():
            raise ValueError("Run the pattern stage first")
        recipe=json.loads(path.read_bytes())
        if (recipe["body"],recipe["suit"],recipe["grade"])!=(sex,suit,grade):
            raise ValueError(f"Pattern identity changed in {path}")
        sources=[base(sex,families[suit])]
        if sex=="female" and suit!=1:
            sources.append(base(sex,"skirt"))
        sig=digest(encode(recipe)+Path(__file__).read_bytes()+b"".join(p.read_bytes() for p in sources))
        start=(3*grade+suit)*3
        rows=original[sex]
        prior=rows[start:start+3]
        if len(prior)==3 and all(row["recipe"]==sig for row in prior):
            hashes={row[k] for row in prior for k in ("upper","skirt") if row[k]}
            if all(len(h)==64 and all(c in "0123456789abcdef" for c in h) and
                   (pack/(h+".skm")).is_file() and digest((pack/(h+".skm")).read_bytes())==h for h in hashes):
                continue
        upper=build_piece(sources[0],recipe)
        skirt=build_piece(sources[1],recipe,True) if len(sources)>1 else ""
        if start>len(rows):
            raise ValueError("Incomplete collection, cannot reassign outfit IDs")
        batch=[]
        for i,(coat,lower,weave,hat) in enumerate(palettes[suit]):
            if sex=="female" and suit==0 and i==2:
                coat,lower,weave=1,6,4
            name=recipe["name"]+" / "+colour_names[coat]
            batch.append(dict(slot=3+start+i,name=name,suit=suit,upper=upper,skirt=skirt,
                              coat=coat,lower=lower,weave=weave,hat=hat,recipe=sig))
        rows[start:start+3]=batch
        combos={(r["upper"],r["skirt"],r["coat"],r["lower"],r["weave"],r["hat"]) for r in rows}
        if len(combos)!=len(rows):
            raise ValueError("Duplicate look")
        # Only publish after every component in this family is present.
        put(book,encode(original))
        total+=3
        print(f'{recipe["name"]} ready, {len(rows)} {sex} looks',flush=True)
    print(f"{total} updated. {sum(len(original[s]) for s in sexes)} outfits installed.",flush=True)


def run(mode="both", limit=12):
    if mode in ("both","draft"):
        draft(limit)
    if mode in ("both","make"):
        make(limit)


if __name__=="__main__":
    run(sys.argv[1] if len(sys.argv)>1 else "both")

