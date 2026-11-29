/* Desktop-only activity provider and presentation. No provider credentials,
 * mailbox contents or consequential app operations are retained or performed. */
(function(root){
  "use strict";
  const shell=root.__mcelApplicationsShell;
  const area=document.getElementById('mcel-desktop-activity');
  if(!shell||!area)return;
  const el=id=>document.getElementById('desktop-activity-'+id);
  const ui=Object.fromEntries(['summary','kind','icon','card-title','description','action','confirm','dismiss','prev','next','position','refresh'].map(id=>[id,el(id)]));
  const definitions={
    worker:{id:'worker-setup',kind:'Configuration',title:'Configure your Worker',description:'Choose which Hub your computer should participate in, or keep None if you do not want to participate.',app:'worker',task:'hub-choice',action:'Configure Worker'},
    email:{id:'email-setup',kind:'Configuration',title:'Connect your email',description:'Add an email account to send, receive and organize your correspondence.',app:'email',task:'add-account',action:'Add email account'},
    ai:{id:'discover-ai',kind:'Product discovery',title:'Explore AI resources',description:'Review the AI resources available to your applications.',app:'ai-control',action:'Open AI Control'},
    document:{id:'discover-document',kind:'Product discovery',title:'Create a document',description:'Write and edit documents directly within Main Computer.',app:'document',action:'Open Document Editor'},
    tasks:{id:'discover-tasks',kind:'Product discovery',title:'Manage your tasks',description:'Inspect tasks and review their execution status.',app:'task-manager',action:'Open Task Manager'},
  };
  const storageKey='mcel.desktop.activity.preferences.v1';
  let prefs={};try{const value=JSON.parse(root.localStorage.getItem(storageKey)||'{}');if(value&&typeof value==='object'&&!Array.isArray(value))prefs=value;}catch(_){}
  function store(){try{root.localStorage.setItem(storageKey,JSON.stringify(prefs));}catch(_){}}
  const providers=new Map();
  const states=new Map();
  let cards=[],current=0,manuallyBrowsed=false,controller=null,timer=null,disposed=false,loading=false;
  const isDesktop=()=>shell.getActive()==='desktop'&&!document.hidden;
  const available=new Set(shell.availableApplications());
  function register(id,observe){if(providers.has(id)||typeof observe!=='function')throw Error('Duplicate or invalid activity provider');providers.set(id,observe);}
  function notify(id,app,title,description,action,task){return {id,kind:'Notification',app,title,description,action,task};}
  function visible(card){return available.has(card.app)&&!(prefs[card.id]>Date.now());}
  function render(){
    const old=cards[current]?.id;
    const observed=[...states.values()].flat();
    cards=[...observed.filter(c=>c.kind==='Notification'),...observed.filter(c=>c.kind!=='Notification'),definitions.ai,definitions.document,definitions.tasks].filter(visible);
    const retained=cards.findIndex(c=>c.id===old);current=manuallyBrowsed?(retained>=0?retained:Math.min(current,Math.max(0,cards.length-1))):0;
    const card=cards[current];
    const count=kind=>cards.filter(c=>c.kind===kind).length;
    ui.summary.textContent=(loading?'Checking configuration · ':'')+`${count('Configuration')} setup · ${count('Notification')} notifications · ${count('Product discovery')} hints`;
    ui.kind.textContent=card?.kind||'All caught up';
    ui['card-title'].textContent=card?.title||'Your workspace is ready';
    ui.description.textContent=card?.description||'Use the application groups to get started. Refresh to check for new activities.';
    ui.icon.replaceChildren();
    const svg=card&&document.querySelector('.desktop-icon[data-app="'+card.app+'"] .desktop-glyph-svg');
    if(svg){const copy=svg.cloneNode(true);copy.removeAttribute("data-mcel-icon-id");copy.removeAttribute("data-mcel-icon-family");ui.icon.append(copy);}
    ui.icon.hidden=!svg;
    ui.action.hidden=!card;ui.dismiss.hidden=!card;ui.confirm.hidden=!(card?.id==='worker-setup'&&card.canKeepNone);
    if(card){ui.action.textContent=card.action+' →';ui.action.href='/applications/'+card.app+(card.task?'?mcel-task='+card.task:'');ui.dismiss.textContent=card.kind==='Product discovery'?'Dismiss hint':'Remind me later';}
    else ui.action.removeAttribute('href');
    ui.position.textContent=cards.length?`${current+1} of ${cards.length}`:'No pending cards';
    ui.prev.disabled=ui.next.disabled=cards.length<2;
    ui.refresh.disabled=loading;
  }
  function move(delta){if(cards.length){manuallyBrowsed=true;current=(current+delta+cards.length)%cards.length;render();}}
  // Keep the selected ID when provider results change, but allow manual movement.
  ui.prev.addEventListener('click',()=>move(-1));ui.next.addEventListener('click',()=>move(1));
  area.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();move(e.key==='ArrowLeft'?-1:1);}});
  ui.action.addEventListener('click',e=>{const card=cards[current];if(!card||e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();shell.select(card.app,true,card.task||null);});
  ui.dismiss.addEventListener('click',()=>{const card=cards[current];if(!card)return;prefs[card.id]=card.kind==='Product discovery'?Number.MAX_SAFE_INTEGER:Date.now()+86400000;store();render();});
  ui.confirm.addEventListener('click',()=>{const card=cards[current];if(card?.id!=='worker-setup'||!card.canKeepNone)return;prefs.keepNone=true;store();states.set('worker',[]);render();});
  async function json(path,signal,body){const options={signal,credentials:'same-origin',cache:'no-store'};if(body){options.method='POST';options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(body);}const response=await root.fetch(path,options);const data=await response.json();if(!response.ok||data?.ok!==true)throw Error('Activity observation unavailable');return data;}
  register('worker',async signal=>{
    const d=await json('/api/applications/worker/mcel-observation',signal);
    if(d.schema!=='mcel.worker.observation.v1'||!['none','mainnet','testnet','test','dev','slh'].includes(d.hubChoice))throw Error('Unverified Worker observation');
    if(d.hubChoice!=='none'){delete prefs.keepNone;store();return [];}
    return d.hubChoiceConfigured||prefs.keepNone?[]:[{...definitions.worker,canKeepNone:true}];
  });
  register('email',async signal=>{
    let d=await json('/api/applications/email',signal,{action:'read-start',request:{action:'status'}});
    for(let i=0;i<60;i++){
      const result=d.result;
      if(result?.senders&&typeof result.senders==='object'&&!Array.isArray(result.senders)&&Object.keys(result.senders).length)return [];
      if(d.done){if(result?.senders&&Object.keys(result.senders).length===0&&['gofer','atomic'].every(x=>result.observed_sources?.includes(x))&&!Object.keys(d.errors||{}).length)return [definitions.email];throw Error('Incomplete email inventory');}
      if(typeof d.job!=='string')throw Error('Invalid inventory job');
      await new Promise(resolve=>root.setTimeout(resolve,500));if(signal.aborted)return [];
      d=await json('/api/applications/email',signal,{action:'read-poll',job:d.job});
    }
    throw Error('Email inventory pending');
  });
  const failures={worker:()=>notify('worker-unavailable','worker','Worker status unavailable','Main Computer could not verify the Worker configuration. Open Worker to review its status.','Open Worker','hub-choice'),email:()=>notify('email-unavailable','email','Email inventory unavailable','Main Computer could not verify your email accounts. Open Email to review the connection.','Open Email')};
  async function refresh(){
    if(disposed||!isDesktop()||controller)return;
    // The candidate fixture uses about:blank; never make network calls there.
    if(!/^https?:$/.test(location.protocol)){render();return;}
    const run=new AbortController();controller=run;loading=true;render();
    const timeout=root.setTimeout(()=>run.abort(),35000);
    await Promise.all([...providers].map(async([id,observe])=>{
      try{const result=await observe(run.signal);if(controller===run&&!run.signal.aborted)states.set(id,result);}
      catch(_){if(controller===run&&failures[id])states.set(id,[failures[id]()]);}
      if(controller===run&&!run.signal.aborted)render();
    }));
    root.clearTimeout(timeout);
    if(controller===run){controller=null;loading=false;render();}
  }
  function pause(){if(controller){const run=controller;controller=null;run.abort();}loading=false;}
  root.addEventListener('mcel-shell-selection',()=>{if(isDesktop())void refresh();else pause();});
  document.addEventListener('visibilitychange',()=>{if(isDesktop())void refresh();else pause();});
  ui.refresh.addEventListener('click',()=>void refresh());
  timer=root.setInterval(()=>void refresh(),60000);
  root.addEventListener('pagehide',()=>{disposed=true;pause();root.clearInterval(timer);},{once:true});
  // Initial configuration is unknown until an authenticated observation succeeds.
  render();void refresh();
})(window);
