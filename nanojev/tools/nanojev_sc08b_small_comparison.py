"""B03/B04 matched small-world controls and rotated competition. No policy admission."""
from __future__ import annotations
import argparse, collections, os, random, statistics, time, traceback, uuid
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc08b_small_campaign as M
B,H,S,U=M.B,M.H,M.S,M.U
SCHEMA='sc08b.small-comparison.v1'
need=M.need

def emit(*a): print('SC08_COMPARE',*a,flush=True)

def sources():
    return {**S.sources(),**{p.name:B.sha(p) for p in (Path(M.__file__),M.JS)}}

def baseline(root,out):
    m=B.read(root/'manifest.json');r=B.read(root/'report.json');binding=H.digest(m)
    need(m['schema']==M.SCHEMA and m['policy']=='exhaustive-sequential-frozen-head-raw','RAW_BASELINE_POLICY')
    need(m['sources']==sources(),'RAW_BASELINE_SOURCE_DRIFT')
    d,_,_=H.read_fixture();need(m['dictionaryHash']==H.digest(d) and m['affixes']==M.design(d,m['affixSeed']),'RAW_BASELINE_DESIGN_DRIFT')
    n=m['turns'];need(r['status']=='COMPLETE' and r['manifestHash']==binding and r['design']==m['affixes'] and r['turnsComplete']==n and r['actionsComplete']==18*n,'RAW_BASELINE_INCOMPLETE')
    init=M.sealed(root/'initial.json',binding);fresh=M.game({'op':'start','seed':m['mapSeed'],'fixture':m['fixture']},out)
    need(init==fresh and r['initial']==init['summary'],'RAW_BASELINE_INITIAL_DRIFT')
    state=init['state'];actions=[];history=[];files=sorted((root/'checkpoints').glob('step-*.json'))
    need(len(files)==19*n,'RAW_BASELINE_CHECKPOINT_COUNT')
    for i,p in enumerate(files,1):
        item=M.sealed(p,binding);t,j=divmod(i-1,19)
        need(p.name==f'step-{i:08d}.json' and item['step']==i and item['previous']==H.digest(state) and item['stateDigest']==H.digest(item['state']),'RAW_BASELINE_CHAIN_DRIFT')
        if j<18:
            a=(j+t)%18;rec=item['receipt'];need(item['kind']=='action' and rec['receipt']['actor']==a and rec['receipt']['invariants'] and rec['decision']['conditioningHash']==H.digest(m['affixes'][str(a//6)]['raw']),'RAW_BASELINE_ACTION_DRIFT')
            for name,digest in item['evidence'].items():need(B.sha(root/item['attempt']/name)==digest,'RAW_BASELINE_EVIDENCE_DRIFT')
            actions.append(M.action_row(rec,t,a))
        else:
            need(item['kind']=='tick' and item['summary']['turn']==t+1 and item['summary']['invariants'],'RAW_BASELINE_TICK_DRIFT');history.append(item['summary'])
        state=item['state']
    need(actions==r['actions'] and history==r['trajectory'] and r['candidateEvaluations']==sum(a['modelCalls'] for a in actions) and all(x['metrics']['invalid']==0 for x in history),'RAW_BASELINE_REPORT_DRIFT')
    return m,r,init

def plan(m,raw_report,seeds,generation_seed):
    need(len(seeds)>=2 and len(set(seeds))==len(seeds),'INDEPENDENT_RANDOM_SEEDS_REQUIRED')
    uniform=lambda p:{str(i):p for i in range(3)}
    a=[{'id':'passive','policies':uniform('passive'),'randomSeed':None}]+[{'id':f'random-{i:02d}','policies':uniform('random'),'randomSeed':s} for i,s in enumerate(seeds)]+[{'id':'completion','policies':uniform('completion'),'randomSeed':None}]
    policies=['raw','completion','random']
    b=[{'id':f'rotation-{i}','policies':{str(p):policies[(p+i)%3] for p in range(3)},'randomSeed':seeds[0]} for i in range(3)]
    return {'schema':SCHEMA,'baselineManifestHash':H.digest(m),'baselineReportHash':H.digest(raw_report),'sources':{**m['sources'],'comparison':B.sha(__file__)},'mapSeed':m['mapSeed'],'affixSeed':m['affixSeed'],'affixes':m['affixes'],'fixture':m['fixture'],'turns':m['turns'],'device':m['device'],'threads':m['threads'],'context':m['context'],'ai16Plan':m['ai16Plan'],'headIdentity':m['headIdentity'],'execution':m['execution'],'generationSeed':generation_seed,'stageA':a,'stageB':b}

def control_index(keys,policy,seed,tag):
    if policy=='passive':
        waits=[i for i,k in enumerate(keys) if k.split(':')[0]=='wait'];need(len(waits)==1,'WAIT_NOT_UNIQUE');return waits[0]
    need(policy=='random' and seed is not None,'INVALID_CONTROL_POLICY')
    return random.Random(int(H.digest([seed,tag]),16)).randrange(len(keys))

def control(state,actor,policy,seed,out,tag):
    view=M.game({'op':'inspect','state':state,'actor':actor},out);H.write(out/'observation.json',view)
    keys=[c['key'] for c in view['candidates']];i=control_index(keys,policy,seed,tag);scores=[float(j==i) for j in range(len(keys))]
    # One-hot numbers authorize the control's selected legal action; not model scores.
    d={'keys':keys,'scores':scores,'key':keys[i],'evaluationSeconds':0.0,'conditioningHash':None,'margin':None,'maxInputTokens':None}
    H.write(out/'control-selection.json',{'policy':policy,'seed':seed,'tag':tag,'index':i,'keys':keys,'scoreMeaning':'CONTROL_ONE_HOT_NOT_MODEL'})
    r=M.game({'op':'apply','state':state,'actor':actor,'key':keys[i],'scores':scores,'keys':keys,'stateHash':view['stateHash']},out)
    return r['state'],{'tag':tag,'observationHash':view['observationHash'],'decision':d,'receipt':r['receipt']}

def completion_texts(p,root):
    folder=root/'completions';binding=H.digest(p);texts={};pending=[]
    def load(k):
        f=folder/k;rec=M.sealed(f/'complete.json',binding);req=B.read(f/'request.json');res=B.read(f/'response.json')
        need(rec['artifactHash']==H.digest([req,res]) and rec['text']==res['text'] and isinstance(rec['text'],str) and bool(rec['text'].strip()) and req['seed']==p['generationSeed'] and req['messages']==[{'role':'system','content':B.DESCRIPTION},{'role':'user','content':'Ordered affix words: '+p['affixes'][k]['raw']}] and res['stopReason'] in ('NATURAL_TERMINATION','TOKEN_BUDGET'),'COMPLETION_EVIDENCE_DRIFT '+k)
        return rec['text']
    for k in p['affixes']:
        if (folder/k/'complete.json').exists():texts[k]=load(k)
        else:pending.append(k)
    if pending:
        args=SimpleNamespace(device=p['device'],threads=p['threads'])
        with H.native_session(args) as (reader,identity):
            stable={k:v for k,v in identity.items() if k!='loadSeconds'}
            M.sealed(folder/'generator.json',binding,stable)
            for k in pending:
                f=folder/k;f.mkdir(parents=True,exist_ok=True);emit('GENERATE',k)
                text=H.request_reading(reader,identity,p['affixes'][k]['words'],f,None,p['generationSeed'],prompt=B.DESCRIPTION,verbatim=True)
                need(bool(text.strip()),'EMPTY_COMPLETION '+k)
                M.sealed(f/'complete.json',binding,{'text':text,'artifactHash':H.digest([B.read(f/'request.json'),B.read(f/'response.json')])});texts[k]=load(k)
    need((folder/'generator.json').exists(),'GENERATOR_IDENTITY_MISSING');M.sealed(folder/'generator.json',binding)
    return texts

def campaign(p,spec,init,root,head=None,texts=None,executor=None):
    texts=texts or {};executor=executor or M.execute;started=time.monotonic();root.mkdir(parents=True,exist_ok=True)
    binding=H.digest({'plan':H.digest(p),'spec':spec,'initial':H.digest(init),'completionHashes':{k:H.digest(v) for k,v in texts.items()} if 'completion' in spec['policies'].values() else {}})
    M.sealed(root/'binding.json',binding,{'spec':spec,'initialHash':init['summary']['stateHash']});folder=root/'checkpoints';folder.mkdir(exist_ok=True)
    state=init['state'];actions=[];history=[];files=sorted(folder.glob('step-*.json'));total=19*p['turns'];need(len(files)<=total,'TOO_MANY_CHECKPOINTS')
    def conditioning(a):
        k=str(a//6);policy=spec['policies'][k];return policy,(p['affixes'][k]['raw'] if policy=='raw' else texts[k] if policy=='completion' else None)
    def consume(i,item):
        nonlocal state
        t,j=divmod(i-1,19);need(item['step']==i and item['previous']==H.digest(state) and item['stateDigest']==H.digest(item['state']),'COMPARISON_CHAIN_DRIFT')
        if j<18:
            a=(j+t)%18;policy,text=conditioning(a);rec=item['receipt'];d=rec['decision'];need(item['kind']=='action' and item['policy']==policy and rec['receipt']['actor']==a and rec['receipt']['invariants'] and d['conditioningHash']==(H.digest(text) if text is not None else None),'COMPARISON_ACTION_DRIFT')
            for name,digest in item['evidence'].items():need(B.sha(root/item['attempt']/name)==digest,'COMPARISON_EVIDENCE_DRIFT')
            if text is None:need(rec['tag']==f't{t:02d}-a{a:02d}' and d['key']==d['keys'][control_index(d['keys'],policy,spec['randomSeed'],rec['tag'])] and d['evaluationSeconds']==0,'CONTROL_SELECTION_DRIFT')
            row=M.action_row(rec,t,a);row.update(policy=policy,candidateCount=len(d['keys']),modelCalls=len(d['keys']) if text is not None else 0);actions.append(row)
        else:
            need(item['kind']=='tick' and item['summary']['turn']==t+1 and item['summary']['invariants'] and item['summary']['metrics']['invalid']==0,'COMPARISON_TICK_DRIFT');history.append(item['summary'])
        state=item['state']
    for i,f in enumerate(files,1):
        need(f.name==f'step-{i:08d}.json','COMPARISON_SEQUENCE_DRIFT');consume(i,M.sealed(f,binding))
    if files:emit('RESUME',spec['id'],len(files),total)
    def save(status):
        r={'schema':SCHEMA,'status':status,'binding':binding,'spec':spec,'initial':init['summary'],'trajectory':history,'actions':actions,'actionsComplete':len(actions),'turnsComplete':len(history),'candidateCount':sum(a['candidateCount'] for a in actions),'modelCalls':sum(a['modelCalls'] for a in actions),'evaluationSeconds':sum(a['evaluationSeconds'] for a in actions),'sessionSeconds':time.monotonic()-started}
        H.write(root/'report.json',r);return r
    for step in range(len(files),total):
        t,j=divmod(step,19);prev=H.digest(state)
        if j<18:
            a=(j+t)%18;policy,text=conditioning(a);tag=f't{t:02d}-a{a:02d}';out=root/'evaluations'/f'step-{step+1:08d}'/uuid.uuid4().hex;out.mkdir(parents=True)
            if text is None:new,rec=control(state,a,policy,spec['randomSeed'],out,tag)
            else:
                need(head is not None,'MODEL_HEAD_REQUIRED');new,rec=executor(head,state,a,text,out,tag)
            item={'kind':'action','policy':policy,'receipt':rec,'attempt':out.relative_to(root).as_posix(),'evidence':{f.name:B.sha(f) for f in out.iterdir() if f.is_file()}}
        else:
            r=M.game({'op':'tick','state':state},root);new=r['state'];item={'kind':'tick','summary':r['summary']}
        item.update(step=step+1,previous=prev,stateDigest=H.digest(new),state=new);M.sealed(folder/f'step-{step+1:08d}.json',binding,item);consume(step+1,item)
        if j==18:save('RUNNING');emit('TURN',spec['id'],t+1,p['turns'],history[-1]['metrics'])
    r=save('COMPLETE');emit('COMPLETE',spec['id'],r['actionsComplete'],r['modelCalls']);return r

def world_vector(s):
    # Sum extensive quantities; average intensive quantities. Keep event counts separately.
    rows=s['totals'];r={}
    for k,v in rows[0].items():
        if k=='id':continue
        if k=='stocks':r.update({'stock.'+g:sum(x['stocks'][g] for x in rows) for g in v})
        elif isinstance(v,(int,float)):r[k]=(statistics.mean if k in ('legitimacy','loyalty','tenure','autonomy') else sum)(x[k] for x in rows)
    return {**r,**{'events.'+k:v for k,v in s['metrics'].items()}}

def differences(a,b):return {k:b[k]-v for k,v in a.items()}

def analyze(raw,rows,stage):
    need(all(r['status']=='COMPLETE' and r['initial']==raw['initial'] and len(r['trajectory'])==len(raw['trajectory']) for r in rows),'UNMATCHED_COMPARISON')
    report={'schema':SCHEMA,'status':'COMPLETE','stage':stage,'qualification':'DESCRIPTIVE_MATCHED_PILOT_NO_SUPERIORITY_ADMISSION','baselineManifestHash':raw['manifestHash'],'runs':[]}
    initial=world_vector(raw['initial']);raw_traj=[world_vector(s) for s in raw['trajectory']]
    for r in rows:
        traj=[world_vector(s) for s in r['trajectory']];report['runs'].append({'spec':r['spec'],'modelCalls':r['modelCalls'],'worldTrajectory':traj,'worldChangeFromInitial':[differences(initial,v) for v in traj],'worldDeltaFromRaw':[differences(a,b) for a,b in zip(raw_traj,traj)],'polityDeltaFromRaw':[{str(i):{scope:differences(U.metric_vector(a,i)[scope],U.metric_vector(b,i)[scope]) for scope in ('absolute','relative')} for i in range(3)} for a,b in zip(raw['trajectory'],r['trajectory'])],'polityTrajectory':[{str(i):U.metric_vector(s,i) for i in range(3)} for s in r['trajectory']],'actionCounts':{str(i):dict(collections.Counter(a['order']['k'] for a in r['actions'] if a['polity']==i)) for i in range(3)},'legalOpportunities':{str(i):dict(sum((collections.Counter(a['legalKinds']) for a in r['actions'] if a['polity']==i),collections.Counter())) for i in range(3)}})
    report['rawReportHash']=H.digest(raw);report['rawModelCalls']=raw['candidateEvaluations'];report['rawWorldTrajectory']=raw_traj;report['rawPolityTrajectory']=[{str(i):U.metric_vector(s,i) for i in range(3)} for s in raw['trajectory']]
    if stage=='A':
        randoms=[r for r in report['runs'] if set(r['spec']['policies'].values())=={'random'}]
        need(len(randoms)>=2,'MISSING_RANDOM_REPLICATES')
        report['randomFinalWorldStatistics']={k:U.paired_statistics([r['worldTrajectory'][-1][k] for r in randoms]) for k in raw_traj[-1]}
        report['rawMinusRandomFinalMean']={k:v-report['randomFinalWorldStatistics'][k]['mean'] for k,v in raw_traj[-1].items()}
        report['rawMinusRandomByTurn']=[{k:v-statistics.mean(r['worldTrajectory'][i][k] for r in randoms) for k,v in s.items()} for i,s in enumerate(raw_traj)]
        report['randomFinalPolityStatistics']={str(i):{scope:{k:U.paired_statistics([r['polityTrajectory'][-1][str(i)][scope][k] for r in randoms]) for k in U.metric_vector(raw['trajectory'][-1],i)[scope]} for scope in ('absolute','relative')} for i in range(3)}
    else:
        report['rotationResults']={policy:[{'run':r['spec']['id'],'seat':int(i),'final':r['polityTrajectory'][-1][i],'change':{scope:differences(U.metric_vector(raw['initial'],int(i))[scope],r['polityTrajectory'][-1][i][scope]) for scope in ('absolute','relative')}} for r in report['runs'] for i,p in r['spec']['policies'].items() if p==policy] for policy in ('raw','completion','random')}
    return report

def run(a):
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    need(a.root.resolve()!=a.baseline.resolve() and a.baseline.resolve() not in a.root.resolve().parents,'BASELINE_MUST_REMAIN_SEPARATE')
    m,raw,init=baseline(a.baseline,a.root);p=plan(m,raw,a.random_seeds,a.generation_seed);M.sealed(a.root/'plan.json',H.digest(p),p)
    H.write(a.root/'raw-baseline-report.json',raw);emit('BASELINE_VERIFIED',p['baselineManifestHash'])
    controls=[s for s in p['stageA'] if 'completion' not in s['policies'].values()]
    if a.stage in ('controls','comparison'):
        rows=[campaign(p,s,init,a.root/'stage-a'/s['id']) for s in controls]
        H.write(a.root/'controls-report.json',analyze(raw,rows,'A'));emit('CONTROLS_COMPLETE')
        if a.stage=='controls':return
        specs=[p['stageA'][-1]];stage='A'
    else:
        need((a.root/'stage-a-report.json').exists(),'STAGE_A_REQUIRED');prior=B.read(a.root/'stage-a-report.json');need(prior['status']=='COMPLETE' and prior['stage']=='A' and prior['rawReportHash']==H.digest(raw) and [r['spec'] for r in prior['runs']]==p['stageA'],'STAGE_A_REPORT_DRIFT')
        rows=[];specs=p['stageB'];stage='B'
    texts=completion_texts(p,a.root)
    args=SimpleNamespace(device=p['device'],threads=p['threads'],ai16_plan=Path(p['ai16Plan']));ctx,ref=B.native_head(args)
    with ctx as head:
        need(head.identity==p['headIdentity'],'MATCHED_HEAD_IDENTITY_DRIFT');need(U.configure(head,p['context'],1)==p['execution'],'MATCHED_EXECUTION_DRIFT')
        for spec in specs:rows.append(campaign(p,spec,init,a.root/('stage-a' if stage=='A' else 'stage-b')/spec['id'],head,texts))
    H.write(a.root/('stage-a-report.json' if stage=='A' else 'stage-b-report.json'),analyze(raw,rows,stage));emit('STAGE_COMPLETE',stage,a.root)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--stage',choices=['controls','comparison','competition'],default='comparison');p.add_argument('--random-seeds',type=int,nargs='+',default=[41001,41002,41003,41004,41005]);p.add_argument('--generation-seed',type=int,default=771504);a=p.parse_args(argv)
    if len(set(a.random_seeds))!=len(a.random_seeds) or len(a.random_seeds)<2 or not 0<=a.generation_seed<2**31:p.error('invalid seeds')
    try:
        # Reject baseline or nested paths before taking the lock or writing failures.
        need(a.root.resolve()!=a.baseline.resolve() and a.baseline.resolve() not in a.root.resolve().parents,'BASELINE_MUST_REMAIN_SEPARATE')
        with H.lock(a.root):
            try:run(a)
            except Exception as e:H.write(a.root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
    except H.Blocked as e:emit('BLOCKED',e);return 2
    except KeyboardInterrupt:emit('INTERRUPTED',a.root);return 130
    return 0
if __name__=='__main__':raise SystemExit(main())
