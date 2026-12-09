"""GS04B3D2: generic geometric composition of sealed mathematical and neural scores.
CPU-only, retrospective development plus synthetic mathematical transfer.
"""
from __future__ import annotations
import argparse, traceback
from contextlib import ExitStack
from pathlib import Path
import numpy as np
from tools import strategic_composition as S
from tools import strategic_composition_transfer as T

SCHEMA='nanojev.gs04b3d2.geometric-strategic-composition.v1'
REPAIR_PLAN='31594a90807bdca271b8d10a41663677becfd04f9af71fae73f065214add1441'
SOURCE_ARGS=('gs04b','gs04b3','gs04b3a','gs04b3b','gs04b3c','gs04b3d1')
SHUFFLES=32
MATH_MODES=('math','geometry')
CPU_MODES=(*MATH_MODES,'AB+math')
MATCHED_MODES=(*CPU_MODES,'math+Wide','math+complementary','AB+math+Wide','full')
LIMITS=[
 'Retrospective development only: 24 commerce positions in two universe seeds, four correlated campaigns. Matched neural comparison uses four positions (221 legal candidates) and only two fit positions per fold. All legal candidates retained; no new model calls, no backbone training, no changes to laws, no live admission.',
 'The general coordinator consumes anonymous normalized faculties, utility vectors and optional neural scores. Space Captain adapter retains the seven historical faculties, their normalization and the game utility; those meanings remain domain-specific. Utility is externally supplied and not inferred to be universally correct.',
 'Shifted geometric and weakest-first panels use the D1 shift .05, 0..1000 rounding and rank weights. Additive trajectory and minimax use unrounded anonymous faculties; these are new generic variants, not identical to the old quantized additive scores. Mean/min over two authored hypotheses is not exhaustive minimax or calibrated probability.',
 'Both fit targets use equal-decision-weight rank ridge .1; utility target uses existing privileged utility, joint target averages utility rank and rank of mean anonymous realized path coverage. Joint target is an experimental choice, not a proven civilizational objective. No coefficients indexed by named resources or action types.',
 'Neural-only negative controls permute the cached Wide scalar and LoRA scores together at evaluation, preserving the mathematical information and fitted coefficients. These measure relevance of aligned neural scores, not a refitted shuffled training distribution. No neural transfer measured in synthetic environments.',
 'Invariance checks compare numerical scores under relabel-free faculty permutation, scenario and candidate permutation, scale-equivalent normalization and positive affine utility transformations (rank only). They do not assert invariance under changing the problem, adding/removing faculties, time reversal or changing neural prompt text. Game tie-breaking follows existing order; transfer ties are evaluated as a set.',
 'Transfer: two new synthetic laws, inventory depreciation and backlog accumulation; 36 positions across six deterministic seeds and 3/5/9 faculties. Generic math-only coefficients are fitted once on the 24 archived positions before transfer and used unchanged. All fixtures and metrics are predeclared; they are not independent real-world or fresh-game qualification. No synthetic fitting or neural fabrication.',
 'No automatic winner/admission. Compare common realized utility, population, resource coverage, fleet and recorded-suffix compatibility in Space Captain; transfer measures service coverage, worst coverage, unmet demand and utility. A favorable mean alone is not a release criterion.'
]

def log(*a):print('GS04B3D2',*a,flush=True)

def make_generic(j,capture=None):
    x=S.faculty_tensor(j['forecastFaculties']);e=S.faculty_tensor(j['exactFaculties']);n,h,t,_=x.shape
    S.need(e.shape==(n,1,t,x.shape[-1]),'EXACT_SHAPE_DRIFT')
    u=np.broadcast_to(S.vector(j['forecast']['utility'])[:,None],(n,h));s=S.features(x,u)
    for k in ('utility','geometric','bottleneck'):
        factor=1 if k=='utility' else 100
        S.need(np.allclose(s[k]*factor,j['forecast'][k],atol=S.EPS,rtol=0),'GENERIC_REFERENCE_DRIFT '+k)
    s['AB']=S.vector(j['AB']);S.need(len(s['AB'])==n,'AB_COUNT_DRIFT')
    if capture is not None:
        S.need(capture['id']==j['id'] and capture['keys']==j['keys'],'CAPTURE_CANDIDATE_DRIFT')
        for k,m in [('Wide','geometric-scalar'),('LoRA','LoRA-combined')]:
            s[k]=S.vector(capture['scores'][m]);S.need(len(s[k])==n,'CAPTURE_SCORE_COUNT_DRIFT')
    return {'id':j['id'],'seed':j['seed'],'world':j['world'],'keys':j['keys'],'scores':s,'labels':{'utility':S.vector(j['exact']['utility']),'sustainability':e.mean((1,2,3))},'invariance':S.invariance(x,u)}

