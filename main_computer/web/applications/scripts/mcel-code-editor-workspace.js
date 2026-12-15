/* Repository workspace state is address-indexed, not derived from iframe placement.
 * Workspace metadata and separate recovery drafts are profile-local. Every file
 * must be re-observed through the bound source port before it can be opened. */
(function(global){
  'use strict';
  const base='/applications/code-editor', schema='mcel.code-editor.workspace.v1';
  const nav=()=>global.McelResourceNavigation;
  const href=(repo,file)=>nav().buildWorkspaceAddress('code-editor',base,file===undefined?{repo}:{repo,file});
  function safeFile(repo,file){try{return typeof file==='string'&&!!file&&href(repo,file).length>0;}catch(_){return false;}}
  async function resolve(repo){
    href(repo); // Validate before dispatching an address resolution.
    const response=await global.fetch('/api/applications/editor/repository/resolve',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({repo})});
    const data=await response.json();const r=data.repository;
    if(!response.ok||data.ok!==true||r?.repo!==repo||!/^[a-f0-9]{64}$/.test(r.scope)||typeof r.directory!=='string'||!r.directory)throw Error(data.error||'Repository unavailable');
    return Object.freeze({repo:r.repo,scope:r.scope,directory:r.directory,workspaceScope:/^[a-f0-9]{64}$/.test(data.workspace_scope)?data.workspace_scope:null});
  }
  function parseAddress(location){
    const u=new URL(location.href);u.searchParams.delete('mcel-shell-child');u.searchParams.delete('mcel-task');
    const address=nav().workspaceAddress('code-editor',u.pathname+u.search);
    const q=new URL(address,'https://mcel.invalid').searchParams;
    return {repo:q.get('repo')||'.',explicitRepo:q.has('repo'),file:q.has('file')?q.get('file'):undefined};
  }
  function storage(repository,backend=global.localStorage){
    const key='mcel.code-editor.workspace.v1:'+repository.scope;
    const empty=()=>({schema,repo:repository.repo,openFiles:[],activeFile:'',terminal:null,expandedDirectories:null});
    function read(){
      let raw;try{raw=JSON.parse(backend.getItem(key)||'null');}catch(_){return empty();}
      if(raw?.schema!==schema||raw.repo!==repository.repo||!Array.isArray(raw.openFiles))return empty();
      const files=[...new Set(raw.openFiles.filter(f=>safeFile(repository.repo,f)))];
      let terminal=null;try{if(raw.terminal!==null&&raw.terminal!==undefined)terminal=nav().workspaceAddress('terminal',raw.terminal);}catch(_){}
      const expandedDirectories=Array.isArray(raw.expandedDirectories)?[...new Set(raw.expandedDirectories.filter(f=>safeFile(repository.repo,f)))].slice(0,256):null;
      return {schema,repo:repository.repo,openFiles:files,activeFile:files.includes(raw.activeFile)?raw.activeFile:'',terminal,expandedDirectories};
    }
    function write(update){const previous=read();const next={...previous,...update,schema,repo:repository.repo};backend.setItem(key,JSON.stringify(next));return next;}
    return Object.freeze({read,write,key,reset(){backend.removeItem(key);return empty();}});
  }
  // Separate per-file records prevent a cursor update from rewriting another
  // file's recovery data. Drafts contain source text, never runtime grants.
  function fileState(repository,backend=global.localStorage){
    const seen=new Map(),prefix='mcel.code-editor.file.v1:'+repository.scope+':';
    const key=(kind,path)=>{if(!safeFile(repository.repo,path))throw Error('Invalid file state path');return prefix+kind+':'+encodeURIComponent(path);};
    function decodeDraft(path,raw){
      if(raw===null)return null;
      let r;try{r=JSON.parse(raw);}catch(_){throw Error('Invalid recovery draft; retained in storage');}
      if(r===null)return null;
      if(r?.schema!=='mcel.code-editor.draft.v1'||r.path!==path||typeof r.baseline!=='string'||typeof r.draft!=='string')throw Error('Invalid recovery draft; retained in storage');
      return r;
    }
    function draft(path){const k=key('draft',path),raw=backend.getItem(k);seen.set(k,raw);return decodeDraft(path,raw);}
    function writeDraft(path,tab){
      const k=key('draft',path),raw=backend.getItem(k);
      decodeDraft(path,raw);
      if(!seen.has(k))seen.set(k,raw);
      if(raw!==seen.get(k))throw Error('Recovery draft changed in another tab; local edits are still open.');
      const next=tab?.dirty?JSON.stringify({schema:'mcel.code-editor.draft.v1',path,baseline:tab.loadedValue,draft:tab.draft}):'null';
      if(raw===next||raw===null&&next==='null')return true;
      backend.setItem(k,next);seen.set(k,next);return true;
    }
    function recover(path,source,editable){
      const record=draft(path);if(!record||record.draft===source)return null;
      const conflict=record.baseline!==source||!editable;
      return {loadedValue:record.baseline,draft:record.draft,dirty:true,editable:editable&&!conflict,conflict};
    }
    function conserved(path,tab){
      try{const raw=backend.getItem(key('draft',path)),r=JSON.parse(raw);return r?.schema==='mcel.code-editor.draft.v1'&&r.path===path&&r.baseline===tab.loadedValue&&r.draft===tab.draft;}catch(_){return false;}
    }
    const validView=v=>v&&['lineNumber','column','scrollTop','scrollLeft'].every(k=>Number.isFinite(v[k])&&v[k]>=0)&&Number.isSafeInteger(v.lineNumber)&&v.lineNumber>=1&&Number.isSafeInteger(v.column)&&v.column>=1;
    function view(path,value){const k=key('view',path);if(value!==undefined){if(!validView(value))return null;backend.setItem(k,JSON.stringify(value));return value;}
      try{const v=JSON.parse(backend.getItem(k));return validView(v)?v:null;}catch(_){return null;}}
    function sessionKeys(){
      const keys=[];for(let i=0;i<backend.length;i++){const k=backend.key(i);if(k?.startsWith(prefix+'draft:')||k?.startsWith(prefix+'view:'))keys.push(k);}
      return keys;
    }
    function reset(){
      // Collect keys before deletion; localStorage indices change on removal.
      for(const k of sessionKeys())backend.removeItem(k);seen.clear();
    }
    return Object.freeze({recover,writeDraft,conserved,view,reset,hasSavedState:()=>sessionKeys().some(k=>backend.getItem(k)!=='null')});
  }
  function recentRepositories(repository,backend=global.localStorage){
    const key=repository.workspaceScope?'mcel.code-editor.recent.v1:'+repository.workspaceScope:null;
    const read=()=>{if(!key)return [];try{const v=JSON.parse(backend.getItem(key));return Array.isArray(v)?[...new Set(v.filter(x=>{try{href(x);return typeof x==='string';}catch(_){return false;}}))].slice(0,24):[];}catch(_){return [];}};
    return {read,remember(repo){if(key)backend.setItem(key,JSON.stringify([repo,...read().filter(x=>x!==repo)].slice(0,24)));}};
  }
  async function repositoryDirectories(repo){
    const r=await resolve(repo),response=await global.fetch('/api/applications/editor/files',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({repo_scope:r.repo,path:'',limit:1000,probe_children:false})});
    const data=await response.json();if(!response.ok||data.repository?.scope!==r.scope||data.repository?.repo!==r.repo||data.path!==''||!Array.isArray(data.entries))throw Error('Directory listing unavailable');
    return data.entries.filter(x=>x.kind==='dir'&&typeof x.path==='string'&&!x.path.includes('/')&&safeFile(r.repo,x.path)).map(x=>({repo:r.repo==='.'?x.path:r.repo+'/'+x.path,name:x.name||x.path}));
  }
  async function revisionProject(repository){
    // Re-observe server-proven Git ownership on demand. Editor directory
    // identity is not Git authority and cannot substitute for it.
    const response=await global.fetch('/api/applications/editor/repository/resolve',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({repo:repository.repo})});
    const resolved=await response.json();
    if(!response.ok||resolved.ok!==true||resolved.repository?.scope!==repository.scope||resolved.repository?.directory!==repository.directory)throw Error('Editor workspace changed');
    const owner=resolved.git_owner;
    if(owner?.supported!==true||typeof owner.repository!=='string'||!owner.repository)return null;
    const windows=/^[A-Za-z]:[\\/]/.test(owner.repository);
    const normalize=p=>windows?p.replaceAll('\\','/').toLowerCase():p;
    let after='';const cursors=new Set(),matches=[];
    for(let i=0;i<100;i++){
      const response=await global.fetch('/api/revision/projects?'+new URLSearchParams({limit:'40',...(after?{after}:{})}),{credentials:'same-origin'});
      const data=await response.json();if(!response.ok||data.ok!==true||!Array.isArray(data.projects))throw Error('Revision registry unavailable');
      for(const project of data.projects)if(typeof project.path==='string'&&normalize(project.path)===normalize(owner.repository)&&/^[a-f0-9]{32}$/.test(project.id))matches.push(project);
      if(!data.next_cursor){if(matches.length>1)throw Error('Ambiguous revision project');return matches[0]||null;}
      if(!/^[a-f0-9]{32}$/.test(data.next_cursor)||cursors.has(data.next_cursor))throw Error('Invalid revision registry cursor');cursors.add(data.next_cursor);after=data.next_cursor;
    }throw Error('Revision registry lookup incomplete');
  }
  async function prepare(root,status){
    const wanted=parseAddress(global.location),repository=await resolve(wanted.repo),store=storage(repository);
    const files=fileState(repository),recent=recentRepositories(repository);
    let app=null,owner=null,address=null,terminalLease=null,disposed=false,restoring=true,conservedDeparture=false,sessionAdmitted=false,cancelPrompt=null;
    // A missing repo is a chooser, not an implicit selection of the workspace root.
    const selected=wanted.explicitRepo;
    const notice=root.ownerDocument.createElement('p');notice.setAttribute('role','status');notice.dataset.mcelRepositoryStatus='';
    const show=message=>{notice.textContent=message;};
    const snapshot=()=>app?.documentWorkspaceState()||{openFiles:[],activeFile:'',dirty:false,busy:false};
    const canConserve=()=>app?.editorDraftsConserved()===true&&snapshot().openFiles.every(path=>store.read().openFiles.includes(path));
    const blocked=()=>restoring||snapshot().busy||(snapshot().dirty&&!(conservedDeparture&&canConserve()));
    const canonical=()=>selected?href(repository.repo,snapshot().activeFile):base;
    function saveState(s,mode='push'){
      if(disposed||restoring||!selected||!sessionAdmitted)return;
      try{
        if(address.commit(href(repository.repo,s.activeFile),mode)!==true)throw Error('Workspace address refused');
        store.write({openFiles:s.openFiles,activeFile:s.activeFile});
      }catch(e){show(String(e.message||e));}
    }
    function terminalAddress(){
      if(disposed||!selected||!sessionAdmitted)throw Error('Repository session not admitted');
      let current=store.read().terminal||'/applications/terminal';
      function enroll(){
        if(disposed)return null;
        if(!owner)return null;
        if(!terminalLease)terminalLease=owner.admit('repository-terminal','terminal',{
          bindingId:'repository-terminal',isCurrent:()=>!disposed,
          isDirty:()=>!!app?.getTerminalSessions('surface-node:code-editor.terminal')?.some(s=>s.busy),
          authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{},workspaceAddress:()=>current
        });
        return terminalLease;
      }
      return {read(){if(disposed)return null;enroll();return owner?owner.retainedAddress('repository-terminal','terminal'):store.read().terminal;},write(value){
        if(disposed)return false;
        try{
          const lease=enroll();
          if(owner){if(!lease?.isLive()||lease.commitAddress(value)!==true)return false;}
          else {store.write({terminal:value});}
          current=value;return true;
        }catch(_){return false;}
      }};
    }
    const protect=fn=>(...args)=>{try{return fn(...args);}catch(e){show(String(e.message||e));return false;}};
    const options={repository,repositorySelected:selected,sessionReady:()=>sessionAdmitted,changed:saveState,terminalAddress,
      recoverDraft:protect((...args)=>sessionAdmitted?files.recover(...args):null),writeDraft:protect(files.writeDraft),draftConserved:files.conserved,
      readView:protect(path=>files.view(path)),writeView:protect((path,v)=>files.view(path,v)),
      folders:protect(paths=>{if(!disposed&&!restoring)store.write({expandedDirectories:paths});})};
    // A deliberate choice is required. Browser-suppressed confirm() dialogs
    // must never count as consent to erase a stored session.
    function chooseSession(saved){
      const doc=root.ownerDocument,dialog=doc.createElement('dialog');
      dialog.dataset.mcelSessionRestore='';dialog.setAttribute('aria-label','Restore repository session');
      const title=doc.createElement('h2');title.textContent='Restore previous session?';
      const description=doc.createElement('p');description.textContent=`Repository ${repository.repo} has a saved session (${saved.openFiles.length} open files). Resetting it clears remembered tabs, folder state, terminal association, editor positions and browser recovery drafts. Files on disk are not changed.`;
      const restore=doc.createElement('button'),reset=doc.createElement('button');restore.type=reset.type='button';restore.textContent='Restore session';reset.textContent='Reset session';
      dialog.append(title,description,restore,reset);doc.body.append(dialog);
      return new Promise((resolve,reject)=>{
        let settled=false;const finish=choice=>{if(settled)return;settled=true;cancelPrompt=null;dialog.close();dialog.remove();resolve(choice);};
        cancelPrompt=()=>finish(null);
        dialog.addEventListener('cancel',e=>e.preventDefault());
        restore.addEventListener('click',()=>finish('restore'),{once:true});reset.addEventListener('click',()=>finish('reset'),{once:true});
        try{dialog.showModal();restore.focus();}catch(e){cancelPrompt=null;dialog.remove();reject(e);}
      });
    }
    async function mount(mounted){
      app=mounted;
      const region=root.querySelector('[data-mcel-native-file-tree]');
      if(!region)throw Error('Repository file navigation missing');
      const form=root.ownerDocument.createElement('form');form.dataset.mcelRepositoryChooser='';
      const label=root.ownerDocument.createElement('label');label.textContent='Repository root';
      const input=root.ownerDocument.createElement('input');input.name='repo';input.value=repository.repo;input.required=true;input.setAttribute('aria-label','Repository root');input.title='Directory relative to the configured workspace; . selects its root';label.append(input);
      const open=root.ownerDocument.createElement('button');open.type='submit';open.textContent='Open repository';form.append(label,open);
      const keep=root.ownerDocument.createElement('button');keep.type='submit';keep.textContent='Switch keeping recovery drafts';keep.title='Recovery drafts retain source text in this browser profile; they are not server backups.';form.append(keep);
      const browse=root.ownerDocument.createElement('button');browse.type='button';browse.textContent='Browse repositories';form.append(browse);
      const picker=root.ownerDocument.createElement('section');picker.hidden=true;picker.dataset.mcelRepositoryPicker='';picker.setAttribute('aria-label','Repository directory chooser');
      const pathLabel=root.ownerDocument.createElement('p'),list=root.ownerDocument.createElement('div');
      const up=root.ownerDocument.createElement('button'),choose=root.ownerDocument.createElement('button');
      up.type=choose.type='button';up.textContent='Parent directory';choose.textContent='Select this directory';picker.append(pathLabel,up,choose,list);
      let picked=repository.repo,listingSerial=0;
      async function listDirectories(repo){
        const serial=++listingSerial;list.replaceChildren();choose.disabled=true;up.disabled=true;pathLabel.textContent='Loading '+repo+'…';
        try{const dirs=await repositoryDirectories(repo);if(disposed||serial!==listingSerial)return;picked=repo;pathLabel.textContent=repo;choose.disabled=false;up.disabled=repo==='.';
          const make=(label,target)=>{const b=root.ownerDocument.createElement('button');b.type='button';b.textContent=label;b.addEventListener('click',()=>void listDirectories(target));list.append(b);};
          for(const dir of dirs)make(dir.name,dir.repo);
          for(const remembered of recent.read().filter(r=>r!==repo))make('Recent: '+remembered,remembered);
        }catch(e){if(!disposed&&serial===listingSerial){pathLabel.textContent=String(e.message||e);up.disabled=false;}}
      }
      browse.addEventListener('click',()=>{picker.hidden=!picker.hidden;if(!picker.hidden)void listDirectories(repository.repo);});
      up.addEventListener('click',()=>void listDirectories(picked.includes('/')?picked.slice(0,picked.lastIndexOf('/')):'.'));
      choose.addEventListener('click',()=>{input.value=picked;picker.hidden=true;});
      const revisions=root.ownerDocument.createElement('button');revisions.type='button';revisions.textContent='Find revision project';
      const revisionStatus=root.ownerDocument.createElement('p');revisionStatus.setAttribute('role','status');revisionStatus.dataset.mcelRevisionProject='';
      revisions.addEventListener('click',async()=>{revisions.disabled=true;try{const project=await revisionProject(repository);if(!disposed){revisionStatus.textContent=project?project.name+' · '+project.id+(project.archived?' · archived':''):'No registered revision project for this repository';revisionStatus.dataset.projectId=project?.id||'';if(project){const link=root.ownerDocument.createElement('a');link.href=nav().buildWorkspaceAddress('revision-control','/applications/revision-control/history',{project:project.id});link.textContent='Open revision history';link.addEventListener('click',event=>{if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;if(shell){event.preventDefault();const current=()=>!disposed&&!blocked()&&revisionStatus.dataset.projectId===project.id;if(!shell.requestWorkspaceOpen(global,'revision-control',link.getAttribute('href'),current))show('Revision navigation refused: finish pending or unsaved work.');}});revisionStatus.append(' · ',link);}}}catch(e){if(!disposed){revisionStatus.textContent=String(e.message||e);delete revisionStatus.dataset.projectId;}}finally{revisions.disabled=false;}});
      region.prepend(form,picker,revisions,revisionStatus,notice);root.dataset.mcelRepository=selected?repository.repo:'';keep.hidden=!selected;revisions.hidden=!selected;
      try{if(selected)recent.remember(repository.repo);}catch(e){show('Recent repositories not retained: '+String(e.message||e));}
      address=nav().bindWorkspaceAddress('code-editor');
      let shell=null;try{if(global.parent!==global)shell=global.parent.__mcelApplicationsShell;}catch(_){}
      if(shell){owner=shell.registerResourceNavigation(global,{
        bindingId:'code-editor-repository',isCurrent:()=>!disposed&&root.isConnected,
        isDirty:blocked,authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{},
        workspaceAddress:canonical,readEmbeddedAddress:(_owner,slot,id)=>selected&&sessionAdmitted&&slot==='repository-terminal'&&id==='terminal'?store.read().terminal:null,
        writeEmbeddedAddress:(_owner,slot,id,value,isCurrent)=>{
          if(!selected||!sessionAdmitted||slot!=='repository-terminal'||id!=='terminal'||!isCurrent()||disposed)return false;
          try{store.write({terminal:value});return true;}catch(_){return false;}
        }
      });if(!owner)throw Error('Repository navigation enrollment refused');}
      const unload=e=>{if(blocked()){e.preventDefault();e.returnValue='';}};
      global.addEventListener('beforeunload',unload);
      app.onDispose(()=>{disposed=true;cancelPrompt?.();global.removeEventListener('beforeunload',unload);terminalLease?.release();owner?.release();address.release();});
      form.addEventListener('submit',async e=>{
        e.preventDefault();const keeping=e.submitter===keep;
        if(restoring||snapshot().busy||snapshot().dirty&&(!keeping||!canConserve())){show('Save or discard unsaved work and finish pending operations before switching repositories.');return;}
        if(keeping&&snapshot().dirty&&!global.confirm('Leave this repository with its recovery drafts stored in this browser profile?'))return;
        open.disabled=keep.disabled=true;
        try{const target=await resolve(input.value);if(disposed)return;conservedDeparture=keeping;if(blocked())throw Error('Workspace became busy');if(selected&&target.scope===repository.scope){input.value=repository.repo;return;}
          if(!address.navigate(href(target.repo)))throw Error('Repository navigation refused');
        }catch(err){show(String(err.message||err));}finally{conservedDeparture=false;open.disabled=keep.disabled=false;}
      });
      global.McelUnifiedPresentationController?.refreshOperationalColor(root,{structureChanged:true});
      root.inert=true;
      try{
        if(!selected){if(address.commit(base,'replace')!==true)throw Error('Workspace address refused');show('Select a repository to open its workspace.');return;}
        let saved=store.read();
        if(saved.openFiles.length||saved.terminal||saved.expandedDirectories!==null||files.hasSavedState()){
          const decision=await chooseSession(saved);if(disposed||!decision)return;
          if(decision==='reset'){files.reset();saved=store.reset();}
        }
        sessionAdmitted=true;
        const explicit=wanted.file!==undefined,active=explicit?wanted.file:saved.activeFile||saved.openFiles.at(-1)||'';
        const inventory=await app.execute('intent:list-files');if(inventory.disposition!=='completed')throw Error('Repository inventory unavailable');
        const jobs=await app.execute('intent:aider-jobs');if(jobs.disposition!=='completed')throw Error('Repository job authority unavailable');
        // Verify explicit resource first, to prevent showing a different file at its address.
        if(active&&!await app.restoreEditorFile(active))throw Error('Addressed file unavailable: '+active);
        const missing=[];
        for(const file of saved.openFiles){if(file!==active&&!await app.restoreEditorFile(file))missing.push(file);}
        if(active&&!await app.restoreEditorFile(active))throw Error('Addressed file unavailable: '+active);
        if(!active)app.clearEditorActive();
        app.orderEditorTabs([...saved.openFiles,...(active?[active]:[])]);
        if(saved.expandedDirectories!==null)await app.restoreEditorFolders(saved.expandedDirectories);
        if(disposed)return;
        const s=snapshot();if(address.commit(href(repository.repo,s.activeFile),'replace')!==true)throw Error('Workspace address refused');
        // A failed remembered read must not erase names from storage automatically.
        if(!missing.length)store.write({openFiles:s.openFiles,activeFile:s.activeFile});
        if(missing.length)show('Unavailable remembered files: '+missing.join(', '));
      }catch(err){if(!disposed){show(String(err.message||err));status.dataset.error='true';status.textContent='Repository restoration incomplete';}}
      finally{restoring=false;if(!disposed)root.inert=false;}
    }
    return Object.freeze({repository,options,mount});
  }
  global.McelCodeEditorWorkspace=Object.freeze({prepare,storage,resolve,parseAddress,fileState,recentRepositories,repositoryDirectories,revisionProject});
})(window);
