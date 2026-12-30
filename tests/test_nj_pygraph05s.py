import unittest
from tools.nj_pygraph.ple import (discriminate_ngram_formula,
    discriminate_ple_metadata, extract_ple_metadata,
    ngram_formula_indices, ple_metadata_indices)

META = {
 "qwen4exp.ple.head_offsets": [0,10000019,20000098,30000201,40000322,
  50000461,60000602,70000771,80000960,90001183,100001412,110001659,
  120001912,130002173,140002444,150002747],
 "qwen4exp.ple.head_vocab_sizes": [10000019,10000079,10000103,10000121,
  10000139,10000141,10000169,10000189,10000223,10000229,10000247,
  10000253,10000261,10000271,10000303,10000339],
 "qwen4exp.ple.layer_multipliers": [23703573157769,20109073645365,
  8052911324071],
 "qwen4exp.ple.ngram_size": 3, "qwen4exp.ple.heads_per_ngram": 8,
 "qwen4exp.ple.eos_token_id": 248044}
ROWS, TOTAL = 16, 160003584
# Live probe/greedy observations 2026-12-29 (05O/05P/05Q).
OBS = [
 {"sequence":[271],"ids":[[3075164,17070771,21165304,39422104,49980698,
   50925584,66026444,73238112,82896232,95514318,102809460,115055248,
   122349029,131233469,141257944,153117509]]},
 {"sequence":[25,271],"ids":[
   [8478163,13599557,22214140,38887062,47884170,57545954,64710589,
    79144065,89292975,97919118,103215278,111453529,126731542,135586281,
    147443063,154981340],
   [6832149,12637926,23091436,35980814,48912366,58129695,67225265,
    79498943,87928894,92004175,102847505,112667936,127996068,130746411,
    140357204,151250897]]},
 {"sequence":[25,550,271],"ids":[
   [8478163,13599557,22214140,38887062,47884170,57545954,64710589,
    79144065,89292975,97919118,103215278,111453529,126731542,135586281,
    147443063,154981340],
   [7997043,18663904,27200776,33704716,40295470,51033275,61473131,
    79058980,86857339,99065608,104278649,112212789,128351876,134604078,
    147331739,156569865],
   [3221537,19130859,23776044,34865562,46045566,53960134,64879968,
    74242485,82526461,96983949,100415311,114912699,120924391,138464197,
    142776247,150466247]]},
 {"sequence":[248045,25],"ids":[
   [9099422,11480803,26399629,33825922,40884038,50040723,60718268,
    75471548,89441606,93962207,102222825,119876381,121298804,137535089,
    144108711,155630898],
   [6442163,19699706,27569749,33684523,42123910,51723745,68021683,
    71836280,86898534,96009006,102757937,111480373,127403910,137065464,
    141503079,151943874]]},
]
class Test05S(unittest.TestCase):
    def test_extract(self):
        m = extract_ple_metadata(META)
        self.assertEqual(m["ngram_size"], 3)
        self.assertEqual(len(m["head_offsets"]), 16)
        self.assertIsNone(extract_ple_metadata({}))
    def test_live_exact(self):
        spec, tried = discriminate_ple_metadata(OBS, ROWS, TOTAL, META)
        self.assertIsNotNone(spec)
        self.assertEqual(spec["pad_token"], 248044)
        self.assertEqual(spec["combine"], "xor")
        self.assertEqual(spec["multiplier_order"], "distance")
        self.assertEqual(spec["token_offset"], 0)
        self.assertEqual(spec["final"], "none")
        for obs in OBS:
            for pos, ids in enumerate(obs["ids"]):
                hist = obs["sequence"][:pos+1]
                self.assertEqual(
                    ple_metadata_indices(spec, hist, ROWS, TOTAL), ids)
                self.assertEqual(
                    ngram_formula_indices(spec, hist, ROWS, TOTAL), ids)
    def test_via_discriminate_ngram(self):
        spec, diag = discriminate_ngram_formula(
            OBS, ROWS, TOTAL, ple_metadata=META)
        self.assertEqual(spec["kind"], "ple_metadata")
        self.assertTrue(diag["ple_metadata"]["exact"])
        self.assertTrue(diag["groups"]["0-7/w2"]["exact"])
        self.assertTrue(diag["groups"]["8-15/w3"]["exact"])
    def test_wrong_multiplier_rejected(self):
        bad = dict(META)
        bad["qwen4exp.ple.layer_multipliers"] = [1,2,3]
        spec, _ = discriminate_ple_metadata(OBS, ROWS, TOTAL, bad)
        self.assertIsNone(spec)
    def test_probe_summary_only(self):
        import pathlib
        src = pathlib.Path("tools/nj_pygraph/capture_api.py").read_text()
        self.assertIn("PLE_PROBE summary", src)
        self.assertNotIn('"PLE_PROBE seq"', src)
if __name__ == "__main__":
    unittest.main()

class Test05SLayout(unittest.TestCase):
    def test_metadata_layout_live(self):
        from tools.nj_pygraph.ple import ple_metadata_layout
        layout = ple_metadata_layout(META)
        self.assertTrue(layout["exact"])
        self.assertEqual(layout["kind"], "index_formula")
        for obs in OBS:
            seq = obs["sequence"]
            for pos, ids in enumerate(obs["ids"]):
                self.assertEqual(
                    ngram_formula_indices(layout["formula"],
                                          seq[:pos+1], ROWS, TOTAL),
                    ids)
    def test_metadata_layout_missing(self):
        from tools.nj_pygraph.ple import ple_metadata_layout
        self.assertIsNone(ple_metadata_layout({}))
        self.assertIsNone(ple_metadata_layout(None))
