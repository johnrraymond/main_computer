import unittest
from tools import nanojev_cell_attack as X
from tools import nanojev_cell_audit as A
from tools import nanojev_qwen_private_verification as P

class Attack(unittest.TestCase):
    def test_one_bad_cell_and_tail_audit(self):
        m, prompt = P.fixture(3, 64), [5, 9, 17, 33]
        honest = A.Worker(m, b'h', prompt, 5)
        w = X.OneCell(m, b'h', prompt, 5, index=1)
        self.assertNotEqual(w.tokens[1], honest.tokens[1])
        self.assertEqual(X.bad_cells(m, prompt, w), [(4, m.layers - 1)])
        A.verify(m, b'h', prompt, 5, w, 0, cells=[(0, 0)])   # passes when unsampled
        with self.assertRaisesRegex(ValueError, 'CELL_STATE:4/1'):
            A.verify(m, b'h', prompt, 5, w, 0,
                     cells=X.tail_cells(m, prompt, w.tokens, 1, 0))

if __name__ == '__main__':
    unittest.main()
