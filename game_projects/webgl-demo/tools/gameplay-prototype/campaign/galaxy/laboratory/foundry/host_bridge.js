/* SC08A initial technology admission boundary. Guest code never runs in Node. */
'use strict';
const Lab=require('../lab.js');
const fs=require('fs');
function evaluate(seed,verified){
  const s=Lab.start(seed), actor=Lab.id(0,'industry'), order={k:'expand',i:3};
  if(!Lab.actions(s,actor).some(x=>Lab.key(x)===Lab.key(order)))throw Error('SC08_HOST_EXPAND_NOT_LEGAL');
  Lab.execute(s,actor,verified?order:{k:'wait'});
  for(let i=0;i<4;i++)Lab.tick(s);
  Lab.invariants(s);
  return {capacity:s.systems[3].capacity,projects:s.metrics.projects,credits:s.actors[actor].credits,stock:s.systems[3].stock,objective:Lab.objective(s,actor),turn:s.t};
}
function compare(seed){const control=evaluate(seed,false),qualified=evaluate(seed,true);if(qualified.capacity!==control.capacity+1||qualified.projects!==control.projects+1)throw Error('SC08_HOST_CAUSAL_DIFF '+JSON.stringify({control,qualified}));return {control,qualified};}
if(require.main===module){let input=JSON.parse(fs.readFileSync(0,'utf8'));if(!Array.isArray(input.seeds)||input.seeds.length>128||!input.seeds.every(Number.isSafeInteger))throw Error('bad host request');console.log(JSON.stringify(input.seeds.map(seed=>({seed,...compare(seed)}))));}
module.exports={compare};
