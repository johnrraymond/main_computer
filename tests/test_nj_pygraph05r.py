import contextlib, io, json, os, tempfile, types, unittest
from unittest import mock
import numpy as np
from tools.nj_pygraph import capture_api as ca
from tools.nj_pygraph import backend, gguf, ple

class FakeWM:
    metadata = {"qwen4exp.ple_hash_seed": 424242,
                "general.architecture": "qwen4exp"}
    index = {"blk.1." + w: None for w in ple.PLE_WEIGHTS}
    def item(self, name):
        return {"shape": (4, 4, 1, 1), "type": 0,
                "strides": (4, 16, 16, 16), "raw": np.zeros(4)}

class FakeDM:
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def greedy_capture(self, count): return [25] * count
    def forced_capture(self, seqs): return []

class FakeSession:
    def __init__(self, *a, **k):
        self.records = []; self.tainted_data = {}

class T(unittest.TestCase):
    def test_run_ple_capture_extra_consts_defined(self):
        seen = {}
        def fake_discriminate(binding, wm, derivation, tokens,
                              session, probes, extra_consts=()):
            seen["extra_consts"] = list(extra_consts)
            return derivation
        derivation = {"weights": [], "ops": [],
                      "derivation_status": "PASS"}
        contract = {"ops": [], "inputs": {}, "outputs": [],
                    "missing_fields": ["x"]}
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(ca, "_windows_guard", lambda *a: None), \
             mock.patch.object(ca, "CaptureSession", FakeSession), \
             mock.patch.object(ca, "DiagnosticModel", FakeDM), \
             mock.patch.object(ca, "model_path", lambda: "fake.gguf"), \
             mock.patch.object(ca, "_discriminate_ple_layout",
                               fake_discriminate), \
             mock.patch.object(backend, "bind", lambda count: object()), \
             mock.patch.object(gguf, "WeightMap", lambda path: FakeWM()), \
             mock.patch.object(ple, "extract_contract",
                               lambda records, weights: dict(contract)), \
             mock.patch.object(ple, "trace_derivation",
                               lambda records, weights: dict(derivation)), \
             mock.patch.dict(os.environ,
                             {"NJ_PLE_CONTRACT_OUT":
                              os.path.join(td, "c.json")}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = ca.run_ple_capture(8)
            self.assertEqual(rc, 2)
            self.assertEqual(seen["extra_consts"], [424242])
            saved = json.loads(open(os.path.join(td, "c.json"), encoding="utf-8").read())
            self.assertEqual(saved["gguf_metadata_constants"], [424242])
            self.assertIn("GGUF METADATA HIGHLIGHTS", out.getvalue())

    def test_dump_helper_returns(self):
        with contextlib.redirect_stdout(io.StringIO()):
            highlights, extra = ca._dump_gguf_metadata(FakeWM())
        self.assertEqual(extra, [424242])
        self.assertIn("qwen4exp.ple_hash_seed", highlights)

if __name__ == "__main__":
    unittest.main()
