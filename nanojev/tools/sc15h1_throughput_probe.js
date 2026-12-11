'use strict';
// Offline native-law diagnostic: gross recipe outputs, not net inventory.
// Every instrumented tick is compared against the unmodified native tick.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto'),path=require('node:path');
const [law,input,output]=process.argv.slice(2).map(x=>path.resolve(x));
const source=fs.readFileSync(law,'utf8');
assert.equal(crypto.createHash('sha256').update(source).digest('hex'),'8394a8db1bc76c2fac4a9b2bbdc0fd140f96d1cbe0b391a012545ee52881c741');
const L=require(law),marker='s.metrics.production+=v;';assert.equal(source.split(marker).length,2);
let witness=[];const moduleCopy={exports:{}};
vm.compileFunction(source.replace(marker,marker+'observeProduction(n.id,n.owner,g,v);'),['module','exports','observeProduction'],{filename:law})(moduleCopy,moduleCopy.exports,(id,owner,good,quantity)=>witness.push({id,owner,good,quantity}));
const I=moduleCopy.exports,WAIT='wait:-1:-1::',actor=17,target=15;
const sum=(xs,f)=>xs.reduce((a,b)=>a+f(b),0);let ticksChecked=0;
function sim(initial,seq,ticks,policy){let s=L.copy(initial),samples=[],fallback=[],installed=0;
 for(let i=0;i<ticks;i++){
  while(s.acted.length<18){const a=(s.t+s.acted.length)%18,options=L.actions(s,a);let wanted=policy?.find(x=>x.actor===a&&x.turn===s.t)?.key||WAIT;
   const reserved=a===actor&&i<seq.length;if(reserved)wanted=seq[i];let order=options.find(o=>L.key(o)===wanted);
   if(!order){fallback.push({turn:s.t,actor:a,key:wanted,reserved});order=options.find(o=>L.key(o)===WAIT);}else if(reserved)installed++;
   L.execute(s,a,order);L.invariants(s);
  }
  const before=L.copy(s),prev=before.systems[target];witness=[];L.tick(s);I.tick(before);assert.deepEqual(before,s,'INSTRUMENTED_TICK_DRIFT');L.invariants(s);ticksChecked++;
  assert.equal(sum(witness,x=>x.quantity),s.metrics.production-(samples.at(-1)?.productionMetric??initial.metrics.production),'PRODUCTION_LEDGER_DRIFT');
  const own=witness.filter(x=>x.owner===2),local=own.filter(x=>x.id===target);const n=s.systems[target];
  samples.push({turn:s.t,grossParts:sum(local.filter(x=>x.good==='parts'),x=>x.quantity),netParts:n.stock.parts-prev.stock.parts,parts:n.stock.parts,energy:n.stock.energy,ore:n.stock.ore,capitalEnergy:s.systems[17].stock.energy,polityGross:sum(own,x=>x.quantity),globalGross:sum(witness,x=>x.quantity),productionMetric:s.metrics.production,shortages:s.metrics.shortages,populationLost:s.metrics.populationLost,attrition:s.metrics.attrition});
 }
 return {samples,fallback,installed};
}
const report={scope:'historical full states; native gross output events; passive and frozen recorded wait orders with legal fallback (after recorded horizon, wait); not responsive strategic forecasts or authorization',cases:[]};
for(const label of ['pre-expansion','post-expansion']){const p=JSON.parse(fs.readFileSync(path.join(input,label+'.json'))).payload,d=p.integrated.strategic,initial=p.initial,w=d.finalists.find(f=>f.index===0);
 const seqs=[['wait',[WAIT]],['atomic-winner',[p.integrated.selected]],...p.integrated.bundleReview.review.candidates.map((c,i)=>['realization-'+(i+1),c.keys])],rows=[];
 for(const [policy,orders] of [['passive',null],...w.paths.map((h,k)=>['frozen-wait-'+k,h.orders])])for(const ticks of (orders?[4]:[4,6,8])){
  const base=sim(initial,[WAIT],ticks,orders),end0=base.samples.at(-1),gross0=sum(base.samples,x=>x.grossParts);
  for(const [name,seq] of seqs){const a=sim(initial,seq,ticks,orders),end=a.samples.at(-1),gross=sum(a.samples,x=>x.grossParts);assert.equal(a.installed,seq.length);
   rows.push({policy,ticks,name,seq,grossParts:gross,grossGain:gross-gross0,inventoryGain:end.parts-end0.parts,netParts:sum(a.samples,x=>x.netParts),polityGrossGain:sum(a.samples,x=>x.polityGross)-sum(base.samples,x=>x.polityGross),globalGrossGain:sum(a.samples,x=>x.globalGross)-sum(base.samples,x=>x.globalGross),shortagesAvoided:end0.shortages-end.shortages,extraPopulationLost:end.populationLost-end0.populationLost,extraAttrition:end.attrition-end0.attrition,capitalEnergy:end.capitalEnergy,fallback:a.fallback.length,baseFallback:base.fallback.length,samples:a.samples});
  }
 }
 report.cases.push({label,rows});
}
report.tickParity=ticksChecked;fs.writeFileSync(output,JSON.stringify(report,null,2));console.log(JSON.stringify({status:'PASS',tickParity:ticksChecked,cases:report.cases.map(c=>({label:c.label,rows:c.rows.filter(r=>r.policy==='passive').map(({samples,...r})=>r)}))}));
