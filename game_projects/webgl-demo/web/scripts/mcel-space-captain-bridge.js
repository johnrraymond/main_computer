/* Local MCEL smoke instruments. Receives projected nodes and legal orders only.
   Camera motion never advances the simulation or changes the current selection. */
'use strict';
function mountCaptainBridge({root,map,panel,visual,el,button}){
 const stage=map.querySelector('.sc-map-stage'), style=el('style');
 root.dataset.scBridge='';
 style.textContent=`
 body.mcel-workbench-page{background:#050c17;color:#e2efff;font-family:"Segoe UI",system-ui,sans-serif}
 #mcel-workbench-status{display:none}
 /* Preserve the MCEL workspace and tools zones, but dock evidence at the
    trailing edge on desktop. Only compact windows use a stacked fallback. */
 #mcel-workbench [data-sc-bridge]{grid-template:"navigator navigator" auto "workspace tools" minmax(0,1fr) / minmax(0,1fr) clamp(200px,20vw,320px)!important;gap:8px;align-items:stretch}
 @media(max-width:959px){
 #mcel-workbench [data-sc-bridge]{grid-template:"navigator" auto "workspace" minmax(0,1fr) "tools" clamp(78px,12vh,126px) / minmax(0,1fr)!important}}
 [data-sc-bridge] [data-mcel-zone=navigator]{display:flex!important;flex-direction:row!important;align-items:center;justify-content:space-between;gap:8px;overflow:visible!important}
 [data-sc-bridge] [data-mcel-navigation-chrome]{border:0!important;margin:0!important;padding:0!important}
 [data-sc-bridge] h1{font-size:18px!important;text-transform:uppercase;letter-spacing:.15em;color:#e7f6ff}
 [data-sc-bridge] h1:before{content:"✦";color:#55e6d2;margin-right:10px}
 [data-sc-bridge] [data-mcel-navigation-disclosure] nav{padding:0!important;margin:0!important;background:none!important;border:none!important;box-shadow:none!important}
 [data-sc-bridge] nav h2,[data-sc-bridge] [data-mcel-navigation-disclosure] summary{display:none!important}
 [data-sc-bridge] [data-mcel-mode-tabs]{display:flex!important;flex-flow:row nowrap!important;gap:6px}
 [data-sc-bridge] button,[data-sc-bridge] select{border-radius:7px!important;font:600 14px "Segoe UI",system-ui!important;padding:7px 12px!important;min-height:35px;cursor:pointer}
 [data-sc-bridge] button:disabled{opacity:.48;cursor:default}
 [data-sc-bridge] button:hover:enabled{filter:brightness(1.23)}
 [data-sc-bridge] :focus-visible{outline:2px solid #ffd582!important;outline-offset:2px}
 [data-sc-bridge] [hidden]{display:none!important}
 [data-sc-bridge] [data-sc-map-primary]{padding:0;scrollbar-gutter:auto;position:relative;overflow:hidden;border-color:#2a475d}
 [data-sc-map-primary]>:not(.sc-map){display:none}
 [data-sc-bridge] .sc-map{height:100%;gap:0;background:#071020;position:relative}
 [data-sc-bridge] .sc-map-stage{position:relative;flex:1 1 auto;min-height:0;touch-action:none;cursor:grab;overflow:hidden;background:radial-gradient(ellipse at 20% 12%,#19395299,transparent 47%),radial-gradient(ellipse at 80% 93%,#34205599,transparent 55%),#040b19}
 [data-sc-bridge] .sc-map-stage svg{position:absolute;inset:0;height:100%!important;max-height:none!important;width:100%;background:none!important}
 .sc-map-stage [data-system]{cursor:pointer}
 .sc-map-stage [data-system]:hover,.sc-map-stage [data-system]:focus{filter:drop-shadow(0 0 6px #73edff)}
 .sc-map-stage [data-captain]{filter:drop-shadow(0 0 4px #69cbff);pointer-events:none}
 .sc-flight,.sc-instruments{display:flex;gap:6px;align-items:center;flex-wrap:wrap;padding:9px;background:#0c192b;border-block:1px solid #284059}
 .sc-flight{order:-2;justify-content:space-between;font-size:14px;font-weight:600;color:#b9d1ea}
 .sc-flight strong{color:#63e9cf;letter-spacing:.07em}
 .sc-instruments{font-size:13px;color:#acc7df}
 .sc-instruments output{margin-inline:auto}
 .sc-instruments button{padding:5px 10px!important}
 .sc-drawer{position:absolute;z-index:3;bottom:58px;inset-inline:6px;background:#102035fa;border:1px solid #427192;padding:12px;max-height:70%;overflow:auto;border-radius:10px}
 .sc-drawer .sc-toolbar{margin-bottom:12px}
 [data-sc-bridge] .sc-qcard{padding:12px;margin:0;border:1px solid #29445e;border-left:3px solid var(--accent);background:linear-gradient(108deg,#142940,#0c192a);border-radius:9px}
 [data-sc-bridge] .sc-qcard h3{font-size:15px;line-height:1.35;margin:5px 0 9px;color:#eff7ff}
 [data-sc-bridge] .sc-qcard-head{align-items:center;gap:7px;justify-content:flex-start}
 .sc-qcard-head svg{height:21px;width:21px;color:var(--accent)}
 [data-sc-bridge] .sc-qcard-head .sc-qmuted{color:var(--accent);font-weight:700;letter-spacing:.1em;text-transform:uppercase;font-size:11px}
 .sc-qrecommend{margin-left:auto}
 [data-sc-bridge] .sc-qcard .sc-primary,[data-sc-bridge] .sc-qbar .sc-primary{background:var(--accent,#65ead1);color:#061729;border:0;width:100%;font-weight:750!important}
 [data-sc-bridge] .sc-qaction select{width:100%;min-width:0;background:#081629;color:white}
 [data-sc-bridge] .sc-questions{background:#0b1626;border:1px solid #243952;padding:12px}
 [data-sc-bridge] .sc-qgrid{gap:9px}
 [data-sc-bridge] .sc-qchoice,.sc-course{font-size:13px;margin:0 0 5px;color:#b6cfe6}
 [data-sc-bridge] .sc-qnew,[data-sc-bridge] .sc-qaction>.sc-qmuted,[data-sc-question-rail]>p:last-child{display:none}
 [data-sc-bridge] [data-mcel-mode-tabs] button{width:auto!important;white-space:nowrap!important}
 [data-sc-bridge] [data-mcel-navigation-disclosure]{width:auto!important;max-width:none!important}
 [data-sc-bridge] [data-sc-question-rail]>.sc-qbar button.sc-primary{background:#65ead1!important}
 [data-sc-question-rail]>.sc-qbar:has(button:not([hidden]).sc-primary),[data-sc-question-rail]>.sc-qbar:has(button:not([hidden]):last-child){position:sticky;top:0;z-index:1}
 .sc-voyage{background:#14283e;padding:14px;border-radius:8px;color:#c3dcf6;font-size:14px}
 .sc-voyage progress{display:block;width:100%;margin-top:10px;accent-color:#64e7d8}
 [data-sc-question-rail]>.sc-qbar{background:#0b1626;padding:6px 0}
 [data-sc-question-rail]>.sc-qbar button{width:100%}
 [data-sc-bridge] .sc-qinfo{display:flex;flex-wrap:wrap}
 [data-sc-bridge] .sc-qinfo button{flex:1;font-size:12px!important;padding:6px!important;text-align:center}
 [data-sc-bridge] [data-sc-activity-rail]{min-height:0;min-width:0;overflow:auto;overscroll-behavior:contain;background:#0d1929;border:1px solid #253d56;border-radius:9px;scrollbar-gutter:stable}
 [data-sc-bridge] [data-sc-activity-rail] [data-mcel-region]{background:transparent;padding:12px;border:1px solid transparent;box-shadow:none;font-size:13px;min-width:0;overflow-wrap:anywhere}
 [data-sc-bridge] [data-sc-activity-rail] h2{font-size:11px;line-height:1.5;letter-spacing:.14em;color:#7cd9fb;margin:0 0 8px}
 [data-sc-bridge] [data-sc-activity-rail] [data-collection]{max-height:none;min-height:0;overflow:visible;scrollbar-gutter:auto}
 [data-sc-bridge] [data-sc-activity-rail] article{display:block;padding:9px 0;min-width:0}
 [data-sc-bridge] [data-sc-activity-rail] article>*{display:block;margin:0 0 4px;font-size:13px;line-height:1.4;overflow-wrap:anywhere}
 @media(max-width:959px){
 [data-sc-bridge] [data-sc-activity-rail] article>*{display:inline;margin-right:10px}}
 @container sc-owned-workspace (min-width:680px){
 [data-sc-owned-layout]>[data-sc-owned-split]{grid-template-columns:minmax(0,1fr) clamp(230px,24vw,350px)}}
 @container sc-owned-workspace (max-width:679px){
 [data-sc-owned-layout]>[data-sc-owned-split]{grid-template-areas:"primary" "navigation";grid-template-columns:1fr;grid-template-rows:52% minmax(0,1fr)}
 .sc-flight,.sc-instruments{padding:4px;font-size:11px;gap:3px}
 .sc-instruments button{font-size:12px!important;padding:4px 6px!important}
 .sc-instruments output{display:none}}
 @media(max-width:700px){[data-sc-bridge] h1{font-size:13px!important}
 [data-sc-bridge] [data-mcel-mode-tabs] button{font-size:11px!important;padding:3px!important}}
 @media(prefers-reduced-motion:no-preference){
 .sc-route,[data-captain-route]{animation:course 1.6s linear infinite}
 .sc-beacon{transform-box:fill-box;transform-origin:center;animation:beacon 2.5s ease-out infinite}
 @keyframes course{to{stroke-dashoffset:-36}}
 @keyframes beacon{from{opacity:.9;transform:scale(.8)}to{opacity:0;transform:scale(1.6)}}}
 `;
 document.head.append(style);

 const flight=el('div',undefined,'sc-flight'),bar=el('div',undefined,'sc-instruments');
 const drawer=el('div',undefined,'sc-drawer'),readout=el('output');
 drawer.hidden=true;
 const [layers,timeline,playback]=map.querySelectorAll(':scope > .sc-toolbar');
 const [minus,plus,fit]=layers.querySelectorAll('button');
 drawer.append(layers,map.querySelector('[data-origin-readouts]'),timeline,playback,map.querySelector('.sc-event'),map.querySelector('.sc-legend'));
 map.append(flight,bar,drawer);
 const toggle=button('Layers & replay',()=>{drawer.hidden=!drawer.hidden;toggle.setAttribute('aria-expanded',String(!drawer.hidden));});
 toggle.setAttribute('aria-expanded','false');
 let previousShip,priorLive;
 let angle=0,scale=1,cx=410,cy=250,scene,drag,polity,captain,lastStep;
 function camera(){
  const {svg}=scene;
  const w=820/scale,h=500/scale;
  cx=Math.max(60,Math.min(760,cx));cy=Math.max(-60,Math.min(560,cy));
  svg.setAttribute('viewBox',[cx-w/2,cy-h/2,w,h].join(' '));
  readout.textContent=Math.round(scale*100)+'%  ·  '+scene.plane+'  ·  '+angle+'°';
 }
 function zoom(factor,point={x:cx,y:cy}){
  const next=Math.max(.75,Math.min(4,scale*factor));
  cx=point.x+(cx-point.x)*scale/next;cy=point.y+(cy-point.y)*scale/next;
  scale=next;camera();
 }
 function rotate(delta){
  const a=delta*Math.PI/180,x=cx-410,y=cy-250;
  cx=410+x*Math.cos(a)-y*Math.sin(a);cy=250+x*Math.sin(a)+y*Math.cos(a);
  angle=(angle+delta+360)%360;visual.refresh();
 }
 function tool(b,name,fn){b.title=name;b.setAttribute('aria-label',name);b.onclick=fn;bar.append(b);}
 tool(minus,'Zoom out',()=>zoom(.8));tool(plus,'Zoom in',()=>zoom(1.25));
 tool(button('↶'),'Rotate left',()=>rotate(-15));tool(button('↷'),'Rotate right',()=>rotate(15));
 tool(fit,'Fit map',()=>{angle=0;scale=1;cx=410;cy=250;visual.refresh();});
 bar.append(readout,toggle);
 const world=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(scene.svg.getScreenCTM().inverse());
 stage.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?1.15:1/1.15,world(e));},{passive:false});
 stage.onpointerdown=e=>{
  if(!e.isPrimary||e.button!==0)return;
  drag={x:e.clientX,y:e.clientY,cx,cy,id:e.pointerId,moved:false};
 };
 stage.onpointermove=e=>{
  if(!drag||drag.id!==e.pointerId)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(!drag.moved&&Math.hypot(dx,dy)<5)return;
  drag.moved=true;stage.setPointerCapture(e.pointerId);
  const unit=scene.svg.getScreenCTM().a;
  cx=drag.cx-dx/unit;cy=drag.cy-dy/unit;camera();
 };
 stage.onpointerup=stage.onpointercancel=()=>{drag=null;};
 map.scProject=(a,axes,extent)=>{
  const t=angle*Math.PI/180,x=a[axes[0]]*210/extent,y=-a[axes[1]]*210/extent;
  return [410+x*Math.cos(t)-y*Math.sin(t),250+x*Math.sin(t)+y*Math.cos(t)];
 };
 map.scDraw=data=>{
  scene=data;camera();
  const {svg,draw,labels,selected}=scene;
  svg.firstElementChild.setAttribute('fill','transparent');
  for(const line of svg.querySelectorAll('line[stroke="#172739"]'))line.setAttribute('opacity','.44');
  const sky=draw(svg,'g',{'pointer-events':'none'});
  svg.prepend(sky);
  let seed=173;
  const rnd=()=>((seed=seed*16807%2147483647)/2147483647);
  for(let i=0;i<820;i++)draw(sky,'circle',{cx:rnd()*1250-210,cy:rnd()*800-150,r:rnd()*.95+.14,fill:i%3?'#bbdaff':'#f3ceaa',opacity:rnd()*.65+.12});
  const defs=draw(svg,'defs',{});
  const halo=draw(defs,'radialGradient',{id:'star-halo'});
  draw(halo,'stop',{offset:0,'stop-color':'#7bc7ff','stop-opacity':.58});
  draw(halo,'stop',{offset:1,'stop-color':'#5389ff','stop-opacity':0});
  for(const {x,y,n,c,r} of labels){
   const node=svg.querySelector('[data-system="'+n.id+'"]'),unknown=n.level==='unknown';
   const tint=unknown?'#9cc6f8':c;
   const gradient=draw(defs,'radialGradient',{id:'orb'+n.id,cx:'.33',cy:'.28',r:'.78'});
   for(const [offset,color] of [[0,'#fff'],[.45,tint],[1,'#132849']])draw(gradient,'stop',{offset,'stop-color':color});
   const glow=draw(node,'circle',{cx:x,cy:y,r:r+12,fill:'url(#star-halo)'});
   node.prepend(glow);
   if(!node.querySelector('text'))draw(node,'circle',{cx:x,cy:y,r:r-.5,fill:'url(#orb'+n.id+')'});
   if(unknown&&selected!==n.id)draw(node,'text',{x:x+10,y:y+4,fill:'#aac3df','font-size':11},n.id);
   if(n.id===selected)draw(node,'circle',{cx:x,cy:y,r:r+9,fill:'none',stroke:'#76fff0','stroke-width':1.5,class:'sc-beacon','pointer-events':'none'});
  }
 };
 const icons={travel:'M3 11 21 3 13 21 10 14Z M10 14 21 3',refuel:'M12 2 Q5 11 5 15 A7 7 0 0 0 19 15 Q19 11 12 2Z M9 15 Q9 18 12 18',survey:'M3 12H21 M12 3V21 M4 12A8 8 0 1 0 20 12A8 8 0 1 0 4 12',settlement:'M3 20V9L12 3 21 9V20H3 M9 20V13H15V20',other:'M3 7 12 2 21 7 12 12Z M3 12 12 17 21 12 M3 17 12 22 21 17'};
 function decorate(card,q){
  const key=q.workspace==='Settlement'?'settlement':q.kind;
  card.style.setProperty('--accent',({travel:'#5fe9d2',refuel:'#ffbf68',survey:'#72c9ff',settlement:'#bca4ff'})[key]||'#8bcfff');
  const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');
  icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');
  scene.draw(icon,'path',{d:icons[key]||icons.other,fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linejoin':'round'});
  card.firstChild.prepend(icon);
 }
 function turn(frame,p,state,live,busy){
  scene.svg.querySelector('[data-course]')?.remove();
  polity=p?.polity??state.configuration.polity;
  captain=frame.captains.find(c=>c.polity===polity);
  const clock=frame.state.origins.clock;
  const routes=new Map((p?.actions||[]).filter(a=>a.kind==='travel').map(a=>[a.order.target,a.order]));
  for(const node of scene.svg.querySelectorAll('[data-system]')){
   const order=routes.get(Number(node.dataset.system)),title=node.querySelector('title');
   if(!title)continue;
   title.dataset.base??=title.textContent;
   title.textContent=title.dataset.base+(live&&order?' · '+order.ticks+' clocks · '+order.fuel+' fuel':'');
  }
  const mode=!live?'REPLAY':p?.finished?'COMPLETE':busy?'RESOLVING':p?.boundary?'ADVANCE TIME':'YOUR TURN';
  flight.replaceChildren(el('strong',mode),el('span','Clock '+clock+' / '+state.configuration.clocks),
   el('span',captain?.activity?.kind==='travel'?'En route → '+captain.activity.to:'System '+(captain?.systemId??'—')),
   el('span','Fuel  '+(captain?.fuel??'—')));
  if(lastStep!==frame.step){
   panel.scrollTop=0;
   if(lastStep!==undefined&&!matchMedia('(prefers-reduced-motion: reduce)').matches)flight.animate([{background:'#226772'},{background:'#0c192b'}],{duration:650});
   lastStep=frame.step;
  }
  const ship=scene.svg.querySelector('[data-captain="'+captain?.id+'"]');
  if(ship){
   const x=Number(ship.dataset.mapX),y=Number(ship.dataset.shipY);
   if(live&&priorLive&&previousShip?.id===captain.id&&previousShip.step<frame.step&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
    ship.animate([{transform:`translate(${previousShip.x-x}px,${previousShip.y-y}px)`},{transform:'translate(0,0)'}],{duration:530,easing:'ease-out'});
   }
   previousShip={id:captain.id,step:frame.step,x,y};
  }else previousShip=null;
  if(!live)drawer.hidden=false;
  else if(priorLive===false)drawer.hidden=true;
  priorLive=live;
  toggle.setAttribute('aria-expanded',String(!drawer.hidden));
 }
 function route(order,action){
  const {svg,draw,points}=scene;
  svg.querySelector('[data-course]')?.remove();
  action.querySelector('.sc-course')?.remove();
  const a=points.get(captain?.systemId),b=points.get(order.target);
  if(!a||!b)return;
  const g=draw(svg,'g',{'data-course':order.target,'pointer-events':'none',stroke:'#6af5d7',fill:'none'});
  draw(g,'line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],'stroke-dasharray':'6 6','stroke-width':1.8,class:'sc-route'});
  draw(g,'circle',{cx:b[0],cy:b[1],r:12,'stroke-width':2});
  const note=el('p','Projected fuel at arrival · '+(captain.fuel-order.fuel), 'sc-course');
  note.setAttribute('aria-live','polite');action.querySelector('button').before(note);
 }
 return {turn,route,decorate};
}
