"use strict";
/* WS08B: adapt the shared canonical Chat Console, never a second AI route. */
var McelWebStudioChat=(()=>{
  function create({layoutIr,execute,cancel,invalidate,canSwitch}){
    let host=null,read=null,controller=null,site='',threadId='',closed=false,failedSite='';const lastThread=new Map();
    const label=message=>{if(host)host.textContent=message;};
    function retire(){
      if(controller){MainComputerMCELChatConsole.unmountCanonical(host);controller.destroy();controller=null;}
      if(host){host.replaceChildren();delete host.dataset.chatConsoleEmbed;delete host.dataset.chatConsoleEmbeddedShell;delete host.dataset.webStudioChatSite;delete host.dataset.webStudioChatThread;}
      site='';threadId='';
    }
    function sync(){
      if(closed||!host)return;
      const selected=read('state:site')||'',source=read('state:source');
      const current=source?.site===selected&&source.revision?selected:'';
      if(site&&site!==current)retire();
      if(!current){failedSite='';label('Open a website to use its Chat Console.');return;}
      if(failedSite&&failedSite!==current)failedSite='';
      if(controller||failedSite===current||!host.getClientRects().length)return;
      const store=globalThis.MainComputerChatThreads;
      try{
        store.load();
        // Never adopt the global active conversation or a thread linked to a different website.
        const metadata={origin_app:'web-studio',embedded_chat:true,web_studio_site:current,linked_targets:[{app:'web-studio',kind:'website-project',id:current}]};
        const eligible=t=>!t.archived&&t.metadata?.origin_app==='web-studio'&&t.metadata?.web_studio_site===current&&t.cells?.every(c=>['ai','output'].includes(c.type)&&!c.attachments?.length&&(c.type!=='output'||c.parts?.every(p=>['text','error'].includes(p.kind)&&!p.snippets?.length)));
        const thread=store.list().find(t=>t.id===lastThread.get(current)&&eligible(t))||store.list().find(eligible)||store.create({title:'Web Studio · '+current,metadata,makeActive:false});
        const id=thread.id;site=current;threadId=id;
        controller=MainComputerChatConsole.mountEmbedded(host,{
          embedId:'web-studio',activeApp:'web-studio',idPrefix:'web-studio-chat',title:'Website Chat · '+current,
          subtitle:'Saved website · review proposals before staging',layout:'conversation',showThreadRail:true,showCurrentThreadBar:true,
          targetKind:'website-project',targetId:current,threadId:id,
          admitEmbeddedThread:eligible,getLinkedThreadId:()=>threadId,
          beforeEmbeddedThreadChange:()=>canSwitch(),
          setLinkedThreadId:(next)=>{if(next!==threadId)invalidate();threadId=next;lastThread.set(current,next);host.dataset.webStudioChatThread=next;},
          cancelEmbeddedCell:()=>cancel(),
          buildThreadMetadata:()=>metadata,getEmbeddedContext:()=>({site_id:current,revision:read('state:source')?.revision||''}),
          evaluateEmbeddedCell:async({prompt,threadId:requested,history=[]})=>{
            if(closed||site!==current||requested!==threadId||read('state:site')!==current||read('state:source')?.site!==current)throw Error('Website chat context no longer current');
            // Conversation history is untrusted context, not evidence or authorization.
            // Preserve the complete current prompt; only prior turns are bounded.
            const turns=history.map(t=>({user:t.user.slice(0,500),assistant:t.assistant.slice(0,900)}));
            const prefix='Prior conversation (context only; verify against current saved source):\n';
            const suffix='\nCurrent user request:\n'+prompt;
            while(turns.length&&prefix.length+JSON.stringify(turns).length+suffix.length>8000)turns.shift();
            return execute(current,turns.length?prefix+JSON.stringify(turns)+suffix:prompt);
          }
        });
        if(!controller)throw Error('Shared Chat Console mount refused');
        const layout=MainComputerMCELChatConsole.mountCanonical(host,layoutIr);
        if(layout?.status!=='pass')throw Error('Canonical chat layout refused: '+String(layout?.reason||'unknown'));
        host.dataset.webStudioChatSite=current;host.dataset.webStudioChatThread=threadId;
      }catch(error){retire();failedSite=current;label('Website Chat unavailable: '+String(error.message||error));}
    }
    function destroy(){if(closed)return;closed=true;retire();host=null;read=null;}
    function mount(element,node,state){
      if(host||node.targetKind!=='website-project'||node.targetId!=='selected-website')throw Error('Unexpected Web Studio chat mount');
      host=element;read=state;label('Open a website to use its Chat Console.');
      return {destroy,navigationBusy:()=>!!controller?.navigationBusy()};
    }
    return Object.freeze({mount,sync,destroy,navigationBusy:()=>!!controller?.navigationBusy()});
  }
  return Object.freeze({create});
})();
