"""SC15H opt-in integrated campaign, not a replacement for historical SC14B.
One native legal authority, one original trajectory/scoring authority, sealed
state+undertaking checkpoints. Atomic-only delegates to SC14B unchanged.
"""
from __future__ import annotations
import argparse, copy, json, math, subprocess, time, traceback
from dataclasses import replace
from pathlib import Path
from tools import nanojev_sc14b_experiment as A
from tools import nanojev_sc11b_experiment as X
from tools import nanojev_sc15g_dependency_smoke as G
from tools import sc15b_executor as E
from tools.sc15a_bundles import Bundle, Stage, order, observe, owned

S, RP, RUN = A.S, A.RP, A.RUN
need, digest = A.require, A.digest
HERE = Path(__file__).resolve().parent
BRIDGE = HERE/'sc15h_integration.js'
SCHEMA = 'sc15h.space-captain.integrated.v1'

def bridge(op, state, **kw):
    p = subprocess.run(['node',str(BRIDGE)],input=json.dumps(dict(op=op,state=state,**kw),allow_nan=False),encoding='utf8',capture_output=True,timeout=900)
    need(p.returncode==0,'SC15H_NATIVE_REFUSAL '+p.stderr[-6000:]);return json.loads(p.stdout)

def sources():
    files=('nanojev_sc15h_acceptance.py','sc15h_integration.js','sc15g_dependency_solver.js','nanojev_sc15g_dependency_smoke.py','sc15e_supply_solver.js','sc15b_executor.py','sc15a_bundles.py','sc15b_bundle_bridge.js','sc15f_dependency_probe.js','nanojev_sc15c_smoke.py','sc15d_objective.py','sc14c_action_probe.js')
    return A.source_hashes()|{n:S.sha(HERE/n) for n in files}

def empty_memory():return {'undertakings':{},'reviews':{}}
def normalized(x):return json.loads(json.dumps(x,allow_nan=False))
def execution(record):return E.Execution.restore(record['execution'])
def active_view(record):
    if not record:return None
    e=execution(record)
    if e.status in ('completed','abandoned'):return None
    return {'objective':record['objective'],'status':e.status,'pending':[s.key for s in e.bundle.stages[e.cursor:] if s.key is not None],'installed':[s.key for s in e.bundle.stages[:e.cursor] if s.key and s.key.startswith('route:')],'guard':record['guard']}

def plan_stages(state,o,keys):
    need(len(keys)==len(set(keys))<=3,'REALIZATION_SIZE')
    stages=[]
    for k in keys:
        kind,i,j,g,end=k.split(':');i,j=int(i),int(j)
        need(kind in ('route','cancel-route') and end=='' and owned(state,o['polity'],i) and owned(state,o['polity'],j),'DOMESTIC_ORDER_REQUIRED')
        stages.append(order('route',i,j,g,'route installed in authoritative state') if kind=='route' else Stage('commerce',k,'route cancellation verified',(i,j,g)))
    return tuple(stages)

def authorize(state,o,keys,record=None):
    stages=plan_stages(state,o,keys);target=o['target'];need(owned(state,o['polity'],target),'OBJECTIVE_LOST')
    if record:
        old=execution(record);need(record['objective']==o and old.status in ('active','deferred','interrupted'),'OBJECTIVE_SCOPE')
        done=old.bundle.stages[:old.cursor]
        # Completed receipts survive redirection even if a later cancellation
        # removes the route; historical receipts do not assert current presence.
        nodes=tuple(sorted({target,*[i for s in stages if s.key for i in s.parameters[:2]]}))
        b=replace(old.bundle,stages=done+stages+(observe('verify joint production and reserves',target),),protected_nodes=nodes)
        return replace(old,bundle=b,status='active',revision=old.revision+1,reason='strategic authorization of remaining realization')
    nodes=tuple(sorted({target,*[i for s in stages for i in s.parameters[:2]]}))
    return E.authorize(Bundle('production-objective',o['polity'],stages+(observe('verify joint production and reserves',target),),nodes,f'Sustain full productive output at system {target}'),{'commerce'})

def accept(e,state,view,after,receipt):
    token=E.propose(e,state,receipt['actor'],view);need(token['status']=='ready' and token['key']==receipt['key'],'STAGE_NOT_AUTHORIZED')
    stage=e.bundle.stages[e.cursor]
    if stage.key.startswith('cancel-route:'):
        need(E.route_present(state,e.bundle.polity,*stage.parameters) and not E.route_present(after,e.bundle.polity,*stage.parameters),'CANCELLATION_NOT_VERIFIED')
    return E.accept(e,token,state,after,receipt,receipt['after'])

