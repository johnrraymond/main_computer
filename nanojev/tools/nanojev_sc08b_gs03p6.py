"""GS03P6: CPU-qualified independent seeded fixtures; frozen prior intelligence."""
from __future__ import annotations
import argparse, gc, os, subprocess, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs03p5 as J
V,T,Q,P,A,S,D=J.V,J.T,J.Q,J.P,J.A,J.S,J.D
SCHEMA='nanojev.gs03p6.independent-fixture.v1'
QUAL='SMALL_SEEDED_FIXTURE_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION'
JS=Path(__file__).with_name('sc08b_gs03p6.js')
CAP=400
# Predeclared slots, ordered fallback variants. Seed ranges never used by prior campaigns.
# One military, one diplomatic, one industry, one civic. Entire legal sets only.
SLOTS=(('military','crisis',62026001,(6,2,5)),('industry','ordinary',62026101,(0,2,4)),('diplomacy','crisis',62026001,(26,27,29)),('civic','ordinary',62026101,(1,5)))
ARMS=('A/wide-context','B/lora-combined','CD/equal','AB/equal','J/utility-only','J/survival-utility','control/exact-scalar')
def log(*x):print('GS03P6',*x,flush=True)

def validate(p5,p4,p3,p2,p1,screen,parent,gs03):
    pp,old,sr,gp,_=J.validate(p4,p3,p2,p1,screen,parent,gs03)
    plan=A.read(p5/'plan.json');deck=A.read(p5/'deck.json');report=A.read(p5/'full-report.json')
    A.need(plan['schema']==J.SCHEMA and plan['sources']=={**pp['sources'],'GS03P5':A.sha(J.__file__)} and plan['p4Plan']==A.digest(pp) and plan['deckHash']==A.digest(deck) and report['planHash']==A.digest(plan) and report['status']=='COMPLETE','P5_LINEAGE_DRIFT')
    A.need(all(plan[k]==pp[k] for k in ('headIdentity','context','device','threads','readoutHashes','conditioning')),'P5_PARENT_DRIFT')
    A.need(deck[:len(old)]==[dict(r,split='retrospective_'+r['split'] if r['split'] in J.NEW_SPLITS else r['split']) for r in old],'P5_DECK_LINEAGE_DRIFT')
    return plan,deck,sr,gp,Q.verify_cache(p5,plan,deck),report

def generate(seed,kind,variant,root):
    req={'seed':seed,'kind':kind,'variant':variant,'fixture':{}}
    r=subprocess.run(['node',str(JS),str(D.H.LAB)],input=A.json.dumps(req),capture_output=True,encoding='utf-8',cwd=D.H.ROOT,timeout=120)
    if r.returncode:
        A.write(root/'failure-request.json',req);raise RuntimeError(r.stderr)
    return A.json.loads(r.stdout)

def qualify(item):
    v=item['view'];cs=v['candidates'];keys=[c['key'] for c in cs];caps=[c['truth']['responsive']['metrics']['minCapitals'] for c in cs];truth=[D.truth(c,'responsive',v['weights']) for c in cs];initial=v['initial']['capitals']
    A.need(len(set(keys))==len(keys) and keys and keys[0].startswith('wait:'),'LEGAL_COVERAGE_DRIFT')
    A.need(np.isfinite(truth).all() and initial==1,'INVALID_FIXTURE_TRUTH')
    info={'legalActions':len(cs),'initialCapitals':initial,'preservingActions':sum(x>=initial for x in caps),'lossActions':sum(x<initial for x in caps),'utilityRange':float(max(truth)-min(truth))}
    if len(cs)<2 or any(any(f is None for f in c['forecasts'][k]) for c in cs for k in ('one','responsive')):return False,info,'incomplete projections'
    if item['kind']=='crisis' and not (info['preservingActions'] and info['lossActions']):return False,info,'no avoidable capital loss'
    if item['kind']=='ordinary' and (info['lossActions'] or info['utilityRange']<=1e-10):return False,info,'ordinary case lacks safe utility contrast'
    return True,info,None

