"""GS04A2: closed-loop AB vs AB4; immutable original archive and fresh matched seed."""
from __future__ import annotations
import argparse, collections, os, shutil, traceback, time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04a1 as R

SCHEMA='nanojev.gs04a2.closed-loop-history.v1'
QUAL='MATCHED_CAMPAIGN_PILOT_NOT_SUPERIORITY_OR_PRODUCTION_ADMISSION'
FRESH_SEED=62027002
WORLDS=(('original-AB','original','AB'),('original-AB4','original','AB4'),('fresh-AB','fresh','AB'),('fresh-AB4','fresh','AB4'))
IMPORT_STEPS=38


def log(*x):print('GS04A2',*x,flush=True)
need=R.need


def policy_for(actor,policy):return policy if actor//6==0 else ('institutional' if actor//6==1 else 'mobilization')
def finite(v,n):
    a=np.asarray(v,dtype=float);need(a.shape==(n,) and np.isfinite(a).all(),'INVALID_SCORE_VECTOR');return a


def check_decision(d,keys,scores):
    n=len(keys);v=finite(scores,n);need(n>0 and len(set(keys))==n,'INVALID_LEGAL_SET')
    need(d['legalKeys']==keys and np.allclose(v,d['scores'],atol=R.EPS,rtol=0) and d['selected']==keys[int(np.argmax(v))],'DECISION_SCORE_DRIFT')


def baseline_from_record(view,rows,anchor,record):
    keys=[c['key'] for c in view['candidates']]
    need(record['policy']=='AB' and record['legalKeys']==keys and record['anchor']==anchor and record['observationHash']==view['observationHash'] and record['prompts']==[list(r) for r in rows],'ARCHIVE_PROMPT_OR_OBSERVATION_DRIFT')
    detail=record['components'];w=finite(detail['wide'],len(keys));b=finite(detail['B'],len(keys));s=R.blend(w,b);check_decision(record,keys,s)
    return {'wide':w.tolist(),'B':b.tolist(),'scores':s.tolist(),'tokenHashes':record['tokenHashes']}


def history_entry(case,result):
    # Import only verified inputs and numeric readouts. No replay targets or utilities.
    w,b,c,keys=R.cached_scores(case,result)
    return {'observationHash':case['view']['observationHash'],'stateHash':case['view']['stateHash'],'rows':case['rows'],'anchor':case['anchor'],'history':case['history'],'historyRows':case['variants']['AB2'],'keys':keys,'baseline':{'wide':w.tolist(),'B':b.tolist(),'scores':R.blend(w,b).tolist()},'context':{'wide':c.tolist(),'tokenHashes':result['variantDetails']['AB2']['inputHashes']}}


def validate_history_cache(entry,view,rows,history_rows,anchor,hist):
    need(entry['observationHash']==view['observationHash'] and entry['stateHash']==view['stateHash'] and entry['rows']==[list(r) for r in rows] and entry['anchor']==anchor and entry['history']==hist and entry['historyRows']==[list(r) for r in history_rows],'ARCHIVED_HISTORY_INPUT_DRIFT')
    need(entry['keys']==[c['key'] for c in view['candidates']],'ARCHIVED_HISTORY_LEGAL_DRIFT')
    return entry['baseline'],entry['context']


def read_original(G,gs04,source_plan):
    folder=gs04/'worlds'/'AB';binding=G.A.digest([source_plan,'AB']);init=G.M.sealed(folder/'initial.json',binding);state=init['state'];items=[];recorded={};actions=[]
    for step in range(1,IMPORT_STEPS+1):
        x=G.M.sealed(folder/'checkpoints'/f'step-{step:08d}.json',binding);t,j=divmod(step-1,19)
        check_item(G,x,step,state,'AB')
        if j!=18:
            d=x['decision'];actions.append(d)
            if d['actor']<6 and len(d['legalKeys'])>1:recorded[(G.A.digest(state),d['actor'])]=d
        items.append(x);state=x['state']
    report=G.A.read(folder/'report.json');need(report['turnsComplete']>=2 and report['actions'][:36]==actions,'ORIGINAL_AB_REPORT_DRIFT')
    return init,items,recorded


def check_item(G,item,step,state,policy):
    t,j=divmod(step-1,19);need(item['step']==step and item['previous']==G.A.digest(state) and item['stateDigest']==G.A.digest(item['state']),'CHECKPOINT_CHAIN_DRIFT')
    if j==18:
        s=item['measurement']['summary'];need(item['kind']=='tick' and s['turn']==t+1 and s['invariants'] and s['metrics']['invalid']==0,'TICK_DRIFT')
    else:
        d=item['decision'];actor=(j+t)%18;need(item['kind']=='action' and d['actor']==actor and d['turn']==t+1 and d['policy']==policy_for(actor,policy) and d['receipt']['invariants'] and d['receipt']['key']==d['selected'],'ACTION_DRIFT')
        check_decision(d,d['legalKeys'],d['scores'])


