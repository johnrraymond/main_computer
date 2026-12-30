import unittest
from tools.nj_pygraph.capture_api import capture_ple_index, PLE_INDEX_WEIGHT

class Fake:
    def __init__(self, shape, ids=(), typ=26):
        self.shape=shape; self.ids=list(ids); self.typ=typ; self.reads=0
    def describe(self, t):
        return {"type": self.typ, "shape": list(self.shape)}
    def read_ints(self, t, cap=4096):
        self.reads+=1
        return list(self.ids)

def call(fake, weight=PLE_INDEX_WEIGHT, op="GET_ROWS"):
    return capture_ple_index(fake, op, [weight, "leaf_1"], [object(), object()], 0, "node_0")

class T(unittest.TestCase):
    def test_unrelated_empty_ignored(self):
        f=Fake([0]); self.assertIsNone(call(f, "token_embd.weight")); self.assertEqual(f.reads,0)
    def test_unrelated_oversized_ignored(self):
        f=Fake([999999]); self.assertIsNone(call(f, "blk.0.ssm_a")); self.assertEqual(f.reads,0)
    def test_unrelated_rs_copy_ignored(self):
        f=Fake([0]); self.assertIsNone(call(f, "rs_s_copy (view)"))
    def test_target_empty_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "empty"): call(Fake([0]))
    def test_target_oversized_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "oversized"): call(Fake([5000]))
    def test_target_valid_16(self):
        ids=list(range(100,116)); f=Fake([16], ids)
        rec=call(f); self.assertEqual(rec["ids"], ids); self.assertEqual(rec["weight"], PLE_INDEX_WEIGHT)
    def test_target_wrong_count_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "count"): call(Fake([8], range(8)))
    def test_target_missing_blocked(self):
        # No GET_ROWS / wrong op yields no record; discrimination then
        # blocks on missing ids (existing fail-closed path).
        self.assertIsNone(call(Fake([16], range(16)), op="MUL_MAT"))
        self.assertIsNone(capture_ple_index(Fake([16]), "GET_ROWS", [PLE_INDEX_WEIGHT], [object()], 0, "n"))
    def test_view_suffix_weight_matches(self):
        ids=list(range(16)); rec=call(Fake([16], ids), PLE_INDEX_WEIGHT+" (reshaped)")
        self.assertEqual(rec["ids"], ids)
if __name__=="__main__": unittest.main()
