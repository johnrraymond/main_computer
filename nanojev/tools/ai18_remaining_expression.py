"""AI18I: seven specified whitelist entries, original functional contracts only.
Historical prediction replay, then a matched frozen checkpoint comparison.
No training, new addressing, new donors, personality or strategic integration.
"""
from __future__ import annotations
import argparse
import collections
import json
import gc
import os
import time
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_ai18 as Q

AI15_ID = 'cfd11cd9206243f6aad048b3b35b49fd'
AI16_ID = AI15_ID+'-s1602026-b8'
STEPS = (100,200,300,400)
HEADS = ('vocabulary','semantic','wide')
DEFAULT = Q.REPORTS/'nanojev_ai18'/'AI18I-remaining-expression'


def emit(*x): print('AI18I',*x,flush=True)


def checked(path):
    v=Q.read(path)
    Q.need(v['sha256']==Q.digest(v['value']), 'EXPRESSION_RECEIPT_DRIFT '+str(path))
    return v


def pair_counts(base, other):
    Q.need(set(base)==set(other) and bool(base),'EXPRESSION_UNPAIRED_COHORT')
    return dict(n=len(base),baseline=sum(bool(v) for v in base.values()),candidate=sum(bool(v) for v in other.values()),
                corrected=sum(not base[k] and other[k] for k in base),regressed=sum(base[k] and not other[k] for k in base))


def taguchi_replay(source,A):
    """Replay the original score/selection code; no new model call or donor."""
    report,plan,donors=A16_source(source,A)
    cases={s:{c['id']:c for c in plan[s]} for s in ('survey','confirmation')}
    out={}; neutral={}; score_count=0
    for head in HEADS:
        Q.need(report['head_admission'][head]['status']=='COMPLETE','AI15_HEAD_INCOMPLETE '+head)
        data={}
        for split in cases:
            p=source/f'{head}-{split}-scores.json'; rows=Q.read(p); lookup=cases[split];seen=set()
            for r in rows:
                key=(r['case'],r['head'],r['condition'],r['rep'],r['row'])
                Q.need(key not in seen and r['case'] in lookup and r['head']==head,'AI15_SCORE_ROW_IDENTITY');seen.add(key)
                Q.need(r['status']=='OK' or r['condition']=='ai14_transfer','AI15_REQUIRED_OBSERVATION_BLOCKED')
                if r['status']=='OK':
                    Q.need(A.score(lookup[r['case']],r['prediction'],head)==r['score'],'AI15_SCORE_REPLAY_DRIFT')
                    score_count+=1
            expected={k for k,c in lookup.items() if c['population'] in ({'math','game'} if head=='vocabulary' else {'semantic'} if head=='semantic' else {'game'})}
            actual={r['case'] for r in rows if r['condition']=='baseline'}
            Q.need(actual==expected,'AI15_BASELINE_COVERAGE '+head+' '+split)
            data[split]=rows
        _,selected=A.summary(data['survey'],plan['survey'],select=True)
        Q.need(selected=={k:v for k,v in report['selected'].items() if k.split('|')[-1]==head},'AI15_ROW_SELECTION_DRIFT')
        base={r['case']:bool(r['score']['correct']) for r in data['confirmation'] if r['condition']=='baseline'}
        Q.need(len(base)==sum(r['condition']=='baseline' for r in data['confirmation']),'AI15_BASELINE_DUPLICATE')
        neutral[head]={}
        for pop in sorted({cases['confirmation'][k]['population'] for k in base}):
            pp={k:v for k,v in base.items() if cases['confirmation'][k]['population']==pop}
            neutral[head][pop]=dict(n=len(pp),correct=sum(pp.values()))
        selected_cases={k for k in base if '|'.join((cases['confirmation'][k]['population'],cases['confirmation'][k]['family'],head)) in selected}
        conditioned={0:{},1:{}}
        for r in data['confirmation']:
            if r['condition']!='taguchi':continue
            c=cases['confirmation'][r['case']];k='|'.join((c['population'],c['family'],head))
            Q.need(r['case'] in selected_cases and r['row']==selected[k] and r['rep'] in (0,1),'AI15_CONFIRMATION_SELECTION_DRIFT')
            conditioned[r['rep']][r['case']]=bool(r['score']['correct'])
        Q.need(all(set(v)==selected_cases for v in conditioned.values()),'AI15_CONFIRMATION_COVERAGE')
        # Separate factorial replicates, same held-out questions; do not count
        # two replicates as independent questions or claim independent factors.
        for pop in sorted({cases['confirmation'][k]['population'] for k in selected_cases}):
            keys=sorted(k for k in selected_cases if cases['confirmation'][k]['population']==pop)
            b={k:base[k] for k in keys};p=[{k:conditioned[i][k] for k in keys} for i in (0,1)]
            out[head+'/'+pop]={'replicate0':pair_counts(b,p[0]),'replicate1':pair_counts(b,p[1]),
                'correctedBoth':sum(not b[k] and p[0][k] and p[1][k] for k in keys),
                'regressedBoth':sum(b[k] and not p[0][k] and not p[1][k] for k in keys),
                'questionIDs':keys}
    return dict(status='EXPERIMENT_REPLAY_COMPLETE',planSHA256=Q.digest(plan),scoreRows=score_count,selectedConfirmation=out,
                neutralVocabulary=neutral['vocabulary'],sourceFiles={p.name:Q.sha(p) for p in [source/'plan.json',source/'report.json',source/'donors.json']+[source/f'{h}-{s}-scores.json' for h in HEADS for s in cases]},
                scope='Original L8-selected multifactor intervention vs neutral. Not independent component controllability.',newInferenceCells=0)