class World:
    def __init__(self,G,root,plan,spec,turns,original=None):
        self.G=G;self.root=root;self.plan=plan;self.spec=spec;self.turns=turns;self.policy=spec['policy'];root.mkdir(parents=True,exist_ok=True);self.folder=root/'checkpoints';self.folder.mkdir(exist_ok=True);self.binding=G.A.digest([plan,spec]);self.init=G.G.rpc({'op':'start','seed':spec['seed'],'scenario':'heldout','fixture':{}},root);G.M.sealed(root/'initial.json',self.binding,self.init)
        self.state=self.init['state'];self.initial=G.G.snapshot(self.state,self.init['summary']);self.history=[];self.actions=[];self.frames=[];self.step=0;self.baseline_records={}
        fs=sorted(self.folder.glob('step-*.json'));need(len(fs)<=turns*19,'TARGET_BELOW_EXISTING_PROGRESS')
        for i,f in enumerate(fs,1):
            need(f.name==f'step-{i:08d}.json','CHECKPOINT_SEQUENCE_DRIFT');self.consume(G.M.sealed(f,self.binding),i)
        if original is not None:
            initial,items=original;need(self.init==initial,'ORIGINAL_START_DRIFT');need(len(items)==IMPORT_STEPS,'ORIGINAL_PREFIX_LENGTH_DRIFT')
            # Check already imported checkpoints too; immutable two-turn source prefix.
            for i,x in enumerate(items,1):
                if i<=self.step:need(G.M.sealed(self.folder/f'step-{i:08d}.json',self.binding)==x,'IMPORTED_PREFIX_DRIFT')
                else:self.commit(x)
    def consume(self,item,step):
        check_item(self.G,item,step,self.state,self.policy)
        if item['kind']=='tick':self.history.append(item['measurement']);self.frames=[]
        else:
            d=item['decision'];self.actions.append(d)
            if d['actor']<6:
                self.frames.append({'actor':d['actor'],'before':self.state,'after':item['state']})
                if self.policy=='AB' and len(d['legalKeys'])>1:self.baseline_records[(self.G.A.digest(self.state),d['actor'])]=d
        self.state=item['state'];self.step=step
    def commit(self,item):
        step=self.step+1;check_item(self.G,item,step,self.state,self.policy);self.G.M.sealed(self.folder/f'step-{step:08d}.json',self.binding,item);self.consume(item,step)
    @property
    def complete(self):return self.step==self.turns*19
    def report(self,status=None,reason=None):
        r={'schema':SCHEMA,'status':status or ('COMPLETE' if self.complete else 'PARTIAL'),'reason':reason,'policy':self.policy,'spec':self.spec,'initial':self.initial,'trajectory':self.history,'actions':self.actions,'actionsComplete':len(self.actions),'turnsComplete':len(self.history),'modelCalls':sum(d['modelCalls'] for d in self.actions),'importedModelCalls':sum(d['modelCalls'] for d in self.actions[:36]) if self.spec['id']=='original-AB' else 0,'archivedBaselineReuses':sum(bool(d.get('archivedBaselineReuse')) for d in self.actions),'archivedHistoryReuses':sum(bool(d.get('archivedHistoryReuse')) for d in self.actions),'numericCandidateEvaluations':sum(d['numericCandidateEvaluations'] for d in self.actions),'logicalUniquePromptsByDecision':sum(len({r[2] for r in d.get('prompts',[])+d.get('historyPrompts',[])}) for d in self.actions)};self.G.A.write(self.root/'report.json',r);return r


