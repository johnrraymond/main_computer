"""B03 sustained autonomous gameplay engineering pilot, not strategic superiority certification."""
from __future__ import annotations
import argparse, collections, json, os, random, subprocess, time, traceback, uuid
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08b_research as S
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import sc08b_runtime as U

JS=Path(__file__).with_name('sc08b_small_campaign.js')
SCHEMA='sc08b.small-campaign.v1'

def emit(*a):print('SC08_SMALL',*a,flush=True)
def need(x,m):
    if not x:raise H.Blocked(m)
def game(req,out):
    try:
        p=subprocess.run(['node',str(JS),str(H.LAB)],input=json.dumps(req,ensure_ascii=False,allow_nan=False),encoding='utf-8',capture_output=True,cwd=H.ROOT,timeout=120)
        if p.returncode:raise RuntimeError(p.stderr)
        return json.loads(p.stdout)
    except Exception as e:
        H.write(out/'game-failure.request.json',req);(out/'game-failure.log').write_text(str(e),encoding='utf-8');raise

def design(dictionary,seed):
    r=random.Random(seed);words=[]
    while len(words)<3:
        a=[r.choice(dictionary) for _ in range(88)]
        if a not in words:words.append(a)
    return {str(i):{'words':a,'raw':B.raw({'words':a})} for i,a in enumerate(words)}

def sealed(path,binding,value=None):
    if path.exists():
        r=B.read(path);need(r['binding']==binding and r['hash']==H.digest(r['payload']),'CHECKPOINT_DRIFT '+str(path))
        if value is not None:need(value==r['payload'],'CHECKPOINT_CONFLICT '+str(path))
        return r['payload']
    need(value is not None,'MISSING_CHECKPOINT '+str(path));H.write(path,{'binding':binding,'hash':H.digest(value),'payload':value});return value

def execute(head,state,actor,text,out,tag):
    view=game({'op':'inspect','state':state,'actor':actor},out)
    H.write(out/'observation.json',view)
    d=B.score_decision(head,view,text,out,tag)
    applied=game({'op':'apply','state':state,'actor':actor,'key':d['key'],'scores':d['scores'],'keys':d['keys'],'stateHash':view['stateHash']},out)
    return applied['state'],{'tag':tag,'observationHash':view['observationHash'],'decision':d,'receipt':applied['receipt']}

