import unittest
import numpy as np
from types import SimpleNamespace
from tools.nj_pygraph.capture_api import (CaptureSession, layer_of_name,
    base_name, exact, statuses, inject_callback)

class FakeHeader:
    def __init__(self, src=()): self.src = list(src) + [None]*8
class FakeBinding:
    def __init__(self): self.reads = 0
    def name(self, t): return t
    def header(self, t): return FakeHeader(["blk.3.attn_q.weight"] if t=="rope-3" else [])
    def describe(self, t): return {"name":t,"op":"ROPE" if t=="rope-3" else "MUL",
        "type":0,"shape":(4,1,1,1),"strides":(4,16,16,16),"params":(0,)*16,"backend":"CPU"}
    def read(self, t): self.reads += 1; return np.ones(4, np.float32)

class CaptureApiTests(unittest.TestCase):
    def test_layer_parsing(self):
        self.assertEqual(layer_of_name("l_last-2"), 2)
        self.assertEqual(layer_of_name("blk.3.attn_q.weight"), 3)
        self.assertIsNone(layer_of_name("hc_init"))
        self.assertEqual(base_name("l_last-2"), "l_last")
    def test_ask_never_reads_data(self):
        b = FakeBinding()
        s = CaptureSession(b, interest=lambda n, src: n=="rope-3",
                           data_names={"l_last-0"})
        s.begin_step(0)
        self.assertTrue(s.evaluate("rope-3", True, None))
        self.assertTrue(s.evaluate("l_last-0", True, None))
        self.assertFalse(s.evaluate("other-0", True, None))
        self.assertEqual(b.reads, 0)  # ask: metadata only
        s.evaluate("l_last-0", False, None)
        self.assertEqual(b.reads, 1)
        self.assertTrue(exact(s.boundary(0, "l_last-0"), np.ones(4, np.float32)))
        s.end_step()
        with self.assertRaises(RuntimeError):
            s.boundary(0, "l_last-1")  # fail closed, named
    def test_duplicate_boundary_fails_closed(self):
        s = CaptureSession(FakeBinding(), data_names={"l_last-0"})
        s.begin_step(0); s.evaluate("l_last-0", False, None)
        s.evaluate("l_last-0", False, None)
        with self.assertRaises(RuntimeError): s.end_step()
    def test_statuses_never_formal_pass(self):
        st = statuses("PASS", "PASS", "PASS")
        self.assertIn("BLOCKED", st["formal_qualification_status"])
        self.assertFalse(st["norm_transfer_direct"])
    def test_inject_callback_restores(self):
        import ctypes as C
        class Params(C.Structure):
            _fields_ = [("cb_eval", C.CFUNCTYPE(C.c_bool, C.c_void_p, C.c_bool, C.c_void_p)),
                        ("cb_eval_user_data", C.c_void_p)]
        api = SimpleNamespace(llama_context_default_params=lambda: Params())
        seen = {}
        def ctor(p): seen["cb"] = bool(p.cb_eval); return "ctx"
        mod = SimpleNamespace(llama_init_from_model=ctor)
        session = CaptureSession(FakeBinding())
        cb, unpatch = inject_callback(api, session, modules=[mod])
        p = Params(); mod.llama_init_from_model(p)
        self.assertTrue(seen["cb"])
        unpatch(); self.assertIs(mod.llama_init_from_model, ctor)
    def test_inject_unavailable_fails_closed(self):
        import ctypes as C
        class Params(C.Structure):
            _fields_ = [("cb_eval", C.CFUNCTYPE(C.c_bool, C.c_void_p, C.c_bool, C.c_void_p)),
                        ("cb_eval_user_data", C.c_void_p)]
        api = SimpleNamespace(llama_context_default_params=lambda: Params())
        with self.assertRaises(RuntimeError):
            inject_callback(api, CaptureSession(FakeBinding()), modules=[SimpleNamespace()])
if __name__ == "__main__": unittest.main()
