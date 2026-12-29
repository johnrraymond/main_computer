import unittest
import numpy as np
from tools.nj_pygraph.capture_api import CaptureSession
from tools.nj_pygraph.ple import (extract_contract, validate_contract,
                                  apply_ple_output, is_ple_weight)

def rec(step, seq, rid, name, op, sources, src_ids, shape=(4, 1, 1, 1)):
    return {"step": step, "seq": seq, "id": rid, "src_ids": src_ids,
            "name": name, "op": op, "type": 0, "shape": list(shape),
            "strides": [4, 16, 16, 16], "params": [0]*16,
            "sources": sources, "placement": "CPU"}

def synthetic_records():
    out = []
    for step in (0, 1):
        base = step * 100
        out += [
            rec(step, 0, base+1, "residual-1", "ADD", [], []),
            rec(step, 1, base+2, "node_1", "MUL_MAT",
                ["blk.1.ple_key.weight", "residual-1"], [base+9, base+1]),
            rec(step, 2, base+3, "node_2", "UNARY", ["node_1"], [base+2]),
            rec(step, 3, base+4, "l_last-1", "ADD",
                ["residual-1", "node_2"], [base+1, base+3]),
        ]
    return out

class PleTests(unittest.TestCase):
    def test_extract_contract_taint_and_consumers(self):
        c = extract_contract(synthetic_records(),
                             {"blk.1.ple_key.weight": {"shape": [4, 4]}})
        self.assertEqual([o["op"] for o in c["ops"]], ["MUL_MAT", "UNARY"])
        self.assertIn("residual-1", c["inputs"])
        self.assertIn("blk.1.ple_key.weight", c["weights"])
        self.assertEqual(c["outputs"][0]["consumer_name"], "l_last-1")
        self.assertTrue(c["op_sequence_consistent"])
        for f in ("insertion_point", "combine", "input_semantics",
                  "state_semantics", "axis2_layout"):
            self.assertIn(f, c["missing_fields"])
        self.assertIn("BLOCKED", c["arithmetic_status"])
        self.assertIn("BLOCKED", c["formal_qualification_status"])

    def test_extract_no_ple_fails_closed(self):
        with self.assertRaises(RuntimeError):
            extract_contract([rec(0, 0, 1, "x", "ADD", [], [])])

    def test_validate_never_passes_on_presence_alone(self):
        c = extract_contract(synthetic_records())
        with self.assertRaises(RuntimeError):
            validate_contract(c)  # undecidable fields still None
        c.update(insertion_point="pre_block", combine="add",
                 input_semantics={"residual-1": "residual"},
                 state_semantics="stateless", axis2_layout="per-token")
        self.assertIs(validate_contract(c), c)
        c["insertion_point"] = "inside_attention"
        with self.assertRaises(RuntimeError):
            validate_contract(c)  # unwired insertion fails closed

    def test_apply_ple_output(self):
        r = np.ones((2, 4), np.float32)
        self.assertTrue(np.array_equal(
            apply_ple_output(r[0], np.full(4, 2, np.float32), "add"),
            np.full(4, 3, np.float32)))
        self.assertTrue(np.array_equal(
            apply_ple_output(r[0], np.full(4, 2, np.float32), "replace"),
            np.full(4, 2, np.float32)))
        with self.assertRaises(RuntimeError):
            apply_ple_output(r[0], np.ones(4, np.float32), "multiply")

    def test_ordered_taint_capture_producer_only(self):
        class H:
            def __init__(self, src): self.src = src + [None]*(10-len(src))
        srcs = {"node_1": ["blk.1.ple_key.weight", "residual-1"],
                "node_2": ["node_1"], "other": ["residual-1"]}
        class B:
            def __init__(self): self.reads = 0
            def name(self, t): return t
            def header(self, t):
                return H([s for s in srcs.get(t, [])])
            def describe(self, t):
                return {"name": t, "op": "MUL", "type": 0,
                        "shape": (4, 1, 1, 1), "strides": (4, 16, 16, 16),
                        "params": (0,)*16, "backend": "CPU"}
            def read(self, t):
                self.reads += 1; return np.ones(4, np.float32)
        b = B()
        s = CaptureSession(b, interest=lambda n, src: True, ordered=True,
                           taint_prefix="blk.1.ple_", taint_data_cap=100)
        s.begin_step(0)
        # Ask phase reads no data even for tainted nodes.
        self.assertTrue(s.evaluate("node_1", True, None))
        self.assertEqual(b.reads, 0)
        s.evaluate("node_1", False, None)
        s.evaluate("node_2", False, None)   # taint propagates by source id
        s.evaluate("other", False, None)    # untainted: no data copy
        s.end_step()
        self.assertEqual(len(s.tainted_data), 2)
        self.assertEqual([r["tainted"] for r in s.records],
                         [True, True, False])
        self.assertTrue(is_ple_weight("blk.1.ple_key.weight"))
        self.assertFalse(is_ple_weight("blk.1.attn_qkv_gate.weight"))

if __name__ == "__main__":
    unittest.main()
