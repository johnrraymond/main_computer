import math
import pytest
from tools import nanojev_sc23b_native_heads as B


def test_source_bound_deck_and_disjoint_plan():
    d=B.deck();p=B.make_plan(d,16,16)
    assert len(d['calibration']['positions'])==33 and len(d['holdout']['positions'])==12
    assert not {c['id'] for c in p['calibration']} & {c['id'] for c in p['holdout']}
    for c in p['calibration']+p['holdout']:
        assert c['prompt']==B.prompt(c['head'],c['operands'])
        assert c['id']==B.key(c['prompt']) and 0<=c['expected']<=1
        assert 'expected' not in c['prompt'] and 'winner' not in c['prompt']
    assert not p['productionAdmitted']


def exact_records():
    d=B.deck();p=B.make_plan(d,16,16)
    return d,[B.record(c,dict(direct_number=c['expected'],complex_number=c['expected'])) for c in p['holdout']]


def test_exact_gate_and_no_constant_or_invalid_fallback():
    d,r=exact_records();assert B.numeric_gate(r)['passGate']
    s=B.selection_gate(d,r);assert s['passGate'],s
    for a in s['arms'].values():assert a['informative']>0 and a['positions']==a['exactWinner']==12
    for x in r:x['raw']['direct_number']=.5
    assert not B.numeric_gate(r)['passGate']
    r[0]['valid']=False;r[0]['raw']['direct_number']=None
    assert not B.numeric_gate(r)['passGate']
    assert not B.selection_gate(d,r)['passGate']


def test_numerical_boundary_real_training_and_serialization(tmp_path):
    import torch
    torch.set_num_threads(1)
    # Unit witness for the *actual retained NC architecture*, not Qwen features.
    x=[[v,1.,0.,-1.,.25,.75,.1,.2] for v in [i/20 for i in range(21)]]
    y=[v[0]*.5+.25 for v in x]
    n=B.fit_head(x,y,123,200)
    assert all(not p.requires_grad for p in n.parameters())
    a=[B.outputs(n,v) for v in x];assert all(B.valid(v['direct_number']) for v in a)
    assert sum(abs(v['direct_number']-t) for v,t in zip(a,y))/len(y)<.025
    path=tmp_path/'trained.pt';torch.save(n.state_dict(),path)
    m=B.NC._numeric_head(8);m.load_state_dict(torch.load(path,weights_only=True));m.eval()
    assert B.outputs(n,x[5])==B.outputs(m,x[5])


@pytest.mark.parametrize('raw',[float('nan'),float('inf'),-.001,1.001])
def test_invalid_raw_record(raw):
    d=B.deck();c=B.make_plan(d,16,16)['holdout'][0]
    r=B.record(c,dict(direct_number=raw,complex_number=.5));assert not r['valid']
    if not math.isfinite(raw):assert r['raw']['direct_number'] is None


def test_neutral_only_and_unknown_contract():
    p=B.synthetic(1,1,'unit')[0]
    with pytest.raises(ValueError,match='NEUTRAL_ONLY'):B.prompt(p['head'],p['operands'],(2,1,1,1,1,1,1))
    with pytest.raises(ValueError,match='UNKNOWN_HEAD'):B.prompt('wide',{})


def test_native_capture_and_readout_boundary(monkeypatch):
    import torch
    from types import SimpleNamespace
    # Tiny actual Torch decoder; this is a boundary unit test, not Qwen evidence.
    class Decoder(torch.nn.Module):
        def forward(self,input_ids,attention_mask,use_cache,return_dict):
            assert not use_cache and return_dict and torch.equal(attention_mask,torch.ones_like(input_ids))
            return SimpleNamespace(last_hidden_state=torch.nn.functional.one_hot(input_ids%8,8).float())
    model=SimpleNamespace(model=Decoder(),config=SimpleNamespace(max_position_embeddings=32))
    cap=B.NativeCapture(torch,model,None,'cpu',{},lambda tok,p:([],[1,2,3],[],[]))
    net=B.NC._numeric_head(8).eval()
    for p in net.parameters():p.data.zero_()
    # Force a valid direct output from the *actual* learned numerical readout path.
    net.direct[-1].bias.data.fill_(math.asinh(-.5))
    net.complex[-1].bias.data.fill_(.4)
    engine=B.NativeEngine(cap,{B.HEADS[0]:net})
    c=B.synthetic(1,1,'unit')[0]
    assert engine(c['head'],c['operands'],B.NEUTRAL)==pytest.approx(.5,abs=1e-7)
    assert engine.calls==cap.calls==1
    net.direct[-1].bias.data.fill_(1.)
    with pytest.raises(ValueError,match='LIVE_HEAD_RANGE'):engine(c['head'],c['operands'],B.NEUTRAL)
    assert engine.calls==cap.calls==2
