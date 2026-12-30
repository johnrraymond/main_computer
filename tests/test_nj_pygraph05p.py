import unittest
from tools.nj_pygraph.ple import (PLE_PROBE_SEQUENCES,
    discriminate_ngram_formula, ngram_formula_indices)
B=10000224; ROWS=16; TOTAL=B*ROWS
def group(start,end,window,seed_base=0,**kw):
    d={"kind":"ngram_hash","start":start,"end":end,"window":window,
       "padding":"minus1","seed_base":seed_base,"family":"mult_xor",
       "prime":0x9E3779B97F4A7C15,"init":"const_i","reverse":False,
       "after":"xor_i","final":"murmur_finalizer","modulus":B,
       "reduction":"mod","offset_per_i":B}
    d.update(kw); return d
SPLIT={"kind":"ngram_hash_split","groups":[
    group(0,8,2), group(8,16,3,seed_base=8,family="weighted_sum",
                        prime=1000003,final="splitmix64")]}
def obs_for(spec):
    return [{"sequence":list(s),
             "ids":[ngram_formula_indices(spec,list(s)[:p+1],ROWS,TOTAL)
                    for p in range(len(s))]}
            for s in PLE_PROBE_SEQUENCES]
class T(unittest.TestCase):
    def test_split_bigram_trigram_exact(self):
        spec,d=discriminate_ngram_formula(obs_for(SPLIT),ROWS,TOTAL)
        self.assertIsNotNone(spec)
        self.assertEqual(spec["kind"],"ngram_hash_split")
        for o in obs_for(SPLIT):
            for p in range(len(o["sequence"])):
                self.assertEqual(ngram_formula_indices(
                    spec,o["sequence"][:p+1],ROWS,TOTAL),o["ids"][p])
    def test_group_windows_independent(self):
        # ids0-7 unchanged when prev2 changes; ids8-15 change
        a=ngram_formula_indices(SPLIT,[550,25,271],ROWS,TOTAL)
        b=ngram_formula_indices(SPLIT,[25,25,271],ROWS,TOTAL)
        self.assertEqual(a[:8],b[:8]); self.assertNotEqual(a[8:],b[8:])
    def test_no_false_split(self):
        obs=[{"sequence":list(s),
              "ids":[[i*B+999+i for i in range(ROWS)] for _ in s]}
             for s in PLE_PROBE_SEQUENCES]
        spec,d=discriminate_ngram_formula(obs,ROWS,TOTAL)
        self.assertIsNone(spec)
        self.assertIn("0-7/w2",d["groups"]); self.assertIn("8-15/w3",d["groups"])
if __name__=="__main__": unittest.main()
