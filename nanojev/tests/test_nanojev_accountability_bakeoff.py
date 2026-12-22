import unittest
from tools import nanojev_accountability_bakeoff as B


class Bakeoff(unittest.TestCase):
    def test_measured_arithmetic(self):
        rows = {r['technique']: r for r in B.techniques()}
        self.assertAlmostEqual(rows['cell random-16']['detection'],
                               1 - 0.9809523809523809, places=9)
        self.assertEqual(rows['cell tail-1 mandatory']['detection'], 0.0)
        self.assertAlmostEqual(
            rows['response-sample re-execution 2%']['stake_multiple'], 50.0)
        self.assertEqual(rows['aggregate residual (int16 opening)']['detection'], 1.0)
        # Response sampling buys the same detection as cell sampling at
        # orders of magnitude fewer defender bytes.
        self.assertLess(rows['response-sample re-execution 2%']['defender_bytes'] * 1000,
                        rows['cell random-16']['defender_bytes'])


if __name__ == '__main__':
    unittest.main()
