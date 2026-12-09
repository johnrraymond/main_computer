/* Read-only attachment to the existing SC07AB laboratory renderer.
 * s is always a clone of a verified recorded state. No execute/tick calls. */
'use strict';
(() => {
  const smoke = window.SC08Smoke || null;
  const live = smoke && smoke.mode !== 'replay';
  const player = live && smoke.mode === 'player';
  const sim = live && smoke.mode === 'sim';
  const controls = document.querySelector('header .controls');
  controls.hidden = true; controls.style.display = 'none';
  for (const id of ['scenario','seed','restart','advance','advance5','refA','refB','execute','delegate','mode','orders']) {
    $(id).disabled = true; $(id).onchange = null; $(id).onclick = null;
  }
  document.querySelector('header .tag').textContent='SPACE CAPTAIN · GS01 · RECORDED CAMPAIGN';
  document.querySelector('header h1').textContent='Strategic laboratory — campaign replay';
  document.querySelector('header p').textContent='Read-only playback of the authoritative experiment. No model calls and no new orders.';
  const panel=document.createElement('section');panel.className='panel';panel.style.margin='12px 24px';
  panel.innerHTML=`<div class="controls"><label>Recorded campaign<select id="rp-run"></select></label><button id="rp-load">Open / refresh campaign</button><button id="rp-list">Refresh list</button><button id="rp-prevturn">Previous turn</button><button id="rp-prev">Previous order</button><button id="rp-play">Play</button><button id="rp-next">Next order</button><button id="rp-nextturn">Next turn</button><label>Playback speed<select id="rp-speed"><option value="900">1×</option><option value="300">3×</option><option value="100">9×</option></select></label></div><label>Recorded state<input id="rp-seek" type="range" min="0" max="0" value="0" style="width:100%"></label><p id="rp-position"></p><p id="rp-integrity"></p><details open><summary>Recorded decision and plan commitments</summary><pre id="rp-decision" style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto"></pre></details>`;
  document.querySelector('header').after(panel);
  let data=null, index=0, timer=null, request=0, follow=!!live, session=null, polling=false, pending=false;
  if(smoke){
    document.querySelector('header .tag').textContent='SPACE CAPTAIN · SMALL WORLD · '+smoke.mode.toUpperCase();
    document.querySelector('header h1').textContent='Strategic laboratory — '+(sim?'autonomous game':player?'player game':'campaign replay');
    document.querySelector('header p').textContent=sim?'Watch both civilizations develop. Pause the simulation independently of recorded playback.':player?'Issue orders in the shared game, or delegate the current institution. Every order and economic tick is recorded.':'Read-only playback of the authoritative game. No inference or new orders.';
    const livePanel=document.createElement('div');livePanel.className='controls';
    livePanel.innerHTML=`<button id="rp-follow">${follow?'Following live':'Follow latest'}</button><span id="rp-session" role="status"></span>${sim?'<button id="rp-sim-pause">Pause simulation</button><button id="rp-sim-resume">Resume simulation</button><button id="rp-sim-step">Single simulation step</button>':''}${player?'<button id="rp-current">Select current institution</button><button id="rp-advance">Delegate rest of turn</button>':''}`;
    panel.insertBefore(livePanel,panel.firstChild);
  }
  const el=id=>document.getElementById('rp-'+id);
  async function get(path){const r=await fetch(path,{cache:'no-store'});const j=await r.json();if(!r.ok)throw Error(j.error||r.status);return j;}
  function pause(){if(timer!==null)clearInterval(timer);timer=null;el('play').textContent='Play';}
  function error(e){pause();status('Replay refused: '+e.message);el('integrity').textContent='Replay refused: '+e.message;}
  function view(i){
    if(!data)return;
    index=Math.max(0,Math.min(data.frames.length-1,i));
    const f=data.frames[index];s=L.copy(f.state);reference=true;
    // The native laboratory normally has six polities; the test has three.
    const prev=$('polity').value;
    $('polity').innerHTML=s.polities.map(q=>option(q.id,q.name)).join('');
    $('polity').value=s.polities.some(q=>String(q.id)===prev)?prev:'0';
    $('legend').innerHTML=s.polities.map(q=>`<span><i class="dot" style="background:${colors[q.id]}"></i>${esc(q.name)}</span>`).join('');
    policies=s.polities.map(q=>data.spec.policies[String(q.id)]);
    $('mode').innerHTML=[...new Set(policies)].map(p=>option(p,p)).join('');
    if(!s.systems[selected])selected=0;
    render();
    main.hidden=false;main.style.display='grid';
    for(const id of ['polity','role','systemPicker','yaw','tilt','overlay','observer'])$(id).disabled=false;
    for(const id of ['execute','delegate','advance','advance5','refA','refB','mode','orders'])$(id).disabled=true;
    el('seek').value=String(index);
    el('position').textContent=`${data.run} · state ${index}/${data.verifiedSteps} · completed turns ${s.t}/${data.spec.turns} · ${f.kind==='tick'?'economic tick':f.kind==='initial'?'initial world':'recorded order'}`;
    status((live?(sim?'Autonomous game':'Player game'):'Replay only')+' — '+(data.complete?'completed campaign':'committed state history'));
    if(player)updatePlayer();
    const d=f.decision;
    el('decision').textContent=JSON.stringify(d?{actor:s.actors[d.actor].role,polity:s.polities[s.actors[d.actor].p].name,policy:d.policy,appliedPolicy:d.appliedPolicy,source:d.source,order:d.receipt.order,selectedKey:d.selected,legalActions:d.legalCount,modelCalls:d.modelCalls,decisionSeconds:d.decisionSeconds,geometricGate:d.composition?.gate,goal:d.goal,selectedPlan:d.selectedPlan,planEvents:d.planEvents,pendingCommitments:Object.values(f.memory)}:{event:f.kind,pendingCommitments:Object.values(f.memory)},null,2);
  }
  async function load(){
    pause();const id=++request,run=el('run').value,old=data?.run===run?index:0;
    if(!run)return;
    try{
      const next=await get('/api/replay?run='+encodeURIComponent(run));if(id!==request)return;
      data=next;el('seek').max=String(data.verifiedSteps);el('integrity').textContent=data.verification;
      view(follow?data.verifiedSteps:old);
    }catch(e){if(id===request){data=null;main.hidden=true;main.style.display='none';el('seek').max='0';el('position').textContent='No verified campaign loaded';el('integrity').textContent='';el('decision').textContent='';error(e);}}
  }
  async function list(){
    try{const old=el('run').value,rows=await get('/api/campaigns');el('run').innerHTML=rows.map(r=>option(r.run,`${r.run} · ${r.turns} turns · ${r.status}`)).join('');if(rows.some(r=>r.run===old))el('run').value=old;else if(rows.some(r=>r.run==='supply-F'))el('run').value='supply-F';return rows.length;}catch(e){error(e);return 0;}
  }
  const stride=()=>data?.stepsPerTurn||19;
  function setFollow(v){follow=v;if(smoke)el('follow').textContent=v?'Following live':'Follow latest';}
  function currentActor(){if(!data||data.complete)return null;const j=data.verifiedSteps%stride();return j===stride()-1?null:(j+Math.floor(data.verifiedSteps/stride()))%(stride()-1);}
  function updatePlayer(){
    if(!player)return;
    const a=currentActor(), latest=data&&index===data.verifiedSteps&&!pending&&!data.complete;
    const ready=latest&&a!==null&&actorId()===a;
    $('execute').disabled=!ready;$('delegate').disabled=!ready;$('orders').disabled=!ready;
    el('current').disabled=!latest||a===null;el('advance').disabled=!latest;
  }
  async function command(cmd,extra={}){
    if(pending)return;pending=true;if(player)updatePlayer();
    try{const r=await fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({command:cmd,step:data?.verifiedSteps,...extra})});const j=await r.json();if(!r.ok)throw Error(j.error||r.status);session=j;if(player){setFollow(true);await load();selectCurrent();}updateSession();}
    catch(e){if(smoke)el('session').textContent='Command refused: '+e.message;}
    finally{pending=false;if(player)updatePlayer();}
  }
  function selectCurrent(){const a=currentActor();if(a!==null&&data&&index===data.verifiedSteps){$('polity').value=String(s.actors[a].p);$('role').value=s.actors[a].role;render();}}
  function updateSession(){if(!smoke||!session)return;el('session').textContent=`${session.status||'Replay'}${session.busy?' · decision in progress':''}${session.paused?' · pause requested':''}${session.error?' · '+session.error:''}`;
    if(sim){const done=session.status==='COMPLETE'||session.status==='FAILED';el('sim-pause').disabled=done||session.paused;el('sim-resume').disabled=done||!session.paused;el('sim-step').disabled=done||!session.paused||session.busy;}}
  async function poll(){if(!smoke||polling||pending)return;polling=true;try{if(live){session=await get('/api/session');updateSession();}if(follow){const rows=await get('/api/campaigns'),row=rows.find(r=>r.run===el('run').value);if(row&&(!data||row.steps!==data.verifiedSteps))await load();else if(!row&&rows.length){await list();await load();}}}catch(e){el('session').textContent='Live refresh refused: '+e.message;}finally{polling=false;}}
  if(smoke){
    el('follow').onclick=()=>{setFollow(!follow);if(follow){pause();load();}};
    if(sim){el('sim-pause').onclick=()=>command('pause');el('sim-resume').onclick=()=>command('resume');el('sim-step').onclick=()=>command('step');}
    if(player){
      const nativeRender=render;render=function(){nativeRender();updatePlayer();};
      $('polity').onchange=render;$('role').onchange=render;for(const id of ['yaw','tilt','overlay','observer'])$(id).oninput=render;
      el('current').onclick=selectCurrent;el('advance').onclick=()=>command('advance');
      $('execute').onclick=()=>{const a=currentActor(),o=L.actions(s,a)[Number($('orders').value)];if(o)command('issue',{actor:a,key:L.key(o)});};
      $('delegate').onclick=()=>command('delegate',{actor:currentActor()});
    }
    setInterval(poll,1000);
  }
  el('load').onclick=load;el('list').onclick=list;el('run').onchange=load;
  el('prev').onclick=()=>{setFollow(false);pause();view(index-1);};el('next').onclick=()=>{setFollow(false);pause();view(index+1);};
  el('prevturn').onclick=()=>{setFollow(false);pause();view(Math.max(0,Math.floor((index-1)/stride())*stride()));};
  el('nextturn').onclick=()=>{setFollow(false);pause();view((Math.floor(index/stride())+1)*stride());};
  el('seek').oninput=()=>{setFollow(false);pause();view(Number(el('seek').value));};
  el('play').onclick=()=>{setFollow(false);if(timer!==null){pause();return;}if(!data)return;if(index===data.verifiedSteps)view(0);el('play').textContent='Pause';timer=setInterval(()=>{if(index>=data.verifiedSteps){pause();return;}view(index+1);},Number(el('speed').value));};
  el('speed').onchange=()=>{if(timer!==null){pause();el('play').click();}};
  // Do not display an invented initial world before loading the recorded one.
  const main=document.querySelector('main');main.hidden=true;main.style.display='none';
  reference=true;
  // Disable observation callbacks until a real frame has been loaded.
  for(const id of ['polity','role','systemPicker','yaw','tilt','overlay','observer'])$(id).disabled=true;
  list().then(async n=>{if(n){await load();if(player)selectCurrent();}else status('No recorded campaigns yet. Refresh the list after the test writes its initial state.');});
})();
