import unittest
from tools.nj_pygraph.ple import (discriminate_index_formula,
                                  formula_indices)
class T(unittest.TestCase):
    def test_affine(self):
        toks=[248045,25]; rows=16; total=160003584
        obs=[[t*rows+i+7 for i in range(rows)] for t in toks]
        spec,d=discriminate_index_formula(toks,obs,rows,total)
        self.assertEqual(spec,{"kind":"affine","a":16,"b":1,"c":7})
        self.assertEqual(formula_indices(spec,99,rows,total),
                         [99*16+i+7 for i in range(rows)])
    def test_hash(self):
        toks=[248045,25]; rows=16; total=160003584
        seed={"kind":"hash","hash":"splitmix64","modulus":total//rows,
              "seed_mode":"token_times_rows_plus_i","offset_per_i":total//rows}
        obs=[formula_indices(seed,t,rows,total) for t in toks]
        spec,d=discriminate_index_formula(toks,obs,rows,total)
        self.assertIsNotNone(spec)
        for t,o in zip(toks,obs):
            self.assertEqual(formula_indices(spec,t,rows,total),o)
    def test_none_fail_closed_diag(self):
        spec,d=discriminate_index_formula([10,20],[[1]*16,[2]*16],16,1600)
        # affine a=0? o diff 1 over token diff 10 not divisible; hashes unlikely
        self.assertEqual(d["observed_ids"],[[1]*16,[2]*16])
        self.assertTrue(d["candidates_tried"])
    def test_length_blocked(self):
        with self.assertRaises(RuntimeError):
            discriminate_index_formula([1],[[1,2]],16,1600)
if __name__=="__main__": unittest.main()
