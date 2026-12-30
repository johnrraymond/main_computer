import unittest
from tools.nj_pygraph.ple import (bucket_offsets, context_dependence,
    discriminate_index_formula, formula_indices)
B=10000224; ROWS=16; TOTAL=B*ROWS
LIVE={248045:[9099422,11480803,26399629,33825922,40884038,50040723,60718268,75471548,89441606,93962207,102222825,119876381,121298804,137535089,144108711,155630898],
25:[6442163,19699706,27569749,33684523,42123910,51723745,68021683,71836280,86898534,96009006,102757937,111480373,127403910,137065464,141503079,151943874]}
class T(unittest.TestCase):
    def test_live_bucket_offsets(self):
        offs=bucket_offsets(list(LIVE.values()),ROWS,TOTAL)
        self.assertEqual(offs[0][:3],[9099422,1480579,6399181])
        self.assertTrue(all(0<=x<B for o in offs for x in o))
        self.assertIsNone(bucket_offsets([[TOTAL]*ROWS],ROWS,TOTAL))
    def test_context_dependence(self):
        d=context_dependence([5,7,5],[[1,2],[3,4],[1,2]])
        self.assertTrue(d["tested"]); self.assertFalse(d["context_dependent"])
        d=context_dependence([5,7,5],[[1,2],[3,4],[9,9]])
        self.assertTrue(d["context_dependent"])
        self.assertFalse(context_dependence([5,7],[[1],[2]])["tested"])
    def test_broadened_hash_exact(self):
        seed={"kind":"hash","hash":"xxh64_seed_i","modulus":10000000,
              "seed_mode":"token_xor_const_i","const":2654435761,
              "reduction":"hi32_scale","offset_per_i":B}
        toks=[248045,25,7734,264,11346,15673,314,1204]
        obs=[formula_indices(seed,t,ROWS,TOTAL) for t in toks]
        spec,d=discriminate_index_formula(toks,obs,ROWS,TOTAL)
        self.assertIsNotNone(spec)
        for t,o in zip(toks,obs):
            self.assertEqual(formula_indices(spec,t,ROWS,TOTAL),o)
        self.assertEqual(d["bucket_size"],B)
    def test_live_ids_no_false_formula(self):
        spec,d=discriminate_index_formula(list(LIVE),list(LIVE.values()),ROWS,TOTAL)
        self.assertIsNone(spec)  # broadened search still exact-only
        self.assertGreater(len(d["candidates_tried"]),1000)
if __name__=="__main__": unittest.main()