def score_plan(p, candidates, caps, spec, model):
    """Use SC14B composition verbatim on one frontier. Virtual keys are
    forecast labels only; the projection to legal keys is performed afterward."""
    keys=p['keys'][:];q=copy.deepcopy(p);mapping={}
    for f in candidates:
        if not f['valid']:continue
        atomic=f.get('atomicIndex')
        if atomic is not None:
            i=atomic;need(f['name']=='undertake' and len(f['keys'])==1 and 0<=i<len(p['keys']) and keys[i]==f['keys'][0],'ATOMIC_PROMOTION_SCOPE')
            need(i not in q['selection']['indices'],'DUPLICATE_ATOMIC_PROMOTION')
            reason='objective-atomic-promotion'
        else:
            i=len(keys);label='undertaking:'+f['name']+':'+str(i);keys.append(label)
            mapping[str(i)]={k:copy.deepcopy(f[k]) for k in f if k!='paths'}
            q['short'].append(float(f['score']));reason='objective-'+f['name']
        q['deep'].append({'index':i,'paths':f['paths'],'score':f['score'],'nomination':reason})
        q['selection']['indices'].append(i);q['selection']['reason'][str(i)]=reason
    d=A.compose_forecast(q,keys,caps,spec,model)
    d['capitalIDs']=caps;d['mapping']=mapping;d['atomicLegalCount']=len(p['keys']);d['atomicNomination']=p['selection'];d['atomicPromotions']=[f['atomicIndex'] for f in candidates if f['valid'] and 'atomicIndex' in f];d['atomicShortScores']=p['short'];return d

def project(d, legal):
    i=max(range(len(d['scores'])),key=d['scores'].__getitem__)
    n=len(legal);need(d['legalKeys'][:n]==legal,'VIRTUAL_ROOT_DRIFT')
    if i<n:return legal[i],d['scores'][:n],None
    choice=d['mapping'][str(i)];key=choice['keys'][0];need(key in legal,'VIRTUAL_ORDER_LEAK')
    # Preserve real atomic scores, map winning virtual score onto its legal
    # first order. In an exact tie, enforce the virtual winner's mapped order.
    scores=d['scores'][:n];scores[legal.index(key)]=d['scores'][i]
    need(legal[max(range(n),key=scores.__getitem__)]==key,'VIRTUAL_PROJECTION_TIE')
    return key,scores,choice

def values(d):
    trial=d['trialComposition'];v={i:val for i,val in zip(trial['eligible'],trial['values'])}
    from tools import nanojev_sc15c_smoke as Q
    rows=[dict(name=str(f['index']),valid=True,paths=f['paths'],score=f['score']) for f in d['finalists']];allv=Q.all_values(rows, d['capitalIDs']) if 'capitalIDs' in d else {}
    return {d['mapping'][str(i)]['name']:allv.get(str(i),v.get(i)) for i in range(d['atomicLegalCount'],len(d['legalKeys']))}|{'wait-reference':allv.get('0',v.get(0))}

def intention(record, d, review):
    e=execution(record);o=record['objective'];v=values(d);base=v.get('abandon');cont=v.get('continue');defer=v.get('defer');reverse=v.get('reverse');wait=v.get('wait-reference')
    delta=lambda a,b:None if a is None or b is None else a-b
    dependencies=(review or {}).get('nominal',{}).get('initial',{}).get('dependencies',[])
    by_name={x['name']:x for x in d['mapping'].values()}
    def credits(name):
        rows=by_name.get(name,{}).get('receipts',[])
        return [sum(x['creditBefore']-x['creditAfter'] for x in path) for path in rows] if rows and all('creditBefore' in x and 'creditAfter' in x for path in rows for x in path) else None
    remaining=credits('continue');reverse_direct=credits('reverse')
    return {'objective':o,'status':e.status,'completedStages':e.cursor,'totalStages':len(e.bundle.stages),'dependencies':dependencies,'continuationValue':delta(cont,base),'delayCost':delta(cont,defer),'abandonmentValue':base,'reversalCost':delta(wait,reverse),'remainingCost':max(remaining) if remaining is not None else None,'remainingCostByHypothesis':remaining,'reversalDirectCreditsByHypothesis':reverse_direct,'continuationRelativeToWait':delta(cont,wait),'scope':'four-tick mathematical utility differences; reversal relative to ordinary wait (responsive policy); unknown values null; not direct credit cost'}

