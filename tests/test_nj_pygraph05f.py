import copy, unittest
from pathlib import Path
from tools.nj_pygraph.ple import validate_replay_shapes

W = "weight"; I = "input"; R = "region"
def op(i, name, shape, sources, params=None):
    return {"index": i, "name": name, "op": name, "type": 0,
            "shape": shape, "strides": [4, 4, 4, 4],
            "params": params or [0] * 16, "placement": "CUDA_Host",
            "sources": [{"kind": k, "ref": r} for k, r in sources]}

# Captured live PLE ops 0-32 shapes/sources (2026-12-28), adapted
# candidate inputs: residual query norm and conv window are in-graph
# in the real adapted contract; here node_160/conv window stand in as
# inputs with their captured shapes, which is what shape validation
# sees either way.
OPS = [
    op(0, "MUL_MAT", [2048,1,1,1], [(W,"blk.1.ple_value.weight"),(I,"ple_embd")]),
    op(1, "RESHAPE", [2048,1,1,1], [(R,0)]),
    op(2, "REPEAT", [2048,4,1,1], [(R,1)]),
    op(3, "MUL_MAT", [8192,1,1,1], [(W,"blk.1.ple_key.weight"),(I,"ple_embd")]),
    op(4, "RESHAPE", [2048,4,1,1], [(R,3)]),
    op(5, "RMS_NORM", [2048,4,1,1], [(R,4)]),
    op(6, "MUL", [2048,4,1,1], [(R,5),(W,"blk.1.ple_norm_key.weight")]),
    op(7, "MUL", [2048,4,1,1], [(I,"node_160"),(W,"blk.1.ple_norm_query.weight")]),
    op(8, "MUL", [2048,4,1,1], [(R,6),(R,7)]),
    op(9, "SUM_ROWS", [1,4,1,1], [(R,8)]),
    op(10, "SCALE", [1,4,1,1], [(R,9)]),
    op(11, "UNARY", [1,4,1,1], [(R,10)]),
    op(12, "UNARY", [1,4,1,1], [(R,10)]),
    op(13, "CLAMP", [1,4,1,1], [(R,12)]),
    op(14, "SQRT", [1,4,1,1], [(R,13)]),
    op(15, "MUL", [1,4,1,1], [(R,11),(R,14)]),
    op(16, "UNARY", [1,4,1,1], [(R,15)]),
    op(17, "MUL", [2048,4,1,1], [(R,2),(R,16)]),
    op(18, "RESHAPE", [8192,1,1,1], [(R,17)]),
    op(19, "RESHAPE", [2048,4,1,1], [(R,18)]),
    op(20, "RMS_NORM", [2048,4,1,1], [(R,19)]),
    op(21, "MUL", [2048,4,1,1], [(R,20),(W,"blk.1.ple_norm_conv.weight")]),
    op(22, "RESHAPE", [8192,1,1,1], [(R,21)]),
    op(23, "RESHAPE", [8192,1,1,1], [(R,22)]),
    op(24, "TRANSPOSE", [1,8192,1,1], [(R,23)]),
    op(25, "RESHAPE", [4,1,1,8192], [(W,"blk.1.ple_conv1d.weight")]),
    op(26, "CONV_2D_DW", [1,1,8192,1], [(R,25),(I,"conv_window")]),
    op(27, "RESHAPE", [1,8192,1,1], [(R,26)]),
    op(28, "TRANSPOSE", [8192,1,1,1], [(R,27)]),
    op(29, "CONT", [8192,1,1,1], [(R,28)]),
    op(30, "UNARY", [8192,1,1,1], [(R,29)]),
    op(31, "RESHAPE", [2048,4,1,1], [(R,30)]),
    op(32, "ADD", [2048,4,1,1], [(R,17),(R,31)]),
]
WEIGHT_SHAPES = {
    "blk.1.ple_value.weight": (2048, 2048, 1, 1),
    "blk.1.ple_key.weight": (2048, 8192, 1, 1),
    "blk.1.ple_norm_key.weight": (8192, 1, 1, 1),
    "blk.1.ple_norm_query.weight": (8192, 1, 1, 1),
    "blk.1.ple_norm_conv.weight": (8192, 1, 1, 1),
    "blk.1.ple_conv1d.weight": (4, 8192, 1, 1),
}
def contract():
    return {"inputs": {
                "ple_embd": {"shape": [2048,1,1,1]},
                "node_160": {"shape": [2048,4,1,1]},
                "conv_window": {"shape": [10,1,8192,1]}},
            "weights": {n: {} for n in WEIGHT_SHAPES},
            "ops": copy.deepcopy(OPS)}

