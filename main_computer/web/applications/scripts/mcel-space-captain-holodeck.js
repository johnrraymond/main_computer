'use strict';
window.__scHolodeckReady=window.__scQuestionReady.then(()=>{
 const api=window.MainComputerGameplayPackRuntime;
 const make=(tag,text)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;return e;};
 const button=(label,fn)=>{const b=make('button',label);b.type='button';b.onclick=fn;return b;};
 const map=document.querySelector('.sc-map'), bar=map.querySelector('.sc-instruments');
 const host=make('dialog');host.className='sc-prep';host.setAttribute('aria-label','Arrival rehearsal');
 const body=make('section'), head=make('header'), launch=button('Holodeck',()=>{host.showModal();refresh();});
 head.append(make('strong','HOLODECK  /  ARRIVAL REHEARSAL'),button('Close',()=>host.close()));
 host.append(head,body);document.body.append(host);bar.append(launch);
 document.head.append(make('style',`
 .sc-prep{width:min(640px,90vw);max-height:83vh;overflow:auto;background:#0a1929;color:#e3f0fb;border:1px solid #41667b;border-radius:12px;padding:20px;font:15px/1.45 system-ui}
 .sc-prep::backdrop{background:#030911ab}.sc-prep header{display:flex;justify-content:space-between;align-items:center;color:#83d6e4;font-size:12px;letter-spacing:1.4px}
 .sc-prep h2{margin:14px 0 6px}.sc-prep p{margin:8px 0 12px}.sc-prep button{background:#13314a;border:1px solid #39637c;border-radius:7px;padding:10px;color:inherit;cursor:pointer}
 .sc-prep section button{display:block;text-align:left;margin:7px 0;width:100%}.sc-prep button:hover{background:#20516a}.sc-prep small{display:block;color:#a3c3d9;font-size:13px}.sc-prep aside{color:#95e6cc;background:#0d2933;padding:10px;border-radius:6px;margin:12px 0}
 `));
 let plan=null,serial=0,lastStep=-1;
 async function request(data){
   const r=await fetch('/api/holodeck',{method:'POST',headers:{'Content-Type':'application/json','X-Space-Captain-Token':window.__scQuestionToken},body:JSON.stringify(data)});
   const result=await r.json();if(!r.ok)throw Error(result.error);return result;
 }
 function menu(){
   body.replaceChildren();
   if(!plan){body.append(make('h2','Select a travel order'),make('p','Departure automatically generates route exercises from your captain’s observations.'));return;}
   const f=plan.facts;
   body.append(make('h2',`System ${f.target} · ${plan.eta} ticks to arrival`),
     make('p',`${f.fuel} fuel aboard · Minimum return cost ${plan.directFuel??'unknown'} · Observed supply ${f.supply.map(x=>'System '+x).join(', ')||'unknown'}`),
     make('small','Hypothetical conditions · '+plan.priority+'. Each exercise starts at arrival.'));
   for(const s of plan.queue){
     const b=button(s.title,()=>play(s));b.dataset.exercise=s.kind;
     b.append(make('small',s.assumption),make('aside',s.margin==null?'No connected return route · Assistance drill':
       `Minimum fuel ${s.minimumFuel} · Reserve ${s.margin} · Deadline ${s.deadline} ticks${s.margin<0?' · Assistance drill':''}`));
     b.append(make('small',s.viableFirstMoves+' of '+s.firstMoves+' opening choices can complete the exercise'));
     body.append(b);
   }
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
   const id=plan.id,h=compile(s),actions=[],started=performance.now();
   function step(event,i){
     const commands=api.dispatchGameplayPackEncounterEvent(h,'arrival',event);
     if(commands.length!==1)throw Error('Invalid exercise transition');
     const cmd=commands[0],n=s.nodes[i];
     body.replaceChildren(make('h2',s.title),make('p',cmd.payload.label||cmd.payload.message),
       make('aside',`System ${n.system} · Fuel ${n.fuel} · ${n.ticks} ticks left`+(n.aboard?' · Survivors aboard':'')));
     if(cmd.type==='set-objective'){
       n.choices.forEach((a,j)=>{
         const b=button(a.label,()=>{actions.push(j);step({type:'destination-reached',destinationId:i+'-'+j},a.next);});
         b.dataset.move=String(j);b.append(make('small',s.viableFirstMoves+' of '+s.firstMoves+' opening choices can complete the exercise'));
     body.append(b);
       });
     }else{
       const status=make('small','Checking rehearsal…');body.append(status);
       request({op:'grade',plan:id,id:s.id,actions,elapsedMs:Math.round(performance.now()-started)})
         .then(r=>{status.dataset.grade=r.result;status.textContent='Rehearsal '+r.result+' · Campaign unchanged';})
         .catch(e=>status.textContent=e.message);
     }
     body.append(button('All exercises',menu));
   }
   step({type:'start'},0);
 }
 async function refresh(){
   const ticket=++serial;
   try{
     const data=await request({op:'prepare'});if(ticket!==serial)return;
     const changed=plan?.id!==data.plan?.id;
     plan=data.plan;launch.textContent=plan?'Holodeck · '+plan.queue.length:'Holodeck';
     if(host.open&&(changed||!body.childElementCount||!body.querySelector('[data-move]')))menu();
   }catch(e){if(ticket===serial)body.replaceChildren(make('p',e.message));}
 }
 host.onclose=()=>body.replaceChildren();
 map.addEventListener('sc-map-refresh',()=>{
   const step=window.__scApp.visual.current().step;
   if(step!==lastStep){lastStep=step;refresh();}
 });
 refresh();
});
