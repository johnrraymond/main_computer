import unittest
from tools.nj_pygraph.ple import (trace_derivation, validate_derivation,
                                  validate_replay_shapes)

def rec(step, rid, name, op, shape, src_ids=(), sources=(), typ=0,
        src_meta=None, view_offs=0):
    r = {"step": step, "id": rid, "name": name, "op": op,
         "shape": list(shape), "strides": [4, 8192, 8192, 8192],
         "params": [0]*16, "placement": "CUDA_Host", "type": typ,
         "src_ids": list(src_ids), "sources": list(sources),
         "view_offs": view_offs}
    if src_meta is not None:
        r["src_meta"] = src_meta
    return r

# per_layer row holds all layers: [2048*4, vocab]; VIEW slices layer1.
GGUF = {"per_layer_token_embd.weight":
        {"name": "per_layer_token_embd.weight",
         "shape": [8192, 248320, 1, 1], "type": 12,
         "strides": [144, 9216, 0, 0], "bytes": 1},
        "token_embd.weight":
        {"name": "token_embd.weight", "shape": [2048, 248320, 1, 1],
         "type": 12, "strides": [144, 1152, 0, 0], "bytes": 1}}

def live_chain(step=0, base=0, leaf_type=26, with_meta=True):
    meta = [{"name": "per_layer_token_embd.weight", "type": 12,
             "shape": [8192, 248320, 1, 1], "strides": [144]*4,
             "params": [0]*16, "op": "NONE", "backend": "CPU_Mapped",
             "view_offs": 0},
            {"name": "leaf_1", "type": leaf_type, "shape": [1, 1, 1, 1],
             "strides": [4]*4, "params": [0]*16, "op": "NONE",
             "backend": "CPU", "view_offs": 0}] if with_meta else None
    return [
        # node_0 GET_ROWS: weight + no-producer leaf_1 (id 99 absent)
        rec(step, base+2, "node_0", "GET_ROWS", [8192, 1, 1, 1],
            [base+3, base+99],
            ["per_layer_token_embd.weight", "leaf_1"], src_meta=meta),
        rec(step, base+4, "node_1", "VIEW", [2048, 1, 1, 1],
            [base+2], ["node_0"], view_offs=2048*4),
        rec(step, base+5, "ple_embd", "RESHAPE", [2048, 1, 1, 1],
            [base+4], ["node_1"]),
    ]

class TestLeaf1Derivation(unittest.TestCase):
    def test_unnamed_integer_leaf_is_token_ids(self):
        d = trace_derivation(live_chain() + live_chain(1, 100), GGUF)
        self.assertEqual([o["op"] for o in d["ops"]],
                         ["GET_ROWS", "VIEW", "RESHAPE"])
        self.assertEqual(d["ops"][0]["sources"][1],
                         {"kind": "input", "ref": "token_ids"})
        self.assertEqual(d["row_gather_weights"],
                         {"per_layer_token_embd.weight": True})
        self.assertEqual(validate_derivation(d), d)

    def test_layer_slice_view_offset_preserved(self):
        d = trace_derivation(live_chain(), GGUF)
        self.assertEqual(d["ops"][1]["view_offs"], 2048*4)
        self.assertEqual(d["layer_slice_views"][0]["view_offs_bytes"],
                         2048*4)
        self.assertEqual(d["layer_slice_views"][0]["source_shape"],
                         [8192, 1, 1, 1])
        # Packed row [8192,1] -> VIEW [2048,1] -> RESHAPE validates.
        nodes, _ = validate_replay_shapes(
            d, {"per_layer_token_embd.weight": (8192, 1, 1, 1)})
        self.assertEqual(nodes[-1], (2048, 1, 1, 1))

    def test_unnamed_leaf_without_meta_still_token_index(self):
        d = trace_derivation(live_chain(with_meta=False), GGUF)
        self.assertEqual(d["ops"][0]["sources"][1]["ref"], "token_ids")

    def test_float_leaf_blocked_as_intermediate(self):
        with self.assertRaisesRegex(RuntimeError,
                                    "captured intermediates"):
            trace_derivation(live_chain(leaf_type=0), GGUF)

    def test_integer_leaf_wrong_consumer_blocked(self):
        recs = live_chain()
        recs[0] = rec(0, 2, "node_0", "MUL", [8192, 1, 1, 1],
                      [3, 99], ["per_layer_token_embd.weight", "leaf_1"],
                      src_meta=live_chain()[0]["src_meta"])
        with self.assertRaisesRegex(RuntimeError,
                                    "captured intermediates"):
            trace_derivation(recs, GGUF)

if __name__ == "__main__":
    unittest.main()
