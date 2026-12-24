import unittest
from tools import bc04c_external_bakeoff as b
class Tests(unittest.TestCase):
    def test_guest_modes_and_external_ledger(self):
        self.assertIn('geometry-nodes',b.GUEST);self.assertIn('BC04C_RENDER_COMPLETE',b.GUEST)
        self.assertEqual(set(b.EXTERNAL),{'infinigen','infinigen-indoors','blenderproc'})
if __name__=='__main__': unittest.main()
