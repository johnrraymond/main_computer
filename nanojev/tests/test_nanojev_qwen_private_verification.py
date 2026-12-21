import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from tools import nanojev_qwen_private_verification as N


class PrivateQwenTests(unittest.TestCase):
    def test_primes_and_crt_range(self):
        for p in N.PRIMES:
            self.assertTrue(all(p%d for d in range(2,math.isqrt(p)+1)))
        N.bound_check(N.CRT//2-1)
        with self.assertRaisesRegex(ValueError,"CRT_INTEGER_RANGE"):
            N.bound_check(N.CRT)
        self.assertEqual(N.PRIMES[0]%N.PRIMES[0],0)
        self.assertNotEqual(N.PRIMES[0]%N.PRIMES[1],0)

    def test_exact_gemm_matches_integer(self):
        x=np.array([32767,-30000,127],dtype=np.int64)
        w=np.array([[127,-127,5],[-11,13,7]],dtype=np.int8)
        np.testing.assert_array_equal(N.exact_fp64(w,x,127,32767),w.astype(np.int64)@x)
        with self.assertRaisesRegex(ValueError,"FP64_EXACT_RANGE"):
            N.exact_fp64(w,x,2**52,32767)

    def test_modular_large_dot_chunks(self):
        p=N.PRIMES[0];n=40000
        a=np.full(n,p-1,np.int64);b=np.full((n,2),p-2,np.int64)
        expected=n*(p-1)*(p-2)%p
        np.testing.assert_array_equal(N.fvec(a,b,p),[expected,expected])

    def test_fixed_projection(self):
        r=np.random.default_rng(81)
        w=r.integers(-127,128,(12,17),dtype=np.int8)
        x=r.integers(-32767,32768,17,dtype=np.int64)
        y=N.exact_fp64(w,x,N.W,N.A)
        for p in N.PRIMES:
            z=N.random_field((len(w),3),p)
            wr=N.precompute(w,z,p,5)
            np.testing.assert_array_equal(N.fvec(y,z,p),N.fvec(x,wr,p))

    def test_frame_i32_i64_and_range(self):
        for v,expected_size in (([3,-8],4),([2**32,-2**33],8)):
            a=np.asarray(v,np.int64);wire=N.frame("x",a)
            self.assertEqual(wire[6],expected_size)
            r=N.Reader(wire);np.testing.assert_array_equal(r.read("x",2,2**34),a);r.done()
        r=N.Reader(b"")
        with self.assertRaisesRegex(ValueError,"FRAME_SHORT"):r.read("x",2,10)

    def test_grouped_attention_full_head_and_no_worker_calls(self):
        m=N.fixture(42,64);self.assertEqual(m.weights["0/q"].q.shape,(64,32))
        self.assertEqual(m.weights["0/k"].q.shape,(32,32))
        ids=[1,2,3];budget=4
        log=lambda *a:None
        worker=N.Worker(m,6,64)
        tokens=N.causal(m,worker,ids,budget,log,"worker")
        wire=bytes(worker.frames)
        checker=N.Checker(m,6,3,wire,64,log)
        with (patch.object(N.Worker,"linear",side_effect=AssertionError("unverified worker")),
              patch.object(N.Worker,"attention",side_effect=AssertionError("unverified attention"))):
            self.assertEqual(tokens,N.causal(m,checker,ids,budget,log,"verify"))
        checker.done()
        self.assertGreater(checker.attention_macs,0)
        self.assertGreater(checker.linear_count,0)

    def test_default_rope_legacy_and_new_representation(self):
        from types import SimpleNamespace
        original=dict(N.QWEN_EXPECTED,rope_scaling=None,use_sliding_window=False)
        theta=original["rope_theta"]
        legacy=SimpleNamespace(**original)
        got=N.validate_qwen_config(legacy,original,N.QWEN_EXPECTED)
        self.assertEqual(got["runtime"]["theta_representations"]["rope_theta"],theta)
        runtime=dict(original)
        runtime.pop("rope_theta")
        runtime["rope_parameters"]={"rope_type":"default","rope_theta":theta}
        got=N.validate_qwen_config(SimpleNamespace(**runtime),original,N.QWEN_EXPECTED)
        self.assertEqual(got["runtime"]["theta_representations"]["rope_parameters.rope_theta"],theta)

    def test_reject_conflicting_or_scaled_rope_and_geometry(self):
        from types import SimpleNamespace
        original=dict(N.QWEN_EXPECTED)
        for changed in (
            {"rope_theta":10000.0},
            {"rope_parameters":{"rope_type":"default","rope_theta":10000.0}},
            {"rope_parameters":{"rope_type":"yarn","rope_theta":1000000.0,"factor":2.0}},
            {"rope_parameters":{"rope_type":"default","rope_theta":1000000.0,"partial_rotary_factor":.5}},
            {"rope_parameters":{"rope_type":"default","rope_theta":1000000.0,"short_factor":[1]}},
            {"head_dim":64},
            {"sliding_window":32},
        ):
            with self.subTest(changed=changed),self.assertRaisesRegex(ValueError,"QWEN_CONFIG_DRIFT:"):
                N.validate_qwen_config(SimpleNamespace(**dict(original,**changed)),original,N.QWEN_EXPECTED)

    def test_reject_missing_rope_identity_with_details(self):
        from types import SimpleNamespace
        original=dict(N.QWEN_EXPECTED)
        runtime=dict(original);runtime.pop("rope_theta")
        with self.assertRaisesRegex(ValueError,"runtime.rope_theta"):
            N.validate_qwen_config(SimpleNamespace(**runtime),original,N.QWEN_EXPECTED)

    def test_native_tensor_adapter_mock_small_shape(self):
        # Exercise named Qwen tensor extraction with explicit small mock tensors.
        # This is not a native model run or a replacement for the pinned snapshot.
        from types import SimpleNamespace
        class Tensor:
            def __init__(self,x):self.x=x
            def detach(self):return self
            def float(self):return self
            def cpu(self):return self
            def numpy(self):return self.x
        rng=np.random.default_rng(17)
        expected=dict(N.QWEN_EXPECTED,hidden_size=8,num_attention_heads=2,
                      num_key_value_heads=1,head_dim=8,num_hidden_layers=1,
                      intermediate_size=16,vocab_size=32)
        mat=lambda shape:Tensor(rng.normal(0,.1,shape).astype(np.float32))
        emb=mat((32,8))
        values={"model.embed_tokens.weight":emb,"model.norm.weight":Tensor(np.ones(8,np.float32))}
        for name,shape in (("self_attn.q_proj.weight",(16,8)),("self_attn.k_proj.weight",(8,8)),
                           ("self_attn.v_proj.weight",(8,8)),("self_attn.o_proj.weight",(8,16)),
                           ("mlp.gate_proj.weight",(16,8)),("mlp.up_proj.weight",(16,8)),
                           ("mlp.down_proj.weight",(8,16))):
            values["model.layers.0."+name]=mat(shape)
        for name in ("input_layernorm.weight","post_attention_layernorm.weight",
                     "self_attn.q_norm.weight","self_attn.k_norm.weight"):
            values["model.layers.0."+name]=Tensor(np.ones(8,np.float32))
        with tempfile.TemporaryDirectory() as td:
            (Path(td)/"config.json").write_text(json.dumps(expected),encoding="utf-8")
            runtime=dict(expected)
            theta=runtime.pop("rope_theta")
            runtime["rope_parameters"]={"rope_type":"default","rope_theta":theta}
            runtime["layer_types"]=["full_attention"]
            model=SimpleNamespace(config=SimpleNamespace(**runtime),
                state_dict=lambda:values,get_output_embeddings=lambda:SimpleNamespace(weight=emb))
            engine=SimpleNamespace(model=model,eos=set(),
                identity={"resolved_snapshot":td,"local_file_sha256":dict(N.PINNED_FILES)})
            with patch.object(N,"QWEN_EXPECTED",expected):
                q=N.from_native(engine,64,lambda *a:None)
            self.assertEqual(q.weights["0/q"].q.shape,(16,8))
            self.assertEqual(q.weights["head"].q.shape,(32,8))
            self.assertEqual(q.kv_heads,1)
            r=N.run_case(q,[1,2,3],3,2,64,lambda *a:None,lambda *a:None)
            self.assertTrue(r["accepted"])

    def test_fixture_cli_is_not_native_proof(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"report.json"
            arg=["--engine","fixture","--max-new-tokens","3","--banks","2","--block-rows","64","--output",str(p)]
            self.assertEqual(N.main(arg),0)
            r=json.loads(p.read_text())
            self.assertEqual(r["status"],"FIXTURE_ONLY")
            self.assertFalse(r["native_fp32_execution_proof"])
            self.assertFalse(r["production_admitted"])
            self.assertFalse(r["independent_full_inference_required_for_verification"])
            self.assertTrue(r["rows"][0]["accepted"])
            self.assertEqual(r["rows"][0]["private_keys_transmitted"],0)
            self.assertEqual(r["rows"][0]["steps"],3)


if __name__=="__main__":unittest.main()
