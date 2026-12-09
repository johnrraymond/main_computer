"""GS04B3D: joint objective/representation screen on sealed commerce traces."""
from __future__ import annotations
import argparse,json,os,traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04b3c as C
from tools import nanojev_sc08b_gs04b1 as H1
B,R,need=C.B,C.R,C.need
SCHEMA='nanojev.gs04b3d.joint-objective-representation.v1'
PARENT='66a74895ff7a679180c2278dbb42695de79ed790e305147543093248c8b1ac80'
MODES=H1.MODES
FACULTIES=('retention','population','food','energy','capacity','military','fleet')
OBJECTIVES=('utility','additive','geometric','bottleneck','trajectory','minimax')
PROBES=('geometric-scalar','geometric-pairwise','bottleneck-probability','additive-trajectory')
FIT_FIELDS=('additive','geometric','bottleneck','trajectory','minimax')
SOURCE_ARGS=('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04b','gs04b3','gs04b3a','gs04b3b','gs04b3c')

def log(*args):print('GS04B3D',*args,flush=True)
def bounded(v):return float(np.clip(v,0.,1.))
def retention(v,initial):return bounded(v/initial) if initial>0 else 1.
def faculties(t,ids):
    """Absolute sufficiency + relative initial capabilities; no candidate-set rank normalization."""
    start=t['trace'][0];n=len(ids);need(n>0 and len(t['trace'])==5,'INVALID_TRACE')
    out=[]
    for s in t['trace'][1:]:
        caps=C.local(s,ids)
        cover=[min([min(1.,C.cover(x,g)) for x in caps],default=0.) for g in C.GOODS]
        held=min(s['minCapitalHeld']/n,retention(s['minTerritory'],start['territory']))
        # Bounded monotone relative capacity; equal to .5 at unchanged positive capacity.
        capacity=s['capacity']/(s['capacity']+max(1.,start['capacity']))
        out.append([held,retention(s['capitalPopulation'],start['capitalPopulation']),*cover,capacity,bounded(s['vector'][1]/100),retention(s['fleet'],start['fleet'])])
    return np.asarray(out,float)

def arithmetic(x,u):
    # x: candidates x hypotheses x ticks x faculties. Higher = preferable.
    add=x.mean(-1);geo=np.prod(x,axis=-1)**(1./len(FACULTIES));bot=x.min(-1)
    # Identical rounded objective numbers in reference calculations and neural prompts.
    panels={k:np.rint(v*100).astype(int) for k,v in [('additive',add),('geometric',geo),('bottleneck',bot)]}
    a,g,b=(panels[k] for k in ('additive','geometric','bottleneck'))
    scores={'utility':np.asarray(u).mean(1),'additive':a[:,:,-1].mean(1),'geometric':g[:,:,-1].mean(1),'bottleneck':b[:,:,-1].mean(1),'trajectory':a.mean((1,2)),'minimax':.5*a[:,:,-1].mean(1)+.5*a.min((1,2))}
    return panels,scores

def comparisons(panels,anchor):
    a,g,b=(panels[k] for k in ('additive','geometric','bottleneck'));m=g[:,:,-1].mean(1)
    return dict(zip(PROBES,[m,C.M.sign(m-m[anchor]),C.M.sign(b[:,:,-1]-b[anchor,:,-1]).mean(1),C.M.sign(a-a[anchor]).mean((1,2))]))

def make_case(c,t,ids,anchor):
    need([z['key'] for z in t['candidates']]==c['keys'],'TRACE_KEYS_DRIFT')
    f=np.asarray([[faculties(h,ids) for h in z['forecast']] for z in t['candidates']]);e=np.asarray([[faculties(z['truth'],ids)] for z in t['candidates']]);n=len(c['keys'])
    need(f.shape==(n,2,4,len(FACULTIES)) and e.shape==(n,1,4,len(FACULTIES)) and np.isfinite(f).all() and np.isfinite(e).all(),'FACULTY_SHAPE_DRIFT')
    fu=[[h['trace'][-1]['utility'] for h in z['forecast']] for z in t['candidates']];eu=[[z['truth']['trace'][-1]['utility']] for z in t['candidates']]
    p,s=arithmetic(f,fu);ep,es=arithmetic(e,eu);need(np.allclose(s['utility'],c['forecast']['utility'],atol=R.EPS,rtol=0) and np.allclose(es['utility'],c['exact']['utility'],atol=R.EPS,rtol=0),'UTILITY_PARITY_DRIFT')
    return {'id':c['id'],'seed':c['seed'],'world':c['world'],'keys':c['keys'],'AB':c['AB'],'anchor':c['anchor'],'reference':anchor,'forecast':s,'exact':es,'panels':p,'exactPanels':ep,'probeReference':comparisons(p,anchor),'probeTruth':comparisons(ep,anchor),'exactFaculties':e,'forecastFaculties':f}

