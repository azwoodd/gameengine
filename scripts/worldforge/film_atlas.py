"""Title sequence only. Pan into the illustrated Earth plate, then cut to engine footage."""
import subprocess,sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

root=Path(sys.argv[1])
out=root/'opening'/'orbit'
out.mkdir(parents=True)
ff=next((root/'lib/imageio_ffmpeg/binaries').glob('ffmpeg*.exe'))
title=Image.new('RGBA',(1920,1080))
d=ImageDraw.Draw(title)
def line(text,y,font,size,gap,color):
    f=ImageFont.truetype('C:/Windows/Fonts/'+font+'.ttf',size)
    w=sum(f.getlength(c) for c in text)+gap*(len(text)-1)
    x=(1920-w)/2
    for c in text:
        d.text((round(x),y),c,anchor='lm',font=f,fill=color,stroke_width=1,stroke_fill='#0b101689')
        x+=gap+f.getlength(c)
line('START ANYWHERE',694,'seguisb',40,15,'#ffdfa3')
line('ON EARTH',814,'times',119,21,'#fff6e8')
title.save(out/'earth.png')
# Oversample the camera move to suppress rounding jitter. The sun stays above the UK.
graph=("[0:v]scale=5760:3240:flags=bicubic,format=yuv444p,"
       "zoompan=z='1.01+0.0016*on+0.00000000016*on*on*on*on':"
       "x='(iw-iw/zoom)*0.65':y='(ih-ih/zoom)*0.26':d=138:fps=30:s=1920x1080[earth];"
       "[1:v]format=rgba,fade=t=in:st=0.43:d=0.65:alpha=1,fade=t=out:st=3.65:d=0.57:alpha=1[t];"
       "[earth][t]overlay=0:0:format=auto:shortest=1,format=rgba[film]")
subprocess.run([ff,'-v','error','-filter_complex_threads','2','-i',root/'orbit.png','-loop','1','-framerate','30','-i',out/'earth.png',
                '-filter_complex',graph,'-map','[film]','-frames:v','138','-threads','1','-f','rawvideo',out/'frames.rgba'],check=True)
assert (out/'frames.rgba').stat().st_size==138*1920*1080*4
