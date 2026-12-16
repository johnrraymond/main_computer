"use strict";
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'space-captain',title:'Space Captain'},dsl=>{
 const text=dsl.field.text();
 const view=dsl.state.rendererLocal('application-view',text.oneOf(['current-game','current-configuration']),{initial:'current-game'});
 const switchView=dsl.intent.selectView('switch-application-view',view);
 const rows=dsl.field.list(dsl.field.record({id:text,title:text,detail:text,value:text}),{key:'id'});
 const status=dsl.state.derived('map-status',text);
 const detail=dsl.state.derived('system-detail',rows);
 const integer=dsl.field.integer();
 const civilizationFields={id:text,title:text,color:text,hasPrevious:dsl.field.boolean(),
   territory:integer,territoryDelta:integer,fleet:integer,fleetDelta:integer,technology:integer,technologyDelta:integer,capacity:integer,capacityDelta:integer,legitimacy:integer,legitimacyDelta:integer,unrest:integer,unrestDelta:integer,energy:integer,energyDelta:integer};
 const civilizationRows=dsl.field.list(dsl.field.record(civilizationFields),{key:'id'});
 const civ=dsl.state.derived('civilizations',civilizationRows);
 const activity=dsl.state.derived('activity',rows);
 const read=dsl.capability.external('game-observation',{risk:'external-read',description:'Read-only projection of an immutable native game receipt'});
 const fields=[['map-status',status,text],['system-detail',detail,rows],['civilizations',civ,civilizationRows],['activity',activity,rows]];
 const intents=fields.map(([name,state,result])=>{read.operation(name,'read'+name.split('-').map(s=>s[0].toUpperCase()+s.slice(1)).join(''),{result});return dsl.intent.capabilityRequest('read-'+name,read,{operation:name,resultTo:state});});
 const list=(name,state)=>dsl.surface.collection(name,{state,key:'id',fields:['title','detail','value']});
 const surface=dsl.surface.bindHtml('application',{bindings:{navigation:[dsl.surface.action('choose-application-view',{intent:switchView})],galaxy:[dsl.surface.text('map-status',{value:status})],inspection:[list('system-detail',detail)],civilizations:[dsl.surface.collection('civilization-list',{state:civ,key:'id',fields:['title','territory','fleet','technology','capacity','legitimacy','unrest','energy']})],activity:[list('activity-list',activity)]},relations:[dsl.surface.relate('inspection','contextual-to','galaxy')]});
 return {states:[view,...fields.map(x=>x[1])],capabilities:[read],intents:[switchView,...intents],surfaces:[surface]};
});
