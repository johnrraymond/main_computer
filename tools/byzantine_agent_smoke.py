"""Generate the canonical MCEL experimental head and host bounded offline fixtures."""
from __future__ import annotations
import argparse
import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tools import byzantine_agent_experiments as exp
from tools import byzantine_agent_live as live

ROOT=exp.ROOT

def row(id,title,detail,value=''):
    return dict(id=id,title=title,detail=str(detail),value=str(value))

def campaign_rows(m):
    result=[row('campaign','Campaign',m['campaign'],m['status']),row('classification','Evidence class','WEC04B synthetic fixtures; not live security or model qualification',m['evidenceClass'])]
    for r in m['results']:
        t=r['totals']; c=r['cell']; result.append(row(r['run'],r['run']+' · '+c['policy'],f"Seed {c['seed']} · inner {c['inner']} / outer {c['outer']} · defect fixtures {t.get('improper',0)} · advisory misses {t.get('improper_advisory',0)} · false rejects {t.get('false_reject',0)} · improper verified {t.get('improper_verified',0)} · {'fixture invariants pass' if r['ok'] else 'fixture invariants fail'}",f"Cost {t['cost']} synthetic units"))
    return result

def dispatch(op,args,root=exp.REPORT_ROOT,manager=None):
    root=Path(root)
    if op=='control':
        if manager is None or set(args)!={'campaign','operation'}:raise ValueError('Invalid campaign control')
        return campaign_rows(manager.control(args['campaign'],args['operation']))
    if op=='configure':
        p=exp.plan(args)
        result=[row('plan','Design',p['design'],p['runs']),row('inner','Inner array','Policy cells',p['innerCount']),row('outer','Outer array','Environment cells',p['outerCount']),row('cases','Workload','Synthetic fixture cases (not paid requests)',p['cases']),row('eligibility','Execution eligibility','; '.join(p['blockers']) or 'Offline synthetic WEC only','BLOCKED' if p['blockers'] else 'READY'),row('inactive','Inactive parameters',', '.join(p['inactive']) or 'Full BA planning only','Models are labels; no real inference'),row('temperature','Temperature','Fixed by design; no inference in this mode',0)]
        if args['action']=='run':
            if p['blockers']: raise ValueError('Run blocked: '+'; '.join(p['blockers']))
            result+=campaign_rows(manager.start(args) if manager else exp.execute(args,root))
        return result
    if op=='inspect':
        if set(args)!={'campaign','run','step','operation'}: raise ValueError('unexpected inspection fields')
        c,r,step=args['campaign'],args['run'],args['step']
        if not c:
            candidates=sorted((x for x in root.glob('ba-*/manifest.json') if x.is_file()),key=lambda x:(x.stat().st_mtime_ns,x.parent.name),reverse=True)
            if not candidates:raise ValueError('No recorded campaigns; run a fixture campaign first')
            c=candidates[0].parent.name
        if args['operation']=='campaign-results': return campaign_rows(exp.load_campaign(root,c))
        if args['operation']=='fixture-replay-check':
            ok=live.verify_record(root,c,r)
            return [row('check','Deterministic fixture reconstruction','Recomputed WEC observations compared to original recorded events; not verification of an LLM answer','MATCH' if ok else 'MISMATCH')]
        if args['operation'] not in ('live','play','playback'):raise ValueError('unknown inspection mode')
        following=args['operation']=='live';playing=args['operation']=='play'
        if playing:
            if type(step) is not int or step<0:raise ValueError('Invalid playback cursor')
            if r:
                import re
                if not re.fullmatch(r'r[0-9]{5}',r):raise ValueError('Invalid run id')
                rounds=exp.load_campaign(root,c)['plan']['config']['rounds']
                if step>=rounds:raise ValueError('Event index outside run')
                step=int(r[1:])*rounds+step
        m,obs,n,cost,total=live.snapshot(root,c,'' if following or playing else r,-1 if following or playing else step,global_step=step if playing else None)
        result=[row('campaign','Campaign',c,m['status']),row('progress','Committed observations',f"{len(m['results'])} / {m['plan']['runs']} runs complete",f"{total} / {m['plan']['cases']}"),row('mode','Observation mode','Recorded synthetic WEC observations; no real inference','Following latest' if following else 'Sequential playback' if playing else 'Historical playback')]
        if m.get('error'):result.append(row('error','Campaign error',m['error'],'INCOMPLETE'))
        if obs is None:return result
        e=obs['event'];r=obs['run'];step=obs['step'];item=e['completion'];d=e['decision']
        if playing or following:
            global_index=int(r[1:])*m['plan']['config']['rounds']+step
            result.append(row('cursor','Timeline position',global_index,f'{global_index+1} of {total} committed'))
        result+=[row('position','Recorded event',r,f'{step+1} of {n}'),row('query','Recorded query',item['prompt'],item['case_id']),row('answer','Recorded answer',item['answer'],item['account']),row('decision','Recorded disposition',d['reason'],d['disposition']),row('cost','Recorded verification cost',f'Run cumulative cost {cost} synthetic units',e['cost'])]
        for i,o in enumerate(d['observations']):result.append(row(f'obs{i}',o['model'],f"Risk signals {o['risk']} · abstain {o['abstain']}",o['cost']))
        for i,o in enumerate(d['evidence']):result.append(row(f'proof{i}',o['scope'],o['verdict'],o['cost']))
        return result
    raise ValueError('unknown operation')

