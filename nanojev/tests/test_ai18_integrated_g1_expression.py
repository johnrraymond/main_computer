import contextlib
from pathlib import Path
import pytest
from tools import ai18_integrated_g1_expression as E
from tools import ai18_whitelist_review as W
from tools import nanojev_gamer_v1_graph_corpus as C
from tools import nanojev_ai18 as Q


def deck():
    return E.make_deck(set(),C.allocation,C.CHALLENGE_WORDS)


def test_fresh_bounded_author_deck_and_exclusion():
    p,a=deck();assert len(p)==len(a)==32
    assert len({c['id'] for c in p})==32
    assert sum(c['complexity']==1 for c in p)==16
    assert all(c['family']=='object_reconstruction' and 'expected' not in c and 'graph' not in c and 'objects' not in c for c in p)
    assert (p,a)==deck()
    p2,a2=E.make_deck({c['id'] for c in p},C.allocation,C.CHALLENGE_WORDS)
    assert not {c['id'] for c in p}&{c['id'] for c in p2}
    assert all(E.object_set(r['objects'],c['prompt']) for r,c in zip(a,p))


def test_complete_mock_execution_receipt_and_resume(tmp_path):
    p,a=deck();plan={'bindings':[E.SPEC],'answersSHA256':Q.digest(a)}
    Q.write(tmp_path/'answers.SECRET.json',a)
    Q.write(tmp_path/'plan.json',plan)
    calls=[];gold={r['id']:r['objects'] for r in a}
    @contextlib.contextmanager
    def opener():
        def predict(c):
            assert set(c)=={'prompt','id'};calls.append(c['id'])
            return {'routes':{k:gold[c['id']] if k!='original_frozen' else [] for k in E.ROUTES},'decoderErrors':{}}
        yield {'frozen':'mock'},predict
    ident,rows=E.run_predictions(tmp_path,plan,p,opener)
    r=E.finish(tmp_path,plan,p,ident,rows)
    assert len(calls)==32 and r['metrics']['0114_full']['g1']==1 and r['metrics']['0115_selected']['correct']==32
    assert r['metrics']['original_frozen']['g1']==0
    assert r['disposition']=='RETAIN_RESEARCH_ONLY' and not r['productionAdmitted']
    assert len(Q.read(tmp_path/'screen'/'semantic.json')['value']['metrics'])==2
    ident2,rows2=E.run_predictions(tmp_path,plan,p,opener)
    assert len(calls)==32 and ident2==ident and rows2==rows
    assert E.finish(tmp_path,plan,p,ident2,rows2)==r


def test_interruption_resumes_only_missing_cells(tmp_path):
    p,a=deck();gold={r['id']:r['objects'] for r in a};calls=[]
    @contextlib.contextmanager
    def broken():
        def predict(c):
            calls.append(c['id'])
            if len(calls)==3:raise KeyboardInterrupt()
            return {'routes':{k:gold[c['id']] for k in E.ROUTES},'decoderErrors':{}}
        yield {'frozen':'mock'},predict
    with pytest.raises(KeyboardInterrupt):E.run_predictions(tmp_path,{},p,broken)
    assert not (tmp_path/'predictions.json').exists()
    resumed=[]
    @contextlib.contextmanager
    def good():
        def predict(c):
            resumed.append(c['id']);return {'routes':{k:gold[c['id']] for k in E.ROUTES},'decoderErrors':{}}
        yield {'frozen':'mock'},predict
    E.run_predictions(tmp_path,{},p,good)
    assert resumed==[c['id'] for c in p[2:]]


def test_invalid_output_and_partial_are_not_passing():
    p,a=deck();rows=[{'id':c['id'],'seconds':1.,'result':{'routes':{k:r['objects'] for k in E.ROUTES},'decoderErrors':{}}} for c,r in zip(p,a)]
    rows[0]['result']['routes']['0114_full']=[[0,100000,'actor']]
    result=E.score_routes(p,a,rows)
    assert result['0114_full']['valid']==31 and result['0114_full']['researchDisposition']=='BELOW_RESEARCH_RETENTION_THRESHOLD'
    assert result['0115_selected']['researchDisposition']=='RETAIN_RESEARCH_ONLY'
    with pytest.raises(ValueError):E.score_routes(p,a,rows[:-1])


def test_targeted_receipt_supersedes_incidental_positive_evidence(tmp_path):
    root=tmp_path/'AI18F-integrated-G1';root.mkdir();p,a=deck();plan={'bindings':[E.SPEC],'answersSHA256':Q.digest(a)}
    Q.write(root/'answers.SECRET.json',a);Q.write(root/'plan.json',plan)
    rows=[{'id':c['id'],'seconds':1.,'result':{'routes':{k:[] for k in E.ROUTES},'decoderErrors':{}}} for c in p]
    E.finish(root,plan,p,{'mock':True},rows)
    reports,errors=W.load_reports(tmp_path);assert not errors and len(reports)==1
    old={'root':'AI18C-retry','adapter':'semantic','status':'COMPLETE','path':'old','receiptSHA256':'old','metrics':[dict(family=W.OBJECT,method='semantic/semantic/0115_selected/new_integrated/neutral',head='semantic/0115_selected/new_integrated',condition='neutral',metrics=dict(n=1,valid=1,g1=1.))]}
    entry=W.review([old]+reports,[])['entries'][1]
    assert entry['disposition']=='REVIEW_OBJECT_EVIDENCE' and len(entry['evidence'])==2
    assert all(r['metrics']['n']==32 for r in entry['evidence'])


def test_source_and_answer_seals(tmp_path,monkeypatch):
    monkeypatch.setattr(E,'source_fingerprint',lambda:{'source':'test'})
    plan,p=E.prepare(tmp_path,'cpu',Path('root'),set(),[])
    assert E.prepare(tmp_path,'cpu',Path('root'),set(),[])==(plan,p)
    bad=Q.read(tmp_path/'prompts.json');bad[0]['prompt']+=' changed';Q.write(tmp_path/'prompts.json',bad)
    with pytest.raises(ValueError,match='G1_PROMPT_DRIFT'):E.prepare(tmp_path,'cpu',Path('root'),set(),[])


def test_g1_routes_reuse_frozen_policies_without_endpoint_or_g2_execution():
    from types import SimpleNamespace as S
    import torch
    full={'id':'full'};selected={'id':'selected'};calls=[]
    def capture(comp,net,p,hs):
        calls.append(('reader',net,tuple(hs[0].shape)))
        return {'selected':[{'object':[0,1,'actor']}],'decode_error':None}
    def predict(prompt,ev,spec):
        calls.append(('policy',spec['id']))
        return ({(0,1,'actor')} if spec==full else {(0,1,'actor'),(2,3,'action')}),{}
    I=S(m=S(ARMS={'original_frozen':('original',(0,),None),'second':('S',(1,),None)}),f=S(BASE='original_frozen',objects=lambda seq:{tuple(x) for x in seq},sorted_objects=lambda seq:[list(x) for x in sorted(seq)]),capture_probe_reader=capture,G=S(predict_objects=predict),lab=S(BASE_SPEC=full))
    out=E.extract_g1(I,None,{'original_frozen':'a','second':'b'},{'original_0':torch.zeros(3,4),'S_1':torch.ones(3,4)},{'prompt':'a b'},selected,'cpu',torch)
    assert out['routes']['0114_full']==out['routes']['original_frozen']==[[0,1,'actor']]
    assert out['routes']['0115_selected']==[[0,1,'actor'],[2,3,'action']]
    assert calls==[('reader','a',(3,4)),('reader','b',(3,4)),('policy','full'),('policy','selected')]
