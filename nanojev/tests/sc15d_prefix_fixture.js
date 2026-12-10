'use strict';
const assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),vm=require('vm');
const {sharedSource}=require('../tools/sc15d_shared_forecast.js'),{instrument}=require('../tools/sc14c_action_probe.js');
const source=fs.readFileSync(path.join(__dirname,'../tools/sc14b_network_trade.js'),'utf8');
const copy=s=>JSON.parse(JSON.stringify(s)),wait={k:'wait'},route={k:'route',i:0,j:1,g:'energy'},key=a=>a.k==='wait'?'wait':`route:${a.i}:${a.j}:${a.g}`;
const L={copy,key,goods:['energy'],recipes:{capital:{out:{energy:0}}},own:(s,p)=>s.systems.filter(n=>n.owner===p),actions:()=>[wait,route],observation:copy,execute:(s,id,a)=>{assert(!s.acted.includes(id));s.acted.push(id);s.counter+=a.k==='route'?3:1;}};
const M={schedule:s=>Array.from({length:s.actors.length},(_,i)=>(i+s.t)%s.actors.length),validate:s=>assert(s.acted.length<=s.actors.length),hypoth:copy};
const T={potential:(s)=>({value:s.counter/100,faculties:[s.counter/100],roleProgress:0}),tick:s=>{s.t++;s.acted=[];s.counter+=2;}};
const C={snapshot:s=>({capitalHeld:1,territory:1,counter:s.counter,turn:s.t})};
const P={choose:(v,legal)=>legal[0]};
function req(n){if(n.endsWith('/lab.js'))return L;if(n.endsWith('/policy.js'))return P;if(n==='./sc13a_expanded_game.js')return M;if(n==='./sc08b_gs04b3c.js')return C;if(n==='./sc08b_transform_game.js')return T;if(n==='./sc14b_network_flow.js')return {networkFlow:s=>({values:[s.counter/100],systems:[]})};return require(n);}
function make(s){const mod={exports:{}};vm.compileFunction(s,['require','module','exports','__dirname','__filename'])(req,mod,mod.exports,__dirname,__filename);return mod.exports;}
const ref=make(instrument(source)),shared=make(sharedSource(source));
const h={t:4,acted:[1],actors:[{p:0,role:'commerce'},{p:1},{p:1}],systems:[{id:0,owner:0,kind:'capital'},{id:1,owner:1,kind:'capital'}],counter:2};
for(const k of [0,1]){const a=key(route),b=key(wait);assert.deepEqual(shared.trace(h,2,a,'current',k,[0]),ref.trace(h,2,a,'current',k,[0])); // use actor 2 in a rotated schedule
 for(const second of [b,a]){let x=[],y=[];assert.deepEqual(shared.trace(h,2,a,'current',k,[0],second,x),ref.trace(h,2,a,'current',k,[0],second,y));assert.deepEqual(x,y);assert.equal(x.length,1);}}
assert.equal(shared.diagnostic.reuseStats.hits,4);assert(shared.diagnostic.reuseStats.reusedOrders>0);assert.equal(shared.diagnostic.reuseStats.reusedTicks,4);
// Different starting state cannot hit an old prefix.
const other=copy(h);other.counter++;const hits=shared.diagnostic.reuseStats.hits;assert.deepEqual(shared.trace(other,2,key(route),'current',0,[0]),ref.trace(other,2,key(route),'current',0,[0]));assert.equal(shared.diagnostic.reuseStats.hits,hits);
console.log('PREFIX_FIXTURE_PASS',shared.diagnostic.reuseStats);
