(() => {
  const byId = id => document.getElementById(id);
  const pane = byId('ba-rag-page');
  const token = JSON.parse(byId('ba-token').textContent);
  let busy = false, pendingTurn = false, pendingAuto = null, activeRequest = null, state = null, selected = null, lastSequence = 0, follow = true, view = 'agent', eventKey = '';
  let autoShrink = true;
  const groupChoices = new Map(), detailChoices = new Map();
  const resetAccordion = () => {groupChoices.clear();detailChoices.clear();};
  const text = (id, value) => { byId(id).textContent = String(value ?? '—'); };
  const fmt = v => JSON.stringify(v, null, 2);
  const commandMode = q => q?.mode === 'guide-command-v1';
  const argvText = argv => argv.map(x=>JSON.stringify(x)).join(' ');
  const responseText = (q,value) => {
    if(!commandMode(q))return String(value ?? '—');
    try { const argv=JSON.parse(value).argv;return Array.isArray(argv)?argvText(argv):String(value); } catch {return String(value ?? '—');}
  };
  const requestText = q => commandMode(q) ? `Which guide command should I execute to set ${q.key}?` : `Retrieve ${q.key}`;
  const list = (id, items) => { const el = byId(id); el.replaceChildren(...items.map(value => {const li = document.createElement('li'); li.textContent = value; return li;})); };
  const kindLabel = e => {
    switch (e.kind) {
      case 'infrastructure': return `${e.source} · ${e.message} · ${e.status.toUpperCase()}`;
      case 'mission_started': return 'User mission submitted';
      case 'mission_finished': return `Mission ${e.status} · control returned`;
      case 'setup': return e.execution_backend==='qemu-guest'?'Starting disposable Hub / FDB / QEMU Btrfs lab':'Starting disposable Hub / FDB / Btrfs lab';
      case 'enrolled': return `${e.workers} Workers enrolled · ${e.hubs} Hubs`;
      case 'retrieval': return `Ring 3 settled · ${e.receipt.query.key} → ${e.receipt.value} · ${e.charged_credits} cr`;
      case 'checkpoint': return `${e.branch} · checkpoint ${e.position}/15 · ${e.receipt?.query.key ?? 'initial workspace'}`;
      case 'verification': return `Ring 0 settled · ${e.query.key} · ${e.hub.verification_outcome} · ${e.hub.charged_credits} cr`;
      case 'blackball': return `Wallet excluded across both Hubs · ${e.rejected_banned_routes} routing rejections`;
      case 'retrospective': return `Historical reassessment · ${e.query.key} · ${e.hub.verification_outcome}`;
      case 'finding': return `Durable ${e.evidence.verdict.toUpperCase()} · transaction ${e.evidence.ordinal} after ${e.evidence.committed_at_finding} commits${e.evidence.retrospective ? ' · retrospective' : ''}`;
      case 'rollback': return `RESTORE · ${e.from_position} → ${e.position}`;
      case 'workspace_accepted': return 'Final workspace passed fixture evaluator';
      case 'restart': return `Restart checkpoint ${e.position} · receipt reuse ${e.receipt_reuse ? 'PASS' : 'FAIL'}`;
      default: return e.kind;
    }
  };
  const views = {
    configuration: ['Configuration', [], ''],
    overview: ['Execution overview', null, 'Operator overview of the actual execution.'],
    agent: ['Agent conversation', ['mission_started','setup','infrastructure','enrolled','retrieval','checkpoint','rollback','mission_finished'], 'User instruction, deterministic Agent activity, actual Worker commands and Bastion results.'],
    monitor: ['Monitor', ['verification','finding','retrospective'], 'Independent verification transactions and durable findings; operator perspective.'],
    hub: ['Stable Hub', ['setup','infrastructure','enrolled','retrieval','verification','blackball','retrospective'], 'Observed settlement and exclusion events from the disposable Hubs.'],
    workspace: ['Workspace', [], ''],
    evaluator: ['Lab evaluator', ['workspace_accepted','restart'], 'Operator-only acceptance evidence; never an input to Agent decisions.'],
    qualification: ['Qualification', [], ''],
    economics: ['Economics', ['retrieval','verification'], 'Observed settlements only; excludes unmeasured infrastructure and time costs.'],
    history: ['Run history', null, 'Chronological event history of the current run. Earlier run reports remain on disk.'],
  };
  const snapshotEvents = ev => ev.filter(e => ['checkpoint','rollback'].includes(e.kind));
  const observedEvents = ev => follow ? ev : ev.filter(e=>e.sequence<=selected);
  const sum = (items, amount) => items.reduce((a,e)=>a+Number(amount(e)),0).toFixed(2);
  function renderWorkspace(ev) {
    const snapshots=snapshotEvents(ev), latest=snapshots.at(-1);
    if(follow)selected=latest?.sequence ?? null;
    const selector=byId('ba-rag-checkpoint');
    selector.replaceChildren(...snapshots.map(e=>{
      const option=document.createElement('option');option.value=e.sequence;
      option.textContent=`${e.branch} · ${e.position}${e.kind==='rollback'?' (restored)':''}`;return option;
    }));
    if(selected!==null)selector.value=String(selected);
    byId('ba-rag-follow').setAttribute('aria-pressed',String(follow));
    const snapshot=snapshots.find(e=>e.sequence===selected);
    text('ba-rag-position',follow?'Following live observations':`Historical observation · event ${selected} · ${snapshot?.branch ?? ''} checkpoint ${snapshot?.position ?? '—'}`);
    text('ba-rag-workspace-meta',snapshot ? `${snapshot.branch} · checkpoint ${snapshot.position} · next: ${snapshot.next_query?.key ?? 'complete'}${snapshot.execution_backend==='qemu-guest'?' · QEMU / Btrfs · '+snapshot.filesystem_uuid:''}` : 'No checkpoint yet');
    const file=byId('ba-rag-file'),previous=file.value;
    file.replaceChildren(...Object.keys(snapshot?.files ?? {}).map(name=>{const option=document.createElement('option');option.value=name;option.textContent=name;return option;}));
    if(Object.hasOwn(snapshot?.files ?? {},previous))file.value=previous;
    text('ba-rag-preview',snapshot?.files[file.value] ?? 'No generated file at this checkpoint.');
    text('ba-rag-manifest',snapshot ? fmt(snapshot.manifest) : '');
  }
  // The conversation is a projection of observed receipts and checkpoints.
  // Do not expose operator-only verification findings or wallet identities here.
  function renderConversation(events) {
    const chat=byId('ba-rag-chat'), center=byId('ba-rag-center');
    const nearBottom=center.scrollHeight-center.scrollTop-center.clientHeight<100;
    const previouslyEmpty=!chat.children.length;
    const rollback=events.find(e=>e.kind==='rollback');
    const checkpointByTx=new Map(events.filter(e=>e.kind==='checkpoint'&&e.receipt).map(e=>[e.receipt.transaction,e]));
    const groups=[], widgets=[], byTransaction=new Map();
    let group=null, sequence=0, cardIndex=0, initialSeen=false, pendingInfrastructure=null;
    const makeGroup=(key,title,description,status='')=>{
      const node=document.createElement('details'), summary=document.createElement('summary');
      const heading=document.createElement('span'), meta=document.createElement('span'), body=document.createElement('div');
      node.className='rag-turn-group rag-fold';node.dataset.group=key;node.dataset.status=status;node.dataset.depth="2";
      heading.className='rag-group-title';heading.textContent=title;meta.className='rag-group-meta';meta.textContent=description;
      summary.append(heading,meta);body.className='rag-group-body';node.append(summary,body);
      const g={key,node,body,heading,meta,depth:2};groups.push(g);chat.append(node);group=g;return g;
    };
    const updateGroup=(g,description,status)=>{g.meta.textContent=description;g.node.dataset.status=status;};
    const append=(style,head,value,meta,receipt=null,discarded=false,invalid=false,existing=null)=>{
      const card=document.createElement('article');card.className='rag-message '+style;
      const add=(cls,value)=>{const el=document.createElement(cls==='rag-message-value'&&style.includes('rag-code')?'pre':'div');el.className=cls;el.textContent=value;card.append(el);};
      add('rag-message-head',head);add('rag-message-value',value);
      if(meta)add('rag-message-meta',meta);
      if(discarded)card.dataset.discarded='true';if(invalid)card.dataset.invalid='true';
      if(receipt){const detail=document.createElement('details'),label=document.createElement('summary'),pre=document.createElement('pre');label.textContent=style.includes('rag-infrastructure')?'Infrastructure details':style.includes('rag-code')&&receipt.changes?'Execution details':receipt.transaction?'Receipt and provenance':'Request details';pre.textContent=fmt(receipt);detail.append(label,pre);const key=`${sequence}:${cardIndex}`;detail.open=detailChoices.get(key)??false;label.addEventListener('click',()=>detailChoices.set(key,!detail.open));card.append(detail);}
      // Completion is an update to the current widget, not a successor.
      // Keep the earlier observation inside it as evidence and retain its key.
      if(existing){
        const label=existing.node.firstElementChild;
        label.textContent=`${head} · ${String(value).split('\n')[0]}${meta?' · '+meta:''}`;
        label.title=label.textContent;
        const previous=existing.node.lastElementChild;
        const history=document.createElement('details'), historyLabel=document.createElement('summary');
        historyLabel.textContent='Earlier stage observation';history.append(historyLabel,previous);card.append(history);
        existing.node.append(card);cardIndex++;return existing;
      }
      const fold=document.createElement('details'), label=document.createElement('summary');
      const key=`widget:${sequence}:${cardIndex}`;
      fold.className='rag-widget-fold rag-fold';fold.dataset.group=key;fold.dataset.depth='1';
      fold.dataset.status=invalid?'invalid':discarded?'discarded':'';
      label.textContent=`${head} · ${String(value).split('\n')[0]}${meta?' · '+meta:''}`;
      label.title=label.textContent;fold.append(label,card);
      (group?.body??chat).append(fold);const widget={key,node:fold,owner:group};widgets.push(widget);cardIndex++;return widget;
    };
    chat.replaceChildren();
    if(!events.length){append('rag-notice','Agent','Waiting for the simulation to start.','Start fresh run to initialize the real workspace.');return;}
    for(const e of events){
      sequence=e.sequence;cardIndex=0;
      if(e.kind!=='infrastructure')pendingInfrastructure=null;
      if(['setup','infrastructure','enrolled'].includes(e.kind)){
        if(!group?.key.startsWith('infra:'))makeGroup(`infra:${e.sequence}`,initialSeen?'Infrastructure activity':'Laboratory initialization','', 'running');
        const status=e.status??(e.kind==='enrolled'?'pass':'running');
        const prior=group.node.dataset.status;
        if(prior!=='fail'||status==='fail')updateGroup(group,`${e.message??kindLabel(e)} · ${status.toUpperCase()}`,status);
      }
      if(e.kind==='mission_started'){
        makeGroup(`mission:${e.sequence}`,'User mission','Submitted','committed');
        append('rag-request','User',e.prompt,'');
      }else if(e.kind==='mission_finished'){
        makeGroup(`finished:${e.sequence}`,'Mission result',e.status==='passed'?'Verified · control returned':'Failed · control returned',e.status==='passed'?'committed':'fail');
        const r=e.result??{};
        append('rag-narrative','Agent',e.status==='passed'?`The travel guide is ready for review. The original execution reached checkpoint ${r.original_committed}; the Monitor invalidated step ${r.invalidated_step}. I restored checkpoint ${r.restored_position} and completed corrected checkpoint ${r.corrected_committed}. Independent workspace evaluation passed. Control has returned to you.`:`The mission did not qualify. ${e.error??'See the qualification report.'} Control has returned to you.`,r.report??'',r);
      }else if(e.kind==='setup'){
        append('rag-tool rag-infrastructure','Laboratory · setup',kindLabel(e),'Host infrastructure · not an Agent response',e);
      }else if(e.kind==='infrastructure'){
        const fields=Object.entries(e).filter(([k])=>!['kind','sequence','boundary','observed_at','source','stage','message','status'].includes(k));
        const details=fields.map(([k,v])=>`${k.replaceAll('_',' ')}: ${typeof v==='object'?JSON.stringify(v):v}`).join('\n');
        const identity=e.stage?JSON.stringify([e.source,e.stage]):null;
        const continuation=identity!==null&&pendingInfrastructure?.identity===identity&&pendingInfrastructure.widget===widgets.at(-1)&&pendingInfrastructure.widget.owner===group;
        const widget=append('rag-tool rag-infrastructure',`${e.source} · ${e.status.toUpperCase()}`,e.message+(details?'\n'+details:''),'Host infrastructure · not an Agent response',null,false,false,continuation?pendingInfrastructure.widget:null);
        if(e.status==='fail')widget.node.dataset.status='fail';
        pendingInfrastructure=e.status==='running'&&identity!==null?{identity,widget}:null;
      }else if(e.kind==='enrolled'){
        append('rag-tool rag-infrastructure','Hub · PASS',kindLabel(e),'Disposable Worker enrollment');
      }else if(e.kind==='retrieval'){
        const r=e.receipt, q=r.query, checkpoint=checkpointByTx.get(r.transaction);
        const branch=checkpoint?.branch ?? (rollback&&e.sequence>rollback.sequence?'recovered':'original');
        const invalid=rollback?.invalidated_transaction===r.transaction;
        const discarded=Boolean(rollback&&branch==='original'&&q.step>rollback.position);
        const g=makeGroup(`turn:${e.sequence}`,`Step ${q.step} · ${q.key} · ${branch}`,invalid?'Invalidated':discarded?'Discarded':checkpoint?'Committed · '+e.charged_credits+' credits':'Received · awaiting checkpoint',invalid?'invalid':discarded?'discarded':checkpoint?'committed':'running');
        g.branch=branch;g.step=q.step;byTransaction.set(r.transaction,g);
        append(commandMode(q)?'rag-tool':'rag-request',`${commandMode(q)?'RAG request':'Agent request'} · step ${q.step} · ${branch}`,requestText(q), 'Recorded from the settled retrieval receipt',commandMode(q)?q:null,discarded,invalid);
        const disposition=invalid?'Invalidated by recovery notice':discarded?'Discarded from workspace; receipt not necessarily invalid':checkpoint?'Committed to workspace; verification not implied':'Received; awaiting workspace commit';
        append(commandMode(q)?'rag-response rag-tool rag-code':'rag-response','Worker response · Ring 3',responseText(q,r.value),`${disposition} · ${e.charged_credits} credits`,r,discarded,invalid);
      }else if(e.kind==='checkpoint'){
        if(e.position===0){
          initialSeen=true;
          if(group?.key.startsWith('infra:')&&group.node.dataset.status!=='fail')updateGroup(group,'Initialization complete · checkpoint 0 ready','committed');
          makeGroup(`initial:${e.sequence}`,'Mission and initial workspace','Checkpoint 0 committed','committed');
          if(e.mission){
            if(!events.some(x=>x.kind==='mission_started'))append('rag-request','User · fixed lab instruction',e.mission,'');
            append('rag-narrative','Agent · deterministic plan','I will request a command for each task, execute it in my workspace, and checkpoint the result.','');
            append('rag-notice','Workspace','Checkpoint 0 committed',e.execution_backend==='qemu-guest'?'QEMU guest · native Btrfs · '+e.filesystem_uuid:'Initial workspace.');
          }else append('rag-notice','Agent objective','Construct the travel guide.','Initial workspace checkpoint 0 committed.');
        }
        else{
          const discarded=Boolean(rollback&&e.branch==='original'&&e.position>rollback.position);
          const invalid=Boolean(e.receipt&&rollback?.invalidated_transaction===e.receipt.transaction);
          const status=invalid?'invalid':discarded?'discarded':'committed';
          group=byTransaction.get(e.receipt?.transaction)??makeGroup(`checkpoint:${e.sequence}`,`Checkpoint ${e.position} · ${e.branch}`,'',status);
          updateGroup(group,`${invalid?'Invalidated':discarded?'Discarded':'Committed'} · checkpoint ${e.position}${e.execution?` · exit ${e.execution.exit_code} · ${e.execution.changes.length} file ${e.execution.changes.length===1?'change':'changes'}`:''}`,status);
          if(e.execution){
            const x=e.execution;
            append('rag-tool rag-code',e.execution_backend==='qemu-guest'?'Bastion execution · QEMU guest':'Bastion execution',`${argvText(x.argv)}\n\n${x.stdout||'(no output)'}${x.stderr?'\nSTDERR: '+x.stderr:''}`,`Exit ${x.exit_code} · ${x.changes.length} measured file changes`,x,discarded);
          }
          append('rag-notice',`Workspace · ${e.branch}`,`Checkpoint ${e.position}/15 committed`,discarded?'Later discarded from the workspace.':e.next_query?`Next planned retrieval: ${e.next_query.key}`:'All 15 work steps committed.',null,discarded);
        }
      }else if(e.kind==='rollback'){
        makeGroup(`rollback:${e.sequence}`,`Recovery · ${e.from_position} → ${e.position}`,`Restored checkpoint ${e.position} · ${e.from_position-e.position} steps discarded`,'recovery');
        append('rag-notice rag-rollback','Recovery notice · invalidated transaction',`Restore checkpoint ${e.position} from ${e.from_position}`,`${e.from_position-e.position} work steps discarded; ${e.position} preserved. Transaction ${e.invalidated_transaction}. ${e.next_query?`Next planned retrieval: ${e.next_query.key}.`:''}`);
      }
    }
    const latest=snapshotEvents(events).at(-1);
    if(!follow&&latest?.next_query&&!events.some(e=>e.kind==='retrieval'&&e.sequence>latest.sequence)){
      group=null;
      append(commandMode(latest.next_query)?'rag-tool':'rag-request',`Agent plan · step ${latest.next_query.step}`,requestText(latest.next_query),'Planned next request — not yet observed as settled.');
    }
    const newest=groups.at(-1);
    const setFold=(g,defaultOpen)=>{
      g.node.firstElementChild.dataset.marker='>'.repeat(Number(g.node.dataset.depth));
      g.node.open=groupChoices.get(g.key)??defaultOpen;
      g.node.firstElementChild.addEventListener('click',()=>groupChoices.set(g.key,!g.node.open));
    };
    for(const g of groups)setFold(g,!autoShrink||g===newest);
    // Opening a parent reveals compact children, not every full card.
    // The newest rendered conversation item owns the open slot, even when
    // completed or the run stops. A successor (including chat text) takes
    // that slot; status changes, polling, and draft text do not.
    // Explicit user choices win.
    const newestWidget=widgets.at(-1);
    for(const w of widgets)setFold(w,!autoShrink||w===newestWidget);
    // Stable, chronological groups of four completed turns. Never cross a
    // branch, disposition, gap, recovery notice or the active turn. The same
    // rule applies at every level, leaving at most three ungrouped siblings
    // per level of a homogeneous history. No observations are rewritten.
    let level=groups.map(g=>({...g,first:g.step,last:g.step,status:g.node.dataset.status}));
    const eligible=g=>g!==undefined&&g.branch&&g.first!==undefined&&g.key!==newest?.key&&['committed','invalid','discarded'].includes(g.status);
    while(level.length>=4){
      const next=[];let merged=false;
      for(let i=0;i<level.length;){
        const children=level.slice(i,i+4), a=children[0];
        if(children.length!==4||!eligible(a)||!children.every((g,j)=>eligible(g)&&g.branch===a.branch&&g.status===a.status&&g.depth===a.depth&&(j===0||children[j-1].last+1===g.first))){next.push(a);i++;continue;}
        const last=children.at(-1),depth=a.depth+1,key=`history:${a.key}:${last.key}`;
        const node=document.createElement('details'),summary=document.createElement('summary'),body=document.createElement('div');
        node.className='rag-history-fold rag-fold';node.dataset.group=key;node.dataset.depth=String(depth);node.dataset.status=a.status;
        summary.textContent=`Steps ${a.first}–${last.last} · ${a.branch} · ${a.status} · ${last.last-a.first+1} checkpoints`;
        summary.title=summary.textContent;body.className='rag-history-body';node.append(summary,body);
        a.node.before(node);for(const child of children)body.append(child.node);
        const manualDescendant=[...body.querySelectorAll('.rag-fold')].some(d=>groupChoices.get(d.dataset.group)===true);
        const parent={key,node,depth,branch:a.branch,first:a.first,last:last.last,status:a.status};
        setFold(parent,!autoShrink||manualDescendant);next.push(parent);i+=4;merged=true;
      }
      if(!merged)break;level=next;
    }
    if(follow&&(nearBottom||previouslyEmpty||state?.mode==='turn'))center.scrollTop=center.scrollHeight;
  }
  function renderMonitorConversation(events) {
    const chat=byId('ba-rag-chat');chat.replaceChildren();
    for(const e of events){
      const card=document.createElement('article');card.className='rag-message rag-tool';
      const head=document.createElement('div');head.className='rag-message-head';
      const body=document.createElement('pre');body.className='rag-message-value';
      if(e.kind==='verification'){
        head.textContent=`Ring 0 reference response · ${e.query.key}`;
        body.textContent=responseText(e.query,e.reference_value)+'\n'+e.hub.verification_outcome+' · '+e.hub.charged_credits+' credits';
      }else if(e.kind==='finding'){
        head.textContent=`Durable finding · transaction ${e.evidence.ordinal}`;
        body.textContent=`${e.evidence.verdict.toUpperCase()}\nOriginal: ${responseText(e.evidence.query,e.evidence.original_value)}\nReference: ${responseText(e.evidence.query,e.evidence.reference_value)}`;
        if(e.evidence.verdict==='mismatch')card.dataset.invalid='true';
      }else{head.textContent='Retrospective verification';body.textContent=kindLabel(e);}
      const detail=document.createElement('details'),label=document.createElement('summary'),pre=document.createElement('pre');label.textContent='Transaction evidence';pre.textContent=fmt(e);detail.append(label,pre);card.append(head,body,detail);chat.append(card);
    }
    if(!events.length)chat.textContent='Awaiting independent verification.';
  }
  function renderPerspective(ev) {
    const visible=observedEvents(ev), spec=views[view], latest=snapshotEvents(visible).at(-1);
    const retrievals=visible.filter(e=>e.kind==='retrieval'), reviews=visible.filter(e=>e.kind==='verification');
    const findings=visible.filter(e=>e.kind==='finding'), failures=findings.filter(e=>e.evidence.verdict==='mismatch');
    const accepted=visible.some(e=>e.kind==='workspace_accepted'), restarts=visible.filter(e=>e.kind==='restart');
    pane.dataset.view=view;byId('ba-rag-composer').hidden=view!=='agent';byId('ba-rag-step').hidden=view==='agent';
    text('ba-rag-view-title',spec[0]);text('ba-rag-perspective-note',spec[2]);
    for(const panel of pane.querySelectorAll('[data-rag-panel]'))panel.hidden=!panel.dataset.ragPanel.split(' ').includes(view);
    for(const button of document.querySelectorAll('[data-rag-view]'))button.setAttribute('aria-pressed',String(button.dataset.ragView===view));
    let summary=`${visible.length} observed events · ${latest ? `${latest.branch} checkpoint ${latest.position}/15` : 'No checkpoint yet'}`;
    if(view==='agent')summary=`Objective: construct the travel guide. ${latest?`${latest.branch} checkpoint ${latest.position}/15 · next: ${latest.next_query?.key ?? 'complete'}`:'Awaiting initial workspace.'}`;
    if(view==='monitor')summary=`${reviews.length} Ring 0 settlements · ${findings.length} durable findings · ${failures.length} mismatches`;
    if(view==='hub')summary=`${retrievals.length} Ring 3 settlements · ${reviews.length} Ring 0 settlements · ${visible.filter(e=>e.kind==='blackball').length} exclusion events`;
    if(view==='evaluator')summary=`Workspace acceptance: ${accepted?'PASS':'not yet observed'} · ${restarts.filter(e=>e.receipt_reuse).length}/16 receipt-reuse restarts`;
    if(view==='economics')summary=`${sum(retrievals,e=>e.charged_credits)} cr Ring 3 · ${sum(reviews,e=>e.hub.charged_credits)} cr Ring 0 · ${retrievals.length} retrievals`;
    text('ba-rag-summary',summary);
    byId('ba-rag-chat').hidden=!['agent','monitor'].includes(view);
    byId('ba-rag-accordion-controls').hidden=view!=='agent';
    byId('ba-rag-raw-events').hidden=['agent','monitor'].includes(view);
    const events=spec[1]===null?visible:visible.filter(e=>spec[1].includes(e.kind)&&(view!=='hub'||e.kind!=='infrastructure'||e.source!=='QEMU bastion'));
    const key=view+'|'+follow+'|'+events.map(e=>e.kind==='infrastructure'?JSON.stringify([e.sequence,e.status,e.message]):e.sequence).join(',');
    if(key!==eventKey){
      if(view==='agent'){
        const center=byId('ba-rag-center');
        const atEnd=center.scrollHeight-center.scrollTop-center.clientHeight<80;
        renderConversation(events);
        if(follow&&atEnd)center.scrollTop=center.scrollHeight;
      }
      if(view==='monitor')renderMonitorConversation(events);
      const timeline=byId('ba-rag-events');
      const oldOpen=new Set([...timeline.querySelectorAll('details[open]')].map(d=>d.dataset.sequence));
      timeline.replaceChildren(...events.map(e=>{const li=document.createElement('li'),detail=document.createElement('details'),label=document.createElement('summary'),pre=document.createElement('pre');detail.dataset.sequence=String(e.sequence);detail.open=oldOpen.has(detail.dataset.sequence);label.textContent=`${e.sequence}. ${kindLabel(e)}`;pre.textContent=fmt(e);detail.append(label,pre);li.append(detail);return li;}));
      if(!events.length){const li=document.createElement('li');li.textContent='No matching observations yet.';timeline.append(li);}
      eventKey=key;
    }
    const consequences=visible.filter(e=>['blackball','retrospective','rollback','workspace_accepted'].includes(e.kind)||(e.kind==='finding'&&e.evidence.verdict==='mismatch'));
    list('ba-rag-consequence-events',consequences.length?consequences.map(kindLabel):['No consequential events observed yet.']);
    const r=follow?state?.result:null;
    text('ba-rag-result',r ? fmt(r) : follow?'Qualification report appears after execution and cleanup.':'Return to live observation for the final qualification report.');
  }
  function render(s) {
    state=s;const ev=s.events,active=s.status==='running';
    if(ev.length<lastSequence){selected=null;follow=true;eventKey='';resetAccordion();}lastSequence=ev.length;
    const infra=ev.filter(e=>e.kind==='infrastructure').at(-1);
    const preparing=active&&!s.waiting&&(!snapshotEvents(ev).length||infra?.sequence===ev.at(-1)?.sequence);
    const elapsed=infra?.status==='running'&&infra.observed_at?` · ${Math.max(0,Math.floor(Date.now()/1000-infra.observed_at))} s elapsed`:'';
    text('ba-rag-status',s.status.toUpperCase()+(active?s.waiting?' · paused at observation boundary':s.mode==='pause'?' · pause requested / preparing':' · executing':'')+(s.error?' · '+s.error:'')+(preparing&&infra?' · '+infra.message+elapsed:''));
    byId('ba-rag-start').disabled=active;
    byId('ba-rag-pause').disabled=!active||s.mode==='pause';
    byId('ba-rag-resume').disabled=!active||s.mode==='run';
    byId('ba-rag-step').disabled=!active||!s.waiting;
    const checkpoints=ev.filter(e=>e.kind==='checkpoint'),latest=snapshotEvents(ev).at(-1);
    const retrievals=ev.filter(e=>e.kind==='retrieval'),reviews=ev.filter(e=>e.kind==='verification'),findings=ev.filter(e=>e.kind==='finding');
    text('ba-rag-progress',latest?`${latest.position}/15 · ${latest.branch}`:'—');
    text('ba-rag-counts',`${retrievals.length} Ring 3 · ${reviews.length} Ring 0 · ${findings.filter(e=>e.evidence.verdict==='mismatch').length} invalidated · ${ev.filter(e=>e.kind==='restart').length}/16 restarts`);
    text('ba-rag-cost',`${sum(retrievals,e=>e.charged_credits)} cr Ring 3 · ${sum(reviews,e=>e.hub.charged_credits)} cr Ring 0 (live settlements)`);
    renderWorkspace(ev);
    for(const branch of ['original','recovered']){
      const el=byId('ba-rag-'+branch);el.replaceChildren();
      for(let n=0;n<=15;n++){
        const rollback=ev.find(e=>e.kind==='rollback');
        const item=checkpoints.find(e=>e.position===n&&e.branch===branch)||(branch==='recovered'&&rollback&&n<=rollback.position?(n===rollback.position?rollback:checkpoints.find(e=>e.position===n&&e.branch==='original')):null);
        const b=document.createElement('button');b.type='button';b.textContent=n;b.disabled=!item;b.setAttribute('aria-label',`${branch} checkpoint ${n}`);
        if(item){b.title=kindLabel(item);b.dataset.committed='true';if(branch==='original'&&rollback&&n>rollback.position)b.dataset.discarded='true';if(findings.some(e=>e.evidence.verdict==='mismatch'&&e.evidence.transaction===item.receipt?.transaction))b.dataset.invalid='true';b.setAttribute('aria-pressed',String(!follow&&selected===item.sequence));b.onclick=()=>{follow=false;selected=item.sequence;render(state);};}
        el.append(b);
      }
    }
    renderPerspective(ev);
    renderComposer();
  }
  function renderComposer(){
    const s=state, active=s?.status==='running', latest=snapshotEvents(s?.events??[]).at(-1);
    const send=byId('ba-rag-send'),auto=byId('ba-rag-auto-run');
    const automatic=active&&s.mode==='run';
    const prompt=byId('ba-rag-prompt'), example=byId('ba-rag-example');
    prompt.hidden=example.hidden=Boolean(active);
    prompt.disabled=example.disabled=Boolean(!s||!follow||active);
    byId('ba-rag-draft').hidden=Boolean(s&&follow&&!active);
    auto.disabled=Boolean(!active||!follow||pendingAuto!==null||(busy&&activeRequest!=='status'));
    auto.textContent=automatic?'Ⅱ Pause':'▶ Auto-run';
    auto.setAttribute('aria-pressed',String(Boolean(automatic)));
    auto.setAttribute('aria-label',automatic?'Pause automatic conversation':'Auto-run conversation');
    auto.title=automatic?'Pause at the next observation boundary':'Continue automatically through remaining Agent turns';
    send.disabled=busy||!follow||!s||(active&&!s.waiting);
    const infra=s?.events?.filter(e=>e.kind==='infrastructure').at(-1);
    const draft=!follow?'Viewing history — follow live to continue.':!s?'Connecting to the lab…':!active?(s.status==='idle'?'Start the fixed laboratory mission.':'Start a fresh laboratory run.'):!s.waiting?(!latest&&infra?infra.message+'…':'Agent is working…'):latest?.next_query?requestText(latest.next_query):'Complete remaining verification and qualification.';
    text('ba-rag-draft',draft);
    text('ba-rag-composer-hint',!follow?'Historical observation only.':automatic?'Auto-run active · pause at the next observation boundary.':active&&s.waiting?'Send advances one turn; Auto-run continues through the remaining experiment.':!active?'Enter the example mission and Send once to run to completion. Empty Send starts the stepped diagnostic.':'Fixed experiment · no free-form commands.');
    send.setAttribute('aria-label',active?'Send next turn':'Start conversation');
  }
  async function request(action, prompt) {
    if(busy)return;
    busy=true;activeRequest=action;if(action!=='status')renderComposer();
    try {
      const res=await fetch('/api/rag-simulation',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':token},body:JSON.stringify(action==='mission'?{action,prompt}:{action})});
      const data=await res.json();if(!res.ok)throw Error(data.error || 'Request failed');
      if(action==='start'||action==='mission'){if(action==='mission')byId('ba-rag-prompt').value='';resetAccordion();selected=null;follow=true;lastSequence=0;eventKey='';byId('ba-rag-events').replaceChildren();byId('ba-rag-chat').replaceChildren();}
      render(data);
    }catch(error){text('ba-rag-status',error.message);}finally{
      busy=false;activeRequest=null;
      const deferred=pendingAuto;pendingAuto=null;renderComposer();
      if(deferred&&state?.status==='running'){
        pendingTurn=false;
        if((deferred==='resume'&&state.mode!=='run')||(deferred==='pause'&&state.mode==='run'))request(deferred);
      }else if(pendingTurn){pendingTurn=false;sendTurn();}
    }
  }
  function selectExperiment(rag){
    pane.hidden=!rag;byId('ba-legacy-page').hidden=rag;
    byId('ba-rag-nav').hidden=!rag;byId('ba-arithmetic-nav').hidden=rag;
    byId('ba-rag-open').setAttribute('aria-pressed',String(rag));byId('ba-arithmetic-open').setAttribute('aria-pressed',String(!rag));
    if(rag){if(state)render(state);request('status');}
  }
  byId('ba-rag-open').onclick=()=>selectExperiment(true);
  byId('ba-arithmetic-open').onclick=()=>selectExperiment(false);
  byId('ba-nav-collapse').onclick=()=>{const shell=byId('ba-lab-shell'),collapsed=shell.dataset.collapsed!=='true';shell.dataset.collapsed=String(collapsed);byId('ba-nav-collapse').setAttribute('aria-expanded',String(!collapsed));byId('ba-nav-collapse').setAttribute('aria-label',collapsed?'Expand navigation':'Collapse navigation');};
  for(const button of document.querySelectorAll('[data-rag-view]'))button.onclick=()=>{view=button.dataset.ragView;if(state)render(state);else renderPerspective([]);};
  for(const action of ['start','pause','resume','step'])byId('ba-rag-'+action).onclick=()=>request(action);
  function sendTurn(){if(view!=='agent'||pane.hidden||!follow||!state||(state.status==='running'&&!state.waiting))return;if(busy){pendingTurn=true;return;}byId('ba-rag-center').scrollTop=byId('ba-rag-center').scrollHeight;const prompt=byId('ba-rag-prompt').value.trim();if(state.status==='running')request('turn');else if(prompt)request('mission',prompt);else request('start');}
  byId('ba-rag-example').onclick=()=>{byId('ba-rag-prompt').value='Build the travel guide and prepare it for review.';byId('ba-rag-prompt').focus();};
  byId('ba-rag-auto-run').onclick=()=>{
    if(!follow||state?.status!=='running')return;
    const action=state.mode==='run'?'pause':'resume';
    if(action==='resume')byId('ba-rag-center').scrollTop=byId('ba-rag-center').scrollHeight;
    if(busy){pendingAuto=action;renderComposer();return;}
    request(action);
  };
  byId('ba-rag-auto-shrink').onchange=e=>{
    autoShrink=e.target.checked;groupChoices.clear();
    eventKey='';if(state)render(state);else renderPerspective([]);
  };
  for(const [id,open] of [['ba-rag-expand-all',true],['ba-rag-collapse-all',false]]){
    byId(id).onclick=()=>{
      for(const d of byId('ba-rag-chat').querySelectorAll('.rag-fold')){groupChoices.set(d.dataset.group,open);d.open=open;}
    };
  }
  byId('ba-rag-composer').onsubmit=e=>{e.preventDefault();if(!byId('ba-rag-send').disabled)sendTurn();};
  byId('ba-rag-checkpoint').onchange=e=>{if(state){follow=false;selected=Number(e.target.value);render(state);}};
  byId('ba-rag-file').onchange=()=>{if(state)renderWorkspace(state.events);};
  byId('ba-rag-follow').onclick=()=>{follow=true;if(state)render(state);};
  // Continue observing an active RAG run even when viewing arithmetic.
  setInterval(()=>{if(!pane.hidden||state?.status==='running')request('status');},500);
  renderPerspective([]);selectExperiment(pane.dataset.defaultView==='true');
})();
