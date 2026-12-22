import unittest
from tools import nanojev_aggregate_check as G
from tools import nanojev_qwen_private_verification as P


class Aggregate(unittest.TestCase):
    def test_detects_one_bad_cell(self):
        m = P.fixture(3, 64)
        r = G.run(m, [5, 9, 17, 33], str, 5, 0)
        self.assertTrue(r['success'])
        self.assertEqual(r['bad_cells'], [[3, 0]])
        self.assertTrue(r['detected'])
        self.assertLessEqual(r['aggregate_norm_honest'], 1e-6)
        self.assertGreater(r['aggregate_norm_forged'], 1e-6)
        self.assertGreater(r['opening']['bytes_int8'], 0)


if __name__ == '__main__':
    unittest.main()
