"""SC23C live entry: enforce the sealed backend mock and the existing native head.
No training or new neural parameters. Runs the original SC16D Bayesian route.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, sys
from pathlib import Path
from tools import nanojev_sc23c_retained_bayes as C
D=C.D
FIXTURE=Path(__file__).with_name('sc23c_verified_mock')/'mock'/'report.json'
PATTERN=re.compile(r'A hidden condition is present with prior probability ([0-9.]+)\. A signal is observed with probability ([0-9.]+) when that condition is present, and probability ([0-9.]+) when it is absent\. Given that the signal occurred, what is the posterior probability that the condition is present\?')

def check_prompt(prompt,op):
    m=PATTERN.fullmatch(prompt);C.need(m is not None,'NATIVE_PROMPT_FORMAT')
    C.need(all(math.isclose(float(x),op[k],rel_tol=0,abs_tol=1e-14) for x,k in zip(m.groups(),('prior','l_true','l_false'))),'NATIVE_PROMPT_PRECISION')

def prepare(a):
    report=D.read(FIXTURE);s=D.read(FIXTURE.parent.parent/'summary.json')
    C.need(s['status']=='MOCK_PASS' and D.sha(FIXTURE)==s['mockReportSHA256'] and s['sources']==C.sources() and s['law']==C.C.B.S.law_hashes(),'MOCK_RECEIPT_DRIFT')
    e=D.Evidence(a.evidence_dir);run=a.gamer_run or Path(e.report['head_identities']['wide']['run']);training=run/'certified_pairs.jsonl'
    C.need(training.is_file(),'RETAINED_DATASET_UNAVAILABLE:'+str(training));C.need(D.sha(training)==e.report['head_identities']['wide']['dataset_sha256'],'RETAINED_DATASET_DRIFT')
    # Native training corpus and AI16 survey/confirmation exclusion, before model loading.
    with training.open(encoding='utf-8-sig') as f:old={hashlib.sha256(json.loads(l)['prompt_08'].encode()).hexdigest() for l in f if l.strip()}
    old.update(c['prompt_sha256'] for c in e.plan['survey']+e.plan['confirmation'])
    for h in e.plan['confirmation']:
        if h['family']==C.FAMILY:
            op=h['source']['source']['parameters'];native=D.make_case(C.FAMILY,op,{'scope':'historical renderer parity only'},policy=e.policy)
            check_prompt(native['prompt'],op);C.need(native['prompt']==h['prompt'] and abs(float(native['expected'])-float(h['expected']))<1e-12,'HISTORICAL_RENDERER_PARITY')
    seen=set();overlap=[]
    for op in C.deck(report['positions']):
        case=D.make_case(C.FAMILY,op,{'scope':'SC23C verified native forecast'},policy=e.policy);check_prompt(case['prompt'],op)
        C.need(abs(float(case['expected'])-C.mock(op))<1e-12,'NATIVE_ORACLE_PARITY')
        if case['prompt_sha256'] in old:overlap.append(case['prompt_sha256'])
        C.need(case['prompt_sha256'] not in seen,'PROMPT_COLLISION');seen.add(case['prompt_sha256'])
    C.need(not overlap,'TRAIN_OR_PRIOR_EXAM_OVERLAP:'+str(len(overlap)))
    return report,run,len(seen)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--evidence-dir',type=Path);p.add_argument('--gamer-run',type=Path);a=p.parse_args()
    C.need(not a.root.exists(),'OUTPUT_EXISTS');r,run,n=prepare(a)
    print('SC23C NATIVE PREFLIGHT',n,'questions, zero historical corpus or survey/confirmation prompt overlaps; no fit',flush=True)
    # Delegate to the already tested selection and game runner; match the sealed control.
    sys.argv=[sys.argv[0],'--root',str(a.root),'--device',a.device,'--threads',str(a.threads),'--gamer-run',str(run),'--live','--mock-report',str(FIXTURE),'--seed',str(r['seed']),'--turns',str(r['turns']),'--scenario',r['scenario']]
    if a.evidence_dir:sys.argv+=['--evidence-dir',str(a.evidence_dir)]
    C.main()
    result=D.read(a.root/'summary.json');result['preflight']={'independentPromptCount':n,'historicalPromptOverlap':0,'mockReportSHA256':D.sha(FIXTURE),'liveWrapperSHA256':D.sha(__file__)}
    if result['status']=='COMPLETE':
        native=result['native'];result['matchedFinalState']=native['finalStateHash']==r['finalStateHash'];result['matchedAllCivilizationMetrics']=native['final']==r['final'];result['matchedControlFinal']=r['final'];result['nativeGameplayParity']=result['matchedFinalState'] and result['matchedAllCivilizationMetrics'] and native['counts']['overrides']==0
        if not result['nativeGameplayParity']:result['status']='GAMEPLAY_PARITY_FAILED'
    D.save(a.root/'summary.json',result);print('SC23C FINAL',result['status'],flush=True)
if __name__=='__main__':main()
