// Independent design probe in millimetres. No renderer, Jolt or game integration.
import assert from 'node:assert/strict';
const add=(a,b)=>a.map((v,i)=>v+b[i]);
const mul=(a,t)=>a.map(v=>v*t);
const sub=(a,b)=>add(a,mul(b,-1));
const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
const distance=(a,b)=>Math.hypot(...sub(a,b));
const unit=a=>mul(a,1/Math.hypot(...a));
const cross=([x,y,z],[a,b,c])=>[y*c-z*b,z*a-x*c,x*b-y*a];
function span(a,b,face,length,minMargin=40) {
    const d=distance(a,b);
    if(d<1||d+2*minMargin>length)return null;
    const x=unit(sub(b,a));
    const off=sub(face,mul(x,dot(x,face)));
    if(Math.hypot(...off)<1e-6)return null;
    const z=unit(off),y=cross(z,x);
    const margin=(length-d)/2,origin=sub(a,mul(x,margin));
    const world=([u,v,w])=>add(origin,add(mul(x,u),add(mul(y,v),mul(z,w))));
    const local=p=>[x,y,z].map(axis=>dot(sub(p,origin),axis));
    return {margin,world,local};
}
let maxAnchorError=0,maxLengthError=0;
for(let i=0;i<1000;i++){
    const a=[1200,-300,760],theta=i*Math.PI/499,tilt=(i%91)*Math.PI/180;
    const axis=[Math.cos(theta)*Math.cos(tilt),Math.sin(tilt),Math.sin(theta)*Math.cos(tilt)];
    const b=add(a,mul(axis,1750));
    const s=span(a,b,[-Math.sin(theta),0,Math.cos(theta)],2000);
    assert.ok(s);
    const head=s.world([s.margin,18,32]);
    maxAnchorError=Math.max(maxAnchorError,distance(s.world([s.margin,0,0]),a),
        distance(s.world([2000-s.margin,0,0]),b),distance(s.world(s.local(head)),head));
    maxLengthError=Math.max(maxLengthError,Math.abs(distance(s.world([0,0,0]),s.world([2000,0,0]))-2000));
}
assert.ok(maxAnchorError<1e-8&&maxLengthError<1e-8);
const a=[0,0,0],b=[1750,0,0],n=[0,0,1];
assert.equal(span(a,b,n,1800),null);
assert.equal(span(a,a,n,2000),null);
assert.equal(span(a,b,[1,0,0],2000),null);
assert.equal(span(a,b,n,2000).margin,125);
// Trial in-game contact intervals along a ray. Fail closed at occluders and gaps.
function fasten(hits,reach=75,minimum=20) {
    const [front,back]=hits;
    if(!front||!back||front.kind!=='wood'||back.kind!=='wood'||front.id===back.id)return false;
    const gap=back.start-front.end;
    return gap>=-1&&gap<=2&&Math.min(reach+front.start,back.end)-back.start>=minimum;
}
const rail={kind:'wood',id:1,start:500,end:532};
const post={kind:'wood',id:2,start:533,end:633};
assert.ok(fasten([rail,post]));
for(const second of [null,{...post,id:1},{...post,start:536},{...post,end:540},{...post,kind:'rock'}])
    assert.ok(!fasten([rail,second,post]));
assert.ok(!fasten([rail,post],50));
console.log({orientations:1000,maxAnchorError,maxLengthError,contactChecks:7});