def A16_source(source,A):
    r,p,d=(Q.read(source/x) for x in ('report.json','plan.json','donors.json'))
    Q.need(r['plan_sha256']==Q.digest(p) and d['digest']==Q.digest(d['inventory']) and d['identity']==r['execution_identity'],'AI15_SOURCE_DRIFT')
    Q.need(p['L8']==[list(x) for x in A.L8],'AI15_L8_DRIFT')
    survey={c['prompt_sha256'] for c in p['survey']};confirm={c['prompt_sha256'] for c in p['confirmation']}
    Q.need(len(survey)==len(p['survey'])==404 and len(confirm)==len(p['confirmation'])==404 and not survey&confirm,'AI15_PROMPT_OVERLAP')
    Q.need(all(Q.ph(c['prompt'])==c['prompt_sha256'] for split in ('survey','confirmation') for c in p[split]),'AI15_PROMPT_HASH_DRIFT')
    return r,p,d


def adaptive_replay(source,original,A,B):
    """Score raw historical AI16 holdout matrix against pre-outcome sealed choices.
    No head execution, no fitting. Reproduce selectors from original features.
    """
    plan=Q.read(source/'plan.json');report=Q.read(source/'report.json');ph=Q.digest(plan)
    policy=Q.read(Q.HERE/'tools/sc16d_faculty_policy.json')
    for name in ('plan.json','report.json'):
        Q.need(Q.sha(source/name)==policy['files'][name],'AI16_PUBLISHED_DRIFT '+name)
    r15,p15,d15=A16_source(original,A)
    Q.need(report['plan_sha256']==ph and plan['source_plan']==Q.digest(p15) and plan['source_report_sha256']==Q.sha(original/'report.json') and plan['source_inventory']==d15['digest'],'AI16_PLAN_DRIFT')
    bank=plan['bank'];Q.need(len(bank)==9 and not bank[0]['ids'] and all(e['index']==i and B.address(e['ids'],e['side'])==e['address'] for i,e in enumerate(bank)),'AI16_BANK_DRIFT')
    prior={c['prompt_sha256'] for s in ('survey','confirmation') for c in p15[s]}
    lookup={c['id']:c for c in plan['confirmation']}
    Q.need(len(lookup)==len(plan['confirmation']) and not prior&{c['prompt_sha256'] for c in lookup.values()} and all(Q.ph(c['prompt'])==c['prompt_sha256'] for c in lookup.values()),'AI16_HOLDOUT_OVERLAP')
    heads={}
    for head in HEADS:
        try:
            emit('REPLAY',head)
            seal=checked(source/f'{head}-sealed-addresses.json');probe=checked(source/f'{head}-prefunk-model.json');k=seal['key'];ident=report['head_identities'][head]
            Q.need(k['plan']==ph and k['head_identity']==ident and k['probe_sha256']==Q.digest(probe['value']),'AI16_SELECTOR_DRIFT')
            Q.need(probe['key']=={a:b for a,b in k.items() if a not in ('test_features_sha256','test_prompts','probe_sha256')},'AI16_PROBE_KEY_DRIFT')
            cases=[lookup[c] for c in seal['value']['cases']]
            expected=[c['id'] for c in plan['confirmation'] if c['population'] in ({'math','game'} if head=='vocabulary' else {'semantic'} if head=='semantic' else {'game'})]
            Q.need([c['id'] for c in cases]==expected and len(cases)==report['heads'][head]['test_questions'] and len({c['id'] for c in cases})==len(cases) and [c['prompt_sha256'] for c in cases]==k['test_prompts'],'AI16_CASE_ORDER_DRIFT')
            z=[]
            for c in cases:
                f=checked(source/'features'/'confirmation'/(c['prompt_sha256']+'.json'))
                Q.need(f['key']=={'identity':k['feature_identity'],'prompt_sha256':c['prompt_sha256']},'AI16_FEATURE_KEY_DRIFT');z.append(f['value'])
            Q.need(Q.digest(z)==k['test_features_sha256'],'AI16_FEATURE_MATRIX_DRIFT')
            choices,_=B.resolve_features(probe['value'],z,A.seed(plan['seed'],head,'random'))
            Q.need(choices==seal['value']['choices'],'AI16_FROZEN_ADDRESS_REPLAY_DRIFT')
            scores={};hashes={}
            for c in cases:
                scores[c['id']]=[]
                for e in bank:
                    f=source/'matrix'/head/'confirmation'/(c['prompt_sha256']+'-'+str(e['index'])+'.json');v=checked(f)
                    Q.need(v['key']=={'plan':ph,'identity':ident,'split':'confirmation','prompt_sha256':c['prompt_sha256'],'address':e['address']} and v['value']['source']=='LIVE','AI16_MATRIX_KEY_DRIFT')
                    scores[c['id']].append(A.score(c,v['value']['predictions'][head],head));hashes[f.name]=v['sha256']
            choices['oracle']=[max(range(len(bank)),key=lambda i:(B.utility(scores[c['id']][i],head),-i)) for c in cases]
            Q.need(Q.read(source/f'{head}-holdout-choices.json')=={'cases':[c['id'] for c in cases],'choices':choices},'AI16_HOLDOUT_CHOICES_DRIFT')
            atlas=B.measure(cases,scores,choices,head)
            Q.need(atlas==Q.read(source/f'{head}-holdout-atlas.json') and atlas['ALL']==report['heads'][head]['holdout'],'AI16_MEASURE_REPLAY_DRIFT')
            # Pair against the strongest fixed address as originally selected on survey.
            fixed=choices['global'];b={c['id']:scores[c['id']][fixed[i]]['correct'] for i,c in enumerate(cases)}
            paired={m:pair_counts(b,{c['id']:scores[c['id']][choices[m][i]]['correct'] for i,c in enumerate(cases)}) for m in ('nearest','ridge')}
            for m,v in paired.items():
                delta=[B.utility(scores[c['id']][choices[m][i]],head)-B.utility(scores[c['id']][fixed[i]],head) for i,c in enumerate(cases)]
                v.update(meanUtilityDelta=sum(delta)/len(delta),utilityImproved=sum(x>0 for x in delta),utilityRegressed=sum(x<0 for x in delta))
            heads[head]=dict(status='EXPERIMENT_REPLAY_COMPLETE',metrics=atlas['ALL'],byPopulation={p:atlas[p] for p in ('math','game','semantic') if p in atlas},pairedAgainstFixed=paired,rawCells=len(hashes),rawCellSHA256=Q.digest(hashes),selectorSHA256=Q.sha(source/f'{head}-sealed-addresses.json'))
        except (OSError,ValueError,KeyError,TypeError) as e:
            heads[head]=dict(status='BLOCKED_EVIDENCE_REPLAY',error=f'{type(e).__name__}: {e}')
        emit(head,heads[head]['status'])
    return dict(status='EXPERIMENT_REPLAY_COMPLETE' if all(v['status']=='EXPERIMENT_REPLAY_COMPLETE' for v in heads.values()) else 'PARTIAL_EVIDENCE_REPLAY',heads=heads,newInferenceCells=0)