def shadow(d,caps,model,influence,t):
    """Same qualified Wide model readout and gate; never used to select."""
    if model is None:return {'status':'MATH_ONLY','modelCalls':0}
    import numpy as np
    _,_,B4,cap=model;idx=[f['index'] for f in d['finalists']]
    x=np.asarray([[B4.D.faculties(h,caps) for h in f['paths']] for f in d['finalists']]);rows=B4.wide_rows([d['legalKeys'][i] for i in idx],x)
    fmt=lambda x:'?' if x is None else f'{x:.6g}'
    deps=','.join(f"{r['good']}:{fmt(r['coverage'])}" for r in t['dependencies']) or '?'
    prefix=(f"Intention {t['status']} production at {t['objective']['target']}; stages {t['completedStages']}/{t['totalStages']}; coverage {deps}; " + '; '.join(f'{k} {fmt(t[k])}' for k in ('continuationValue','delayCost','abandonmentValue','reversalCost','remainingCost'))+'. ')
    rows=[[i,k,prefix+p] for i,k,p in rows];start=cap.calls
    for _,_,p in rows:cap.N.native_ids(cap.h.tok,p,[],0,special=True,max_length=cap.context)
    _,detail,_,hashes=cap.score({'candidates':[{'key':d['legalKeys'][i]} for i in idx]},'A',rows,None)
    wide=B4.W.finite(detail['wide'],len(idx));r,adjusted=X.scoring_receipt(d['deepMathScores'],wide,idx,influence)
    gated=d['neuralStatus']=='APPLIED';scores=X.final_scores(dict(d,deepAdjustedScores=adjusted),d['trialComposition'],{'mathOnly':False,'composition':'75-25'}) if gated else d['scores']
    return {'status':'SHADOW_ONLY','gateActive':gated,'prompts':rows,'tokenHashes':hashes,'wide':wide.tolist(),'scoring':r,'scores':scores,'winner':d['legalKeys'][max(range(len(scores)),key=scores.__getitem__)],'modelCalls':cap.calls-start}

def infer(w,model):
    actor=w.actor;s=w.state;view=A.game('current','legal',state=s,actor=actor);keys=view['keys'];record=w.memory['undertakings'].get(str(actor));old=active_view(record);caps=w.initial_capitals[s['actors'][actor]['p']]
    if s['actors'][actor]['role']!='commerce' or len(keys)==1:
        # Same SC14B planner and scorer, no virtual candidates.
        if len(keys)==1:return view,{'scores':[0.],'modelCalls':0,'appliedPolicy':'forced','integrationMode':'atomic'}
        p=A.game('current','plan',state=s,actor=actor,capitalIDs=caps,width=w.spec['width']);need(p['keys']==keys and p['stateHash']==view['stateHash'],'ROOT_DRIFT')
        return view,A.compose_forecast(p,keys,caps,w.spec,model)|{'integrationMode':'atomic'}
    r=bridge('review',s,actor=actor,keys=keys,stateHash=view['stateHash'],capitalIDs=caps,active=old,cache=w.memory['reviews'].get(str(actor),{}),maxCandidates=min(3,w.spec['width']-1),width=w.spec['width'],allowRedirect=bool(old),diagnosticObjective=getattr(w,'diagnostic_objective',None))
    if r['deterministic']:
        e=execution(record);token=E.propose(e,s,actor,view);need(token['status']=='ready' and token['key']==r['key'],'DETERMINISTIC_GUARD_DRIFT')
        return view,{'scores':[float(k==r['key']) for k in keys],'modelCalls':0,'appliedPolicy':'authorized-deterministic','integrationMode':'continuation','bundleReview':r}
    need(r['stateHash']==view['stateHash'],'REVIEW_ROOT_DRIFT');fs=[f for f in r['forecasts'] if f['valid']]
    p=r.pop('atomicPlan');need(p['keys']==keys and p['stateHash']==view['stateHash'] and p['width']==w.spec['width'],'ROOT_DRIFT')
    need(r['baseIndices']==p['selection']['indices'],'ATOMIC_FRONTIER_DRIFT');d=score_plan(p,fs,caps,w.spec,model);need(len(d['finalists'])<=w.spec['width']+1+r['additionalBudget'],'WIDTH_EXCEEDED');key,legal_scores,choice=project(d,keys)
    t=intention(record,d,r['review']) if old else None
    extra=shadow(d,caps,model,w.spec['neuralInfluence'],t) if t and w.spec['shadowIntention'] else None
    return view,{'scores':legal_scores,'modelCalls':d['modelCalls']+(extra or {}).get('modelCalls',0),'appliedPolicy':d['appliedPolicy'],'integrationMode':'strategic','strategic':d,'bundleReview':r,'bundleChoice':choice,'intention':t,'shadow':extra,'goal':'SC14B common frontier plus bounded objective nomination'}