def score_case(c,coefficients):return S.fixed(c['scores'])|S.predict(c['scores'],coefficients)

def crossfit(cases,modes):
    seeds=sorted({c['seed'] for c in cases});S.need(len(seeds)==2 and len({c['id'] for c in cases})==len(cases),'TWO_DISTINCT_SEED_GROUPS_REQUIRED');out={};folds={}
    for seed in seeds:
        tr=[c for c in cases if c['seed']!=seed];te=[c for c in cases if c['seed']==seed];coef=S.train(tr,modes)
        folds[str(seed)]={'fitSeeds':sorted({c['seed'] for c in tr}),'fitPositions':len(tr),'examPositions':len(te),'coefficients':{k:v.tolist() for k,v in coef.items()}}
        for c in te:out[c['id']]=score_case(c,coef)
    return out,folds

def shuffled_scores(c,coef):
    rng=np.random.default_rng(832026+c['seed']*31+sum(map(ord,c['id'])));s=c['scores'];n=len(c['keys']);rows=[]
    for _ in range(SHUFFLES):
        p=rng.permutation(n);v={**s,'Wide':s['Wide'][p],'LoRA':s['LoRA'][p]};r=score_case(dict(c,scores=v),coef)
        rows.append({k:x for k,x in r.items() if 'Wide' in k or 'complementary' in k or k.startswith('learned-full-')})
    return rows

def composition_checks(c,coef):
    s=c['scores'];n=len(c['keys']);p=np.random.default_rng(317).permutation(n);a=score_case(c,coef);b=score_case(dict(c,scores={k:v[p] for k,v in s.items()}),coef)
    return bool(all(np.allclose(a[k][p],b[k],atol=S.EPS,rtol=0) for k in a))

def assess(cases,evals,historical,summarize,modes):
    out,folds=crossfit(cases,modes);rows=[];shuffles=[]
    for c in cases:
        k=c['id'];evaluate=evals[k];coef={n:np.asarray(v,float) for n,v in folds[str(c['seed'])]['coefficients'].items()};scores=out[k];arms={n:evaluate(v,True) for n,v in scores.items()}
        for n,v in historical[k].items():arms['archived-D1-'+n]=v
        rows.append({'id':k,'seed':c['seed'],'world':c['world'],'arms':arms,'invariance':{**c['invariance'],'compositionCandidatePermutation':composition_checks(c,coef)}})
        if 'Wide' in c['scores']:
            for i,z in enumerate(shuffled_scores(c,coef)):
                shuffles.append({'id':k,'seed':c['seed'],'replicate':i,'arms':{n:evaluate(v,False) for n,v in z.items()}})
    return {'decisionResults':summarize(rows),'bySeed':{str(seed):summarize([r for r in rows if r['seed']==seed]) for seed in sorted({c['seed'] for c in cases})},'folds':folds,'decisions':rows,'allInvariancePass':all(all(r['invariance'].values()) for r in rows),'shuffledNeuralResults':summarize(shuffles) if shuffles else {},'shuffleReplicatesPerPosition':SHUFFLES if shuffles else 0,'shuffledNeuralDecisions':shuffles}

def validate_capture(z,j,E):
    S.need(z['id']==j['id'] and z['keys']==j['keys'] and set(z['scores'])==set((*E.PROBES,'LoRA-combined')),'CAPTURE_LAYOUT_DRIFT')
    S.need(all(S.vector(v).shape==(len(j['keys']),) for v in z['scores'].values()),'CAPTURE_SCORE_DRIFT')
    S.need(isinstance(z['modelCalls'],int) and 0<=z['modelCalls']<=len(E.strings(j)),'CAPTURE_CALL_DRIFT')

def verify_historical(j,gpu,old,D,R):
    expected=D.cpu_scores(j)
    if gpu is not None:expected|=D.gpu_scores(j,gpu['scores'])
    for k in ('AB','math-utility','math-geometric','math-bottleneck','math-trajectory','math-minimax',*(['neural-geometric-scalar','neural-LoRA-combined'] if gpu else [])):
        s=R.stable(expected[k]);a=old[k];S.need(j['keys'][int(np.argmax(s))]==a['selected'] and np.allclose(s,a['scores'],atol=R.EPS,rtol=0),'HISTORICAL_SCORE_DRIFT '+k)

