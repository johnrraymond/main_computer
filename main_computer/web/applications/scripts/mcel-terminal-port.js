/* Live authenticated transport. An element has no ambient network authority. */
(function(global){'use strict';
  function create(options={}){
    const scope=options.repository;
    async function post(path,payload,allowFailure=false){const response=await global.fetch(path,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(scope&&path.endsWith("/terminal/run")?{...payload,repo_scope:scope.repo}:payload)});const result=await response.json();if((!response.ok||result.ok===false)&&!allowFailure)throw Error(result.error||`HTTP ${response.status}`);return {...result,ok:response.ok&&result.ok!==false};}
    const lifecycle=(action,payload={})=>post('/api/applications/terminal/run',{action,...payload});
    const port={list:()=>lifecycle('list'),create:(payload={})=>lifecycle('create',payload),pty:(action,payload)=>lifecycle(action,payload),delete:id=>lifecycle('delete',{session_id:id}),health:()=>lifecycle('health'),run:request=>post('/api/applications/terminal/run',request,true),suggest:request=>post('/api/applications/terminal/suggest',request),async analyze(result){const reply=await post('/api/chat',{prompt:['Analyze this failed Main Computer terminal command. Be concise; explain the likely cause and next command or correction.',`Command: ${result.command||''}`,`Working directory: ${result.cwd||'.'}`,`Exit code: ${result.exit_code}`,`Timed out: ${Boolean(result.timed_out)}`,`Stdout:\n${result.stdout||''}`,`Stderr:\n${result.stderr||result.error||''}`].join('\n\n')});return reply.content;}};return Object.freeze(port);
  }
  global.McelTerminalPort=Object.freeze({create});
})(window);