def make_full(plan,old,root,cached):
    deck=[dict(r,split='p5_'+r['split'] if r['split'] in J.NEW_SPLITS else r['split']) for r in old];cases=[dict(c,split='p5_'+c['split'] if c['split'] in J.NEW_SPLITS else c['split']) for c in plan['cases']];sc=dict(plan['schedules']);fresh=[];attempts=[];seen={c.get('stateHash') for c in cases};seen_prompts={r['prompt'] for r in old};seeds=set()
    for slot,kind,base,variants in SLOTS:
        for variant in variants:
            seed=base+variant;A.need(seed not in seeds,'DUPLICATE_SEED');seeds.add(seed)
            cid=f'P6-{slot}-{seed}-v{variant}';path=root/'independent-cases'/f'{cid}.json';path.parent.mkdir(parents=True,exist_ok=True);binding=A.digest([A.digest(plan),A.sha(JS),seed,kind,variant,{}])
            if path.exists():item=D.M.sealed(path,binding)
            else:item=generate(seed,kind,variant,root);D.M.sealed(path,binding,item)
            A.need(item['seed']==seed and item['kind']==kind and item['variant']==variant,'SCENARIO_BINDING_DRIFT')
            ok,info,reason=qualify(item);v=item['view'];h=D.H.digest(item['state']);record={'id':cid,'slot':slot,'seed':seed,'kind':kind,'variant':variant,'stateHash':h,**info};attempts.append(record)
            if not ok:record['rejected']=reason;log('CPU_REJECT',cid,reason);continue
            A.need(h not in seen,'STATE_OVERLAP');case=dict(id=cid,split='fresh_'+kind,role=D.ROLES[item['actor']%6],world=cid,stateHash=h,seed=seed,variant=variant,slot=slot,keys=[c['key'] for c in v['candidates']],hash=A.digest(v),**info)
            rr,schedule=T.fresh_rows(case,v);rr=[r for r in rr if r['mode'] in V.KEEP]
            if {r['prompt'] for r in rr}&seen_prompts:record['rejected']='previous prompt overlap';continue
            if V.budget(deck+rr,cached)>CAP:record['rejected']='complete case exceeds budget';continue
            deck.extend(rr);sc['strategic:'+cid]=schedule;cases.append(case);fresh.append(case);seen.add(h);seen_prompts.update(r['prompt'] for r in rr);record['accepted']=True;log('CPU_QUALIFIED',cid,info);break
    out={**plan,'schema':SCHEMA,'qualification':QUAL,'sources':{**plan['sources'],'GS03P6':A.sha(__file__),'GS03P6-js':A.sha(JS)},'p5Plan':A.digest(plan),'cases':cases,'schedules':sc,'deckHash':A.digest(deck),'freshCases':fresh,'cpuAttempts':attempts,'newCallsUpperBound':V.budget(deck,cached),'scenarioFixture':{},'horizon':4}
    A.need(out['newCallsUpperBound']<=CAP,'CAP_EXCEEDED');A.seal(root/'plan.json',out);A.seal(root/'deck.json',deck)
    coverage={k:sum(c['split']=='fresh_'+k for c in fresh) for k in ('ordinary','crisis')};ready=coverage=={'ordinary':2,'crisis':2}
    A.write(root/'prepare-report.json',{'status':'READY' if ready else 'INCOMPLETE_CPU_COVERAGE','planHash':A.digest(out),'newCallsUpperBound':out['newCallsUpperBound'],'freshCases':fresh,'cpuAttempts':attempts,'coverage':coverage});log('PREPARED',coverage,out['newCallsUpperBound'],'new calls');return out,deck,ready

def verify_coordinator(new,old):
    for k in ('fitGroups','excludedDuplicateDecisionInputGroups','fitCapitalLossOpportunities','riskPenalty','regularization','trainingOnly'):
        A.need(new[k]==old[k],'FROZEN_COORDINATOR_DRIFT '+k)
    for k in ('utilityCoefficients','riskCoefficients','fitRiskRate'):
        A.need(np.allclose(new[k],old[k],rtol=1e-7,atol=1e-9),'FROZEN_COORDINATOR_DRIFT '+k)

def evaluate(plan,deck,features,native,sr,old_report):
    r=J.evaluate(plan,deck,features,native,sr);verify_coordinator(r['coordinator'],old_report['coordinator']);r['schema']=SCHEMA;r['qualification']=QUAL;r['arms']={k:r['arms'][k] for k in ARMS};r['coordinatorReproduced']=True;r['freshResults']={k:{s:v[s] for s in J.NEW_SPLITS} for k,v in r['arms'].items()};r['limitations']=['Predeclared seeded initial-state fixtures, not independently played campaigns or random population sampling. CPU label-conditioned inclusion measures performance on deliberately informative ordinary/crisis states.','All four new fixtures use unchanged shared laws and the same GS03 four-tick conditional replay; two assumed observation hypotheses are not calibrated probabilities.','No new fit cases or tuning: reconstruct prior component and coordinator fits and verify coefficients against P5. No affixes, neural gradient training or production promotion.','Two new crisis mechanisms and two ordinary fixtures are a small diagnostic, not proof of generalization.']
    return r

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ('prior','p4','p3','p2','p1','screen','parent','gs03','root'):ap.add_argument('--'+n,type=Path,required=True)
    ap.add_argument('--stage',choices=('prepare','run'),default='run');a=ap.parse_args(argv);p5,p4,p3,p2,p1,screen,parent,gs03,root=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','root')]
    for src in (p5,p4,p3,p2,p1,screen,parent,gs03):A.need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for src in (screen,parent,p1,p2,p3,p4,p5,root):st.enter_context(D.H.lock(src))
        try:
            log('VERIFY_LINEAGE');plan,old,sr,gp,cached,report=validate(p5,p4,p3,p2,p1,screen,parent,gs03);full,deck,ready=make_full(plan,old,root,cached)
            if not ready:log('INCOMPLETE_CPU_COVERAGE_NO_GPU');return 2
            if a.stage=='prepare':return 0
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';log('LOAD_MODEL');ctx,_=D.B.native_head(SimpleNamespace(device=full['device'],threads=full['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                A.need(D.U.configure(head,full['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');features,native=S.cache_capture(head,deck,root,full,p5,old,plan)
            del head,ctx;gc.collect();import torch
            if torch.cuda.is_available():torch.cuda.empty_cache()
            capture=A.read(root/'capture-report.json')['modes'];A.need(sum(v['liveCallsThisInvocation'] for v in capture.values())<=full['newCallsUpperBound'],'LIVE_CALL_BUDGET_DRIFT');log('EVALUATE_FROZEN_INTELLIGENCE');r=evaluate(full,deck,features,native,sr,report);A.need(all(v['fresh_crisis']['capitalLossOpportunities']==2 for v in r['arms'].values()),'CRISIS_COVERAGE_DRIFT');T.save_report(root,r,'full',{'capture':capture,'newCallsUpperBound':full['newCallsUpperBound'],'freshCases':full['freshCases'],'cpuAttempts':full['cpuAttempts']});log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
