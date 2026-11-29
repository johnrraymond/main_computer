"""Focused request-volume and CLI regressions, without live providers."""
from pathlib import Path
from types import SimpleNamespace
import ast
from unittest.mock import Mock
from main_computer.worker_runtime_supervisor import WorkerRuntimeSupervisor
from test_mcel_email_native import browser, page

ROOT=Path(__file__).resolve().parents[1]


def test_worker_periodic_reconcile_logs_only_changes_and_recovery():
    signal=Mock();runtime=SimpleNamespace(server=SimpleNamespace(signal=signal))
    supervisor=WorkerRuntimeSupervisor(runtime,interval_s=1)
    observations=iter([('READY','not_accepting'),('READY','not_accepting'),('CONNECTED','accepting'),RuntimeError('failed'),('CONNECTED','accepting')])
    def reconcile(**kwargs):
        observed=next(observations)
        if isinstance(observed,Exception): raise observed
        return {'runtime':{'state':observed[0],'phase':observed[1]}}
    supervisor.reconcile_now=reconcile
    runtime.read_worker_runtime_status=lambda:{}
    supervisor.update_status=lambda status:None
    cycles=[]
    def tick(_):
        cycles.append(1)
        if len(cycles)==5: supervisor._stop_event.set()
    supervisor._kick_event.wait=tick
    supervisor._run()
    transitions=[call.kwargs['state'] for call in signal.call_args_list if call.args[0]=='worker-runtime-supervisor-reconcile']
    assert transitions==['READY','CONNECTED','CONNECTED']
    assert any(call.args[0]=='worker-runtime-supervisor-error' for call in signal.call_args_list)
    assert len(cycles)==5


def test_http_access_log_only_skips_marked_successful_poll():
    # Exercise the actual method without importing the unrelated game assets
    # needed by viewport_state in the reduced source archive.
    tree=ast.parse((ROOT/'main_computer/viewport_http.py').read_text())
    method=next(n for n in tree.body if isinstance(n,ast.ClassDef)).body[0]
    ns={'Any':object};exec(compile(ast.Module(body=[method],type_ignores=[]),'<http>','exec'),ns)
    signal=Mock();h=SimpleNamespace(_email_quiet_poll=True,server=SimpleNamespace(signal=signal),client_address=('127.0.0.1',0))
    ns['log_message'](h,'"%s" %s %s','POST /api/applications/email HTTP/1.1','200','-')
    signal.assert_not_called()
    ns['log_message'](h,'"%s" %s %s','POST /api/applications/email HTTP/1.1','503','-')
    assert signal.call_count==1
    h._email_quiet_poll=False
    ns['log_message'](h,'"%s" %s %s','POST /api/applications/email HTTP/1.1','200','-')
    assert signal.call_count==2


def test_cached_mailbox_projection_and_adaptive_poll_schedule(page):
    page.add_script_tag(path=str(ROOT/'main_computer/web/applications/scripts/mcel-semantic-email-ports.js'))
    out=page.evaluate('''async()=>{
      let now=10000, calls=0, pending=false;const oldNow=Date.now;Date.now=()=>now;
      const original=window.fetch;
      try{
       const p=McelSemanticEmailPorts.create();
       window.fetch=async(url,options)=>{const q=JSON.parse(options.body);calls++;
        let d;
        if(q.request?.action==='status')d={done:true,result:{senders:{alpha:{email:'alpha@example.test'},beta:{email:'beta@example.test'}},observed_sources:['gofer','atomic']}};
        else if(pending)d={done:false,job:'slow',revision:0,pending:['alpha'],errors:{},result:null};
        else d={done:true,job:'complete',result:{messages:[{id:q.request.account,account:q.request.account}],available:1,total:1,page_size:20,truncated:false}};
        return {ok:true,json:async()=>({ok:true,errors:{},...d})};};
       const run=(name,args={})=>p.invoke({appId:'email',intentId:'intent:'+name,effectId:'effect:'+name+'.request',capabilityId:'capability:mail-reader',operation:name,runtimeMethod:name.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),risk:'external-read',arguments:args});
       await run('inventory');
       const select=async account=>{const folder=p.preferredFolder(account);return run('load-mailbox',{account,folder,query:''});};
       await select('account:alpha');await select('account:beta');
       const before=calls;pending=true;
       const rows=await select('account:alpha');const after=calls;
       const due=[p.mailPollDue()];await run('refresh');due.push(p.mailPollDue());
       now+=1000;due.push(p.mailPollDue());await run('refresh');
       now+=1000;due.push(p.mailPollDue());now+=1000;due.push(p.mailPollDue());await run('refresh');
       now+=2000;due.push(p.mailPollDue());now+=2000;due.push(p.mailPollDue());
       return {cached:rows.map(x=>x.id),admissionCalls:after-before,due};
      }finally{window.fetch=original;Date.now=oldNow;}
    }''')
    assert out=={'cached':['alpha'],'admissionCalls':0,'due':[True,False,True,False,True,False,True]}


def test_signal_sink_keeps_classified_email_and_single_supervisor_owner(capsys):
    tree=ast.parse((ROOT/'main_computer/viewport_server.py').read_text())
    method=next(m for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ViewportServer' for m in n.body if isinstance(m,ast.FunctionDef) and m.name=='signal')
    ns={'Any':object};exec(compile(ast.Module(body=[method],type_ignores=[]),'<signal>','exec'),ns)
    activity=Mock();h=SimpleNamespace(activity=activity,verbose=True)
    signal=ns['signal']
    signal(h,'http-request',method='POST',path='/api/applications/email')
    signal(h,'http-request',method='POST',path='/api/applications/email',email_classified=True)
    signal(h,'http-request',method='POST',path='/api/applications/other')
    signal(h,'worker-runtime-supervisor-reconcile',reason='periodic',state='READY')
    signal(h,'worker-runtime-supervisor-reconcile',reason='periodic',state='READY',loop_count=25)
    signal(h,'worker-runtime-supervisor-error',error='failed')
    assert activity.record_signal.call_count==4
    out=capsys.readouterr().out
    assert out.count('http-request')==2
    assert out.count('worker-runtime-supervisor-reconcile')==1
    assert 'worker-runtime-supervisor-error' in out
