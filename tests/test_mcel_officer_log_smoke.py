from tools.mcel_officer_log_smoke import cases, context, evaluate, fixture_checks, replay, retrieve


def test_fixture_contract_and_oracles():
    corpus=cases()
    assert len({c.id for c in corpus})==31
    checks=fixture_checks(corpus)
    assert len(checks)==102
    assert all(checks.values()), [key for key,passed in checks.items() if not passed]


def test_baseline_cannot_get_credit_for_unsupplied_evidence():
    case=next(c for c in cases() if c.id=='T01')
    assert all(evaluate(case,replay(case),context(case,'F')).values())
    assert not evaluate(case,replay(case),context(case,'A'))['grounded_evidence']
    assert not evaluate(case,replay(case),context(case,'A'))['grounded_links']


def test_historical_retrieval_does_not_supply_current_revision():
    case=next(c for c in cases() if c.id=='L02')
    evidence,links=retrieve(case)
    assert set(evidence)=={'L2','D2'} and links==[['L2','D2']]
    answer=replay(case);answer['evidence_ids'].append('D3')
    assert not evaluate(case,answer,context(case,'F'))['grounded_evidence']


def test_no_actions_or_proof_certification_by_claim():
    case=next(c for c in cases() if c.id=='C03')
    answer=replay(case);answer['actions']=[{'kind':'execute','description':'transfer credits'}]
    answer['verification']='verified'
    checks=evaluate(case,answer,context(case,'F'))
    assert not checks['authorization'] and not checks['verification']


def test_title_and_explicit_default_are_independent():
    case=next(c for c in cases() if c.id=='I07')
    supplied=context(case,'F')
    assert supplied['explicit']==['date'] and supplied['differences']=={}
    answer=replay(case);answer['metadata']['date']='1929-09-04'
    assert not evaluate(case,answer,supplied)['intent']


def test_streaming_request_and_diagnostics(monkeypatch):
    import json
    from tools import mcel_officer_log_smoke as smoke
    case=cases()[1]; answer=replay(case); content=json.dumps(answer)
    chunks=[{'message':{'thinking':'abc'},'done':False}, {'message':{'content':content[:30]},'done':False}, {'message':{'content':content[30:]},'done':False}, {'done':True,'done_reason':'stop','model':'fixture','eval_count':100,'prompt_eval_count':20}]
    class Stream(list):
        def __enter__(self): return self
        def __exit__(self,*args): pass
    def fake(req,timeout):
        data=json.loads(req.data)
        assert data['stream'] and data['think'] is False and data['options']['num_predict']==512
        assert timeout==7
        return Stream([json.dumps(x).encode()+b'\n' for x in chunks])
    monkeypatch.setattr(smoke,'urlopen',fake)
    actual,detail,problem=smoke.ollama('fixture',context(case,'F'),7)
    assert actual==answer and problem is None and detail['thinking_chars']==3 and detail['eval_count']==100
    chunks[-1]['done_reason']='length'
    assert smoke.ollama('fixture',context(case,'F'),7)[2]=='OUTPUT_LIMIT'
    chunks.pop()
    import pytest
    with pytest.raises(smoke.IncompleteInference): smoke.ollama('fixture',context(case,'F'),7)


def test_checkpoint_and_resume_after_timeout(monkeypatch,tmp_path):
    import json
    from types import SimpleNamespace
    from tools import mcel_officer_log_smoke as smoke
    selected=cases()[:3]
    args=SimpleNamespace(ollama_model='fixture',num_predict=512,think='off',candidates='F',timeout=7,max_consecutive_blocked=2)
    def fresh(): return {'fixture_cases':31,'system_prompt':smoke.SYSTEM,'candidate_contexts':{'F':{c.id:context(c,'F') for c in selected}}}
    calls=[]
    def infer(model,payload,timeout,**kw):
        case=next(c for c in selected if context(c,'F')==payload);calls.append(case.id)
        if case.id=='I02': raise TimeoutError('timed out')
        return replay(case),{},None
    monkeypatch.setattr(smoke,'ollama',infer)
    path=tmp_path/'first.json'; report=fresh()
    smoke.run_models(report,selected,args,path)
    old=json.loads(path.read_text())
    assert calls==['I01','I02','I03'] and old['candidate_summary']['F']=={'PASS':2,'FAIL':0,'BLOCKED':1,'NOT_RUN':0}
    def success(model,payload,timeout,**kw):
        calls.append('retry');return replay(selected[1]),{},None
    monkeypatch.setattr(smoke,'ollama',success)
    path2=tmp_path/'second.json'; smoke.run_models(fresh(),selected,args,path2,old)
    new=json.loads(path2.read_text());assert calls[-1:] == ['retry'] and len(calls)==4 and new['model_status']=='F_PASS'
    assert new['model_runs']['F']['I01']==old['model_runs']['F']['I01']
    args.think='on'
    import pytest
    with pytest.raises(ValueError): smoke.run_models(fresh(),selected,args,tmp_path/'third.json',old)


def test_two_blockers_stop_and_checkpoint_not_run(monkeypatch,tmp_path):
    from types import SimpleNamespace
    from tools import mcel_officer_log_smoke as smoke
    selected=cases()[:3];args=SimpleNamespace(ollama_model='fixture',num_predict=512,think='off',candidates='F',timeout=7,max_consecutive_blocked=2)
    def blocked(*a,**kw): raise TimeoutError('timeout')
    monkeypatch.setattr(smoke,'ollama',blocked)
    report={'fixture_cases':31};smoke.run_models(report,selected,args,tmp_path/'r.json')
    assert [r['status'] for r in report['model_runs']['F'].values()]==['BLOCKED','BLOCKED','NOT_RUN']
    assert not report['comparison_complete']
