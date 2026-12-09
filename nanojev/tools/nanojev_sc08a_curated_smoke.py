"""SC08A2: self-contained ten-challenge smoke. Default runs all ten serially.
Offline authored algorithms are not live AI evidence. --local allows one bounded request.
"""
from __future__ import annotations
import argparse, contextlib, hashlib, json, os, random, subprocess, sys, time, traceback
from pathlib import Path
from urllib.request import Request, urlopen
from tools.sc08.curated import CHALLENGES
from tools.sc08.authored_solvers import SOLVERS
from tools.sc08.experiment import Component, trial, digest
from tools.sc08.vm import Program
from tools.nanojev_sc08a_discovery_bakeoff import Store, LANG, LAB, LAB_SHA, ROOT

METHODS=('random','beam','beam_wide','beam_expanded','best_first')
BUDGET=192
SECONDS=2
FUEL=250000
PREDICT=1024
CONTEXT=4096
DEFAULT=ROOT/'runtime/reports/space-captain-sc08a-curated/self-contained-v2'
SYSTEM='''Solve a newly encountered Space Captain technology problem by inventing a general executable algorithm. Use the supplied public laws, not a guessed fixed plan. Write solve(s,limit) -> list of legal actions, from the initial state s. You may use metered legal(s), transition(s,a), value(s), won(s); use no other external functions. The same program will be tested on two unseen instances of different sizes. Do not hardcode the supplied sample. Return exactly a JSON object with "source" (Python-subset solve and optional helper functions) and "abstraction" (one short explanation). Prefer a concise structural algorithm over exhaustive search. No Markdown fences.\n'''+LANG

@contextlib.contextmanager
def exclusive(path):
    """OS-released lock: no competing processes, including on Windows."""
    with open(path,'a+b') as f:
        f.seek(0,2)
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as e:raise RuntimeError('ANOTHER_CURATED_SMOKE_IS_RUNNING') from e
            try:yield
            finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            try:fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as e:raise RuntimeError('ANOTHER_CURATED_SMOKE_IS_RUNNING') from e
            try:yield
            finally:fcntl.flock(f.fileno(),fcntl.LOCK_UN)

def configuration(seed):
    files=[Path(__file__),Path(__file__).parent/'nanojev_sc08a_discovery_bakeoff.py',Path(__file__).parent/'sc08/curated.py',Path(__file__).parent/'sc08/authored_solvers.py',Path(__file__).parent/'sc08/experiment.py',Path(__file__).parent/'sc08/vm.py',LAB/'foundry/curated_timeline.js',LAB/'lab.js',LAB/'policy.js']
    return {'seed':seed,'ids':[c.id for c in CHALLENGES],'budget':BUDGET,'expandedBudget':BUDGET*4,'seconds':SECONDS,'solverFuel':FUEL,'numCtx':CONTEXT,'numPredict':PREDICT,'sources':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}

def instances(seed,index):
    rng=random.Random(f'{seed}:SC08A1:{index}')
    return (rng.randrange(1000,999999),6),[(rng.randrange(1000000,2000000000),8),(rng.randrange(1000000,2000000000),16)]

def prompt(c,sample):
    return {'system':SYSTEM,'user':{'challenge':c.title,'conceptBucket':list(c.bucket),'description':c.prompt,'publicComponentSource':c.source,'sampleInitial':sample,'actionLimit':'min(64,2*n+8)','oracleBudget':BUDGET,'wallSeconds':SECONDS,'instructionBudget':FUEL}}

def run_trial(c,mode,seed,n,source=None):
    budget=BUDGET*(4 if mode=='beam_expanded' else 1)
    return trial(c,mode,seed,n,budget,min(64,2*n+8),source,SECONDS,FUEL)

def report_trial(row):
    print('SC08A2 TRIAL',row['method'],'n',row['size'],'seed',row['seed'],'success',row['success'],'calls',row['oracleCalls'],'seconds',row['seconds'],'detail',row['error'] or row['reason']+'; '+row['replay'],flush=True)

def request_model(store,prefix,p,model,url,timeout):
    body={'model':model,'stream':False,'format':'json','keep_alive':0,'messages':[{'role':'system','content':p['system']},{'role':'user','content':json.dumps(p['user'],ensure_ascii=False)}],'options':{'temperature':0.1,'num_ctx':CONTEXT,'num_predict':PREDICT,'num_thread':2}}
    return request_chat_once(store,prefix,body,url,timeout)

