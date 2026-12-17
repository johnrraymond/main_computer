'use strict';
window.__scHolodeckReady=window.__scQuestionReady.then(()=>{
 const api=window.MainComputerGameplayPackRuntime;
 const make=(tag,text)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;return e;};
 const button=(label,fn)=>{const b=make('button',label);b.type='button';b.onclick=fn;return b;};
 const map=document.querySelector('.sc-map'), bar=map.querySelector('.sc-instruments');
 const host=make('dialog');host.className='sc-prep';host.setAttribute('aria-label','Holodeck');
 const body=make('section'), head=make('header'), launch=button('Holodeck',()=>{host.showModal();generate();});
 head.append(make('strong','HOLODECK  /  PROSPECTIVE SIMULATION'),button('Close',()=>host.close()));
 host.append(head,body);document.body.append(host);bar.append(launch);
 document.head.append(make('style',`
 .sc-prep{width:min(640px,90vw);max-height:83vh;overflow:auto;background:#0a1929;color:#e3f0fb;border:1px solid #41667b;border-radius:12px;padding:20px;font:15px/1.45 system-ui}
 .sc-prep::backdrop{background:#030911ab}.sc-prep header{display:flex;justify-content:space-between;align-items:center;color:#83d6e4;font-size:12px;letter-spacing:1.4px}
 .sc-prep h2{margin:14px 0 6px}.sc-prep p{margin:8px 0 12px}.sc-prep button{background:#13314a;border:1px solid #39637c;border-radius:7px;padding:10px;color:inherit;cursor:pointer}
 .sc-prep section button{display:block;text-align:left;margin:7px 0;width:100%}.sc-prep button:hover{background:#20516a}.sc-prep small{display:block;color:#a3c3d9;font-size:13px}.sc-prep aside{color:#95e6cc;background:#0d2933;padding:10px;border-radius:6px;margin:12px 0}
 .sc-prep.sc-prep-3d{width:min(1260px,96vw);max-width:96vw;max-height:95vh;padding:14px;box-sizing:border-box}
 .sc-prep-3d h2{font-size:20px;margin:8px 0 4px}.sc-prep-3d p{margin:5px 0}.sc-encounter-viewport{position:relative;height:clamp(240px,51vh,620px);background:#09121d;border:1px solid #41667b;border-radius:8px;overflow:hidden}
 .sc-encounter-viewport canvas{display:block;width:100%;height:100%;touch-action:none;outline:none}.sc-encounter-viewport canvas:focus-visible{outline:2px solid #83d6e4;outline-offset:-2px}
 .sc-encounter-labels{position:absolute;inset:0;pointer-events:none}.sc-encounter-labels span{position:absolute;transform:translate(-50%,-50%);background:#071525e8;border:1px solid #75bdcf;border-radius:4px;padding:4px 8px;font-size:12px;white-space:nowrap;color:#e0f6ff}.sc-encounter-labels span.rival{border-color:#da886b;color:#ffd8ba}.sc-encounter-labels span[hidden]{display:none}
 .sc-encounter-readout{padding:6px 0}.sc-encounter-readout p{font-size:13px}.sc-encounter-readout p:first-child{color:#93e7d1;font-weight:600}.sc-encounter-controls{color:#9bb6c8}
 .sc-prep .sc-encounter-interact{width:100%;text-align:center;background:#184c56;color:#d8fff0}.sc-prep button:disabled{opacity:.62;cursor:default}
 .sc-encounter-touch,.sc-encounter-footer{display:flex;gap:6px;flex-wrap:wrap}.sc-prep .sc-encounter-touch button,.sc-prep .sc-encounter-footer button{width:auto;flex:1;text-align:center;padding:6px;margin:2px 0;font-size:12px}
 `));
 let plan=null,serial=0,encounter=null;
 function clearEncounter(){if(encounter){encounter.dispose();encounter=null;}host.classList.remove('sc-prep-3d');}

 async function request(data){
   const r=await fetch('/api/holodeck',{method:'POST',headers:{'Content-Type':'application/json','X-Space-Captain-Token':window.__scQuestionToken},body:JSON.stringify(data)});
   const result=await r.json();if(!r.ok)throw Error(result.error);return result;
 }
 function menu(){
   clearEncounter();body.replaceChildren();
   if(!plan){body.append(button('Generate scenario',generate));return;}
   const f=plan.facts;
   body.append(make('h2',`System ${f.target} · ${f.context==='committed-arrival'?'Actual flight':f.context==='hypothetical-departure'?'Hypothetical flight':'Local emergency'}`),
     make('p',`${f.fuel} fuel aboard · Minimum return cost ${plan.directFuel??'unknown'} · Observed supply ${f.supply.map(x=>'System '+x).join(', ')||'unknown'}`),
     make('small','Hypothetical conditions · '+plan.priority+'. No campaign orders are issued.'));
   for(const s of plan.queue){
     const b=button(s.title,()=>play(s));b.dataset.exercise=s.kind;
     b.append(make('small',s.assumption),make('aside',s.margin==null?'No connected return route · Assistance drill':
       `Minimum fuel ${s.minimumFuel} · Reserve ${s.margin} · Deadline ${s.deadline} ticks${s.margin<0?' · Assistance drill':''}`));
     b.append(make('small',s.viableFirstMoves+' of '+s.firstMoves+' opening choices can complete the exercise'));
     body.append(b);
   }
   body.append(button('Generate another scenario',generate));
 }
 // Compile typed nodes into the existing pack API. No text evaluation or model callbacks.
 function compile(s){
   return api.createGameplayPackCommandHarness(api.defineGameplayPack({
     id:'pack.arrival.'+s.id,title:s.title,version:'1.0.0',
     permissions:{setObjectives:true,completeEncounter:true,grantReceipts:true},
     setup(pack){pack.encounter('arrival',e=>{
       let at=0;
       function emit(){
         const n=s.nodes[at];
         if(n.end==='complete')e.complete({receipt:s.id,message:n.message});
         else if(n.end==='failed')e.fail({reason:'route',message:n.message});
         else e.setObjective({id:'node-'+at,label:n.message||s.assumption,required:true});
       }
       e.onStart(emit);
       s.nodes.forEach((n,i)=>n.choices.forEach((a,j)=>e.onDestinationReached(i+'-'+j,()=>{
         if(at!==i)throw Error('Stale exercise step');
         at=a.next;emit();
       })));
     });}
   }));
 }
 function play(s){
   clearEncounter();
   if(!['contested-alliance','spatial-rescue','spatial-composed'].includes(s.kind))throw Error('No playable 3D encounter was generated');
   play3d(s);
 }
 function play3d(s){
   const id=plan.id,f=plan.facts,h=compile(s),actions=[],started=performance.now(),ticket=serial;
   let at=0,completed=false;
   host.classList.add('sc-prep-3d');
   const heading=make('h2',s.title),outcome=make('div');
   body.replaceChildren(heading,make('small',`Hypothetical rehearsal · System ${f.target} · Generation ${f.generation}`),make('p',s.assumption));
   const stage=make('div');body.append(stage,outcome);
   const footer=make('div');footer.className='sc-encounter-footer';footer.append(button('Generate another scenario',generate));if(plan.queue.length>1)footer.append(button('All exercises',menu));body.append(footer);
   function error(e){outcome.replaceChildren(make('p','3D encounter stopped: '+e.message));}
   function advance(event,next){
     const commands=api.dispatchGameplayPackEncounterEvent(h,'arrival',event);
     if(commands.length!==1)throw Error('Invalid encounter transition');
     at=next;const n=s.nodes[at];encounter.show(n);
     if(n.end){
       completed=true;const status=make('small','Checking rehearsal…');outcome.replaceChildren(status);
       request({op:'grade',plan:id,id:s.id,actions,elapsedMs:Math.round(performance.now()-started)})
         .then(r=>{if(ticket!==serial||!status.isConnected)return;status.dataset.grade=r.result;status.textContent='Rehearsal '+r.result+' · Campaign unchanged';})
         .catch(e=>status.textContent='Rehearsal not verified: '+e.message);
     }
   }
   try{
     encounter=window.MainComputerEncounter3D.create(stage,s,j=>{
       if(completed)throw Error('Encounter already finished');
       const choice=s.nodes[at].choices[j];if(!choice)throw Error('Stale encounter action');
       actions.push(j);advance({type:'destination-reached',destinationId:at+'-'+j},choice.next);
     },error);
     advance({type:'start'},0);
   }catch(e){clearEncounter();error(e);}
 }
 async function generate(){
   clearEncounter();const ticket=++serial;
   plan=null;
   body.replaceChildren(make('p','Generating a possible future from the captain’s current observations…'));
   try{
     const data=await request({op:'generate'});
     if(ticket!==serial||!host.open)return;
     plan=data.plan;
     const scenario=plan.queue.find(s=>s.id===plan.selected);
     if(!scenario)throw Error('Generator did not return an executable scenario');
     play(scenario);
   }catch(e){if(ticket===serial&&host.open)body.replaceChildren(make('p',e.message),button('Retry generation',generate));}
 }
 host.onclose=()=>{if(host.open)return;serial++;clearEncounter();plan=null;body.replaceChildren();};
});
