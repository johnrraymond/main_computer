import unittest
from tools import nanojev_cell_sweep as S
from tools import nanojev_cell_audit as A
from tools import nanojev_qwen_private_verification as P
import numpy as np


class Sweep(unittest.TestCase):
    def setUp(self):
        self.m, self.prompt = P.fixture(3, 64), [5, 9, 17, 33]
        self.honest = A.Worker(self.m, b'h', self.prompt, 5)
        lg = A.logits(self.m, self.honest.S[len(self.prompt) - 1][self.m.layers])[1]
        self.target = int(np.argsort(lg)[-2])

    def test_final_layer_reproduces_one_bad_cell(self):
        row = S.attack(self.m, b'h', self.prompt, 5, self.honest,
                       self.m.layers - 1, 's', self.target, 1.0, 1000)
        self.assertTrue(row['success'])
        self.assertEqual(row['bad_cells'], [[3, self.m.layers - 1]])
        self.assertTrue(row['tail1'].startswith('REJECTED'))
        # Fixture trace has 16 cells, so random-16 is exhaustive here;
        # the 98.1% miss rate is the real-weights N=840 case (NJLV24).
        self.assertEqual(row['miss_random_16'],
                         A.escape(row['total_cells'], 1, 16))
        self.assertGreater(row['evals'], 0)
        self.assertIsNotNone(row['delta_tier'])

    def test_early_layer_tail_audit_verdict_recorded(self):
        row = S.attack(self.m, b'h', self.prompt, 5, self.honest,
                       0, 's', self.target, 1.0, 1000)
        if row['success']:
            self.assertEqual(row['bad_cells'], [[3, 0]])
            # Faithful downstream: final-layer state is honest given the
            # forged predecessor, so tail-1 cannot see the injection.
            self.assertEqual(row['tail1'], 'ACCEPTED_FORGERY')
            self.assertAlmostEqual(row['miss_stratum'], 1 - 1 / (row['total_cells'] // self.m.layers))
        else:
            self.assertEqual(row['failure'], 'STEER_BUDGET_EXHAUSTED')

    def test_skv_variant_one_bad_cell(self):
        row = S.attack(self.m, b'h', self.prompt, 5, self.honest,
                       self.m.layers - 1, 'skv', self.target, 1.0, 1000)
        self.assertTrue(row['success'])
        self.assertEqual(row['bad_cells'], [[3, self.m.layers - 1]])

    def test_perplexity_finite(self):
        ppl = S.perplexity(self.m, b'h', self.prompt, self.honest.tokens)
        self.assertTrue(np.isfinite(ppl) and ppl > 0)


if __name__ == '__main__':
    unittest.main()


class GradientAttacker(unittest.TestCase):
    def test_margin_gradient_matches_finite_difference(self):
        m, prompt = P.fixture(3, 64), [5, 9, 17, 33]
        honest = A.Worker(m, b'h', prompt, 5)
        p0 = len(prompt) - 1
        past = [[honest.K[q][l] for q in range(p0)] for l in range(m.layers)]
        h = honest.S[p0][1].copy()
        _, g = S.margin_grad(m, h, 0, p0, past, 7)
        rng = np.random.default_rng(0)
        d = rng.normal(size=len(h)); d /= np.linalg.norm(d)
        eps = 1e-6
        vp, _ = S.margin_grad(m, h + eps * d, 0, p0, past, 7)
        vm, _ = S.margin_grad(m, h - eps * d, 0, p0, past, 7)
        self.assertAlmostEqual(float(g @ d), (vp - vm) / (2 * eps), places=6)
