"""GS04B3D1: repair uninformative examinations before frozen inference."""
from __future__ import annotations
import argparse,json,os,traceback,itertools
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04b3d as D
C,H1,B,R,need=D.C,D.H1,D.B,D.R,D.need
SCHEMA='nanojev.gs04b3d1.informative-representation-repair.v1'
PARENT=D.PARENT
PREVIOUS='b9c69297ac5e47aeb35033b9dd824b1f62862d38107c0c298f89c9c7bf302c4e'
PROBES=D.PROBES
OBJECTIVES=D.OBJECTIVES
SOURCE_ARGS=(*D.SOURCE_ARGS,'gs04b3d')
EPSILON=.05
PRECISION=1000
MIN_PAIR_FRACTION=.10
MAX_CALLS=884
TRAJECTORY='additive-trajectory'

def log(*a):print('GS04B3D1',*a,flush=True)

def repaired_panels(x):
    """Monotone shifted geometric mean and weakest-first weighted mean.
    Both are bounded [0,1], zero iff every faculty is zero, one iff all are one.
    Their scores represent capability composition, not probabilities of survival.
    """
    x=np.asarray(x,float);need(x.ndim==4 and x.shape[-1]==len(D.FACULTIES) and np.isfinite(x).all() and np.min(x)>=0 and np.max(x)<=1,'INVALID_FACULTIES')
    geo=np.exp(np.log(x+EPSILON).mean(-1))-EPSILON
    w=2.**(-np.arange(x.shape[-1]));w/=w.sum()
    weak=np.sum(np.sort(x,axis=-1)*w,axis=-1)
    return {k:np.rint(np.clip(v,0,1)*PRECISION).astype(int) for k,v in [('geometric',geo),('bottleneck',weak)]}

def repaired_reference(p,anchor):
    g,b=p['geometric'],p['bottleneck']
    return {'geometric-scalar':g.mean((1,2)), 'geometric-pairwise':C.M.sign(g-g[anchor]).mean((1,2)), 'bottleneck-probability':C.M.sign(b-b[anchor]).mean((1,2))}

def make_case(c,t,ids,anchor):
    j=D.make_case(c,t,ids,anchor)
    j['originalForecast']={k:v.copy() for k,v in j['forecast'].items()}
    j['originalReference']={k:v.copy() for k,v in j['probeReference'].items()}
    j['originalTruth']={k:v.copy() for k,v in j['probeTruth'].items()}
    j['repairPanels']=repaired_panels(j['forecastFaculties']);j['repairExactPanels']=repaired_panels(j['exactFaculties'])
    for field,panels,ref in [('forecast','repairPanels','probeReference'),('exact','repairExactPanels','probeTruth')]:
        j[ref].update(repaired_reference(j[panels],anchor))
        for k,v in j[panels].items():j[field][k]=v.mean((1,2))*100/PRECISION
    return j

def prompt_rows(c):
    # Preserve the exact original additive trajectory prompt. For repaired probes,
    # omit action identity: the mathematical answer depends only on the panels.
    old=D.prompt_rows(c);rows={k:[] for k in PROBES};rows[TRAJECTORY]=old[TRAJECTORY];a=c['reference'];p=c['repairPanels']
    def dump(x):return json.dumps(np.asarray(x).tolist(),separators=(',',':'))
    for i in range(len(c['keys'])):
        pre='Strategic simulation. Two equally weighted observation-based hypotheses. Each row gives four successive ticks; integer capability scores from 0 to 1000, higher is better. These are conditional projections, not actual futures. '
        g='Geometric capability panels: candidate '+dump(p['geometric'][i])+'. '
        b='Weakest-first capability panels: candidate '+dump(p['bottleneck'][i])+'. '
        qs={ 'geometric-scalar':g+'What is the mean of the eight candidate scores? Numerical answer:',
             'geometric-pairwise':g+'Reference '+dump(p['geometric'][a])+'. What fraction of the eight corresponding comparisons favors the candidate? Count ties as one half. Answer from 0 to 1:',
             'bottleneck-probability':b+'Reference '+dump(p['bottleneck'][a])+'. What fraction of the eight corresponding comparisons favors the candidate? Count ties as one half. Answer from 0 to 1:'}
        for k,q in qs.items():rows[k].append([i,'matched_scalar',pre+q])
    return rows