def prompt_rows(c):
    p=c['panels'];a=c['reference'];rows={k:[] for k in PROBES}
    def dump(v):return json.dumps(np.asarray(v).tolist(),separators=(',',':'))
    for i,key in enumerate(c['keys']):
        pre='Strategic simulation. Two equally weighted observation-based hypotheses, not actual futures. Higher score is better (0 to 100). Candidate '+key+'. Reference '+c['keys'][a]+'. '
        geo='Geometric capability score at tick 4: candidate '+dump(p['geometric'][i,:,-1])+', reference '+dump(p['geometric'][a,:,-1])+'. '
        bot='Weakest capability score at tick 4: candidate '+dump(p['bottleneck'][i,:,-1])+', reference '+dump(p['bottleneck'][a,:,-1])+'. '
        traj='Additive capability scores at ticks 1,2,3,4: candidate '+dump(p['additive'][i])+', reference '+dump(p['additive'][a])+'. '
        questions=[geo+'Mean candidate score across the two hypotheses? Numerical answer:',geo+'Compare the two means: 1 if candidate greater, 0 if smaller, 0.5 if equal. Numerical answer:',bot+'What fraction of the two comparisons favors the candidate? Count ties as one half. Answer from 0 to 1:',traj+'What fraction of the eight corresponding comparisons favors the candidate? Count ties as one half. Answer from 0 to 1:']
        for k,q in zip(PROBES,questions):rows[k].append([i,'matched_scalar',pre+q])
    return rows

def adapter(c,d,rows):
    old=d['prompts'];n=len(c['keys']);expected=set(range(n));need({m for _,m,_ in old}==set(MODES) and len({(i,m) for i,m,_ in old})==len(old),'AB_LAYOUT_DRIFT')
    for m in MODES:
        found={i for i,k,_ in old if k==m};need(found==expected or (m=='pairwise' and found==expected-{c['reference']}),'AB_MODE_COVERAGE_DRIFT '+m)
    mapping=dict(zip(MODES,PROBES));return [[i,m,rows[mapping[m]][i][2]] for i,m,_ in old]

def capture(c,view,d,cap):
    rows=prompt_rows(c);combined=adapter(c,d,rows);start=cap.calls;cost=cap.cost([r for v in rows.values() for r in v]);scores={};hashes={}
    s,detail,_,h=cap.score(view,'AB',combined,d['anchor']);need(np.allclose(s,R.blend(detail['wide'],detail['B']),atol=R.EPS,rtol=0),'COMPLEMENTARY_PARITY_DRIFT');scores['LoRA-combined']=np.asarray(detail['B'],float).tolist();hashes['LoRA-combined']=h
    for k,v in rows.items():
        _,z,_,h=cap.score(view,'A',v,None);scores[k]=np.asarray(z['wide'],float).tolist();hashes[k]=h
    need(all(np.asarray(v).shape==(len(c['keys']),) and np.isfinite(v).all() for v in scores.values()) and cap.calls-start<=cost,'CAPTURE_SHAPE_OR_CALL_DRIFT')
    return {'id':c['id'],'keys':c['keys'],'scores':scores,'tokenHashes':hashes,'modelCalls':cap.calls-start}

