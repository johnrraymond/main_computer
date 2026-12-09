"""GS01 game-first decision architecture bakeoff; frozen raw head, no policy admission."""
from __future__ import annotations
import argparse, collections, math, os, random, subprocess, time, traceback, uuid
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc08b_small_comparison as C
M,B,H,U=C.M,C.B,C.H,C.U
need=M.need
JS=Path(__file__).with_name('sc08b_gs01.js')
SCHEMA='sc08.gs01.bakeoff.v1'
METHODS=('A','B','C','D','E','F')
ARITHMETIC_METHODS=tuple(x+'-exact' for x in METHODS[1:])
SCENARIOS=('supply','industry','threat','military','competition','coordination')
CONTROLS=('passive','exact','institutional','mobilization','random')
RANDOM_SEEDS=(41001,41002,41003)

def emit(*a):print('GS01',*a,flush=True)
def rpc(req,out):
    try:
        p=subprocess.run(['node',str(JS),str(H.LAB)],input=__import__('json').dumps(req,ensure_ascii=False,allow_nan=False),encoding='utf-8',capture_output=True,cwd=H.ROOT,timeout=180)
        if p.returncode:raise RuntimeError(p.stderr)
        return __import__('json').loads(p.stdout)
    except Exception as e:
        H.write(out/'game-failure.request.json',req);(out/'game-failure.log').write_text(str(e),encoding='utf-8');raise

def sources():return {**C.sources(), 'GS01-python':B.sha(__file__),'GS01-js':B.sha(JS),'GS01-comparison':B.sha(C.__file__)}

def seal_plan(root,m,turns,horizon,screen_seed):
    p={'schema':SCHEMA,'sources':sources(),'baselineManifestHash':H.digest(m),'affixes':m['affixes'],'fixture':m['fixture'],'headIdentity':m['headIdentity'],'execution':m['execution'],'device':m['device'],'threads':m['threads'],'context':m['context'],'ai16Plan':m['ai16Plan'],'mapSeed':m['mapSeed'],'screenSeed':screen_seed,'screenTurns':turns,'horizon':horizon,'screenScenarios':list(SCENARIOS),'methods':list(METHODS),'arithmeticAblations':list(ARITHMETIC_METHODS),'randomSeeds':list(RANDOM_SEEDS),'forecast':'two observation hypotheses, other actors wait except explicit joint proposals; bounded authored continuation generator','qualification':'EXPERIMENTAL_NO_POLICY_ADMISSION'}
    return M.sealed(root/'plan.json',H.digest(p),p)

def specs(p,stage,challenger=None,opponent='institutional'):
    def spec(scenario,policy,seed=None):return {'id':scenario+'-'+policy+(f'-{seed}' if seed is not None else ''),'scenario':scenario,'seed':p['mapSeed'],'turns':p['screenTurns'],'policies':{'0':policy,'1':'institutional','2':'mobilization'},'randomSeed':seed}
    if stage in ('pilot','screen'):
        scenarios=SCENARIOS[:1] if stage=='pilot' else SCENARIOS
        return [spec(s,policy,seed) for s in scenarios for policy in (*CONTROLS,*ARITHMETIC_METHODS,*METHODS) for seed in (RANDOM_SEEDS if policy=='random' else (None,))]
    need(stage=='competition' and challenger in METHODS[1:] and opponent in ('institutional','mobilization','exact'),'INVALID_COMPETITION_SPEC')
    methods=['A',challenger,opponent]
    return [{'id':f'heldout-{challenger}-{opponent}-rotation-{i}','scenario':'heldout','seed':p['screenSeed'],'turns':15,'policies':{str(j):methods[(j+i)%3] for j in range(3)},'randomSeed':None} for i in range(3)]