def main(argv=None):
    from tools import nanojev_sc08b_gs04b3d1 as E
    from tools import nanojev_sc08b_gs04a as H
    D,C,R=E.D,E.C,E.R;G=H.G;A=G.A
    p=argparse.ArgumentParser(description=__doc__)
    for k in (*SOURCE_ARGS,'root'):p.add_argument('--'+k,type=Path,required=True)
    args=p.parse_args(argv);paths={k:getattr(args,k).resolve() for k in (*SOURCE_ARGS,'root')};root=paths['root'];sources=[paths[k] for k in SOURCE_ARGS]
    S.need(len(set(sources))==len(sources) and all(s.is_dir() and root!=s and root not in s.parents and s not in root.parents for s in sources),'SOURCE_OR_OUTPUT_DRIFT')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            fit,game,audit,screen,parent,repair=sources;rounds,ak,sk,_,_,law=C.verify_parent(G,game,fit,audit,screen)
            cp=A.read(parent/'plan.json');pk=A.digest(cp);cr=A.read(parent/'summary-report.json');saved_cases={c['id']:c for c in A.read(parent/'cases.json')['cases']};prior={d['id']:d for d in cr['decisions']}
            S.need(pk==D.PARENT and cr==C.A0.read_sealed(G,parent/'assessment.json',pk) and cr['status']=='COMPLETE' and cr['planHash']==pk and cr['historicalScreenParity'] and cp['auditPlanHash']==ak and cp['screenPlanHash']==sk and cp['law']==law and cp['sources']['runner']==A.sha(C.__file__) and cp['sources']['bridge']==A.sha(C.JS),'PARENT_COORDINATION_DRIFT')
            dp=A.read(repair/'plan.json');dk=A.digest(dp);dr=A.read(repair/'summary-report.json');da=C.A0.read_sealed(G,repair/'cpu-assessment.json',dk);dm=C.A0.read_sealed(G,repair/'matched-assessment.json',dk)
            S.need(dk==REPAIR_PLAN and dp['schema']==E.SCHEMA and dr['schema']==E.SCHEMA and dr['status']=='COMPLETE' and dr['planHash']==dk and not dr['liveAdmitted'] and dp['parentPlanHash']==pk and dp['parentReportSHA']==A.sha(parent/'summary-report.json') and dp['auditPlanHash']==ak and dp['previousPlanHash']==E.PREVIOUS and dp['law']==law,'REPAIR_PLAN_DRIFT')
            hashes={k:A.sha(v) for k,v in [('runner',E.__file__),('previousRunner',D.__file__),('parent',C.__file__),('adapter',D.H1.__file__),('rank',R.__file__),('ridge',D.B.__file__)]}
            S.need(dp['sourceHashes']==hashes and dr['cpuResults']==da['decisionResults'] and dr['matchedResults']==dm['decisionResults'] and dr['representationSummary']==dm['representationSummary'] and dr['committedNewModelCalls']==428,'REPAIR_RECEIPT_DRIFT')
            cpu_old={d['id']:d['arms'] for d in da['decisions']};matched_old={d['id']:d['arms'] for d in dm['decisions']};selected=set(dp['gpuPositions']);ids={q['id'] for q in rounds}
            S.need(len(ids)==24 and ids==set(saved_cases)==set(prior)==set(cpu_old)==set(dp['positions']) and selected==set(matched_old)==set(dr['selectedPositions']) and len(selected)==4,'POSITION_SET_DRIFT')
            cases=[];matched=[];evals={};capture_hashes={};calls=0
            keep=('AB','math-utility','math-geometric','math-bottleneck','math-trajectory','math-minimax','archived-B3C-fixed-population','archived-B3C-multidomain-utility','archived-B3C-multidomain-joint','learned-math+utility-utility','learned-AB+math+utility-joint')
            hist_cpu={};hist_matched={}
            for q in rounds:
                k=q['id'];z=C.A0.read_sealed(G,audit/'rounds'/f'{k}.json',ak);saved=C.A0.read_sealed(G,parent/'positions'/f'{k}.json',pk)
                S.need(z['inputHash']==saved['inputHash']==A.digest(q),'POSITION_RECEIPT_DRIFT');d=next(v for v in q['decisions'] if v['actor']==5);pos=next(v for v in z['replay']['positions'] if v['actor']==5);trace=saved['trace'];c=C.build(q,pos,d,trace)
                S.need(saved['featuresHash']==A.digest(c)==A.digest(saved_cases[k]),'FEATURE_PARITY_DRIFT');ref=D.H1.anchor_index({'keys':c['keys'],'anchor':d['anchor'],'rows':d['prompts']});S.need(ref is not None,'REFERENCE_DRIFT');j=E.make_case(c,trace,q['request']['capitalIDs'],ref)
                j['priorScores']={m:prior[k]['arms'][m]['scores'] for m in ('fixed-population','multidomain-utility','multidomain-joint')};j['priorScores'].update({'original-math-geometric':j['originalForecast']['geometric'],'original-math-bottleneck':j['originalForecast']['bottleneck']})
                S.need(E.preflight(j)==next(v for v in dp['preflight'] if v['id']==k),'REPAIR_PREFLIGHT_DRIFT')
                verify_historical(j,None,cpu_old[k],D,R);hist_cpu[k]={m:cpu_old[k][m] for m in keep};cases.append(make_generic(j));evals[k]=C.outcome_cache(j,pos)
                if k in selected:
                    path=repair/'capture'/f'{k}.json';g=C.A0.read_sealed(G,path,dk);validate_capture(g,j,E);verify_historical(j,g,matched_old[k],D,R);calls+=g['modelCalls'];capture_hashes[k]=A.sha(path);matched.append(make_generic(j,g));hist_matched[k]={m:matched_old[k][m] for m in (*keep,'neural-geometric-scalar','learned-full-joint','neural-shuffled-learned-full-joint','learned-full-utility')}
                log('POSITION',len(cases),24,k,len(j['keys']),'candidates')
            S.need(len(cases)==24 and sum(len(c['keys']) for c in cases)==1226 and len(matched)==4 and sum(len(c['keys']) for c in matched)==221 and calls==428,'ARCHIVE_DECK_OR_CALL_DRIFT')
            plan={'schema':SCHEMA,'repairPlanHash':dk,'repairReportSHA':A.sha(repair/'summary-report.json'),'repairCPUAssessmentSHA':A.sha(repair/'cpu-assessment.json'),'repairMatchedAssessmentSHA':A.sha(repair/'matched-assessment.json'),'parentPlanHash':pk,'auditPlanHash':ak,'captureHashes':capture_hashes,'law':law,'sources':{k:A.sha(v) for k,v in [('runner',__file__),('composition',S.__file__),('transfer',T.__file__)]},'positions':[c['id'] for c in cases],'matchedPositions':[c['id'] for c in matched],'cpuModes':list(CPU_MODES),'matchedModes':list(MATCHED_MODES),'targets':list(S.TARGETS),'shuffleReplicates':SHUFFLES,'ridge':S.RIDGE,'shift':S.SHIFT,'precision':S.PRECISION,'transfer':{'domains':list(T.DOMAINS),'seeds':list(T.SEEDS),'dimensions':list(T.DIMS)}};A.seal(root/'plan.json',plan);key=A.digest(plan)
            cpu=assess(cases,evals,hist_cpu,C.summarize,CPU_MODES);G.M.sealed(root/'cpu-assessment.json',key,cpu);log('CPU_COMPLETE',24)
            mat=assess(matched,evals,hist_matched,C.summarize,MATCHED_MODES);G.M.sealed(root/'matched-assessment.json',key,mat);log('MATCHED_COMPLETE',4)
            # Freeze all math-only arms, not a selected winner, before synthetic evaluation.
            coef=S.train(cases,MATH_MODES);A.seal(root/'transfer-coefficients.json',{'planHash':key,'fitPositions':[c['id'] for c in cases],'coefficients':{k:v.tolist() for k,v in coef.items()}})
            trans=T.run(coef);G.M.sealed(root/'transfer-assessment.json',key,trans);log('TRANSFER_COMPLETE',trans['positions'])
            inv=cpu['allInvariancePass'] and mat['allInvariancePass'] and trans['allInvariancePass']
            report={'schema':SCHEMA,'status':'COMPLETE' if inv else 'FAIL_INVARIANCE','qualification':'RETROSPECTIVE_COMPOSITION_AND_SYNTHETIC_TRANSFER_NOT_LIVE_ADMISSION','planHash':key,'historicalParity':True,'cpuPositions':len(cases),'cpuLegalCandidates':1226,'matchedPositions':len(matched),'matchedLegalCandidates':221,'archivedModelCalls':calls,'newModelCalls':0,'allInvariancePass':inv,'cpuResults':cpu['decisionResults'],'cpuBySeed':cpu['bySeed'],'matchedResults':mat['decisionResults'],'matchedBySeed':mat['bySeed'],'shuffledNeuralResults':mat['shuffledNeuralResults'],'shuffleReplicatesPerPosition':SHUFFLES,'transfer':{k:v for k,v in trans.items() if k!='decisions'},'liveAdmitted':False,'neuralTransferTested':False,'limitations':LIMITS}
            A.write(root/'summary-report.json',report);log(report['status'],root/'summary-report.json');return 0 if inv else 2
        except KeyboardInterrupt:return 130
        except Exception as exc:A.write(root/'failure.json',{'error':str(exc),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
