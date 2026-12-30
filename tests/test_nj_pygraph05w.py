import unittest

import numpy as np

from tools.nj_pygraph.conventional import (
    FLASH_OP_PARAMS, ROPE_SECTIONS, manual_custom,
    rope_position)


def selected(step):
    mask, rows = manual_custom(step)
    return ([int(i) for i in np.flatnonzero(mask == 0)],
            [(int(i), int(rows[i])) for i in np.flatnonzero(rows >= 0)])


class Test05W(unittest.TestCase):
    def test_custom_step0_live(self):
        # Live capture 2026-12-29: sel zero [256], rows [(256,0)].
        self.assertEqual(selected(0), ([256], [(256, 0)]))

    def test_custom_step1_live(self):
        self.assertEqual(selected(1),
                         ([256, 257], [(256, 1), (257, 0)]))

    def test_custom_completed_block_live(self):
        self.assertEqual(selected(3),
                         ([0, 1, 2, 3],
                          [(0, 0), (1, 1), (2, 2), (3, 3)]))

    def test_custom_block_plus_tail_live(self):
        idx, rows = selected(6)
        self.assertEqual(idx, [0, 1, 2, 3, 256, 257, 258])
        self.assertEqual(rows[-3:], [(256, 6), (257, 5), (258, 4)])

    def test_custom_mask_rows_consistent(self):
        for step in (0, 1, 2, 3, 4, 7, 15, 31):
            mask, rows = manual_custom(step)
            self.assertEqual(mask.dtype, np.float16)
            self.assertEqual(rows.dtype, np.int32)
            self.assertTrue(np.array_equal(
                np.flatnonzero(mask == 0), np.flatnonzero(rows >= 0)))
            self.assertTrue(np.all(np.isneginf(mask[rows < 0])))
            # Every position 0..step selected exactly once.
            self.assertEqual(sorted(int(r) for r in rows if r >= 0),
                             list(range(step + 1)))

    def test_custom_out_of_range_fails_closed(self):
        for step in (-1, 256, 1000):
            with self.assertRaises(RuntimeError):
                manual_custom(step)

    def test_captured_params(self):
        # Captured FLASH_ATTN_EXT params: scale 0.0625 bits, then 10.
        self.assertEqual(FLASH_OP_PARAMS, (1031798784, 0, 0, 10))
        self.assertEqual(ROPE_SECTIONS, (11, 11, 10, 0))
        self.assertEqual(rope_position(5).tolist(), [5, 5, 5, 0])

    def test_layers03_smoke_wiring(self):
        import pathlib
        smoke = pathlib.Path("tools/nj_pygraph_smoke.py").read_text(
            encoding="utf-8")
        self.assertIn("run_layers03(a.count or 2, a.repeats)", smoke)
        cap = pathlib.Path(
            "tools/nj_pygraph/capture_api.py").read_text(encoding="utf-8")
        self.assertIn("axis2_layer3_claimed", cap)
        self.assertIn("layers03.json", cap)


if __name__ == "__main__":
    unittest.main()
