import pathlib
import unittest

import numpy as np

from tools.nj_pygraph import conventional
from tools.nj_pygraph.conventional import manual_custom


class Test05X(unittest.TestCase):
    def test_flash_rows_compact_cache_wiring(self):
        src = pathlib.Path(
            "tools/nj_pygraph/conventional.py").read_text(
                encoding="utf-8")
        self.assertIn("ggml_flash_attn_ext_rows", src)
        self.assertNotIn('"ggml_flash_attn_ext"', src)
        self.assertIn("self._k_cache = d.T(256, 2, 256, 1, typ=1)", src)
        self.assertIn("self._v_cache = d.T(256, 2, 256, 1, typ=1)", src)
        self.assertIn("b.put_raw(self._k_cache, self._k_hist)", src)
        self.assertIn("b.put_raw(self._v_cache, self._v_hist)", src)
        self.assertNotIn("gather_kv", src)
        self.assertFalse(hasattr(conventional, "gather_kv"))

    def test_rows_index_compact_cache(self):
        # kv_rows entries must address the 256-row cache directly;
        # pooled+tail steps 4-6 were the gathered-512 failure.
        for step in range(8):
            mask, rows = manual_custom(step)
            live = rows[rows >= 0]
            self.assertTrue(np.all(live < 256))
            self.assertEqual(sorted(int(r) for r in live),
                             list(range(step + 1)))
            self.assertTrue(np.array_equal(
                np.flatnonzero(mask == 0), np.flatnonzero(rows >= 0)))


if __name__ == "__main__":
    unittest.main()