def action_row(rec,turn,actor):
    d=rec['decision'];r=rec['receipt'];return {'turn':turn+1,'actor':actor,'polity':actor//6,'role':('ruler','industry','military','civic','intelligence','commerce')[actor%6],'order':r['order'],'key':r['key'],'legalCount':len(d['keys']),'legalKinds':dict(collections.Counter(k.split(':')[0] for k in d['keys'])),'margin':d.get('margin'),'maxInputTokens':d.get('maxInputTokens'),'modelCalls':len(d['keys']),'evaluationSeconds':d['evaluationSeconds'],'conditioningHash':d['conditioningHash'],'stateHash':r['after']}

def report(root,manifest,initial,history,actions,status,started):
    by={}
    for p in range(3):
        rows=[r for r in actions if r['polity']==p];roles={}
        for role in ('ruler','industry','military','civic','intelligence','commerce'):
            a=[r for r in rows if r['role']==role];roles[role]={'actions':len(a),'selected':dict(collections.Counter(r['order']['k'] for r in a)),'waitWhenAlternativeAvailable':sum(r['order']['k']=='wait' and r['legalCount']>1 for r in a),'legalOpportunities':dict(sum((collections.Counter(r['legalKinds']) for r in a),collections.Counter()))}
        by[str(p)]=roles
    result={'schema':SCHEMA,'status':status,'qualification':'ENGINEERING_PILOT_NO_STRATEGIC_SUPERIORITY_ADMISSION','manifestHash':H.digest(manifest),'design':manifest['affixes'],'initial':initial,'trajectory':history,'actions':actions,'byPolityRole':by,'actionsComplete':len(actions),'actionsTotal':18*manifest['turns'],'turnsComplete':len(history),'turnsTotal':manifest['turns'],'candidateEvaluations':sum(r['modelCalls'] for r in actions),'evaluationSeconds':sum(r['evaluationSeconds'] for r in actions),'sessionSeconds':time.monotonic()-started,'gates':{'B03':'CAMPAIGN_COMPLETED_REQUIRES_LIVE_EVIDENCE_REVIEW' if status=='COMPLETE' else 'IN_PROGRESS','B04':'NOT_QUALIFIED_THREE_CIVILIZATION_PILOT','B11':'NOT_QUALIFIED_NO_MATCHED_CONTROLS'}}
    H.write(root/'report.json',result);return result

def campaign(head,root,manifest,executor=None):
    executor=executor or execute;started=time.monotonic();binding=H.digest(manifest);folder=root/'checkpoints';folder.mkdir(parents=True,exist_ok=True)
    init=game({'op':'start','seed':manifest['mapSeed'],'fixture':manifest['fixture']},root);state=init['state'];initial=init['summary'];n=len(state['actors']);need(n==18,'ACTOR_COUNT_DRIFT')
    sealed(root/'initial.json',binding,init);history=[];actions=[];files=sorted(folder.glob('step-*.json'));total=manifest['turns']*(n+1)
    need(len(files)<=total,'TOO_MANY_CHECKPOINTS')
    def consume(i,item):
        nonlocal state
        turn,j=divmod(i-1,n+1);need(item['step']==i and item['previous']==H.digest(state) and item['stateDigest']==H.digest(item['state']),'STATE_CHAIN_DRIFT')
        if j<n:
            actor=(j+turn)%n;rec=item['receipt'];d=rec['decision'];need(item['kind']=='action' and rec['receipt']['actor']==actor and rec['receipt']['invariants'] and d['conditioningHash']==H.digest(manifest['affixes'][str(actor//6)]['raw']),'ACTION_RECEIPT_DRIFT')
            for name,digest in item.get('evidence',{}).items():need(B.sha(root/item['attempt']/name)==digest,'EVIDENCE_DRIFT '+name)
            actions.append(action_row(rec,turn,actor))
        else:
            need(item['kind']=='tick' and item['summary']['turn']==turn+1 and item['summary']['invariants'],'TICK_RECEIPT_DRIFT');history.append(item['summary'])
        state=item['state']
    for i,p in enumerate(files,1):
        need(p.name==f'step-{i:08d}.json','CHECKPOINT_SEQUENCE_DRIFT');consume(i,sealed(p,binding))
    if files:emit('RESUMED',len(files),total)
    report(root,manifest,initial,history,actions,'RUNNING',started)
    for step in range(len(files),total):
        turn,j=divmod(step,n+1);prev=H.digest(state)
        if j<n:
            actor=(j+turn)%n;text=manifest['affixes'][str(actor//6)]['raw'];tag=f't{turn:02d}-a{actor:02d}';attempt=root/'evaluations'/f'step-{step+1:08d}'/uuid.uuid4().hex;attempt.mkdir(parents=True)
            new,rec=executor(head,state,actor,text,attempt,tag)
            evidence={p.name:B.sha(p) for p in attempt.iterdir() if p.is_file()};item={'kind':'action','receipt':rec,'attempt':str(attempt.relative_to(root)).replace('\\','/'),'evidence':evidence}
        else:
            r=game({'op':'tick','state':state},root);new=r['state'];item={'kind':'tick','summary':r['summary']}
        item.update(step=step+1,previous=prev,stateDigest=H.digest(new),state=new)
        sealed(folder/f'step-{step+1:08d}.json',binding,item);consume(step+1,item)
        emit('PROGRESS',f'{len(actions)}/{manifest["turns"]*n}',f'turn={len(history)}/{manifest["turns"]}')
        if j==n:
            report(root,manifest,initial,history,actions,'RUNNING',started);emit('TURN',turn+1,'totals',[(x['id'],x['territory'],x['fleet'],x['population'],x['unrest']) for x in history[-1]['totals']], 'metrics',history[-1]['metrics'])
    result=report(root,manifest,initial,history,actions,'COMPLETE',started);emit('COMPLETE',root/'report.json');return result

def run(a):
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    d,_,_=H.read_fixture();source=S.sources();source.update({str(p.name):B.sha(p) for p in (Path(__file__),JS)})
    base={'schema':SCHEMA,'sources':source,'mapSeed':a.map_seed,'affixSeed':a.affix_seed,'affixes':design(d,a.affix_seed),'dictionaryHash':H.digest(d),'fixture':B.read(a.fixture),'turns':a.turns,'device':a.device,'threads':a.threads,'context':a.context,'ai16Plan':str(a.ai16_plan.resolve()),'policy':'exhaustive-sequential-frozen-head-raw','schedule':'rotating-actor-start'}
    args=SimpleNamespace(device=a.device,threads=a.threads,ai16_plan=a.ai16_plan)
    ctx,ref=B.native_head(args)
    with ctx as head:
        strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
        need(strip(head.identity)==strip(ref),'WIDE_LINEAGE_MISMATCH');execution=U.configure(head,a.context,1)
        manifest={**base,'headIdentity':head.identity,'execution':execution};mp=a.root/'manifest.json'
        if mp.exists():need(B.read(mp)==manifest,'MANIFEST_DRIFT')
        else:H.write(mp,manifest)
        campaign(head,a.root,manifest)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--fixture',type=Path,default=H.FIX/'grand_strategy_fixture.json');p.add_argument('--map-seed',type=int,default=20261207);p.add_argument('--affix-seed',type=int,default=771503);p.add_argument('--turns',type=int,default=15);p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--context',type=int,default=2048);p.add_argument('--ai16-plan',type=Path,default=B.PLAN);a=p.parse_args(argv)
    if min(a.turns,a.threads,a.context)<1 or not 0<=a.map_seed<2**31:p.error('invalid campaign configuration')
    try:
        with H.lock(a.root):
            try:run(a)
            except Exception as e:H.write(a.root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
    except H.Blocked as e:emit('BLOCKED',e);return 2
    except KeyboardInterrupt:emit('INTERRUPTED',a.root);return 130
    return 0
if __name__=='__main__':raise SystemExit(main())
