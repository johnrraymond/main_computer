"""NJLV11B exact arithmetic, causal checks and format regressions."""
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_qwen_private_verification as N
from tools import nanojev_qwen_optimized_verification as O
from tools import nanojev_qwen_optimized_kernels as K
from tools import nanojev_qwen_batched_verification as B

def quiet(*a):pass

class BatchedTests(unittest.TestCase):
    def test_prime_and_accumulator_bounds(self):
        B.prime_check()
        self.assertGreaterEqual(B.SOUNDNESS,144)
        for width in (1024,2048,3072):
            self.assertLess(2*B.bound(SimpleNamespace(q=np.empty((1,width),np.int8))),B.P)
        with self.assertRaisesRegex(ValueError,"SINGLE_FIELD_RANGE"):
            B.bound(SimpleNamespace(q=np.empty((1,16384),np.int8)))

    def test_exact_field_reference(self):
        B.startup_check()
        rng=np.random.default_rng(19)
        n=65537
        a=rng.integers(-2**34,2**34,(3,n),dtype=np.int64)
        r=rng.integers(0,B.P,(n,B.BANKS),dtype=np.int64)
        expected=np.array([[sum(int(x)*int(y) for x,y in zip(row,r[:,j]))%B.P
                            for j in range(B.BANKS)] for row in a],dtype=np.int64)
        np.testing.assert_array_equal(B.field_batch(a,B.prepare_limb(r)),expected)

    def test_batch_quant_and_attention_identical(self):
        m=N.fixture(9,64);rng=np.random.default_rng(41);t=37
        q=rng.normal(size=(t,m.heads,m.head_dim));k=rng.normal(size=(t,m.kv_heads,m.head_dim))
        v=rng.normal(size=(t,m.kv_heads,m.head_dim))
        q[0]=0;v[0,0]=0
        qi,qs=B.qbatch(q)
        for i in range(t):
            for h in range(m.heads):
                a,b=N.quant(q[i,h]);np.testing.assert_array_equal(qi[i,h],a);self.assertEqual(qs[i,h],b)
        rot=B.rotary(q,m.theta)
        for i in range(t):
            for h in range(m.heads):np.testing.assert_array_equal(rot[i,h],N.rotate(q[i,h],i,m.theta))
        worker=N.Worker(m,t,64);expected=[]
        for i in range(t):
            worker.append_kv(0,i,k[i],v[i])
            expected.append(np.concatenate([O.direct_attention(worker,0,h,i,q[i,h]) for h in range(m.heads)]))
        np.testing.assert_array_equal(B.attention(m,q,k,v),np.stack(expected))

    def test_all_modes_match_original_and_check_every_position(self):
        for seed in (3,13,23):
            m=N.fixture(seed,64);ids=[1,6,3,7,2,31,9];budget=9
            reference=N.Worker(m,len(ids)+budget-1,64)
            tokens=N.causal(m,reference,ids,budget,quiet,"ref")
            for mode in B.MODES:
                w=B.Worker(m,len(ids)+budget-1,K.Kernels("fp64",64),mode)
                self.assertEqual(N.causal(m,w,ids,budget,quiet,"worker"),tokens)
                supplied,arr=B.parse(m,ids,budget,bytes(w.frames),mode)
                self.assertEqual(supplied,tokens)
                v=B.Verifier(m,arr,mode,64)
                self.assertEqual(v.verify(ids,supplied,quiet),tokens)
                self.assertEqual(v.projected+v.direct_operations,reference.linear_count)
                self.assertEqual(v.direct_macs+sum(
                    (len(tokens) if name=="head" else len(ids)+len(tokens)-1)*weight.q.size
                    for name,weight in m.weights.items() if not B.direct(name,mode)),reference.fixed_macs)
                if mode=="token-only":
                    self.assertEqual(v.prepare_macs,0);self.assertEqual(v.projected,0)

    def test_eos_and_trace_length(self):
        m=N.fixture(27,64);ids=[2,9,11];budget=8
        tmp=N.Worker(m,len(ids)+budget-1,64);first=N.causal(m,tmp,ids,1,quiet,"reference")[0]
        m.eos={first}
        for mode in ("thin-down","token-only"):
            w=B.Worker(m,len(ids)+budget-1,K.Kernels("fp64",64),mode)
            self.assertEqual(N.causal(m,w,ids,budget,quiet,"worker"),[first])
            raw=bytes(w.frames);tokens,arr=B.parse(m,ids,budget,raw,mode)
            self.assertEqual(B.Verifier(m,arr,mode,64).verify(ids,tokens,quiet),[first])
            with self.assertRaises(ValueError):B.parse(m,ids,budget,raw[:-1],mode)
            with self.assertRaises(ValueError):B.parse(m,ids,budget,raw+b"x",mode)

    def test_report_and_token_only_scope(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"report.json"
            self.assertEqual(B.main(["--engine","fixture","--mode","thin-down","token-only",
               "--max-new-tokens","2","--output",str(p)]),0)
            r=json.loads(p.read_text());thin,tokens=r["rows"]
            self.assertTrue(thin["accepted"] and tokens["accepted"])
            self.assertEqual(thin["tokens"],tokens["tokens"])
            self.assertGreater(thin["projected_linear_operations"],0)
            self.assertGreater(thin["direct_fixed_macs"],0)
            self.assertGreaterEqual(thin["ideal_conditional_soundness_bits"],144)
            self.assertIsNone(tokens["ideal_conditional_soundness_bits"])
            self.assertTrue(tokens["full_model_recomputation"])
            self.assertFalse(r["production_admitted"])
if __name__=="__main__":unittest.main()