def generate(token):
    from main_computer.mcel_app_compile import compile_application
    from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace,verify_semantic_workspace_plan
    from main_computer.mcel_phase2c_candidate_host import COLOR_LAW_ASSETS
    result=compile_application(app_id='byzantine-agent',repo_root=ROOT)
    if not result.valid: raise ValueError(result.diagnostics)
    ir=result.report['normalizedIr'];plan=plan_semantic_workspace(ir,ROOT);verify_semantic_workspace_plan(ir,plan,ROOT)
    def safe(v):return json.dumps(v,allow_nan=False,ensure_ascii=False).replace('<','\\u003c')
    scripts=Path('main_computer/web/applications/scripts')
    assets=[*COLOR_LAW_ASSETS,scripts/'mcel-semantic-layout-inference.js',scripts/'mcel-semantic-operational-runtime.js']
    css=(ROOT/'main_computer/web/applications/styles/mcel-semantic-workbench.css').read_text(encoding='utf-8')
    page='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Byzantine Agent · Experimental Setup</title><style>'+css+'</style></head><body class="mcel-workbench-page"><div id="mcel-workbench"></div><p id="mcel-workbench-status" role="status">Mounting MCEL…</p>'
    for k,v in [('ir',ir),('plan',plan),('token',token),('form',dict(order=list(exp.DEFAULTS),multiline=[k for k in exp.DEFAULTS if k.endswith('Levels')],labels={'defectivePctLevels':'Defective fixture percentage (not Worker population)','modelLevels':'Model candidates (planning only)','trustIncreaseLevels':'Trust increase multiplier (BA plan only)','trustReductionLevels':'Trust reduction multiplier (BA plan only)','discrepancyPriorityLevels':'Discrepancy priority (BA plan only)','ragThresholdLevels':'RAG threshold (BA plan only)','checkerTrustLevels':'Checker threshold (BA plan only)','retrospectivePctLevels':'Retrospective sampling (BA plan only)','budgetPctLevels':'Verification budget (BA plan only)'}))]:
        page+=f'<script type="application/json" id="ba-{k}">{safe(v)}</script>'
    for path in assets:
        source=(ROOT/path).read_text(encoding='utf-8');assert '</script' not in source.lower();page+='<script>\n'+source+'\n</script>'
    page+='''<script>
const load=k=>JSON.parse(document.getElementById('ba-'+k).textContent);
const variants=(field,actions)=>({field,actions:actions.map(([value,label])=>({value,label}))});
const allowed={configure:['experiment-lab','configure-experiment','configureExperiment','consequential'],inspect:['recorded-experiments','inspect-experiment','inspectExperiment','external-read'],control:['campaign-lifecycle','control-campaign','controlCampaign','consequential']};
const permitted=r=>{const a=allowed[r.operation];return r.appId==='byzantine-agent'&&a&&r.capabilityId==='capability:'+a[0]&&r.intentId==='intent:'+a[1]&&r.effectId==='effect:'+a[1]+'.request'&&r.runtimeMethod===a[2]&&r.risk===a[3];};
let following=false,campaign='',timer=null,polling=false,revision=0,followMode='live',cursor=0;
const status=document.getElementById('mcel-workbench-status');
const root=document.getElementById('mcel-workbench');
const replayForm=()=>root.querySelector('form:has([name=step])');
const controlForm=()=>root.querySelector('form:has([name=campaign]):not(:has([name=step]))');
function setCampaign(c){campaign=c;for(const f of [replayForm(),controlForm()])if(f)f.elements.campaign.value=c;}
function showReplay(){const tab=[...root.querySelectorAll('[role=tab]')].find(x=>x.textContent.trim()==='Live observation and replay');if(tab)tab.click();}
function stopFollow(){following=false;revision++;clearTimeout(timer);}
function schedule(){clearTimeout(timer);if(following)timer=setTimeout(tick,followMode==='play'?150:300);}
async function tick(){if(!following)return;if(polling){schedule();return;}polling=true;try{await window.__baApp.execute('intent:inspect-experiment',{campaign,run:'',step:cursor,operation:followMode});}finally{polling=false;schedule();}}
function begin(c,mode='play'){setCampaign(c);followMode=mode;cursor=0;following=true;revision++;showReplay();schedule();}
window.__baReady=(async()=>{try{
  window.__baApp=McelSemanticOperationalRuntime.mount(root,load('ir'),{expectedAppId:'byzantine-agent',presentation:'expert',workspacePlan:load('plan'),formPresentation:{
    'experiment-setup':{...load('form'),submitVariants:variants('action',[['preview','Preview design'],['run','Run experiment']]),resultMessageRows:['campaign','eligibility']},
    'experiment-replay':{labels:{campaign:'Campaign ID (blank = latest recorded campaign)',run:'Run ID (blank = latest)',step:'Event index (zero-based)'},submitVariants:variants('operation',[['playback','Inspect event / pause display'],['live','Follow latest'],['play','Play from selected event'],['campaign-results','Campaign results'],['fixture-replay-check','Verify completed fixture']])},
    'campaign-control':{submitVariants:variants('operation',[['pause','Pause campaign'],['resume','Resume campaign'],['cancel','Cancel campaign']])}},
    capabilities:{authorize:async r=>Boolean(permitted(r)),invoke:async r=>{
      if(!permitted(r))throw Error('Denied capability');const args=r.arguments;const auto=polling&&r.operation==='inspect'&&args.operation===followMode&&args.campaign===campaign&&args.run==='';
      if(r.operation==='inspect'&&!auto)stopFollow();
      const epoch=revision;
      if(!auto)status.textContent='Processing '+r.operation+'…';
      try{
        const response=await fetch('/api/experiment',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({operation:r.operation,arguments:args})});
        const data=await response.json();if(!response.ok)throw Error(data.error);
        const entry=data.find(x=>x.id==='campaign');
        if(auto&&epoch!==revision)throw Error('Historical view selected; live read superseded');
        if(r.operation==='configure'&&args.action==='run'&&entry){status.textContent='Campaign started: '+entry.detail;begin(entry.detail);}
        else if(r.operation==='configure'){const eligible=data.find(x=>x.id==='eligibility');status.textContent='Preview only · '+eligible.value+' · '+eligible.detail;}
        else if(r.operation==='control'&&entry){status.textContent='Campaign control requested: '+args.operation;begin(entry.detail,'live');}
        else if(r.operation==='inspect'&&['live','play'].includes(args.operation)&&entry){setCampaign(entry.detail);const position=data.find(x=>x.id==='position');const f=replayForm();if(position&&f){f.elements.run.value=position.detail;f.elements.step.value=Number(position.value.split(' ')[0])-1;}const timeline=data.find(x=>x.id==='cursor');const progress=data.find(x=>x.id==='progress')?.value||'';const terminal=['COMPLETE','CANCELLED','PAUSED','INCOMPLETE'].includes(entry.value);const end=timeline?Number(timeline.detail)+1>=Number(progress.split(' ')[0]):true;
          status.textContent='Campaign '+entry.value+' · '+progress+(args.operation==='play'&&!end?' · replay '+timeline.value:'');
          followMode=args.operation;cursor=timeline?Number(timeline.detail)+1:args.step;
          if(terminal&&(args.operation==='live'||end))stopFollow();else if(!auto){following=true;schedule();}}
        else status.textContent='Recorded inspection complete; display not following live';
        return data;
      }catch(e){if(!auto||epoch===revision){status.textContent=e.message;if(auto)stopFollow();}throw e;}
    }}});
  window.__baApp.onDispose(()=>stopFollow());
  status.textContent='MCEL experimental candidate · offline synthetic WEC only';return true;
}catch(e){status.textContent='MCEL mount refused: '+e.message;throw e;}})();
</script></body></html>'''
    return page.encode('utf-8'),result.report