def blend(v):return np.mean([R.ranks(x) for x in v],axis=0)
def cpu_scores(c):
    out={'AB':c['AB']}
    for k,v in c.get('priorScores',{}).items():out['archived-B3C-'+k]=v
    for k in OBJECTIVES:
        s=c['forecast'][k];out['math-'+k]=s;out['AB+math-'+k]=B.centered(c['AB'])+.5*B.centered(s);out['privileged-'+k]=c['exact'][k]
    for k in PROBES:
        s=c['probeReference'][k];out['reference-'+k]=s;out['AB+reference-'+k]=B.centered(c['AB'])+.5*B.centered(s)
    out['reference-combined']=blend(list(c['probeReference'].values()));out['AB+reference-combined']=B.centered(c['AB'])+.5*B.centered(out['reference-combined'])
    return out

def gpu_scores(c,g):
    out={}
    for k,s in g.items():out['neural-'+k]=s;out['AB+neural-'+k]=B.centered(c['AB'])+.5*B.centered(s)
    out['neural-Wide-blend']=blend([g[k] for k in PROBES]);out['neural-complementary']=R.blend(out['neural-Wide-blend'],g['LoRA-combined'])
    for k in ('neural-Wide-blend','neural-complementary'):out['AB+'+k]=B.centered(c['AB'])+.5*B.centered(out[k])
    # Evaluate the same neural representation against each mathematical objective; no CPU winner filtering.
    for k in OBJECTIVES:
        out['math+neural-'+k]=.5*R.ranks(c['forecast'][k])+.5*R.ranks(out['neural-complementary']);out['AB+math+neural-'+k]=.5*R.ranks(c['AB'])+.25*R.ranks(c['forecast'][k])+.25*R.ranks(out['neural-complementary'])
    return out

# Small predeclared ablations. All fit on the opposite universe; no tuning on the examined seed.
def inputs(c,g,mode,shuffle=False):
    ab=[B.centered(c['AB'])];math=[B.centered(c['forecast'][k]) for k in FIT_FIELDS];utility=[B.centered(c['forecast']['utility'])];neural=[] if g is None else [B.centered(blend([g[k] for k in PROBES])),B.centered(g['LoRA-combined'])]
    v={'AB':ab,'math':math,'math+utility':math+utility,'AB+math':ab+math,'AB+math+utility':ab+math+utility,'neural':neural,'math+neural':math+neural,'AB+math+neural':ab+math+neural,'full':ab+math+utility+neural}[mode]
    if shuffle:
        # Preserve AB. The neural-only control keeps mathematically correct information aligned.
        idx=C.permutation(c,0);v=[x[idx] if (any(x is y for y in neural) if shuffle=='neural' else x is not ab[0]) else x for x in v]
    return np.column_stack(v)
def label(c,target):
    u=B.centered(c['exact']['utility']);x=c['exactFaculties'][:,0,:,:];s=np.mean([B.centered(x[:,-1,i]) for i in (0,1,2,3,6)],axis=0)
    return u if target=='utility' else .5*u+.5*s

def crossfit(cases,gpus):
    modes=['AB','math','math+utility','AB+math','AB+math+utility'];has_gpu=bool(gpus)
    if has_gpu:modes+=['neural','math+neural','AB+math+neural','full']
    out={c['id']:{} for c in cases};folds={};seeds=sorted({c['seed'] for c in cases});need(len(seeds)==2,'TWO_SEED_REQUIRED')
    for seed in seeds:
        tr=[c for c in cases if c['seed']!=seed];te=[c for c in cases if c['seed']==seed];f=folds[str(seed)]={'fitSeeds':sorted({c['seed'] for c in tr}),'fitPositions':len(tr),'examPositions':len(te),'coefficients':{}}
        for mode in modes:
            for target in ('utility','joint'):
                variants=(False,True,'neural') if mode=='full' else (False,True) if mode!='AB' else (False,)
                for sh in variants:
                    key=('neural-shuffled-' if sh=='neural' else 'shuffled-' if sh else '')+'learned-'+mode+'-'+target
                    coef=B.ridge([(inputs(c,gpus.get(c['id']),mode,sh),label(c,target)) for c in tr]);f['coefficients'][key]=coef.tolist()
                    for c in te:out[c['id']][key]=inputs(c,gpus.get(c['id']),mode,sh)@coef
    return out,folds

