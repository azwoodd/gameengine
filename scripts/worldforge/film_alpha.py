"""Capture Free World on disposable test terrain. Run under guard with a fresh output."""
import json, sys, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw
import check_survival as trial
import check_homestead as home

out=Path(sys.argv[1])
out.mkdir()
preview=sys.argv[2]=='scout'
fps=15 if preview else 30
w,h=(960,540) if preview else (1920,1080)

def shoot(name,hour,start,length,keys=(),cams=None,fov=48,run=None,pin='holme',house=False):
    if name not in sys.argv[3:]: return
    with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix='film-') as d:
        world=Path(d)
        trial.inputs(pin,world)
        if house:
            home.visit(world,out,'timber',home.prep)
            home.visit(world,out,'stakes',["ready","slot 0",("seek 101",1.25),("key e",3.1)])
            if name!='build': home.visit(world,out,'cabin',["ready","slot 3",("ground -14 9",1.2)]+home.site(2)+[("key f",1.5)]+[("key f",2.)]*3+["ready"])
        steps=[dict(t0=t,t1=t+.08,action='camp '+op) for t,op in [(1.8,'ready'),*keys]]
        if run: steps.append(dict(t0=run[0],t1=run[1],move_y=1,sprint=True))
        script=out/(name+'.steps')
        script.write_text(json.dumps(dict(steps=steps)))
        base=out/name
        cmd=[trial.GAME,'--worldforge',world,'--settings',out/'settings.json','--virtual-fps',fps,
             '--duration',start+length-.01,'--time',hour,'--script',script,'--report',base,
             '--backend','d3d11','--width',w,'--height',h,'--film',base,'--film-fov',fov,
             '--screenshot-at',start,'--camera-trace',out/(name+'.trace'),'--log',out/(name+'.log'),'--no-vsync']
        if cams:
            points=[dict(t=start+t,pos=p[:3],yaw=p[3],pitch=p[4]) for t,*p in cams]
            if start: points.insert(0,dict(points[0],t=0))
            path=out/(name+'.cam')
            path.write_text(json.dumps(dict(loop=False,points=points)))
            cmd+=['--camera-route',path]
        proc=subprocess.run(list(map(str,cmd)),stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if proc.returncode: raise RuntimeError((name,proc.returncode,proc.stdout[-800:]))
        report=json.loads(base.with_suffix('.json').read_bytes())
        state=report['worldforge']['expedition']
        path=base/'frames.rgba'
        n=path.stat().st_size//(w*h*4)
        print(name,n,'audio', (base/'sound.f32').stat().st_size,'script failure',report['script_failed'],'restored',state['restored'],flush=True)
        assert n>=round(fps*length) and not state['save_failed']
        sheet=Image.new('RGB',(960,540))
        with path.open('rb') as f:
            for i in range(9):
                k=int((n-1)*i/8)
                f.seek(k*w*h*4)
                tile=Image.frombytes('RGBA',(w,h),f.read(w*h*4)).convert('RGB').resize((320,180))
                sheet.paste(tile,(i%3*320,i//3*180))
        sheet.save(out/(name+'.jpg'),quality=93)

def angles(x,y,z):
    return [(i*.5,x,y,z,i*45,-10) for i in range(9)]

shoot('lake',6.4,4,4,cams=angles(-100,186,-118))
shoot('peak',18,4,4,pin='alps')
shoot('run',9,3,4,run=(2.8,7.1))
axe=[(2,'key f'),(2.4,'slot 1'),(3,'approach')]
shoot('axe',15,4,6,axe+[(4,'hold'),(7.8,'release')])
shoot('deer',8,3,4,[(3,'seek 4')])
shoot('swim',17,4,5,[(2.4,'ground -100 -103')],[(0,-95,175.4,-108,84,-9),(5,-96,174.7,-120,77,-4)],36,(3,10))
shoot('home',18.8,4,4,[(2.5,'ground -14 9')],house=True)

shoot('dawn',6.3,3,5,cams=[(0,-111,174.9,-127,279,-2),(5,-97,176.7,-124,272,-3)],fov=32)
shoot('sprint',9,3.5,2.6,run=(2.8,7),cams=[(0,1.65,179.4,-5.45,57,-2),(2.6,-6.55,178.65,-16.5,47,2)],fov=35)
shoot('herd',8,3,5,[(5.4,'seek 4')],[(0,17,181,38,-148,-6),(2.4,20,180.55,37.8,-165,-2),(5,23,180.8,36,-177,-4)],28)
shoot('fell',13,4,6,axe+[(4,'hold'),(7.8,'release')],[(0,-13.7,179.45,7,-136,-4),(3.4,-13.2,179.2,7.4,-139,0),(3.41,-16.9,179.2,6.4,-119,12),(6,-17.8,179.5,7,-111,15)],40)
shoot('cross',17,4.8,3.4,[(2.4,'ground -100 -103')],[(0,-94,175.25,-109,104,-7),(3.4,-95,174.9,-116,96,-5)],29,(3,9))
shoot('shelter',17.5,3.4,5,[(2,'ground -14 9'),(4,'key f')],[(0,-19,179.55,13.7,-39,-3),(5,-15.5,180.6,14,-14,-9)],36,(5.2,6.1),house=True)

shoot('build',16,5.9,8.2,[(2,'slot 3'),(2.5,'ground -14 9'),(3.7,'key k'),(4.05,'key r'),
    (4.4,'hold'),(4.7,'release'),(6.1,'key f'),(7.6,'key f'),(9.6,'key f'),(11.6,'key f')],
    [(0,-10.3,179.7,13.4,33,-4),(8.2,-13,179.4,14,9,0)],36,house=True)
shoot('strike',11,4,3,axe+[(3.45,'view'),(3.7,'strike view'),(4,'hold'),(7.36,'release')],fov=56)
shoot('twilight',20.75,3,5,cams=[(0,-87,178,-121,252,-8),(5,-104,184,-121,267,-5)],fov=35)
shoot('race',9,3.4,2.8,run=(2.8,7),cams=[(0,2.55,179.65,-5.35,117,-4),(2.8,-5.8,178.9,-17,111,0)],fov=34)
shoot('return',18.3,3,4.2,[(2,'ground -14 9'),(4.1,'key f')],[(0,-10.3,179.55,13.0,37,-3),(4.2,-12.7,179.65,12.9,14,-3)],40,(5.1,6),house=True)