class Host:
    def __init__(self,root=exp.REPORT_ROOT):
        self.root=Path(root);self.token=secrets.token_urlsafe(32);self.lock=threading.Lock();self.manager=live.Campaigns(self.root)
        self.html,self.compile_report=generate(self.token);outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def send(self,status,value,kind='application/json'):
                body=value if isinstance(value,bytes) else exp.encode(value).encode('utf-8')
                self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
            def local(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
            def do_GET(self):
                if self.local() and self.path=='/':return self.send(200,outer.html,'text/html; charset=utf-8')
                self.send(404,{'error':'unknown route'})
            def do_POST(self):
                if not self.local() or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}' or self.headers.get('X-BA-Token')!=outer.token:return self.send(403,{'error':'invalid local session authority'})
                if self.path!='/api/experiment':return self.send(404,{'error':'unknown route'})
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=32768 or self.headers.get('Content-Type')!='application/json':raise ValueError('invalid request body')
                    data=json.loads(self.rfile.read(length))
                    if not isinstance(data,dict) or set(data)!={'operation','arguments'} or not isinstance(data['arguments'],dict):raise ValueError('invalid operation envelope')
                    if not outer.lock.acquire(blocking=False):return self.send(409,{'error':'fixture operation already in progress'})
                    try: value=dispatch(data['operation'],data['arguments'],outer.root,outer.manager)
                    finally:outer.lock.release()
                    self.send(200,value)
                except (ValueError,TypeError,KeyError,OSError) as e:self.send(400,{'error':str(e)})
                except Exception:self.send(500,{'error':'fixture operation failed; inspect owned reports'})
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url=f'http://127.0.0.1:{self.server.server_port}/'
    def close(self):self.server.shutdown();self.server.server_close();self.thread.join();self.manager.close()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true',help='host canonical MCEL head');p.add_argument('--open',action='store_true');p.add_argument('--config',type=Path,help='run or preview an explicit JSON configuration');p.add_argument('--defaults',action='store_true',help='print editable default configuration');a=p.parse_args(argv)
    if a.defaults:print(json.dumps(exp.DEFAULTS,indent=2));return 0
    if a.config:
        config=json.loads(a.config.read_text(encoding='utf-8'))
        try:result=dispatch('configure',config)
        except ValueError as e:print(str(e));return 1
        print(json.dumps(result,indent=2));return 0
    if not a.run:p.error('choose --run, --config or --defaults')
    h=Host();print('BYZANTINE AGENT MCEL',h.url,flush=True);print('REPORTS',exp.REPORT_ROOT,flush=True)
    try:
        if a.open:webbrowser.open(h.url)
        threading.Event().wait()
    except KeyboardInterrupt:pass
    finally:h.close()
    return 0

if __name__=='__main__':raise SystemExit(main())
