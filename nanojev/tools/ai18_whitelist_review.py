"""AI18E: read-only review of existing, faculty-specific whitelist evidence.
No model loading, training, CUDA, audit expansion or modification of receipts.
Run with the established interpreter from nanojev.
"""
from __future__ import annotations
import argparse
from pathlib import Path
from tools import nanojev_ai18 as Q

# Fixed whitelist, not discovery of every historical adapter or report.
OBJECT='semantic/object_reconstruction'
WIN='forecast/win_probability'
TRAJ='forecast/trajectory'
ROOTS=('AI18B-pilot','AI18C-retry','whitelist-0122-A','whitelist-0122-F',
       'whitelist-semantic','whitelist-semantic-retry','whitelist-semantic-recovery',
       'whitelist-gs03','whitelist-gs03-recovery',
       'whitelist-rewrite-100','whitelist-rewrite-200','whitelist-rewrite-300',
       'whitelist-rewrite-400','whitelist-vocabulary',
       'AI18C-qwen_numeric_dual_cutover_v2','AI18C-qwen_numeric_dual_cutover_v2-restart',
       'whitelist-dual-original','whitelist-dual-restart','AI18F-integrated-G1')
CANDIDATES=(
    (1,'0122-A_bare','G1 object recognition',OBJECT,'graph-reader','RETAIN_RESEARCH_ONLY'),
    (2,'semantic','Integrated G1 object recognition',OBJECT,'semantic/','RETAIN_RESEARCH_ONLY'),
    (3,'0122-F_R_attention','Alternative G1 object recognition',OBJECT,'graph-reader','RETAIN_RESEARCH_ONLY'),
    (4,'gs03-specialists','LoRA conditional win probability',WIN,'gs03-lora-ridge','PROVISIONAL'),
    (5,'gs03-specialists','Base conditional trajectory',TRAJ,'gs03-base-ridge','PROVISIONAL'),
)

# Binding operator adjudication (AI18K), not dynamically inferred from pilot scores.
# These are documented observations from the supplied AI18I report, not a claim
# that this read-only invocation has reopened or validated its raw source files.
AI18I_SOURCE = 'AI18I-remaining-expression/report.json'
AI18I_SHA256 = '1ee8a4e3d8782d7e25f0c28868906c27fc03f1f840170b992c38d83d8fe1d174'
DECISION_DOC = 'AI18_FACULTY_WHITELIST.md#ai18k--operator-adjudication'


def decision(adapter, faculty, disposition, scope, observed, **extra):
    return dict(adapter=adapter,faculty=faculty,disposition=disposition,scope=scope,
                decision='AI18K',decisionDocument=DECISION_DOC,
                decisionEvidence=dict(source=AI18I_SOURCE,sourceSHA256=AI18I_SHA256,observed=observed),
                evidence=[],blockers=[],inferenceAuthorized=False,productionAdmitted=False,**extra)


def load_reports(root):
    reports=[]; issues=[]
    for name in ROOTS:
        folder=root/name
        if not folder.exists():continue
        plan_path=folder/'plan.json'
        # A completed per-adapter receipt is sufficient even if the invocation
        # was interrupted before producing its registry summary.
        try:
            plan=Q.read(plan_path); ph=Q.digest(plan)
            for spec in plan['bindings']:
                p=folder/'screen'/(spec['id']+'.json')
                if not p.exists():continue
                receipt=Q.read(p);v=receipt['value']
                Q.need(receipt['key']==Q.digest([ph,spec,'screen',None]) and receipt['sha256']==Q.digest(v),'REVIEW_RECEIPT_DRIFT '+str(p))
                Q.need(v['adapter']==spec['id'] and v['split']=='screen','REVIEW_ADAPTER_DRIFT')
                reports.append(dict(root=name,adapter=spec['id'],path=str(p),receiptSHA256=Q.sha(p),status=v['status'],error=v.get('error'),metrics=v['metrics'],identity=v.get('identity')))
        except Exception as e:issues.append(dict(root=name,error=f'{type(e).__name__}: {e}'))
    return reports,issues