def request_chat_once(store,prefix,body,url,timeout):
    """Shared SC08 one-shot transport. No replay after an interrupted POST."""
    model=body['model']
    # At most one POST. A recorded request without a result is an interrupted
    # attempt, not permission to launch another expensive generation.
    if store.exists(prefix+'/model-result.json'):return store.read(prefix+'/model-result.json')
    if store.exists(prefix+'/model-request.json'):
        result={'status':'ERROR','error':'INTERRUPTED_MODEL_REQUEST_NOT_RETRIED'}
        store.write(prefix+'/model-result.json',result);return result
    if not url.startswith(('http://','https://')):url='http://'+url
    url=url.rstrip('/')
    store.write(prefix+'/model-request.json',{'url':url,'body':body,'timeout':timeout});start=time.monotonic()
    try:
        with urlopen(Request(url+'/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=timeout) as r:raw=json.load(r)
        store.write(prefix+'/model-raw.json',raw)
        if raw.get('error'):raise ValueError('MODEL_ERROR '+str(raw['error']))
        if raw.get('done_reason')=='length':raise ValueError('MODEL_OUTPUT_TRUNCATED')
        v=json.loads(raw['message']['content'])
        result={'status':'OK','value':v,'model':raw.get('model',model),'evalCount':raw.get('eval_count'),'promptEvalCount':raw.get('prompt_eval_count'),'seconds':time.monotonic()-start}
    except Exception as e:result={'status':'ERROR','error':f'{type(e).__name__}: {e}','seconds':time.monotonic()-start,'model':model}
    store.write(prefix+'/model-result.json',result);return result

def timeline(seed,completed):
    r=subprocess.run(['node',str(LAB/'foundry/curated_timeline.js')],input=json.dumps({'seed':seed,'results':[{'id':e['id'],'qualified':e['qualified']} for e in completed]}),capture_output=True,text=True,encoding='utf-8',timeout=30)
    if r.returncode:raise RuntimeError(f'TIMELINE exit={r.returncode}\nstdout={r.stdout}\nstderr={r.stderr}')
    return json.loads(r.stdout)

def summarize(store,config,completed):
    rows=[r for e in completed for r in e['controls']+e.get('solverTrials',[])]
    summary={}
    for r in rows:
        x=summary.setdefault(r['method'],{'trials':0,'successes':0,'oracleCalls':0,'seconds':0})
        x['trials']+=1;x['successes']+=int(r['success']);x['oracleCalls']+=r['oracleCalls'];x['seconds']+=r['seconds']
    report={'schema':'sc08a2.curated.v2','status':'COMPLETE' if len(completed)==10 else 'RUNNING','qualification':'AUTHORED_COMPONENT_SMOKE_ONLY', 'solverProvenance':'OFFLINE_AUTHORED_ALGORITHMS_NOT_LIVE_AI' if all(e['arm']=='authored' for e in completed) else 'SEE_PER_CHALLENGE_ARM','config':config,'completed':len(completed),'total':10,'results':completed,'summary':summary,'gameTimeline':timeline(config['seed'],completed)}
    store.write('report.json',report);return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,default=DEFAULT)
    p.add_argument('--seed',type=int,default=8082026)
    g=p.add_mutually_exclusive_group();g.add_argument('--local',action='store_true',help='one optional Ollama request');g.add_argument('--paste',action='store_true',help='deprecated alias for unattended offline smoke');g.add_argument('--controls-only',action='store_true',help='run all challenges without an authored solver or model');g.add_argument('--show-prompt',action='store_true',help='display the pending prompt, with no inference')
    p.add_argument('--model',default=os.environ.get('SC08_MODEL'));p.add_argument('--ollama',default=os.environ.get('OLLAMA_HOST','http://127.0.0.1:11434'));p.add_argument('--model-timeout',type=int,default=120)
    a=p.parse_args(argv)
    if a.paste:print('SC08A2 --paste is deprecated; running unattended offline smoke',flush=True)
    if a.local and not a.model:p.error('--local requires --model (or SC08_MODEL); no large model is selected automatically')
    if not 10<=a.model_timeout<=300:p.error('--model-timeout must be 10..300 seconds')
    if not 0<=a.seed<=2147483647:p.error('--seed must be 0..2147483647')
    if a.run_dir==DEFAULT and a.local:
        a.run_dir=DEFAULT.with_name('local-v2-'+digest(a.model)[:12])
    elif a.run_dir==DEFAULT and a.controls_only:
        a.run_dir=DEFAULT.with_name('controls-v2')
    store=Store(a.run_dir.resolve());print('SC08A2 REPORT',store.path/'report.json',flush=True)
    try:
      with exclusive(store.path/'run.lock'):
        config=configuration(a.seed)
        if config['sources'][str((LAB/'lab.js').relative_to(ROOT))]!=LAB_SHA:raise RuntimeError('SC07AB LAB SOURCE DRIFT; expected '+LAB_SHA)
        if store.exists('config.json'):
            if store.read('config.json')!=config:raise RuntimeError('RESUME_CONFIG_OR_SOURCE_DRIFT; use a fresh --run-dir')
        else:store.write('config.json',config)
        completed=[]
        for item in CHALLENGES:
            k=item.id+'/completed.json'
            if not store.exists(k):break
            completed.append(store.read(k))
        if len(completed)==10:
            summarize(store,config,completed);print('SC08A2 COMPLETE 10/10',flush=True);return 0
        while len(completed)<len(CHALLENGES):
            i=len(completed);item=CHALLENGES[i];prefix=item.id;c=Component(item.source,item.verifier)
            sample,held=instances(a.seed,i)
            pp=prompt(item,c.initial(*sample));store.write(prefix+'/prompt.json',pp)
            # Archive the released prompt for reproducibility; never wait for stdin.
            text=pp['system']+'\n\n'+json.dumps(pp['user'],indent=2,ensure_ascii=False)
            prompt_path=store.path/prefix/'prompt.txt';prompt_path.write_text(text,encoding='utf-8')
            print('SC08A2 RELEASE',f'{i+1}/10',item.title,'game turn',4*(i+1),'prompt',prompt_path,flush=True)
            if a.show_prompt:print(text,flush=True)
            if a.show_prompt:
                summarize(store,config,completed);return 0
            # Persist selected arm before the model or any holdout runs. On resume,
            # never change a solver after observing its holdout performance.
            arm='local' if a.local else 'controls-only' if a.controls_only else 'authored'
            if store.exists(prefix+'/arm.json'):
                chosen=store.read(prefix+'/arm.json')
                if chosen!={'arm':arm,'model':a.model if a.local else None}:raise RuntimeError('PENDING_ARM_MISMATCH; resume with original arm/model')
            else:store.write(prefix+'/arm.json',{'arm':arm,'model':a.model if a.local else None})
            if store.exists(prefix+'/frozen.json'):frozen=store.read(prefix+'/frozen.json')
            else:
                response=None
                if a.local:response=request_model(store,prefix,pp,a.model,a.ollama,a.model_timeout)
                elif arm=='authored':
                    abstraction,source=SOLVERS[item.id]
                    response={'status':'OK','provenance':'OFFLINE_AUTHORED_ALGORITHM','value':{'source':source,'abstraction':abstraction}}
                frozen={'arm':arm,'response':response,'source':None,'error':None}
                if response is not None:
                    try:
                        if response['status']!='OK':raise ValueError(response.get('error','model error'))
                        v=response['value']
                        if type(v)!=dict or type(v.get('source'))!=str or type(v.get('abstraction'))!=str:raise ValueError('required source/abstraction strings missing')
                        Program(v['source'],{'solve':2});frozen['source']=v['source'];frozen['sourceHash']=digest(v['source'])
                    except Exception as e:frozen['error']=str(e);print('SC08A2 SOLVER_REJECTED',frozen['error'],flush=True)
                store.write(prefix+'/frozen.json',frozen)
            controls=[];witness=[];solver=[]
            for seed,n in held:
                # Calibration witness is never shown to the solver. A failure is
                # a mechanics/test failure, not an AI defeat.
                r=store.cached(f'{prefix}/witness-{seed}-{n}.json',lambda:run_trial(c,'reference',seed,n,item.witness));witness.append(r);report_trial(r)
                if not r['success']:raise RuntimeError('REFERENCE_FEASIBILITY_FAIL '+json.dumps(r))
                for mode in METHODS:
                    r=store.cached(f'{prefix}/{mode}-{seed}-{n}.json',lambda:run_trial(c,mode,seed,n));controls.append(r);report_trial(r)
                if arm!='controls-only':
                    if frozen['source']:
                        r=store.cached(f'{prefix}/candidate-{seed}-{n}.json',lambda:run_trial(c,'authored' if arm=='authored' else 'candidate',seed,n,frozen['source']))
                    else:r={'method':'authored' if arm=='authored' else 'candidate','seed':seed,'size':n,'budget':BUDGET,'success':False,'reason':'no valid program','replay':'not executed','error':frozen['error'] or 'MISSING_SOLVER','oracleCalls':0,'vmInstructions':0,'seconds':0}
                    solver.append(r);report_trial(r)
            qualified=len(solver)==len(held) and all(r['success'] for r in solver)
            big=max(n for _,n in held);gap=qualified and all(not r['success'] and not r['error'] for r in controls if r['size']==big)
            entry={'id':item.id,'title':item.title,'releaseTurn':4*(i+1),'arm':arm,'qualified':qualified,'candidateSearchGap':gap,'gapQualification':'AUTHORED_CONTROL_ONLY' if arm=='authored' else 'BOUNDED_MODEL_COMPARISON','reference':witness,'controls':controls,'solverTrials':solver,'modelResponse':frozen['response'],'solverError':frozen['error'],'sourceHash':frozen.get('sourceHash')}
            # Commit only after a successful deterministic game replay.
            r=summarize(store,config,completed+[entry]);store.write(prefix+'/completed.json',entry)
            ev=r['gameTimeline']['qualified']['events'][-1]
            print('SC08A2 GAME',json.dumps(ev,separators=(',',':')),flush=True)
            print('SC08A2 PROGRESS',f'{i+1}/10','qualified',qualified,'candidateGap',gap,'next',CHALLENGES[i+1].id if i<9 else 'COMPLETE',flush=True)
            completed.append(entry)
            if a.local:return 0
        print('SC08A2 COMPLETE 10/10',flush=True)
      return 0
    except Exception:
        tb=traceback.format_exc();store.write('failure.json',{'error':tb});print(tb,file=sys.stderr,flush=True);print('SC08A2 FAIL',store.path/'failure.json',flush=True);return 1
if __name__=='__main__':raise SystemExit(main())