def score(head,v,text,out,tag,scorer):
    # All candidates use the same original weighted numerical question/readout.
    # Plan-as-order representation is an experimental transfer, not a trained guarantee.
    out.mkdir(parents=True,exist_ok=True);H.write(out/'observation.json',v)
    d=scorer(head,v,text,out,tag);keys=[c['key'] for c in v['candidates']]
    need(d['keys']==keys and len(d['scores'])==len(keys) and all(math.isfinite(x) for x in d['scores']) and d['key']==keys[max(range(len(keys)),key=d['scores'].__getitem__)] and d['conditioningHash']==H.digest(text),'GS01_SCORE_DRIFT')
    H.write(out/'decision.json',d);return d

def exact_score(head,v,text,out,tag):
    started=time.monotonic();w=v['weights'];keys=[c['key'] for c in v['candidates']]
    scores=[sum(x*(.65*c['outcomes'][0][i]+.35*c['outcomes'][1][i]) for i,x in enumerate(w))/sum(w) for c in v['candidates']]
    idx=max(range(len(keys)),key=scores.__getitem__)
    return {'keys':keys,'scores':scores,'key':keys[idx],'conditioningHash':H.digest(text),'evaluationSeconds':time.monotonic()-started,'evaluator':'EXACT_ARITHMETIC_NO_MODEL'}

def key_at(actor,turn):return f'{actor}@{turn}'
def own_prior(memory,actor,turn,horizon):
    return [{'actor':actor,'offset':r['turn']-turn,'key':r['key']} for r in sorted(memory.values(),key=lambda r:r['turn']) if r['actor']==actor and turn<=r['turn']<turn+horizon]
def install(memory,candidate,turn,actor,policy,tag):
    # A commitment is created only by a selected numerical plan, never an
    # unselected proposal. Replace pending entries for the relevant actors.
    changed=[];pid=tag+'|'+candidate['key'];seq=candidate['plan']
    actors={r['actor'] for r in seq}
    for k,r in list(memory.items()):
        if r['actor'] in actors:changed.append({'event':'superseded','commitment':memory.pop(k)})
    for r in seq:
        if r['offset']==0 and r['actor']==actor:continue
        item={'actor':r['actor'],'turn':turn+r['offset'],'key':r['key'],'planId':pid,'policy':policy};k=key_at(item['actor'],item['turn']);memory[k]=item
        changed.append({'event':'created','commitment':item})
    return changed

