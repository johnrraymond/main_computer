import inspect, pathlib, unittest
from tools.nj_pygraph import capture_api
from tools.nj_pygraph.head import output_weight_name, HEAD_WEIGHTS, VOCAB

class Test05Z(unittest.TestCase):
    def test_output_weight_tied_fallback(self):
        self.assertEqual(output_weight_name({"output.weight":1,
                                             "token_embd.weight":1}),
                         "output.weight")
        self.assertEqual(output_weight_name({"token_embd.weight":1}),
                         "token_embd.weight")
        with self.assertRaises(RuntimeError):
            output_weight_name({})
    def test_head_weights_and_vocab(self):
        self.assertEqual(HEAD_WEIGHTS, ("output_hc_norm.weight",
            "output_hc_down.weight", "output_hc_up.weight"))
        self.assertEqual(VOCAB, 248320)
    def test_wiring(self):
        self.assertFalse(inspect.signature(
            capture_api.run_layers).parameters["final_head"].default)
        src = pathlib.Path("tools/nj_pygraph/capture_api.py").read_text()
        self.assertIn("final head qualified only on layers40", src)
        self.assertIn('"result_norm", "result_output"', src)
        self.assertIn("decode_logits", src)
        self.assertIn("FINAL HEAD MUTATION AND RESTORATION", src)
        smoke = pathlib.Path("tools/nj_pygraph_smoke.py").read_text()
        self.assertIn('"--final-head"', smoke)
        self.assertIn("--final-head requires --layers 40", smoke)
        head = pathlib.Path("tools/nj_pygraph/head.py").read_text()
        self.assertIn("output_hc_down.weight", head)
        self.assertIn("b.unary(c, lo, 10)", head)   # silu
        self.assertIn("b.unary(c, gate, 7)", head)  # sigmoid
        self.assertNotIn("hc_pre_gated", head)      # unfused il=-1

if __name__ == "__main__":
    unittest.main()
