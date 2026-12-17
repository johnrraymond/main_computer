from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import baseline as b
import ablation as a
from test_baseline import fixture
import pytest

@pytest.mark.parametrize('k,remove',[(8,True),(4,False),(4,True)])
def test_ablation_payload(tmp_path,k,remove):
    src=tmp_path/'donor.gguf';dst=tmp_path/'arm.gguf';meta,ts,raw=fixture(src);before=b.sha(src);h=b.read_header(src)
    ids=a.selections(src,h,k);r=a.export(src,dst,h,k,remove,ids,True);c=b.read_header(dst)
    assert b.sha(src)==before
    assert c.kv['tokenizer.ggml.tokens'].raw==meta['tokenizer.ggml.tokens'].raw
    assert b.scalar(c.kv,'qwen4exp.expert_count')==k
    assert ('qwen4exp.ple.ngram_size' not in c.kv)==remove
    assert ('per_layer_token_embd.weight' not in {t.name for t in c.tensors})==remove
    assert r['actual_file_bytes']==dst.stat().st_size
    for t in c.tensors:
        m=b.EXPERT.fullmatch(t.name) or b.ROUTER.fullmatch(t.name)
        expected=raw[t.name]
        if m:
            stride=len(expected)//8;expected=b''.join(expected[i*stride:(i+1)*stride] for i in ids[int(m[1])])
        with dst.open('rb') as f:f.seek(c.data_start+t.offset);assert f.read(t.size)==expected


def test_existing_combined_matches_prior_layout(tmp_path):
    src=tmp_path/'donor.gguf';dst=tmp_path/'baseline.gguf';fixture(src);h=b.read_header(src)
    b.export(src,dst,b.layout(h,4)[2]);head,ts,size,_=a.layout(h,4,True);ids=a.selections(src,h,4)
    assert a.verify_payload(src,dst,h,head,ts,size,ids)['verified_payload_bytes']>0
    with dst.open('r+b') as f:f.seek(len(head)+ts[0].offset);v=f.read(1);f.seek(-1,1);f.write(bytes([v[0]^1]))
    with pytest.raises(ValueError,match='Payload mismatch'):a.verify_payload(src,dst,h,head,ts,size,ids)

@pytest.mark.parametrize('p,e,both,want',[(False,True,False,'PLE_REMOVAL_ALONE_FAILS'),(True,False,False,'EXPERT_PRUNING_ALONE_FAILS'),(False,False,False,'BOTH_SINGLE_ABLATIONS_FAIL'),(True,True,False,'COMBINED_FAILURE_ONLY'),(True,True,True,'ALL_ARMS_PASS_COHERENCE')])
def test_interpret(p,e,both,want):
    g=lambda x:dict(raw_gate=x,chat_gate=x)
    assert a.interpret(dict(donor=g(True),ple_removed_only=g(p),experts_pruned_only=g(e),combined_7gb=g(both)))==want

def test_missing_control_and_raw_only():
    assert a.interpret({})=='DONOR_CONTROL_NOT_ESTABLISHED'
    assert a.interpret({'donor':dict(raw_gate=True,chat_gate=True)})=='INCOMPLETE_ABLATION'
    assert a.interpret({k:dict(raw_gate=True,chat_gate=False) for k in ['donor','ple_removed_only','experts_pruned_only','combined_7gb']})=='ALL_ARMS_PASS_COHERENCE'

def test_probes():
    assert a.matches(' 4. ',a.PROBES[0][2])
    assert not a.matches(' 42 ',a.PROBES[0][2])
    assert a.matches('Paris',a.CHAT[1][2])
    assert not a.matches('Paris Paris',a.CHAT[1][2])
