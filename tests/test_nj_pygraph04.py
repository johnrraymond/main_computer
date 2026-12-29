import ctypes
import hashlib
import struct
import sys
from types import SimpleNamespace
import numpy as np
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

from tools.nj_pygraph import full_peer
from tools.nj_pygraph.economics import cases, qualify, Peer
from tools.nj_pygraph.gguf import WeightMap, adapt_hc_shape, canonical_layout
from tools.nj_pygraph.recurrent import make_graphs, LAYER_ZERO_PROFILE

def make_case_data():
    packets=cases([9,10,11,12])
    oracle={};verify={};score={}
    for key,claim in packets.items():
        pred=claim.copy()
        if key!="honest":
            i=int(key.split("_")[-1]);pred[i]-=1
        digests=[hashlib.sha256(str(i).encode()).hexdigest() for i in range(len(claim))]
        oracle[key]=dict(predicted=pred,row_sha256=digests)
        verify[key]=dict(predicted=pred.copy(),row_sha256=digests.copy(),decode_batches=[3])
        score[key]=dict(predicted=pred.copy(),decode_batches=[3])
    return packets,oracle,verify,score

def gate(p,o,v,s):
    return qualify(p,o,v,s,[3.,3.,3.],[1.,1.,1.],[s["honest"]]*3,8)

def test_full_gate_pass_and_failure_modes():
    p,o,v,s=make_case_data()
    assert gate(p,o,v,s)["status"]=="PASS"
    v["honest"]["row_sha256"][0]="0"*64
    assert not gate(p,o,v,s)["gates"]["all_logits_exact"]
    v["honest"]["row_sha256"][0]=o["honest"]["row_sha256"][0]
    s["mutation_2"]["predicted"]=p["mutation_2"].copy()
    assert not gate(p,o,v,s)["gates"]["all_verdicts_correct"]
    assert not gate(p,o,v,s)["gates"]["all_predictions_exact"]

def test_no_serial_fallback_passes():
    p,o,v,s=make_case_data()
    for x in s.values():x["decode_batches"]=[1,1,1]
    assert not gate(p,o,v,s)["gates"]["actual_batched_decode"]

def test_no_speedup_fails_economics():
    p,o,v,s=make_case_data()
    result=qualify(p,o,v,s,[1.]*3,[1.1]*3,[s["honest"]]*3,8)
    assert result["status"]=="BLOCKED" and not result["gates"]["warm_wall_economics"]

class FakeRuntime:
    def __init__(self):
        self.np=np;self.position=0;self.batch_size=3;self.context=32;self.ctx=object()
        self.batch=SimpleNamespace(token=[0]*3,pos=[0]*3,n_seq_id=[0]*3,
                                   seq_id=[[0] for _ in range(3)],logits=[0]*3,n_tokens=0)
        self.api=SimpleNamespace(llama_decode=self.raw_decode,llama_synchronize=lambda ctx:None,
                                 llama_get_logits_ith=lambda ctx,i:self.buffers[i])
    def reset(self):self.position=0
    @staticmethod
    def row(token):
        r=np.zeros(16,dtype=np.float32);r[(int(token)+1)%16]=1.;return r
    def prefill(self,prompt):self.position=len(prompt);return self.row(prompt[-1])
    def decode(self,tokens,all_logits=False):
        self.position+=len(tokens)
        return [self.row(t) for t in tokens]
    def raw_decode(self,ctx,b):
        self.buffers=[(ctypes.c_float*16)(*self.row(t)) for t in b.token[:b.n_tokens]]
        return 0

def test_teacher_forcing_shift_and_score_borrow():
    with patch.object(full_peer,"VOCAB",16):
        p=[2,3];c=[4,5,6,7,8]
        oracle=full_peer.evaluate(FakeRuntime(),p,c,1,True)
        batch=full_peer.evaluate(FakeRuntime(),p,c,3,True)
        score=full_peer.evaluate(FakeRuntime(),p,c,3,False)
        assert oracle["predicted"]==batch["predicted"]==score["predicted"]==c
        assert oracle["row_sha256"]==batch["row_sha256"]
        assert batch["decode_batches"]==[3,1]
        c[2]=12
        bad=full_peer.evaluate(FakeRuntime(),p,c,3,False)
        assert next(i for i,(a,b) in enumerate(zip(c,bad["predicted"])) if a!=b)==2

def test_gguf_read_only_and_reshape():
    with TemporaryDirectory() as temp:
        tmp_path=Path(temp)
        def string(s):return struct.pack("<Q",len(s))+s.encode()
        name="blk.4.hc_attn_norm.weight"
        header=b"GGUF"+struct.pack("<IQQ",3,1,0)+string(name)+struct.pack("<I Q I Q",1,8192,0,0)
        header+=bytes((-len(header))%32)
        model=tmp_path/"test.gguf";model.write_bytes(header+bytes(8192*4))
        wm=WeightMap(model)
        item=wm.item(name)
        assert item["raw"].flags.writeable is False
        reshaped=adapt_hc_shape(item,(2048,4,1,1))
        assert reshaped["strides"]==canonical_layout(0,(2048,4,1,1))
        assert reshaped["raw"] is item["raw"]
        with unittest.TestCase().assertRaises(RuntimeError):
            adapt_hc_shape(dict(item,name="unrelated.weight"),(2048,4,1,1))
        del reshaped,item
        wm.close()

def test_graph_factory_no_dll_or_model_load():
    class B:
        def __getattr__(self,n):
            if n=="g":return lambda *args:object()
            return object()
    result=make_graphs(B(),None,None,{},LAYER_ZERO_PROFILE)
    assert callable(result.RecurrentBlock) and callable(result.Embedding)

def test_peer_process_protocol():
    script=(
        'import json,sys; print("NJ "+json.dumps(dict(ready=True,vocab=248320,architecture="qwen4exp")),flush=True)\n'
        'for line in sys.stdin:\n'
        ' m=json.loads(line)\n'
        ' if m["op"]=="QUIT": break\n'
        ' print("NJ "+json.dumps(m),flush=True)\n'
    )
    with TemporaryDirectory() as d:
        with Peer([sys.executable,"-u","-c",script],Path(d)/"stderr.log",5) as peer:
            r,wall=peer.request({"op":"VERIFY","prompt_ids":[1],"tokens":[2]})
            assert r["tokens"]==[2] and wall>=0
            assert peer.p.pid>0
        assert peer.p.poll()==0

class SmokeTests(unittest.TestCase):
    def test_full_gate(self): test_full_gate_pass_and_failure_modes()
    def test_fallback(self): test_no_serial_fallback_passes()
    def test_economics(self): test_no_speedup_fails_economics()
    def test_shift(self): test_teacher_forcing_shift_and_score_borrow()
    def test_gguf(self): test_gguf_read_only_and_reshape()
    def test_factory(self): test_graph_factory_no_dll_or_model_load()
    def test_protocol(self): test_peer_process_protocol()

if __name__=="__main__": unittest.main()
