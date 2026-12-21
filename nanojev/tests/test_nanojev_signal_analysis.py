import unittest
import numpy as np
from tools.nanojev_signal_analysis import analyze, fit, predict


class SignalAnalysisTest(unittest.TestCase):
    def test_ridge_intercept(self):
        x = np.arange(8).reshape(-1, 1)
        y = np.full((8, 2), 3.)
        np.testing.assert_allclose(predict(fit(x, y), [[12.]]), [[3., 3.]])

    def test_balanced_label_recovery_and_joint(self):
        rng = np.random.default_rng(42)
        def rows(n):
            result = []
            for i in range(n):
                f = rng.normal(size=4)
                clean = np.r_[f, np.zeros(4)]
                marked = clean + np.c_[np.zeros((4, 4)), np.eye(4)]
                result.append(dict(h=np.stack([np.vstack((clean, marked))]),
                                   cond=f, preserved=np.array([True, True, True, False])))
            return result
        train, test = rows(24), rows(8)
        result, _ = analyze(train, test)
        r = result[0]
        self.assertEqual(r['trials'], 32)
        self.assertEqual(r['oracle_hits'], 32)
        self.assertEqual(r['conditioned_hits'], 32)
        self.assertEqual(r['conditioned_joint'], 24)
        self.assertEqual(r['clean_control_hits'], 8)
        self.assertGreater(r['signal_to_variation'], 0)

    def test_zero_signal(self):
        rows = [dict(h=np.tile(np.arange(4.), (1, 5, 1)),
                     cond=np.array([i]), preserved=np.ones(4, dtype=bool)) for i in range(6)]
        result, _ = analyze(rows[:3], rows[3:])
        r = result[0]
        self.assertEqual(r['signal_to_variation'], 0)
        self.assertEqual(r['oracle_hits'], 3)
        self.assertEqual(r['conditioned_hits'], 3)
