import unittest
from tools.nj_pygraph.ple import (PLE_PROBE_SEQUENCES,
    discriminate_ngram_formula, discriminate_window,
    ngram_formula_indices)
B=10000224; ROWS=16; TOTAL=B*ROWS
SEED={"kind":"ngram_hash","window":3,"padding":"zero",
      "family":"fnv_ids","width":4,"init":"fnv_basis_xor_i",
      "reverse":False,"after":"none","final":"none",
      "modulus":B,"reduction":"mod","offset_per_i":B}
def obs_for(spec):
    return [{"sequence":list(s),
             "ids":[ngram_formula_indices(spec,list(s)[:p+1],ROWS,TOTAL)
                    for p in range(len(s))]}
            for s in PLE_PROBE_SEQUENCES]
class T(unittest.TestCase):
    def test_probe_plan_varies_predecessors(self):
        seqs=[tuple(s) for s in PLE_PROBE_SEQUENCES]
        self.assertIn((271,),seqs); self.assertIn((25,271),seqs)
        self.assertIn((550,271),seqs); self.assertIn((271,271,271),seqs)
        self.assertTrue(any(len(s)>=5 for s in seqs))
        self.assertEqual(len(seqs),len(set(seqs)))
    def test_window_discrimination(self):
        d=discriminate_window(obs_for(SEED))
        self.assertFalse(d["windows"]["w1/none"]["consistent"])
        self.assertFalse(d["windows"]["w2/zero"]["consistent"])
        self.assertTrue(d["windows"]["w3/zero"]["consistent"])
        self.assertEqual(d["minimal_consistent"]["window"],3)
    def test_ngram_formula_exact(self):
        spec,d=discriminate_ngram_formula(obs_for(SEED),ROWS,TOTAL)
        self.assertIsNotNone(spec)
        for o in obs_for(SEED):
            for p in range(len(o["sequence"])):
                self.assertEqual(
                    ngram_formula_indices(spec,o["sequence"][:p+1],
                                          ROWS,TOTAL),o["ids"][p])
        self.assertGreater(d["candidates_tried"],1000)
    def test_no_false_formula(self):
        obs=[{"sequence":list(s),
              "ids":[[i*B+12345+i for i in range(ROWS)] for _ in s]}
             for s in PLE_PROBE_SEQUENCES]
        spec,d=discriminate_ngram_formula(obs,ROWS,TOTAL)
        self.assertIsNone(spec)
    def test_poly_family_exact(self):
        seed=dict(SEED,family="poly",base=131,init="const_i",
                  token_add=1,final="splitmix64",window=2)
        spec,_=discriminate_ngram_formula(obs_for(seed),ROWS,TOTAL)
        self.assertIsNotNone(spec)
    def test_forced_capture_fake(self):
        from tools.nj_pygraph.capture_api import (CaptureSession,
                                                  DiagnosticModel)
        class FakeRT:
            def __init__(self): self.resets=0
            def reset(self): self.resets+=1
        dm=object.__new__(DiagnosticModel)
        dm.rt=FakeRT(); dm.session=CaptureSession(object())
        def fake_decode(tok,pos):
            dm.session.index_data.append(
                {"step":dm.session.step,"ids":[tok+pos]*16})
            return None
        dm.decode=fake_decode
        out=dm.forced_capture([(271,),(25,271)])
        self.assertEqual(out[1]["ids"][1],[272]*16)
        self.assertFalse(dm.session.probe_mode)
        self.assertGreaterEqual(dm.rt.resets,3)
if __name__=="__main__": unittest.main()
