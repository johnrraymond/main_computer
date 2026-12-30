import unittest
from tools.nj_pygraph.ple import validate_replay_shapes

def contract(target):
    return {"inputs": {"token_ids": {"shape": [1,1,1,1], "type": 26}},
            "weights": ["per_layer_token_embd.weight"],
            "row_gather_weights": {"per_layer_token_embd.weight": True},
            "outputs": [{"region_index": 1}],
            "ops": [
                {"index": 0, "op": "GET_ROWS", "shape": list(target),
                 "params": [0]*16, "placement": "CUDA_Host",
                 "sources": [{"kind": "weight",
                              "ref": "per_layer_token_embd.weight"},
                             {"kind": "input", "ref": "token_ids"}]},
                {"index": 1, "op": "RESHAPE", "shape": [2048,1,1,1],
                 "params": [0]*16, "placement": "CUDA_Host",
                 "sources": [{"kind": "region", "ref": 0}]}]}

class TestGetRowsPacking(unittest.TestCase):
    def test_128x16_full_row_packed(self):
        # Live 05I: captured GET_ROWS [128,16]; packed full row
        # [128,16] with ids [0] must validate (was computed [128,1]).
        nodes, _ = validate_replay_shapes(
            contract((128,16,1,1)),
            {"per_layer_token_embd.weight": (128,16,1,1)})
        self.assertEqual(nodes[0], (128,16,1,1))
        self.assertEqual(nodes[-1], (2048,1,1,1))

    def test_plain_row_still_validates(self):
        nodes, _ = validate_replay_shapes(
            contract((2048,1,1,1)),
            {"per_layer_token_embd.weight": (2048,1,1,1)})
        self.assertEqual(nodes[0], (2048,1,1,1))

    def test_underpacked_row_blocked_named(self):
        with self.assertRaisesRegex(RuntimeError, "GET_ROWS.*128, 1"):
            validate_replay_shapes(
                contract((128,16,1,1)),
                {"per_layer_token_embd.weight": (128,1,1,1)})

if __name__ == "__main__":
    unittest.main()
