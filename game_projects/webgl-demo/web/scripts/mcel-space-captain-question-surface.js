/* Question surface experiment: reuses the generated MCEL workarea, native map and instruments.
 * No simulation or legal-action logic in the browser. */
'use strict';
window.__scQuestionReady=window.__scReady.then(async()=>{
 // Observation only: bounded counters drained by the functional browser driver.
 let perfRows=Object.create(null);
 function perfRecord(name,start){const ms=performance.now()-start;const row=perfRows[name]||(perfRows[name]={count:0,ms:0,maxMs:0});row.count++;row.ms+=ms;row.maxMs=Math.max(row.maxMs,ms);}
 function perfMeasure(name,fn){const start=performance.now();try{return fn();}finally{perfRecord(name,start);}}
 window.__scPerfDrain=()=>{const rows=perfRows;perfRows=Object.create(null);return rows;};
 const {visual,app}=window.__scApp, map=document.querySelector('.sc-map');
 if(!map||!visual.replaceFrames||!visual.atLatest)throw Error('Existing MCEL map contract missing');
 const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
 const button=(text,fn,cls)=>{const b=el('button',text,cls);b.type='button';b.onclick=fn;return b;};
 // The generated workspace and tools zones retain their outer placement authority.
 // Follow Code Editor's owned-primary-surface pattern: the workspace owns a
 // navigation track and a protected primary track; evidence has its own rail.
 // This is a local experimental layout contract, not a compiler extension.
 const root=map.closest('[data-mcel-workspace-layout]'), workspace=map.closest('[data-mcel-zone="workspace"]'), tools=root?.querySelector('[data-mcel-zone="tools"]');
 const tabs=tools?.querySelector('[data-mcel-tool-tabs]');
 const appNav=root?.querySelector('[data-mcel-zone="navigator"] [data-mcel-region="interface-region:space-captain.navigation"]');
 const modeButtons=appNav?.querySelectorAll('[data-intent="intent:switch-application-view"][data-value]');
 if(modeButtons?.length!==2||!app.readState)throw Error('Generated application navigation contract missing');
 if(!root||!workspace||!tools||!tabs||!map.querySelector('.sc-map-stage'))throw Error('Generated MCEL workarea/tool contract missing');
 const info=[];
 for(const key of ['inspection','civilizations','activity']){
  const region=tools.querySelector('[data-mcel-region="interface-region:space-captain.'+key+'"]');
  const host=region?.closest('[data-mcel-tool-panel]');const tab=host&&Array.from(tabs.querySelectorAll('[aria-controls]')).find(b=>b.getAttribute('aria-controls')===host.id);
  if(!region||!host||!tab)throw Error('Generated intelligence region missing: '+key);
  info.push({key:'info:'+key,title:tab.textContent.trim(),host});
 }
 const mapRegion=map.closest('[data-mcel-region="interface-region:space-captain.galaxy"]');
 if(!mapRegion||mapRegion.parentElement!==workspace)throw Error('Generated primary region ownership differs');
 const activity=info.find(x=>x.key==='info:activity');
 if(new Set(info.map(x=>x.host)).size!==3)throw Error('Generated intelligence panels are not distinct');
 const style=el('style');style.textContent=`.sc-questions{padding:10px;background:#132433;color:#e6f0f5;border:1px solid #426078;border-radius:9px;min-width:0;margin:0 0 12px}.sc-questions h2,.sc-questions h3,.sc-questions p{margin:4px 0 9px}.sc-qbar{display:flex;flex-wrap:wrap;align-items:center;gap:7px;margin:7px 0}.sc-questions button,.sc-questions select{font:inherit;color:#e8f4f9;background:#233e51;border:1px solid #55778e;border-radius:6px;padding:7px 10px;cursor:pointer;max-width:100%}.sc-questions button:disabled{opacity:.45;cursor:default}.sc-questions button[aria-pressed=true]{outline:2px solid #e3b56c;background:#344b57}.sc-questions .sc-primary{background:#2d6461;border-color:#7bcbbe;font-weight:700}.sc-qgrid{display:grid;grid-template-columns:minmax(0,1fr);gap:8px}.sc-qcard-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.sc-qcard[data-recommended=true]{border-color:#e3b56c;background:#203747}.sc-qrecommend{font-size:12px;color:#f0c37c;font-weight:700}.sc-qcard h3{font-size:16px;line-height:1.35}.sc-qchoice{font-size:14px;color:#e6f0f5;overflow-wrap:anywhere}.sc-qcard .sc-primary{max-width:100%;white-space:normal;text-align:left}.sc-qcard{padding:9px;border:1px solid #435f73;background:#182d3d;border-radius:7px;min-width:0}.sc-qcard select{width:100%;min-width:0}.sc-qcard button{margin-top:7px}.sc-qmuted{font-size:12px;color:#b8cbd8;overflow-wrap:anywhere}.sc-qnew{color:#f0c37c;font-size:12px}.sc-qstat{font-size:13px;color:#cfe0eb}.sc-qwarning{color:#ffd28a}.sc-questions [role=status]{min-height:1em}.sc-qagenda{display:flex;flex-wrap:wrap;gap:5px;font-size:12px;color:#b9d1df}.sc-qagenda span{padding:3px 6px;border:1px solid #425c70;border-radius:5px}.sc-qselection{display:block;width:100%;text-align:left;white-space:normal!important;overflow-wrap:anywhere}.sc-qcard .sc-qselection{margin:0;padding:0;background:transparent;border:0;border-radius:3px}.sc-qcard .sc-qselection[aria-pressed=true]{outline:none;background:transparent}.sc-qcard[data-selected=true]{box-shadow:inset 3px 0 #9cdae5;border-color:#9cdae5}.sc-qcard[data-recommended=true][data-selected=true]{border-color:#e3b56c}.sc-qcard .sc-qselection:focus-visible{outline:2px solid #9cdae5}.sc-qcard .sc-qselection .sc-qtitle{display:block;font-weight:700;font-size:14px;line-height:1.4;margin:4px 0}.sc-qinfo{display:grid;gap:6px;margin-top:12px}.sc-qinfo button{text-align:left;white-space:normal;width:100%;overflow-wrap:anywhere}.sc-qdetail{margin:0;min-width:0}.sc-qdetail[hidden],.sc-qdetail [hidden]{display:none!important}.sc-qdetail select{width:100%}.sc-qdetail .sc-primary{margin-top:8px}.sc-qdetail h3{font-size:17px}.sc-qworkarea{min-width:0;flex:0 0 auto}.sc-qworkarea [data-mcel-tool-panel]{min-width:0}.sc-qworkarea [data-mcel-tool-panel]>[data-mcel-region]{width:100%;max-height:none;overflow:visible}.sc-qworkarea [data-mcel-tool-panel][hidden]{display:none!important}.sc-questions .sc-qcard .sc-qselection>span{display:block}.sc-questions .sc-qcard .sc-qselection>.sc-qcard-head{display:flex}` + `
 /* Named owned tracks: navigation is trailing at wide sizes and leading in
    the compact stack. Parent MCEL grid still determines workspace/tools placement.
    No selected readout can consume the map track or the evidence rail. */
 [data-sc-owned-layout] {container:sc-owned-workspace / inline-size;overflow:hidden!important;min-height:0!important;}
 [data-sc-owned-layout] > [data-sc-owned-split] {display:grid;grid-template-areas:"navigation" "primary";grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,30%) minmax(0,1fr);gap:8px;flex:1 1 0;min-height:0;min-width:0;overflow:hidden;}
 [data-sc-owned-split] > [data-sc-question-rail] {grid-area:navigation;overflow:auto;overscroll-behavior:contain;min-height:0;margin:0;}
 [data-sc-primary-track] {grid-area:primary;display:grid;grid-template-rows:minmax(0,1fr) minmax(0,36%);gap:8px;min-height:0;min-width:0;overflow:hidden;}
 [data-sc-primary-track] > [data-sc-map-primary], [data-sc-primary-track] > [data-sc-selected-workarea] {min-width:0;min-height:0;max-height:100%;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable;}
 [data-sc-map-primary] {background:var(--panel);border:1px solid var(--edge);border-radius:9px;padding:8px;}
 [data-sc-map-primary] .sc-map {display:flex;flex-direction:column;min-width:0;}
 [data-sc-map-primary] .sc-map-stage {order:-1;flex:none;}
 [data-sc-map-primary] .sc-map-stage svg {min-height:0;max-height:34dvh;width:100%;height:auto;}
 [data-sc-map-primary] .sc-toolbar {min-width:0;}
 [data-sc-map-primary] .sc-toolbar label {min-width:0;max-width:100%;flex-wrap:wrap;}
 [data-sc-map-primary] .sc-toolbar select {max-width:100%;}
 [data-sc-selected-workarea] {border-radius:9px;}
 [data-sc-selected-workarea][hidden] {display:none!important;}
 [data-sc-primary-track][data-sc-information-open="false"] {grid-template-rows:minmax(0,1fr);}
 [data-sc-primary-track][data-sc-information-open="false"] .sc-map-stage svg {max-height:60dvh;}
 .sc-qcard .sc-qaction {display:grid;gap:5px;margin-top:4px;min-width:0;}
 .sc-qcard .sc-qaction button {justify-self:start;}
 .sc-qcard h3 {overflow-wrap:anywhere;}
 [data-sc-activity-rail] > [data-sc-information-panel="info:activity"] {display:block;min-width:0;flex:1 1 auto;}
 [data-sc-activity-rail] [data-sc-activity-selected=true] > [data-mcel-region] {border-color:#9cdae5;}
 [data-sc-owned-layout] > [hidden] {display:none!important;}
 [data-sc-configuration] {overflow:auto;min-height:0;flex:1 1 auto; margin:0;}
 [data-sc-configuration] .sc-qbar {display:grid;grid-template-columns:minmax(0,1fr);gap:12px;max-width:600px;}
 [data-sc-configuration] label {display:flex;flex-direction:column;gap:4px;}
 @container sc-owned-workspace (min-width:460px) {
   [data-sc-owned-layout] > [data-sc-owned-split] {grid-template-areas:"primary navigation";grid-template-columns:minmax(0,1fr) minmax(170px,.40fr);grid-template-rows:minmax(0,1fr);}
 }
 `;document.head.append(style);
 const panel=el('section',undefined,'sc-questions');panel.setAttribute('aria-label','Questions and intelligence');panel.dataset.scQuestionRail='';
 const work=el('div',undefined,'sc-qworkarea');work.dataset.scSelectedWorkarea='';work.setAttribute('aria-label','Selected information');
 const detail=el('section',undefined,'sc-questions sc-qdetail');detail.id='sc-selected-information';detail.setAttribute('aria-label','Selected information');work.append(detail);
 // Declare explicit ownership and bounded tracks, as in Code Editor's
 // navigation / primary work / owned primary surface / evidence contract.
 const owned=(node,attrs)=>{for(const [k,v] of Object.entries(attrs))node.setAttribute('data-mcel-'+k,v);return node;};
 workspace.dataset.scOwnedLayout='';tools.dataset.scActivityRail='';tools.setAttribute('aria-label','Committed activity and consequences');
 const split=owned(el('div'),{'layout-node':'space-captain.workarea','layout':'split','layout-fill':'remaining','layout-overflow':'contain','layout-containment':'owned-remaining-track'});split.dataset.scOwnedSplit='';
 const primary=owned(el('div'),{'layout-node':'space-captain.primary','layout':'stack','layout-tracks':'remaining content','layout-fill':'parent','layout-overflow':'contain','layout-containment':'owned-remaining-track'});primary.dataset.scPrimaryTrack='';
 owned(panel,{'layout-node':'space-captain.navigation','layout-fill':'parent','layout-overflow':'scroll'});panel.setAttribute('role','navigation');
 owned(mapRegion,{'layout-node':'space-captain.map','layout-fill':'remaining','layout-overflow':'scroll'});mapRegion.dataset.scMapPrimary='';
 owned(work,{'layout-node':'space-captain.selected-subsurface','layout-fill':'parent','layout-overflow':'scroll'});
 // Use existing region nodes and bindings. Only inspection/civilizations are
 // alternate detailed subsurfaces; activity NEVER leaves the tools rail.
 tabs.remove();for(const item of info){item.host.dataset.scInformationPanel=item.key;item.host.setAttribute('role','region');item.host.setAttribute('aria-label',item.title);item.host.removeAttribute('aria-labelledby');item.host.hidden=item!==activity;if(item!==activity)work.append(item.host);}
 primary.append(mapRegion,work);split.append(primary,panel);workspace.append(split);
 split.id='sc-current-game';split.setAttribute('aria-label','Current Game');
 const configuration=owned(el('section',undefined,'sc-questions'),{'layout-node':'space-captain.configuration','layout-fill':'remaining','layout-overflow':'scroll'});configuration.id='sc-current-configuration';configuration.dataset.scConfiguration='';configuration.hidden=true;configuration.setAttribute('aria-label','Current Configuration');workspace.append(configuration);
 for(const b of modeButtons){b.textContent=b.dataset.value==='current-game'?'Current Game':'Current Configuration';b.setAttribute('aria-controls','sc-'+b.dataset.value);}
 const inGame=()=>app.readState('state:application-view')==='current-game';
 const title=el('h2','Your next decision'),status=el('p',undefined,'sc-qstat');status.setAttribute('role','status');const controls=el('div',undefined,'sc-qbar');
 const policies=['stable','novelty','agency','persistence','observed-change','forecast-survival','rank-fusion'];
 function select(label,values,initial){const l=el('label',label+' '),s=el('select');s.setAttribute('aria-label',label);for(const v of values){const o=el('option',String(v));o.value=String(v);s.append(o);}s.value=String(initial);l.append(s);controls.append(l);return s;}
 const policy=select('Presentation policy',policies,'rank-fusion'),dwell=select('Retention clocks',[0,1,2],1),pacing=select('Pacing',['manual','advance-boundaries'],'manual');
 const agenda=el('div',undefined,'sc-qagenda'),cards=el('div',undefined,'sc-qgrid'),notice=el('p',undefined,'sc-qwarning'),footer=el('div',undefined,'sc-qbar');cards.dataset.mcelVisualStack='semantic-cards';cards.setAttribute('aria-label','Ranked questions');
 const pass=button('Pass decision',()=>command('pass')),advance=button('Advance time',()=>command('advance'),'sc-primary'),latest=button('Return to live',()=>{error='';sync();});
 const information=el('nav',undefined,'sc-qinfo');information.setAttribute('aria-label','Intelligence and activity');footer.append(pass,advance,latest);panel.append(title,status,notice,agenda,cards,footer,information,el('p','Experimental game · native actions only. Historical frames are read-only. Fog controls are for local observation, not a security boundary.','sc-qmuted'));
 const configurationSummary=el('p',undefined,'sc-qstat');
 configuration.append(el('h2','Current Configuration'),configurationSummary,el('h3','Presentation and calibration'),controls,el('p','Presentation settings apply to the current game. Simulation seed, clock limit and control mode are fixed at launch. Opponent authority is fixed at launch; scheduler controls are not yet bound.','sc-qmuted'));
 const headers={'X-Space-Captain-Token':window.__scQuestionToken,'Content-Type':'application/json'};let state=null,busy=false,error='',timer=null,history=[],standingHistory=[],lastMap=-1,lastFrame=-1,selectedValues=new Map(),selection=null;
 async function interaction(event,value){if(!state)return;try{const r=await fetch('/api/interaction',{method:'POST',headers,body:JSON.stringify({revision:state.revision,event,value})});if(!r.ok)throw Error('Telemetry rejected');}catch(e){console.warn(e.message);}}
 const human=x=>String(x??'').replace(/[-_]/g,' ');
 const label=(a)=>{const o=a.order;
  if(o&&a.kind==='refuel')return 'Add '+o.amount+' fuel at system '+o.target;
  if(o&&a.kind==='load-expedition')return 'Embark at system '+o.target;
  if(!o)return human(a.kind);if(typeof a.value==='object'){const bits=[human(a.kind)];if(o.target!==undefined)bits.push('system '+o.target);if(o.ticks!==undefined)bits.push(o.ticks+' clocks');if(o.fuel!==undefined)bits.push(o.fuel+' fuel');if(o.amount!==undefined)bits.push(o.amount+' units');return bits.join(' · ');}const bits=[human(a.kind)];for(const k of ['i','j','g','role'])if(o[k]!==undefined&&o[k]!==-1&&o[k]!=='')bits.push(k==='i'?'from/target '+o[k]:k==='j'?'to/target '+o[k]:human(o[k]));return bits.join(' · ');};
 const canon=x=>typeof x==='string'?x:JSON.stringify(x);
 const bridge=mountCaptainBridge({root,map,panel,visual,el,button});
 // Spaceopedia is a read-only game instrument backed by the native receipt projection.
 // The rank itself is intentionally public; exact foreign values remain fog-filtered.
 const civopedia=el('dialog');civopedia.dataset.scCivopedia='';civopedia.setAttribute('aria-label','Spaceopedia');
 const civHeader=el('header'),civBody=el('div'),civClose=button('Close Spaceopedia',()=>civopedia.close());
 civHeader.append(el('h2','Spaceopedia · Strategic intelligence'),civClose);civopedia.append(civHeader,civBody);root.append(civopedia);
 const civOpen=button('Spaceopedia',()=>{if(!state)return;renderCivopedia();civopedia.showModal();cancel();interaction('workspace','civopedia');});
 civOpen.dataset.scCivopediaOpen='';root.querySelector('[data-mcel-zone="navigator"]').append(civOpen);
 civopedia.addEventListener('close',()=>{civOpen.focus();paint();});
 const civStyle=el('style');civStyle.textContent=`
 [data-sc-civopedia]{color:#e2efff;background:#0b1728;border:1px solid #47647e;border-radius:12px;padding:18px;width:min(1050px,92vw);max-width:92vw;max-height:88vh;overflow:auto;box-shadow:0 16px 60px #0009}
 [data-sc-civopedia]::backdrop{background:#020815bb}
 [data-sc-civopedia] header{display:flex;justify-content:space-between;align-items:center;gap:12px;position:sticky;top:-18px;background:#0b1728;padding:8px 0;z-index:1}
 [data-sc-civopedia] h2{margin:0;font-size:20px;color:#e7f6ff}
 [data-sc-civopedia] .sc-civ-summary{padding:14px;background:#172b42;border:1px solid #36536d;border-radius:8px;margin:12px 0}
 [data-sc-civopedia] .sc-civ-summary strong{color:#65ead1;font-size:25px;display:block}
 [data-sc-civopedia] table{width:100%;border-collapse:collapse;font-size:14px;table-layout:auto}
 [data-sc-civopedia] th,[data-sc-civopedia] td{padding:9px;border-bottom:1px solid #2b4057;text-align:right;white-space:normal}
 [data-sc-civopedia] th:first-child,[data-sc-civopedia] td:first-child{text-align:left}
 [data-sc-civopedia] [data-own=true]{background:#17384a;color:#9ef4df;font-weight:700}
 [data-sc-civopedia] small{display:block;color:#b1c8dc;font-size:12px;margin-top:3px}
 [data-sc-civopedia] p{line-height:1.45;font-size:13px;color:#b9d0e5}
 [data-sc-civopedia-open]{background:#214756!important;color:#bcf6ed!important;flex:none}
 [data-sc-civopedia] .sc-sp-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin:12px 0}
 [data-sc-civopedia] .sc-sp-card{background:#14283c;border:1px solid #36536d;border-radius:8px;padding:12px;min-width:0}
 [data-sc-civopedia] .sc-sp-card h3{margin:0 0 8px;color:#8fe0ec;font-size:16px}
 [data-sc-civopedia] .sc-sp-warning{border-left:3px solid #e6b86d;padding:4px 8px;margin:5px 0;color:#f8d7a5}
 [data-sc-civopedia] .sc-sp-warning[data-severity=critical]{border-color:#f18d82;color:#ffb4a9}
 [data-sc-civopedia] .sc-sp-chart{width:100%;height:auto;display:block;max-height:280px}
 [data-sc-civopedia] select{background:#233e51;color:#e8f4f9;border:1px solid #55778e;border-radius:5px;padding:7px;max-width:100%}
 [data-sc-civopedia] .sc-sp-legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px}
 [data-sc-civopedia] .sc-sp-delta{color:#b4d0dd}
 @media(max-width:700px){[data-sc-civopedia]{padding:10px}[data-sc-civopedia] th,[data-sc-civopedia] td{padding:5px;font-size:12px}[data-sc-civopedia-open]{font-size:11px!important;padding:4px!important}}
 `;document.head.append(civStyle);
 let spaceMetric='energy';
 const measured=v=>Number.isFinite(v);
 const display=v=>measured(v)?String(v):'Unknown';
 const change=v=>measured(v)?(v>0?'+':'')+v:'Unknown';
 const reserveLabels={'in-transit':'In transit — return margin unavailable','no-policy-depot':'No eligible resupply depot','unmeasured':'Return margin unmeasured','negative':'Negative measured return margin','nonnegative':'Nonnegative measured return margin'};
 function strategicPanel(s,own,shown,fog){
  const panel=el('section');panel.dataset.scStrategic='';
  const history=standingHistory.filter(x=>x.frame<=s.frame);
  const samples=Array.from(new Map([...history,s].map(x=>[x.clock,x])).values());
  const metrics={overallRank:'Overall rank',...s.labels,capitalEnergy:'Capital energy',eligibleDepots:'Eligible resupply depots'};
  const val=(r,k)=>k==='overallRank'?r.overallRank:k==='capitalEnergy'||k==='eligibleDepots'?r.strategic?.[k]:r.values[k];
  const chartBox=el('section',undefined,'sc-sp-card');chartBox.append(el('h3','Historical development'));
  const picker=el('select');picker.setAttribute('aria-label','Spaceopedia history metric');for(const [k,v] of Object.entries(metrics)){const o=el('option',v);o.value=k;picker.append(o);}picker.value=spaceMetric;chartBox.append(picker);
  const plot=el('div');chartBox.append(plot);
  function drawChart(){
   plot.replaceChildren();const k=picker.value;spaceMetric=k;
   const series=shown.map(r=>({id:r.id,name:r.name,points:samples.map(x=>({clock:x.clock,value:val(x.civilizations.find(y=>y.id===r.id)||{values:{}},k)}))}));
   const nums=series.flatMap(r=>r.points.map(p=>p.value)).filter(measured),rank=k==='overallRank',lo=rank?1:Math.min(0,...nums),hi=rank?Math.max(2,s.civilizations.length):Math.max(lo+1,...nums),end=Math.max(1,s.clock);
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 740 240');svg.setAttribute('class','sc-sp-chart');svg.setAttribute('role','img');svg.setAttribute('aria-label',metrics[k]+' history through clock '+s.clock);
   const draw=(tag,attrs,text)=>{const n=document.createElementNS(svg.namespaceURI,tag);for(const [a,b] of Object.entries(attrs))n.setAttribute(a,String(b));if(text!==undefined)n.textContent=text;svg.append(n);return n;};
   const x=c=>52+c/end*665,y=v=>rank?20+(v-lo)/(hi-lo)*185:205-(v-lo)/(hi-lo)*185;
   const ticks=rank?Array.from({length:hi},(_,i)=>i+1):Array.from({length:5},(_,i)=>lo+(hi-lo)*i/4);
   for(const v of ticks){draw('line',{x1:52,x2:717,y1:y(v),y2:y(v),stroke:'#39536b'});draw('text',{x:45,y:y(v)+4,'text-anchor':'end',fill:'#b6cbdc','font-size':12},Number(v.toFixed(2)));}
   for(const c of [...new Set([0,Math.floor(s.clock/2),s.clock])])draw('text',{x:x(c),y:225,'text-anchor':'middle',fill:'#b6cbdc','font-size':12},c);
   const legend=el('div',undefined,'sc-sp-legend');
   for(const [i,r] of series.entries()){
    const color=['#65ead1','#e6b86d','#9eb9ff','#eaa0d4'][i%4];const line=el('span',r.name+' · '+display(r.points.at(-1)?.value));line.style.color=color;line.dataset.scHistoryPolity=String(r.id);line.dataset.points=JSON.stringify(r.points.map(p=>[p.clock,measured(p.value)?p.value:null]));legend.append(line);
    let path='',started=false;for(const p of r.points){if(!measured(p.value)){started=false;continue;}path+=(started?' L':' M')+x(p.clock)+' '+y(p.value);started=true;draw('circle',{cx:x(p.clock),cy:y(p.value),r:2,fill:color});}if(path)draw('path',{d:path,fill:'none',stroke:color,'stroke-width':2.5});
   }
   plot.append(legend,svg,el('small','Latest available receipt per clock, through the selected observation. Missing values break the line. '+(rank?'Rank 1 is best.':'Clock on horizontal axis.')));
   if(!nums.length)plot.append(el('p','No measured values for this metric.'));
  }
  picker.onchange=drawChart;drawChart();panel.append(chartBox);
  const cards=el('div',undefined,'sc-sp-grid');const d=own.strategic||{},v=own.values,delta=d.delta||{};
  const card=(title,lines)=>{const c=el('section',undefined,'sc-sp-card');c.append(el('h3',title));for(const line of lines)c.append(el('p',line));cards.append(c);return c;};
  const warn=card('Strategic warnings',[]);warn.dataset.scWarnings='';for(const w of d.warnings||[]){const e=el('p',w.message,'sc-sp-warning');e.dataset.warning=w.code;e.dataset.severity=w.severity;warn.append(e);}if(!d.warnings?.length)warn.append(el('p',own.strategic?'No active measured warning under these rules.':'Strategic diagnostics unavailable for this receipt.'));
  const econ=card('Economy & sustainability',['Capital energy: '+display(d.capitalEnergy)+' · SC29I resupply threshold: '+display(d.depotEnergyMinimum),'Stocks and net changes since initial state: '+['ore','energy','food','parts','equipment'].map(g=>g+' '+display(v[g])+' ('+change(delta[g])+')').join(' · '),'Specialized installed capacity: '+Object.entries(d.specializedCapacity||{}).map(([g,n])=>g+' '+display(n)).join(' · '),'Gross production and consumption per civilization: not attributed. Stock changes include transfers, consumption, production and other effects; they are not production rates.']);econ.dataset.scEconomy='';
  card('Military & readiness',['Fleet: '+display(v.fleet)+' ('+change(delta.fleet)+')','Captain fuel: '+display(v.fuel)+' ('+change(delta.fuel)+')','Fleet strength and captain fuel are separate; combat readiness is not independently measured.']);
  card('Population & territory',['Population: '+display(v.population)+' ('+change(delta.population)+')','Owned systems: '+display(v.territory)+' ('+change(delta.territory)+')','Populated colonies: '+display(v.colonies)+' ('+change(delta.colonies)+')','Capacity: '+display(v.capacity)+' ('+change(delta.capacity)+')']);
  card('Exploration & logistics',['Surveyed systems: '+display(v.surveyed),'Internal supply routes: '+display(v.routes),'Eligible resupply depots: '+display(d.eligibleDepots),reserveLabels[d.reserveStatus]||'Return reserve status unavailable','Fuel margin: '+display(v.reserve),'Currently offered travel orders: '+display(own.knownLegalTravel)]);
  const rankCard=card('Comparative performance',['Overall rank: '+display(own.overallRank)+' · Rank improvement since start: '+change(d.rankChange),'Technology: '+display(v.technology)+' · Legitimacy: '+display(v.legitimacy)+' · Unrest: '+display(v.unrest),visual.atLatest()&&state.presentation?.finished?'Final campaign comparison below.':'Current observation comparison below.']);rankCard.dataset.scComparison='';
  if(!fog){const w=s.worldMetrics||{};card('World activity (all civilizations)',['Production: '+display(w.production),'Shortages: '+display(w.shortages),'Shipments: '+display(w.shipments)+' · Route shipments: '+display(w.routeShipments),'Population lost: '+display(w.populationLost)+' · Attrition: '+display(w.attrition),'Global native counters, not individual civilization rates.']);}
  panel.append(cards);return panel;
 }
 function renderCivopedia(){return perfMeasure('renderCivopedia',()=>renderCivopediaMeasured());}
 function renderCivopediaMeasured(){
  const frame=visual.current(),s=frame.standings; civBody.replaceChildren();
  if(!s){civBody.append(el('p','No standings were recorded for this receipt.'));return;}
  const focal=state.mode==='hotseat'?(active()?.polity??state.configuration.polity):state.configuration.polity;
  const own=s.civilizations.find(r=>r.id===focal);if(!own)throw Error('Spaceopedia player projection missing');
  const fog=map.querySelector('[aria-label="Fog of war"]')?.checked!==false;
  const rank=r=>r==null?'Unranked':'#'+r+' / '+s.civilizations.length;
  const summary=el('section',undefined,'sc-civ-summary');summary.dataset.scOverallRank=own.overallRank??'';summary.append(el('strong',own.name+' · '+rank(own.overallRank)),el('p','Clock '+s.clock+' · Round '+s.round+' · Receipt '+s.frame+(visual.atLatest()?' · Live':' · Historical, read-only')));civBody.append(summary);
  civBody.append(el('p',fog?'Fog on · Your ranks compare all civilizations. Exact rival values are withheld.':'Fog off · Observer standings for all civilizations.'));
  const shown=fog?[own]:[own,...s.civilizations.filter(r=>r.id!==focal).sort((a,b)=>(a.overallRank??Infinity)-(b.overallRank??Infinity)||a.id-b.id)];
  civBody.append(strategicPanel(s,own,shown,fog));
  const table=el('table');table.dataset.scCivTable='';const head=el('thead'),tr=el('tr');tr.append(el('th','Dimension'));
  for(const r of shown){const th=el('th',r.name);th.dataset.polity=String(r.id);th.dataset.own=String(r.id===focal);tr.append(th);}head.append(tr);table.append(head);
  const body=el('tbody');
  for(const key of ['overall',...Object.keys(s.labels)]){
   const line=el('tr');line.dataset.metric=key;line.append(el('th',key==='overall'?'Overall standing':s.labels[key]));
   for(const r of shown){const value=key==='overall'?r.coreRankSum:r.values[key],place=key==='overall'?r.overallRank:r.ranks[key],td=el('td');td.dataset.polity=String(r.id);td.dataset.own=String(r.id===focal);td.dataset.rank=place??'';td.dataset.value=value??'';td.append(el('span',value==null?'Unknown':String(value)),el('small',rank(place)));if(key!=='overall'&&r.strategic){td.append(el('small','Since start: '+change(r.strategic.delta[key]),'sc-sp-delta'));}line.append(td);}body.append(line);
  }table.append(body);civBody.append(table);
  civBody.append(el('p','Overall: lowest sum of equal-weight ranks in population, populated colonies, capacity, fleet, technology, legitimacy and unrest. Lower unrest is better; ties share rank. Missing measurements are not zero. Overall requires all seven dimensions. This is a comparison index, not a victory condition. Fuel margin is the SC29I known-depot reserve estimate; unavailable while travelling or when no eligible depot is known.'));
 }

 map.scPick=id=>{
  const p=active();
  if(!p||!visual.atLatest())return;
  for(const q of p.questions){
   if(q.kind!=='travel')continue;
   const target=q.alternatives.find(v=>v.target===id);
   if(target)selectedValues.set(q.id,canon(target));else selectedValues.delete(q.id);
  }
 };
 visual.refresh();
 function cancel(){if(timer!==null){clearTimeout(timer);timer=null;}}
 function active(){if(!state)return null;if(visual.atLatest())return state.presentation;const step=visual.current().step;return history.filter(x=>x.frame===step).at(-1)||null;}
 function paint(){return perfMeasure('paint',()=>paintMeasured());}
 function paintMeasured(){cancel();if(!state)return;const game=inGame();split.hidden=!game;configuration.hidden=game;const cfg=state.configuration||{};configurationSummary.textContent=`Seed ${cfg.seed??'unknown'} · Clock limit ${cfg.clocks??'unknown'} · ${state.mode==='hotseat'?'Manual hotseat':(cfg.playerName??('Polity '+cfg.polity))+' · '+(state.mode==='focal-ai'?'SC29I deterministic opponents':'passive opponents')}`;const live=visual.atLatest(),p=active(),frame=visual.current(),can=live&&!busy&&!!p&&!p.finished;panel.dataset.scRevision=String(state.revision);
  title.textContent=p?.finished?'Campaign complete':p?.boundary?'Time and consequences':p?`${frame.state.polities.find(x=>x.id===p.polity)?.name||'Civilization'} · ${human(p.role)}`:'Historical observation';
  status.textContent=!live?'History · read only':p?.finished?'Clock limit reached':p?.boundary?'Review the outcome before continuing.':p?.role==='captain'?'Choose one order or pass.':'Choose an order for this institution.';
  const encounter=p?.arrivalEncounter||p?.ownView?.arrivalEncounter;
  if(encounter){const d=encounter.local;status.textContent+=' · '+encounter.name+' (System '+encounter.target+') · Cargo '+encounter.cargo+(d?' · Food '+d.food+' · Population '+d.population+' · Depot fuel '+d.fuelStock+' · Trust '+d.trust[cfg.polity]+' · Rival '+(d.rivalPresent?'present':'not observed here')+' · Alliance '+(d.alignment===null?'none':d.alignment===0?'Union':d.alignment===1?'rival':'other'):' · Public beacon: requesting food and diplomatic contact');}

  status.title='Native receipt '+frame.step+' · '+state.mode;
  if(p?.objective)status.textContent+=' · Objective: '+human(p.objective);
  bridge.turn(frame,p,state,live,busy);
  if(civopedia.open)renderCivopedia();
  const focused=document.activeElement?.dataset?.scSelectionKey;agenda.replaceChildren();cards.replaceChildren();notice.textContent=error;
  const qs=p?.questions||[], rec=p?.recommendations?.[policy.value+':'+dwell.value], workspaces=[...new Set(qs.map(q=>q.workspace))];
  const prior=history.filter(x=>x.clock===p?.clock&&x.revision<(p?.revision??0)&&x.polity===p?.polity);const priorGroups=[...new Set(prior.flatMap(x=>x.questions.map(q=>q.workspace)))].filter(w=>!workspaces.includes(w));
  if(p?.pendingRoles?.length){const upcoming=p.pendingRoles.filter(a=>a.polity===p.polity);if(upcoming.length)agenda.append(el('span','Institutional agenda: '+upcoming.map(a=>human(a.role)).join(' · ')));}
  if(priorGroups.length){agenda.append(el('span','Earlier this clock (not current actions): '+priorGroups.join(' · ')));}
  // Every question stays visible; rank comes from the shared arbiter.
  // Preserve provider order if an older historical record lacks cardOrder.
  const byId=new Map(qs.map(q=>[q.id,q]));const ordered=[];
  for(const id of rec?.cardOrder||[]){if(byId.has(id)){ordered.push(byId.get(id));byId.delete(id);}}
  ordered.push(...byId.values());
  if(rec?.reason==='unknown-scores-stable-fallback')agenda.append(el('span','Forecast unavailable · stable presentation order'));
  // Cards own their operations. Only the information destinations select a workarea.
  const problems=(p?.observedProblems||[]).filter(problem=>p.polity===null||problem.polity===p.polity);
  if(selection&&!info.some(item=>item.key===selection))selection=null;
  work.dataset.scSelection=selection||'';
  const chooseView=key=>{selection=selection===key?null:key;interaction('workspace',selection||'map');paint();};
  for(const [rank,q] of ordered.entries()){
   const card=el('article',undefined,'sc-qcard');card.dataset.workspace=q.workspace;card.dataset.questionId=q.id;card.dataset.mcelSemantic='question-card';card.dataset.rank=String(rank+1);const recommended=rank===0&&rec?.recommendedQuestion===q.id;card.dataset.recommended=String(recommended);
   const head=el('div',undefined,'sc-qcard-head');head.append(el('span',q.workspace,'sc-qmuted'));if(recommended)head.append(el('span','Recommended','sc-qrecommend'));card.append(head,el('h3',q.question));
   if(q.opened||q.changed)card.append(el('p',q.opened?'New question':'Alternatives changed','sc-qnew'));
   const options=p.actions.map((a,i)=>({a,i})).filter(({a})=>q.alternatives.some(v=>canon(v)===canon(a.value)));
   bridge.decorate(card,q);
   const action=el('div',undefined,'sc-qaction');let selectAction=null;
   if(options.length===1&&q.kind!=='travel')action.append(el('p',label(options[0].a),'sc-qchoice'));
   else if(options.length){
    action.append(el('p',options.length+' native alternatives','sc-qmuted'));
    const s=el('select');selectAction=s;s.setAttribute('aria-label',q.question+' alternatives');s.dataset.scSelectionKey='alternative:'+q.id;
    for(const {a,i} of options){const o=el('option',q.kind==='travel'?'System '+a.order.target+' · '+a.order.ticks+' clocks · '+a.order.fuel+' fuel':label(a));o.value=String(i);s.append(o);}
    const remembered=selectedValues.get(q.id);const target=visual.selectedSystem();
    const saved=options.find(x=>canon(x.a.value)===remembered);
    if(q.kind==='travel'){
     const prompt=el('option','Pick a star on the map or here');
     prompt.value='';prompt.disabled=true;s.prepend(prompt);
     s.value=saved?String(saved.i):'';
    }else{
     const chosen=saved||options.find(({a})=>a.order?.target===target||a.order?.i===target||a.order?.j===target)||options[0];
     s.value=String(chosen.i);
    }
    s.onchange=()=>{
     if(s.value==='')return;
     const a=p.actions[Number(s.value)];
     selectedValues.set(q.id,canon(a.value));interaction('question',q.id);
     if(q.kind==='travel'){go.disabled=!can||!game;bridge.route(a.order,action);}
    };
    s.disabled=!can||!game;action.append(s);
   }else action.append(el('p','No matching native action','sc-qmuted'));
   const go=button(human(q.kind).replace(/^./,c=>c.toUpperCase()),()=>{
    if(selectAction?.value==='')return;
    const idx=selectAction?Number(selectAction.value):options[0]?.i;if(idx===undefined||!options.some(x=>x.i===idx))return;interaction('question',q.id);return command('choose',idx);},'sc-primary');go.dataset.scQuestionAction='';go.dataset.scSelectionKey='action:'+q.id;go.disabled=!can||!game||!options.length||selectAction?.value==='';action.append(go,el('p',live?'Native legal action · no forecast guarantee':'Historical observation · read only','sc-qmuted'));card.append(action);cards.append(card);
   if(q.kind==='travel'&&selectAction?.value&&live)bridge.route(p.actions[Number(selectAction.value)].order,action);
  }
  for(const problem of problems){const c=el('article',undefined,'sc-qcard');c.append(el('p','Unresolved','sc-qmuted'),el('h3',problem.question),el('p','No native captain action is currently offered. Fuel: '+(problem.fuel??'unknown')+'. Cause not established.','sc-qmuted'));cards.append(c);}
  const trip=frame.captains.find(c=>c.polity===(p?.polity??cfg.polity))?.activity;
  if(!qs.length&&trip?.kind==='travel'&&p?.boundary){
   const remaining=trip.endsAt-frame.state.origins.clock;
   const journey=el('div','System '+trip.from+' → '+trip.to+' · '+remaining+' clock'+(remaining===1?'':'s')+' to arrival','sc-voyage');
   const progress=el('progress');progress.max=trip.endsAt-trip.startedAt;progress.value=progress.max-remaining;
   progress.setAttribute('aria-label','Journey progress');journey.append(progress);cards.append(journey);
  }else if(!qs.length)cards.append(el('p',p?.boundary?(frame.state.origins.phase==='institutions'?'Complete the institutional round.':'Advance one clock.'):p?.finished?'The configured clock limit has been reached.':'No decision checkpoint was recorded at this exact receipt. Inspect the map or return to live.','sc-qmuted'));
  information.replaceChildren();for(const item of info){const b=button(({'info:inspection':'Inspect','info:civilizations':'Civilizations','info:activity':'Log'})[item.key]||item.title,()=>chooseView(item.key),'sc-qselection');b.dataset.scSelectionKey=item.key;b.setAttribute('aria-pressed',String(selection===item.key));b.setAttribute('aria-controls',item.host.id);b.dataset.scInformation=item.key;information.append(b);if(item===activity){item.host.hidden=false;item.host.dataset.scActivitySelected=String(selection===item.key);}else item.host.hidden=selection!==item.key;}
  work.hidden=!selection;primary.dataset.scInformationOpen=String(!!selection);detail.replaceChildren();detail.hidden=selection!==activity.key;
  if(selection===activity.key)detail.append(el('h3',activity.title),el('p','Committed activity remains in its own evidence pane. The map stays available for inspection.','sc-qmuted'));
  if(focused){const next=Array.from(panel.querySelectorAll('[data-sc-selection-key]')).find(b=>b.dataset.scSelectionKey===focused);next?.focus({preventScroll:true});}
  pass.hidden=!!p?.boundary||!!p?.finished;advance.hidden=!p?.boundary||!!p?.finished;latest.hidden=live&&!error;
  pass.disabled=!can||!!p.boundary||!qs.length;advance.disabled=!can||!p.boundary;latest.disabled=live&&!error;
  // The recommendation changes order, never permission or visibility.
  if(game&&!civopedia.open&&pacing.value==='advance-boundaries'&&can&&p.boundary)timer=setTimeout(()=>command('advance'),650);
 }
 function setPerspective(){const p=state?.presentation;if(p?.polity===null||p?.polity===undefined)return;const select=map.querySelector('select[aria-label="Discovery"]');if(select&&select.value!==String(p.polity)){select.value=String(p.polity);select.dispatchEvent(new Event('change'));}}
 function accept(result,append){return perfMeasure('accept',()=>acceptMeasured(result,append));}
 function acceptMeasured(result,append){const oldRevision=state?.revision;state=result;const incoming=result.frames.map(f=>f.standings).filter(Boolean);standingHistory=append?standingHistory.concat(incoming):incoming;history=append?history.concat(result.history):result.history;if(!append||result.frames.length){perfMeasure('map_replace_frames',()=>visual.replaceFrames(result.frames,append));}if(oldRevision!==state.revision){selectedValues.clear();setPerspective();}paint();}
 async function sync(){cancel();try{const r=await fetch('/api/state',{headers,cache:'no-store'});if(!r.ok)throw Error('Live state unavailable');accept(await r.json(),false);interaction('live',true);}catch(e){error=e.message;paint();}}
 async function command(action,index){if(busy||!inGame()||!visual.atLatest())return;cancel();busy=true;error='';paint();try{const r=await fetch('/api/order',{method:'POST',headers,body:JSON.stringify({revision:state.revision,action,index})});const decodeStart=performance.now();let result;try{result=await r.json();}finally{perfRecord('order_body_decode',decodeStart);}if(!r.ok)throw Error(result.error||'Command rejected');accept(result,true);const settleStart=performance.now();try{await window.__scApp.settled();}finally{perfRecord('mcel_settled',settleStart);}}catch(e){error=e.message;pacing.value='manual';await sync();}finally{busy=false;paint();}}
 for(const [s,event] of [[policy,'policy'],[dwell,'dwell'],[pacing,'pacing']])s.onchange=()=>{interaction(event,s.value);paint();};
 map.addEventListener('sc-map-refresh',()=>{if(!state)return;const f=visual.current().step,target=visual.selectedSystem();if(f!==lastFrame){lastFrame=f;if(!visual.atLatest()){pacing.value='manual';interaction('seek',f);}}if(target!==lastMap){lastMap=target;interaction('map-target',target??-1);}paint();});
 let previousView=inGame();const viewObserver=new MutationObserver(()=>{const game=inGame();if(game===previousView)return;previousView=game;interaction('application-view',game?'current-game':'current-configuration');paint();});viewObserver.observe(appNav,{subtree:true,attributes:true,attributeFilter:['aria-pressed']});
 window.addEventListener('pagehide',()=>{cancel();viewObserver.disconnect();});await sync();await window.__scApp.settled();document.getElementById('mcel-workbench-status').textContent='Space Captain · Origins';return true;
}).catch(e=>{document.getElementById('mcel-workbench-status').textContent='Question surface refused: '+e.message;throw e;});
