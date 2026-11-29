/* OO01B: fixed workbook commands over a private port bound to the isolated
 * editor host. Retain the read-only OO01A probe for regression testing. */
(function (win) {
  'use strict';
  let state = 'sdk-loading', busy = false, sdk = null, initSeen = false;
  const sdkPath = '/sdkjs-plugins/v1/plugins.js';
  function readCommand() {
    try {
      var s = Api.GetActiveSheet(), range = typeof Api.GetSelection === 'function' ? Api.GetSelection() : s.GetSelection();
      return JSON.stringify({ok:true,sheet:s.GetName(),range:range.GetAddress(true,true,'xlA1',false).replace(/\$/g,''),a1:s.GetRange('A1').GetValue(),b1:s.GetRange('B1').GetValue()});
    } catch (e) { return JSON.stringify({ok:false,error:'OFFICE_READ_COMMAND_FAILED'}); }
  }
  // The SDK bootstrap creates Asc.plugin before the editor injects the
  // command API during plugin_init. Install callbacks synchronously before
  // window.load; never load a second SDK over an active bootstrap.
  function bind() {
    const p = win.Asc && win.Asc.plugin;
    if (!p || typeof p !== 'object') { state = 'sdk-unavailable'; return; }
    sdk = sdkPath;
    state = 'awaiting-init';
    p.init = function () {
      initSeen = true;
      if (state === 'awaiting-init' || state === 'command-api-unavailable') {
        state = typeof p.callCommand === 'function' ? 'ready' : 'command-api-unavailable';
      }
    };
    p.button = function () {};
  }
  function probe() {
    if (state !== 'ready' || busy) return Promise.resolve({ok:false,error:'PLUGIN_NOT_READY_OR_BUSY'});
    busy = true;
    return new Promise(resolve => {
      let done = false;
      const finish = value => { if(done)return; done=true; clearTimeout(timer); busy=false; resolve(value); };
      const timer = setTimeout(() => { state='command-timeout'; finish({ok:false,error:'PLUGIN_COMMAND_TIMEOUT'}); }, 15000);
      try {
        win.Asc.plugin.callCommand(readCommand, false, false, raw => {
          try { if(typeof raw !== 'string'||raw.length>100000) throw Error(); const v=JSON.parse(raw); if(typeof v.ok!=='boolean')throw Error(); finish(v); }
          catch (_) { finish({ok:false,error:'INVALID_PLUGIN_RESPONSE'}); }
        });
      } catch (_) { state='command-failed'; finish({ok:false,error:'PLUGIN_COMMAND_FAILED'}); }
    });
  }
  Object.defineProperty(win,'MCWorkbookPluginProbe',{value:Object.freeze({status:()=>({state,sdk,initSeen,pluginObject:!!(win.Asc && win.Asc.plugin),commandAvailable:typeof (win.Asc && win.Asc.plugin && win.Asc.plugin.callCommand) === 'function'}),read:probe}),writable:false,configurable:false});
  let bridge=null, boundChannel=null, writable=false, lastId=0, disposed=false;
  function admittedHost(source){
    // All frames between the plugin and the isolated host must have the same
    // origin. The first host ancestor is the only permitted binder.
    try{let w=win;for(let depth=0;depth<8;depth++){
      if(w.parent===w)return false;w=w.parent;
      if(w.location.origin!==win.location.origin)return false;
      if(w.location.pathname==='/mc-editor-host.html'){
        const params=new URLSearchParams(w.location.hash.slice(1));
        return w===source&&params.get('channel')===boundChannel;
      }
    }}catch(_){}return false;
  }
  function command(event){const m=event.data;if(disposed||!m||m.type!=='mc-oo-plugin-command'||!Number.isSafeInteger(m.id)||m.id<=lastId)return;
    lastId=m.id;const op=m.operation,mutating=op==='applyWrites'||op==='attachComment';
    function respond(raw){if(!disposed&&bridge)bridge.postMessage({type:'mc-oo-plugin-result',id:m.id,raw});}
    function reject(error){respond(JSON.stringify({ok:false,error}));}
    if(state!=='ready'||busy){reject('PLUGIN_NOT_READY_OR_BUSY');return;}
    if(mutating&&!writable){reject('WRITE_NOT_PERMITTED');return;}
    const contract=win.McelOnlyOfficeWorkbookHost;let args;
    try{args=contract.validate(op,m.arguments);}catch(e){reject(String(e.message||'INVALID_REQUEST').slice(0,120));return;}
    busy=true;let done=false;
    function finish(raw){if(done)return;done=true;clearTimeout(timer);busy=false;respond(raw);}
    const timer=setTimeout(()=>{state='command-timeout';finish(JSON.stringify({ok:false,error:mutating?'WRITE_OUTCOME_UNKNOWN':'PLUGIN_COMMAND_TIMEOUT'}));},15000);
    try{win.Asc.scope=win.Asc.scope||{};win.Asc.scope.mcOoWorkbookRequest={op,args};
      win.Asc.plugin.callCommand(contract.workbookCommand,false,mutating,raw=>{
        if(done)return;
        try{const result=contract.parseResult(raw);if(!result.ok&&result.error==='PARTIAL_WRITE_POSSIBLE')state='command-failed';finish(raw);}
        catch(_){state='command-failed';finish(JSON.stringify({ok:false,error:mutating?'WRITE_OUTCOME_UNKNOWN':'INVALID_PLUGIN_RESPONSE'}));}
      });
    }catch(_){state='command-failed';finish(JSON.stringify({ok:false,error:mutating?'WRITE_OUTCOME_UNKNOWN':'PLUGIN_COMMAND_FAILED'}));}
  }
  function receive(event){const m=event.data;if(disposed||bridge||state!=='ready'||!m||m.type!=='mc-oo-plugin-bind'||event.origin!==win.location.origin||typeof m.writable!=='boolean'||typeof m.channel!=='string'||!/^[a-f0-9-]{36}$/i.test(m.channel)||event.ports?.length!==1)return;
    boundChannel=m.channel;if(!admittedHost(event.source)){boundChannel=null;return;}
    bridge=event.ports[0];writable=m.writable;bridge.onmessage=command;bridge.start();bridge.postMessage({type:'mc-oo-plugin-bound',channel:boundChannel});
  }
  if(typeof win.addEventListener==='function'){
    win.addEventListener('message',receive);
    win.addEventListener('pagehide',()=>{disposed=true;if(bridge)bridge.close();bridge=null;},{once:true});
  }
  bind();
})(window);
