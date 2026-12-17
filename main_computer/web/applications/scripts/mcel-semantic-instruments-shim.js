/* MCEL experimental semantic instruments: read-only, schema-bound presentation.
 * No application identifiers or game-law assumptions belong here. */
'use strict';
(function(global){
const NS='http://www.w3.org/2000/svg';
const ICONS={orbit:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M3 12h18 M12 3c-5 5-5 13 0 18 M12 3c5 5 5 13 0 18',fleet:'M12 2 21 20 12 16 3 20Z M12 8v8',research:'M9 3h6 M10 3v7L4 20h16l-6-10V3 M8 15h8',industry:'M3 21V10l6 4V8l6 4V4h5v17Z M7 17h1 M12 17h1 M17 17h1',shield:'M12 2 21 6v6c0 5-4 8-9 10-5-2-9-5-9-10V6Z M8 12l3 3 5-6',unrest:'M12 3 22 21H2Z M12 9v5 M12 17v1',energy:'M13 2 4 14h7l-1 8 10-12h-7Z'};
Object.assign(ICONS,{trustRejected:'M12 2 21 6v6c0 5-4 8-9 10-5-2-9-5-9-10V6Z M9 9l6 6 M15 9l-6 6',trustPending:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M12 7v5l4 2',trustUnknown:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M9 9a3 3 0 1 1 4 3c-1 1-1 2-1 3 M12 18h.01',population:'M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M3 21v-4a6 6 0 0 1 12 0v4 M17 4a3 3 0 0 1 0 6 M17 13a5 5 0 0 1 4 5v3',ore:'M3 16 7 5 15 3 21 10 20 19 10 22Z M7 5l5 8 9-3 M12 13l-2 9',food:'M12 22V3 M12 8C4 8 3 4 3 3c6 0 9 2 9 5 M12 14c8 0 9-4 9-5-6 0-9 2-9 5 M12 20c-8 0-9-4-9-5 6 0 9 2 9 5',parts:'M9 3h6l1 4 4-1 2 5-3 3 1 4-5 3-3-3-4 3-5-3 1-4-3-3 2-5 4 1Z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',equipment:'M3 7 12 2 21 7v10l-9 5-9-5Z M3 7l9 5 9-5 M12 12v10 M7 5l9 5'});
const assert=(ok,msg)=>{if(!ok)throw Error('MCEL_INSTRUMENT: '+msg);};
function validate(ir,spec){
 assert(spec?.schema==='mcel.semantic-instruments.v1','schema');
 const nodes=ir.surfaces.flatMap(s=>s.nodes||[]),node=nodes.find(n=>n.id===spec.collection);
 assert(node?.nodeKind==='collection'&&!node.selectionIntent,'read-only collection required');
 const state=ir.states.find(s=>s.id===node.state.ref),fields=state?.schema?.items?.fields;
 assert(state?.authority==='derived'&&state.schema.kind==='list'&&state.schema.items.kind==='record','typed derived records required');
 assert(spec.identity?.key===node.key&&state.schema.key===node.key,'identity key mismatch');
 for(const k of ['key','label','color'])assert(fields[spec.identity[k]]?.kind==='string','string identity '+k);
 assert(fields[spec.previous]?.kind==='boolean','previous flag');
 assert(Array.isArray(spec.metrics)&&spec.metrics.length>0,'metrics required');
 const seen=new Set();for(const m of spec.metrics){
  assert(!seen.has(m.field)&&fields[m.field]?.kind==='integer'&&fields[m.delta]?.kind==='integer'&&node.fields.includes(m.field),'numeric metric '+m.field);seen.add(m.field);
  assert(['count','magnitude','level','bounded'].includes(m.encoding),'encoding '+m.encoding);
  assert(Object.hasOwn(ICONS,m.symbol)&&typeof m.label==='string'&&typeof m.description==='string'&&typeof m.unit==='string','metric metadata');
  assert(m.encoding==='bounded'?Number.isInteger(m.domain)&&m.domain>0:m.domain==='shared','scale domain');
 }
 return {node,state};
}
function el(doc,tag,cls,text){const e=doc.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=String(text);return e;}
function icon(doc,symbol){const svg=doc.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('class','mi-icon');const path=doc.createElementNS(NS,'path');for(const [k,v] of Object.entries({d:ICONS[symbol],fill:'none',stroke:'currentColor','stroke-width':1.6,'stroke-linecap':'round','stroke-linejoin':'round'}))path.setAttribute(k,v);svg.append(path);return svg;}
function niceMax(v){if(v<=0)return 1;const p=10**Math.floor(Math.log10(v));return [1,2,5,10].map(n=>n*p).find(n=>n>=v)||v;}
function compare(rows,m,id){const ordered=[...rows].sort((a,b)=>b[m.field]-a[m.field]);if(ordered.length<2)return 'One observed entity';const high=ordered[0][m.field],low=ordered.at(-1)[m.field];if(high===low)return 'Equal across all entities';const leaders=ordered.filter(r=>r[m.field]===high).map(r=>r[id.label]);const ratio=low>0?` · ${Number((high/low).toFixed(2))}× lowest`:'';return `${leaders.join(', ')} ${leaders.length===1?'highest':'joint highest'} · spread ${high-low}${ratio}`;}
function render(host,rows,spec){
 const doc=host.ownerDocument;assert(Array.isArray(rows),'missing typed observation');const ids=new Set();
 for(const r of rows){const id=r[spec.identity.key];assert(typeof id==='string'&&!ids.has(id),'invalid record identity');ids.add(id);assert(typeof r[spec.identity.label]==='string'&&/^#[0-9a-f]{6}$/i.test(r[spec.identity.color]),'invalid identity presentation');assert(typeof r[spec.previous]==='boolean','previous unavailable');for(const m of spec.metrics){assert(Number.isSafeInteger(r[m.field])&&r[m.field]>=0&&Number.isSafeInteger(r[m.delta]),'invalid numeric observation '+m.field);if(m.encoding==='bounded')assert(r[m.field]<=m.domain,'bounded value '+m.field);}}
 const frag=doc.createDocumentFragment();const intro=el(doc,'div','mi-intro','Comparative instruments');intro.append(el(doc,'small','', 'Exact values · shared scales · Δ since previous event'));frag.append(intro);
 const grid=el(doc,'div','mi-grid');frag.append(grid);
 for(const m of spec.metrics){const max=m.domain==='shared'?niceMax(Math.max(0,...rows.map(r=>r[m.field]))):m.domain;const card=el(doc,'section','mi-card');card.dataset.instrument=m.field;card.dataset.encoding=m.encoding;card.dataset.scaleMax=String(max);card.setAttribute('aria-label',m.label);card.title=m.description;const head=el(doc,'header','mi-head');head.append(icon(doc,m.symbol),el(doc,'h3','',m.label));card.append(head);const desc=el(doc,'p','mi-description',m.description);card.append(desc);const scale=el(doc,'div','mi-scale',m.encoding==='level'?'Native level · no fixed ceiling':`0–${max} ${m.unit} · common scale`);card.append(scale);
 for(const r of rows){const value=r[m.field],delta=r[m.delta],line=el(doc,'div','mi-row');line.dataset.entity=r[spec.identity.key];line.dataset.value=String(value);line.dataset.delta=r[spec.previous]?String(delta):'';line.style.setProperty('--mi-entity',r[spec.identity.color]);const name=el(doc,'span','mi-name',r[spec.identity.label]);name.title=r[spec.identity.label];const exact=el(doc,'span','mi-value',value);exact.setAttribute('aria-label',`${value} ${m.unit}`);const change=el(doc,'span','mi-delta',r[spec.previous]?(delta>0?'+'+delta:String(delta)):'—');change.title=r[spec.previous]?'Change from previous committed event':'No previous event';change.dataset.changed=delta===0?'false':'true';const graphic=el(doc,'div','mi-graphic');graphic.setAttribute('aria-hidden','true');
 if(m.encoding==='count'&&max<=24){graphic.classList.add('mi-dots');graphic.style.setProperty('--mi-dots',String(max));for(let i=0;i<max;i++){const dot=el(doc,'i',i<value?'mi-filled':'');graphic.append(dot);}}
 else if(m.encoding==='level'&&max<=12){graphic.classList.add('mi-level');graphic.style.setProperty('--mi-dots',String(max));for(let i=0;i<max;i++)graphic.append(el(doc,'i',i<value?'mi-filled':''));}
 else {const bar=el(doc,'i','mi-bar');bar.style.width=`${100*value/max}%`;graphic.append(bar);if(m.encoding==='bounded'){graphic.classList.add('mi-bounded');graphic.style.setProperty('--mi-mid','50%');}}
 line.append(name,exact,change,graphic);card.append(line);}
 card.append(el(doc,'p','mi-comparison',rows.length?compare(rows,m,spec.identity):'No observations'));grid.append(card);}
 host.replaceChildren(frag);
}
function mount(root,ir,app,spec){const {node,state}=validate(ir,spec);const old=[...root.querySelectorAll('[data-collection]')].find(e=>e.dataset.collection===node.id);assert(old,'generated collection host missing');const doc=root.ownerDocument,host=el(doc,'div','mi-host'),panel=el(doc,'div','mi-content');host.dataset.mcelInstrumentCollection=node.id;old.after(host);old.hidden=true;old.classList.add('mi-fallback');
 const expand=el(doc,'button','mi-open','Expand instruments');expand.type='button';host.append(expand,panel);
 const dialog=el(doc,'dialog','mi-dialog');dialog.setAttribute('aria-label','Expanded comparative instruments');const dialogHead=el(doc,'header','mi-dialog-head');dialogHead.append(el(doc,'h2','','Full comparative readouts'));const close=el(doc,'button','mi-close','Close');close.type='button';dialogHead.append(close);const wide=el(doc,'div','mi-host mi-wide');const wideContent=el(doc,'div','mi-content');wide.append(wideContent);dialog.append(dialogHead,wide);host.append(dialog);
 let rows=null;function size(el){const width=el.getBoundingClientRect().width;if(width<=0)return;el.dataset.instrumentLayout=width>=660?'expanded':width>=390?'standard':'compact';}
 // Layout changes can alter the observed height. Apply them outside the delivery cycle.
 let pendingSize=null;
 const observer=typeof ResizeObserver==='function'?new ResizeObserver(()=>{
  if(pendingSize!==null)return;
  pendingSize=doc.defaultView.requestAnimationFrame(()=>{
   pendingSize=null;size(host);if(dialog.open)size(wide);
  });
 }):null;observer?.observe(host);observer?.observe(wide);size(host);
 expand.onclick=()=>{if(rows===null)return;render(wideContent,rows,spec);dialog.showModal();size(wide);};close.onclick=()=>dialog.close();
 return Object.freeze({refresh(){try{rows=app.readState(state.id);render(panel,rows,spec);if(dialog.open){render(wideContent,rows,spec);size(wide);}size(host);}catch(e){panel.replaceChildren(el(doc,'p','mi-error',e.message));old.hidden=false;old.classList.remove('mi-fallback');throw e;}},dispose(){observer?.disconnect();if(pendingSize!==null)doc.defaultView.cancelAnimationFrame(pendingSize);if(dialog.open)dialog.close();host.remove();old.hidden=false;old.classList.remove('mi-fallback');}});
}
// Compact spatial instruments: plain SVG glyphs and exact values, no visible containers.
// Placement uses only supplied anchors and occupied rectangles; it never moves an entity.
function spatialReadouts(svg,entities,metrics,occupied,bounds){
 const doc=svg.ownerDocument, make=(tag,attrs,text,parent=svg)=>{const e=doc.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(text!==undefined)e.textContent=text;parent.append(e);return e;};
 assert(Array.isArray(metrics)&&metrics.length>0,'spatial metric declaration');
 const fields=new Set();for(const m of metrics){assert(typeof m.field==='string'&&!fields.has(m.field)&&Object.hasOwn(ICONS,m.symbol)&&typeof m.label==='string'&&/^#[0-9a-f]{6}$/i.test(m.color),'spatial metric metadata');fields.add(m.field);}
 const used=[...occupied], layer=make('g',{'data-spatial-instruments':'true','pointer-events':'none','aria-hidden':'true'});
 const overlap=(a,b)=>Math.max(0,Math.min(a[0]+a[2],b[0]+b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[1]+a[3],b[1]+b[3])-Math.max(a[1],b[1]));
 for(const {id,x,y,r,values,fields:entityFields} of entities){
  const visibleMetrics=entityFields===undefined?metrics:metrics.filter(m=>entityFields.includes(m.field));if(!visibleMetrics.length)continue;
  for(const m of visibleMetrics)assert(Number.isSafeInteger(values[m.field])&&values[m.field]>=0,'spatial value '+m.field);
  // Search local free space without moving any native map elements. Prefer two rows.
  let best=null;const consider=(px,py,w,h,cols,cellWidths)=>{const b=[px,py,w,h],outside=Math.max(0,bounds[0]-px)+Math.max(0,bounds[1]-py)+Math.max(0,px+w-bounds[2])+Math.max(0,py+h-bounds[3]);const collisions=used.reduce((a,u)=>a+overlap(b,u),0);const dx=Math.max(px-x,0,x-px-w),dy=Math.max(py-y,0,y-py-h);const score=outside*100000+collisions*10000+Math.hypot(dx,dy)+Math.hypot(px+w/2-x,py+h/2-y)*.15+(cols===4?0:cols===2?5:20);if(!best||score<best.score)best={b,score,cols,cellWidths};};
  for(const cols of [4,2,8]){const rows=Math.ceil(visibleMetrics.length/cols),cellWidths=Array.from({length:cols},(_,c)=>Math.max(0,...visibleMetrics.filter((_,i)=>i%cols===c).map(m=>12+String(values[m.field]).length*5.6))+3),w=cellWidths.reduce((a,b)=>a+b,0),h=rows*12;
   for(let dy=-150;dy<=150;dy+=8)for(let dx=-170;dx<=170;dx+=8)consider(x+dx-w/2,y+dy-h/2,w,h,cols,cellWidths);
  }
  const {b,cols,cellWidths}=best;used.push(b);const cluster=make('g',{'data-system-readout':id,transform:`translate(${b[0]} ${b[1]})`},undefined,layer);
  // A short, subdued association line is part of the annotation, not a native route.
  const nx=Math.max(b[0],Math.min(x,b[0]+b[2])),ny=Math.max(b[1],Math.min(y,b[1]+b[3])),dx=nx-x,dy=ny-y,length=Math.hypot(dx,dy);
  if(length>r){const start=r-5;make('line',{x1:x+dx/length*start-b[0],y1:y+dy/length*start-b[1],x2:nx-b[0],y2:ny-b[1],stroke:'#7b91a5','stroke-width':.65,'stroke-opacity':.5,'data-readout-leader':id},undefined,cluster);}
  visibleMetrics.forEach((m,i)=>{const value=values[m.field],cx=cellWidths.slice(0,i%cols).reduce((a,b)=>a+b,0),cy=Math.floor(i/cols)*12;const pair=make('g',{'data-map-metric':m.field,'data-value':value,transform:`translate(${cx} ${cy})`},undefined,cluster);make('path',{d:ICONS[m.symbol],transform:'translate(0 1) scale(.375)',fill:'none',stroke:m.color,'stroke-width':2.6,'stroke-linecap':'round','stroke-linejoin':'round'},undefined,pair);make('text',{x:11,y:9,fill:'#e1edf7','font-size':9.5,'font-family':'inherit','font-weight':600,'paint-order':'stroke',stroke:'#0b1421','stroke-width':1.8,'stroke-linejoin':'round'},String(value),pair);});
 }
 return layer;
}
// Generic typed circumstances instruments: no application-specific decisions.
function mountCircumstances(root,ir,app,spec){
 assert(spec?.schema==='mcel.semantic-circumstances.v1','circumstances schema');
 const node=ir.surfaces.flatMap(s=>s.nodes||[]).find(n=>n.id===spec.collection);
 assert(node?.nodeKind==='collection'&&!node.selectionIntent,'read-only circumstances collection');
 const state=ir.states.find(s=>s.id===node.state.ref),fields=state?.schema?.items?.fields;
 assert(state?.authority==='derived'&&state.schema.kind==='list'&&state.schema.key===node.key&&node.key==='id','typed derived circumstances');
 for(const f of ['id','title','detail','value','kind','status','source','assurance','visibility','eligibility'])assert(fields[f]?.kind==='string','circumstance field '+f);
 for(const f of ['trustKnown','thresholdKnown','previousKnown'])assert(fields[f]?.kind==='boolean','circumstance presence '+f);
 for(const f of ['trust','threshold','previousTrust'])assert(['number','integer'].includes(fields[f]?.kind),'circumstance measure '+f);
 const ms=fields.metrics;assert(ms?.kind==='list'&&ms.items?.kind==='record','metric list');
 for(const f of ['id','label','unit'])assert(ms.items.fields[f]?.kind==='string','metric text '+f);
 for(const f of ['value','maximum'])assert(['number','integer'].includes(ms.items.fields[f]?.kind),'metric number '+f);
 const old=[...root.querySelectorAll('[data-collection]')].find(e=>e.dataset.collection===node.id);assert(old,'generated circumstances host missing');
 const doc=root.ownerDocument,host=el(doc,'section','mi-circumstances');host.dataset.mcelCircumstances=node.id;host.setAttribute('aria-label','Information circumstances');old.after(host);old.hidden=true;old.classList.add('mi-fallback');
 const conversation=spec.presentation==='conversation';if(conversation)host.dataset.presentation='conversation';
 const colors={unverified:'caution','later arithmetic review: match':'positive','later arithmetic review: mismatch':'negative',verified:'positive',valid:'positive',rejected:'negative',invalid:'negative',disputed:'negative',deferred:'pending',pending:'pending',advisory:'caution',unavailable:'neutral',abstained:'caution'};
 const trustTone=r=>!r.trustKnown?'neutral':r.status==='rejected'||r.status==='invalid'?'negative':r.thresholdKnown?(r.trust>=r.threshold?'positive':'caution'):'neutral';
 const statusTone=r=>colors[r.status.toLowerCase()]||'neutral';
 const toneIcon=tone=>({positive:'shield',negative:'trustRejected',caution:'unrest',pending:'trustPending',neutral:'trustUnknown'})[tone];
 function trustMark(r){const tone=trustTone(r),label=el(doc,'span','mi-chat-trust');label.dataset.tone=tone;label.append(icon(doc,toneIcon(tone)),el(doc,'span','',r.trustKnown?`Trust: ${fmt(r.trust)}%`:'Trust: not estimated'));return label;}
 function deltaMark(r){const delta=r.trust-r.previousTrust,change=el(doc,'span','mi-circ-delta',`${delta>0?'+':''}${fmt(delta)} pp`);change.dataset.direction=delta<0?'down':delta>0?'up':'flat';return change;}
 function messageTrust(parent,r){const header=el(doc,'div','mi-chat-assurance');header.append(trustMark(r));if(r.trustKnown&&r.previousKnown)header.append(deltaMark(r));parent.append(header);if(r.trustKnown){bar(parent,r.trust,100,'%','Current trust',r.thresholdKnown?r.threshold:undefined,trustTone(r));if(r.thresholdKnown)parent.append(el(doc,'small','',`Display threshold: ${fmt(r.threshold)}% · ${r.trust>=r.threshold?'at/above':'below'}`));}}
 const names={query:'Requests',result:'Returned information',decision:'Assessment and eligibility',assessment:'Checker and policy signals',evidence:'Scoped evidence',authorization:'User authorization',cost:'Resource accounting',context:'Observation context'};
 const order=['context','query','result','decision','assessment','evidence','authorization','cost'];
 const percentage=v=>Number.isFinite(v)&&v>=0&&v<=100;
 const fmt=v=>Number(v.toFixed(4)).toString();
 function bar(parent,v,max,unit,label,threshold,tone){assert(Number.isFinite(v)&&Number.isFinite(max)&&max>0&&v>=0&&v<=max,'metric bounds');const line=el(doc,'div','mi-circ-metric');line.append(el(doc,'span','',label),el(doc,'strong','',fmt(v)+unit));const track=el(doc,'div','mi-circ-track');track.setAttribute('role','meter');track.setAttribute('aria-label',label);track.setAttribute('aria-valuemin','0');track.setAttribute('aria-valuemax',String(max));track.setAttribute('aria-valuenow',String(v));const fill=el(doc,'i','mi-circ-fill');if(tone)fill.dataset.tone=tone;fill.style.width=`${v/max*100}%`;track.append(fill);if(threshold!==undefined){const marker=el(doc,'i','mi-circ-threshold');marker.style.left=`${threshold/max*100}%`;track.append(marker);}line.append(track);parent.append(line);}
 function participantProfile(card,r){
  const section=el(doc,'section','mi-participant-profile');section.setAttribute('aria-label','Bucketed participant profile');
  const facts=el(doc,'div','mi-participant-facts');const fields=new Map();
  for(const f of r.profile){assert(typeof f.id==='string'&&!fields.has(f.id)&&typeof f.label==='string'&&typeof f.value==='string','profile observation');fields.set(f.id,f);}
  const definitions={completed:['Completed','Returned responses, irrespective of correctness.'],failed:['Execution failures','Requests without a successful execution report; not evidence of dishonesty.'],truncated:['Truncated','Incomplete responses; reported truncation is an operational reliability issue.'],timeouts:['Timeouts','Requests that exceeded their execution time allowance.'],matches:['Verified matches','Historical synthetic reference matches, not verification of this answer.'],outstanding:['Unverified','Returned responses awaiting independent checks.'],balance:['Credit balance','Bucketed available credit balance; not proof of correctness.'],eligibility:['Hub eligibility','Eligible in the initial offline fixture population only; not live Hub admission or proof of correctness.'],age:['Participant age','Age is not established by this fixture.'],recency:['Last verification','Verification recency is not established by this fixture.']};
  const used=new Set();
  function fact(id, fallback){const f=fields.get(id);const [label,meaning]=definitions[id]||[f?.label||id,''];const value=f?.value||fallback||'Unknown';used.add(id);const cell=el(doc,'div','mi-participant-fact');cell.dataset.profileField=id;const dt=el(doc,'dt','',label);dt.title=meaning;const info=el(doc,'span','mi-profile-info',' ⓘ');info.setAttribute('aria-hidden','true');dt.append(info);const dd=el(doc,'dd','',value);dd.title=meaning;if(id==='matches'&&value!=='Unknown'&&value!=='0')dd.dataset.tone='positive';if(['failed','truncated','timeouts'].includes(id)&&!['Unknown','0'].includes(value))dd.dataset.tone='caution';cell.append(dt,dd);return cell;}
  function group(title,ids){const g=el(doc,'section','mi-profile-group');g.append(el(doc,'h4','',title));const list=el(doc,'dl','mi-profile-grid');for(const id of ids)list.append(fact(id));g.append(list);facts.append(g);}
  group('Operational reliability',['completed','failed']);
  group('Economic standing & eligibility',['balance','eligibility']);
  group('Trustworthiness · evidence',['matches','outstanding']);
  const extra=el(doc,'details','mi-profile-more');extra.append(el(doc,'summary','','Additional statistics'));const extraList=el(doc,'dl','mi-profile-grid');for(const id of ['truncated','timeouts','age','recency',...fields.keys()].filter(id=>!['mismatches','rate','verified'].includes(id)))if(!used.has(id))extraList.append(fact(id));extra.append(extraList);facts.append(extra);
  const estimates=el(doc,'section','mi-participant-estimates');estimates.setAttribute('aria-label','Approximate wallet proxies');estimates.append(el(doc,'h4','','Wallet proxies'));
  const bars=el(doc,'div','mi-participant-bars');
  for(const [id,short] of [['conservative','Cons.'],['moderate','Mod.'],['permissive','Perm.']]){
   const m=r.metrics.find(m=>m.id===id),label=id[0].toUpperCase()+id.slice(1)+' wallet proxy';
   const item=el(doc,'div','mi-participant-bar');item.title=label+' · uncalibrated proxy';
   item.append(el(doc,'strong','',m?'~'+fmt(m.value)+'%':'—'));
   const track=el(doc,'div','mi-participant-track');
   if(m){assert(m.maximum===100&&percentage(m.value)&&m.unit==='%','proxy measurement');track.setAttribute('role','meter');track.setAttribute('aria-label',label);track.setAttribute('aria-valuemin','0');track.setAttribute('aria-valuemax','100');track.setAttribute('aria-valuenow',String(m.value));track.setAttribute('aria-valuetext','Approximately '+fmt(m.value)+' percent');const fill=el(doc,'i','mi-participant-fill');fill.style.height=m.value+'%';track.append(fill);}
   else{track.setAttribute('role','img');track.setAttribute('aria-label',label+': unknown');track.classList.add('mi-participant-unknown');}
   item.append(track,el(doc,'small','',short));bars.append(item);
  }
  estimates.append(bars);section.append(facts,estimates);card.append(section);
 }
 function renderRows(rows){
  assert(Array.isArray(rows),'circumstances state');const fragment=doc.createDocumentFragment();const grouped=new Map();
  const ids=new Set();for(const r of rows){assert(typeof r.id==='string'&&!ids.has(r.id),'circumstance identity');ids.add(r.id);for(const f of ['title','detail','value','kind','status','source','assurance','visibility','eligibility'])assert(typeof r[f]==='string','circumstance '+f);for(const [flag,key] of [['trustKnown','trust'],['thresholdKnown','threshold'],['previousKnown','previousTrust']])assert(typeof r[flag]==='boolean'&&(!r[flag]||percentage(r[key])),'circumstance trust '+key);assert(Array.isArray(r.metrics),'metric observations');if(!grouped.has(r.kind))grouped.set(r.kind,[]);grouped.get(r.kind).push(r);}
  if(!rows.length){fragment.append(el(doc,'p','mi-circ-empty','No committed information yet.'));return fragment;}
  for(const kind of [...new Set([...order,...grouped.keys()])]){const records=grouped.get(kind);if(!records)continue;const group=el(doc,'section','mi-circ-group');group.dataset.informationKind=kind;group.append(el(doc,'h3','',names[kind]||kind));
   for(const r of records){const card=el(doc,'article','mi-circ-card');card.dataset.informationId=r.id;card.dataset.trustKnown=String(r.trustKnown);if(kind==='result'||kind==='prior-result')card.dataset.trustTone=trustTone(r);const head=el(doc,'header','mi-circ-head');head.append(el(doc,'strong','',r.title));if(r.status){const status=el(doc,'span','mi-circ-status',r.status);status.dataset.tone=statusTone(r);status.prepend(icon(doc,toneIcon(statusTone(r))));head.append(status);}card.append(head);if(r.source)card.append(el(doc,'p','mi-circ-source',(r.profile?.length||r.metrics.some(m=>m.label.endsWith(' wallet proxy')))?r.source.split(' · ')[0]:r.source));if(r.detail)card.append(el(doc,'p','mi-circ-detail',r.detail));if(r.value)card.append(el(doc,'p','mi-circ-value',r.value));
    if(kind==='result'||kind==='prior-result'||kind==='assessment'||r.trustKnown){const trust=el(doc,'section','mi-circ-trust');if(r.trustKnown){trust.append(trustMark(r));bar(trust,r.trust,100,'%','Current trust',r.thresholdKnown?r.threshold:undefined,trustTone(r));if(r.thresholdKnown)trust.append(el(doc,'small','',`Threshold: ${fmt(r.threshold)}%`));if(r.previousKnown){trust.append(deltaMark(r));}}else trust.append(el(doc,'p','mi-circ-unknown',(r.profile?.length||r.metrics.some(m=>m.label.endsWith(' wallet proxy')))?'Correctness trust: unknown':'Trust: not estimated'));card.append(trust);}
    if(r.profile?.length){participantProfile(card,r);}else if(r.metrics.length){const metrics=el(doc,'section','mi-circ-metrics');metrics.setAttribute('aria-label','Reported measurements');const keys=new Set();for(const m of r.metrics){assert(typeof m.id==='string'&&!keys.has(m.id)&&typeof m.label==='string'&&typeof m.unit==='string','metric identity');keys.add(m.id);bar(metrics,m.value,m.maximum,m.unit,m.label);}card.append(metrics);}
    for(const [key,label] of [['assurance','Assurance'],['visibility','Visibility'],['eligibility','Eligibility']])if(r[key]){const p=el(doc,'p','mi-circ-fact');p.append(el(doc,'strong','',label+': '),doc.createTextNode(r[key]));card.append(p);}
    group.append(card);}
   fragment.append(group);}
  return fragment;
 }
 // Conversation is a presentation of the same typed, committed collection.
 // Checkpoint replies preserve their own circumstances throughout the thread.
 function readableRequest(r){if(r.title!=='Historical query')return null;try{const q=JSON.parse(r.detail);if(q.operation==='add'&&Object.keys(q).length===2&&Array.isArray(q.operands)&&q.operands.length===2&&q.operands.every(n=>Number.isInteger(n)&&n>=0&&n<100))return 'Calculate '+q.operands.join(' + ');}catch(_){}return null;}
 function renderConversation(rows){
  if(!rows.some(r=>r.kind==='query'))return renderRows(rows);
  const fragment=doc.createDocumentFragment(),thread=el(doc,'section','mi-chat-thread');
  thread.setAttribute('aria-label','Recorded conversation');
  const compactAgent=root.getAttribute('data-mcel-semantic-operational')==='byzantine-agent';
  const context=rows.filter(r=>r.kind==='context');
  const meta=el(doc,'details','mi-chat-context');meta.append(el(doc,'summary','','Observation context and position'),renderRows(context));if(!compactAgent)thread.append(meta);
  const previous=rows.filter(r=>r.kind==='prior-query'||r.kind==='prior-result');
  if(previous.length)thread.append(el(doc,'p','mi-chat-note','Recent exchanges in this run · use replay controls to inspect earlier events.'));
  const campaign=rows.find(r=>r.id==='campaign')?.detail||'';
  const position=rows.find(r=>r.id==='position');
  const step=position?Number(position.value.split(' ')[0])-1:-1;
  for(const r of [...previous,...rows.filter(r=>r.kind==='query'||r.kind==='result')]){
   const prior=r.kind.startsWith('prior-'),request=r.kind.endsWith('query');
   const message=el(doc,'article','mi-chat-message');message.dataset.messageRole=request?'request':'response';message.dataset.messageId=r.id;if(!request)message.dataset.trustTone=trustTone(r);
   // The selected row's public ID changes when it becomes historical. Use the
   // recorded run/event identity for presentation continuity, never a wallet ID.
   if(compactAgent&&position&&step>=0)message.dataset.messageKey=campaign+'|'+(prior?r.id:`history-${position.detail}-${step}-${r.id}`);
   if(!prior)message.dataset.selectedMessage='true';
   message.append(el(doc,'div','mi-chat-role',request?'Recorded request':'Worker response'+(r.responseStep>0?' #'+r.responseStep:'')));
   if(prior&&(request||!r.profile?.length)){const bubble=el(doc,'div','mi-chat-bubble');bubble.append(el(doc,'p','mi-chat-text',request?(readableRequest(r)||r.detail):r.detail));if(r.status){const status=el(doc,'small','mi-chat-status',r.status);status.dataset.tone=statusTone(r);bubble.append(status);}if(!request){if(r.profile?.length)bubble.append(el(doc,'small','','Correctness trust: unknown'));else messageTrust(bubble,r);if(r.source)bubble.append(el(doc,'small','',r.source));}message.append(bubble);}
   else {
    message.append(renderRows([r]));
    if(compactAgent){
     const card=message.querySelector('.mi-circ-card');const facts=[...card.querySelectorAll(request?'.mi-circ-source,.mi-circ-value,.mi-circ-fact':'.mi-circ-value,.mi-circ-fact')];
     if(request&&readableRequest(r)){const detail=card.querySelector('.mi-circ-detail');facts.push(el(doc,'p','mi-circ-fact','Recorded request: '+r.detail));detail.textContent=readableRequest(r);detail.classList.add('mi-primary-query');}
     if(!request&&r.profile?.length){const source=card.querySelector('.mi-circ-source'),answer=card.querySelector('.mi-circ-detail');if(source){facts.push(source);const label=el(doc,'p','mi-participant-id','Ring 3 · Worker identity withheld');card.querySelector('.mi-circ-head').after(label);}if(answer){answer.classList.add('mi-primary-answer');const caption=el(doc,'p','mi-answer-caption','Returned answer');answer.before(caption);}}
     if(facts.length){const provenance=el(doc,'details','mi-chat-provenance');provenance.append(el(doc,'summary','','Provenance and limits'),...facts);card.append(provenance);}
    }
   }
   if(!request&&r.responseStep>0&&r.profile?.length){
    const card=message.querySelector('.mi-circ-card');const actions=el(doc,'div','mi-response-actions');
    const canAccept=!prior&&!r.acceptance&&typeof spec.onResponseAccept==='function'&&spec.canAcceptResponse?.(r.responseStep,campaign);
    if(!canAccept){const accepted=el(doc,'span','mi-response-acceptance',r.acceptance?'Accepted: '+r.acceptance+(r.reviewStatus?'':' · verification outstanding'):'Acceptance not recorded');actions.append(accepted);}
    const buttons=el(doc,'div','mi-response-buttons');buttons.setAttribute('role','group');buttons.setAttribute('aria-label','Response actions');actions.append(buttons);
    if(r.reviewStatus){const notice=el(doc,'p','mi-chat-review');notice.append(el(doc,'strong','','Verification: '+r.reviewStatus+' · '),doc.createTextNode(r.reviewDetail));card.append(notice);}
    if(r.canReportSuspicion&&typeof spec.onResponseSuspicion==='function'){
     const flag=el(doc,'button','mi-response-verify mi-response-suspicion','⚑ Suspicious');flag.type='button';flag.disabled=r.responseSuspicious;flag.title='Report this transaction for monitoring — free of charge';
     flag.onclick=async()=>{if(flag.disabled)return;flag.disabled=true;try{await spec.onResponseSuspicion(r.responseStep,'response',campaign);}finally{if(flag.isConnected)flag.disabled=r.responseSuspicious;}};buttons.append(flag);
    }
    if(r.responseSuspicious)card.append(el(doc,'p','mi-suspicion-status','⚑ Transaction reported for monitoring'));
    const button=el(doc,'button','mi-response-verify','Verify');button.type='button';button.disabled=!r.canVerify||typeof spec.onResponseVerify!=='function';button.title=r.reviewStatus?'Verification already recorded':'Choose a verification method';button.onclick=()=>openVerification(r,campaign,button);buttons.append(button);
    if(canAccept){for(const [decision,label] of [['manual','Manual'],['provisional','Provisional']]){
     const accept=el(doc,'button','mi-response-accept',label);accept.type='button';accept.dataset.acceptance=decision;
     accept.onclick=()=>{if(!spec.canAcceptResponse?.(r.responseStep,campaign))return;for(const b of buttons.querySelectorAll('.mi-response-accept'))b.disabled=true;spec.onResponseAccept(r.responseStep,campaign,decision);};buttons.append(accept);
    }}card.append(actions);
   }
   thread.append(message);
  }
  const supporting=rows.filter(r=>!['context','query','result','prior-query','prior-result'].includes(r.kind));
  if(supporting.length){const details=el(doc,'details','mi-chat-evidence');details.dataset.messageEvidence='';details.append(el(doc,'summary','','Assessment, verification evidence and authorization'),renderRows(supporting));thread.append(details);}
  if(compactAgent)thread.append(meta);
  fragment.append(thread);return fragment;
 }
 // The chooser is presentation only; the typed capability validates the method and response index.
 const verificationDialog=el(doc,'dialog','mi-dialog mi-verification-dialog');verificationDialog.setAttribute('aria-label','Choose verification method');host.append(verificationDialog);
 function openVerification(r,campaign,trigger){
  verificationDialog.replaceChildren();const header=el(doc,'header','mi-dialog-head');const close=el(doc,'button','mi-close','Cancel');close.type='button';close.onclick=()=>verificationDialog.close();header.append(el(doc,'h2','','Verify response #'+r.responseStep),close);verificationDialog.append(header);
  const choices=el(doc,'div','mi-verification-choices');verificationDialog.append(choices);
  const cards=[];let submitted=false;
  function selectMethod(selected){
   for(const item of cards){const active=item.method===selected;item.card.dataset.selected=String(active);item.button.setAttribute('aria-expanded',String(active));item.summary.hidden=!active&&selected!==null;item.body.hidden=!active;}
  }
  for(const [method,label,detail] of [['ring0','Ring 0 verification',spec.ring0Available?'Enrolled live lab Ring 0 Worker':'Start the Agent smoke with --ring0-worker'],['local','Local verification','Independent local arithmetic comparison']]){
   const card=el(doc,'div','mi-verification-card');const b=el(doc,'button','mi-verification-method',label);b.type='button';b.disabled=method==='ring0'&&!spec.ring0Available;b.setAttribute('aria-expanded','false');
   const summary=el(doc,'small','mi-verification-summary',detail);b.append(summary);card.append(b);
   const body=el(doc,'div','mi-verification-detail');body.hidden=true;
   const price=typeof spec.ring0Price==='string'&&spec.ring0Price.length?spec.ring0Price:null;
   if(method==='ring0'){
    body.append(el(doc,'p','','Send a paid verification request to the enrolled Ring 0 Worker through the Hub.'),el(doc,'p','mi-verification-price',price===null?'Verification price unavailable':'Verification price: '+price+' credits'),el(doc,'p','mi-verification-warning','The completed verification charge is nonrefundable, even if it reveals an incorrect response.'),el(doc,'p','','Planned policy: a confirmed bad actor may trigger an original-request refund and possible bounty. Refunds, confiscation and bounties are not implemented in this lab.'));
   }else body.append(el(doc,'p','','Independently reproduce the arithmetic answer on this machine. No Hub request or Hub charge.'));
   const proceed=el(doc,'button','mi-verification-proceed',method==='ring0'?'Proceed with Ring 0 verification':'Proceed with local verification');proceed.type='button';proceed.disabled=method==='ring0'&&(!spec.ring0Available||price===null);
   proceed.onclick=async()=>{if(submitted||proceed.disabled||body.hidden||!verificationDialog.open||!trigger.isConnected||trigger.disabled)return;submitted=true;proceed.disabled=true;trigger.disabled=true;verificationDialog.close();try{await spec.onResponseVerify(r.responseStep,method,campaign);}finally{if(trigger.isConnected)trigger.disabled=!r.canVerify;}};
   body.append(proceed);card.append(body);choices.append(card);cards.push({method,card,button:b,summary,body});b.onclick=()=>{if(!submitted&&!b.disabled)selectMethod(method);};
  }
  selectMethod(null);
  const unsupported=el(doc,'details','mi-verification-unsupported');unsupported.append(el(doc,'summary','','Unsupported'));
  for(const label of ['Ring 1 verification','Ring 2 verification']){const b=el(doc,'button','mi-verification-method',label);b.type='button';b.disabled=true;unsupported.append(b);}verificationDialog.append(unsupported);verificationDialog.showModal();
 }
 const panel=el(doc,'div','mi-circ-panel'), expand=el(doc,'button','mi-open','Expand information instruments');expand.type='button';
 const dialog=el(doc,'dialog','mi-dialog');dialog.setAttribute('aria-label','Expanded information circumstances');const header=el(doc,'header','mi-dialog-head'),close=el(doc,'button','mi-close','Close');close.type='button';header.append(el(doc,'h2','','Information circumstances'),close);const wide=el(doc,'div','mi-circ-wide');dialog.append(header,wide);host.append(expand,panel,dialog);
 let previous=null,current=[],scrollFrame=0,followingTail=false,fadeStarts=new Map();
 const nearBottom=()=>panel.scrollHeight-panel.scrollTop-panel.clientHeight<=64;
 const reducedMotion=()=>doc.defaultView.matchMedia('(prefers-reduced-motion: reduce)').matches;
 const cancelTail=()=>{if(scrollFrame)doc.defaultView.cancelAnimationFrame(scrollFrame);scrollFrame=0;followingTail=false;};
 const interruptKeys=e=>{if(['ArrowUp','ArrowDown','PageUp','PageDown','Home','End',' '].includes(e.key))cancelTail();};
 // Explicit user scrolling takes precedence over an in-progress animation.
 for(const type of ['wheel','touchstart','pointerdown'])panel.addEventListener(type,cancelTail,{passive:true});
 panel.addEventListener('keydown',interruptKeys);
 function followTail(){
  cancelTail();const from=panel.scrollTop;
  if(reducedMotion()){panel.scrollTop=panel.scrollHeight;return;}
  if(nearBottom()&&panel.scrollHeight-panel.clientHeight-from<=1)return;
  followingTail=true;let start;
  function frame(now){
   if(!followingTail)return;if(start===undefined)start=now;
   const progress=Math.min(1,(now-start)/2500),ease=1-Math.pow(1-progress,3);
   panel.scrollTop=from+(Math.max(0,panel.scrollHeight-panel.clientHeight)-from)*ease;
   if(progress<1)scrollFrame=doc.defaultView.requestAnimationFrame(frame);else{scrollFrame=0;followingTail=false;}
  }
  scrollFrame=doc.defaultView.requestAnimationFrame(frame);
 }
 function refresh(){try{
 const rows=app.readState(state.id);const frontier=rows.find(r=>r.kind==='result'&&r.responseStep>0);const canAccept=Boolean(frontier&&spec.canAcceptResponse?.(frontier.responseStep,rows.find(r=>r.id==='campaign')?.detail||''));const fingerprint=JSON.stringify([rows,canAccept]);if(fingerprint===previous)return;
 const pinned=nearBottom()||followingTail,scrollBefore=panel.scrollTop,wasOpen=panel.querySelector('[data-message-evidence]')?.open;
 const contextOpen=panel.querySelector('.mi-chat-context')?.open;
 const compactAgent=conversation&&root.getAttribute('data-mcel-semantic-operational')==='byzantine-agent';
 const previousMessages=compactAgent?[...panel.querySelectorAll('[data-message-key]')]:[];
 const oldKeys=new Set(previousMessages.map(m=>m.dataset.messageKey));
 const panelTop=panel.getBoundingClientRect().top;
 const anchor=!pinned&&previousMessages.find(m=>m.getBoundingClientRect().bottom>panelTop);
 const anchorOffset=anchor?anchor.getBoundingClientRect().top-panelTop:0;
 const campaignId=rs=>rs.find(r=>r.id==='campaign')?.detail;
 const cursor=rs=>{const p=rs.find(r=>r.id==='position');return p?Number(p.detail.slice(1))*100000+Number(p.value.split(' ')[0]):-1;};
 const sameCampaign=campaignId(current)===campaignId(rows);
 const appended=compactAgent&&cursor(rows)>=0&&(!sameCampaign||cursor(rows)>cursor(current));
 if(compactAgent&&!sameCampaign){cancelTail();fadeStarts.clear();}
 // Restore expanded details by recorded message identity rather than transient row ID.
 const detailKey=(d,i)=>`${d.closest('[data-message-key]')?.dataset.messageKey||d.closest('[data-message-id]')?.dataset.messageId}|${d.classList.contains('mi-profile-more')?'statistics':'provenance'}`;
 const openDetails=compactAgent?new Set([...panel.querySelectorAll('.mi-chat-provenance[open],.mi-profile-more[open]')].map(detailKey)):new Set();
 panel.replaceChildren(conversation?renderConversation(rows):renderRows(rows));
 if(wasOpen&&panel.querySelector('[data-message-evidence]'))panel.querySelector('[data-message-evidence]').open=true;
 if(contextOpen&&panel.querySelector('.mi-chat-context'))panel.querySelector('.mi-chat-context').open=true;
 if(compactAgent){
  for(const d of panel.querySelectorAll('.mi-chat-provenance,.mi-profile-more'))if(openDetails.has(detailKey(d)))d.open=true;
  const messages=[...panel.querySelectorAll('[data-message-key]')],now=doc.defaultView.performance.now();
  for(const [key,time] of fadeStarts)if(now-time>=650)fadeStarts.delete(key);
  for(const message of messages){const key=message.dataset.messageKey;
   if(appended&&!oldKeys.has(key))fadeStarts.set(key,now);
   if(fadeStarts.has(key)&&!reducedMotion()){message.classList.add('mi-chat-arriving');message.style.animationDelay=`-${Math.max(0,now-fadeStarts.get(key))}ms`;}
  }
  // Restore the previous location before animating. Never jump to the newest
  // request, and keep a reader's visible historical message anchored on redraw.
  panel.scrollTop=scrollBefore;
  if(!pinned&&anchor&&sameCampaign){const replacement=messages.find(m=>m.dataset.messageKey===anchor.dataset.messageKey);if(replacement)panel.scrollTop+=replacement.getBoundingClientRect().top-panel.getBoundingClientRect().top-anchorOffset;}
  if(appended&&(pinned||!sameCampaign))followTail();
  else if(!sameCampaign||cursor(rows)<cursor(current))cancelTail();
 }else if(conversation)panel.scrollTop=pinned?panel.scrollHeight:scrollBefore;
 current=rows;previous=fingerprint;expand.disabled=!rows.length;if(dialog.open)wide.replaceChildren(renderRows(rows));old.hidden=true;old.classList.add('mi-fallback');
 }catch(e){cancelTail();fadeStarts.clear();previous=null;current=[];expand.disabled=true;if(dialog.open)dialog.close();panel.replaceChildren(el(doc,'p','mi-error','Instrument unavailable: '+e.message));old.hidden=false;old.classList.remove('mi-fallback');}}
 expand.onclick=()=>{if(!current.length)return;wide.replaceChildren(renderRows(current));dialog.showModal();};close.onclick=()=>dialog.close();
 // Refresh on settled canonical operations even if a changed field is not
 // present in the fallback collection's visible columns.
 const settled=e=>{if(e.detail?.phase==='settled')refresh();};root.addEventListener('mcel:parity-operation',settled);
 const observer=new MutationObserver(refresh);observer.observe(old,{childList:true,subtree:true,characterData:true});refresh();
 return Object.freeze({refresh,dispose(){cancelTail();fadeStarts.clear();observer.disconnect();root.removeEventListener('mcel:parity-operation',settled);if(dialog.open)dialog.close();host.remove();old.hidden=false;old.classList.remove('mi-fallback');}});
}

global.McelSemanticInstrumentsShim=Object.freeze({validate,render,mount,niceMax,spatialReadouts,mountCircumstances});
})(globalThis);