def decision(head,state,actor,policy,text,memory,out,tag,horizon,seed,scorer=B.score_decision):
    start=time.monotonic();t=state['t'];k=key_at(actor,t);pending=memory.get(k);events=[];model_calls=0;numeric_calls=0;forecast_ticks=0;evaluation=0.;goal=None;chosen_plan=None;model=None;objective=None
    arithmetic=policy in ARITHMETIC_METHODS;method=policy.removesuffix('-exact') if arithmetic else policy
    if arithmetic:scorer=exact_score
    scoring_text='' if arithmetic else text
    # Existing commitments carry an explicit authority receipt; they never
    # masquerade as freshly inferred scores. E always scores its retained tail.
    if policy in CONTROLS:
        v=rpc({'op':'gs-control','state':state,'actor':actor,'policy':policy},out);keys=v['rootKeys']
        if policy=='random':idx=C.control_index(keys,'random',seed,tag);scores=[float(i==idx) for i in range(len(keys))]
        else:scores=v['scores'];idx=max(range(len(keys)),key=scores.__getitem__)
        if policy=='exact':numeric_calls=len(keys)
        meaning='EXACT_ARITHMETIC' if policy=='exact' else 'CONTROL_ONE_HOT';source='control';H.write(out/'control-view.json',v)
    else:
        need(method in METHODS and (arithmetic or (head is not None and text is not None)),'NUMERICAL_HEAD_REQUIRED')
        if pending and method in ('C','D','F'):
            v=rpc({'op':'gs-legal','state':state,'actor':actor},out);keys=v['rootKeys']
            if pending['key'] in keys:
                idx=keys.index(pending['key']);scores=[float(i==idx) for i in range(len(keys))];source='committed';meaning='PRIOR_ARITHMETIC_PLAN_COMMITMENT_ONE_HOT' if arithmetic else 'PRIOR_NUMERIC_PLAN_COMMITMENT_ONE_HOT';events.append({'event':'continued','commitment':memory.pop(k)});H.write(out/'commitment-view.json',v)
            else:
                source=None
                for name,r in list(memory.items()):
                    if r['planId']==pending['planId']:events.append({'event':'invalidated','commitment':memory.pop(name)})
        else:source=None
        if source is None:
            req={'op':'gs-inspect','state':state,'actor':actor,'method':method,'horizon':horizon}
            if method=='D':
                gv=rpc(req,out);objective=score(head,gv,scoring_text,out/'objective',tag+'-goal',scorer);goal=objective['key'];numeric_calls+=len(objective['keys']);model_calls+=0 if arithmetic else len(objective['keys']);evaluation+=objective['evaluationSeconds'];forecast_ticks+=sum(c.get('transitions',0) for c in gv['candidates']);req['goal']=goal
            if method=='E':
                prior=own_prior(memory,actor,t,horizon);req['prior']=prior
                if pending:
                    live=rpc({'op':'gs-legal','state':state,'actor':actor},out)
                    if pending['key'] not in live['rootKeys']:
                        for name,r in list(memory.items()):
                            if r['planId']==pending['planId']:events.append({'event':'invalidated','commitment':memory.pop(name)})
                        req['prior']=[]
            v=rpc(req,out);keys=v['rootKeys'];model=score(head,v,scoring_text,out/'plan',tag,scorer);numeric_calls+=len(model['keys']);model_calls+=0 if arithmetic else len(model['keys']);evaluation+=model['evaluationSeconds'];forecast_ticks+=sum(c.get('transitions',2) for c in v['candidates']);
            # The live authority still sees EVERY legal first action. Collapse
            # the best plan score per first action, in the original order.
            by={}
            for i,c in enumerate(v['candidates']):
                root=c.get('rootKey',c['key']);need(root in keys,'UNKNOWN_ROOT_KEY')
                if root not in by or model['scores'][i]>model['scores'][by[root]]:by[root]=i
            need(set(by)==set(keys),'MISSING_FIRST_ACTION')
            scores=[model['scores'][by[x]] for x in keys];idx=max(range(len(keys)),key=scores.__getitem__);chosen=v['candidates'][by[keys[idx]]];need(model['scores'][by[keys[idx]]]==max(model['scores']),'COLLAPSED_ARGMAX_DRIFT')
            if method in ('C','D','E','F'):
                chosen_plan=chosen;need(chosen['plan'][0]['key']==keys[idx],'PLAN_ROOT_DRIFT')
                if method=='E' and pending:
                    events.append({'event':'retained' if chosen['label']=='retained' else 'revised','commitment':pending})
                events.extend(install(memory,chosen,t,actor,policy,tag))
            source='arithmetic' if arithmetic else 'inferred';meaning='ARITHMETIC_MAX_PER_LEGAL_FIRST_ACTION' if arithmetic else 'MODEL_MAX_PER_LEGAL_FIRST_ACTION'
    applied=rpc({'op':'apply','state':state,'actor':actor,'key':keys[idx],'keys':keys,'scores':scores,'stateHash':v['stateHash']},out)
    rec={'tag':tag,'policy':policy,'actor':actor,'turn':t+1,'source':source,'scoreMeaning':meaning,'legalKeys':keys,'scores':scores,'selected':keys[idx],'receipt':applied['receipt'],'conditioningHash':H.digest(text) if text is not None else None,'modelCalls':model_calls,'numericCandidateEvaluations':numeric_calls,'evaluationSeconds':evaluation,'decisionSeconds':time.monotonic()-start,'forecastReplayTicks':forecast_ticks,'goal':goal,'selectedPlan':chosen_plan,'planEvents':events,'modelDecision':model,'objectiveDecision':objective,'observationHash':v['observationHash']}
    H.write(out/'decision-receipt.json',rec);return applied['state'],rec