class ReplayShapeTests(unittest.TestCase):
    def test_captured_ops_validate(self):
        nodes, adaptations = validate_replay_shapes(
            contract(), WEIGHT_SHAPES)
        self.assertEqual(len(nodes), 33)
        self.assertEqual(nodes[2], (2048,4,1,1))   # REPEAT target
        self.assertEqual(nodes[4], (2048,4,1,1))   # reshape crash site
        self.assertEqual(nodes[32], (2048,4,1,1))
        # ple_norm_* [8192,1] weights need reshaped views at 6/7/21
        self.assertEqual([a[0] for a in adaptations], [6,7,21])
        for _, _, wshape, target in adaptations:
            self.assertEqual(wshape, (8192,1,1,1))
            self.assertEqual(target, (2048,4,1,1))
    def test_repeat_incompatible_fails_named(self):
        c = contract(); c["ops"][2]["shape"] = [2048,3,1,1]
        # downstream would also break; repeat check fires first only
        # if target itself is not repeatable from [2048,1]... 3 % 1
        # is repeatable, so use a shrinking target instead
        c["ops"][2]["shape"] = [1024,4,1,1]
        with self.assertRaisesRegex(RuntimeError,
                                    "op 2 REPEAT cannot repeat"):
            validate_replay_shapes(c, WEIGHT_SHAPES)
    def test_reshape_element_mismatch_fails_named(self):
        c = contract(); c["ops"][4]["shape"] = [2048,5,1,1]
        with self.assertRaisesRegex(RuntimeError,
                                    "op 4 RESHAPE.*element count"):
            validate_replay_shapes(c, WEIGHT_SHAPES)
    def test_mul_mat_inner_mismatch_fails_named(self):
        shapes = dict(WEIGHT_SHAPES)
        shapes["blk.1.ple_value.weight"] = (1024, 2048, 1, 1)
        with self.assertRaisesRegex(RuntimeError,
                                    "op 0 MUL_MAT mul_mat inner dims"):
            validate_replay_shapes(contract(), shapes)
    def test_elementwise_incompatible_fails_named(self):
        c = contract()
        c["inputs"]["node_160"]["shape"] = [8192,1,1,1]
        with self.assertRaisesRegex(RuntimeError,
                                    "op 7 MUL source input:node_160"):
            validate_replay_shapes(c, WEIGHT_SHAPES)
    def test_computed_vs_captured_mismatch_fails_named(self):
        c = contract(); c["ops"][9]["shape"] = [2,4,1,1]
        with self.assertRaisesRegex(RuntimeError,
                                    "op 9 SUM_ROWS computed shape"):
            validate_replay_shapes(c, WEIGHT_SHAPES)
    def test_explicit_dims_not_template_calls(self):
        src = Path("tools/nj_pygraph/ple.py").read_text(
            encoding="utf-8")
        self.assertIn('"ggml_reshape_4d"', src)
        self.assertIn('"ggml_repeat_4d"', src)
        self.assertNotIn('"ggml_reshape"', src)
        self.assertNotIn('"ggml_repeat"', src)
        self.assertNotIn("_shape_tensor", src)
if __name__ == "__main__":
    unittest.main()