def action_memory(memory,s,after,view,d,receipt,guard_after):
    m=copy.deepcopy(memory);actor=str(receipt['actor']);record=m['undertakings'].get(actor);old=active_view(record);mode=d['integrationMode'];r=d.get('bundleReview');choice=d.get('bundleChoice')
    if r and r.get('review'):
        q=r['review'];m['reviews'].setdefault(actor,{})[str(q['objective']['target'])]=q['cache']
    if mode=='continuation':
        need(old and old['status']=='active' and old['guard']==r['guard'] and r['key']==receipt['key'],'CONTINUATION_NOT_AUTHORIZED')
        e=accept(execution(record),s,view,after,receipt)
        record|={'execution':normalized(e.snapshot()),'guard':guard_after};return m
    if choice:
        o=r['objective'];name=choice['name'];ks=choice['keys'];need(ks[0]==receipt['key'],'CHOICE_RECEIPT_DRIFT')
        if name=='abandon':
            need(old and record['objective']==o,'ABANDON_SCOPE');e=E.command(execution(record),'abandon','strategically authorized abandonment without cancellation');record|={'execution':normalized(e.snapshot()),'guard':guard_after,'lastIntention':d.get('intention')};return m
        # Prior terminal history is retained when a new objective begins.
        history=copy.deepcopy(record.get('history',[])) if record else []
        if record and (not old or record['objective']!=o):history.append({k:v for k,v in record.items() if k!='history'})
        existing=record if old and record['objective']==o else None
        e=authorize(s,o,ks[1:] if name=='defer' else ks,existing)
        if name=='defer':e=E.command(e,'defer','strategically authorized delay')
        else:
            e=accept(e,s,view,after,receipt)
            if name=='reverse':e=E.command(e,'abandon','strategically authorized route reversal')
        m['undertakings'][actor]={'objective':o,'execution':normalized(e.snapshot()),'guard':guard_after,'samples':[],'history':history,'lastIntention':d.get('intention')};return m
    if old and s['actors'][receipt['actor']]['role']=='commerce':
        e=execution(record)
        if e.status=='active' and (not owned(after,record['objective']['polity'],record['objective']['target']) or old['pending'] or receipt['key'].replace('cancel-route:','route:',1) in old['installed'] and receipt['key'].startswith('cancel-route:')):e=E.command(e,'interrupt','strategic atomic alternative selected')
        record|={'execution':normalized(e.snapshot()),'guard':guard_after,'lastIntention':d.get('intention')}
    return m

def tick_memory(memory,before,after,evidence):
    m=copy.deepcopy(memory);by={(x['objective']['polity'],x['objective']['target']):x for x in evidence}
    for record in m['undertakings'].values():
        if not active_view(record):continue
        e=execution(record);o=record['objective'];n=after['systems'][o['target']]
        if n['owner']!=o['polity']:
            if e.status=='active':e=E.command(e,'interrupt','objective ownership changed')
            record['execution']=normalized(e.snapshot());record['samples']=[];continue
        x=by[(o['polity'],o['target'])];sample=G.sample(before,after,x['evidence'],x['flow'],o);record['samples']=(record['samples']+[sample])[-3:]
        if e.status=='active' and e.cursor<len(e.bundle.stages) and e.bundle.stages[e.cursor].key is None and G.window_witness(record['samples']):
            e=E._advance(e,{'type':'bounded-production-witness','turn':after['t'],'samples':record['samples']})
            record['execution']=normalized(e.snapshot())
    return m

def objectives(m):return [r['objective'] for r in m['undertakings'].values() if active_view(r)]

def verify_score(d,keys,caps,spec):
    if d['integrationMode']=='continuation':
        need(d['modelCalls']==0 and d['scores']==[float(k==d['bundleReview']['key']) for k in keys],'DETERMINISTIC_SCORE_DRIFT');return
    x=d.get('strategic',d)
    if 'finalists' not in x:need(len(keys)==1 and d['scores']==[0.],'FORCED_SCORE_DRIFT');return
    idx=[c['index'] for c in x['finalists']];need(len(idx)==len(set(idx)) and 0 in idx and len(idx)<=spec['width']+1+(min(3,spec['width']-1) if d['integrationMode']=='strategic' else 0),'FRONTIER_WIDTH')
    eligible=[idx[j] for j in A.R.eligible_finalists(x['finalists'])];need(eligible==x['eligibleFinalists'],'DOMINANCE_DRIFT')
    trial=A.C.compose(x,caps,spec['compositionControl']);need(digest(trial)==digest(x['trialComposition']),'COMPOSITION_DRIFT')
    raw=x['deepMathScores'];need(raw==[c['score'] for c in x['finalists']],'RAW_SCORE_DRIFT')
    if x['neuralStatus']=='APPLIED':
        need(not spec['mathOnly'],'UNEXPECTED_NEURAL');r,adjusted=X.scoring_receipt(raw,x['neural']['wide'],idx,spec['neuralInfluence']);need(digest(r)==digest(x['neural']['scoring']) and all(abs(a-b)<1e-12 for a,b in zip(adjusted,x['deepAdjustedScores'])),'NEURAL_RECEIPT_DRIFT')
    else:need(raw==x['deepAdjustedScores'] and x['modelCalls']==0,'INACTIVE_NEURAL_DRIFT')
    scores=X.final_scores(x,trial,spec);need(len(scores)==len(x['scores']) and all(abs(a-b)<1e-10 for a,b in zip(scores,x['scores'])),'STRATEGIC_SCORE_DRIFT')
    if d['integrationMode']=='strategic':
        _,projected,choice=project(x,keys);need(projected==d['scores'] and choice==d['bundleChoice'],'PROJECTION_DRIFT');valid=[f for f in d['bundleReview']['forecasts'] if f['valid']];need(list(x['mapping'].values())==[{k:v for k,v in f.items() if k!='paths'} for f in valid if 'atomicIndex' not in f],'NOMINATION_RECEIPT_DRIFT')
        base=x['atomicNomination']['indices'];promoted=[f['atomicIndex'] for f in valid if 'atomicIndex' in f];need(x.get('atomicPromotions',[])==promoted and idx[:len(base)]==base,'ATOMIC_FRONTIER_DRIFT')
        for f in valid:
            if 'atomicIndex' in f:
                i=f['atomicIndex'];need(0<=i<len(keys) and f['keys']==[keys[i]] and f['name']=='undertake' and i not in base,'ATOMIC_PROMOTION_SCOPE');row=next(c for c in x['finalists'] if c['index']==i);need(row['paths']==f['paths'] and row['score']==f['score'],'ATOMIC_PROMOTION_DRIFT')
    else:need(x['legalKeys']==keys,'ATOMIC_ROOT_DRIFT')

