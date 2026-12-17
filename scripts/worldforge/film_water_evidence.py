"""Guarded fixed-camera gameplay evidence. No simulated frames or model overlays."""
from pathlib import Path
import json
import math
import subprocess
import statistics
import sys
import tempfile
from PIL import Image


def capture(trial,world,out,x,y,z,label):
    ff=next(Path("D:/WorldForge/logs/teaser-20261214/lib/imageio_ffmpeg/binaries").glob("ffmpeg*.exe"))
    fps,w,h=24,1152,648
    start=9.
    swimmer=label=="swimmer"
    lapse=label=="tide"
    duration=13 if lapse else 10
    # The actor has no input after placement. A stationary camera makes any
    # change in feet height or displacement independently visible.
    lighting=label in ("sun","away","dusk","river","clear","shallows","bed","eyes","wade","swell","bank","offshore","coastline")
    if lighting:
        duration=4
        px,pz=x-108,z
        eye=(px,y+.39,z+3, -87 if label=="away" else 93,-4)
        fov=64
        if label=="offshore":
            duration=12
            eye=(px,y+10,z,116,-25)
        elif label=="coastline":
            duration=12
            eye=(x-36,y+20,z+7,-33,-32)
        elif label=="wade":
            eye=(x-19,y+1.16,z+3,31,-12)
        elif label=="swell":
            eye=(px+6,y+2.85,z+2,110,-16)
        elif label=="bank":
            eye=(x-33,y+4,z,-43,-22)
        elif label=="shallows":
            eye=(x-18,y+6,z,75,-43)
        elif label=="bed":
            eye=(px,y-4.1,z,80,-32)
        elif label=="river":
            px,pz=-249,24
            eye=(-246,143.3,26,65,-19)
    elif swimmer:
        px,pz=x-48,z
        eye=(px+4.4,y+1.15,pz+2.7,58,-11)
        fov=31
    elif lapse:
        px,pz=x+43,z+30
        eye=(x+45,y+10,z+29,61,-12)
        fov=44
    else:
        px,pz=x+16,z+22
        eye=(x+1,y+2.45,z+5,49,-13)
        fov=48
    steps=[]
    def camp(t,key):
        steps.append(dict(t0=t,t1=t+.06,action="camp "+key))
    camp(2,"ready")
    if label in ("clear","shallows","bed","eyes","wade","swell","bank","offshore","coastline"): camp(2.2,"sunny")
    camp(2.5,f"ground {px} {pz-1.3}")
    if label!="river": camp(7,"coast clock "+str(9*36000-120 if lapse else 0))
    if label=="eyes":
        camp(6,"view")
        camp(7.3,f"sight {px-30} {y-1.8} {pz}")
    if lapse: camp(start,"coast lapse")
    for i in range(duration*5):
        camp(round(start+.1+i*.2,3),"coast profile "+str(x)+" "+str(z) if not swimmer and not lighting else "slot 0")
    script=out/(label+".steps")
    script.write_text(json.dumps(dict(steps=steps)))
    pts=[dict(t=t,pos=eye[:3],yaw=eye[3],pitch=eye[4]) for t in (5,start+duration)]
    pts.insert(0,dict(t=0,pos=[0,70,0],yaw=90,pitch=-10))
    camera=out/(label+".cam")
    camera.write_text(json.dumps(dict(loop=False,points=pts)))
    report=out/label
    with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="rushes-") as tmp:
        raw=Path(tmp)/label
        cmd=[trial.GAME,"--worldforge",world,"--virtual-fps",fps,"--duration",start+duration-.01,
             "--settings",out/"settings.json","--script",script,"--report",report,"--time",21 if label=="dusk" else 17 if lighting else 13,
             "--log",out/(label+".log"),"--camera-route",camera,"--backend","d3d11",
             "--width",w,"--height",h,"--film",raw,"--film-fov",fov,"--screenshot-at",start,"--no-vsync"]
        if label=="eyes":
            i=cmd.index("--camera-route")
            del cmd[i:i+2]
        subprocess.run(list(map(str,cmd)),check=True,stdout=subprocess.DEVNULL)
        r=json.loads(report.with_suffix(".json").read_bytes())
        assert not r["script_failed"] and not r["worldforge"]["expedition"]["save_failed"]
        frames=raw/"frames.rgba"
        count=frames.stat().st_size//(w*h*4)
        assert count>=duration*fps-1
        with frames.open("rb") as f:
            sheet=Image.new("RGB",(1200,675))
            for i in range(9):
                f.seek(round((count-1)*i/8)*w*h*4)
                pic=Image.frombytes("RGBA",(w,h),f.read(w*h*4)).convert("RGB")
                sheet.paste(pic.resize((400,225)),(i%3*400,i//3*225))
                if i in (0,4,8): pic.save(out/f"{label}-{i}.jpg",quality=95)
            sheet.save(out/(label+".jpg"),quality=94)
        subprocess.run(list(map(str,[ff,"-loglevel","error","-threads",1,"-filter_threads",1,
            "-f","rawvideo","-pixel_format","rgba","-video_size",f"{w}x{h}","-framerate",fps,
            "-i",frames,"-an","-c:v","libx264","-threads",1,"-crf",17,"-preset","veryfast","-pix_fmt","yuv420p",
            "-movflags","+faststart",out/(label+".mp4")])),check=True)
    states=[s["detail"] for s in r["script_results"] if s["t"]>=start+.05]
    if lighting: return
    def span(xs): return max(xs)-min(xs)
    if swimmer:
        feet=[q["feet_y"] for q in states]
        sea=[q["water_column"][0] for q in states]
        xs=[q["builder_xz"][0] for q in states]
        corr=statistics.correlation(feet,sea)
        print("SWIM",count,"frames",len(feet),"samples","surface span",span(sea),"feet span",span(feet),
              "horizontal span",span(xs),"correlation",corr,flush=True)
        assert all(q["swimming"] for q in states)
        assert span(feet)>.24 and span(xs)>.12 and corr>.65
    else:
        edges=[max(point[0] for point in q["coast"] if point[2]>.025) for q in states]
        print("EDGE",label,min(edges),max(edges),span(edges),"metres",flush=True)
        assert span(edges)>(10 if lapse else .5)
