import pathlib
import unittest

from tools.nj_pygraph.capture_api import MAX_CHAIN_COUNT, chain_context


class Test05AB(unittest.TestCase):
    def test_context_sizing(self):
        self.assertEqual(MAX_CHAIN_COUNT, 256)
        # Qualified small counts keep the original 256 context.
        for count in (2, 8, 16, 128):
            self.assertEqual(chain_context(count), 256)
        # Beyond that, context grows with headroom over decode
        # positions 0..count-1; count256 must exceed 256.
        self.assertEqual(chain_context(129), 257)
        self.assertEqual(chain_context(256), 384)
        for count in range(2, 257):
            self.assertGreater(chain_context(count), count)

    def test_count_fail_closed(self):
        for bad in (0, 1, 257, 512, -1, "128", None, 128.0, True):
            with self.assertRaises(RuntimeError):
                chain_context(bad)

    def test_chain_wiring_uses_sized_context(self):
        src = pathlib.Path(
            "tools/nj_pygraph/capture_api.py").read_text(
                encoding="utf-8")
        self.assertIn("context = chain_context(count)", src)
        self.assertIn("context=context,", src)
        self.assertIn('"context": context,', src)
        # The old 2/8/16 chain guard is gone.
        self.assertNotIn("count must be 2/8/16", src)
        smoke = pathlib.Path(
            "tools/nj_pygraph_smoke.py").read_text(encoding="utf-8")
        self.assertIn("count 2..256 (05AB)", smoke)


if __name__ == "__main__":
    unittest.main()