def composition_replay(root,S):
    """Replay the actual SC22A/B composed-shim outputs, not a new shim fit.
    Verify the original per-block scoring against the recorded summaries.
    """
    sources={
        'SC22A-first':('records.json','representation','latent'),
        'SC22B-first':('evaluated-records.jsonl','orthogonal','orthogonal'),
    }
    output={}
    for run,(name,method,field) in sources.items():
        folder=root/run
        try:
            plan=Q.read(folder/'plan.json');report=Q.read(folder/'summary.json')
            Q.need(report['status']=='COMPLETE' and not report['productionAdmitted'] and report['modelCalls']>0,'COMPOSITION_NOT_LIVE_COMPLETE')
            p=folder/name
            if p.suffix=='.jsonl':
                with p.open(encoding='utf-8-sig') as f:rows=[json.loads(line) for line in f if line.strip()]
            else:rows=Q.read(p)
            Q.need(len(rows)==report['modelCalls'],'COMPOSITION_ROW_COUNT_DRIFT')
            groups=collections.defaultdict(list)
            for r in rows:groups[(r['block'],r.get('arm',r.get('mode')))].append(r)
            totals={};observed=0
            for rep in report['reports']:
                key=(rep['block'],rep.get('arm',rep.get('mode')));rr=groups[key]
                Q.need(len(rr)==len(plan['design']) and {r['id'] for r in rr}=={r['id'] for r in plan['design']},'COMPOSITION_DESIGN_DRIFT')
                Q.need(sum(r.get('trainingPromptOverlap',False) for r in rr)==rep['trainingPromptOverlap'],'COMPOSITION_OVERLAP_DRIFT')
                if rep['partition']!='heldout' or rep['trainingPromptOverlap'] or method not in rep:continue
                score=S.summarize(rr,plan['tolerance'],field)
                Q.need(score==rep[method],'COMPOSITION_SCORE_REPLAY_DRIFT')
                observed+=len(rr);cohort=rep.get('cohort','native')
                target=totals.setdefault(cohort,{})
                for g in ('oa','holdout','single','mainEffectSigns','singleReversal','strengthIncrement'):
                    if g not in score:continue
                    v=target.setdefault(g,{'correct':0,'informative':0})
                    for k in v:v[k]+=score[g][k]
            Q.need(observed>0,'COMPOSITION_NO_HELDOUT_RESULTS')
            output[run]=dict(status='EXPERIMENT_REPLAY_COMPLETE',method=method,heldoutRows=observed,modelCallsOriginally=report['modelCalls'],cohorts=totals,sourceSHA256={x:Q.sha(folder/x) for x in ('plan.json','summary.json',name)})
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as e:
            output[run]=dict(status='BLOCKED_EVIDENCE_REPLAY',error=f'{type(e).__name__}: {e}')
    return output