def select_metrics(reports,adapter,family,head):
    # Do not sum duplicate observations across overlapping pilots. Keep the
    # largest measured cohort per method/family; use later report on ties.
    best={}
    # The completed object-only cohort supersedes incidental one-case G1 pilot
    # observations for current disposition, without deleting the old receipts.
    if adapter=='semantic' and family==OBJECT:
        focused=[r for r in reports if r.get('root')=='AI18F-integrated-G1' and r['adapter']=='semantic' and r['status']=='COMPLETE']
        if focused:reports=focused
    for r in reports:
        if r['adapter']!=adapter or r['status']!='COMPLETE':continue
        for m in r['metrics']:
            if family is not None and m['family']!=family:continue
            if m['condition']!='neutral':continue
            if not m['head'].startswith(head):continue
            met=m['metrics'];key=(m['family'],m['method'],m.get('identitySHA256'))
            row=dict(family=m['family'],method=m['method'],identitySHA256=m.get('identitySHA256'),source=r['path'],receiptSHA256=r['receiptSHA256'],metrics={k:met.get(k) for k in ('n','independentGroups','valid','correct','accuracy','g1','g2','mae','maxError','constantHalfMAE','meanCellSeconds','expectedRows')})
            if key not in best or met['n']>=best[key]['metrics']['n']:best[key]=row
    return sorted(best.values(),key=lambda x:(x['family'],x['method'],x['identitySHA256'] or ''))


def verdict(default,family,rows):
    if not rows:return 'EVIDENCE_NOT_YET_AVAILABLE'
    if family==OBJECT:
        # Research retention, not operational admission; historical G1 evidence
        # is retained. Never extrapolate G1 performance to relational faculties.
        return 'RETAIN_RESEARCH_ONLY' if any(r['metrics']['valid']==r['metrics']['n'] and (r['metrics']['g1'] or 0)>=.95 for r in rows) else 'REVIEW_OBJECT_EVIDENCE'
    if family in (WIN,TRAJ):
        eligible=[r['metrics'] for r in rows if r['metrics']['independentGroups']>=4 and r['metrics']['n']==r['metrics']['expectedRows']]
        if not eligible:return 'PROVISIONAL_INSUFFICIENT_INDEPENDENT_CASES'
        def promising(m):
            return m['valid']==m['n'] and m['mae'] is not None and m['mae']<=.02 and m['maxError'] is not None and m['maxError']<=.05 and m['constantHalfMAE'] is not None and m['mae']<m['constantHalfMAE'] and m['accuracy']>=.95
        return 'RETAIN_FOR_INDEPENDENT_CONFIRMATION' if any(promising(m) for m in eligible) else 'EXCLUDE_FROM_CURRENT_STRATEGIC_SHORTLIST'
    # A mixed eight-row generation pilot cannot establish a faculty's competence.
    return 'PROVISIONAL_MIXED_CASE_EVIDENCE_ONLY'


