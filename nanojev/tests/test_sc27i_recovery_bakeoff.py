import copy,json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc27i_recovery_bakeoff as I
from test_sc27h_inference_bakeoff import tensor_fixture
from test_sc27_bounded_bakeoff import fixture_precheck


def test_compact_preserves_full_payload(tmp_path,monkeypatch):
    _,_,folder,row=fixture_precheck(tmp_path,monkeypatch);items,contexts=I.B.precheck_workload(folder,row)
    for i in items[::3]:
        e=i['expected'];c=contexts[e['id']];q=I.compact_prompt(c['case'],c['context'],c['phase'],e['channel'],e['W'],e['reverse'],'records')
        assert c['case']['objective'] in q
        obs,tail=q.split('Observations: ')[1].split('. Options are ');assert json.loads(obs)==I.S.D.scaled(c['context'],e['W'])
        x,y=tail.split('. A: ')[1].split('. B: ');y=y.split('. Answer A or B.')[0]
        for got,side in zip((x,y),('y','x') if e['reverse'] else ('x','y')):
            order,meaning,law,forecasts=json.loads(got);expected=c['context'][side]
            assert (order,meaning,law)==(expected['order'],expected['meaning'],expected['fixedLaw'])
            assert forecasts==[[h['hypothesis'],h['checkpoints'][:1] if e['channel']=='short' else h['checkpoints']] for h in expected['referenceForecast']]
    a=I.sampling_audit(contexts,row);assert [x['requestsPerPair'] for x in a]==[18,54,30,60,60];assert all(not x['admission'] for x in a)


def test_competence_gate_not_just_pair_winner(tmp_path,monkeypatch):
    _,_,folder,row=fixture_precheck(tmp_path,monkeypatch);items,contexts=I.B.precheck_workload(folder,row)
    # Fixture hashes correspond to original strings rather than real tokenizer.
    enc={i['index']:(i['request'][0],i['expected']['labelTokenIDs']) for i in items};ref={i['index']:i['expected'] for i in items}
    assert I.compare(items,ref,ref,contexts,row,enc)['researchGatePassed']
    vals=copy.deepcopy(ref)
    for i in items:
        if i['expected']['arm']=='plus' and i['expected']['channel']=='short':vals[i['index']]['logits'][0]+=1 if not i['expected']['reverse'] else -1
    bad=I.compare(items,vals,ref,contexts,row,enc);assert not bad['researchGatePassed'] and bad['maxChannelPPError']>0
    changed=copy.deepcopy(ref);enc2={k:(v[0]+' changed',v[1]) for k,v in enc.items()}
    for k,v in changed.items():v['inputSHA256']=I.H.digest(enc2[k][0])
    assert not I.compare(items,changed,ref,contexts,row,enc2)['researchGatePassed']
    assert I.compare(items,changed,ref,contexts,row,enc2,True)['researchGatePassed']


def test_mixed_autocast_actual_cpu_and_cleanup(monkeypatch):
    r,items,enc=tensor_fixture(monkeypatch);torch=r.torch
    for mode in ('fp32','bf16','bf16-prefix','bf16-suffix'):
        with I.execution(r,mode,'default') as meta:
            for g in I.K.make_groups(items,enc,'branch',3):
                vals,_,_=I.K.branch(r,g,enc);assert len(vals)==3
            assert meta['parameterDtype']=='torch.float32' and meta['residualDtypes']
        assert not any(l._forward_hooks or l._forward_pre_hooks for l in r.model.model.layers)
    old=torch.get_float32_matmul_precision()
    with pytest.raises(RuntimeError):
        with I.execution(r,'bf16-prefix','default'):raise RuntimeError('interrupt')
    assert torch.get_float32_matmul_precision()==old


def test_measure_resumes_and_uses_exact_triplets(tmp_path,monkeypatch):
    r,items,enc=tensor_fixture(monkeypatch);contexts={str(j):{} for j in range(3)}
    # Native test helper does not need textual context when original prompt used.
    monkeypatch.setattr(I,'encode',lambda *a:(enc,.01))
    original=I.K.branch;n=[0]
    def interrupted(*args):
        n[0]+=1
        if n[0]==3:raise KeyboardInterrupt
        return original(*args)
    monkeypatch.setattr(I.K,'branch',interrupted)
    with pytest.raises(KeyboardInterrupt):I.measure(r,items,contexts,'original','fp32','default',tmp_path)
    assert len(I.B.read_json(tmp_path/'checkpoint.json')['batches'])==1
    monkeypatch.setattr(I.K,'branch',original)
    res,vals,_=I.measure(r,items,contexts,'original','fp32','default',tmp_path);assert res['status']=='MEASURED' and len(vals)==9
    before=r.calls;assert I.measure(r,items,contexts,'original','fp32','default',tmp_path)[0]==res;assert r.calls==before
