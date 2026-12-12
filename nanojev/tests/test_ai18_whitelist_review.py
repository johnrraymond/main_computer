from tools import ai18_whitelist_review as W
from tools import nanojev_ai18 as Q


def record(adapter,head,family,n=4,**kw):
    m=dict(n=n,independentGroups=n,valid=n,correct=n,accuracy=1.,g1=.975,mae=.01,maxError=.02,constantHalfMAE=.2,expectedRows=n,**kw)
    return dict(adapter=adapter,status='COMPLETE',path='test',receiptSHA256='test',metrics=[dict(family=family,method=adapter+'/'+head+'/neutral',head=head,condition='neutral',identitySHA256='identity',metrics=m)])


def test_review_filters_blacklisted_heads_and_families():
    rows=[record('0122-A_bare','graph-reader',W.OBJECT),record('0122-A_bare','graph-reader','semantic/relational_binding'),record('gs03-specialists','gs03-base-geometric','forecast/component_probability'),record('gs03-specialists','gs03-lora-ridge',W.WIN)]
    out=W.review(rows,[]);assert out['newInferenceCells']==0 and not out['productionAdmitted']
    assert len(out['entries'][0]['evidence'])==1
    assert out['entries'][3]['disposition']=='RETAIN_FOR_INDEPENDENT_CONFIRMATION'
    assert not any('geometric' in r['method'] for x in out['entries'] for r in x['evidence'])


def test_insufficient_and_inferior_probability():
    r=record('gs03-specialists','gs03-lora-ridge',W.WIN,1);assert W.review([r],[])['entries'][3]['disposition']=='PROVISIONAL_INSUFFICIENT_INDEPENDENT_CASES'
    r=record('gs03-specialists','gs03-lora-ridge',W.WIN);r['metrics'][0]['metrics']['mae']=.3
    assert W.review([r],[])['entries'][3]['disposition']=='EXCLUDE_FROM_CURRENT_STRATEGIC_SHORTLIST'


def test_overlapping_pilots_not_pooled():
    r=record('0122-A_bare','graph-reader',W.OBJECT,4);s=record('0122-A_bare','graph-reader',W.OBJECT,1)
    rows=W.select_metrics([r,s],'0122-A_bare',W.OBJECT,'graph-reader');assert len(rows)==1 and rows[0]['metrics']['n']==4


def test_blocked_dual_and_missing_are_not_failures():
    x=W.review([],[])
    assert not any(e['adapter']=='dual' for e in x['entries'])
    gray=x['graylist'][0]
    assert gray['disposition']=='GRAYLIST_BLOCKED_TOKENIZER_IDENTITY'
    assert gray['checkpoints']==['qwen_numeric_dual_cutover_v2','qwen_numeric_dual_cutover_v2-restart']
    assert not gray['inferenceAuthorized'] and not gray['productionAdmitted']
    assert x['entries'][0]['disposition']=='EVIDENCE_NOT_YET_AVAILABLE'


def test_graylist_preserves_dual_blocker_and_excludes_even_positive_evidence():
    blocked=dict(adapter='dual',status='BLOCKED_OR_EXECUTION_ERROR',path='original',error='AI15_TOKENIZER_IDENTITY_MISMATCH',metrics=[])
    completed=record('dual','dual_direct','math/signed_arithmetic')
    x=W.review([blocked,completed],[])
    assert not any(e['adapter']=='dual' for e in x['entries'])
    gray=x['graylist'][0]
    assert gray['blockers']==[dict(source='original',error='AI15_TOKENIZER_IDENTITY_MISMATCH')]
    assert len(gray['evidence'])==1 and not gray['inferenceAuthorized']
    assert x['newInferenceCells']==0


def test_receipt_validation_and_partial_invocation(tmp_path):
    folder=tmp_path/'whitelist-0122-A';spec={'id':'0122-A_bare'};plan={'bindings':[spec]};Q.write(folder/'plan.json',plan)
    v=record('0122-A_bare','graph-reader',W.OBJECT);v['split']='screen';p=folder/'screen/0122-A_bare.json';rec={'key':Q.digest([Q.digest(plan),spec,'screen',None]),'sha256':Q.digest(v),'value':v};Q.write(p,rec)
    rows,errors=W.load_reports(tmp_path);assert len(rows)==1 and not errors
    rec['sha256']='bad';Q.write(p,rec);rows,errors=W.load_reports(tmp_path);assert not rows and len(errors)==1


def test_ai18k_operator_dispositions_preserve_scope_and_no_execution():
    # Even a later positive pilot cannot silently reopen an operator exclusion.
    rows=[record('rewrite-100','rewrite-vocabulary','math/signed_arithmetic'),record('vocabulary','native','math/signed_arithmetic')]
    x=W.review(rows,[])
    entries={e['adapter']:e for e in x['entries']};gray={e['adapter']:e for e in x['graylist']};black={e['adapter']:e for e in x['blacklist']}
    assert entries['taguchi']['disposition']=='RETAIN_RESEARCH_ONLY'
    assert entries['ai15-thinking-token']['disposition']=='RETAIN_RESEARCH_ONLY'
    assert set(gray)=={'dual','ai16-adaptive','rewrite-100','rewrite-200','rewrite-300','rewrite-400'}
    assert set(black)=={'vocabulary'}
    assert not (set(entries)&(set(gray)|set(black)))
    assert len(gray['rewrite-100']['evidence'])==1 and len(black['vocabulary']['evidence'])==1
    assert gray['rewrite-400']['disposition']=='GRAYLIST_BLOCKED_LINEAGE'
    assert gray['rewrite-400']['decisionEvidence']['observed']['executedCases']==0
    assert gray['rewrite-100']['decisionEvidence']['observed']['recoveryFraction'] is None
    assert 'literal recognition' in black['vocabulary']['scope']
    assert not any(e['inferenceAuthorized'] or e['productionAdmitted'] for e in [*gray.values(),*black.values(),entries['taguchi']])
    assert x['newInferenceCells']==0 and x['trainingSteps']==0