def discrimination(v,anchor):
    v=np.asarray(v,float);need(v.ndim==1 and len(v)>1 and np.isfinite(v).all(),'INVALID_REFERENCE')
    n=len(v);i,j=np.triu_indices(n,1);count=int(np.count_nonzero(np.abs(v[i]-v[j])>R.EPS));fraction=count/len(i)
    non=np.delete(v,anchor); # Reject reference-only differences and rank saturation.
    spread=float(np.ptp(non));unique=len(np.unique(v));ok=fraction>=MIN_PAIR_FRACTION and spread>R.EPS
    return {'candidates':n,'distinctValues':unique,'informativePairs':count,'totalPairs':len(i),'informativeFraction':fraction,'nonReferenceRange':spread,'pass':bool(ok)}

def preflight(c):
    a=c['reference'];old={k:discrimination(v,a) for k,v in c['originalReference'].items()};new={k:discrimination(v,a) for k,v in c['probeReference'].items()};x=c['forecastFaculties'];z=x[:,:,-1,:]==0
    return {'id':c['id'],'seed':c['seed'],'world':c['world'],'old':old,'repaired':new,'allPass':all(v['pass'] for v in new.values()),'terminalZeroFractionByFaculty':dict(zip(D.FACULTIES,z.mean((0,1)).tolist())),'terminalAnyZeroFraction':float(z.any(-1).mean()),'oldTerminalGeometricZeroFraction':float((c['panels']['geometric'][:,:,-1]==0).mean()),'oldTerminalBottleneckZeroFraction':float((c['panels']['bottleneck'][:,:,-1]==0).mean())}

def strings(c):return {r[2] for v in prompt_rows(c).values() for r in v}

def select_jobs(cases,diagnostics,previous_ids):
    """Exactly two complete positions per seed; prefer original positions, then
    high minimum reference discrimination. Selection uses forecasts only.
    Search all eligible pairs per seed under a conservative per-position prompt ceiling.
    """
    ds={d['id']:d for d in diagnostics};need(len(ds)==len(cases),'PREFLIGHT_ID_DRIFT');seeds=sorted({c['seed'] for c in cases});need(len(seeds)==2,'TWO_SEED_REQUIRED')
    eligible=[c for c in cases if ds[c['id']]['allPass']];ss={c['id']:strings(c) for c in eligible};groups=[[c for c in eligible if c['seed']==s] for s in seeds];best=None;choice=[];cost=0
    for left,right in itertools.product(*(itertools.combinations(g,2) for g in groups)):
        q=sorted((*left,*right),key=lambda c:c['id']);ids=[c['id'] for c in q];n=sum(len(ss[i]) for i in ids) # safe across resumed per-position captures
        if n>MAX_CALLS:continue
        quality=sum(min(v['informativeFraction'] for v in ds[i]['repaired'].values()) for i in ids);score=(sum(i in previous_ids for i in ids),quality,-n)
        if best is None or score>best:best=score;choice=ids;cost=n
    return choice,cost

def capture(c,view,d,cap):
    need(preflight(c)['allPass'],'NONINFORMATIVE_GPU_POSITION');rows=prompt_rows(c);combined=D.adapter(c,d,rows);start=cap.calls;cost=cap.cost([r for v in rows.values() for r in v]);scores={};hashes={}
    s,detail,_,h=cap.score(view,'AB',combined,d['anchor']);need(np.allclose(s,R.blend(detail['wide'],detail['B']),atol=R.EPS,rtol=0),'COMPLEMENTARY_PARITY_DRIFT');scores['LoRA-combined']=np.asarray(detail['B'],float).tolist();hashes['LoRA-combined']=h
    for k,v in rows.items():
        _,z,_,h=cap.score(view,'A',v,None);scores[k]=np.asarray(z['wide'],float).tolist();hashes[k]=h
    need(all(np.asarray(v).shape==(len(c['keys']),) and np.isfinite(v).all() for v in scores.values()) and cap.calls-start<=cost,'CAPTURE_SHAPE_OR_CALL_DRIFT')
    return {'id':c['id'],'keys':c['keys'],'scores':scores,'tokenHashes':hashes,'modelCalls':cap.calls-start}

