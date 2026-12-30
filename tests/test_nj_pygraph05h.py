import io, json, unittest
from contextlib import redirect_stdout
import numpy as np
from tools.nj_pygraph.capture_api import boundary_diagnostics, compare_boundary

class Diagnostics(unittest.TestCase):
    def test_exact(self):
        a = np.array([1.0, -0.0, 3.5], dtype=np.float32)
        d = boundary_diagnostics(a, a.copy())
        self.assertTrue(d["exact"]); self.assertEqual(d["different_words"], 0)
        self.assertIsNone(d["first_different_index"])
        self.assertEqual(d["max_abs_error"], 0.0)
        self.assertEqual(d["relative_error"], 0.0)

    def test_divergence_fields(self):
        ref = np.array([1.0, 2.0, 4.0], dtype=np.float32)
        cand = np.array([1.0, 2.5, 4.0], dtype=np.float32)
        d = boundary_diagnostics(cand, ref)
        self.assertFalse(d["exact"]); self.assertEqual(d["different_words"], 1)
        self.assertEqual(d["first_different_index"], 1)
        self.assertEqual(d["expected_value"], 2.0)
        self.assertEqual(d["actual_value"], 2.5)
        self.assertAlmostEqual(d["max_abs_error"], 0.5)
        self.assertGreater(d["relative_error"], 0)

    def test_signed_zero_is_different_word(self):
        d = boundary_diagnostics(np.array([0.0], np.float32),
                                 np.array([-0.0], np.float32))
        self.assertFalse(d["exact"]); self.assertEqual(d["different_words"], 1)
        self.assertEqual(d["max_abs_error"], 0.0)

    def test_shape_mismatch_reported_not_raised(self):
        d = boundary_diagnostics(np.zeros(2, np.float32),
                                 np.zeros(3, np.float32))
        self.assertFalse(d["exact"]); self.assertIsNone(d["different_words"])
        self.assertEqual(d["candidate_shape"], [2])

    def test_compare_boundary_prints_and_raises(self):
        out = io.StringIO()
        with redirect_stdout(out):
            with self.assertRaises(RuntimeError) as cm:
                compare_boundary("ple_embd derivation token0",
                                 np.array([9.0], np.float32),
                                 np.array([1.0], np.float32))
        line = out.getvalue()
        self.assertIn("BOUNDARY ple_embd derivation token0", line)
        payload = json.loads(line.split("token0 ", 1)[1])
        self.assertEqual(payload["expected_value"], 1.0)
        self.assertEqual(payload["actual_value"], 9.0)
        self.assertIn("FIRST DIVERGENCE", str(cm.exception))

    def test_zero_reference_relative_error(self):
        d = boundary_diagnostics(np.array([1.0], np.float32),
                                 np.array([0.0], np.float32))
        self.assertEqual(d["relative_error"], "inf")
        json.dumps(d)  # must stay JSON-serializable

if __name__ == "__main__":
    unittest.main()
