import pathlib, unittest

class Test05AA(unittest.TestCase):
    def test_mixer_cuda_only(self):
        head = pathlib.Path("tools/nj_pygraph/head.py").read_text()
        # Both mixer and projection graphs on CUDA; none on CPU.
        self.assertEqual(head.count("_HeadGraph(b, cuda, wm)"), 2)
        self.assertNotIn("_HeadGraph(b, cpu, wm)", head)
        self.assertIn("FINAL HEAD WIRED mixer CUDA unfused", head)
        # Form unchanged from 05Z (twiddle-proven exact on CUDA).
        self.assertIn("b.unary(c, lo, 10)", head)   # silu
        self.assertIn("b.unary(c, gate, 7)", head)  # sigmoid
        self.assertIn("0.25", head)
        self.assertNotIn("hc_pre_gated", head)

if __name__ == "__main__":
    unittest.main()