def snapshot(state,summary):
    # Truth is used only for AFTER-ACTION measurement, never in prompts.
    rows=[]
    for p in range(3):
        ns=[n for n in state['systems'] if n['owner']==p];caps=[n for n in ns if n['kind']=='capital'];rows.append({'polity':p,'capitalFood':sum(n['stock']['food'] for n in caps),'capitalEnergy':sum(n['stock']['energy'] for n in caps),'capitalPopulation':sum(n['population'] for n in caps),'capitalCount':len(caps),'activeBlockades':sum(n['blockadedUntil']>state['t'] for n in ns),'activeProjects':sum(n['project'] is not None for n in ns)})
    return {'summary':summary,'local':rows}

def campaign(p,spec,root,head,scorer=B.score_decision):
    root.mkdir(parents=True,exist_ok=True);started=time.monotonic();init=rpc({'op':'start','seed':spec['seed'],'fixture':p['fixture'],'scenario':spec['scenario']},root);binding=H.digest({'plan':H.digest(p),'spec':spec,'initial':H.digest(init)});M.sealed(root/'initial.json',binding,init)
    folder=root/'checkpoints';folder.mkdir(exist_ok=True);state=init['state'];memory={};actions=[];history=[];initial=snapshot(state,init['summary']);total=spec['turns']*19;files=sorted(folder.glob('step-*.json'));need(len(files)<=total,'TOO_MANY_GS01_CHECKPOINTS')
    def consume(i,item):
        nonlocal state,memory
        t,j=divmod(i-1,19);need(item['step']==i and item['previous']==H.digest(state) and item['previousMemory']==H.digest(memory) and item['stateDigest']==H.digest(item['state']) and item['memoryDigest']==H.digest(item['memory']),'GS01_CHAIN_DRIFT')
        if j<18:
            a=(j+t)%18;policy=spec['policies'][str(a//6)];r=item['decision'];text=p['affixes'][str(a//6)]['raw'] if policy in METHODS else None
            need(item['kind']=='action' and r['actor']==a and r['policy']==policy and r['turn']==t+1 and r['receipt']['invariants'] and r['selected']==r['receipt']['key'] and r['conditioningHash']==(H.digest(text) if text is not None else None),'GS01_ACTION_DRIFT')
            for name,digest in item['evidence'].items():need(B.sha(root/item['attempt']/name)==digest,'GS01_EVIDENCE_DRIFT '+name)
            need(r['source']=='inferred' or r['modelCalls']==0,'GS01_MODEL_CALL_DRIFT');actions.append({k:v for k,v in r.items() if k not in ('modelDecision','objectiveDecision','scores','legalKeys')}|{'legalCount':len(r['legalKeys'])})
        else:
            need(item['kind']=='tick' and item['measurement']['summary']['turn']==t+1 and item['measurement']['summary']['invariants'] and item['measurement']['summary']['metrics']['invalid']==0,'GS01_TICK_DRIFT');history.append(item['measurement'])
        state=item['state'];memory=item['memory']
    for i,f in enumerate(files,1):need(f.name==f'step-{i:08d}.json','GS01_SEQUENCE_DRIFT');consume(i,M.sealed(f,binding))
    def save(status):
        r={'schema':SCHEMA,'status':status,'qualification':'EXPERIMENTAL_NO_POLICY_ADMISSION','spec':spec,'binding':binding,'initial':initial,'trajectory':history,'actions':actions,'actionsComplete':len(actions),'turnsComplete':len(history),'modelCalls':sum(x['modelCalls'] for x in actions),'numericCandidateEvaluations':sum(x['numericCandidateEvaluations'] for x in actions),'evaluationSeconds':sum(x['evaluationSeconds'] for x in actions),'decisionSeconds':sum(x['decisionSeconds'] for x in actions),'forecastReplayTicks':sum(x['forecastReplayTicks'] for x in actions),'planEvents':dict(collections.Counter(e['event'] for x in actions for e in x['planEvents'])),'sessionSeconds':time.monotonic()-started,'pendingCommitments':memory}
        H.write(root/'report.json',r);return r
    if files:emit('RESUME',spec['id'],len(files),total)
    for step in range(len(files),total):
        t,j=divmod(step,19);prev=H.digest(state);prev_mem=H.digest(memory);mem=__import__('copy').deepcopy(memory)
        if j<18:
            a=(j+t)%18;policy=spec['policies'][str(a//6)];text=p['affixes'][str(a//6)]['raw'] if policy in METHODS else None;tag=f't{t:02d}-a{a:02d}';out=root/'evaluations'/f'step-{step+1:08d}'/uuid.uuid4().hex;out.mkdir(parents=True)
            new,rec=decision(head,state,a,policy,text,mem,out,tag,p['horizon'],spec['randomSeed'],scorer);item={'kind':'action','decision':rec,'attempt':out.relative_to(root).as_posix(),'evidence':{f.relative_to(out).as_posix():B.sha(f) for f in out.rglob('*') if f.is_file()}}
        else:
            r=rpc({'op':'tick','state':state},root);new=r['state'];need(all(x['turn']>=new['t'] for x in mem.values()),'UNCONSUMED_COMMITMENT');item={'kind':'tick','measurement':snapshot(new,r['summary'])}
        item.update(step=step+1,previous=prev,previousMemory=prev_mem,stateDigest=H.digest(new),memoryDigest=H.digest(mem),state=new,memory=mem);M.sealed(folder/f'step-{step+1:08d}.json',binding,item);consume(step+1,item)
        if j==18:
            save('RUNNING');emit('TURN',spec['id'],t+1,spec['turns'],'modelCalls',sum(x['modelCalls'] for x in actions),'metrics',history[-1]['summary']['metrics'])
    r=save('COMPLETE');emit('WORLD_COMPLETE',spec['id'],r['actionsComplete'],r['modelCalls']);return r

def local_vector(r,seat):
    series=[r['initial'],*r['trajectory']];a,b=series[0]['summary']['totals'][seat],series[-1]['summary']['totals'][seat];local=[s['local'][seat] for s in series]
    vec={**{k:v for k,v in b.items() if isinstance(v,(int,float)) and k!='id'},**{'stock.'+k:v for k,v in b['stocks'].items()},**{'delta.'+k:b[k]-v for k,v in a.items() if isinstance(v,(int,float)) and k!='id'},'capitalFoodMinimum':min(x['capitalFood'] for x in local),'capitalEnergyMinimum':min(x['capitalEnergy'] for x in local),'capitalPopulationFinal':local[-1]['capitalPopulation'],'capitalFoodFinal':local[-1]['capitalFood'],'capitalCountFinal':local[-1]['capitalCount'],'blockadeTurnCount':sum(x['activeBlockades'] for x in local[1:]),'finalActiveProjects':local[-1]['activeProjects']}
    acts=[x for x in r['actions'] if x['actor']//6==seat];vec.update(modelCalls=sum(x['modelCalls'] for x in acts),numericCandidateEvaluations=sum(x['numericCandidateEvaluations'] for x in acts),decisionSeconds=sum(x['decisionSeconds'] for x in acts),committedActions=sum(x['source']=='committed' for x in acts),selectedPlans=sum(x['selectedPlan'] is not None for x in acts));return vec

def analyze(rows,stage):
    by=collections.defaultdict(list)
    for r in rows:
        need(r['status']=='COMPLETE' and r['turnsComplete']==r['spec']['turns'] and r['actionsComplete']==18*r['spec']['turns'],'INCOMPLETE_BAKEOFF_WORLD');by[r['spec']['scenario']].append(r)
    result={'schema':SCHEMA,'status':'COMPLETE','stage':stage,'qualification':'DESCRIPTIVE_BAKEOFF_NO_SUPERIORITY_ADMISSION','scenarios':{},'modelCalls':sum(r['modelCalls'] for r in rows),'decisions':sum(r['actionsComplete'] for r in rows)}
    for scenario,rs in by.items():
        need(all(r['initial']==rs[0]['initial'] for r in rs),'UNMATCHED_SCENARIO_INITIAL')
        ref=next((local_vector(r,0) for r in rs if r['spec']['policies']['0']=='A'),None) if stage!='competition' else None;out=[]
        for r in rs:
            seats=range(3) if stage=='competition' else [0]
            for seat in seats:
                vec=local_vector(r,seat);out.append({'run':r['spec']['id'],'seat':seat,'policy':r['spec']['policies'][str(seat)],'final':vec,'deltaFromA':{k:v-ref[k] for k,v in vec.items()} if ref else None,'relativeFinal':U.metric_vector(r['trajectory'][-1]['summary'],seat)['relative'],'actions':dict(collections.Counter(a['receipt']['order']['k'] for a in r['actions'] if a['actor']//6==seat)),'worldMetrics':r['trajectory'][-1]['summary']['metrics'],'reportHash':H.digest({k:v for k,v in r.items() if k!='sessionSeconds'})})
        if stage!='competition':
            by_policy={x['policy']:x for x in out}
            for x in out:
                counterpart='exact' if x['policy']=='A' else x['policy']+'-exact'
                if x['policy'] in METHODS and counterpart in by_policy:
                    ex=by_policy[counterpart]['final'];x['deltaFromMatchedArithmetic']={k:v-ex[k] for k,v in x['final'].items()}
        result['scenarios'][scenario]=out
    return result

def run(a):
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    m,_,_=C.baseline(a.baseline,a.root);p=seal_plan(a.root,m,a.turns,a.horizon,a.heldout_seed);ss=specs(p,a.stage,a.challenger,a.opponent)
    if a.stage=='competition':
        need((a.root/'screen-report.json').is_file(),'COMPLETE_SCREEN_REQUIRED');prior=B.read(a.root/'screen-report.json');need(prior['status']=='COMPLETE' and set(prior['scenarios'])==set(SCENARIOS) and prior['planHash']==H.digest(p),'SCREEN_REPORT_DRIFT')
        M.sealed(a.root/f'competition-{a.challenger}-{a.opponent}-plan.json',H.digest([p,ss]),ss)
    rows=[];native=[]
    for spec in ss:
        if any(policy in METHODS for policy in spec['policies'].values()):native.append(spec)
        else:rows.append(campaign(p,spec,a.root/'worlds'/spec['id'],None))
    args=SimpleNamespace(device=p['device'],threads=p['threads'],ai16_plan=Path(p['ai16Plan']));ctx,ref=B.native_head(args)
    with ctx as head:
        need(head.identity==p['headIdentity'],'GS01_HEAD_IDENTITY_DRIFT');need(U.configure(head,p['context'],1)==p['execution'],'GS01_EXECUTION_DRIFT')
        for spec in native:rows.append(campaign(p,spec,a.root/'worlds'/spec['id'],head));emit('PROGRESS',len(rows),len(ss))
    report=analyze(rows,a.stage);report['planHash']=H.digest(p);name=a.stage if a.stage!='competition' else f'competition-{a.challenger}-{a.opponent}';H.write(a.root/(name+'-report.json'),report);emit('STAGE_COMPLETE',name,a.root/(name+'-report.json'))

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--stage',choices=['pilot','screen','competition'],default='pilot');p.add_argument('--turns',type=int,default=6);p.add_argument('--horizon',type=int,default=4);p.add_argument('--heldout-seed',type=int,default=20261209);p.add_argument('--challenger',choices=METHODS[1:]);p.add_argument('--opponent',choices=['institutional','mobilization','exact'],default='institutional');a=p.parse_args(argv)
    if not 4<=a.turns<=30 or not 2<=a.horizon<=8 or not 0<=a.heldout_seed<2**31:p.error('invalid campaign budget')
    try:
        root=a.root.resolve();base=a.baseline.resolve();need(root!=base and base not in root.parents and root not in base.parents,'BASELINE_MUST_REMAIN_SEPARATE')
        with H.lock(a.root):
            try:run(a)
            except Exception as e:H.write(a.root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
    except H.Blocked as e:emit('BLOCKED',e);return 2
    except KeyboardInterrupt:emit('INTERRUPTED',a.root);return 130
    return 0
if __name__=='__main__':raise SystemExit(main())
