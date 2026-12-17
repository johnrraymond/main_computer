'use strict';
// SC29J7D: a presentation adapter, not a second simulation authority.
// Every interaction selects an existing typed choice in the native forecast.
(function(global){
 const stations=Object.freeze({
   'encounter-aid':{x:-4,z:2,name:'Relief depot'},
   'encounter-alliance':{x:-4,z:-3,name:'Local authority'},
   'encounter-trade':{x:4,z:-3,name:'Trade officer'},
   'encounter-refuel':{x:4,z:2,name:'Fuel depot'},
   'encounter-wait':{x:0,z:-3,name:'Observation console'},
   'withdraw':{x:0,z:5.5,name:'Departure airlock'},
   'absent':{x:0,z:-3,name:'Remote observation console'}
 });
 const RANGE=1.65, STEP=.5, clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
 const el=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
 function actionsFor(node,scenario){
   if(node.end)return [];
   return node.choices.map((choice,index)=>{
     const station=(scenario?.layout||stations)[choice.action];if(!station)throw Error('Unsupported physical encounter action: '+choice.action);
     return {...station,index,label:choice.label,action:choice.action};
   });
 }
 function create(container,scenario,onChoice,onError){
   const graphics=global.MainComputerEncounterGraphics;
   if(!graphics)throw Error('Existing 3D graphics runtime unavailable');
   const root=el('div');root.className='sc-encounter-3d';root.dataset.encounter3d='loading';root.dataset.scenarioId=scenario.id;
   const canvas=el('canvas');canvas.tabIndex=0;canvas.setAttribute('aria-label','Walkable first-person '+(scenario.kind==='spatial-rescue'?'rescue':scenario.kind==='spatial-composed'?'generated':'diplomatic')+' encounter');
   const labels=el('div');labels.className='sc-encounter-labels';
   const viewport=el('div');viewport.className='sc-encounter-viewport';viewport.append(canvas,labels);
   const readout=el('div');readout.className='sc-encounter-readout';
   const objective=el('p'),facts=el('p'),feedback=el('p');feedback.setAttribute('role','status');
   const prompt=el('button','Approach a station');prompt.type='button';prompt.disabled=true;prompt.className='sc-encounter-interact';
   const controls=el('p','WASD / arrows: walk · Q / R: turn · Drag to look · E / Enter / Space: interact');
   controls.className='sc-encounter-controls';
   const touch=el('div');touch.className='sc-encounter-touch';
   for(const [name,key] of [['Turn left','q'],['Forward','w'],['Turn right','r'],['Left','a'],['Back','s'],['Right','d']]){
     const b=el('button',name);b.type='button';b.onclick=()=>{move(key);canvas.focus();};touch.append(b);
   }
   readout.append(objective,facts,feedback,prompt,controls,touch);root.append(viewport,readout);container.append(root);
   const gl=canvas.getContext('webgl',{alpha:false,depth:true,antialias:true});
   if(!gl){root.remove();throw Error('WebGL is unavailable; no 3D encounter was launched');}
   let program,locations,buffer;
   try{({program,locations}=graphics.compile(gl));buffer=gl.createBuffer();if(!buffer)throw Error('Cannot allocate encounter vertex buffer');}
   catch(e){root.remove();if(program)gl.deleteProgram(program);throw e;}
   let alive=true,failed=false,frame=0,count=0,node=null,available=[],closest=null,markers=[],busy=false;
   let camera=[0,1.65,3.5],yaw=0,pitch=0,wasDeparted=false,drag=null;
   const rescue=scenario.kind==='spatial-rescue', composed=scenario.kind==='spatial-composed', layout=scenario.layout;
   function rescueWalls(){
     const x=layout['rescue-person-2'].x, sign=Math.sign(x), walls=[], dz=scenario.compartment?.doorZ??-2.5;
     // The trapped compartment occupies the rear corner. The only entrance
     // is the bulkhead door, whose physical opening follows the forecast.
     walls.push({x:sign*2.3,z:(dz-7)/2,w:.18,d:dz+7});
     walls.push({x:sign*2.6,z:dz,w:.6,d:.18});
     walls.push({x:sign*6.05,z:dz,w:1.9,d:.18});
     if(!node.rescue.bulkheadOpen)walls.push({x:sign*4,z:dz,w:2.3,d:.18,door:true});
     return walls;
   }
   const rescueObjects=()=>{
     const objects=['rescue-power','rescue-bypass','rescue-scan','rescue-bulkhead','rescue-wait',...(node.rescue.recovered.includes(1)?[]:['rescue-person-1']),...(node.rescue.recovered.includes(2)?[]:['rescue-person-2'])].filter(k=>layout[k]).map(k=>[layout[k].x,layout[k].z]);
     for(const w of rescueWalls()){
       const steps=Math.ceil(Math.max(w.w,w.d)/.4);
       for(let i=0;i<=steps;i++){const t=i/steps-.5;objects.push([w.x+(w.w>w.d?t*w.w:0),w.z+(w.d>w.w?t*w.d:0)]);}
     }
     return objects;
   };
   const obstacles=()=>rescue?rescueObjects():composed?Object.entries(layout).filter(([k])=>k!=='compose-depart').map(([,p])=>[p.x,p.z]):node?.departed?[]:[[-4,-3],[-4,2],[4,-3],[4,2],[0,-3],...(node?.rivalPresent?[[2.4,-4.1]]:[])];
   function box(b,x,y,z,w,h,d,color,glow=false){b.box([x-w/2,y,z-d/2],[x+w/2,y+h,z+d/2],b.color(color,glow));}
   function person(b,x,z,coat){
     box(b,x-.17,0,z,.24,.72,.29,'#172d42');box(b,x+.17,0,z,.24,.72,.29,'#172d42');
     box(b,x,.69,z,.66,.7,.38,coat);box(b,x-.44,.76,z,.19,.58,.24,coat);box(b,x+.44,.76,z,.19,.58,.24,coat);
     b.ellipsoid([x,1.59,z],[.23,.28,.22],14,8,b.color('#cfae8c'));box(b,x,1.31,z+.2,.42,.08,.04,'#d6e6e8',true);
   }
   function geometry(){
     const b=graphics.createGeometry();
     const chamber=rescue?'#45434a':node?.departed?'#263c50':'#304959';
     box(b,0,-.14,0,14,.14,14,'#273746');box(b,0,3.5,0,14,.12,14,'#1b2937');
     box(b,-7,0,0,.22,3.5,14,chamber);box(b,7,0,0,.22,3.5,14,chamber);
     box(b,0,0,-7,14,3.5,.22,chamber);box(b,0,0,7,14,3.5,.22,chamber);
     // Deck grid and lighting use the same emissive primitive material as the shuttle.
     for(let i=-6;i<=6;i+=2){box(b,i,.005,0,.026,.012,13.6,'#4d6674');box(b,0,.005,i,13.6,.012,.026,'#4d6674');}
     for(const x of [-5,0,5]){box(b,x,3.35,0,.14,.09,12,rescue&&!node.rescue.powered?'#e26b48':'#76d9e4',true);}
     box(b,0,.05,6.84,2.5,3,.1,'#506c7c');box(b,-1.25,.05,6.7,.09,3,.12,'#73c9de',true);box(b,1.25,.05,6.7,.09,3,.12,'#73c9de',true);
     if(rescue){
       const r=node.rescue, pos=k=>layout[k];
       for(const k of ['rescue-power','rescue-bypass','rescue-scan','rescue-bulkhead','rescue-wait'].filter(k=>layout[k])){
         const a=pos(k);box(b,a.x,0,a.z,1.1,.9,.8,'#526571');box(b,a.x,.9,a.z,.85,.09,.55,k==='rescue-power'?(r.powered?'#4bdd9f':'#f08d57'):k==='rescue-bulkhead'?(r.bulkheadOpen?'#4bdd9f':'#f08d57'):'#62bace',true);
       }
       for(const j of [1,2]){const a=pos('rescue-person-'+j);if(!r.recovered.includes(j)){person(b,a.x,a.z,'#c7a15e');box(b,a.x,2.1,a.z,.8,.1,.15,'#ec7351',true);}}
       // Damaged equipment and compartment indicator, not an invisible menu.
       const trapped=pos('rescue-person-2');
       for(const w of rescueWalls())box(b,w.x,0,w.z,w.w,2.45,w.d,w.door?'#80524b':'#3c4d56');
       box(b,trapped.x,2.52,scenario.compartment?.doorZ??-2.5,2.2,.12,.2,r.bulkheadOpen?'#5bd6ae':'#e86c4d',true);
       box(b,-6.6,0,-4,.4,1.8,1.4,'#685454');box(b,6.6,0,-4,.4,1.8,1.4,'#685454');
       for(let j=0;j<r.recovered.length;j++)person(b,(-.65+1.3*j),6.1,'#c7a15e');
     }else if(composed){
       for(const [k,a] of Object.entries(layout)){
         if(k==='compose-depart')continue;
         box(b,a.x,0,a.z,1.1,.9,.8,'#526571');
         box(b,a.x,.9,a.z,.85,.09,.55,node.encounter.completed.includes(k.slice(8))?'#4bdd9f':'#62bace',true);
       }
     }else if(!node.departed){
       const d=node.diplomacy;
       if(d.population>0){person(b,-4,-3,'#2b9b9a');person(b,4,-3,'#7975b8');}
       if(node.rivalPresent)person(b,2.4,-4.1,'#a95b45');
       box(b,-4,0,2,1.1,.65,.9,'#677e52');box(b,4,0,2,1.1,.85,.9,'#657e9b');
       for(let i=0;i<Math.min(6,d.food);i++)box(b,-5.55+(i%3)*.45,.05+Math.floor(i/3)*.37,2,.37,.34,.38,'#d2b85e');
       for(let i=0;i<Math.min(6,d.stock);i++)box(b,5.25+(i%2)*.45,.05+Math.floor(i/2)*.37,2,.37,.34,.38,'#5fb6db');
       // Settlement diplomatic indicator reflects the generated treaty state.
       box(b,-4,2.18,-3,1.45,.13,.2,d.alignment===0?'#51d6a0':d.alignment===1?'#f08f62':'#e3c06b',true);
     }
     if(!rescue&&!composed){box(b,0,0,-3,1.15,1.0,.7,'#516579');box(b,0,1,-3,.95,.08,.5,'#60b4ca',true);}
     for(const a of available){box(b,a.x,.015,a.z,1.5,.015,1.5,'#68b9c6',true);}
     const data=b.toFloat32Array();count=data.length/10;
     gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,data,gl.DYNAMIC_DRAW);
   }
   function nearest(){return available.map(a=>({...a,distance:Math.hypot(a.x-camera[0],a.z-camera[2])})).sort((a,b)=>a.distance-b.distance||a.index-b.index)[0];}
   function updatePrompt(){
     const a=nearest();closest=a&&a.distance<=RANGE?a:null;
     root.dataset.cameraX=String(camera[0]);root.dataset.cameraZ=String(camera[2]);root.dataset.cameraYaw=String(yaw);
     prompt.disabled=busy||!closest;
     if(closest&&!busy){prompt.dataset.move=String(closest.index);prompt.textContent='Interact: '+closest.label;root.dataset.nearAction=closest.action;}
     else{delete prompt.dataset.move;delete root.dataset.nearAction;prompt.textContent=a?`Approach ${a.name} (${a.distance.toFixed(1)} m)`:'Encounter finished';}
   }
   function interact(){
     if(!alive||failed||busy||!closest)return;
     const a=nearest();if(!a||a.distance>RANGE||a.index!==closest.index)return;
     busy=true;updatePrompt();
     try{onChoice(a.index);}catch(e){fail(e);}
   }
   function move(key){
     if(!alive||failed||busy||!node||node.end)return;
     if(key==='q'||key==='r')yaw+=(key==='q'?-1:1)*Math.PI/12;
     else{
       const forward=key==='w'||key==='arrowup'?1:key==='s'||key==='arrowdown'?-1:0;
       const side=key==='d'||key==='arrowright'?1:key==='a'||key==='arrowleft'?-1:0;
       const x=clamp(camera[0]+STEP*(Math.sin(yaw)*forward+Math.cos(yaw)*side),-6.4,6.4);
       const z=clamp(camera[2]+STEP*(-Math.cos(yaw)*forward+Math.sin(yaw)*side),-6.4,6.4);
       if(!obstacles().some(([ox,oz])=>Math.hypot(x-ox,z-oz)<.83)){camera[0]=x;camera[2]=z;}
     }
     updatePrompt();
   }
   const keys=new Set(['w','a','s','d','arrowup','arrowdown','arrowleft','arrowright','q','r','e','enter',' ']);
   function keydown(e){const k=e.key.toLowerCase();if(!keys.has(k)||e.altKey||e.ctrlKey||e.metaKey)return;
     if(e.target!==canvas&&e.target!==root)return;e.preventDefault();e.stopPropagation();
     if(['e','enter',' '].includes(k)){if(!e.repeat)interact();}else move(k);
   }
   function down(e){canvas.focus();drag={x:e.clientX,y:e.clientY};canvas.setPointerCapture?.(e.pointerId);}
   function pointermove(e){if(!drag)return;yaw+=(e.clientX-drag.x)*.005;pitch=clamp(pitch-(e.clientY-drag.y)*.005,-.8,.8);drag={x:e.clientX,y:e.clientY};}
   function up(){drag=null;}
   function fail(e){if(!alive||failed)return;failed=true;cancelAnimationFrame(frame);prompt.disabled=true;root.dataset.encounter3d='error';onError(e);}
   function lost(e){e.preventDefault();fail(Error('WebGL context lost; generate another scenario'));}
   canvas.addEventListener('keydown',keydown);canvas.addEventListener('pointerdown',down);canvas.addEventListener('pointermove',pointermove);canvas.addEventListener('pointerup',up);canvas.addEventListener('pointercancel',up);canvas.addEventListener('webglcontextlost',lost);prompt.onclick=()=>{interact();canvas.focus();};
   function render(now){
     if(!alive||failed)return;
     try{
       const w=Math.max(1,Math.round(canvas.clientWidth*Math.min(devicePixelRatio||1,2))),h=Math.max(1,Math.round(canvas.clientHeight*Math.min(devicePixelRatio||1,2)));
       if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
       const fov=Math.PI/3,forward=[Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch)];
       const view=graphics.lookAt(camera,camera.map((v,i)=>v+forward[i]),[0,1,0]),projection=graphics.perspective(fov,w/h,.05,60);
       gl.viewport(0,0,w,h);gl.enable(gl.DEPTH_TEST);gl.clearColor(.02,.04,.07,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(program);
       gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
       for(const [loc,size,offset] of [[locations.position,3,0],[locations.normal,3,12],[locations.color,4,24]]){gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,size,gl.FLOAT,false,40,offset);}
       gl.uniformMatrix4fv(locations.projection,false,projection);gl.uniformMatrix4fv(locations.view,false,view);gl.uniform3fv(locations.camera,camera);gl.uniform3f(locations.offset,0,0,0);gl.uniform1f(locations.time,now/1000);gl.drawArrays(gl.TRIANGLES,0,count);
       if(root.dataset.encounter3d!=='ready'&&gl.getError()!==gl.NO_ERROR)throw Error('WebGL rejected encounter geometry');
       // Project world-space labels; they are annotations, not remote action buttons.
       for(const {a,label} of markers){const dx=a.x-camera[0],dy=2.25-camera[1],dz=a.z-camera[2];
         const v=[view[0]*dx+view[4]*dy+view[8]*dz,view[1]*dx+view[5]*dy+view[9]*dz,view[2]*dx+view[6]*dy+view[10]*dz];
         const depth=-v[2],px=v[0]*projection[0]/depth,py=v[1]*projection[5]/depth;label.hidden=depth<.1||Math.abs(px)>.99||Math.abs(py)>.99;
         if(!label.hidden){label.style.left=`${(px+1)*50}%`;label.style.top=`${(1-py)*50}%`;}}
       root.dataset.encounter3d='ready';root.dataset.vertices=String(count);frame=requestAnimationFrame(render);
     }catch(e){fail(e);}
   }
   function show(n){
     node=n;busy=false;available=actionsFor(n,scenario);const d=n.diplomacy;root.dataset.obstacles=JSON.stringify(obstacles());
     if(n.departed&&!wasDeparted){camera=[0,1.65,3.5];yaw=0;pitch=0;}wasDeparted=!!n.departed;
     if(rescue){const r=n.rescue;objective.textContent=n.end?(n.end==='complete'?'Rescue completed':'Rescue failed'):'Recover both crew members and return to the shuttle';
       facts.textContent=`System ${n.system} · ${n.ticks} interaction ticks left · Oxygen ${r.air} · Life support ${r.powered?'online':'offline'} · Bulkhead ${r.bulkheadOpen?'open':'jammed'} · Recovered ${r.recovered.length}/2 · Fault ${r.fault??'unknown — diagnose'} · Power ${r.powerMode??'offline'} · Injury ${r.stabilized?'stable':r.health??'unknown'} · Spares ${r.spareParts??1} · Battery ${r.battery??1}`;
     }else if(composed){objective.textContent=n.end?(n.end==='complete'?'Objective achieved':'Objective not achieved'):scenario.objective;
       facts.textContent=`System ${n.system} · ${n.ticks} interaction ticks left · `+Object.entries(n.encounter).filter(([k])=>k!=='completed').map(([k,v])=>`${k}: ${v}`).join(' · ');
     }else{objective.textContent=n.end?(n.end==='complete'?'Alliance objective achieved':'Alliance objective not achieved'):(n.departed?'Observe the settlement from your shuttle':'Secure a voluntary alliance before the rival does');
     facts.textContent=`System ${n.system} · ${n.ticks} ticks · Ship fuel ${n.fuel} · Cargo ${d.cargo} · Settlement food ${d.food} · Population ${d.population} · Depot fuel ${d.stock} · Trust: Union ${d.trust}, rival ${d.rivalTrust} · Alliance: ${d.alignment===null?'unaligned':d.alignment===0?'Union':d.alignment===1?'rival':'other'}`;}
     feedback.textContent=n.message+(n.rivalPresent?' · Rival captain present':'');
     labels.replaceChildren();markers=available.map(a=>{const label=el('span',a.name);label.dataset.station=a.action;label.dataset.x=String(a.x);label.dataset.z=String(a.z);labels.append(label);return {a,label};});
     if(n.rivalPresent&&!n.departed){const label=el('span','Rival captain');label.className='rival';labels.append(label);markers.push({a:{x:2.4,z:-4.1},label});}
     geometry();updatePrompt();canvas.focus();
   }
   function dispose(){if(!alive)return;alive=false;cancelAnimationFrame(frame);canvas.removeEventListener('webglcontextlost',lost);gl.deleteBuffer(buffer);gl.deleteProgram(program);root.remove();}
   frame=requestAnimationFrame(render);
   return {show,dispose};
 }
 global.MainComputerEncounter3D=Object.freeze({create,actionsFor,stations,RANGE,STEP});
})(globalThis);
