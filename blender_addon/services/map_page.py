# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional map page for choosing a geographic project's area (V1.4 brief §9). Pure Python: tests/test_map_page.py.

WorldBuilder writes a self-contained HTML page and opens it in the user's browser only when asked (no cloud
service is required to create a project: coordinates, grid references and the cache work offline). The page
shows OpenStreetMap tiles (© OpenStreetMap contributors, ODbL; tile usage policy: interactive viewing only, no
bulk download), the current area and its chunk grid. Two clicks draw a new rectangle; the page shows its British
National Grid bounds to copy back into Blender (Paste Area). Map tiles are never saved into the project or used as
world data.

Leaflet 1.9.4 (BSD-2-Clause) is loaded from unpkg with a pinned version and Subresource Integrity hash.
"""
import html
import json

LEAFLET_JS = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
LEAFLET_CSS = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
LEAFLET_JS_SRI = "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="
LEAFLET_CSS_SRI = "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="

# The same OS Helmert + Transverse Mercator as services/geocoords.py, in JavaScript (tests compare both).
CONVERT_JS = r"""
const AIRY=[6377563.396,6356256.909], GRS80=[6378137.0,6356752.3141];
const F0=0.9996012717, LAT0=49*Math.PI/180, LON0=-2*Math.PI/180, E0=400000, N0=-100000;
const HELM=[-446.448,125.157,-542.060,20.4894,-0.1502,-0.2470,-0.8421];
function toCart(lat,lon,ell){const[a,b]=ell;const e2=1-b*b/(a*a);const nu=a/Math.sqrt(1-e2*Math.sin(lat)**2);
  return[nu*Math.cos(lat)*Math.cos(lon),nu*Math.cos(lat)*Math.sin(lon),(1-e2)*nu*Math.sin(lat)];}
function fromCart(x,y,z,ell){const[a,b]=ell;const e2=1-b*b/(a*a);const p=Math.hypot(x,y);let lat=Math.atan2(z,p*(1-e2));
  for(let k=0;k<10;k++){const nu=a/Math.sqrt(1-e2*Math.sin(lat)**2);lat=Math.atan2(z+e2*nu*Math.sin(lat),p);}
  return[lat,Math.atan2(y,x)];}
function helmert(x,y,z,sg){const[tx,ty,tz,s0,rx0,ry0,rz0]=HELM.map(v=>v*sg);const s=s0*1e-6;
  const[rx,ry,rz]=[rx0,ry0,rz0].map(v=>v/3600*Math.PI/180);
  return[tx+(1+s)*x-rz*y+ry*z,ty+rz*x+(1+s)*y-rx*z,tz-ry*x+rx*y+(1+s)*z];}
function merid(lat){const[a,b]=AIRY;const n=(a-b)/(a+b);const d=lat-LAT0,s=lat+LAT0;
  return b*F0*((1+n+5/4*n**2+5/4*n**3)*d-(3*n+3*n**2+21/8*n**3)*Math.sin(d)*Math.cos(s)
   +(15/8*n**2+15/8*n**3)*Math.sin(2*d)*Math.cos(2*s)-35/24*n**3*Math.sin(3*d)*Math.cos(3*s));}
function tmFwd(lat,lon){const[a,b]=AIRY;const e2=1-b*b/(a*a);const sl=Math.sin(lat),cl=Math.cos(lat),tl=Math.tan(lat);
  const nu=a*F0/Math.sqrt(1-e2*sl*sl),rho=a*F0*(1-e2)/Math.pow(1-e2*sl*sl,1.5),eta2=nu/rho-1;
  const I=merid(lat)+N0,II=nu/2*sl*cl,III=nu/24*sl*cl**3*(5-tl**2+9*eta2),IIIA=nu/720*sl*cl**5*(61-58*tl**2+tl**4);
  const IV=nu*cl,V=nu/6*cl**3*(nu/rho-tl**2),VI=nu/120*cl**5*(5-18*tl**2+tl**4+14*eta2-58*tl**2*eta2);
  const dl=lon-LON0;return[E0+IV*dl+V*dl**3+VI*dl**5,I+II*dl**2+III*dl**4+IIIA*dl**6];}
function tmInv(e,n){const[a,b]=AIRY;const e2=1-b*b/(a*a);let lat=LAT0,m=0;
  do{lat=(n-N0-m)/(a*F0)+lat;m=merid(lat);}while(Math.abs(n-N0-m)>=1e-5);
  const sl=Math.sin(lat),cl=Math.cos(lat),tl=Math.tan(lat);
  const nu=a*F0/Math.sqrt(1-e2*sl*sl),rho=a*F0*(1-e2)/Math.pow(1-e2*sl*sl,1.5),eta2=nu/rho-1;
  const VII=tl/(2*rho*nu),VIII=tl/(24*rho*nu**3)*(5+3*tl**2+eta2-9*tl**2*eta2),IX=tl/(720*rho*nu**5)*(61+90*tl**2+45*tl**4);
  const X=1/(cl*nu),XI=1/(cl*6*nu**3)*(nu/rho+2*tl**2),XII=1/(cl*120*nu**5)*(5+28*tl**2+24*tl**4),
   XIIA=1/(cl*5040*nu**7)*(61+662*tl**2+1320*tl**4+720*tl**6);const de=e-E0;
  return[lat-VII*de**2+VIII*de**4-IX*de**6,LON0+X*de-XI*de**3+XII*de**5-XIIA*de**7];}