def score_learned(G,H,view,state,actor,frames,policy,capture,budget,archive,history_cache):
    keys=[c['key'] for c in view['candidates']];n=len(keys);need(n>0 and len(set(keys))==n,'INVALID_LEGAL_SET')
    if n==1:return {'scores':[0.],'modelCalls':0,'components':{},'prompts':[],'tokenHashes':[],'anchor':None,'history':[],'historyPrompts':[],'historyTokenHashes':[],'archivedBaselineReuse':False,'archivedHistoryReuse':False}
    key=(G.A.digest(state),actor);rows,anchor=G.prompt_set(view,'AB',G.A.digest([key[0],actor]));hist=H.observable_history(actor,frames) if policy=='AB4' and frames else []
    hr=H.history_rows(view,rows,hist,actor,'AB2') if hist else []
    base=baseline_from_record(view,rows,anchor,archive[key]) if key in archive else None
    context=None
    if hr and key in history_cache and history_cache[key]['history']==hist:
        cb,context=validate_history_cache(history_cache[key],view,rows,hr,anchor,hist)
        if base is not None:need(all(np.allclose(base[k],cb[k],rtol=0,atol=R.EPS) for k in ('wide','B','scores')),'TWO_ARCHIVES_DISAGREE')
        else:base=cb
    reused_base=base is not None;reused_history=context is not None
    needed=([] if reused_base else rows)+([] if reused_history else hr)
    cost=capture.cost(needed)
    if capture.calls+cost>budget:return {'pause':f'next complete legal set requires {cost} new calls; {budget-capture.calls} remain'}
    # No partial evaluation or silent truncation; enforce length before either pass.
    if hasattr(capture,'N'):
        for p in sorted({p for _,_,p in needed}):capture.N.native_ids(capture.h.tok,p,[],0,special=True,max_length=capture.context)
    start=capture.calls
    if base is None:
        s,d,_,hashes=capture.score(view,'AB',rows,anchor);base={'wide':d['wide'],'B':d['B'],'scores':s.tolist(),'tokenHashes':hashes}
    w=finite(base['wide'],n);b=finite(base['B'],n);need(np.allclose(R.blend(w,b),base['scores'],atol=R.EPS,rtol=0),'LIVE_AB_PARITY_DRIFT')
    if hr and context is None:
        _,d,_,hashes=capture.score(view,'A',hr,None);context={'wide':d['wide'],'tokenHashes':hashes}
    ctx=finite(context['wide'],n) if context is not None else w
    scores=R.retained(w,ctx,b) if policy=='AB4' else R.blend(w,b)
    if not hr:need(np.allclose(scores,base['scores'],atol=R.EPS,rtol=0),'NO_HISTORY_AB_PARITY_DRIFT')
    need(capture.calls-start<=cost and capture.calls<=budget,'CALL_BUDGET_DRIFT')
    return {'scores':scores.tolist(),'modelCalls':capture.calls-start,'components':{'wide':w.tolist(),'B':b.tolist(),'historyWide':ctx.tolist(),'AB':R.blend(w,b).tolist()},'prompts':[list(r) for r in rows],'tokenHashes':base.get('tokenHashes',[]),'anchor':anchor,'history':hist,'historyPrompts':[list(r) for r in hr],'historyTokenHashes':context['tokenHashes'] if context is not None else [],'archivedBaselineReuse':reused_base,'archivedHistoryReuse':reused_history}


def advance(G,H,w,capture,budget,archive,history_cache):
    while not w.complete:
        step=w.step+1;t,j=divmod(step-1,19);state=w.state;started=time.monotonic();prev=G.A.digest(state)
        if j==18:
            r=G.G.rpc({'op':'tick','state':state},w.root);new=r['state'];item={'kind':'tick','measurement':G.G.snapshot(new,r['summary'])}
        else:
            actor=(j+t)%18;pol=policy_for(actor,w.policy)
            if pol in ('AB','AB4'):
                view=G.rpc(state,actor,w.root);keys=[c['key'] for c in view['candidates']]
                try:d=score_learned(G,H,view,state,actor,w.frames,pol,capture,budget,archive,history_cache)
                except ValueError as e:
                    if 'INCOMPLETE_' not in str(e):raise
                    G.A.write(w.root/'blocked-projection.json',{'state':state,'actor':actor,'view':view,'error':str(e)});return w.report('BLOCKED_PROJECTION',str(e))
                if 'pause' in d:return w.report('BUDGET_PAUSE',d['pause'])
            else:
                view=G.G.rpc({'op':'gs-control','state':state,'actor':actor,'policy':pol},w.root);keys=view['rootKeys'];d={'scores':R.stable(view['scores']).tolist(),'modelCalls':0,'components':{},'prompts':[],'tokenHashes':[],'anchor':None}
            scores=finite(d['scores'],len(keys));idx=int(np.argmax(scores));r=G.G.rpc({'op':'apply','state':state,'actor':actor,'key':keys[idx],'keys':keys,'scores':scores.tolist(),'stateHash':view['stateHash']},w.root);new=r['state'];d.update(actor=actor,turn=t+1,policy=pol,source='inferred' if pol in ('AB','AB4') and len(keys)>1 else 'control',selected=keys[idx],legalKeys=keys,receipt=r['receipt'],numericCandidateEvaluations=len(keys),decisionSeconds=time.monotonic()-started,selectedPlan=None,observationHash=view['observationHash']);item={'kind':'action','decision':d}
        item.update(step=step,previous=prev,stateDigest=G.A.digest(new),state=new);w.commit(item)
        if j==18:w.report();log('TURN',w.spec['id'],t+1,'modelCalls',sum(d['modelCalls'] for d in w.actions),'newCallsThisInvocation',capture.calls,'seat0',w.history[-1]['summary']['totals'][0])
    return w.report('COMPLETE')


