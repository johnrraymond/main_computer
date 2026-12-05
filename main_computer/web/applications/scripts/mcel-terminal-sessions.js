/* A navigation roster of independent registry-owned terminal surfaces.
 * No command execution authority beyond the port supplied by the host. */
(function(global){
  'use strict';
  function mount(navigation,workspace,props={}){
    const doc=workspace.ownerDocument, sessions=new Map();
    let next=0, selected=null, disposed=false;
    const nav=props.workspaceAddress?global.McelResourceNavigation:null,base='/applications/terminal';
    const embedded=props.embeddedAddress||null;
    let initial=null,invalidAddress=false,hydrating=true,address=null;
    if(embedded){try{const href=embedded.read();if(href!==null)initial=new URL(global.McelResourceNavigation.workspaceAddress('terminal',href),'https://mcel.invalid').searchParams.get('session');}catch(_){invalidAddress=true;}}
    if(nav){try{const u=new URL(global.location.href);if(u.pathname===base){u.searchParams.delete('mcel-shell-child');u.searchParams.delete('mcel-task');nav.workspaceAddress('terminal',u.pathname+u.search);initial=u.searchParams.get('session');}}catch(_){invalidAddress=true;}}
    function publish(mode='push'){if(embedded&&!disposed)return embedded.write(global.McelResourceNavigation.buildWorkspaceAddress('terminal',base,selected?{session:selected}:{}))===true;if(!nav||!address||disposed)return true;try{return address.commit(nav.buildWorkspaceAddress('terminal',base,selected?{session:selected}:{}),mode);}catch(_){return false;}}
    const add=doc.createElement('button');add.type='button';add.textContent='+ New terminal';add.dataset.mcelTerminalAdd='';
    const list=doc.createElement('div');list.dataset.mcelTerminalList='';list.setAttribute('role','group');list.setAttribute('aria-label','Terminal sessions');
    const empty=doc.createElement('p');empty.dataset.mcelTerminalEmpty='';empty.textContent='No terminal sessions. Select New terminal to begin.';
    const interactive=doc.createElement('button');interactive.type='button';interactive.textContent='+ Interactive terminal';interactive.dataset.mcelTerminalInteractiveAdd='';interactive.hidden=!props.port?.pty;const footer=doc.createElement('div');footer.dataset.terminalAiFooter='';footer.hidden=true;
    navigation.dataset.compactTerminalNav='';navigation.append(add,interactive,list,footer);workspace.append(empty);
    function refresh(structureChanged=false){
      let stateChanged=false;
      empty.hidden=selected!==null;
      for(const [id,session] of sessions){
        const active=id===selected,busy=session.element.getState().busy;
        if(session.host.hidden===active)session.host.hidden=!active;
        const ai=session.ai;if(ai)ai.toggleAttribute('data-inactive',!active);
        if(session.open.getAttribute('aria-pressed')!==String(active)){session.open.setAttribute('aria-pressed',String(active));stateChanged=true;}
        if(session.row.dataset.selected!==String(active))session.row.dataset.selected=String(active);
        if(session.remove.disabled!==busy){session.remove.disabled=busy;stateChanged=true;}
        const title=busy?'Wait for the running command to finish':'Delete '+session.label;
        if(session.remove.title!==title)session.remove.title=title;
        const text=session.label+(busy?' (running)':'');if(session.open.textContent!==text)session.open.textContent=text;
      }
      footer.hidden=![...footer.children].some(ai=>!ai.hidden&&!ai.hasAttribute('data-inactive'));
      if(stateChanged||structureChanged)props.onPresentationChange?.({structureChanged});
    }
    function select(id,focus=false,structureChanged=false,commit=true){
      if(disposed||!sessions.has(id))return false;
      const before=selected;selected=id;if(commit&&!hydrating&&!publish()){selected=before;showError(Error("Session address refused"));return false;}refresh(structureChanged);const session=sessions.get(id);session.element.fit();
      if(focus)session.element.ready.then(ready=>{if(ready&&!disposed&&selected===id)session.element.focus();});
      return true;
    }
    function create(focus=false,record=null){
      if(disposed)return null;
      const id=record?.id||'session-'+(++next),label=record?.label||'Terminal '+next;
      const host=doc.createElement('div');host.dataset.mcelTerminalSession=id;host.hidden=false;
      // Keep existing xterm instances attached and hidden, not remounted.
      workspace.append(host);
      let element;try{element=global.McelElementRegistry.mountElement('element.compute.terminal',host,{label,aiFooter:footer,cwd:record?.cwd,historyKey:record?.id,initialResult:record?.last_result,initialHistory:record?.history,initialBusy:record?.busy,initialScrollback:record?.scrollback,interactive:record?.mode==='interactive',port:record?{...props.port,run:req=>props.port.run({...req,session_id:id}),pty:(action,request)=>props.port.pty(action,{...request,session_id:id}),state:async()=>{const r=await props.port.list();const session=r.sessions.find(s=>s.id===id);if(!session)throw Error("Session removed");return session;}}:props.port});}catch(error){host.remove();throw error;}
      const row=doc.createElement('div');row.dataset.mcelTerminalRow=id;
      const open=doc.createElement('button');open.type='button';open.dataset.mcelTerminalSelect=id;open.setAttribute('aria-label',label);
      const remove=doc.createElement('button');remove.type='button';remove.dataset.mcelTerminalDelete=id;remove.textContent='×';remove.setAttribute('aria-label','Delete '+label);
      row.append(open,remove);list.append(row);
      const session={id,label,host,element,row,open,remove,ai:element.aiControls};sessions.set(id,session);
      session.unsubscribe=element.subscribe(()=>refresh());
      open.addEventListener('click',()=>select(id,true));remove.addEventListener('click',()=>{if(props.port?.delete)props.port.delete(id).then(()=>drop(id,true)).catch(showError);else drop(id,true);});
      if(!hydrating)select(id,focus,true);else{host.hidden=true;refresh(true);}return id;
    }
    function drop(id,focus=false){
      const session=sessions.get(id);if(disposed||!session||session.element.getState().busy)return false;
      const ids=[...sessions.keys()],index=ids.indexOf(id),wasSelected=selected===id;
      session.unsubscribe();session.element.destroy();session.host.remove();session.row.remove();sessions.delete(id);
      if(wasSelected){selected=null;const replacement=ids[index+1]||ids[index-1];if(replacement)return select(replacement,focus,true);else {publish();if(focus)add.focus();}}
      else if(focus)sessions.get(selected)?.open.focus();
      refresh(true);return true;
    }
    function active(){return sessions.get(selected)?.element||null;}
    function showError(e){empty.hidden=false;empty.textContent='Terminal service unavailable: '+String(e.message||e);}
    async function remoteAdd(mode='command'){add.disabled=true;interactive.disabled=true;try{const r=await props.port.create({mode,label:mode==='interactive'?'Interactive terminal':undefined});if(!disposed)create(true,r.session);}catch(e){showError(e);}finally{add.disabled=false;interactive.disabled=false;}}
    const onAdd=()=>props.port?.create?remoteAdd():create(true);add.addEventListener('click',onAdd);interactive.addEventListener('click',()=>remoteAdd('interactive'));
    if(nav)address=nav.bindWorkspaceAddress('terminal',href=>{if(disposed||hydrating)return false;const id=new URL(href,'https://mcel.invalid').searchParams.get('session');if(id===null){selected=null;refresh();return true;}return select(id,false,false,false);});
    if(props.port?.list){add.disabled=true;interactive.disabled=true;props.port.list().then(async r=>{if(disposed)return;for(const record of r.sessions)create(false,record);hydrating=false;if(invalidAddress||initial!==null&&!sessions.has(initial)){selected=null;refresh();showError(Error('Addressed terminal session unavailable'));return;}if(initial!==null){select(initial,false,false,false);if(!embedded)publish('replace');}else if(!embedded&&r.sessions.length){select(r.sessions.at(-1).id,false,false,false);publish('replace');}else if(!nav&&!embedded)await remoteAdd();else refresh();}).catch(e=>{hydrating=false;showError(e);}).finally(()=>{add.disabled=false;interactive.disabled=false;});}else try{hydrating=false;create();}catch(error){add.removeEventListener('click',onAdd);navigation.replaceChildren();empty.remove();throw error;}
    return Object.freeze({getActive:active,getAddress:()=>global.McelResourceNavigation?.buildWorkspaceAddress('terminal',base,selected?{session:selected}:{}),getSessions:()=>[...sessions.values()].map(s=>({id:s.id,label:s.label,selected:s.id===selected,busy:s.element.getState().busy})),destroy(){if(disposed)return;disposed=true;address?.release();add.removeEventListener('click',onAdd);for(const s of sessions.values()){s.unsubscribe();s.element.destroy();s.host.remove();s.row.remove();}sessions.clear();selected=null;add.remove();interactive.remove();list.remove();footer.remove();delete navigation.dataset.compactTerminalNav;empty.remove();}});
  }
  global.McelTerminalSessions=Object.freeze({mount});
})(window);
