"""Exact equivalence and bounded transport tests for NJLV11A."""
import importlib.util
import os
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
from tools import nanojev_qwen_private_verification as N
from tools import nanojev_qwen_optimized_verification as O
from tools import nanojev_qwen_optimized_kernels as K

def quiet(*a):pass

def filtered(wire,mode):
    out=bytearray();i=0
    while i<len(wire):
        nt,n,s=struct.unpack_from("<HIB",wire,i)
        start=i+7+nt;end=start+n*s;tag=wire[i+7:start]
        if not (mode!="projected" and tag.endswith((b"/score",b"/att"))) and not (
                mode=="direct-attention-head" and tag==b"head"):
            out.extend(wire[i:end])
        i=end
    return bytes(out)

class OptimizedTests(unittest.TestCase):
    def setUp(self):
        self.m=N.fixture(23,64);self.ids=[1,8,15,33,5];self.budget=7

    def test_kernels(self):
        for kind in ("fp64","split"):
            K.Kernels(kind,64).check()
        rng=np.random.default_rng(81)
        w=rng.integers(-127,128,(601,1031),dtype=np.int8)
        x=rng.integers(-N.A,N.A+1,(1031,),dtype=np.int64)
        np.testing.assert_array_equal(K.split_gemv(w,x,64),w.astype(np.int64)@x)

    def test_cached_worker_exact_and_budget(self):
        k=K.Kernels("cached-fp64",64,cache_mib=4)
        k.check()
        self.assertEqual(k.prepare_model(self.m),sum(w.q.size*8 for w in self.m.weights.values()))
        m=self.m;pos=len(self.ids)+self.budget-1
        ref=N.Worker(m,pos,64);tok=N.causal(m,ref,self.ids,self.budget,quiet,"ref")
        w=O.Worker(m,pos,k,"direct-attention")
        self.assertEqual(N.causal(m,w,self.ids,self.budget,quiet,"worker"),tok)
        self.assertEqual(bytes(w.frames),filtered(bytes(ref.frames),"direct-attention"))
        from types import SimpleNamespace
        fake=SimpleNamespace(weights={"oversized":SimpleNamespace(q=np.zeros((1024,1024),np.int8))})
        with self.assertRaisesRegex(ValueError,"FP64_CACHE_BUDGET"):
            K.Kernels("cached-fp64",64,cache_mib=1).prepare_model(fake)

    def test_fused_projection_exact(self):
        rng=np.random.default_rng(31);w=rng.integers(-127,128,(135,77),dtype=np.int8)
        rs=[N.random_field((135,6),p) for p in N.PRIMES]
        for p,r,z in zip(N.PRIMES,rs,K.project_fused(w,rs,64)):
            np.testing.assert_array_equal(z,N.precompute(w,r,p,64))

    def verify_modes(self,kernels):
        m=self.m;ids=self.ids;b=self.budget;pos=len(ids)+b-1
        ref=N.Worker(m,pos,64)
        tokens=N.causal(m,ref,ids,b,quiet,"ref")
        original=bytes(ref.frames)
        for mode in O.MODES:
            worker=O.Worker(m,pos,kernels,mode)
            self.assertEqual(N.causal(m,worker,ids,b,quiet,"worker"),tokens)
            wire=bytes(worker.frames)
            self.assertEqual(wire,filtered(original,mode))
            self.assertLessEqual(len(wire),K.max_trace_bytes(m,len(ids),b))
            check=O.Checker(m,pos,6,wire,kernels,mode,quiet)
            self.assertEqual(N.causal(m,check,ids,b,quiet,"verify"),tokens)
            check.done()
            expected=ref.linear_count-(len(tokens) if mode=="direct-attention-head" else 0)
            self.assertEqual(check.projected_count,expected)
            self.assertEqual(check.direct_head_count,ref.linear_count-expected)
            if mode!="projected":self.assertEqual(check.attention_macs,worker.attention_macs)
    def test_projected_and_direct_exact_frames(self):
        for kind in ("fp64","split"):self.verify_modes(K.Kernels(kind,64))

    @unittest.skipUnless(os.environ.get("NJLV11A_NATIVE_TEST_LIBRARY"),"optional compiled native ABI")
    def test_native_exact_frames(self):
        k=K.Kernels("native",64,os.environ["NJLV11A_NATIVE_TEST_LIBRARY"],4)
        k.check();self.verify_modes(k)

    def test_domain_and_size_binding(self):
        m=self.m;nonce=b"n"*16
        heads=[O.domain(m,self.ids,self.budget,nonce,mode,codec,size)
               for mode in O.MODES for codec in O.CODECS for size in (12,13)]
        self.assertEqual(len(heads),len(set(heads)))
        with self.assertRaisesRegex(ValueError,"CODEC_LIMIT"):K.decode(b"x","none",5,4)
        with self.assertRaisesRegex(ValueError,"CODEC_SIZE"):K.decode(b"x","none",2,4)
        with self.assertRaisesRegex(ValueError,"CODEC_FRAME"):K.shuffle(struct.pack("<HIB",1,3,4)+b"x")
    @unittest.skipUnless(importlib.util.find_spec("zstandard"),"optional zstandard")
    def test_codec_lossless_bounded(self):
        w=N.frame("small",np.array([-2,3,7]))+N.frame("wide",np.array([-2**42,2**42]))
        z=K.encode(w,"shuffle-zstd")
        self.assertEqual(K.decode(z,"shuffle-zstd",len(w),len(w)),w)
        with self.assertRaises(Exception):K.decode(z,"shuffle-zstd",len(w)+1,len(w)+1)
        with self.assertRaises(Exception):K.decode(z+b"x","shuffle-zstd",len(w),len(w))
        with self.assertRaises(Exception):K.decode(z[:-1],"shuffle-zstd",len(w),len(w))

    def test_runner_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"report.json"
            self.assertEqual(O.main(["--engine","fixture","--max-new-tokens","1","--mode","direct-attention",
                "--kernel","split","--compare-baseline","--output",str(path)]),0)
            import json
            r=json.loads(path.read_text());x=r["rows"][0]
            self.assertEqual(r["status"],"FIXTURE_ONLY")
            self.assertIs(r["security_qualified"],False)
            self.assertTrue(x["original_njlv10a"]["tokens_equal"])
            self.assertEqual(x["private_keys_transmitted"],0)
            self.assertEqual(x["directly_recomputed_head_operations"],0)
            self.assertGreater(x["ideal_conditional_soundness_bits"],143)
            self.assertAlmostEqual(x["requester_total_ms"],sum(x[k] for k in (
                "decode_ms","commitment_open_ms","preparation_ms","verification_ms")))
if __name__=="__main__":unittest.main()
