"""GS04A: matched, read-only opportunity recognition on completed GS04 decisions."""
from __future__ import annotations
import argparse, os, subprocess, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04 as G
A,D,J,V=G.A,G.D,G.J,G.V
JS=Path(__file__).with_name('sc08b_gs04a.js')
SCHEMA='nanojev.gs04a.opportunity-recognition.v1'
ARMS=('A','AB','AB0','AB1','AB2','exact')
CAP=400
TARGET=6

def log(*v):print('GS04A',*v,flush=True)
def observable_history(actor,frames):
    # Frames contain engine states only in the CPU authority; prompts see L.observation deltas.
    p=subprocess.run(['node',str(JS),str(G.H.LAB)],input=A.json.dumps({'actor':actor,'frames':frames},allow_nan=False),capture_output=True,encoding='utf-8',cwd=G.H.ROOT,timeout=60)
    if p.returncode:raise RuntimeError(p.stderr)
    return A.json.loads(p.stdout)

def has_change(x):return any(bool(v) for v in x['changes'].values())
def archive(root,plan,policy):
    base=root/'worlds'/policy;binding=A.digest([plan,policy]);init=G.M.sealed(base/'initial.json',binding);state=init['state'];report=A.read(base/'report.json');A.need(report['policy']==policy and report['turnsComplete']>=2,'GS04_TWO_TURNS_REQUIRED '+policy)
    previous=[];positions=[];seen=[]
    for i in range(1,39):
        f=G.M.sealed(base/'checkpoints'/f'step-{i:08d}.json',binding);t,j=divmod(i-1,19);A.need(f['step']==i and f['previous']==A.digest(state) and f['stateDigest']==A.digest(f['state']),'GS04_CHAIN_DRIFT')
        if j==18:
            A.need(f['kind']=='tick' and f['measurement']['summary']['turn']==t+1 and f['measurement']['summary']['invariants'] and f['measurement']['summary']['metrics']['invalid']==0,'GS04_TICK_DRIFT');previous=[]
        else:
            d=f['decision'];actor=(j+t)%18;A.need(f['kind']=='action' and d['actor']==actor and d['turn']==t+1 and d['policy']==(policy if actor//6==0 else ('institutional' if actor//6==1 else 'mobilization')) and d['receipt']['invariants'] and d['receipt']['key']==d['selected'] and d['selected']==d['legalKeys'][int(np.argmax(d['scores']))],'GS04_ACTION_DRIFT');seen.append(d)
            if actor<6:
                if previous and len(d['legalKeys'])>1:positions.append({'id':f'{policy}-t{t+1}-a{actor}','policy':policy,'step':i,'turn':t+1,'actor':actor,'state':state,'prior':list(previous),'recorded':d})
                previous.append({'actor':actor,'before':state,'after':f['state']})
        state=f['state']
    A.need(seen==report['actions'][:36],'GS04_REPORT_DRIFT')
    return positions

def history_rows(view,rows,history,actor,arm):
    A.need(arm in ('AB0','AB1','AB2') and history,'INVALID_HISTORY_ARM')
    # Only Wide is changed. B and its pairwise anchor remain frozen across arms.
    selected=history[-1:] if arm=='AB1' else history if arm=='AB2' else []
    pre=f'Focal institution: {D.ROLES[actor%6]}. '
    if selected:pre+='Earlier own institutional actions, observable changes [before,after]: '+A.json.dumps(selected,separators=(',',':'),ensure_ascii=False)+' . '
    return [(i,m,pre+'Candidate legal action: '+view['candidates'][i]['key']+'. '+p) for i,m,p in rows if m=='matched_scalar']

def rows_for(view,pos,hist):
    rows,anchor=G.prompt_set(view,'AB',A.digest([A.digest(pos['state']),pos['actor']]))
    return rows,anchor,{arm:history_rows(view,rows,hist,pos['actor'],arm) for arm in ('AB0','AB1','AB2')}

def reuse_baseline(view,pos,rows,anchor):
    d=pos['recorded'];detail=d.get('components',{})
    if pos['policy']!='AB':return None
    A.need(d['anchor']==anchor and d['prompts']==[list(r) for r in rows] and d['observationHash']==view['observationHash'] and d['legalKeys']==[c['key'] for c in view['candidates']],'ARCHIVE_BASELINE_INPUT_DRIFT')
    wide=np.array(detail['wide'],float);b=np.array(detail['B'],float);scores=blend(wide,b)
    A.need(np.allclose(scores,d['scores'],atol=1e-10,rtol=0) and d['selected']==d['legalKeys'][int(np.argmax(scores))],'ARCHIVE_BASELINE_SCORE_DRIFT')
    return {'wide':wide.tolist(),'B':b.tolist(),'scores':scores.tolist()}

def blend(wide,b):return J.stable_scores((V.ranks(wide)+V.ranks(b))/2)
def prepare(gs04,root,source_plan):
    # Role-balanced, label-blind: prefer AB archive, then A and exact. Full sets only.
    pool=[]
    for pol in ('AB','A','exact'):
        for pos in archive(gs04,source_plan,pol):
            hist=observable_history(pos['actor'],pos['prior'])
            if not any(map(has_change,hist)):continue
            pool.append((pos,hist))
    picked=[];attempts=[];prompts=set();states=set();roles=set()
    while pool and len(picked)<TARGET:
        pool.sort(key=lambda x:(x[0]['actor']%6 in roles, x[0]['policy']!='AB', len(x[0]['prior'])<2, len(x[0]['recorded']['legalKeys']),x[0]['id']))
        pos,hist=pool.pop(0);sid=A.digest(pos['state']);rec={'id':pos['id'],'role':D.ROLES[pos['actor']%6],'legalActions':len(pos['recorded']['legalKeys'])};attempts.append(rec)
        if (sid,pos['actor']) in states:rec['skip']='duplicate decision input';continue
        view=G.rpc(pos['state'],pos['actor'],root)
        A.need([c['key'] for c in view['candidates']]==pos['recorded']['legalKeys'],'LEGAL_SET_DRIFT')
        try:rows,anchor,variants=rows_for(view,pos,hist)
        except ValueError as e:
            if 'INCOMPLETE_' not in str(e):raise
            rec['skip']=str(e);continue
        baseline=reuse_baseline(view,pos,rows,anchor);new={p for rr in variants.values() for _,_,p in rr}
        if baseline is None:new.update(p for _,_,p in rows)
        if len(prompts|new)>CAP:rec['skip']='whole position exceeds call budget';continue
        # Label retrieval is AFTER selection, and cannot influence inclusion.
        picked.append({'id':pos['id'],'policy':pos['policy'],'actor':pos['actor'],'turn':pos['turn'],'step':pos['step'],'state':pos['state'],'stateHash':sid,'history':hist,'view':view,'rows':[list(r) for r in rows],'anchor':anchor,'variants':{k:[list(r) for r in rr] for k,rr in variants.items()},'baseline':baseline});prompts.update(new);states.add((sid,pos['actor']));roles.add(pos['actor']%6);rec['accepted']=True
    plan={'schema':SCHEMA,'sourcePlanHash':A.digest(source_plan),'sourceGS04':A.sha(G.__file__),'sources':{'GS04A':A.sha(__file__),'GS04A-js':A.sha(JS)},'arms':list(ARMS),'casesHash':A.digest(picked),'newCallsUpperBound':len(prompts),'cases':[{'id':c['id'],'policy':c['policy'],'turn':c['turn'],'actor':c['actor'],'stateHash':c['stateHash'],'legalActions':len(c['view']['candidates']),'historyLength':len(c['history']),'distinctHistory':c['variants']['AB1']!=c['variants']['AB2'],'baselineReused':c['baseline'] is not None} for c in picked],'attempts':attempts}
    # Freeze selection even if the source campaigns later extend; first 38 checkpoints only.
    A.seal(root/'plan.json',plan);A.seal(root/'cases.json',picked)
    ready=len(picked)==TARGET and sum(len(c['history'])>1 for c in picked)>=2
    A.write(root/'prepare-report.json',{'status':'READY' if ready else 'INCOMPLETE_COVERAGE',**plan});log('PREPARED',len(picked),'positions',len(prompts),'new calls upper bound');return plan,picked,ready

def evaluate_case(case,root,capture):
    view=case['view'];rows=case['rows'];anchor=case['anchor'];baseline=case['baseline'];start=capture.calls
    if baseline is None:
        scores,detail,_,_=capture.score(view,'AB',rows,anchor);baseline={'wide':detail['wide'],'B':detail['B'],'scores':scores.tolist()}
    scores={'A':J.stable_scores(baseline['wide']),'AB':np.array(baseline['scores']),'exact':G.control_scores(view,'exact',0,'')};details={}
    for arm,rr in case['variants'].items():
        _,detail,_,hashes=capture.score(view,'A',rr,None);scores[arm]=blend(detail['wide'],baseline['B']);details[arm]={'wide':detail['wide'],'inputHashes':hashes}
    # True-state labels are not computed until every inference score is fixed.
    truth=D.rpc(case['state'],case['actor'],4,root);cs=truth['candidates'];A.need(truth['weights']==view['weights'] and [c['key'] for c in cs]==[c['key'] for c in view['candidates']],'TRUTH_LEGAL_OR_WEIGHT_DRIFT');A.need(all(c['forecasts'][m]==v['forecasts'][m] for c,v in zip(cs,view['candidates']) for m in ('one','responsive')),'FORECAST_DRIFT')
    y=[D.truth(c,'responsive',truth['weights']) for c in cs];caps=[c['truth']['responsive']['metrics']['minCapitals'] for c in cs];territory=[c['truth']['responsive']['metrics']['minTerritory'] for c in cs];result={}
    for arm,s in scores.items():
        m=D.ranking(s,y);i=m['best'];result[arm]={**m,'selected':cs[i]['key'],'scores':s.tolist(),'avoidableCapitalLoss':caps[i]<max(caps),'avoidableTerritoryLoss':territory[i]<max(territory)}
    return {'id':case['id'],'actor':case['actor'],'historyLength':len(case['history']),'modelCalls':capture.calls-start,'baseline':baseline,'variantDetails':details,'capitalLossOpportunity':min(caps)<max(caps),'territoryLossOpportunity':min(territory)<max(territory),'truth':y,'minCapitals':caps,'minTerritory':territory,'arms':result}

def summary(plan,results,calls):
    def agg(rr,arm):
        r=[x['arms'][arm] for x in rr];return {'positions':len(r),'meanRegret':float(np.mean([x['regret'] for x in r])) if r else None,'randomRegret':float(np.mean([x['randomRegret'] for x in r])) if r else None,'optimal':sum(x['optimal'] for x in r),'capitalLosses':sum(x['avoidableCapitalLoss'] for x in r),'capitalLossOpportunities':sum(x['capitalLossOpportunity'] for x in rr),'territoryLosses':sum(x['avoidableTerritoryLoss'] for x in r),'changedFromAB':sum(x['arms'][arm]['selected']!=x['arms']['AB']['selected'] for x in rr),'improvedVsAB0':sum(x['arms'][arm]['regret']<x['arms']['AB0']['regret']-1e-8 for x in rr),'worsenedVsAB0':sum(x['arms'][arm]['regret']>x['arms']['AB0']['regret']+1e-8 for x in rr)}
    return {'schema':SCHEMA,'status':'COMPLETE' if len(results)==len(plan['cases']) else 'PARTIAL','qualification':'ARCHIVED_OPPORTUNITY_DIAGNOSTIC_NOT_LIVE_ADMISSION','planHash':A.digest(plan),'newCallsThisInvocation':calls,'newCallsUpperBound':plan['newCallsUpperBound'],'cases':plan['cases'],'results':{arm:agg(results,arm) for arm in ARMS},'multiplePriorInstitutions':{arm:agg([x for x in results if x['historyLength']>1],arm) for arm in ARMS},'decisions':results,'limitations':['Archived first two turns, same seed and focal seat; no independent-world or closed-loop opportunity admission.','AB0 adds candidate identity and focal role; AB1 and AB2 additionally supply latest/all preceding own institution observation deltas within the turn. Only Wide input changes; B remains frozen.','Prior order identities are not exposed unless already visible in observation deltas. Role and chronological order use the public deterministic schedule. No hidden state or future labels in prompts.','Exact conditional replay is an offline scoring convention, not the observed outcome of alternative actions. No training or production promotion.']}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');a=p.parse_args(argv);root=a.root.resolve();gs04=a.gs04.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];A.need(all(root!=s and root not in s.parents and s not in root.parents for s in (*src,gs04)),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*src,gs04,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');source_plan=A.read(gs04/'plan.json');expected={'schema':G.SCHEMA,'seed':G.SEED,'randomSeed':G.SEED+1,'horizon':G.HORIZON,'policies':list(G.POLICIES),'priorPlan':A.digest(pp),'priorReportSHA':A.sha(src[0]/'full-report.json'),'captureIdentity':identity,'feature':sr['representations']['lora']['selectedByDev'],'sources':{**pp['sources'],'GS04':A.sha(G.__file__),'GS04-js':A.sha(G.JS)}};A.need(source_plan==expected,'GS04_SOURCE_PLAN_DRIFT');plan,cases,ready=prepare(gs04,root,source_plan)
            if not ready:return 2
            if a.stage=='prepare':return 0
            features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,report);del features,native
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                A.need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');capture=G.Capture(head,identity,pp['context'],feature,fits);binding=A.digest(plan);results=[]
                # Validate every input's full token length before any evaluation. Never truncate.
                for c in cases:
                    rr=[r for rows in c['variants'].values() for r in rows]+(c['rows'] if c['baseline'] is None else [])
                    for _,_,prompt in rr:capture.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                for c in cases:
                    path=root/'results'/f"{c['id']}.json";path.parent.mkdir(parents=True,exist_ok=True)
                    if not path.exists():
                        rr=[r for rows in c['variants'].values() for r in rows]+(c['rows'] if c['baseline'] is None else [])
                        A.need(capture.calls+capture.cost(rr)<=CAP,'NEXT_COMPLETE_CASE_EXCEEDS_BUDGET')
                    r=G.M.sealed(path,binding) if path.exists() else G.M.sealed(path,binding,evaluate_case(c,root,capture));results.append(r);A.need(capture.calls<=CAP,'CALL_BUDGET_DRIFT');A.write(root/'summary-report.json',summary(plan,results,capture.calls));log('CASE',len(results),len(cases),c['id'],'calls',capture.calls)
            log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
