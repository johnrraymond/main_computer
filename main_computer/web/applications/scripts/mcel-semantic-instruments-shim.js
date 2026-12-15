/* MCEL experimental semantic instruments: read-only, schema-bound presentation.
 * No application identifiers or game-law assumptions belong here. */
'use strict';
(function(global){
const NS='http://www.w3.org/2000/svg';
const ICONS={orbit:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M3 12h18 M12 3c-5 5-5 13 0 18 M12 3c5 5 5 13 0 18',fleet:'M12 2 21 20 12 16 3 20Z M12 8v8',research:'M9 3h6 M10 3v7L4 20h16l-6-10V3 M8 15h8',industry:'M3 21V10l6 4V8l6 4V4h5v17Z M7 17h1 M12 17h1 M17 17h1',shield:'M12 2 21 6v6c0 5-4 8-9 10-5-2-9-5-9-10V6Z M8 12l3 3 5-6',unrest:'M12 3 22 21H2Z M12 9v5 M12 17v1',energy:'M13 2 4 14h7l-1 8 10-12h-7Z'};
Object.assign(ICONS,{population:'M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M3 21v-4a6 6 0 0 1 12 0v4 M17 4a3 3 0 0 1 0 6 M17 13a5 5 0 0 1 4 5v3',ore:'M3 16 7 5 15 3 21 10 20 19 10 22Z M7 5l5 8 9-3 M12 13l-2 9',food:'M12 22V3 M12 8C4 8 3 4 3 3c6 0 9 2 9 5 M12 14c8 0 9-4 9-5-6 0-9 2-9 5 M12 20c-8 0-9-4-9-5 6 0 9 2 9 5',parts:'M9 3h6l1 4 4-1 2 5-3 3 1 4-5 3-3-3-4 3-5-3 1-4-3-3 2-5 4 1Z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',equipment:'M3 7 12 2 21 7v10l-9 5-9-5Z M3 7l9 5 9-5 M12 12v10 M7 5l9 5'});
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
 const observer=typeof ResizeObserver==='function'?new ResizeObserver(es=>es.forEach(e=>size(e.target))):null;observer?.observe(host);observer?.observe(wide);size(host);
 expand.onclick=()=>{if(rows===null)return;render(wideContent,rows,spec);dialog.showModal();size(wide);};close.onclick=()=>dialog.close();
 return Object.freeze({refresh(){try{rows=app.readState(state.id);render(panel,rows,spec);if(dialog.open){render(wideContent,rows,spec);size(wide);}size(host);}catch(e){panel.replaceChildren(el(doc,'p','mi-error',e.message));old.hidden=false;old.classList.remove('mi-fallback');throw e;}},dispose(){observer?.disconnect();if(dialog.open)dialog.close();host.remove();old.hidden=false;old.classList.remove('mi-fallback');}});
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
global.McelSemanticInstrumentsShim=Object.freeze({validate,render,mount,niceMax,spatialReadouts});
})(globalThis);