def native_deck():
    # Same signed difference and integer comparison contracts as 0144, new
    # operands, no result-dependent question selection. Six of each faculty.
    rows=[]
    for i in range(6):
        x=827431+619*i;y=293+31*i;z=71+13*i
        for k,q,a,b in [('math',f'Find the signed difference when {x+y} is taken away from {x}.',-y,y),('preserve',f'Between the integers {-x} and {-z}, identify the greater integer.',-z,-x)]:
            rows.append(dict(id=Q.ph(q)[:24],kind=k,prompt=q,answer=str(a),wrong=str(b)))
    return rows


def native_summary(rows,baseline,damaged):
    out={}
    for kind in ('math','preserve'):
        out[kind]={}
        for metric in ('free_correct','choice_correct'):
            c={r['id']:r[metric] for r in rows if r['kind']==kind}
            b={r['id']:r[metric] for r in baseline if r['kind']==kind}
            d={r['id']:r[metric] for r in damaged if r['kind']==kind}
            Q.need(set(c)==set(b)==set(d),'REWRITE_COHORT_DRIFT')
            lost={k for k in b if b[k] and not d[k]}
            out[kind][metric]=dict(n=len(c),originalCorrect=sum(b.values()),damagedCorrect=sum(d.values()),checkpointCorrect=sum(c.values()),damageCases=len(lost),recovered=sum(c[k] for k in lost),originalCorrectLost=sum(b[k] and not c[k] for k in b),otherGains=sum(not b[k] and c[k] for k in b),recoveryFraction=sum(c[k] for k in lost)/len(lost) if lost else None)
    return out