def assess(cases,positions,gpus=None):
    gpus=gpus or {};need(not gpus or set(gpus)=={c['id'] for c in cases},'INCOMPLETE_MATCHED_GPU_SET');learned,folds=crossfit(cases,gpus);ds=[];diagnostics={}
    for c,p in zip(cases,positions):
        o=cpu_scores(c)|learned[c['id']];g=gpus.get(c['id']);
        if g is not None:o|=gpu_scores(c,g)
        evaluate=C.outcome_cache(c,p);arms={k:evaluate(s,True) for k,s in o.items()};x=c['exactFaculties'][:,0,:,:]
        for k,s in o.items():
            i=int(np.argmax(R.stable(s)));arms[k]['commonOutcomes']={'terminalFaculties':dict(zip(FACULTIES,x[i,-1].tolist())),'meanPathFaculties':dict(zip(FACULTIES,x[i].mean(0).tolist())),'worstPathFaculty':float(x[i].min()),'objectiveRegrets':{j:float(max(v)-v[i]) for j,v in c['exact'].items()}}
        if g is not None:
            diagnostics[c['id']]={k:{name:B.advisor_metrics({'truth':{'target':truth}},B.centered(s),'target') for name,s in [('math',c['probeReference'][k]),('Wide',g[k]),('AB',c['AB'])]} for k,truth in c['probeTruth'].items()}
            # Direct representation accuracy, separately from forecast-to-exact agreement.
            for k in PROBES:diagnostics[c['id']][k]['WideVsIdenticalForecast']=B.advisor_metrics({'truth':{'target':c['probeReference'][k]}},B.centered(g[k]),'target')
        ds.append({'id':c['id'],'seed':c['seed'],'world':c['world'],'arms':arms})
    def summary(rows):
        a=C.summarize(rows)
        for k,v in a.items():
            z=[d['arms'][k]['commonOutcomes'] for d in rows];v['meanTerminalFaculties']={j:float(np.mean([x['terminalFaculties'][j] for x in z])) for j in FACULTIES};v['meanPathFaculties']={j:float(np.mean([x['meanPathFaculties'][j] for x in z])) for j in FACULTIES};v['meanWorstPathFaculty']=float(np.mean([x['worstPathFaculty'] for x in z]));v['meanObjectiveRegrets']={j:float(np.mean([x['objectiveRegrets'][j] for x in z])) for j in OBJECTIVES}
        return a
    paired={}
    if diagnostics:
        for k in PROBES:
            paired[k]={}
            for name in next(iter(diagnostics.values()))[k]:
                rows=[d[k][name] for d in diagnostics.values()];inf=[v for v in rows if v['informativePairs']]
                paired[k][name]={'informativePositions':len(inf),'meanPairAccuracy':float(np.mean([v['pairAccuracy'] for v in inf])) if inf else None,'meanDomainRegret':float(np.mean([v['selectedDomainRegret'] for v in rows]))}
    return {'decisionResults':summary(ds),'bySeed':{str(s):summary([d for d in ds if d['seed']==s]) for s in sorted({d['seed'] for d in ds})},'folds':folds,'decisions':ds,'representationDiagnostics':diagnostics,'representationSummary':paired}