function latlonToBng(lat,lon){let[x,y,z]=toCart(lat*Math.PI/180,lon*Math.PI/180,GRS80);[x,y,z]=helmert(x,y,z,1);
  const[la,lo]=fromCart(x,y,z,AIRY);return tmFwd(la,lo);}
function bngToLatlon(e,n){const[la,lo]=tmInv(e,n);let[x,y,z]=toCart(la,lo,AIRY);[x,y,z]=helmert(x,y,z,-1);
  const[a,b]=fromCart(x,y,z,GRS80);return[a*180/Math.PI,b*180/Math.PI];}
"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WorldBuilder area picker</title>
<link rel="stylesheet" href="{css}" integrity="{css_sri}" crossorigin="">
<style>
html,body{{margin:0;height:100%;font:14px system-ui,sans-serif;background:#f6f6f4;color:#222}}
#bar{{padding:8px 12px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}}
#map{{position:absolute;top:64px;bottom:0;left:0;right:0}}
code{{background:#fff;padding:2px 6px;border:1px solid #ccc}}
button{{font:inherit;padding:4px 10px}}
</style></head><body>
<div id="bar"><b>{title}</b>
<span>Click two corners to draw the area. Bounds (E N E N): <code id="out">{bounds}</code></span>
<button id="copy">Copy</button><span id="info"></span></div>
<div id="map"></div>
<script src="{js}" integrity="{js_sri}" crossorigin=""></script>
<script>
{convert}
const CHUNK={chunk_m}; const START={start};
const map=L.map('map');
L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',{{maxZoom:19,
  attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}}).addTo(map);
let layers=[];
function ll(e,n){{return bngToLatlon(e,n);}}
function draw(b){{
  layers.forEach(l=>map.removeLayer(l));layers=[];
  const ox=Math.floor(b[0]/CHUNK)*CHUNK, oy=Math.floor(b[1]/CHUNK)*CHUNK;
  const nx=Math.ceil((b[2]-ox)/CHUNK), ny=Math.ceil((b[3]-oy)/CHUNK);
  for(let i=0;i<nx;i++)for(let j=0;j<ny;j++){{
    const e=ox+i*CHUNK,n=oy+j*CHUNK;
    layers.push(L.polygon([ll(e,n),ll(e+CHUNK,n),ll(e+CHUNK,n+CHUNK),ll(e,n+CHUNK)],
      {{color:'#3a6',weight:1,fill:false}}).bindTooltip(i+','+j).addTo(map));}}
  layers.push(L.polygon([ll(b[0],b[1]),ll(b[2],b[1]),ll(b[2],b[3]),ll(b[0],b[3])],{{color:'#d33',weight:2,fillOpacity:0.08}}).addTo(map));
  document.getElementById('out').textContent=b.map(v=>Math.round(v)).join(' ');
  document.getElementById('info').textContent=nx*ny+' chunk(s), '+((b[2]-b[0])*(b[3]-b[1])/1e6).toFixed(2)+' km\\u00b2';
}}
draw(START);
map.fitBounds([ll(START[0],START[1]),ll(START[2],START[3])],{{padding:[40,40]}});
let first=null;
map.on('click',ev=>{{
  const p=latlonToBng(ev.latlng.lat,ev.latlng.lng);
  if(!first){{first=p;document.getElementById('info').textContent='first corner '+p.map(Math.round).join(' ')+': click the opposite corner';return;}}
  const b=[Math.min(first[0],p[0]),Math.min(first[1],p[1]),Math.max(first[0],p[0]),Math.max(first[1],p[1])];first=null;draw(b);
}});
document.getElementById('copy').onclick=()=>navigator.clipboard.writeText(document.getElementById('out').textContent);
</script></body></html>
"""


def page(bounds, chunk_m=250, title="WorldBuilder area picker"):
    """HTML for the area picker, centred on `bounds` (E N E N, metres)."""
    b = [float(v) for v in bounds]
    return PAGE.format(css=LEAFLET_CSS, css_sri=LEAFLET_CSS_SRI, js=LEAFLET_JS, js_sri=LEAFLET_JS_SRI,
                       convert=CONVERT_JS, chunk_m=int(chunk_m), start=json.dumps(b),
                       bounds=" ".join(str(round(v)) for v in b), title=html.escape(title))


def parse_bounds(text):
    """'383000 397500 384500 399000' (any separators) -> (min_e, min_n, max_e, max_n) or None."""
    import re
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text or "")]
    if len(nums) != 4:
        return None
    e0, n0, e1, n1 = nums
    return min(e0, e1), min(n0, n1), max(e0, e1), max(n0, n1)
