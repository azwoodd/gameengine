"""Cut 30 fps RGBA rushes and the expedition's 24 kHz sound. Run under guard."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import sys,subprocess

root,output=map(Path,sys.argv[1:3])
output.mkdir()
ff=next((root/'lib/imageio_ffmpeg/binaries').glob('ffmpeg*.exe'))
R=24000
cuts=[
('orbit',0,138),('dawn',75,60),('herd',0,69),('race',6,51),('cross',10,64),
('strike',4,28),('fell',53,48),('fell',104,61),('build',82,45),('build',149,36),('build',204,40),
('return',9,104),('twilight',0,145)]
def source(name):
    return next(p.parent for p in root.glob('*/'+name+'/frames.rgba') if p.parent.parent.name!='scout')
def audio(name):
    if name=='orbit': return audio('dawn')
    path=source(name)
    n=(path/'frames.rgba').stat().st_size//(1920*1080*4)
    return np.fromfile(path/'sound.f32','<f4')[-n*800:].astype(float)
N=sum(n for _,_,n in cuts)
mix=np.zeros((N*800,2))
def add(start,x,gain,fade=.02,pan=0):
    i=round(start*R)
    x=x.copy()[:len(mix)-i]
    k=min(len(x)//2,round(fade*R))
    x[:k]*=np.linspace(0,1,k)
    x[-k:]*=np.linspace(1,0,k)
    mix[i:i+len(x)]+=x[:,None]*np.array([1-pan,1+pan])*gain
t=0
markers={}
for name,a,n in cuts:
    markers.setdefault(name,t/30)
    x=audio(name)[800*a:800*(a+n)]
    assert len(x)==n*800 and np.std(x)>1e-6
    add(t/30,x,min(10,.053/(np.std(x)+1e-7)),.06)
    t+=n
# Let the recorded wind ring at a low fifth. The only excitation is the game's wind.
def ring(x,hz,decay):
    y=np.zeros(len(x))
    period=round(R/hz)
    for i in range(0,len(x),period):
        part=x[i:i+period]
        y[i:i+period]=part if not i else part+decay*y[i-period:i-period+len(part)]
    return y
wind=np.resize(audio('dawn'),len(mix))
for hz,pan in [(73.42,-.45),(110,.45),(146.83,.15),(220,-.25)]:
    y=ring(wind,hz,.994)
    y=np.convolve(y,np.ones(38)/38,'same')
    add(0,y,.024/np.std(y),1.7,pan)
# Build the rhythm from the actual loudest timber impact and its echoes.
wood=audio('fell')
p=max(0,np.argmax(abs(wood))-400)
hit=wood[p:p+8000]
hit/=max(abs(hit))
def boom(t,speed,gain):
    x=np.interp(np.arange(0,len(hit),speed),np.arange(len(hit)),hit)
    x=np.convolve(x,np.ones(25)/25,'same')
    x*=np.exp(-np.arange(len(x))/(R*.30))
    for delay,g,pan in [(0,1,0),(.17,.25,-.5),(.34,.16,.5),(.51,.1,0)]:
        add(t+delay,x,g*gain/max(abs(x)),.004,pan)
for name,t in markers.items():
    print(name,t)
    boom(t+.03,.17,.36 if name!='twilight' else .68)
    if name in ('race','cross','build'):
        for j in range(1,4): boom(t+j*.5,.29,.23)
mix[-R:]*=np.linspace(1,0,R)[:,None]
mix=np.tanh(mix*1.38)*.93
mix.astype('<f4').tofile(output/'mix.f32')

# Title typography stays inside the projection area.
title=Image.new('RGBA',(1920,1080))
draw=ImageDraw.Draw(title)
def line(text,y,size,spacing,colour):
    font=ImageFont.truetype('C:/Windows/Fonts/seguisb.ttf',size)
    width=sum(font.getlength(c) for c in text)+spacing*(len(text)-1)
    x=960-width/2
    for c in text:
        draw.text((round(x),y),c,font=font,anchor='lm',fill=colour,stroke_width=1,stroke_fill='#00000077')
        x+=font.getlength(c)+spacing
line('TEST THE ALPHA',777,47,10,'#fff4db')
line('FREE TO PLAY. ALWAYS.',858,29,7,'#efc17c')
title.save(output/'title.png')
title=Image.new('RGBA',(1920,1080))
draw=ImageDraw.Draw(title)
line('REAL-WORLD TERRAIN',774,53,13,'#fff4db')
title.save(output/'land.png')
end=markers['twilight']
duration=N/30
def overlay(index,width,x,y,begin,finish,under,over):
    return (f'[{index}:v]scale={width}:-1:flags=lanczos,format=rgba,loop=loop=-1:size=1:start=0,setpts=N/(30*TB),fade=t=in:st={begin}:d=0.52:alpha=1,'
            f'fade=t=out:st={finish}:d=0.42:alpha=1[logo{index}];'
            f'[{under}][logo{index}]overlay={x}:{y}:format=auto:enable=between(t\\,{begin}\\,{finish+.44})[{over}];')
vf=(" [0:v]format=yuv444p,eq=contrast=1.10:brightness=0.023:saturation=1.13,"
    "colorbalance=rs=-0.026:bs=0.035:rh=0.039:bh=-0.04,"
    "vignette=PI/5.7,drawbox=x=0:y=0:w=iw:h=ih:color=black@0.27:t=fill:enable='between(t,4.6,6.59)',"
    f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.43:t=fill:enable='gte(t,{end})',"
    "crop=1920:900:0:90,pad=1920:1080:0:90:black,fade=t=in:d=0.6[scene];"
    +overlay(5,1920,0,0,4.6,6.19,'scene','land')
    +overlay(2,180,1640,755,end+.64,duration-.52,'land','intro')
    +overlay(3,1010,'(W-w)/2',175,end+.04,duration-.52,'intro','game')
    +overlay(4,1920,0,0,end+.64,duration-.52,'game','titles')
    +f'[titles]fade=t=out:st={duration-.59}:d=0.55,scale=out_color_matrix=bt709,format=yuv420p[master]')
dest=output/'Free World - Alpha Teaser.mp4'
cmd=[ff,'-loglevel','error','-filter_complex_threads','2','-f','rawvideo','-pix_fmt','rgba','-video_size','1920x1080','-framerate','30','-i','pipe:0',
     '-f','f32le','-ar','24000','-ac','2','-i',output/'mix.f32']
for path in [next(root.glob('*50423*.png')),next(root.glob('*0989*.png')),output/'title.png',output/'land.png']:
    cmd+=['-framerate','30','-i',path]
cmd+=['-filter_complex',vf,'-map','[master]','-map','1:a','-t',str(duration),'-c:v','libx264','-threads','3','-preset','fast','-crf','16',
      '-color_primaries','bt709','-colorspace','bt709','-color_trc','bt709','-c:a','aac','-b:a','192k','-ar','48000','-movflags','+faststart',dest]
with subprocess.Popen(list(map(str,cmd)),stdin=subprocess.PIPE) as enc:
    for name,a,n in cuts:
        with (source(name)/'frames.rgba').open('rb') as f:
            size=1920*1080*4
            f.seek(a*size)
            for _ in range(n):
                frame=f.read(size)
                assert len(frame)==size
                enc.stdin.write(frame)
        print('cut',name,flush=True)
    enc.stdin.close()
    assert enc.wait()==0
subprocess.run([ff,'-v','error','-xerror','-threads','2','-i',dest,'-filter_threads','1','-vf','fps=1,scale=320:180,tile=4x8','-frames:v','1','-q:v','2',output/'review.jpg','-map','0:a','-f','null','-'],check=True)
