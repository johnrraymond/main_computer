import secrets, unittest
import numpy as np
from tools import nanojev_cell_audit as A
from tools import nanojev_qwen_private_verification as P
from tools import nanojev_chain_forge as F

PROMPT, BUDGET = [5, 9, 17, 33], 5

class Skips(A.Worker):
    """Skips layer 1 everywhere (identity)."""
    def cell(self, l, x, p, past):
        out, e = super().cell(l, x, p, past)
        return (x if l == 1 else out), e

class OneBad(A.Worker):
    def cell(self, l, x, p, past):
        out, e = super().cell(l, x, p, past)
        return (out + 1e-9 if (p, l) == (1, 0) else out), e

class Liar(A.Worker):
    def choose(self, lg):
        return (super().choose(lg) + 1) % self.m.vocab

class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = P.fixture(3, 64)
        cls.h = secrets.token_bytes(16)
        cls.key = A.HeadKey(cls.m)

    def make(self, kind=A.Worker):
        return kind(self.m, self.h, PROMPT, BUDGET)

    def check(self, w, k=10**6, **kw):
        return A.verify(self.m, self.h, PROMPT, BUDGET, w, k, **kw)

    def test_matches_canonical_generation(self):
        w = self.make()
        ref = P.causal(self.m, P.Worker(self.m, 16, 64), PROMPT, BUDGET, lambda *a: None, 'R')
        self.assertEqual(w.tokens, ref)
        self.assertEqual(self.check(w)['tokens'], ref)
        self.assertEqual(self.check(w, headkey=self.key)['tokens'], ref)

    def test_skipped_layer(self):
        with self.assertRaisesRegex(ValueError, 'CELL_STATE'):
            self.check(self.make(Skips), cells=[(0, 1)])

    def test_single_bad_cell_only_if_sampled(self):
        w = self.make(OneBad)
        with self.assertRaisesRegex(ValueError, 'CELL_STATE:1/0'):
            self.check(w, cells=[(1, 0)])
        self.check(w, cells=[(0, 0)])      # documented miss

    def test_wrong_token(self):
        w = self.make(Liar)
        for kw in ({}, dict(headkey=self.key)):
            with self.assertRaisesRegex(ValueError, 'GREEDY_TOKEN'):
                self.check(w, k=0, **kw)

    def test_tamper_after_commit(self):
        w = self.make()
        w.S[1][1] = w.S[1][1] + 1
        with self.assertRaisesRegex(ValueError, 'MERKLE'):
            self.check(w)

    def test_forged_logits_and_binding(self):
        w = self.make()
        w.raw[0] = w.raw[0].copy(); w.raw[0][0] += 1
        with self.assertRaisesRegex(ValueError, 'HEAD_CHECK'):
            self.check(w, headkey=self.key)
        with self.assertRaisesRegex(ValueError, 'COMMITMENT'):
            A.verify(self.m, b'other', PROMPT, BUDGET, self.make(), 1)

    def test_escape(self):
        self.assertAlmostEqual(A.escape(10, 1, 3), .7)
        self.assertEqual(A.escape(10, 8, 3), 0.)

class Forge(unittest.TestCase):
    def test_njlv22_statistic_passes_without_inference(self):
        r = F.main()
        self.assertTrue(r['tokens_forced'])
        self.assertGreater(r['minimum'], .99)

if __name__ == '__main__':
    unittest.main()
