/* Registry-mounted terminal. Each host owns one session; execution is injected. */
(function(global){
  "use strict";
  const elementId="element.compute.terminal", version="mcel.terminal-surface.v1";
  const mounted=new WeakMap(), loaders=new WeakMap(); let sequence=0;
  function load(win){
    if(win.Terminal && (win.FitAddon?.FitAddon || win.FitAddon)) return Promise.resolve();
    if(loaders.has(win))return loaders.get(win);
    const doc=win.document;
    function script(url){return new Promise((resolve,reject)=>{const s=doc.createElement("script");s.src=url;s.onload=resolve;s.onerror=()=>{s.remove();reject(Error("Terminal dependency unavailable"));};doc.head.append(s);});}
    const p=(async()=>{if(!doc.querySelector('[data-mcel-xterm-css]')){const css=doc.createElement('link');css.rel='stylesheet';css.href='https://cdn.jsdelivr.net/npm/@xterm/xterm/css/xterm.css';css.dataset.mcelXtermCss='';doc.head.append(css);}
      if(!win.Terminal)await script('https://cdn.jsdelivr.net/npm/@xterm/xterm/lib/xterm.js');
      if(!(win.FitAddon?.FitAddon||win.FitAddon))await script('https://cdn.jsdelivr.net/npm/@xterm/addon-fit/lib/addon-fit.js');
    })().catch(e=>{loaders.delete(win);throw e;});loaders.set(win,p);return p;
  }
  // Do not pass application-controlled escape sequences through to the terminal.
  const printable=value=>String(value??'').replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f]/g,'');
  const line=value=>printable(value).replace(/[\r\n\t]/g,' ');
  function mount(host,props={}){
    if(!host?.ownerDocument||mounted.has(host))throw Error('TERMINAL_SURFACE_HOST_INVALID_OR_MOUNTED');
    const doc=host.ownerDocument,win=doc.defaultView,port=props.port||{}, instanceId=`terminal-surface-${++sequence}`;
    const root=doc.createElement('section');root.className='mcel-terminal-surface-element';root.dataset.mcelElement=elementId;root.dataset.mcelElementId=elementId;root.dataset.mcelElementKind='terminal-session';root.dataset.mcelTerminalSurface=instanceId;root.dataset.mcelCommandPolicy='stage-only-until-user-enter';root.setAttribute('aria-label',props.label||'Terminal');
    function el(tag,cls,text){const n=doc.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
    function field(label,type,value){const wrap=el('label','mcel-terminal-field',label),input=el('input');input.type=type;input.value=value;wrap.append(input);return [wrap,input];}
    const controls=el('div','mcel-terminal-controls'),[cwdLabel,cwd]=field('Working directory','text',props.cwd||'.'),[timeoutLabel,timeout]=field('Timeout (seconds)','number',String(props.timeoutSeconds||15));timeout.min='1';timeout.max='60';controls.append(cwdLabel,timeoutLabel);
    const ai=el('div','mcel-terminal-ai'),[intentLabel,intent]=field('Ask AI for a command','text',''),suggest=el('button','','Stage Command'),aiStatus=el('div','mcel-terminal-ai-status','');suggest.type='button';ai.append(intentLabel,suggest,aiStatus);ai.hidden=typeof port.suggest!=='function';
    const view=el('div','mcel-terminal-viewport');view.dataset.mcelElementId='element.compute.terminal-view';view.setAttribute('data-mcel-chrome-exclusion','');view.setAttribute('aria-label','Terminal viewport');
    const status=el('div','mcel-terminal-status','Loading terminal…');status.setAttribute('role','status');
    const analysis=el('details','mcel-terminal-analysis'),summary=el('summary','','Terminal failure analysis'),toggle=el('button','','Raw'),raw=el('div','mcel-terminal-analysis-output');toggle.type='button';analysis.append(summary,toggle,raw);
    let analysisText='No terminal failure yet.',rawMode=false;
    function renderAnalysis(text=analysisText){analysisText=String(text);raw.replaceChildren();if(rawMode){raw.append(el('pre','',analysisText));return;}for(const [i,part] of analysisText.split(/```(?:[\w-]+)?\n?/).entries()){if(i%2)raw.append(el('pre','',part));else for(const paragraph of part.split(/\n{2,}/).filter(x=>x.trim())){const p=el('p');for(const segment of paragraph.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)){if(segment.startsWith('**')&&segment.endsWith('**'))p.append(el('strong','',segment.slice(2,-2)));else if(segment.startsWith('`')&&segment.endsWith('`'))p.append(el('code','',segment.slice(1,-1)));else p.append(doc.createTextNode(segment));}raw.append(p);}}}renderAnalysis();analysis.hidden=typeof port.analyze!=='function';
    const hint=el('div','mcel-terminal-hint','Enter runs. Up/Down recall history. Ctrl+L clears scrollback. Ctrl+C clears input (not a running process).');// Keep cwd and timeout as private execution state, not visible controls.
    root.dataset.compactTerminal='';
    intent.placeholder='Ask AI for a command…';intent.setAttribute('aria-label','Ask AI for a command');
    suggest.title='Stage a suggested command. Review it before pressing Enter.';
    aiStatus.setAttribute('role','status');
    root.append(view,status,analysis);host.append(root);
    if(props.aiFooter){ai.dataset.aiSession=props.historyKey||instanceId;props.aiFooter.append(ai);}else root.prepend(ai);
    view.title=hint.textContent;
    const interactive=props.interactive===true;let ptyCursor=0,ptyGeneration=null,ptyTimer=null,ptyConnected=false,ptyTail=Promise.resolve(),ptySize='';
    if(interactive){root.dataset.mcelTerminalInteractive='true';controls.hidden=true;ai.hidden=true;analysis.hidden=true;hint.textContent='Interactive PowerShell · Ctrl+C interrupts · Tab completes';view.title=hint.textContent;}
    const listeners=new AbortController(),subscribers=new Set();let terminal=null,fitAddon=null,dataSubscription=null,resize=null,destroyed=false,busy=false,suggesting=false,buffer='',history=[],cursor=-1,lastResult=null,analysisGeneration=0,revision=0;
    toggle.addEventListener('click',()=>{rawMode=!rawMode;toggle.textContent=rawMode?'Rendered':'Raw';renderAnalysis();},{signal:listeners.signal});
    const storageKey=props.historyKey?`main-computer-terminal-history-${props.historyKey}`:null;
    if(storageKey)try{const value=JSON.parse(win.localStorage.getItem(storageKey)||'[]');if(Array.isArray(value))history=value.filter(x=>typeof x==='string').map(line).slice(0,30);}catch(_){}
    const alive=()=>{if(destroyed)throw Error('TERMINAL_SURFACE_DESTROYED');};
    const snapshot=()=>{alive();return {instanceId,revision,cwd:cwd.value||'.',timeoutSeconds:Math.max(1,Math.min(60,Number(timeout.value)||15)),inputBuffer:buffer,history:[...history],busy,ready:!!terminal,lastResult:lastResult?{...lastResult}:null};};
    function renderedText(){alive();if(!terminal)return '';const b=terminal.buffer.active;let text='';for(let i=0;i<b.length;i++){const row=b.getLine(i);if(!row)continue;if(i&&!row.isWrapped)text+='\n';text+=row.translateToString(!b.getLine(i+1)?.isWrapped);}return text;}
    function notify(kind){if(destroyed)return;revision++;const event={kind,...snapshot()};for(const fn of [...subscribers])try{fn(event);}catch(e){console.error(e);}}
    function fit(){if(!destroyed&&fitAddon&&view.clientWidth&&view.clientHeight)try{fitAddon.fit();if(interactive&&ptyConnected&&!host.hidden){const size=terminal.cols+'x'+terminal.rows;if(size!==ptySize){ptySize=size;void enqueuePty('pty-resize',{cols:terminal.cols,rows:terminal.rows});}}}catch(_){} }
    async function writePtyReplay(reply){
      // Server offsets count Unicode code points, not UTF-16 code units.
      const points=Array.from(reply.data||'');
      const boundaries=(reply.restart_boundaries||[]).filter(n=>Number.isInteger(n)&&n>=0&&n<points.length);
      let pos=0;
      const write=async text=>{if(text&&!destroyed)await new Promise(resolve=>terminal.write(text,resolve));};
      for(const n of [...new Set(boundaries)].sort((a,b)=>a-b)){
        await write(points.slice(pos,n).join(''));
        if(destroyed)return;
        // Commit the old normal screen to scrollback before the new shell
        // emits absolute cursor moves. Restore full-screen scrolling and
        // home the cursor without clearing the terminal's saved history.
        await write('\x1b[?1049l\x1b[?6l\x1b[r\x1b[999;1H'+'\r\n'.repeat(terminal.rows)+'\x1b[H');
        pos=n;
      }
      await write(points.slice(pos).join(''));
    }
    function enqueuePty(action,payload={}){
      const task=ptyTail.then(async()=>{if(destroyed)return;try{const r=await port.pty(action,{...payload,cursor:ptyCursor});if(destroyed)return;if(ptyGeneration!==null&&ptyGeneration!==r.generation){terminal.reset();ptyCursor=0;ptyGeneration=r.generation;ptyConnected=false;return;}ptyGeneration=r.generation;if(r.reset)terminal.reset();if(r.data)await writePtyReplay(r);if(destroyed)return;ptyCursor=r.cursor;ptyConnected=true;status.textContent='Interactive terminal connected';}catch(e){ptyConnected=false;ptySize='';status.textContent='Terminal disconnected: '+String(e.message||e);}});ptyTail=task.catch(()=>{});return task;
    }
    async function pollPty(){if(destroyed)return;await enqueuePty('pty-read');if(!destroyed){fit();ptyTimer=win.setTimeout(pollPty,150);}}

    function prompt(){return `PS ${line(cwd.value||'.')}> `;}
    function redraw(){if(terminal)terminal.write(`\r\x1b[2K${prompt()}${buffer}`);}
    function stageCommand(command,options={}){alive();if(!terminal||busy||interactive)return false;buffer=line(command);if(options.cwd)cwd.value=line(options.cwd);cursor=-1;redraw();notify('stage');return true;}
    function writeBlock(label,value){if(value)terminal.writeln(`\x1b[33m${label}:\x1b[0m\r\n${printable(value)}`);}
    function setBusy(value){busy=value;cwd.disabled=value;timeout.disabled=value;suggest.disabled=value||suggesting;notify('busy');}
    async function runFromUser(){
      if(destroyed||busy||!terminal)return;const command=buffer.trim();terminal.writeln('');buffer='';cursor=-1;
      if(!command){terminal.write(prompt());notify('input');return;}
      if(typeof port.run!=='function'){status.textContent='Command execution is not authorized for this host.';terminal.write(prompt());notify('refused');return;}
      const request={command,cwd:cwd.value||'.',timeout_s:snapshot().timeoutSeconds};history=[command,...history.filter(x=>x!==command)].slice(0,30);
      if(storageKey)try{win.localStorage.setItem(storageKey,JSON.stringify(history));}catch(_){}
      setBusy(true);status.textContent='Terminal running';terminal.writeln(`\x1b[2mstarted ${new Date().toLocaleTimeString()}\x1b[0m`);
      const generation=++analysisGeneration;renderAnalysis('No terminal failure yet.');
      try{
        let result;try{result=await port.run(request);}catch(error){result={...request,ok:false,exit_code:null,error:String(error.message||error)};}
        if(destroyed)return;result=result||{};if(result.cwd)cwd.value=line(result.cwd);
        writeBlock('stdout',result.stdout);writeBlock('stderr',result.stderr);if(result.error)writeBlock('error',result.error);
        terminal.writeln(`\x1b[2mcwd: ${line(cwd.value)} | exit: ${line(result.exit_code)} | ${line(result.duration_ms)}ms\x1b[0m`);
        lastResult={command,cwd:cwd.value,exitCode:result.exit_code??null,durationMs:result.duration_ms??null,timedOut:!!result.timed_out,ok:result.ok!==false&&result.exit_code===0&&!result.timed_out,stdout:String(result.stdout||''),stderr:String(result.stderr||result.error||'')};
        status.textContent=lastResult.ok?'Terminal complete':lastResult.timedOut?'Terminal timed out':'Terminal exited with failure';notify('result');
        if(!lastResult.ok&&typeof port.analyze==='function'){analysis.open=true;renderAnalysis('Asking local model for terminal analysis…');Promise.resolve().then(()=>port.analyze({...result,command,cwd:cwd.value})).then(text=>{if(!destroyed&&generation===analysisGeneration)renderAnalysis(text||'No analysis returned.');},e=>{if(!destroyed&&generation===analysisGeneration)renderAnalysis(`Analysis failed: ${e.message||e}`);});}
      }finally{if(!destroyed){setBusy(false);terminal.write(prompt());if(view.contains(doc.activeElement))terminal.focus();}}
    }
    function input(data){if(destroyed||busy||!terminal)return;
      if(data==='\x7f'){buffer=Array.from(buffer).slice(0,-1).join('');redraw();}
      else if(data==='\x03'){buffer='';cursor=-1;terminal.writeln('^C');terminal.write(prompt());}
      else if(data==='\x0c'){terminal.clear();redraw();}
      else if(data==='\x1b[A'){if(history.length){cursor=Math.min(history.length-1,cursor+1);buffer=history[cursor];redraw();}}
      else if(data==='\x1b[B'){cursor=Math.max(-1,cursor-1);buffer=cursor<0?'':history[cursor];redraw();}
      else if(data.startsWith('\x1b')||data==='\r'||data==='\n')return;
      else {const text=line(data);if(!text.trim()&&!text.includes(' '))return;buffer+=text;terminal.write(text);}
      notify('input');
    }
    cwd.addEventListener('change',()=>{redraw();notify('cwd');},{signal:listeners.signal});timeout.addEventListener('change',()=>notify('timeout'),{signal:listeners.signal});
    suggest.addEventListener('click',async()=>{if(busy||suggesting||!terminal||!intent.value.trim())return;suggesting=true;suggest.disabled=true;aiStatus.textContent='Asking local AI…';const revisionAtRequest=revision;
      try{const result=await port.suggest({prompt:intent.value.trim(),cwd:cwd.value||'.'});if(destroyed)return;if(revision!==revisionAtRequest||busy){aiStatus.textContent='Suggestion not staged: terminal changed while awaiting AI.';return;}if(!result?.command)throw Error('No command returned');stageCommand(result.command,{cwd:result.cwd});aiStatus.textContent=`${result.description||''} Risk: ${result.risk||'unknown'}. Review the staged command, then press Enter.`;terminal.focus();}
      catch(e){if(!destroyed)aiStatus.textContent=`Suggestion failed: ${e.message||e}`;}finally{suggesting=false;if(!destroyed)suggest.disabled=busy;}
    },{signal:listeners.signal});
    async function resumePending(){
      if(!props.initialBusy||!port.state)return;
      setBusy(true);status.textContent='Reconnecting to running command';
      while(!destroyed){try{const r=await port.state();if(destroyed)return;if(!r.busy){const v=r.last_result;if(v){cwd.value=line(r.cwd);history=[...(r.history||[])].reverse();writeBlock('stdout',v.stdout);writeBlock('stderr',v.stderr);lastResult={command:v.command,cwd:r.cwd,exitCode:v.exit_code,ok:v.exit_code===0&&!v.timed_out,stdout:v.stdout||'',stderr:v.stderr||'',timedOut:!!v.timed_out};status.textContent=lastResult.ok?'Terminal complete':'Terminal exited with failure';}else status.textContent='Terminal ready';setBusy(false);terminal.write(prompt());return;}}catch(e){if(!destroyed)status.textContent='Waiting for Terminal Server';}await new Promise(r=>win.setTimeout(r,500));}
    }
    const ready=load(win).then(()=>{if(destroyed)return false;const Fit=win.FitAddon?.FitAddon||win.FitAddon;terminal=new win.Terminal({cursorBlink:true,convertEol:!interactive,fontFamily:'Consolas, monospace',fontSize:14,scrollback:2000,theme:{background:'#010201',foreground:'#a7d86d',cursor:'#f6c75b',selectionBackground:'#2f4f32'}});fitAddon=new Fit();terminal.loadAddon(fitAddon);terminal.open(view);
      // xterm onData also receives paste and programmatic input. It never executes.
      // Only a trusted keyboard Enter event crosses the command boundary.
      terminal.attachCustomKeyEventHandler(event=>{if(interactive)return true;if(event.key==='Enter'){if(event.type==='keydown'&&event.isTrusted&&!event.repeat&&!event.isComposing){event.preventDefault();void runFromUser();}return false;}return true;});
      dataSubscription=terminal.onData(data=>{if(interactive){if(ptyConnected)void enqueuePty('pty-input',{data});}else input(data);});if(win.ResizeObserver){resize=new win.ResizeObserver(fit);resize.observe(view);}fit();if(interactive){status.textContent='Connecting interactive terminal';notify('ready');void pollPty();return true;}terminal.writeln('Main Computer terminal');if(Array.isArray(props.initialHistory))history=[...props.initialHistory].reverse().slice(0,30);if(props.initialScrollback){terminal.writeln(printable(props.initialScrollback).replace(/\r?\n/g,'\r\n'));}else if(props.initialResult){writeBlock('stdout',props.initialResult.stdout);writeBlock('stderr',props.initialResult.stderr);}terminal.write(prompt());status.textContent='Terminal ready';notify('ready');void resumePending();return true;
    }).catch(e=>{if(!destroyed){dataSubscription?.dispose();resize?.disconnect();terminal?.dispose();terminal=null;fitAddon=null;status.textContent=`Terminal unavailable: ${e.message||e}`;notify('unavailable');}return false;});
    const api=Object.freeze({elementId,version,instanceId,root,aiControls:ai,ready,getState:snapshot,getRenderedText:renderedText,stageCommand,fit,focus(){alive();terminal?.focus();},subscribe(fn){alive();if(typeof fn!=='function')throw TypeError('subscriber required');subscribers.add(fn);return()=>subscribers.delete(fn);},destroy(){if(destroyed)return;destroyed=true;if(ptyTimer!==null)win.clearTimeout(ptyTimer);listeners.abort();resize?.disconnect();dataSubscription?.dispose();terminal?.dispose();subscribers.clear();mounted.delete(host);ai.remove();root.remove();}});mounted.set(host,api);return api;
  }
  global.McelTerminalSurfaceElement=Object.freeze({elementId,version,mount,getRenderedText:host=>mounted.get(host)?.getRenderedText()??''});global.McelElementRegistry.registerRenderer(elementId,mount);
})(window);
