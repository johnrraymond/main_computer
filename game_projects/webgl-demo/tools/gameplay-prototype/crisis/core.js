/* SC01 isolated playable crisis mock. Authoritative turns; no production dependencies. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.Crisis=api;})(globalThis,function(){'use strict';
const copy=x=>JSON.parse(JSON.stringify(x));
const places={origin:'Origin Station',crossroads:'Crossroads',relay:'Listening Relay',harbor:'Harbor Station',depot:'Frontier Depot'};
const routes={origin:{crossroads:2,relay:1},crossroads:{origin:2,harbor:1,relay:1},relay:{origin:1,crossroads:1,depot:1},depot:{relay:1,harbor:2},harbor:{crossroads:1,depot:2}};
const deadline=12;
function start(seed=1){if(![1,2].includes(seed))throw Error('Unknown scenario');return {schema:'sc01.crisis.v1',seed,turn:0,ship:{loc:'origin',hull:100,shield:30,fuel:9,credits:24,aid:0,crew:8,range:'far'},freighter:{loc:'crossroads',hull:65,cargo:3,status:'threatened',crew:24},raider:{loc:'crossroads',hull:55,shield:10,status:'active',risk:seed===1?0.6:1.8,boarding:0},station:{aid:0,status:'critical',population:120},patrol:{loc:'harbor',status:'blockade',reason:seed===1?'forged':'genuine'},knowledge:{distress:true,manifest:false,intercept:false,convoy:null,patrol:null},escort:false,aftermath:{disposition:'none',nextObjective:null},finished:false,events:[]};}
function log(s,text,kind='public'){s.events.push({turn:s.turn,text,kind});}
function resolve(s,outcome){s.freighter.status=outcome;s.knowledge.convoy=s.ship.loc==='crossroads'?outcome:s.knowledge.convoy;}
function actions(s){if(s.finished)return [];const p=s.ship,f=s.freighter,r=s.raider,a=[];const add=(id,label,detail)=>a.push({id,label,detail});
for(const [loc,cost] of Object.entries(routes[p.loc]))if(p.fuel>=cost)add('jump:'+loc,'Jump to '+places[loc],cost+' fuel · 1 turn'+(s.escort?' · convoy follows':''));
if(p.loc==='crossroads'&&f.status==='threatened'&&r.status==='active'){
if(!s.knowledge.manifest)add('hail','Authenticate distress / hail captains','Learn cargo and immediate intent; boarding clock advances.');
if(p.credits>=12)add('bribe','Offer 12 credits','Raider weighs profit against danger; payment only on acceptance.');
if(p.range==='far')add('close','Close and screen the freighter','Enter weapons range; expose your ship to retaliation.');
else{add('fire','Fire on raider','25 damage; retaliation may damage both ships.');if(p.shield>=8)add('jam','Jam boarding transporter','Halt boarding this turn; shield power consumed.');if(r.hull<=20)add('demand','Demand surrender','Threat of destruction may force withdrawal.');add('rescue','Evacuate freighter crew','Save crew, abandon cargo and station supplies.');}
}
if(p.loc==='crossroads'&&f.status==='safe'&&f.loc==='crossroads'&&!s.escort)add('escort','Take freighter under escort','Convoy follows next jump; supplies remain aboard.');
if(p.loc==='relay'&&!s.knowledge.intercept)add('scan','Decode patrol orders','Discover whether blockade credentials are genuine.');
if(p.loc==='depot'&&p.credits>=12&&p.aid===0)add('buy','Buy emergency life-support cells','12 credits; 2 supply units.');
if(['origin','depot','harbor'].includes(p.loc)&&p.fuel<12&&p.credits>=4)add('fuel','Refuel','4 credits · +4 fuel (max 12).');
if(p.loc==='harbor'){
if(s.patrol.status==='blockade'&&s.knowledge.intercept)add('challenge','Present authenticated orders','Forged orders can be overturned; genuine ones cannot.');
if(s.patrol.status==='blockade'&&p.credits>=8)add('fee','Pay emergency inspection fee','8 credits; patrol opens route.');
if(s.patrol.status==='open'&&(p.aid>0||(f.loc==='harbor'&&f.cargo>0&&f.status==='safe'))&&s.station.status==='critical')add('deliver','Deliver life-support supplies','Transfer cargo to station; at least 2 units needed.');
if(s.station.status==='saved'&&s.knowledge.patrol==='forged'&&s.aftermath.disposition==='none'){add('expose','Broadcast the forged orders','Keep the evidence public; pursue the unknown source. No payment.');add('seal','Submit evidence under seal','Accept 8 credits for official handling; carry an emergency dispatch.');}
if(s.station.status==='saved')add('finish','Conclude operation','Record surviving crew, supplies, political and financial consequences.');}
add('wait','Hold position','One turn passes. Autonomous actors continue.');return a;}
function damage(s,n){let p=s.ship,d=Math.min(p.shield,n);p.shield-=d;p.hull=Math.max(0,p.hull-(n-d));}
function step(before,id){if(!actions(before).some(a=>a.id===id))throw Error('Illegal action: '+id);const s=copy(before),p=s.ship,f=s.freighter,r=s.raider;s.turn++;let jam=false;log(s,'Order: '+actions(before).find(a=>a.id===id).label);
if(id.startsWith('jump:')){const to=id.slice(5),from=p.loc;p.fuel-=routes[from][to];p.loc=to;p.range='far';if(s.escort&&f.loc===from){f.loc=to;if(to==='harbor')s.escort=false;log(s,'Freighter follows your jump.');}}
else if(id==='hail'){s.knowledge.manifest=true;log(s,'Freighter: 24 crew, 3 life-support cells for Harbor. Raider demands cargo or payment.');}
else if(id==='bribe'){const utility=f.cargo*6-r.risk*(p.range==='far'?4:12);if(12>=utility){p.credits-=12;r.status='withdrawn';resolve(s,'safe');log(s,'Raider accepts your offer and breaks contact.');}else log(s,'Raider rejects payment and continues boarding preparations.');}
else if(id==='close'){p.range='near';damage(s,15);log(s,'Raider opens fire as you cross its firing arc.');}
else if(id==='fire'){let d=Math.min(25,r.shield);r.shield-=d;r.hull=Math.max(0,r.hull-(25-d));if(r.hull===0){r.status='destroyed';resolve(s,'safe');log(s,'Raider destroyed. Freighter is free.');}else{damage(s,20);f.hull=Math.max(0,f.hull-5);log(s,'Exchange of fire: raider damaged; your ship and freighter take fire.');if(r.hull<=20&&r.risk>1){r.status='withdrawn';resolve(s,'safe');log(s,'Risk-averse raider withdraws.');}}}
else if(id==='jam'){p.shield=Math.max(0,p.shield-8);jam=true;log(s,'Transporter jammed for this turn.');}
else if(id==='demand'){if(r.hull<=20){r.status='withdrawn';resolve(s,'safe');log(s,'Raider withdraws rather than risk its ship.');}}
else if(id==='rescue'){p.crew+=f.crew;f.crew=0;f.cargo=0;r.status='withdrawn';resolve(s,'abandoned');log(s,'Freighter crew rescued, but relief cargo lost.');}
else if(id==='escort'){s.escort=true;log(s,'Escort commitment accepted.');}
else if(id==='scan'){s.knowledge.intercept=true;s.knowledge.patrol=s.patrol.reason;log(s,s.patrol.reason==='forged'?'Orders were forged. Present the authentication failure to Harbor patrol.':'Orders are authentic. Patrol will require inspection payment.');}
else if(id==='buy'){p.credits-=12;p.aid=2;log(s,'Emergency cells loaded.');}
else if(id==='fuel'){p.credits-=4;p.fuel=Math.min(12,p.fuel+4);}
else if(id==='challenge'){if(s.patrol.reason==='forged'){s.patrol.status='open';log(s,'Patrol revokes forged orders and opens Harbor.');}else log(s,'Patrol confirms authentic blockade; inspection still required.');}
else if(id==='fee'){p.credits-=8;s.patrol.status='open';log(s,'Patrol clears emergency cargo.');}
else if(id==='deliver'){let amount=p.aid;p.aid=0;if(f.loc==='harbor'&&f.status==='safe'){amount+=f.cargo;f.cargo=0;}s.station.aid+=amount;if(s.station.aid>=2){s.station.status='saved';log(s,'Life support restored. 120 inhabitants survive.');}else log(s,'Insufficient relief supplies.');}
else if(id==='expose'){s.aftermath={disposition:'public',nextObjective:'Investigate the source of the forged blockade orders'};log(s,'Evidence broadcast. A new investigation opens; the source remains unknown.');}
else if(id==='seal'){p.credits+=8;s.aftermath={disposition:'sealed',nextObjective:'Carry the official dispatch to Origin Station'};log(s,'Evidence submitted under seal. You receive 8 credits and a dispatch commission.');}
else if(id==='finish'){s.finished=true;}
// Independent actors advance on each turn, including when player is elsewhere.
if(f.status==='threatened'&&r.status==='active'&&s.turn>=2&&!jam){r.boarding++;if(p.loc==='crossroads')log(s,'Raider boarding preparation '+r.boarding+'/6.');if(r.boarding>=6){f.hull=Math.max(0,f.hull-20);f.cargo=0;resolve(s,'raided');r.status='withdrawn';if(p.loc==='crossroads')log(s,'Raider seizes relief cargo and leaves.');}}
if(f.status==='safe'&&!s.escort&&f.loc==='crossroads'&&before.freighter.status==='safe'&&id!=='escort'){f.loc='harbor';if(p.loc==='harbor')log(s,'Freighter arrives independently at Harbor.');}
if(p.loc==='harbor'){s.knowledge.convoy=f.loc==='harbor'?f.status:s.knowledge.convoy;log(s,'Harbor patrol: '+s.patrol.status+'.');}
if(s.turn>=deadline&&s.station.status==='critical'){s.station.status='lost';log(s,'Harbor life support fails. The relief deadline has passed.');}
if(p.hull===0||s.station.status==='lost'||s.turn>=deadline+2)s.finished=true;
return s;}
function observe(s){const p=s.ship,f=s.freighter,r=s.raider;return {turn:s.turn,remaining:Math.max(0,deadline-s.turn),ship:copy(p),station:copy(s.station),convoy:s.knowledge.convoy,escort:s.escort,patrol:p.loc==='harbor'?s.patrol.status:null,intel:s.knowledge.patrol,contacts:p.loc==='crossroads'?[...(f.loc==='crossroads'?[{name:'Relief freighter',hull:f.hull,status:f.status}]:[]),...(r.status==='active'?[{name:'Raider',hull:r.hull,status:'Boarding '+r.boarding+'/6'}]:[])]:p.loc==='harbor'?[{name:'Harbor',status:s.station.status},{name:'Patrol',status:s.patrol.status},...(f.loc==='harbor'?[{name:'Relief freighter',hull:f.hull,status:f.status}]:[])]:[],actions:actions(s),aftermath:copy(s.aftermath),finished:s.finished,log:s.events.map(e=>({turn:e.turn,text:e.text})),places:copy(places),routes:copy(routes),manifest:s.knowledge.manifest};}
return {start,step,observe,actions};});
