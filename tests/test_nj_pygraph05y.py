import inspect
import pathlib
import unittest

from tools.nj_pygraph import capture_api
from tools.nj_pygraph.capture_api import chain_plan, layer_kind


class Test05Y(unittest.TestCase):
    def test_chain_plan_pattern(self):
        self.assertEqual(
            chain_plan(8),
            [(0, "recurrent"), (1, "recurrent"), (2, "recurrent"),
             (3, "conventional"), (4, "recurrent"), (5, "recurrent"),
             (6, "recurrent"), (7, "conventional")])
        plan40 = chain_plan(40)
        self.assertEqual(
            [layer for layer, kind in plan40 if kind == "conventional"],
            [3, 7, 11, 15, 19, 23, 27, 31, 35, 39])
        self.assertEqual(len(plan40), 40)
        # PLE layer 1 is recurrent; PLE is applied pre-block there.
        self.assertEqual(layer_kind(1), "recurrent")

    def test_chain_plan_fail_closed(self):
        for bad in (0, 1, 41, -1, "8", None, 8.0):
            with self.assertRaises(RuntimeError):
                chain_plan(bad)
        for bad in (-1, 40, "3"):
            with self.assertRaises(RuntimeError):
                layer_kind(bad)

    def test_legacy_entry_points_preserved(self):
        self.assertEqual(
            inspect.signature(capture_api.run_layers).parameters[
                "count"].default, 16)
        src = pathlib.Path(
            "tools/nj_pygraph/capture_api.py").read_text(
                encoding="utf-8")
        self.assertIn("return _run_layers(count, repeats, n_layers=3)",
                      src)
        self.assertIn("return _run_layers(count, repeats, n_layers=4)",
                      src)
        self.assertNotIn("include_layer3", src)
        # Conventional blocks are built per-layer, not hardcoded 3,
        # and reset per chain; PLE fires only before layer 1.
        self.assertIn("ConventionalBlock(binding, cpu, cuda, wm,",
                      src)
        self.assertIn("layer=layer)", src)
        self.assertIn("serial.reset()", src)
        self.assertEqual(src.count("if layer == 1:"), 1)
        # Boundary comparison covers every layer in the plan.
        self.assertIn("for layer in chain_layers:", src)
        self.assertIn('session.boundary(i, f"l_last-{layer}")', src)

    def test_smoke_wiring(self):
        src = pathlib.Path(
            "tools/nj_pygraph_smoke.py").read_text(encoding="utf-8")
        self.assertIn('"--layers"', src)
        self.assertIn("a.layers is not None", src)
        self.assertIn(
            "capture_api.run_layers(a.layers, a.count or 16, a.repeats, "
            "final_head=a.final_head)",
            src)


if __name__ == "__main__":
    unittest.main()
