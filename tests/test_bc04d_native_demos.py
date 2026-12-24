import unittest
from tools import bc04d_native_demos as b
class Tests(unittest.TestCase):
    def test_candidates_native_not_elementary(self):
        self.assertIn('infinigen-indoors',b.CANDIDATES)
        self.assertTrue(all('native' in c['demo'] or 'existing' in c['demo'] for c in b.CANDIDATES.values()))
if __name__=='__main__': unittest.main()
