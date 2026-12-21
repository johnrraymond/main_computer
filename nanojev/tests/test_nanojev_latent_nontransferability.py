import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from tools import nanojev_latent_nontransferability as N


class NonTransferabilityTests(unittest.TestCase):
    def test_honest_margin_and_certificate(self):
        x = np.array([[4., 1., -3.], [1., 6., 2.]], dtype=np.float32)
        ids = np.array([0, 1], dtype=np.uint32)
        np.testing.assert_allclose(N.claimed_margins(x, ids), [3, 4])
        vals = N.certificate(x, x.copy(), ids, 2, [1, 4, 8])
        self.assertEqual([b["conditional_soundness_bits"] for b in vals], [1, 4, 8])
        self.assertTrue(all(b["accepted"] for b in vals))

    def test_no_certificate_for_noncanonical_or_tied_label(self):
        x = np.array([[4., 1., 0.]], dtype=np.float32)
        for ids, raw in (([1], x), ([0], np.array([[4., 4., 0.]], dtype=np.float32))):
            r = N.certificate(raw, raw.copy(), np.array(ids), 2, [1, 2])
            self.assertTrue(all(not b["accepted"] and b["conditional_soundness_bits"] is None for b in r))

    def test_small_ball_theorem_exhaustive_abstract(self):
        # Abstract integer residuals only: verify the sign-symmetry lemma,
        # not construction or search for modified model outputs.
        patterns = list(itertools.product((-1, 1), repeat=4))
        for residual in ((4, 0, 0, 0), (4, 3, -3, 2), (4, 4, 4, 4), (4, -7, 9, 5)):
            for width in (1, 2, 4):
                idx = np.arange(4) % width
                vals = [np.bincount(idx, weights=np.asarray(residual)*np.asarray(s), minlength=width)
                        for s in patterns]
                self.assertLessEqual(sum(np.max(np.abs(v)) < 4 for v in vals), len(patterns)//2)

    def test_numerical_allowance_and_reproducible_honesty(self):
        raw = np.array([[5., 1., -2., 0.]], dtype=np.float32)
        self.assertGreater(N.rounding_allowance(raw, raw, 2)[0], 0)
        with patch.object(N, "independent_signs", return_value=np.ones(4)) as signs:
            r = N.certificate(raw, raw, np.array([0]), 2, [1, 8])
            self.assertEqual(signs.call_count, 8)
            self.assertTrue(r[-1]["accepted"])

    def test_fixture_cli_scope(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"report.json"
            rc = N.main(["--engine", "fixture", "--max-prompts", "1",
                         "--max-new-tokens", "4", "--relative", ".005",
                         "--noise-ratios", "64", "--widths", "16", "256",
                         "--banks", "2", "8", "--output", str(path)])
            self.assertEqual(rc, 0)
            report = json.loads(path.read_text())
            self.assertEqual(report["status"], "FIXTURE_ONLY")
            self.assertFalse(report["standalone_watermark_proof"])
            self.assertFalse(report["execution_proof"])
            self.assertFalse(report["production_admitted"])
            self.assertTrue(report["independent_full_reference_required"])
            self.assertEqual(len(report["summary"]), 4)
            self.assertTrue(all(s["joint_accepted"] == 1 for s in report["summary"].values()))


if __name__ == "__main__":
    unittest.main()
