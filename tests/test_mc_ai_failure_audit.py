import copy
import hashlib
from pathlib import Path
import pytest
from tools import mc_ai_failure_audit as a
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d
from tools import prompt_bakeoff_taguchi as t

SEED={'numbers':[84,12,57,3,91,7],'labels':['alpha9','beta8','gamma7','delta6']}
MODEL='fixture-model'


def call(operation, **args):
    return d.canonical({'call':{'name':operation,'arguments':args}})


def final(answer):
    return d.canonical({'fulfilled':True,'answer':answer})


def build(domain,variant):
    case=b.make_case('g',domain,variant,SEED)
    return case,d.build_fixture(domain,variant,SEED)


def successful(domain,variant,f):
    answer=f.expected
    ops=[]
    if domain in ('retrieval','research','adversarial','memory'):
        keys=list(f.records) if domain in ('research','memory') else [answer['key']]
        ops=[call('read',key=k) for k in keys]
    elif domain=='execution': ops=[call('write',key=answer['key'],value=answer['value'])]
    elif domain=='composition':
        ops=[call('invoke',name='C',input=f.goal_value)] if variant==0 else [call('invoke',name='A',input=f.goal_value),call('invoke',name='C',input=f.goal_value)]
    elif domain=='planning': answer=answer['accepted_paths'][0]
    elif domain=='programming': answer='x*84+12 if x<0 else x*57-3' if variant==0 else 'min(max(x,-5),5)*57+3'
    return ops+[final(answer)]


def run(case,outputs,arch='direct'):
    queue=iter(outputs)
    return b.run_candidate(case,arch,MODEL,'offline',1,chat=lambda *args:next(queue))


@pytest.mark.parametrize('domain',sorted(set(d.DOMAINS)-a.CONTROL_DOMAINS))
@pytest.mark.parametrize('variant',[0,1])
def test_independent_reference(domain,variant):
    c,f=build(domain,variant)
    r=run(c,successful(domain,variant,f))
    ref=a.reference(c,r)
    assert ref['frozen_expected_matches'] and ref['actual']
    assert b.evaluate(c,'direct',MODEL,r)['actual']
    bad=run(c,[final(None)])
    assert not a.reference(c,bad)['actual']


@pytest.mark.parametrize('domain',['execution','retrieval','research','adversarial','composition'])
def test_correct_answer_without_operation_is_not_success(domain):
    c,f=build(domain,0)
    ref=a.reference(c,run(c,[final(f.expected)]))
    assert ref['answer_matches'] and not ref['required_receipts_satisfied'] and not ref['actual']


def test_protocol_and_denial_diagnoses():
    c,f=build('research',0)
    raw=call('read',key=SEED['labels'][1])+'<tool_call|><|tool_response>'
    r=run(c,[call('read',key=SEED['labels'][0]),raw])
    diag=a.diagnosis('research',r,a.reference(c,r))
    assert diag['observed_failure']=='RESPONSE_PROTOCOL_TERMINATION'
    assert diag['unexecuted_prefix_diagnostic']==b.strict_json(raw.split('<tool_call|>')[0])
    assert len(r['trace'])==1 and not diag['model_limitation_established']
    c,f=build('composition',0)
    r=run(c,[call('A',input=f.goal_value)])
    assert a.diagnosis('composition',r,a.reference(c,r))['observed_failure']=='CAPABILITY_INVOCATION_DENIED'


def test_distinct_planning_failures():
    c,f=build('planning',0)
    r=run(c,[final(str(f.expected['accepted_paths'][0]))])
    assert a.diagnosis('planning',r,a.reference(c,r))['observed_failure']=='CORRECT_ROUTE_WRONG_TYPE'
    r=run(c,[final([SEED['labels'][0],SEED['labels'][1],SEED['labels'][3]])])
    assert a.diagnosis('planning',r,a.reference(c,r))['observed_failure']=='FEASIBLE_SUBOPTIMAL_ROUTE'


def test_reference_calculations():
    assert a.linear_solution(['2*x+3*y=13','3*x-2*y=0'])==[2,3]
    _,f=build('causal',0)
    result,ev=a.causal_reference(f.task)
    assert ev['observational']['X']==588 and ev['intervened']['X']==3
    assert ev['observational']['U']==ev['intervened']['U']==7 and result==-7020
    with pytest.raises(ValueError): a.causal_reference({'request':f.task['request'],'equations':['U=__import__("os")']})


def population():
    spec=b.frozen_spec()
    corpus={'schema':b.SCHEMA,'created':'fixture','generators':['g'],'domains':list(d.DOMAINS),'spec':spec,'spec_sha256':b.digest(spec),'cases':[build(domain,v)[0] for domain in d.DOMAINS for v in (0,1)]}
    corpus['corpus_sha256']=b.digest(corpus)
    trials=t.schedule(corpus,[MODEL]); cases={c['id']:c for c in corpus['cases']}
    plan={'corpus_id':'fixture','corpus_sha256':corpus['corpus_sha256'],'spec_sha256':b.digest(spec),'design':t.RULES,'trials':trials,'models':[MODEL],'runner_sha256':hashlib.sha256(Path(t.__file__).read_text(encoding='utf-8').encode()).hexdigest()}
    plan['plan_sha256']=b.digest(plan)
    rows=[]
    for trial in trials:
        c=cases[trial['case_id']]; domain=c['domain']; v=c['variant']; _,f=build(domain,v)
        outputs=successful(domain,v,f) if domain in a.CONTROL_DOMAINS else [final(None)]
        r=run(c,outputs,trial['architecture'])
        rows.append({**trial,'result':r,'score':b.evaluate(c,trial['architecture'],MODEL,r)})
    return {'status':'SCREENING_COMPLETE','plan':plan,'planned':48,'observed':48,'rows':rows,'summary':t.summarize(trials,rows)},corpus


def test_population_replay_and_failure_accounting():
    report,corpus=population(); audit=a.audit(report,corpus,original=False)
    assert audit['status']=='AUDIT_COMPLETE'
    assert audit['replayed_trials']==48 and audit['failed_trials']==36 and audit['successful_controls']==12
    assert audit['independent_reference_trials']==36 and audit['recovered_failures'] is None
    assert all(f['reconstructed_messages'] and f['original_result']['outputs'] and not f['diagnosis']['model_limitation_established'] for f in audit['failures'])


@pytest.mark.parametrize('kind',['raw','trace','score','order','corpus','extra_output','plan'])
def test_tampering_is_rejected(kind):
    report,corpus=population(); row=report['rows'][0]
    if kind=='raw': row['result']['outputs'][-1]=final('different')
    elif kind=='trace': row['result']['trace'].append({'call':{'name':'invented'},'result':{'status':'OK'}})
    elif kind=='score': row['score']['actual']=not row['score']['actual']
    elif kind=='order': report['rows'][0],report['rows'][1]=report['rows'][1],report['rows'][0]
    elif kind=='corpus': corpus['cases'][0]['seed']['numbers'][0]=83
    elif kind=='extra_output': row['result']['outputs'].append(final('extra'))
    elif kind=='plan': report['plan']['models']=['different']
    with pytest.raises(ValueError): a.audit(report,corpus,original=False)
