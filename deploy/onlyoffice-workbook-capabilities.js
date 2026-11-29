/* OO01: isolated-origin workbook commands. Load inside the existing editor host,
 * after origin/config admission. No application cookies or arbitrary command text. */
(function(global){
  'use strict';
  const allowed=new Set(['getSelection','getWorksheets','getCell','getRange','getWorkbookSnapshot','applyWrites','attachComment']);
  const maxCells=4096,maxBytes=2000000;
  function fail(code){throw Error(code);}
  function plain(v){return v!==null&&typeof v==='object'&&!Array.isArray(v);}
  function exact(v,keys){return plain(v)&&Object.keys(v).sort().join('|')===keys.slice().sort().join('|');}
  function cell(v){if(typeof v!=='string'||!/^\$?[A-Z]{1,3}\$?[1-9][0-9]{0,6}$/.test(v))fail('INVALID_CELL');
    const m=/^([A-Z]+)(\d+)$/.exec(v.replace(/\$/g,''));let c=0;for(const ch of m[1])c=c*26+ch.charCodeAt(0)-64;
    const r=Number(m[2]);if(c>16384||r>1048576)fail('INVALID_CELL');return {ref:m[0],r,c};}
  function bounds(v){if(typeof v!=='string')fail('INVALID_RANGE');const p=v.split(':');if(p.length>2)fail('INVALID_RANGE');const a=cell(p[0]),b=cell(p[1]||p[0]);
    const count=(b.r-a.r+1)*(b.c-a.c+1);if(b.r<a.r||b.c<a.c||count>maxCells)fail('RANGE_LIMIT');return a.ref+(p.length===2?':'+b.ref:'');}
  function sheet(v){if(typeof v!=='string'||!v||v.length>31)fail('INVALID_SHEET');return v;}
  function scalar(v){return v===null||typeof v==='boolean'||typeof v==='number'&&Number.isFinite(v)||typeof v==='string'&&v.length<=32767;}
  function formula(v){return typeof v==='string'&&v.length<=8192&&(v===''||v.startsWith('='));}
  function validate(op,a){if(!allowed.has(op)||!plain(a)||JSON.stringify(a).length>maxBytes)fail('INVALID_REQUEST');
    if(['getSelection','getWorksheets','getWorkbookSnapshot'].includes(op)){if(!exact(a,[]))fail('INVALID_REQUEST');return {};}
    if(op==='attachComment'){if(!exact(a,['text'])||typeof a.text!=='string'||!a.text.trim()||a.text.length>100000)fail('INVALID_COMMENT');return {text:a.text};}
    if(op==='getCell'||op==='getRange'){if(!exact(a,['sheet','range']))fail('INVALID_REQUEST');return {sheet:sheet(a.sheet),range:op==='getCell'?cell(a.range).ref:bounds(a.range)};}
    if(!(exact(a,['writes'])||exact(a,['writes','guards']))||!Array.isArray(a.writes)||!a.writes.length||a.writes.length>128)fail('INVALID_WRITES');
    const guards=a.guards===undefined?[]:a.guards; if(!Array.isArray(guards)||guards.length>128)fail('GUARD_LIMIT');
    const seenGuards=new Set();const validatedGuards=guards.map(g=>{if(!exact(g,['sheet','cell','expected'])||!exact(g.expected,['value','formula'])||!scalar(g.expected.value)||!formula(g.expected.formula))fail('INVALID_GUARD');const s=sheet(g.sheet),ref=cell(g.cell).ref,k=JSON.stringify([s,ref]);if(seenGuards.has(k))fail('DUPLICATE_GUARD');seenGuards.add(k);return {sheet:s,cell:ref,expected:g.expected};});
    const seen=new Set();return {guards:validatedGuards,writes:a.writes.map(w=>{if(!exact(w,['sheet','cell','kind','value','expected'])||!exact(w.expected,['value','formula'])||!scalar(w.expected.value)||!formula(w.expected.formula))fail('INVALID_WRITE');
      const s=sheet(w.sheet),ref=cell(w.cell).ref,k=JSON.stringify([s,ref]);if(seen.has(k))fail('DUPLICATE_WRITE');seen.add(k);
      if(w.kind==='formula'){if(!formula(w.value)||!w.value)fail('INVALID_FORMULA');}
      else if(w.kind!=='value'||!scalar(w.value)||w.value===null||typeof w.value==='string'&&/^[=+\-@]/.test(w.value))fail('INVALID_VALUE');
      return {sheet:s,cell:ref,kind:w.kind,value:w.value,expected:w.expected};})};}
  // Serialized by the native ONLYOFFICE plugin, so this function is self-contained.
  function workbookCommand(){
    var changed=0,writing=false;
    try{
      var req=Asc.scope.mcOoWorkbookRequest,op=req.op,a=req.args,limit=4096,total=0,chars=0;
      function error(c){throw new Error(c);}
      function scalar(v){if(v===null||v===undefined)return null;if(typeof v==='string'||typeof v==='boolean'||typeof v==='number'&&isFinite(v))return v;error('UNSUPPORTED_CELL_VALUE');}
      function rangeAddress(r){var s=r.GetAddress(true,true,'xlA1',false);if(typeof s!=='string')error('UNSUPPORTED_RANGE');return s.replace(/\$/g,'');}
      function coordinates(ref){var p=ref.split(':'),m,n;
        function parse(s){var x=/^([A-Z]{1,3})([1-9][0-9]{0,6})$/.exec(s),c=0,i;if(!x)error('UNSUPPORTED_RANGE');for(i=0;i<x[1].length;i++)c=c*26+x[1].charCodeAt(i)-64;return [Number(x[2]),c];}
        if(p.length>2)error('UNSUPPORTED_RANGE');m=parse(p[0]);n=parse(p[1]||p[0]);if(n[0]<m[0]||n[1]<m[1]||n[0]>1048576||n[1]>16384||n[0]<1||n[1]<1)error('UNSUPPORTED_RANGE');return [m[0],m[1],n[0],n[1]];}
      function address(r,c){var s='';for(;c;c=Math.floor((c-1)/26))s=String.fromCharCode(65+(c-1)%26)+s;return s+r;}
      function sheetByName(name){var s=Api.GetSheet(name);if(!s||s.GetName()!==name)error('SHEET_NOT_FOUND');return s;}
      // GetFormula returns raw cell text when a cell has no formula. A leading
      // '=' alone cannot distinguish a formula from imported literal text.
      var worksheetFunctions=null;
      function readCell(s,ref){var r=s.GetRange(ref),v=scalar(r.GetValue()),f=r.GetFormula();
        if(typeof f==='string'&&f.charAt(0)==='='){
          if(!worksheetFunctions){if(typeof Api.GetWorksheetFunction!=='function')error('FORMULA_STATUS_UNAVAILABLE');worksheetFunctions=Api.GetWorksheetFunction();}
          if(!worksheetFunctions||typeof worksheetFunctions.ISFORMULA!=='function')error('FORMULA_STATUS_UNAVAILABLE');
          var isFormula=worksheetFunctions.ISFORMULA(r);
          if(typeof isFormula!=='boolean')error('FORMULA_STATUS_UNAVAILABLE');
          if(!isFormula)f='';
        }else f='';
        chars+=JSON.stringify([ref,v,f]).length;if(chars>1800000)error('RESPONSE_LIMIT');return {cell:ref,value:v,formula:f};}
      function readRange(s,ref){var b=coordinates(ref),n=(b[2]-b[0]+1)*(b[3]-b[1]+1),r,c,cells=[];total+=n;if(total>limit)error('SNAPSHOT_CELL_LIMIT');
        for(r=b[0];r<=b[2];r++)for(c=b[1];c<=b[3];c++)cells.push(readCell(s,address(r,c)));return {sheet:s.GetName(),range:ref,cells:cells};}
      var result,s,i,w,old,targets=[];
      if(op==='getSelection'){s=Api.GetActiveSheet();result={sheet:s.GetName(),range:rangeAddress(typeof Api.GetSelection==='function'?Api.GetSelection():s.GetSelection())};}
      else if(op==='getWorksheets'||op==='getWorkbookSnapshot'){
        var sheets=Api.GetSheets();if(!sheets||sheets.length>32)error('SHEET_LIMIT');result={sheets:[]};
        for(i=0;i<sheets.length;i++){s=sheets[i];result.sheets.push(op==='getWorksheets'?{name:s.GetName()}:readRange(s,rangeAddress(s.GetUsedRange())));}
      }else if(op==='getCell'||op==='getRange'){result=readRange(sheetByName(a.sheet),a.range);}
      else if(op==='attachComment'){
        s=Api.GetActiveSheet();var selection=typeof Api.GetSelection==='function'?Api.GetSelection():s.GetSelection();
        if(!selection||typeof selection.AddComment!=='function')error('COMMENT_UNAVAILABLE');
        writing=true;var comment=selection.AddComment(a.text,'Main Computer');if(comment===false)error('EDITOR_WRITE_REFUSED');changed=1;result={message:'Code add-on attached'};
      }else if(op==='applyWrites'){
        // Compare all expected values/formulas before any mutation. This is
        // optimistic conflict detection, not an editor transaction/rollback.
        var guards=a.guards||[];for(i=0;i<guards.length;i++){w=guards[i];s=sheetByName(w.sheet);old=readCell(s,w.cell);if(old.value!==w.expected.value||old.formula!==w.expected.formula)error('STALE_DEPENDENCY');}
        for(i=0;i<a.writes.length;i++){w=a.writes[i];s=sheetByName(w.sheet);old=readCell(s,w.cell);
          if(old.value!==w.expected.value||old.formula!==w.expected.formula)error('STALE_CELL');
          var target=s.GetRange(w.cell);if(typeof target.SetValue!=='function')error('CELL_WRITE_API_UNAVAILABLE');targets.push(target);}
        // Community Edition supports formula insertion through SetValue with
        // an '=' prefix. SetFormula is a paid-edition API. The validated kind
        // still distinguishes explicit formulas from literal scalar writes.
        writing=true;
        for(i=0;i<a.writes.length;i++){w=a.writes[i];var ok=targets[i].SetValue(w.value);if(ok===false)error('EDITOR_WRITE_REFUSED');changed++;}
        result={applied:changed};
      }else error('INVALID_OPERATION');
      return JSON.stringify({ok:true,result:result});
    }catch(e){return JSON.stringify({ok:false,error:writing?'PARTIAL_WRITE_POSSIBLE':String(e&&e.message||'EDITOR_COMMAND_FAILED').slice(0,120),applied:changed});}
  }
  const pluginPath='/sdkjs-plugins/mc-workbook-probe/index.html';
  const mutation=op=>op==='applyWrites'||op==='attachComment';
  function parseResult(raw){if(typeof raw!=='string'||raw.length>maxBytes)fail('INVALID_EDITOR_RESPONSE');const result=JSON.parse(raw);
    if(!plain(result)||typeof result.ok!=='boolean'||result.ok&&!plain(result.result)||!result.ok&&typeof result.error!=='string')fail('INVALID_EDITOR_RESPONSE');return result;}
  // Only descend through this editor host's own iframe tree. Never search the
  // MC parent, another workbook, a popup, or a cross-origin frame.
  function findPlugin(){const matches=[];let budget=128;
    function walk(w,depth){if(depth>8||--budget<0)return;try{
      if(w.location.origin!==global.location.origin)return;
      if(w.location.pathname===pluginPath){matches.push({win:w,doc:w.document});return;}
      for(let i=0;i<w.frames.length&&budget>0;i++)walk(w.frames[i],depth+1);
    }catch(_){} }
    for(let i=0;i<global.frames.length&&budget>0;i++)walk(global.frames[i],1);
    if(matches.length>1)fail('AMBIGUOUS_PLUGIN_FRAME');return matches[0]||null;
  }
  function install({editor,origin,channel,isReady,canWrite=()=>false}){
    if(!editor||typeof isReady!=='function'||typeof canWrite!=='function'||typeof channel!=='string'||!channel||global.parent===global)fail('INVALID_HOST_BINDING');
    const u=new URL(origin);if(u.origin!==origin||u.protocol!=='https:'||!['dev','debug','safe','unleashed'].some(x=>u.hostname===x+'.main-computer.localhost'))fail('INVALID_PARENT_ORIGIN');
    let busy=false,closed=false,poisoned=false,port=null,bound=null,pending=null,timer=null,sequence=0;
    function reply(id,op,body){if(closed)return;
      if(op==='attachComment')global.parent.postMessage({type:'mc-oo-comment-result',channel,requestId:id,ok:body.ok,message:body.ok?body.result.message:body.error},origin);
      else global.parent.postMessage({type:'mc-oo-workbook-result',channel,requestId:id,operation:op,...body},origin);}
    function disconnect(){if(port){port.close();port=null;}bound=null;}
    function current(){try{const f=findPlugin();return !!(bound&&f&&f.win===bound.win&&f.doc===bound.doc);}catch(_){return false;}}
    function finish(body,poison=false){if(!pending)return;const {id,op}=pending;pending=null;busy=false;clearTimeout(timer);if(poison){poisoned=true;disconnect();}reply(id,op,body);}
    function uncertain(){if(pending)finish({ok:false,error:mutation(pending.op)&&pending.sent?'WRITE_OUTCOME_UNKNOWN':'AUTOMATION_TIMEOUT'},true);}
    function dispatch(){if(!pending||closed)return;if(!current()||!isReady()){finish({ok:false,error:'EDITOR_RELOAD_REQUIRED'},true);return;}
      if(mutation(pending.op)&&!canWrite()){finish({ok:false,error:'WRITE_NOT_PERMITTED'});return;}
      pending.sent=true;try{port.postMessage({type:'mc-oo-plugin-command',id:pending.seq,operation:pending.op,arguments:pending.args});}catch(_){uncertain();}}
    function receivePlugin(event){if(closed||poisoned||!pending)return;const m=event.data;
      if(!current()||!isReady()){uncertain();return;}
      if(m&&m.type==='mc-oo-plugin-bound'&&!pending.sent){if(m.channel!==channel){uncertain();return;}dispatch();return;}
      if(!m||m.type!=='mc-oo-plugin-result'||m.id!==pending.seq||!pending.sent)return;
      try{const r=parseResult(m.raw);finish(r,!r.ok&&['PARTIAL_WRITE_POSSIBLE','WRITE_OUTCOME_UNKNOWN','PLUGIN_COMMAND_TIMEOUT','PLUGIN_COMMAND_FAILED','INVALID_PLUGIN_RESPONSE'].includes(r.error));}
      catch(_){finish({ok:false,error:mutation(pending.op)?'WRITE_OUTCOME_UNKNOWN':'INVALID_EDITOR_RESPONSE'},true);}}
    function connect(){if(closed||!pending)return;
      try{const f=findPlugin();if(!f){if(Date.now()<pending.connectUntil){setTimeout(connect,100);return;}finish({ok:false,error:'PLUGIN_FRAME_UNAVAILABLE'});return;}
        // OO01A's readiness probe is read-only; do not bind until SDK init.
        const status=f.win.MCWorkbookPluginProbe?.status();if(status?.state!=='ready'){if(Date.now()<pending.connectUntil){setTimeout(connect,100);return;}finish({ok:false,error:'PLUGIN_NOT_READY'});return;}
        const link=new MessageChannel();bound=f;port=link.port1;port.onmessage=receivePlugin;port.onmessageerror=uncertain;port.start();
        f.win.postMessage({type:'mc-oo-plugin-bind',channel,writable:canWrite()},global.location.origin,[link.port2]);
      }catch(e){finish({ok:false,error:e.message==='AMBIGUOUS_PLUGIN_FRAME'?e.message:'PLUGIN_BIND_FAILED'},true);}}
    function receive(event){const m=event.data;if(closed||event.source!==global.parent||event.origin!==origin||!m||m.channel!==channel||!['mc-oo-workbook','mc-oo-comment'].includes(m.type)||typeof m.requestId!=='string'||!/^[a-f0-9-]{36}$/i.test(m.requestId))return;
      const id=m.requestId,op=m.type==='mc-oo-comment'?'attachComment':m.operation;
      // Comments have their own consequential MCEL capability; do not accept
      // them on the workbook read/write route.
      if(m.type==='mc-oo-workbook'&&op==='attachComment'){global.parent.postMessage({type:'mc-oo-workbook-result',channel,requestId:id,operation:op,ok:false,error:'INVALID_OPERATION'},origin);return;}
      if(!isReady()||busy||poisoned){reply(id,op,{ok:false,error:poisoned?'EDITOR_RELOAD_REQUIRED':'EDITOR_NOT_READY_OR_BUSY'});return;}
      let args;try{args=validate(op,m.type==='mc-oo-comment'?{text:m.text}:m.arguments);if(mutation(op)&&!canWrite())fail('WRITE_NOT_PERMITTED');}
      catch(e){reply(id,op,{ok:false,error:String(e.message||e).slice(0,120)});return;}
      busy=true;pending={id,op,args,seq:++sequence,sent:false,connectUntil:Date.now()+6000};timer=setTimeout(uncertain,25000);
      if(port)dispatch();else connect();
    }
    global.addEventListener('message',receive);
    const dispose=()=>{closed=true;pending=null;clearTimeout(timer);disconnect();global.removeEventListener('message',receive);};
    dispose.isBusy=()=>busy||poisoned||closed;return dispose;
  }
  global.McelOnlyOfficeWorkbookHost=Object.freeze({install,validate,workbookCommand,parseResult});
})(window);
