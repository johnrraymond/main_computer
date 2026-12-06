/* SC00 visual projection: diagrams only, no world mutation or simulated positions. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.SC00View=api;})(globalThis,function(){
'use strict';
const systems=[{id:'origin',label:'Origin',x:77,y:77},{id:'crossroads',label:'Crossroads',x:283,y:77},{id:'harbor',label:'Harbor',x:180,y:156}];
const links=[{a:'origin',b:'crossroads',fuel:2,x:180,y:62},{a:'crossroads',b:'harbor',fuel:1,x:254,y:131},{a:'harbor',b:'origin',fuel:3,x:105,y:131}];
function project(o){
 const points={station:[310,105],freighter:[310,58],raider:[310,158]};
 const contacts=o.contacts.map(c=>({...c,x:points[c.kind][0],y:points[c.kind][1]}));
 const objective=o.contract.dispatch==='accepted'?'Deliver dispatch to Origin':o.contract.escort==='accepted'?'Escort freighter to Harbor':o.contract.dispatch==='delivered'?'Dispatch delivered — free navigation':o.contract.settlement==='done'?'Accept a new dispatch at Harbor':o.knowledge.outcome?'Debrief at Harbor':'Investigate the distress call, or continue your journey';
 return {systems:systems.map(s=>({...s,current:s.id===o.ship.location,distress:s.id==='crossroads'&&o.knowledge.distress&&!o.knowledge.outcome})),links:links.map(l=>({...l})),contacts,objective,ship:{hull:o.ship.hull,fuel:o.ship.fuel},location:o.location};
}
const ns='http://www.w3.org/2000/svg';
function draw(doc,host,view){
 const make=(tag,attrs={},t)=>{const n=doc.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,String(v)));if(t!==undefined)n.textContent=t;return n;};
 const add=(p,tag,attrs,t)=>{const e=make(tag,attrs,t);p.append(e);return e;};
 const text=(p,x,y,t,fill='#aebdc5',size=12,anchor='middle')=>add(p,'text',{x,y,fill,'font-size':size,'text-anchor':anchor},t);
 const svg=(w,h,label)=>make('svg',{viewBox:`0 0 ${w} ${h}`,role:'img','aria-label':label,class:'display-svg'});
 const map=svg(360,196,'Navigation diagram, fuel costs on routes, current system highlighted');
 for(const l of view.links){const a=view.systems.find(s=>s.id===l.a),b=view.systems.find(s=>s.id===l.b);add(map,'line',{x1:a.x,y1:a.y,x2:b.x,y2:b.y,stroke:'#52646f','stroke-dasharray':'5 5'});text(map,l.x,l.y,`${l.fuel} F`,'#9eafb8',11);}
 for(const s of view.systems){add(map,'circle',{cx:s.x,cy:s.y,r:13,fill:s.current?'#75d1d5':'#152632',stroke:s.current?'#b3f5ef':'#79919e','stroke-width':2});if(s.current)add(map,'circle',{cx:s.x,cy:s.y,r:20,fill:'none',stroke:'#75d1d5','stroke-dasharray':'2 4'});if(s.distress)add(map,'circle',{cx:s.x+15,cy:s.y-16,r:4,fill:'#e6b16a'});text(map,s.x,s.y+32,s.label,s.current?'#b3f5ef':'#d1dce1',12);}
 text(map,12,18,'F = fuel cost','#8299a4',10,'start');
 const local=svg(560,225,`Local schematic at ${view.location}. ${view.contacts.map(c=>c.label+' '+c.status).join('; ')||'No contacts'}`);
 for(let x=25;x<560;x+=36)add(local,'line',{x1:x,y1:12,x2:x,y2:211,stroke:'#263a46','stroke-width':.5});for(let y=14;y<225;y+=36)add(local,'line',{x1:10,y1:y,x2:550,y2:y,stroke:'#263a46','stroke-width':.5});
 add(local,'circle',{cx:108,cy:111,r:68,stroke:'#385963',fill:'none','stroke-dasharray':'3 6'});add(local,'circle',{cx:108,cy:111,r:41,stroke:'#385963',fill:'none'});
 add(local,'polygon',{points:'108,86 88,132 108,122 128,132',fill:'#75d1d5',stroke:'#b3f5ef','stroke-width':1.5});text(local,108,151,'YOUR SHIP','#b3f5ef',11);text(local,108,167,`Hull ${view.ship.hull}%`,'#aebdc5',11);
 for(const c of view.contacts){let color=c.kind==='raider'?'#ef9a81':c.kind==='freighter'?'#e3c079':'#a9c4d2';add(local,'line',{x1:179,y1:111,x2:c.x-22,y2:c.y,stroke:'#52646f','stroke-dasharray':'4 5'});if(c.kind==='station'){add(local,'rect',{x:c.x-17,y:c.y-17,width:34,height:34,rx:3,fill:'#12222d',stroke:color,'stroke-width':2});add(local,'circle',{cx:c.x,cy:c.y,r:8,stroke:color,fill:'none'});}else if(c.kind==='freighter'){add(local,'rect',{x:c.x-24,y:c.y-10,width:48,height:20,rx:5,fill:'#12222d',stroke:color,'stroke-width':2});add(local,'rect',{x:c.x-15,y:c.y-5,width:20,height:10,fill:color});}else{add(local,'polygon',{points:`${c.x-22},${c.y} ${c.x+20},${c.y-15} ${c.x+10},${c.y} ${c.x+20},${c.y+15}`,fill:color});}text(local,c.x+38,c.y-3,c.label,color,13,'start');text(local,c.x+38,c.y+13,c.status+(c.hull===undefined?'':` · Hull ${c.hull}%`),'#aebdc5',10,'start');}
 if(!view.contacts.length)text(local,350,111,'No local contacts','#aebdc5',13);
 host.map.replaceChildren(map);host.local.replaceChildren(local);host.objective.textContent=view.objective;
}
return {project,draw};
});