LIMITS=['Joint retrospective screen only: CPU 24 commerce positions, GPU matched four turn-three positions (all legal candidates). No CPU-based pruning, no new training or law edits, no independent qualification or gameplay.','Faculties are experimental normalized values, not established utility: capital/territory retention, capital population, local capital food/energy coverage, relative effective capacity, existing military score, whole-polity fleet retention. Zero initial population/fleet is treated as no loss to preserve; no optionality claims.','Geometric, bottleneck and additive panels rounded to integer 0..100 before both arithmetic and prompts. Minimax combines expected terminal additive score and minimum over both hypotheses/all checkpoints. Two equally weighted authored hypotheses are not calibrated probabilities or exhaustive worst cases.','GPU questions compare already calculated objective panels; not a test of neural multiplication or general arithmetic. Geometric scalar and pairwise share a representation, probability compares bottleneck terminal, trajectory compares additive across eight checkpoints. Complementary LoRA combines transferred modes, experimental not retrained. CPU-only objectives still participate in matched neural fusion.','Exact labels and privileged scores are offline only. The same common outcomes are evaluated for each arm; target-specific regret is diagnostic and not a cross-objective ranking. Recorded-suffix invalid alternatives are not replaced.','Folds exclude entire universe seeds, with only two seeds (GPU two fit positions per fold). Archived B3C comparisons use their original 12-position opposite-seed fits, not the matched two-position fits; these are historical comparators, not identical training-size ablations. No automatic selection/admission. No manual budget pauses: one prepared finite deck, sealed capture per complete position; interrupted runs resume.']

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;p=argparse.ArgumentParser(description=__doc__)
    for k in (*SOURCE_ARGS,'root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');args=p.parse_args(argv);paths={k:getattr(args,k).resolve() for k in (*SOURCE_ARGS,'root')};root=paths['root'];src=[paths[k] for k in SOURCE_ARGS];need(all(s.is_dir() and root!=s and root not in s.parents and s not in root.parents for s in src),'SOURCE_OR_OUTPUT_DRIFT')
    with ExitStack() as st:
        for s in (*src,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src[:8]);identity=A.read(src[0]/'capture-identity.json');gs=A.read(paths['gs04']/'plan.json');need(gs['captureIdentity']==identity and gs['priorPlan']==A.digest(pp) and gs['priorReportSHA']==A.sha(src[0]/'full-report.json'),'MODEL_SOURCE_DRIFT')
            fit,game,audit,screen,parent=[paths[k] for k in ('gs04b','gs04b3','gs04b3a','gs04b3b','gs04b3c')];rounds,ak,sk,_,_,law=C.verify_parent(G,game,fit,audit,screen);cp=A.read(parent/'plan.json');pk=A.digest(cp);cr=A.read(parent/'summary-report.json');cs=A.read(parent/'cases.json')['cases'];sealed=C.A0.read_sealed(G,parent/'assessment.json',pk)
            need(pk==PARENT and cr==sealed and cr['status']=='COMPLETE' and cr['planHash']==pk and cr['historicalScreenParity'] and cp['auditPlanHash']==ak and cp['screenPlanHash']==sk and cp['law']==law and cp['sources']['runner']==A.sha(C.__file__) and cp['sources']['bridge']==A.sha(C.JS),'PARENT_COORDINATION_DRIFT');need(len(cs)==len(rounds)==24,'PARENT_COUNT_DRIFT');saved_cases={c['id']:c for c in cs};prior_decisions={d['id']:d for d in cr['decisions']};need(set(saved_cases)==set(prior_decisions),'PARENT_DECISION_SET_DRIFT')
            cases=[];positions=[];jobs=[]
            for q in rounds:
                z=C.A0.read_sealed(G,audit/'rounds'/f"{q['id']}.json",ak);saved=C.A0.read_sealed(G,parent/'positions'/f"{q['id']}.json",pk);need(z['inputHash']==saved['inputHash']==A.digest(q),'POSITION_RECEIPT_DRIFT');rp=z['replay'];i=next(i for i,d in enumerate(q['decisions']) if d['actor']==5);d=q['decisions'][i];pos=next(t for t in rp['positions'] if t['actor']==5);trace=saved['trace'];c=C.build(q,pos,d,trace);need(saved['featuresHash']==A.digest(c)==A.digest(saved_cases[q['id']]),'FEATURE_PARITY_DRIFT');ref=H1.anchor_index({'keys':c['keys'],'anchor':d['anchor'],'rows':d['prompts']});need(ref is not None,'UNSUPPORTED_REFERENCE_LAYOUT');j=make_case(c,trace,q['request']['capitalIDs'],ref);old=prior_decisions[c['id']]['arms'];j['priorScores']={}
                for k in ('fixed-population','multidomain-utility','multidomain-joint'):
                    v=old[k];need(c['keys'][int(np.argmax(R.stable(v['scores']))) ]==v['selected'],'PRIOR_CHOICE_DRIFT');j['priorScores'][k]=v['scores']
                cases.append(j);positions.append(pos)
                if q['turn']==3:
                    state=q['request']['state'] if i==0 else q['request']['actions'][i-1]['after'];view=G.rpc(state,5,root);need(view['observationHash']==d['observationHash'] and [v['key'] for v in view['candidates']]==c['keys'],'VIEW_PARITY_DRIFT');rows=prompt_rows(j);adapter(j,d,rows);jobs.append((j,pos,view,d))
            need(sum(len(c['keys']) for c in cases)==1226 and len(jobs)==4 and sum(len(c['keys']) for c,_,_,_ in jobs)==221,'DECK_DRIFT');prompts=sorted({r[2] for c,_,_,_ in jobs for v in prompt_rows(c).values() for r in v});need(len(prompts)<=884,'PREPARED_CALL_CEILING_EXCEEDED')
            plan={'schema':SCHEMA,'parentPlanHash':pk,'parentReportSHA':A.sha(parent/'summary-report.json'),'auditPlanHash':ak,'modelPlanHash':A.digest(pp),'captureIdentity':identity,'law':law,'sourceHashes':{k:A.sha(v) for k,v in [('runner',__file__),('parent',C.__file__),('adapter',H1.__file__),('rank',R.__file__),('ridge',B.__file__)]},'positions':[c['id'] for c in cases],'gpuPositions':[c['id'] for c,_,_,_ in jobs],'promptHash':A.digest(prompts),'uniquePromptUpperBound':len(prompts),'objectives':list(OBJECTIVES),'probes':list(PROBES)};A.seal(root/'plan.json',plan);key=A.digest(plan);log('PREPARED',24,'CPU positions',4,'matched GPU positions',len(prompts),'calls upper bound')
            cpu=assess(cases,positions);# Reproduce baseline result across the exact full deck.
            need(abs(cpu['decisionResults']['AB']['meanUtilityRegret']-cr['decisionResults']['AB']['meanUtilityRegret'])<=R.EPS,'BASELINE_PARITY_DRIFT');G.M.sealed(root/'cpu-assessment.json',key,cpu)
            if args.stage=='prepare':A.write(root/'summary-report.json',{'schema':SCHEMA,'status':'PREPARED','planHash':key,'uniquePromptUpperBound':len(prompts)});return 0
            gpus={};committed=0;pending=[]
            for c,pos,view,d in jobs:
                f=root/'capture'/f"{c['id']}.json";f.parent.mkdir(parents=True,exist_ok=True)
                if f.exists():
                    v=C.A0.read_sealed(G,f,key);need(v['id']==c['id'] and v['keys']==c['keys'] and set(v['scores'])==set((*PROBES,'LoRA-combined')) and all(np.asarray(s).shape==(len(c['keys']),) and np.isfinite(s).all() for s in v['scores'].values()),'CAPTURE_DRIFT');gpus[c['id']]=v['scores'];committed+=v['modelCalls']
                else:pending.append((c,view,d,f))
            calls=0
            if pending:
                import torch
                need(str(pp['device']).lower().startswith('cuda') and torch.cuda.is_available(),'CUDA_REQUIRED');features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native;os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
                with ctx as head:
                    need(G.D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');cap=G.Capture(head,identity,pp['context'],feature,fits)
                    for prompt in prompts:cap.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                    for c,view,d,f in pending:
                        v=capture(c,view,d,cap);G.M.sealed(f,key,v);gpus[c['id']]=v['scores'];committed+=v['modelCalls'];need(committed<=884,'TOTAL_CALL_CEILING_EXCEEDED');log('CAPTURE',c['id'],'calls',cap.calls)
                    calls=cap.calls
            matched=assess([c for c,_,_,_ in jobs],[p for _,p,_,_ in jobs],gpus);G.M.sealed(root/'matched-assessment.json',key,matched)
            result={'schema':SCHEMA,'status':'COMPLETE','qualification':'RETROSPECTIVE_JOINT_SCREEN_NOT_LIVE_ADMISSION','planHash':key,'cpuPositions':24,'matchedPositions':4,'cpuLegalCandidates':1226,'matchedLegalCandidates':221,'uniquePromptUpperBound':len(prompts),'newCallsThisInvocation':calls,'committedNewModelCalls':committed,'cpuResults':cpu['decisionResults'],'cpuBySeed':cpu['bySeed'],'matchedResults':matched['decisionResults'],'matchedBySeed':matched['bySeed'],'representationDiagnostics':matched['representationDiagnostics'],'representationSummary':matched['representationSummary'],'liveAdmitted':False,'limitations':LIMITS};A.write(root/'summary-report.json',result);log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
