// Experimental offline reference fixture. No game data or renderer.
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const {ReferenceSolver}=await import(pathToFileURL(process.argv[2]).href);
const width=48,height=32,N=width*height,cell=.5;
const opt={width,height,dx:cell,dy:cell};
const bed=new Float64Array(N).fill(3), state=new Float64Array(4*N);
const idx=(x,y)=>x+width*y;
const fill=(x0,x1,y0,y1,z)=>{
    for(let y=y0;y<=y1;y++) for(let x=x0;x<=x1;x++) bed[idx(x,y)]=z;
};
fill(1,18,2,29,.5);
fill(2,9,3,18,.75);
for(const y of [6,22]) fill(21,46,y,y+3,0);
for(let i=0;i<N;i++) if(i%width<=18) state[4*i]=Math.max(0,1.5-bed[i]);
const make=(z,s)=>new ReferenceSolver(opt,{bed:z,state:s});
let solver=make(bed,state);
function volumes(s) {
    let total=0,north=0,south=0,other=0;
    for(let i=0;i<N;i++){
        const v=s.state[4*i]*cell*cell;
        assert.ok(Number.isFinite(v)&&v>=0);
        total+=v;
        if(i%width>=21) {
            const y=Math.floor(i/width);
            if(y>=6&&y<=9) north+=v;
            else if(y>=22&&y<=25) south+=v;
            else other+=v;
        }
    }
    return {total,north,south,other};
}
const initial=volumes(solver).total;
let steps=0,maxErr=0;
function run(s,seconds) {
    const end=s.time+seconds;
    while(end-s.time>1e-10) {
        assert.ok(s.step(Math.min(.04,end-s.time))>0&&++steps<30000);
        maxErr=Math.max(maxErr,Math.abs(volumes(s).total-initial));
    }
    return volumes(s);
}
const closed=run(solver,4);
const drift=Math.max(...solver.state.map((v,i)=>Math.abs(v-state[i])));
assert.ok(drift<1e-9);
fill(19,20,6,9,.5);
solver=make(bed,solver.readState());
const opened=run(solver,3);
assert.ok(opened.north>1&&opened.south<1e-9);
// Control with an identical state at the fork, no second edit.
const baseline=make(bed,solver.readState());
const unchanged=run(baseline,7);
assert.ok(unchanged.north>opened.north&&unchanged.south===0);
// A height edit preserves depth, so lifting a wet plug to bank height would spill over the banks.
const high=process.argv[3]==='high';
fill(19,20,6,9,high?3:1.8);
fill(19,20,22,25,.5);
solver=make(bed,solver.readState());
const switched=run(solver,2);
const snapshot=JSON.parse(JSON.stringify({bed:[...bed],state:[...solver.readState()],time:solver.time}));
const copy=make(snapshot.bed,snapshot.state);
copy.time=snapshot.time;
const final=run(solver,5);
run(copy,5);
const reloadDelta=Math.max(...copy.state.map((v,i)=>Math.abs(v-solver.state[i])));
console.log(JSON.stringify({high,initial,closed,drift,opened,unchanged,switched,final,maxErr,reloadDelta,steps},null,2));
assert.ok(final.south>switched.south&&switched.south>1);
assert.ok(final.north<unchanged.north && final.south>final.north);
if (high) assert.ok(final.other>.01); // Deliberate stress case, confirm spill is captured.
else assert.ok(Math.abs(final.north-switched.north)<.001&&final.other<1e-8);
assert.ok(maxErr<1e-7&&reloadDelta<1e-9);
