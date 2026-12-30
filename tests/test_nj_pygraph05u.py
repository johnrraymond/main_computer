import unittest
import numpy as np
from tools.nj_pygraph.ple import manual_ple_conv

class Test05U(unittest.TestCase):
    def test_manual_conv_taps_and_fma(self):
        rng = np.random.default_rng(7)
        win = rng.standard_normal((8192, 10), dtype=np.float32)
        w = rng.standard_normal((8192, 4), dtype=np.float32)
        out = manual_ple_conv(win.reshape(-1), w)
        # Independent f64 reference must agree to f32 rounding scale;
        # exactness vs oracle is live-proven, this checks tap wiring.
        ref = np.sum(w.astype(np.float64) * win[:, [0,3,6,9]].astype(np.float64), axis=1)
        self.assertTrue(np.allclose(out, ref, rtol=1e-6, atol=1e-6))
        # Non-tap positions must not affect output.
        win2 = win.copy(); win2[:, [1,2,4,5,7,8]] += 100.0
        out2 = manual_ple_conv(win2.reshape(-1), w)
        self.assertTrue(np.array_equal(out.view(np.uint32), out2.view(np.uint32)))
    def test_cpu_backend_for_cuda_host(self):
        import inspect
        from tools.nj_pygraph import ple
        src = inspect.getsource(ple.PleGraph.__init__)
        self.assertIn('startswith("CUDA0")', src)
if __name__ == "__main__":
    unittest.main()
