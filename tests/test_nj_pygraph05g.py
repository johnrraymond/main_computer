import unittest
from tools.nj_pygraph.ple import (trace_derivation, validate_derivation,
                                  validate_replay_shapes)

def rec(step, rid, name, op, shape, src_ids=(), sources=(), typ=0):
    return {"step": step, "id": rid, "name": name, "op": op,
            "shape": list(shape), "strides": [4]*4, "params": [0]*16,
            "placement": "CUDA_Host", "type": typ,
            "src_ids": list(src_ids), "sources": list(sources)}

GGUF = {"per_layer_token_embd.weight":
        {"name": "per_layer_token_embd.weight",
         "shape": [2048, 248320, 1, 1], "type": 12,
         "strides": [144, 1152, 0, 0], "bytes": 1}}

def chain(step=0, base=0):
    return [
        rec(step, base+1, "inp_tokens", "NONE", [1,1,1,1], typ=26),
        rec(step, base+2, "node_5", "GET_ROWS", [2048,1,1,1],
            [base+3, base+1],
            ["per_layer_token_embd.weight", "inp_tokens"]),
        rec(step, base+4, "ple_embd", "RESHAPE", [2048,1,1,1],
            [base+2], ["node_5"]),
    ]

class TestDerivation(unittest.TestCase):
    def test_trace_to_token_and_gguf(self):
        d = trace_derivation(chain() + chain(1, 100), GGUF)
        self.assertEqual([o["op"] for o in d["ops"]],
                         ["GET_ROWS", "RESHAPE"])
        self.assertEqual(d["row_gather_weights"],
                         {"per_layer_token_embd.weight": True})
        self.assertEqual(validate_derivation(d), d)
        # Packed row shape validates: weight [2048,1], ids [1].
        nodes, _ = validate_replay_shapes(
            d, {"per_layer_token_embd.weight": (2048, 1, 1, 1)})
        self.assertEqual(nodes[-1], (2048, 1, 1, 1))

    def test_captured_intermediate_leaf_blocked(self):
        recs = chain()
        recs[1] = rec(0, 2, "node_5", "MUL", [2048,1,1,1],
                      [9, 1], ["l_last-0", "inp_tokens"])
        with self.assertRaisesRegex(RuntimeError,
                                    "captured intermediates"):
            trace_derivation(recs, GGUF)

    def test_missing_ple_embd_blocked(self):
        with self.assertRaisesRegex(RuntimeError, "ple_embd producer"):
            trace_derivation(chain()[:2], GGUF)

    def test_cross_step_inconsistent_blocked(self):
        recs = chain() + chain(1, 100)
        recs[-1]["shape"] = [2048, 2, 1, 1]
        with self.assertRaisesRegex(RuntimeError, "differs|output shape"):
            trace_derivation(recs, GGUF)

    def test_token_ids_non_get_rows_blocked(self):
        recs = [rec(0, 1, "inp_tokens", "NONE", [1,1,1,1], typ=26),
                rec(0, 2, "ple_embd", "RESHAPE", [2048,1,1,1],
                    [1], ["inp_tokens"])]
        # reshape element-count also invalid downstream; trace must
        # reject token use outside GET_ROWS first
        with self.assertRaisesRegex(RuntimeError, "not GET_ROWS"):
            trace_derivation(recs, GGUF)

    def test_validate_missing_derivation_blocked(self):
        with self.assertRaisesRegex(RuntimeError, "rerun --ple-capture"):
            validate_derivation(None)

if __name__ == "__main__":
    unittest.main()