def review(reports,issues):
    entries=[]
    for rank,adapter,label,family,head,default in CANDIDATES:
        rows=select_metrics(reports,adapter,family,head)
        errors=[dict(source=r['path'],error=r['error']) for r in reports if r['adapter']==adapter and r['status']!='COMPLETE']
        entries.append(dict(rank=rank,adapter=adapter,faculty=label,scope=family,disposition=verdict(default,family,rows),evidence=rows,blockers=errors,productionAdmitted=False))
    # Operator-directed graylist: retain evidence, not a ranked test candidate.
    graylist=[dict(adapter='dual',faculty='Numeric Dual next reduction',
                   checkpoints=['qwen_numeric_dual_cutover_v2','qwen_numeric_dual_cutover_v2-restart'],
                   disposition='GRAYLIST_BLOCKED_TOKENIZER_IDENTITY',
                   reason='Neither checkpoint reached native inference; competence and strategic utility are unestablished.',
                   evidence=select_metrics(reports,'dual',None,'dual_'),
                   blockers=[dict(source=r['path'],error=r['error']) for r in reports if r['adapter']=='dual' and r['status']!='COMPLETE'],
                   inferenceAuthorized=False,productionAdmitted=False)]
    entries.append(decision('ai15-thinking-token','AI15 thinking-token conditioning','RETAIN_RESEARCH_ONLY',
                            'Selected game-family native vocabulary improvement',
                            dict(neutral='5/84',replicates=['31/84','35/84'],correctedBoth=24),rank=6))
    entries.append(decision('taguchi','Taguchi conditioning composition','RETAIN_RESEARCH_ONLY',
                            'L8-selected multifactor conditioning only; not independent SC22 shim control',
                            dict(neutral='5/84',replicates=['31/84','35/84'],correctedBoth=24,
                                 sc22aUnseen='7/8',sc22bNativeUnseen='6/20'),rank=7))
    graylist.append(decision('ai16-adaptive','AI16 adaptive addressing','GRAYLIST_INSUFFICIENT_EVIDENCE',
                             'Adaptive superiority; fixed addressing remains retained',
                             dict(vocabularyFixed=56,vocabularyNearest=52,vocabularyRidge=57,vocabularyN=372,
                                  semanticFixed=15,semanticRidge=13,semanticN=32,wideExact=0,wideN=292)))
    for step,choices in ((100,7),(200,7),(300,8),(400,None)):
        adapter='rewrite-'+str(step)
        observed=dict(choices=choices,freeCorrect=0 if choices is not None else None,
                      executedCases=12 if choices is not None else 0,
                      recoveryFraction=None,damageCases=0 if choices is not None else None)
        item=decision(adapter,'Recovered native inference step '+str(step),
                      'GRAYLIST_BLOCKED_LINEAGE' if step==400 else 'GRAYLIST_RECOVERY_UNRESOLVED',
                      'Recovered native inference; not recovery tooling',observed,checkpoints=[str(step)])
        item['evidence']=select_metrics(reports,adapter,None,'rewrite-vocabulary')
        item['blockers']=[dict(source=x['path'],error=x['error']) for x in reports if x['adapter']==adapter and x['status']!='COMPLETE']
        if step==400:item['blockers'].append(dict(source=AI18I_SOURCE,error='Missing g1-g2-geometric-prediction-0144/result.json'))
        graylist.append(item)
    native=decision('vocabulary','Native unconditioned mathematical vocabulary','BLACKLIST_TESTED_UNCONDITIONED_MATH',
                    'Unconditioned mathematical/strategic substitution only; not literal recognition or conditioned AI15',
                    dict(ai15Math='6/80',ai15Game='10/292',ai15Total='16/372',ai16Neutral='15/372'))
    native['evidence']=select_metrics(reports,'vocabulary',None,'')
    blacklist=[native]
    return dict(status='WHITELIST_EVIDENCE_REVIEW',trainingSteps=0,newInferenceCells=0,productionAdmitted=False,entries=entries,graylist=graylist,blacklist=blacklist,receiptIssues=issues,conditioning=dict(disposition='NOT_ADMITTED_NO_QUALIFIED_NEUTRAL_STRATEGIC_ROUTE',scope=['AI15 thinking tokens','AI16 fixed addresses','Taguchi composition'],graylisted=['AI16 adaptive addresses']),notes=['Pilot gate flags and in-sample fitted constants are not used. Fixed 0.5 comparison applies to probability outputs.','No pooling of repeated questions across overlapping pilot roots.','Research shortlist only; no independent confirmation or production admission.','No new inference authorized by this report. Missing evidence remains missing.'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--reports',type=Path,default=Q.REPORTS/'nanojev_ai18');a=p.parse_args(argv)
    root=a.reports.resolve();Q.need(root.is_dir(),'REPORT_DIRECTORY_MISSING');Q.need(Q.REPORTS.resolve() in root.parents,'OUTPUT_SCOPE_USE_RUNTIME_REPORTS')
    reports,issues=load_reports(root);result=review(reports,issues);out=root/'whitelist-review.json';Q.write(out,result)
    for x in result['entries']:
        print(f"{x['rank']}. {x['faculty']}: {x['disposition']}",flush=True)
        for r in x['evidence']:
            m=r['metrics'];print(f"  {r['method']} | {r['family']} | {m['correct']}/{m['n']} correct | G1={m['g1']} MAE={m['mae']} half={m['constantHalfMAE']}",flush=True)
    for x in result['graylist']:
        print(f"GRAYLIST: {x['faculty']}: {x['disposition']} | {', '.join(x.get('checkpoints',[]))}",flush=True)
    for x in result['blacklist']:
        print(f"BLACKLIST: {x['faculty']}: {x['disposition']}",flush=True)
    for e in issues:print('RECEIPT ISSUE',e,flush=True)
    print('NEW INFERENCE CELLS: 0 | REPORT:',out,flush=True)

if __name__=='__main__':main()
