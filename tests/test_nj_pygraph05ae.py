import pathlib
import unittest

import numpy as np

from tools.nj_pygraph.recurrent import (GROUPED_TAIL_CHUNK,
                                        grouped_tail_pad,
                                        grouped_tail_topk)

ROOT = pathlib.Path(__file__).resolve().parents[1]


class Test05AEGroupedTail(unittest.TestCase):
    def test_chunk_is_four(self):
        # Live: chunk4 exact, chunk8 inexact in grouped mul_mat_id.
        self.assertEqual(GROUPED_TAIL_CHUNK, 4)

    def test_topk_matches_reference(self):
        rng = np.random.default_rng(20261230)
        probs = rng.random((128, 256)).astype(np.float32)
        probs /= probs.sum(axis=1, keepdims=True)
        ids, w = grouped_tail_topk(probs, 8)
        want = np.argsort(-probs, axis=1)[:, :8]
        self.assertTrue(np.array_equal(ids, want.astype(np.int32)))
        self.assertTrue(np.array_equal(
            w.view(np.uint32),
            probs[np.arange(128)[:, None], want].view(np.uint32)))

    def test_topk_discriminates_shifted_ids(self):
        rng = np.random.default_rng(7)
        probs = rng.random((16, 256)).astype(np.float32)
        ids, _ = grouped_tail_topk(probs, 8)
        self.assertFalse(np.array_equal(ids, np.roll(ids, 1, axis=0)))

    def test_topk_fails_closed(self):
        with self.assertRaises(Exception):
            grouped_tail_topk(np.full((4, 8), np.nan, np.float32), 2)
        with self.assertRaises(Exception):
            grouped_tail_topk(np.zeros((4, 8), np.float32), 9)
        with self.assertRaises(Exception):
            grouped_tail_topk(np.zeros(8, np.float32), 2)

    def test_pad(self):
        rows = np.arange(10, dtype=np.float32).reshape(5, 2)
        padded, pad = grouped_tail_pad(rows)
        self.assertEqual(pad, 3)
        self.assertEqual(padded.shape, (8, 2))
        self.assertTrue(np.array_equal(padded[:5], rows))
        self.assertTrue(np.array_equal(padded[5:], np.repeat(rows[-1:], 3, 0)))
        padded, pad = grouped_tail_pad(rows[:4])
        self.assertEqual((pad, padded.shape), (0, (4, 2)))
        padded, pad = grouped_tail_pad(rows[:2])
        self.assertEqual((pad, padded.shape), (2, (4, 2)))

    def test_pad_rejects_other_chunk(self):
        with self.assertRaises(Exception):
            grouped_tail_pad(np.zeros((8, 2), np.float32), chunk=8)

    def test_wiring_batched_only(self):
        capture = (ROOT / "tools/nj_pygraph/capture_api.py").read_text()
        self.assertEqual(capture.count("GroupedBlockTail(wm)"), 1)
        self.assertEqual(capture.count("grouped_tail=grouped_tail"), 1)
        self.assertIn('"grouped_tail": True', capture)
        recurrent = (ROOT / "tools/nj_pygraph/recurrent.py").read_text()
        self.assertIn("class GroupedBlockTail", recurrent)
        self.assertIn("grouped argsort_top_k is broken", recurrent)
        # Serial per-token tail retained.
        self.assertIn("row=self.tail.run(", recurrent)


if __name__ == "__main__":
    unittest.main()