class World(A.World):
    def __init__(self,root,plan):
        self.root,self.plan,self.spec=Path(root).resolve(),plan,plan['spec'];self.variant='current';self.folder=self.root/'worlds'/RUN/'checkpoints'
        initial=A.game('current','start',seed=self.spec['seed']);A.validate_initial(initial['state']);need(initial['stateHash']==plan['preflightInitialHash'],'INITIAL_DRIFT')
        S.sealed(self.root/'plan.json',digest(plan),plan);self.folder.mkdir(parents=True,exist_ok=True);self.binding=digest({'plan':digest(plan),'spec':self.spec,'initial':digest(initial)})
        S.sealed(self.folder.parent/'initial.json',self.binding,initial);self.initial_capitals={p:[n['id'] for n in initial['state']['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(A.POLITIES)}
        self.state=initial['state'];self.memory=empty_memory();self.step=self.calls=0;self.previous_record=None
        self.load()
    def load(self):
        for i,f in enumerate(sorted(self.folder.glob('step-*.json')),1):
            item=RP.envelope(f,self.binding)['payload'];need(f.name==f'step-{i:08d}.json' and item['step']==i and i<=self.spec['turns']*A.STRIDE and item['previous']==digest(self.state) and item['previousMemory']==digest(self.memory) and item['previousRecord']==self.previous_record and item['stateDigest']==digest(item['state']) and item['memoryDigest']==digest(item['memory']),'CHECKPOINT_CHAIN')
            A.validate_state(item['state']);actor=self.actor
            if item['kind']=='action':
                d=item['decision'];need(actor is not None and d['actor']==actor and item['state']['acted']==self.state['acted']+[actor] and item['state']['t']==self.state['t'],'ACTION_SCHEDULE');keys=d['legalKeys'];verify_score(d,keys,self.initial_capitals[actor//6],self.spec);need(keys[max(range(len(keys)),key=d['scores'].__getitem__)]==d['selected']==d['receipt']['key'] and d['receipt']['invariants'] is True,'ACTION_RECEIPT');self.calls+=d['modelCalls']
            else:need(item['kind']=='tick' and actor is None and item['state']['t']==self.state['t']+1 and not item['state']['acted'],'TICK_SCHEDULE')
            for r in item['memory']['undertakings'].values():execution(r)
            self.state,self.memory,self.step,self.previous_record=item['state'],item['memory'],i,digest(item)
    def commit(self,item,state,memory):
        need(not self.complete,'CAMPAIGN_COMPLETE');i=self.step+1;payload=dict(item,step=i,previous=digest(self.state),previousMemory=digest(self.memory),previousRecord=self.previous_record,stateDigest=digest(state),memoryDigest=digest(memory),state=state,memory=memory)
        S.sealed(self.folder/f'step-{i:08d}.json',self.binding,payload);self.state,self.memory,self.step,self.previous_record=state,memory,i,digest(payload);self.calls+=item.get('decision',{}).get('modelCalls',0)
        S.write(self.folder.parent/'report.json',{'status':'COMPLETE' if self.complete else 'RUNNING','steps':i,'modelCalls':self.calls,'turnsComplete':state['t']})
    def action(self,view,decision,source,started):
        actor=self.actor;keys=view['keys'];scores=decision['scores'];need(actor is not None and len(keys)==len(scores) and all(math.isfinite(x) for x in scores),'LEGAL_SCORES');selected=keys[max(range(len(keys)),key=scores.__getitem__)]
        z=bridge('apply',self.state,actor=actor,key=selected,keys=keys,scores=scores,stateHash=view['stateHash']);A.validate_state(z['state']);receipt=z['receipt'];need(receipt['key']==selected and receipt['invariants'] is True and z['afterHash']==receipt['after'],'AUTHORITY_RECEIPT')
        d=dict(decision,actor=actor,turn=self.state['t']+1,selected=selected,legalKeys=keys,receipt=receipt,source=source,decisionSeconds=time.monotonic()-started,guardAfter=z['guardAfter'])
        m=action_memory(self.memory,self.state,z['state'],view,d,receipt,z['guardAfter']);self.commit({'kind':'action','decision':d},z['state'],m)
    def tick(self):
        need(self.actor is None and not self.complete,'TICK_NOT_READY');z=bridge('tick-evidence',self.state,objectives=objectives(self.memory));A.validate_state(z['state']);m=tick_memory(self.memory,self.state,z['state'],z['evidence']);self.commit({'kind':'tick','measurement':{'summary':z['summary'],'evidence':z['evidence']}},z['state'],m)

    def replay(self):
        """Independent native transition replay. Batch already recorded orders
        within each tick; do not batch unresolved strategic opportunities."""
        initial=RP.envelope(self.folder.parent/'initial.json',self.binding)['payload']['state'];state=initial;memory=empty_memory();actions=ticks=blocks=0
        items=[RP.envelope(f,self.binding)['payload'] for f in sorted(self.folder.glob('step-*.json'))];i=0
        while i<len(items):
            if items[i]['kind']=='action':
                group=[]
                while i<len(items) and items[i]['kind']=='action':group.append(items[i]);i+=1
                z=bridge('replay-actions',state,decisions=[x['decision'] for x in group]);blocks+=1
                for item,v in zip(group,z['steps']):
                    d=item['decision'];need(v['guardAfter']==d['guardAfter'] and (d['integrationMode']!='continuation' or v['guardBefore']==d['bundleReview']['guard']),'GUARD_REPLAY');view={'keys':d['legalKeys'],'stateHash':d['receipt']['before']};memory=action_memory(memory,state,v['state'],view,d,d['receipt'],v['guardAfter']);state=v['state'];need(digest(state)==item['stateDigest'] and digest(memory)==item['memoryDigest'],'ACTION_REPLAY_DRIFT');actions+=1
            else:
                item=items[i];i+=1;z=bridge('tick-evidence',state,objectives=objectives(memory));need(digest(z['summary'])==digest(item['measurement']['summary']) and digest(z['evidence'])==digest(item['measurement']['evidence']),'TICK_RECEIPT_DRIFT');memory=tick_memory(memory,state,z['state'],z['evidence']);state=z['state'];need(digest(state)==item['stateDigest'] and digest(memory)==item['memoryDigest'],'TICK_REPLAY_DRIFT');ticks+=1
        need(actions+ticks==self.step,'REPLAY_COUNT');return {'status':'PASS','actions':actions,'ticks':ticks,'actionBlocks':blocks,'checkpoints':self.step+1,'scope':'game and intention transitions, recorded strategic receipts; no model reinference'}

def summary(w):
    out={'status':'COMPLETE' if w.complete else 'INCOMPLETE','turns':w.state['t'],'metrics':w.state['metrics'],'population':sum(n['population'] for n in w.state['systems']),'modelCalls':w.calls,'checkpoints':w.step+1,'deterministicStages':0,'strategicEvaluations':0,'nominations':0,'authorized':0,'nominalEvaluations':0,'avoidedEvaluations':0,'cacheHits':0,'nativePreviewSeconds':0.,'decisionSeconds':0.,'additionalForecastBranches':0,'undertakings':{a:execution(r).transient()|{'lastStrategicIntention':r.get('lastIntention'),'observedProductionWindow':r['samples']} for a,r in w.memory['undertakings'].items()}}
    for f in w.folder.glob('step-*.json'):
        d=RP.envelope(f,w.binding)['payload'].get('decision');
        if not d:continue
        out['decisionSeconds']+=d['decisionSeconds'];out['deterministicStages']+=d['integrationMode']=='continuation';out['strategicEvaluations']+=d['integrationMode']!='continuation' and d['appliedPolicy']!='forced';r=d.get('bundleReview') or {};out['additionalForecastBranches']+=r.get('branches',0);out['nominations']+=sum(f['valid'] for f in r.get('forecasts',[]));out['authorized']+=bool(d.get('bundleChoice'));q=r.get('review')
        if q:
            work=q['work'];out['nominalEvaluations']+=work['evaluations'];out['avoidedEvaluations']+=work['avoided'];out['cacheHits']+=work['cacheHit'];out['nativePreviewSeconds']+=(work['preview'] or {}).get('seconds',0)
    return out


def historical_smoke(archive,root,base,influence,width,shadow_intention=False):
    """Two exact prior commerce opportunities, original live planner, no forced
    selection. Only the target is diagnostically fixed. No full campaign."""
    import zipfile
    from types import SimpleNamespace
    from tools.nanojev_sc14a_industrial_diagnostic import digest as historical_digest
    from tools.nanojev_sc08_set1_honest_smoke import lock
    need(S.sha(archive)=='6229ab2f4d917ecf9426cfb3efa144f4835885cbed7fd4ee5ba1daf4aa29226b','SC15G_ARCHIVE_DRIFT')
    with zipfile.ZipFile(archive) as z:
        names={n.replace('\\','/'):n for n in z.namelist()};need(len(names)==len(z.namelist()) and z.testzip() is None,'ARCHIVE_INTEGRITY')
        old=json.loads(z.read(names['summary.json']));need(old['schema']=='sc15g.composable-production-smoke.v1' and old['law']==S.law_hashes(),'SC15G_LAW_DRIFT')
        for n,h in old['sources'].items():need((HERE/n).is_file() and S.sha(HERE/n)==h,'SC15G_SOURCE_DRIFT '+n)
        cases=[]
        for label,turn in [('pre-expansion',10),('post-expansion',15)]:
            records=sorted(n for n in names if n.startswith(label+'/execution/step-') and n.endswith('.json'));prev=None;found=None
            for i,n in enumerate(records):
                e=json.loads(z.read(names[n]));x=e['payload'];need(x['step']==i and x['previous']==prev and historical_digest(x)==e['hash'],'HISTORICAL_CHECKPOINT_DRIFT');prev=e['hash']
                if x['event']['type']=='review' and x['state']['t']==turn:found=x['state']
            need(found is not None,'HISTORICAL_ROOT_NOT_FOUND');A.validate_state(found);cases.append((label,found))
    spec={'mathOnly':influence==0,'neuralInfluence':influence,'neuralScoring':'wait-relative','composition':'75-25','compositionControl':False,'width':width,'shadowIntention':shadow_intention}
    with lock(root):
        need(not any(x.name!='execution.lock' for x in root.iterdir()),'OUTPUT_NOT_EMPTY')
        manifest={'schema':'sc15h.historical-live-smoke.v1','archiveSHA256':S.sha(archive),'sources':sources(),'law':S.law_hashes(),'spec':spec,'scope':'historical root and objective fixed; no diagnostic override; original planner and legal transitions'};binding=digest(manifest);S.sealed(root/'plan.json',binding,manifest)
        started=time.monotonic();results=[];factory=A.T.no_model if spec['mathOnly'] else S.frozen_model
        try:
            with factory(base) as model:
                for label,s in cases:
                    w=SimpleNamespace(actor=17,state=s,memory=empty_memory(),initial_capitals={p:[n['id'] for n in s['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)},variant='current',spec=spec,diagnostic_objective={'polity':2,'target':15})
                    t=time.monotonic();av,ad=A.infer(w,model);atomic_seconds=time.monotonic()-t;t=time.monotonic();v,d=infer(w,model);integrated_seconds=time.monotonic()-t
                    need(av['keys']==v['keys'],'MATCHED_ROOT_DRIFT');strategic=d['strategic'];need(strategic['atomicNomination']==ad['nomination'] and strategic['finalists'][:len(ad['finalists'])]==ad['finalists'],'ATOMIC_BASELINE_DRIFT');keys=v['keys'];key=keys[max(range(len(keys)),key=d['scores'].__getitem__)];atomic=keys[max(range(len(keys)),key=ad['scores'].__getitem__)]
                    verify_score(d,keys,w.initial_capitals[2],spec);a=bridge('apply',s,actor=17,key=key,keys=keys,scores=d['scores'],stateHash=v['stateHash']);receipt=a['receipt'];need(receipt['invariants'] is True and a['afterHash']==receipt['after'],'SMOKE_RECEIPT')
                    dd=dict(d,actor=17,selected=key,legalKeys=keys,receipt=receipt,guardAfter=a['guardAfter']);memory=action_memory(w.memory,s,a['state'],v,dd,receipt,a['guardAfter']);b=bridge('replay-actions',s,decisions=[dd])['steps'][0];need(digest(b['state'])==digest(a['state']) and b['guardAfter']==a['guardAfter'],'SMOKE_REPLAY_STATE');m2=action_memory(w.memory,s,b['state'],v,dd,receipt,b['guardAfter']);need(digest(memory)==digest(m2),'SMOKE_REPLAY_INTENTION')
                    S.sealed(root/(label+'.json'),binding,{'initial':s,'atomic':ad,'integrated':dd,'state':a['state'],'memory':memory,'replay':'PASS'})
                    r=d.get('bundleReview') or {};review=r.get('review') or {};results.append({'case':label,'turn':s['t'],'atomicWinner':atomic,'integratedLegalWinner':key,'selectedBundle':d.get('bundleChoice'),'nominated':len(review.get('candidates',[])),'validStrategicCandidates':sum(x['valid'] for x in r.get('forecasts',[])),'atomicPromotions':d['strategic']['atomicPromotions'],'reusedAtomic':r.get('reusedAtomic',[]),'atomicFinalistsPreserved':True,'work':review.get('work'),'atomicSeconds':atomic_seconds,'integratedSeconds':integrated_seconds,'modelCalls':ad['modelCalls']+d['modelCalls'],'replay':'PASS'})
            out={'status':'PASS_LIVE_PLANNER_SMOKE','scope':manifest['scope'],'cases':results,'seconds':time.monotonic()-started,'autonomousBundleSelections':sum(bool(x['selectedBundle']) for x in results),'nominationObserved':any(x['validStrategicCandidates'] for x in results),'physicalCompletion':'NOT_TESTED','neuralIntention':'NOT_TESTED (no prior authorized intention in these fixtures)'};S.write(root/'summary.json',out);print('SC15H SMOKE',json.dumps(out),flush=True)
        except Exception as e:S.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
    return 0

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--base',type=Path,default=S.BASE);p.add_argument('--seed',type=int,default=62027017);p.add_argument('--turns',type=int,default=12);p.add_argument('--width',type=int,default=4);p.add_argument('--neural-influence',type=float,choices=A.R.INFLUENCES,default=0.);p.add_argument('--bundles',choices=('on','off'),default='on');p.add_argument('--shadow-intention',action='store_true');p.add_argument('--verify',action='store_true');p.add_argument('--historical-smoke',type=Path);a=p.parse_args(argv)
    if a.bundles=='off':
        need(not a.shadow_intention and not a.historical_smoke,'NO_TRANSIENT_OR_SMOKE_WITHOUT_BUNDLES');args=['--root',str(a.root),'--base',str(a.base),'--seed',str(a.seed),'--turns',str(a.turns),'--width',str(a.width),'--neural-influence',str(a.neural_influence)];return A.main(args+(['--verify'] if a.verify else []))
    need(2<=a.width<=12 and 1<=a.turns<=30 and -(2**31)<=a.seed<2**31,'SPEC_BOUNDS');root=a.root.resolve();base=a.base.resolve()
    for name in S.SOURCE_NAMES:
        src=(base/name).resolve();need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_OVERLAPS_SOURCE')
    if a.historical_smoke:
        need(not a.verify,'SMOKE_AND_VERIFY_EXCLUSIVE');return historical_smoke(a.historical_smoke.resolve(),root,base,a.neural_influence,a.width,a.shadow_intention)
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        try:
            if a.verify:
                plan=RP.envelope(root/'plan.json')['payload'];need(plan['schema']==SCHEMA and plan['runtimeSources']==sources() and plan['law']==S.law_hashes() and plan['runner']==S.sha(__file__) and plan['bridge']==S.sha(BRIDGE),'SOURCE_OR_LAW_DRIFT');pre=RP.envelope(root/'topology-preflight.json',digest(plan))['payload'];need(digest(pre)==plan['preflightDigest'] and pre['initialHash']==plan['preflightInitialHash'],'PREFLIGHT_DRIFT')
            else:
                pre=A.game('current','preflight',seed=a.seed);need(pre['status']=='PASS' and len(pre['checks'])==A.ACTORS and pre['tick']==1,'PREFLIGHT_INCOMPLETE')
                plan=A.plan_for(a.seed,a.turns,base,a.neural_influence,a.width);plan.update(schema=SCHEMA,runner=S.sha(__file__),bridge=S.sha(BRIDGE),runtimeSources=sources(),preflightInitialHash=pre['initialHash'],preflightDigest=digest(pre));plan['spec'].update(plannerRevision='SC15H1',shadowIntention=a.shadow_intention)
                S.sealed(root/'topology-preflight.json',digest(plan),pre)
            A.validate_spec(plan['spec']);need(type(plan['spec']['shadowIntention']) is bool and plan['spec']['width']>=2,'SC15H_SPEC');w=World(root,plan);started=time.monotonic()
            if not a.verify:
                if w.step:w.replay()
                factory=A.T.no_model if w.spec['mathOnly'] else S.frozen_model;session=S.Session(w,'sim',base,model_factory=factory,scorer=infer);session.worker();need(w.complete and not session.error,session.error or 'INCOMPLETE')
            need(w.complete,'INCOMPLETE');result=summary(w);result['campaignOrVerifyWallSecondsBeforeReplay']=time.monotonic()-started;t0=time.monotonic();result['replay']=w.replay();result['replaySeconds']=time.monotonic()-t0;S.write(root/'summary.json',result);print('SC15H',json.dumps(result),flush=True)
        except Exception as e:
            if not (root/'failure.json').exists():S.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()})
            raise
    return 0
if __name__=='__main__':raise SystemExit(main())
