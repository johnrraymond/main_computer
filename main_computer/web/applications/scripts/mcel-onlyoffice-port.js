/* ONLYOFFICE application capability port. The spreadsheet engine runs only on the isolated docs origin. */
(function(global){
  'use strict';
  const rules=Object.freeze({
    'editor-revision-history':['editor-revision-reader','history','editorRevisionHistory','external-read',[]],
    'editor-revision-checkpoint':['editor-revision-writer','checkpoint','editorRevisionCheckpoint','consequential',[]],
    'editor-revision-copy':['editor-revision-writer','copy','editorRevisionCopy','consequential',['revision']],
    'read-program':['program-reader','read','readProgram','external-read',[]],
    'save-program':['program-writer','save','saveProgram','source-write',['request']],
    'import-file':['workbook-writer','import-file','importFile','source-write',['root','path']],
    'import-chat-variables':['workbook-reader','import-chat','importChatVariables','external-read',['blob']],
    'refresh-workbooks':['workbook-reader','list','listWorkbooks','external-read',[]],
    'refresh-server-status':['workbook-reader','status','serverStatus','external-read',[]],
    'open-workbook':['workbook-reader','open','openWorkbook','external-read',['path']],
    'reload-editor':['workbook-reader','reload','reloadWorkbook','external-read',[]],
    'create-workbook':['workbook-writer','create','createWorkbook','source-write',['name']],
    'upload-workbook':['workbook-writer','upload','uploadWorkbook','source-write',[]],
    'save-now':['workbook-writer','save','forceSave','source-write',[]],
    'attach-code':['workbook-comment','attach','attachComment','consequential',['language','code']],
    'read-workbook':['workbook-live-reader','read','readWorkbook','external-read',['operation','query']],
    'apply-workbook-writes':['workbook-live-writer','apply','applyWorkbookWrites','consequential',['request']]
  });
  function expectedDocsHost(){
    const h=location.hostname;
    if(h==='debug.main-computer.localhost')return 'onlyoffice-debug.main-computer.localhost';
    if(h==='safe.main-computer.localhost')return 'onlyoffice-safe.main-computer.localhost';
    return 'onlyoffice.main-computer.localhost';
  }
  function mountEditor(host,data,{timeout=120000}={}){
    if(data.hardened_editor_origin!==true)throw Error('Hardened isolated editor configuration required');
    const url=new URL(data.public_url||data.document_server_url);
    if(url.protocol!=='https:'||url.hostname!==expectedDocsHost()||url.username||url.password||url.pathname!=='/'||url.search||url.hash||url.origin===location.origin)throw Error('Invalid isolated Document Server origin');
    const origin=url.origin,channel=crypto.randomUUID(),frame=document.createElement('iframe');
    frame.title='ONLYOFFICE spreadsheet editor';frame.referrerPolicy='no-referrer';frame.style.cssText='width:100%;height:100%;border:0;display:block';
    const pending=new Map();let initialized=false,closed=false,ready=false,timer,resolveReady,rejectReady;
    const promise=new Promise((resolve,reject)=>{resolveReady=resolve;rejectReady=reject;});
    function destroy(){if(closed)return;closed=true;global.removeEventListener('message',receive);clearTimeout(timer);
      if(!ready)rejectReady(Error('Editor closed'));
      for(const item of pending.values()){clearTimeout(item.timer);item.reject(Error('Editor closed'));}pending.clear();frame.remove();}
    function receive(event){const msg=event.data;if(closed||event.origin!==origin||event.source!==frame.contentWindow||!msg||msg.channel!==channel)return;
      if(msg.type==='mc-oo-host-ready'&&!initialized){initialized=true;frame.contentWindow.postMessage({type:'mc-oo-config',channel,config:data.config},origin);}
      else if(msg.type==='mc-oo-document-ready'&&initialized){clearTimeout(timer);ready=true;resolveReady();}
      else if(msg.type==='mc-oo-error'){const error=Error(String(msg.message||'Isolated editor error'));if(!ready)rejectReady(error);else host.dispatchEvent(new CustomEvent('mcel:onlyoffice-error',{detail:error.message}));}
      else if(msg.type==='mc-oo-comment-result'&&ready){const item=pending.get(msg.requestId);if(item?.type==='comment'){pending.delete(msg.requestId);clearTimeout(item.timer);if(msg.ok===true)item.resolve(String(msg.message||'Command finished'));else {const reason=String(msg.message||'COMMENT_REFUSED');if(['WRITE_OUTCOME_UNKNOWN','PARTIAL_WRITE_POSSIBLE','EDITOR_RELOAD_REQUIRED','AUTOMATION_TIMEOUT'].includes(reason))workbookPoisoned=true;item.reject(Error(reason));}}}
      else if(msg.type==='mc-oo-workbook-result'&&ready){const item=pending.get(msg.requestId);if(item?.type==='workbook'&&item.operation===msg.operation){pending.delete(msg.requestId);clearTimeout(item.timer);
        if(msg.ok===true&&msg.result&&typeof msg.result==='object'&&!Array.isArray(msg.result)&&JSON.stringify(msg.result).length<=2000000)item.resolve(msg.result);
        else {const reason=msg.ok===false&&typeof msg.error==='string'?msg.error.slice(0,120):'INVALID_WORKBOOK_RESPONSE';if(['WRITE_OUTCOME_UNKNOWN','PARTIAL_WRITE_POSSIBLE','EDITOR_RELOAD_REQUIRED','AUTOMATION_TIMEOUT'].includes(reason)||item.operation==='applyWrites'&&reason==='INVALID_WORKBOOK_RESPONSE')workbookPoisoned=true;item.reject(Error(reason));}}}
    }
    function attachComment(text){if(closed||!ready||workbookPoisoned)return Promise.reject(Error('Editor not ready'));
      return new Promise((resolve,reject)=>{const requestId=crypto.randomUUID();const timer=setTimeout(()=>{pending.delete(requestId);workbookPoisoned=true;reject(Error('WRITE_OUTCOME_UNKNOWN'));},30000);pending.set(requestId,{resolve,reject,timer,type:'comment'});frame.contentWindow.postMessage({type:'mc-oo-comment',channel,requestId,text},origin);});}
    let workbookPoisoned=false;
    function workbook(operation,args){if(closed||!ready||workbookPoisoned)return Promise.reject(Error('EDITOR_NOT_READY_OR_RELOAD_REQUIRED'));
      return new Promise((resolve,reject)=>{const requestId=crypto.randomUUID();const timer=setTimeout(()=>{pending.delete(requestId);workbookPoisoned=true;reject(Error(operation==='applyWrites'?'WRITE_OUTCOME_UNKNOWN':'WORKBOOK_AUTOMATION_TIMEOUT'));},30000);
        pending.set(requestId,{resolve,reject,timer,type:'workbook',operation});
        try{frame.contentWindow.postMessage({type:'mc-oo-workbook',channel,requestId,operation,arguments:args},origin);}catch(error){clearTimeout(timer);pending.delete(requestId);reject(error);}});}
    global.addEventListener('message',receive);timer=setTimeout(()=>rejectReady(Error('Isolated Document Server readiness timed out')),timeout);
    frame.src=origin+'/mc-editor-host.html#'+new URLSearchParams({parent:location.origin,channel});host.append(frame);
    return {ready:promise,destroy,attachComment,workbook};
  }
  function create(getHost,getFile,{fetcher=global.fetch.bind(global),mount=mountEditor,onStatus=()=>{},onIdle=()=>{},admitTransition=()=>true}={}){
    let busy=false,closed=false,active='',editor=null,known=new Set(),writtenPath='',pending=null,editorToken='',selectionEpoch=0,selectionPending=false;
    function authorize(req){const name=req?.intentId?.replace(/^intent:/,''),r=rules[name];return !closed&&!!r&&req.appId==='onlyoffice'&&req.intentId==='intent:'+name&&req.effectId==='effect:'+name+'.request'&&req.capabilityId==='capability:'+r[0]&&req.operation===r[1]&&req.runtimeMethod===r[2]&&req.risk===r[3]&&Object.keys(req.arguments||{}).sort().join('|')===r[4].slice().sort().join('|')&&Object.values(req.arguments||{}).every(v=>typeof v==='string');}
    let parityRequestId=0;
    function parityTransport(detail){try{global.document?.dispatchEvent(new global.CustomEvent('mcel:parity-transport',{detail}));}catch(_){}}
    async function post(route,body={}){const endpoint='/api/applications/onlyoffice/'+route,requestId=++parityRequestId,start=performance.now();let status=0;
      parityTransport({phase:'request',requestId,endpoint,method:'POST'});
      try{const response=await fetcher(endpoint,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});status=response.status;const data=await response.json();if(!response.ok||data.ok!==true)throw Error(data.error||'HTTP '+response.status);if(closed)throw Error('Application closed');
        parityTransport({phase:'response',requestId,endpoint,status,outcome:'http-ok',durationMs:Math.round(performance.now()-start)});return data;
      }catch(error){parityTransport({phase:'response',requestId,endpoint,status,outcome:status>=400?'http-failed':'rejected',durationMs:Math.round(performance.now()-start)});throw error;}}
    async function list(settlement){const data=await post('files');const rows=(data.files||[]).map(f=>({path:String(f.path),size:Number(f.bytes||0).toLocaleString()+' B'}));
      const publish=()=>{known=new Set(rows.map(f=>f.path));};
      if(settlement)settlement.stageCommit(publish);else publish();return rows;}
    function requireActive(){if(!active||!editor)throw Error('Open a workbook first');return active;}
    // A candidate is never an admitted editor until its current read settles.
    // A selection can invalidate it even while the isolated frame is loading.
    function discardOpen(operation){
      operation.invalidated=true;operation.cancel();
      const candidate=operation.candidate;operation.candidate=null;
      if(pending===operation)pending=null;
      candidate?.destroy();
    }
    function newEditorToken(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');}
    function invalidateOpen(){selectionEpoch++;if(editor)editorToken=newEditorToken();selectionPending=true;if(pending)discardOpen(pending);}
    async function open(path,force,settlement){
      if(!settlement)throw Error('ONLYOFFICE_READ_SETTLEMENT_REQUIRED');
      if(!settlement.isCurrent())throw Error('ONLYOFFICE_OPEN_OBSOLETE');
      if(!force&&path&&path===active&&editor){settlement.stageCommit(()=>{selectionPending=false;});return path;}
      if(editor&&(!selectionPending||force)&&admitTransition('open')!==true)throw Error('WORKBOOK_TRANSITION_REFUSED');
      if(!path||!known.has(path)&&path!==active)throw Error('Choose a listed workbook first');
      const host=getHost();if(!host)throw Error('Editor surface unavailable');
      let cancel;const cancelled=new Promise(resolve=>{cancel=()=>resolve(false);});
      const operation={invalidated:false,candidate:null,cancel};pending=operation;
      const current=()=>!closed&&!operation.invalidated&&pending===operation&&settlement.isCurrent();
      const requireCurrent=()=>{if(!current())throw Error('ONLYOFFICE_OPEN_OBSOLETE');};
      settlement.stageDiscard(()=>discardOpen(operation));
      try{
        onStatus('Preparing editor: '+path+'…');
        const data=await post('config',{path});requireCurrent();
        if(data.hardened_editor_origin!==true)throw Error('Hardened Document Server configuration required');
        // Validate the response and freshness before dropping the old editor.
        // Never reparent a live iframe or mount an already-obsolete workbook.
        const url=new URL(data.public_url||data.document_server_url);
        if(url.protocol!=='https:'||url.hostname!==expectedDocsHost()||url.username||url.password||url.pathname!=='/'||url.search||url.hash||url.origin===location.origin)throw Error('Invalid isolated Document Server origin');
        requireCurrent();
        editor?.destroy();editor=null;active='';editorToken='';host.replaceChildren();onStatus('Opening '+path+'…');
        const next=mount(host,data);operation.candidate=next;
        const ready=await Promise.race([Promise.resolve(next.ready).then(()=>true),cancelled]);
        requireCurrent();if(!ready)throw Error('ONLYOFFICE_OPEN_OBSOLETE');
        // Only accepted results may establish the active editor and status.
        settlement.stageCommit(()=>{
          requireCurrent();editor=next;active=path;editorToken=newEditorToken();selectionPending=false;operation.candidate=null;pending=null;
          onStatus('Editor open: '+path);
        });
        return path;
      }catch(error){
        const wasCurrent=current();discardOpen(operation);
        if(wasCurrent)onStatus('Editor unavailable: '+String(error.message||error));
        throw error;
      }
    }
    function jsonObject(text){if(typeof text!=='string'||text.length>2000000)throw Error('INVALID_WORKBOOK_REQUEST');const value=JSON.parse(text);if(!value||typeof value!=='object'||Array.isArray(value))throw Error('INVALID_WORKBOOK_REQUEST');return value;}
    async function workbookCall(operation,args,approval){
      const path=requireActive(),currentEditor=editor,token=editorToken,epoch=selectionEpoch;
      if(selectionPending||!token||typeof currentEditor.workbook!=='function')throw Error('WORKBOOK_EDITOR_NOT_ADMITTED');
      if(approval&&(approval.workbook!==path||approval.editorToken!==token||approval.approved!==true))throw Error('WORKBOOK_WRITE_NOT_APPROVED_OR_STALE');
      const result=await currentEditor.workbook(operation,args);
      if(closed||editor!==currentEditor||editorToken!==token||selectionEpoch!==epoch)throw Error(operation==='applyWrites'?'WRITE_OUTCOME_REQUIRES_VERIFICATION':'WORKBOOK_READ_OBSOLETE');
      return JSON.stringify({workbook:path,editorToken:token,result});
    }
    function base64(buffer){const bytes=new Uint8Array(buffer);let text='';for(let i=0;i<bytes.length;i+=32768)text+=String.fromCharCode.apply(null,bytes.subarray(i,i+32768));return btoa(text);}
    async function invoke(req,settlement){if(!authorize(req))throw Error('ONLYOFFICE_CAPABILITY_REFUSED');if(busy)throw Error('ONLYOFFICE_OPERATION_IN_PROGRESS');busy=true;
      try{const a=req.arguments;switch(req.runtimeMethod){
        case 'editorRevisionHistory':return McelEditorRevisionPort.describe(await McelEditorRevisionPort.context(fetcher,'spreadsheet',requireActive()));
        case 'editorRevisionCheckpoint':return await McelEditorRevisionPort.checkpoint(fetcher,'spreadsheet',requireActive(),message=>global.confirm(message));
        case 'editorRevisionCopy':{
          const original=requireActive(),h=await McelEditorRevisionPort.historical(fetcher,'spreadsheet',original,a.revision);
          if(closed||requireActive()!==original||!global.confirm('Restore saved workbook as a NEW XLSX copy? Active workbook stays unchanged.'))throw Error('Restoration declined or context changed');
          const path='Restored-'+McelEditorRevisionPort.unique()+'.xlsx',r=await post('upload',{path,content_base64:McelEditorRevisionPort.base64(h.bytes)});
          if(r.path!==path||r.content_hash!==h.sha256)throw Error('Historical workbook copy receipt invalid');return 'New historical copy saved: '+path+' — refresh Workbooks to open it. Original unchanged.';
        }
        case 'listWorkbooks':return await list(settlement);
        case 'serverStatus':{const d=await post('status',{probe:true,timeout_s:1.5});return (d.server_probe?.ok?'Document Server reachable':'Document Server unreachable')+' · '+String(d.public_url||d.document_server_url||'');}
        case 'openWorkbook':return await open(a.path,false,settlement);
        case 'reloadWorkbook':return await open(requireActive(),true,settlement);
        case 'createWorkbook':{
          // Re-read inventory before allocating a default name. Never overwrite.
          const rows=await list(),existing=new Set(rows.map(r=>r.path.toLowerCase()));
          let name=a.name.trim();if(!name){name='Book.xlsx';for(let n=2;existing.has(name.toLowerCase());n++)name='Book'+n+'.xlsx';}
          if(!/\.xlsx$/i.test(name))throw Error('Choose an XLSX filename');
          if(existing.has(name.toLowerCase()))throw Error('Workbook already exists: '+name+' — choose another name or leave it blank');
          const d=await post('create',{path:name});onStatus('Workbook created: '+d.path);const updated=await list();writtenPath=String(d.path);return updated;}
        case 'uploadWorkbook':{const f=getFile();if(!f||!/\.(xlsx|xls|csv|tsv)$/i.test(f.name))throw Error('Choose an XLSX, XLS, CSV or TSV file first');if(f.size>50*1024*1024)throw Error('IMPORT_SIZE_LIMIT');const d=await post('upload',{path:f.name,content_base64:base64(await f.arrayBuffer())});onStatus('Workbook uploaded: '+d.path);const updated=await list();writtenPath=String(d.path);return updated;}
        case 'forceSave':{const d=await post('force-save',{path:requireActive()});if(d.command_response?.error!==0)throw Error('Document Server did not accept force-save: '+String(d.command_response?.error??'unknown'));return 'Force-save requested (not a durable-save receipt)';}
        case 'readProgram':case 'saveProgram':{
          const path=requireActive(),token=editorToken;
          if(selectionPending||!token)throw Error('WORKBOOK_EDITOR_NOT_ADMITTED');
          let body={path};
          if(req.runtimeMethod==='saveProgram'){
            const r=jsonObject(a.request);
            if(r.workbook!==path||r.editorToken!==token)throw Error('PROGRAM_EDITOR_STALE');
            body={path,revision:r.revision,document:r.document};
          }
          const d=await post('program',body);
          if(selectionPending||active!==path||editorToken!==token)throw Error('PROGRAM_EDITOR_STALE');
          return JSON.stringify({workbook:path,editorToken:token,document:d.document});}
        case 'importFile':{const d=await post('import-file',{root_id:a.root,relative_path:a.path});const updated=await list();writtenPath=String(d.path);onStatus(d.disposition==='managed'?'Opening managed workbook':'Imported a native copy; original unchanged');return updated;}
        case 'importChatVariables':{if(!/^[a-f0-9]{32}$/.test(a.blob))throw Error('INVALID_CHAT_BLOB');const d=await post('import-chat-variables',{blob_id:a.blob});if(d.schema!=='mcel.navigation-export-receipt.v1'||d.status!=='completed'||d.operation_id!==a.blob||!/^Chat variables-[a-f0-9]{32}\.xlsx$/.test(d.path))throw Error('INVALID_EXPORT_RECEIPT');const updated=await list(settlement);if(!updated.some(row=>row.path===d.path))throw Error('COMPLETED_RESOURCE_MISSING');if(!settlement)throw Error('ONLYOFFICE_READ_SETTLEMENT_REQUIRED');settlement.stageCommit(()=>{writtenPath=d.path;});return updated;}
        case 'readWorkbook':{if(!['getSelection','getWorksheets','getCell','getRange','getWorkbookSnapshot'].includes(a.operation))throw Error('INVALID_WORKBOOK_OPERATION');return await workbookCall(a.operation,jsonObject(a.query));}
        case 'applyWorkbookWrites':{const request=jsonObject(a.request);if(!['approved|editorToken|workbook|writes','approved|editorToken|guards|workbook|writes'].includes(Object.keys(request).sort().join('|'))||!Array.isArray(request.writes)||request.guards!==undefined&&!Array.isArray(request.guards))throw Error('INVALID_WORKBOOK_REQUEST');return await workbookCall('applyWrites',{writes:request.writes,...(request.guards?{guards:request.guards}:{})},request);}
        case 'attachComment':{const path=requireActive();if(!['javascript','python','basic'].includes(a.language)||!a.code.trim())throw Error('Select a language and enter code');if(selectionPending||!editorToken)throw Error('WORKBOOK_EDITOR_NOT_ADMITTED');return await editor.attachComment('Main Computer ONLYOFFICE code add-on\nLanguage: '+a.language+'\nWorkbook: '+path+'\n\n'+a.code);}
        default:throw Error('ONLYOFFICE_CAPABILITY_REFUSED');}}
      catch(error){if(!closed&&(!settlement||settlement.isCurrent()))onStatus(String(error.message||error));throw error;}finally{busy=false;onIdle();}}
    function beforeCollectionSelection(id){return id!=='intent:select-workbook'||!editor||admitTransition()===true;}
    // The external DocsAPI host does not currently provide a durable clean
    // witness. An open editor is UNKNOWN, including after force-save request.
    function navigationState(){return Object.freeze({active:!!editor,pending:!!pending,busy,closed,selectionPending,workbook:active,editorToken});}
    function closeDocument(){closed=true;invalidateOpen();editor?.destroy();editor=null;active='';}
    return Object.freeze({authorize,invoke,beforeCollectionSelection,navigationState,closeDocument,invalidateOpen,isClosed:()=>closed,isBusy:()=>busy,takeWrittenPath:()=>{const path=writtenPath;writtenPath='';return path;}});
  }
  global.McelOnlyOfficePort=Object.freeze({create,mountEditor});
})(window);