def checkpoint400(G,H,parents,out,identity):
    report=Q.read(out/'result.json');lock=Q.read(out/'control-lock.json')
    Q.need(report['status']=='GEOMETRIC_PREDICTION_COMPLETE' and report['reference_restored'] and not report['production_modified'] and not report['confirmation_accessed'] and report['control_final_step']==400,'0144_NOT_COMPLETE')
    Q.need(Q.read(out/'identity.json')==identity and report['identity']==G.digest(identity) and Q.sha(out/'identity.json')==report['assets']['identity.json'],'0144_IDENTITY_DRIFT')
    Q.need(Q.sha(out/'control-lock.json')==report['assets']['control-lock.json'] and lock['parents']['300']==parents[300][1],'0144_CONTROL_LOCK_DRIFT')
    previous=parents[300][1]['checkpoint_sha256']
    for n in range(310,401,10):
        emit('VERIFY_0144_CONTROL',n)
        folder=out/'control'/f'step-{n}';rr,q=H.verify_block(folder,report['identity'],previous,n-10,n)
        Q.need(rr==lock['parents'][str(n)] and rr['end']==n and q['stop']=='STEP_LIMIT','0144_PARENT_DRIFT')
        for asset in ('receipt.json','fit.json','student.pt'):
            # Already hashed by verify_block; use that hash for the large checkpoint.
            v=rr['checkpoint_sha256'] if asset=='student.pt' else Q.sha(folder/asset)
            Q.need(report['assets'][f'control/step-{n}/{asset}']==v,'0144_ASSET_DRIFT')
        previous=rr['checkpoint_sha256']
    return folder/'student.pt',rr


def run_arm(out,ph,arm,state,checkpoint,deck,predict):
    rows=[];calls=0
    for i,c in enumerate(deck):
        path=out/'cells'/arm/(c['id']+'.json');key=dict(plan=ph,state=state,arm=arm,case=c['id'],checkpoint=checkpoint)
        if path.exists():
            cell=checked(path);Q.need(cell['key']==key,'REWRITE_CELL_DRIFT');v=cell['value']
        else:
            t=time.perf_counter();emit('CASE_BEGIN',arm,i+1,len(deck))
            v=predict(c);v['seconds']=time.perf_counter()-t
            Q.need(v['id']==c['id'] and v['kind']==c['kind'] and type(v['free_correct']) is bool and type(v['choice_correct']) is bool and isinstance(v['generation'],str),'REWRITE_OUTPUT_IDENTITY')
            Q.seal(path,dict(key=key,value=v,sha256=Q.digest(v)));calls+=1
        Q.need(v['id']==c['id'] and v['kind']==c['kind'] and type(v['free_correct']) is bool and type(v['choice_correct']) is bool and isinstance(v['generation'],str),'REWRITE_OUTPUT_IDENTITY');rows.append(v)
        emit('CASE',arm,i+1,len(deck),'free',v['free_correct'],'choice',v['choice_correct'],'seconds',round(v['seconds'],2))
    return rows,calls