def metrics(w,turn):
    snap=w.initial if turn==0 else w.history[turn-1];v=dict(snap['summary']['totals'][0]);v.update({'local':snap['local'][0],'minCapitalCount':min(x['local'][0]['capitalCount'] for x in [w.initial,*w.history[:turn]]),'worldMetrics':snap['summary']['metrics']});v['ordersByRole']={role:dict(collections.Counter(d['receipt']['order']['k'] for d in w.actions if d['turn']<=turn and d['actor']==i)) for i,role in enumerate(w.G.D.ROLES)};return v


def summary(G,root,plan,worlds,reports,turns,calls):
    rows=[];pairs=[]
    for w in worlds:
        r=reports.get(w.spec['id']) or w.report();rows.append({k:r[k] for k in ('spec','status','reason','turnsComplete','actionsComplete','modelCalls','importedModelCalls','archivedBaselineReuses','archivedHistoryReuses','numericCandidateEvaluations','logicalUniquePromptsByDecision')}|{'initial':metrics(w,0),'finalCompletedTurn':metrics(w,len(w.history)),'trajectory':[metrics(w,t) for t in range(1,len(w.history)+1)]})
    for group in ('original','fresh'):
        a,b=[w for w in worlds if w.spec['universe']==group];need(a.init==b.init,'MATCHED_START_DRIFT');t=min(len(a.history),len(b.history));x,y=metrics(a,t),metrics(b,t);delta={k:y[k]-x[k] for k in ('territory','fleet','population','capacity','effectiveCapacity','legitimacy','technology','inventory','credits','unrest','damage','pacts','activeRoutes')};pairs.append({'universe':group,'seed':a.spec['seed'],'matchedCompletedTurns':t,'AB':x,'AB4':y,'deltaAB4MinusAB':delta})
    r={'schema':SCHEMA,'qualification':QUAL,'status':'COMPLETE' if all(w.complete for w in worlds) else 'PARTIAL','planHash':G.A.digest(plan),'targetTurns':turns,'newCallsThisInvocation':calls,'worlds':rows,'matchedComparisons':pairs,'limitations':['Two seeds, focal seat zero, two fixed opponents; not a population estimate or survival qualification.','Original AB first two turns imported from immutable GS04 checkpoints. Fresh pair starts from a new seed. Original AB4 starts from turn zero; no policy switch mid-campaign.','AB4 adds only observable changes from earlier own institutions within the current turn; no history means exactly AB. No training, pruning, new law, or hidden-state future labels.','Actual actions and tick outcomes only. Partial-turn effects excluded from matched metrics. World event totals include all three civilizations.','Historical committed model calls are not new calls this invocation; prompt cache reuse may reduce marginal cost.']};G.A.write(root/'summary-report.json',r);log(r['status'],root/'summary-report.json');return r


