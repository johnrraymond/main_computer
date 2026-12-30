import unittest
from tools.nj_pygraph.ple import conv_window_region

def live_contract():
    # Live ops 25-29 (2026-12-29 capture): both conv sources regions.
    ops = [None] * 25 + [
        {"index": 25, "op": "TRANSPOSE", "name": " (reshaped) (reshaped) (transposed)",
         "shape": [1, 8192, 1, 1], "sources": [{"kind": "region", "ref": 24}]},
        {"index": 26, "op": "RESHAPE", "name": "blk.1.ple_conv1d.weight (reshaped)",
         "shape": [4, 1, 1, 8192],
         "sources": [{"kind": "weight", "ref": "blk.1.ple_conv1d.weight"}]},
        {"index": 27, "op": "CONCAT", "name": "ple_conv_window",
         "shape": [10, 8192, 1, 1],
         "sources": [{"kind": "input", "ref": "conv_history"},
                     {"kind": "region", "ref": 25}]},
        {"index": 28, "op": "RESHAPE", "name": "ple_conv_window_reshaped",
         "shape": [10, 1, 8192, 1], "sources": [{"kind": "region", "ref": 27}]},
        {"index": 29, "op": "CONV_2D_DW", "name": "node_185",
         "shape": [1, 1, 8192, 1], "params": [1, 1, 0, 0, 3, 1],
         "sources": [{"kind": "region", "ref": 26},
                     {"kind": "region", "ref": 28}]},
    ]
    return {"ops": ops}

class Test05V(unittest.TestCase):
    def test_window_traced_through_reshape_to_concat(self):
        c = live_contract()
        self.assertEqual(conv_window_region(c, c["ops"][29]), 27)
    def test_weight_region_not_mistaken_for_window(self):
        c = live_contract()
        # Swapped source order still finds concat, not weight reshape.
        c["ops"][29]["sources"] = list(reversed(c["ops"][29]["sources"]))
        self.assertEqual(conv_window_region(c, c["ops"][29]), 27)
    def test_no_window_fails_closed(self):
        c = live_contract()
        c["ops"][29]["sources"] = [{"kind": "region", "ref": 26}]
        with self.assertRaises(RuntimeError):
            conv_window_region(c, c["ops"][29])
if __name__ == "__main__":
    unittest.main()
