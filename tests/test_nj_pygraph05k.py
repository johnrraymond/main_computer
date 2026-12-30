import unittest
import numpy as np
from tools.nj_pygraph.ple import (layout_row_indices, candidate_layouts,
    apply_layout_transpose, discriminate_layouts, validate_derivation)

class LayoutIndices(unittest.TestCase):
    def test_consecutive(self):
        self.assertEqual(layout_row_indices(
            "consecutive_rows", 16 * 100, 16, 3), list(range(48, 64)))
    def test_layer_major(self):
        self.assertEqual(layout_row_indices(
            "layer_major_strided", 16 * 100, 16, 3),
            [i * 100 + 3 for i in range(16)])
    def test_single_row(self):
        self.assertEqual(layout_row_indices(
            "single_row_2048", 100, 1, 3), [3])
    def test_token_out_of_range_blocked(self):
        with self.assertRaises(RuntimeError):
            layout_row_indices("consecutive_rows", 1600, 16, 100)
    def test_unknown_blocked(self):
        with self.assertRaises(RuntimeError):
            layout_row_indices("nope", 1600, 16, 3)

class Candidates(unittest.TestCase):
    def test_128x16_candidates(self):
        c = candidate_layouts((128, 1600, 1, 1), [128, 16, 1, 1])
        kinds = {(x["kind"], x["transpose"]) for x in c}
        self.assertIn(("consecutive_rows", False), kinds)
        self.assertIn(("layer_major_strided", False), kinds)
        self.assertIn(("consecutive_rows", True), kinds)
    def test_2048_wide_candidate(self):
        c = candidate_layouts((2048, 100, 1, 1), [128, 16, 1, 1])
        self.assertEqual({x["kind"] for x in c}, {"single_row_2048"})
    def test_no_candidates_blocked(self):
        with self.assertRaises(RuntimeError):
            candidate_layouts((64, 100, 1, 1), [128, 16, 1, 1])

class Transpose(unittest.TestCase):
    def test_transpose_roundtrip_shape(self):
        a = np.arange(2048, dtype=np.float32)
        b = apply_layout_transpose(a, [128, 16, 1, 1])
        self.assertEqual(b.shape, (2048,))
        # element (i=1,j=0) in ggml order is flat[1]; transposed
        # storage puts stored[0,1]=flat[1] at ggml (1,0) too, while
        # stored[1,0]=flat[128] lands at ggml (0,1)=flat index 128.
        self.assertEqual(b[128], a[1])
        self.assertEqual(b[1], a[16])

class Discriminate(unittest.TestCase):
    def test_exact_found(self):
        cands = [{"kind": "a", "transpose": False},
                 {"kind": "b", "transpose": False}]
        exact, results = discriminate_layouts(
            cands, lambda c: [{"exact": c["kind"] == "b"}])
        self.assertEqual(exact["kind"], "b")
        self.assertEqual(len(results), 2)
    def test_none_exact(self):
        exact, _ = discriminate_layouts(
            [{"kind": "a", "transpose": False}],
            lambda c: [{"exact": False}])
        self.assertIsNone(exact)

class ValidateLayout(unittest.TestCase):
    def _deriv(self, layout=None):
        d = {"schema": "NJ_PYGRAPH05G-PLE-EMBD-DERIVATION-1",
             "inputs": {"token_ids": {}},
             "row_gather_weights": {"per_layer_token_embd.weight": True}}
        if layout is not None:
            d["row_layout"] = layout
        return d
    def test_missing_layout_blocked_when_required(self):
        with self.assertRaises(RuntimeError):
            validate_derivation(self._deriv(), require_layout=True)
    def test_recorded_exact_layout_passes(self):
        d = self._deriv({"per_layer_token_embd.weight":
                         {"kind": "layer_major_strided",
                          "transpose": False, "exact": True}})
        self.assertEqual(validate_derivation(d, require_layout=True), d)
    def test_unexact_layout_blocked(self):
        d = self._deriv({"per_layer_token_embd.weight":
                         {"kind": "consecutive_rows",
                          "transpose": False, "exact": False}})
        with self.assertRaises(RuntimeError):
            validate_derivation(d, require_layout=True)

if __name__ == "__main__":
    unittest.main()
