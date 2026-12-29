import unittest
import numpy as np
from tools.nj_pygraph.layers03 import (KVCache, causal_mask, rope_rotate,
    discover_layer_weights, classify_layer, missing_contract,
    connected_recurrent, LayerState, mutation_locality, exact)

class Layers03Tests(unittest.TestCase):
    def test_discovery(self):
        idx={"blk.0.ssm_a":1,"blk.3.attn_q.weight":2,"blk.3.attn_k.weight":3,"token_embd.weight":4}
        self.assertEqual(classify_layer(discover_layer_weights(idx,0)),"recurrent")
        self.assertEqual(classify_layer(discover_layer_weights(idx,3)),"conventional_attention")
    def test_missing_contract_fail_closed(self):
        self.assertIn("rope_theta",missing_contract(None))
        self.assertEqual(missing_contract({f:1 for f in __import__('tools.nj_pygraph.layers03',fromlist=['x']).ATTENTION_CONTRACT_FIELDS}),[])
    def test_kv_causal(self):
        kv=KVCache(2,4,8); k,v=kv.append(np.ones((3,2,4),np.float32),np.ones((3,2,4),np.float32))
        self.assertEqual(k.shape,(3,2,4)); kv.reset(); self.assertEqual(kv.n,0)
        m=causal_mask(3,3); self.assertTrue(m[2,0] and not m[0,2])
    def test_rope_identity_at_zero(self):
        x=np.random.default_rng(1).standard_normal((2,8)).astype(np.float32)
        self.assertTrue(exact(rope_rotate(x,[0,0],10000.0,8),x))
        self.assertFalse(exact(rope_rotate(x,[0,1],10000.0,8),x))
    def test_connected_and_mutation(self):
        def blk(scale):
            def run(x,h,s):
                return x*scale, h+1, s+1
            return run
        states=[LayerState(2,2,2) for _ in range(3)]
        out,outs=connected_recurrent([blk(2),blk(3),blk(5)],np.ones((4,2),np.float32),states)
        self.assertTrue(np.all(out==30)); self.assertEqual(len(outs),3)
        # serial causal fake: cumulative sum discriminates locality
        mutation_locality(lambda x: np.cumsum(x,axis=0), np.ones((4,2),np.float32), 2)
if __name__=="__main__": unittest.main()

class Audit05ATests(unittest.TestCase):
    def test_rope_nonzero_independent(self):
        import math
        x=np.array([[1.,2.,3.,4.],[0.5,-1.,2.,-0.25]],np.float32)
        y=rope_rotate(x,[1,3],10000.0,4)
        # independent pairwise rotation, half=2, freqs theta^0, theta^-0.5
        for i,pos in enumerate((1,3)):
            for j in range(2):
                ang=pos*(10000.0**(-j/2)); c,s=math.cos(ang),math.sin(ang)
                a,b=float(x[i,j]),float(x[i,j+2])
                self.assertAlmostEqual(float(y[i,j]),a*c-b*s,places=6)
                self.assertAlmostEqual(float(y[i,j+2]),a*s+b*c,places=6)
        # aliasing regression: second half must use original a
        self.assertFalse(exact(y,x))
    def test_discovery_never_arithmetic_pass(self):
        from tools.nj_pygraph.layers03 import profile_discovery,ATTENTION_CONTRACT_FIELDS
        class WM:
            index={f"blk.{l}.ssm_a":1 for l in (0,1,2)}
            index.update({"blk.3.attn_q.weight":1})
            def item(self,n): return {"name":n}
        import tools.nj_pygraph.layers03 as m
        orig=m.mapped_weights; m.mapped_weights=lambda wm,l:{}
        try:
            r=profile_discovery(WM(),{f:1 for f in ATTENTION_CONTRACT_FIELDS})
        finally: m.mapped_weights=orig
        self.assertEqual(r["discovery_status"],"PASS")
        self.assertIn("BLOCKED",r["arithmetic_status"])
        self.assertIn("UNVALIDATED",r["contract_validation_status"])
        self.assertEqual(r["formal_qualification_status"],"BLOCKED")
    def test_capture_summarize(self):
        from tools.nj_pygraph.layer3_capture import summarize,is_layer3
        recs=[{"name":"rope-3","op":"ROPE","sources":["blk.3.attn_q.weight"],"placement":"CPU"},
              {"name":"k_cache-3","op":"CPY","sources":[],"placement":"CUDA0"}]
        s=summarize(recs)
        self.assertEqual(s["weights"],["blk.3.attn_q.weight"])
        self.assertEqual(len(s["rope_records"]),1); self.assertEqual(len(s["kv_records"]),1)
        self.assertTrue(is_layer3("x",["blk.3.attn_k.weight"]))