def native_live(out,semantic_root):
    from tools import nanojev_gamer_v1_geometric_prediction_0144 as G
    from tools import nanojev_gamer_v1_extended_aggregate_convergence_0137 as H
    import torch
    Q.need(torch.cuda.is_available(),'CUDA_UNAVAILABLE')
    Q.need(torch.cuda.mem_get_info()[0]>=3*1024**3,'CUDA_MEMORY_BELOW_3_GIB')
    emit('VERIFY_PARENT_CHAIN')
    s,parents,p400,identity=G.context(SimpleNamespace(root=str(semantic_root),output=None,device='cuda',command='run'))
    blockers={}
    try:parents[400]=checkpoint400(G,H,parents,p400,identity)
    except (ValueError,RuntimeError,OSError,KeyError) as e:blockers['400']=str(e)
    deck=native_deck();Q.need(not {r['prompt'] for r in deck}&{r['prompt'] for r in G.deck()},'0144_DECK_OVERLAP')
    orig=Q.read(s.old/'result.json')['original_state_sha256'];damage=s.parent['parent']['source_sha256']
    plan=dict(deck=deck,sourceSHA256=Q.sha(__file__),nativeSHA256=Q.sha(H.L.__file__),recoverySourceSHA256=Q.sha(H.__file__),geometrySourceSHA256=Q.sha(G.__file__),original=orig,damaged=damage,checkpoints={str(n):parents[n][1] for n in (100,200,300)},device='cuda',trainingSteps=0)
    Q.seal(out/'native-plan.json',plan);ph=Q.digest(plan)
    if 400 in parents:Q.seal(out/'native-400-binding.json',dict(plan=ph,receipt=parents[400][1]))
    # One model load; every arm changes only the in-memory weights using
    # verified historical reconstruction checkpoints. No solver or fit runs.
    emit('LOAD_ORIGINAL_BACKBONE');d,m=H.L.setup(s.b,s.c);del m;d.model.eval().requires_grad_(False)
    snap=H.L.Snapshot(d.ps);results={};calls=0
    try:
        Q.need(s.c.A.state_hash(d.ps)==orig,'ORIGINAL_STATE_DRIFT')
        Q.need(not {r['prompt'] for r in deck}&{v['r']['prompt'] for cohort in (d.train,d.dev,d.pres,d.dp) for v in cohort},'NATIVE_TRAIN_PROMPT_OVERLAP')
        for arm in ('original','damaged',*(str(n) for n in STEPS if n in parents)):
            emit('ARM_BEGIN',arm)
            if arm=='original':state=orig
            elif arm=='damaged':
                snap.restore();H.R.perturb(d.ps,.01,H.R.SEED);state=damage
            else:
                path,rr=parents[int(arm)];H.replay_checkpoint(s.c,d,path,rr);state=rr['state_sha256']
            Q.need(s.c.A.state_hash(d.ps)==state,'REWRITE_STATE_DRIFT '+arm)
            checkpoint=parents[int(arm)][1]['checkpoint_sha256'] if arm.isdigit() else None
            rows,new=run_arm(out,ph,arm,state,checkpoint,deck,lambda c:H.L.fresh_eval(d,s.c.R,[c])[0][0]);calls+=new
            Q.need(s.c.A.state_hash(d.ps)==state,'REWRITE_MUTATED '+arm)
            results[arm]=rows;Q.write(out/'native-progress.json',dict(results=results,blockers=blockers,newInferenceCells=calls))
        comparisons={arm:native_summary(rows,results['original'],results['damaged']) for arm,rows in results.items()}
        return dict(status='EXPERIMENT_COMPLETE' if not blockers else 'PARTIAL_BLOCKED',planSHA256=ph,comparisons=comparisons,rawRows=results,blockers=blockers,newInferenceCells=calls)
    finally:
        snap.restore();Q.need(s.c.A.state_hash(d.ps)==orig,'ORIGINAL_RESTORE_FAILED');del snap,d;gc.collect();torch.cuda.empty_cache()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--evidence-only',action='store_true');a=p.parse_args(argv)
    Q.need(a.run!=a.evidence_only,'SELECT_RUN_OR_EVIDENCE_ONLY')
    root=DEFAULT;root.mkdir(parents=True,exist_ok=True)
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    src=Q.REPORTS/'nanojev_ai15'/AI15_ID;adr=Q.REPORTS/'nanojev_ai16'/AI16_ID
    report=dict(schema='nanojev.ai18i.remaining-expression.v1',trainingSteps=0,productionAdmitted=False)
    def replay(name):
        from tools import nanojev_ai15 as A
        if name=='taguchi':
            result=taguchi_replay(src,A)
            try:
                from tools import nanojev_sc22a_shim_smoke as S
                result['composedShims']=composition_replay(Q.REPORTS/'space-captain',S)
            except ImportError as e:result['composedShims']={'status':'BLOCKED_EVIDENCE_REPLAY','error':str(e)}
            return result
        from tools import nanojev_ai16 as B
        return adaptive_replay(adr,src,A,B)
    for name in ('taguchi','adaptive'):
        try:report[name]=replay(name)
        except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError) as e:report[name]=dict(status='BLOCKED_EVIDENCE_REPLAY',error=f'{type(e).__name__}: {e}')
        Q.write(root/'report.json',report);emit(name,report[name]['status'])
    if a.run:
        try:report['native']=native_live(root,Q.REPORTS/'gamer-v1')
        except (OSError,ValueError,KeyError,RuntimeError,ImportError) as e:report['native']=dict(status='BLOCKED_NATIVE_EXPRESSION',error=f'{type(e).__name__}: {e}')
    else:report['native']=dict(status='NOT_REQUESTED')
    Q.write(root/'report.json',report)
    for name in ('taguchi','adaptive','native'):
        v=report[name];emit('RESULT',name,v['status'])
        if name=='taguchi' and 'selectedConfirmation' in v:
            for k,r in v['selectedConfirmation'].items():emit(k,r['replicate0'],r['replicate1'],'both',r['correctedBoth'])
            emit('NATIVE_VOCABULARY_BASELINE',v['neutralVocabulary'])
            for k,r in v.get('composedShims',{}).items():emit('COMPOSED_SHIMS',k,r)
        if name=='adaptive':
            for h,r in v.get('heads',{}).items():emit(h,r.get('pairedAgainstFixed',r.get('error')))
        if name=='native':
            for arm,r in v.get('comparisons',{}).items():emit(arm,r)
            if v.get('blockers'):emit('BLOCKERS',v['blockers'])
        if 'error' in v:emit('ERROR',v['error'])
    emit('REPORT',root/'report.json')

if __name__=='__main__':main()
