import math
from tools import nanojev_sc27k_neural_ladder as N
from test_sc27h_inference_bakeoff import tensor_fixture
from test_sc27_bounded_bakeoff import fixture_precheck


def test_ladder_is_single_increment_and_counts():
    assert [p.requests for p in N.PROFILES]==[1,1,2,6,6,18,30,60,90,90]
    for a,b in zip(N.PROFILES,N.PROFILES[1:]):
        assert len([k for k,v in N.asdict(a).items() if v!=N.asdict(b)[k]])==2


def test_prompt_subset_matches_native(tmp_path,monkeypatch):
    _,_,folder,row=fixture_precheck(tmp_path,monkeypatch);items,ctx=N.K.B.precheck_workload(folder,row)
    for c in ctx.values():
        for p in N.PROFILES:
            got=list(N.requests(c['case'],c['context'],c['phase'],p));expected=N.S.prompts(c['case'],c['context'],c['phase'])
            assert len(got)==p.requests
            for q,e in got:assert q==expected[e['channel']][e['W'],e['reverse']]
    assert len({i['request'][0] for i in items if i['expected']['W']==100 and i['expected']['arm']=='neutral'})==18


def test_single_neutral_and_full_recomposition():
    case=dict(mathProbabilityX=.51,xIndex=0,yIndex=1);row=dict(id=1,gain=20,beginning=1,short=1,long=1)
    v=N.compose(case,{'phase':{100:{'neutral':-.25}}},row,'beginning',N.PROFILES[0]);assert v['aggregate']['arms']=={'neutral':N.S.D.C.bounded(.51,-.25)}
    m={c:{w:dict(neutral=.01,plus=.015,minus=-.012) for w in N.S.D.W} for c in N.S.CHANNELS}
    assert N.compose(case,m,row,'beginning',N.PROFILES[-1])==N.S.evaluate(case,m,row,'beginning')
    for p in N.PROFILES[3:-1]:
        subset={c:{w:m[c][w] for w in p.scales} for c in p.channels};a=N.compose(case,subset,row,'beginning',p)
        assert len(a['samples'])==len(p.scales) and all(math.isfinite(v['probabilityX']) for v in a['aggregate']['arms'].values())


def test_actual_tensor_batch_and_branch(monkeypatch):
    r,items,encoded=tensor_fixture(monkeypatch);neutral=[i for i in items if i['request'][1]==0];before=r.calls
    with N.precision(r,'fp32'):
        a,_=N.read_group(r,neutral,encoded)
        b=[N.read_group(r,[i],encoded)[0][0] for i in neutral]
    assert r.calls-before==6
    for x,y in zip(a,b):assert max(abs(z-q) for z,q in zip(x['logits'],y['logits']))<1e-5
    for group in N.K.make_groups(items,encoded,'branch',3):
        with N.precision(r,'fp32'):values,_=N.read_group(r,group,encoded,True)
        assert len(values)==3