def verify_refinement(G,H,parent,a1,gs04,source):
    p,rep,all_picked=R.load_parent(H,parent);need(p['sourcePlanHash']==G.A.digest(source),'GS04A_SOURCE_DRIFT')
    q=G.A.read(a1/'plan.json');rr=G.A.read(a1/'summary-report.json');binding=G.A.digest(q)
    need(q['schema']==R.SCHEMA and q['parentPlanHash']==G.A.digest(p) and q['parentSummarySHA']==G.A.sha(parent/'summary-report.json') and q['sourcePlanHash']==G.A.digest(source) and q['implementation']==G.A.sha(R.__file__) and rr['status']=='COMPLETE' and rr['stage']=='run' and rr['parentPlanHash']==G.A.digest(p) and rr['cases']==q['cases'],'GS04A1_LINEAGE_DRIFT')
    need(q['cacheCases']==p['cases'] and q['cacheResultHashes']=={c['id']:G.A.digest(r) for c,r in all_picked},'GS04A1_CACHE_SOURCE_DRIFT')
    by_id={c['id']:(c,r) for c,r in all_picked};need(q['cases']==[{'id':c['id'],'actor':c['actor'],'stateHash':c['stateHash'],'legalActions':len(c['view']['candidates']),'newArms':list(R.case_variants(c)),'inputHash':G.A.digest(R.case_variants(c)),'parentResultHash':G.A.digest(r)} for c,r in [by_id[k] for k in R.TARGETS]],'GS04A1_INPUT_DRIFT')
    expected=[R.evaluate(c,r,None,G.D.ranking,True) for c,r in all_picked];need(rr['allPriorCasesCacheOnly']==R.aggregate(expected,tuple(a for a in R.ARMS if a!='AB5')),'GS04A1_CACHE_AGGREGATE_DRIFT')
    for rec in rr['decisions']:
        name=rec['id'];need(rec==G.M.sealed(a1/'results'/f'{name}.json',binding),'GS04A1_RECEIPT_DRIFT');ref=next(r for r in expected if r['id']==name);need(rec['arms']['AB4']==ref['arms']['AB4'],'AB4_RECONSTRUCTION_DRIFT')
    need({r['id'] for r in rr['decisions']}==set(R.TARGETS),'GS04A1_COVERAGE_DRIFT')
    # Do not supply truth or labels to the inference path; cache validation only.
    return p,q,all_picked


def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04a','gs04a1','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--turns',type=int,default=2);p.add_argument('--max-new-calls',type=int,default=400);p.add_argument('--stage',choices=('prepare','run'),default='run');a=p.parse_args(argv);root=a.root.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];gs04,gs04a,gs04a1=[getattr(a,k).resolve() for k in ('gs04','gs04a','gs04a1')];sources=(*src,gs04,gs04a,gs04a1)
    need(2<=a.turns<=15 and 1<=a.max_new_calls<=4000,'INVALID_TURNS_OR_BUDGET');need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');source=A.read(gs04/'plan.json');expected={'schema':G.SCHEMA,'seed':G.SEED,'randomSeed':G.SEED+1,'horizon':G.HORIZON,'policies':list(G.POLICIES),'priorPlan':A.digest(pp),'priorReportSHA':A.sha(src[0]/'full-report.json'),'captureIdentity':identity,'feature':sr['representations']['lora']['selectedByDev'],'sources':{**pp['sources'],'GS04':A.sha(G.__file__),'GS04-js':A.sha(G.JS)}};need(source==expected and FRESH_SEED!=G.SEED,'GS04_PLAN_OR_SEED_DRIFT')
            pa,pr,picked=verify_refinement(G,H,gs04a,gs04a1,gs04,source);initial,items,archive=read_original(G,gs04,source);history_cache={(c['stateHash'],c['actor']):history_entry(c,r) for c,r in picked};specs=[{'id':name,'universe':group,'policy':pol,'seed':G.SEED if group=='original' else FRESH_SEED,'scenario':'heldout','policies':{'0':pol,'1':'institutional','2':'mobilization'}} for name,group,pol in WORLDS]
            plan={'schema':SCHEMA,'worlds':specs,'gs04PlanHash':A.digest(source),'gs04aPlanHash':A.digest(pa),'gs04a1PlanHash':A.digest(pr),'gs04a1SummarySHA':A.sha(gs04a1/'summary-report.json'),'originalInitialHash':A.digest(initial),'originalPrefixHash':A.digest(items),'weights':[.25,.25,.5],'implementation':A.sha(__file__),'sources':{'GS04':A.sha(G.__file__),'GS04A':A.sha(H.__file__),'GS04A-js':A.sha(H.JS),'GS04A1':A.sha(R.__file__)}};A.seal(root/'plan.json',plan)
            worlds=[World(G,root/'worlds'/s['id'],plan,s,a.turns,(initial,items) if s['id']=='original-AB' else None) for s in specs];reports={w.spec['id']:w.report() for w in worlds};
            for w in worlds:archive.update(w.baseline_records)
            summary(G,root,plan,worlds,reports,a.turns,0);log('PREPARED','original AB prefix imported',IMPORT_STEPS,'checkpoints','fresh seed',FRESH_SEED)
            if a.stage=='prepare' or all(w.complete for w in worlds):return 0
            features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE');ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');capture=G.Capture(head,identity,pp['context'],feature,fits)
                for w in worlds:
                    if w.complete:continue
                    r=advance(G,H,w,capture,a.max_new_calls,archive,history_cache);archive.update(w.baseline_records);reports[w.spec['id']]=r;summary(G,root,plan,worlds,reports,a.turns,capture.calls)
                    if r['status']!='COMPLETE':log(r['status'],w.spec['id'],r['reason']);break
            return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