LIMITS=[*D.LIMITS[:2], 'Repaired geometric mean uses a fixed 0.05 shift then subtracts the shift; repaired bottleneck weights every sorted faculty by 2^-rank, with strongest weight on the weakest. Both use 0..1000 integer panels and full path means. Original additive trajectory and other objectives unchanged. The repair does not redefine game utility.', 'Comparative probes report fractions of eight paired checkpoints, not calibrated event probabilities. Original geometric and bottleneck scores remain archived controls. Matched selection uses only forecast discrimination, requires >=10% informative pairs and non-reference variation in every probe, prefers historical positions, and requires two positions per seed. No truth or neural scores select positions. If infeasible under the resume-safe ceiling of 884 calls, no GPU is used.', 'Two retrospective seeds, only two calibration positions per GPU fold. No admission, new training, optionality, game-law or gameplay changes. Old matched results are reported separately; overlap is explicit. New captures use unchanged frozen heads, and every selected position includes every legal candidate. Prior trajectory prompt retained; shared strings may reuse a single backbone feature.']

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
            prev=paths['gs04b3d'];vp=A.read(prev/'plan.json');vk=A.digest(vp);vr=A.read(prev/'summary-report.json');vm=C.A0.read_sealed(G,prev/'matched-assessment.json',vk);vc=C.A0.read_sealed(G,prev/'cpu-assessment.json',vk)
            need(vk==PREVIOUS and vr['planHash']==vk and vr['status']=='COMPLETE' and vp['parentPlanHash']==pk and vp['parentReportSHA']==A.sha(parent/'summary-report.json') and vp['sourceHashes']['runner']==A.sha(D.__file__) and vp['law']==law and vp['captureIdentity']==identity and vr['matchedResults']==vm['decisionResults'] and vr['cpuResults']==vc['decisionResults'] and vr['representationSummary']==vm['representationSummary'],'PREVIOUS_BAKEOFF_DRIFT')
            previous_ids=set(vp['gpuPositions']);old_matched={d['id']:d for d in vm['decisions']};need(set(old_matched)==previous_ids,'PREVIOUS_MATCHED_SET_DRIFT')
            cases=[];positions=[];jobs=[];meta={} 
            for q in rounds:
                z=C.A0.read_sealed(G,audit/'rounds'/f"{q['id']}.json",ak);saved=C.A0.read_sealed(G,parent/'positions'/f"{q['id']}.json",pk);need(z['inputHash']==saved['inputHash']==A.digest(q),'POSITION_RECEIPT_DRIFT');rp=z['replay'];i=next(i for i,d in enumerate(q['decisions']) if d['actor']==5);d=q['decisions'][i];pos=next(t for t in rp['positions'] if t['actor']==5);trace=saved['trace'];c=C.build(q,pos,d,trace);need(saved['featuresHash']==A.digest(c)==A.digest(saved_cases[q['id']]),'FEATURE_PARITY_DRIFT');ref=H1.anchor_index({'keys':c['keys'],'anchor':d['anchor'],'rows':d['prompts']});need(ref is not None,'UNSUPPORTED_REFERENCE_LAYOUT');j=make_case(c,trace,q['request']['capitalIDs'],ref);old=prior_decisions[c['id']]['arms'];j['priorScores']={}
                for k in ('fixed-population','multidomain-utility','multidomain-joint'):
                    v=old[k];need(c['keys'][int(np.argmax(R.stable(v['scores']))) ]==v['selected'],'PRIOR_CHOICE_DRIFT');j['priorScores'][k]=v['scores']
                j['priorScores'].update({'original-math-geometric':j['originalForecast']['geometric'],'original-math-bottleneck':j['originalForecast']['bottleneck']})
                cases.append(j);positions.append(pos);meta[j['id']]=(q,i,d,pos)
            need(len(cases)==24 and sum(len(c['keys']) for c in cases)==1226,'DECK_DRIFT')
            diagnostics=[preflight(c) for c in cases];selected,budget=select_jobs(cases,diagnostics,previous_ids)
            for j in cases:
                if j['id'] not in selected:continue
                q,i,d,pos=meta[j['id']];state=q['request']['state'] if i==0 else q['request']['actions'][i-1]['after'];view=G.rpc(state,5,root);need(view['observationHash']==d['observationHash'] and [v['key'] for v in view['candidates']]==j['keys'],'VIEW_PARITY_DRIFT');D.adapter(j,d,prompt_rows(j));jobs.append((j,pos,view,d))
            prompts=sorted(set().union(*(strings(c) for c,_,_,_ in jobs))) if jobs else [];need(len(prompts)<=budget==sum(len(strings(c)) for c,_,_,_ in jobs) and budget<=MAX_CALLS,'PREPARED_CALL_CEILING_EXCEEDED')
            plan={'schema':SCHEMA,'parentPlanHash':pk,'previousPlanHash':vk,'previousReportSHA':A.sha(prev/'summary-report.json'),'preflight':diagnostics,'repairParameters':{'epsilon':EPSILON,'precision':PRECISION,'minimumPairFraction':MIN_PAIR_FRACTION,'maxCalls':MAX_CALLS},'parentReportSHA':A.sha(parent/'summary-report.json'),'auditPlanHash':ak,'modelPlanHash':A.digest(pp),'captureIdentity':identity,'law':law,'sourceHashes':{k:A.sha(v) for k,v in [('runner',__file__),('previousRunner',D.__file__),('parent',C.__file__),('adapter',H1.__file__),('rank',R.__file__),('ridge',B.__file__)]},'positions':[c['id'] for c in cases],'gpuPositions':[c['id'] for c,_,_,_ in jobs],'promptHash':A.digest(prompts),'uniquePromptUpperBound':len(prompts),'committedCallUpperBound':budget,'objectives':list(OBJECTIVES),'probes':list(PROBES)};A.seal(root/'plan.json',plan);key=A.digest(plan);log('PREPARED',24,'CPU positions',len(jobs),'matched GPU positions',len(prompts),'unique prompts;',budget,'resume-safe call ceiling')
            cpu=D.assess(cases,positions);# Reproduce baseline result across the exact full deck.
            need(abs(cpu['decisionResults']['AB']['meanUtilityRegret']-cr['decisionResults']['AB']['meanUtilityRegret'])<=R.EPS,'BASELINE_PARITY_DRIFT');G.M.sealed(root/'cpu-assessment.json',key,cpu)
            report_base={'schema':SCHEMA,'planHash':key,'cpuPositions':24,'cpuLegalCandidates':1226,'matchedPositions':len(jobs),'matchedLegalCandidates':sum(len(c['keys']) for c,_,_,_ in jobs),'uniquePromptUpperBound':len(prompts),'committedCallUpperBound':budget,'preflight':diagnostics,'selectedPositions':selected,'historicalOverlap':sorted(set(selected)&previous_ids),'historicalMatchedResults':vr['matchedResults'],'historicalOverlapResults':C.summarize([old_matched[i] for i in selected if i in old_matched]) if set(selected)&previous_ids else {},'historicalRepresentationSummary':vr['representationSummary'],'cpuResults':cpu['decisionResults'],'cpuBySeed':cpu['bySeed'],'liveAdmitted':False,'limitations':LIMITS}
            if not jobs:
                A.write(root/'summary-report.json',{**report_base,'status':'BLOCKED_NONINFORMATIVE_EXAM','newCallsThisInvocation':0,'committedNewModelCalls':0});log('BLOCKED: no four-position informative deck within ceiling');return 2
            if args.stage=='prepare':A.write(root/'summary-report.json',{**report_base,'status':'PREPARED','newCallsThisInvocation':0});return 0
            gpus={};committed=0;pending=[]
            for c,pos,view,d in jobs:
                f=root/'capture'/f"{c['id']}.json";f.parent.mkdir(parents=True,exist_ok=True)
                if f.exists():
                    v=C.A0.read_sealed(G,f,key);need(v['id']==c['id'] and v['keys']==c['keys'] and set(v['scores'])==set((*PROBES,'LoRA-combined')) and all(np.asarray(s).shape==(len(c['keys']),) and np.isfinite(s).all() for s in v['scores'].values()),'CAPTURE_DRIFT');need(isinstance(v['modelCalls'],int) and 0<=v['modelCalls']<=len(strings(c)),'CAPTURE_CALL_DRIFT');gpus[c['id']]=v['scores'];committed+=v['modelCalls']
                else:pending.append((c,view,d,f))
            need(committed+sum(len(strings(c)) for c,_,_,_ in pending)<=budget,'RESUME_CALL_CEILING_EXCEEDED')
            calls=0
            if pending:
                import torch
                need(str(pp['device']).lower().startswith('cuda') and torch.cuda.is_available(),'CUDA_REQUIRED');features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native;os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
                with ctx as head:
                    need(G.D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');cap=G.Capture(head,identity,pp['context'],feature,fits)
                    for prompt in prompts:cap.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                    for c,view,d,f in pending:
                        v=capture(c,view,d,cap);G.M.sealed(f,key,v);gpus[c['id']]=v['scores'];committed+=v['modelCalls'];need(committed<=budget,'TOTAL_CALL_CEILING_EXCEEDED');log('CAPTURE',c['id'],'calls',cap.calls)
                    calls=cap.calls
            matched=D.assess([c for c,_,_,_ in jobs],[p for _,p,_,_ in jobs],gpus);overlap=[d for d in matched['decisions'] if d['id'] in previous_ids];G.M.sealed(root/'matched-assessment.json',key,matched)
            result={**report_base,'status':'COMPLETE','qualification':'RETROSPECTIVE_REPAIRED_SCREEN_NOT_LIVE_ADMISSION','newCallsThisInvocation':calls,'committedNewModelCalls':committed,'matchedResults':matched['decisionResults'],'newOverlapResults':C.summarize(overlap) if overlap else {},'matchedBySeed':matched['bySeed'],'representationDiagnostics':matched['representationDiagnostics'],'representationSummary':matched['representationSummary']};A.write(root/'summary-report.json',result);log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
