"""Deterministic harness tests only; no native GGUF or network."""
import ctypes as C
import hashlib
import tempfile
import sys
from pathlib import Path
from unittest.mock import patch
from types import ModuleType
import struct
import time
import unittest
from types import SimpleNamespace

import numpy as np

from tools import nj_veri10_smoke as s


class Fixture:
    np = np

    def __init__(self):
        self.position = 0
        self.state = 0
        self.ctx = self
        self.api = self
        self.n_vocab = 17
        self.owner = SimpleNamespace(context_params=None)
        self.memory = self

    def reset(self):
        self.position = self.state = 0

    def prefill(self, ids):
        return self.decode(ids)[-1]

    def decode(self, tokens):
        rows = []
        for token in tokens:
            self.state = (self.state*7+token+1) % 97
            self.position += 1
            row = -np.abs(np.arange(self.n_vocab, dtype=np.float32)
                          - (self.state % self.n_vocab))
            rows.append(row)
        return rows

    @staticmethod
    def llama_synchronize(ctx):
        pass

    @staticmethod
    def llama_state_seq_get_size(ctx, seq):
        return 16  # capacity may exceed the actual serialized bytes

    @staticmethod
    def llama_state_seq_get_data(ctx, buf, size, seq):
        data = struct.pack("<ii", ctx.position, ctx.state)
        C.memmove(buf, data, len(data))
        return len(data)

    @staticmethod
    def llama_state_seq_set_data(ctx, buf, size, seq):
        ctx.position, ctx.state = struct.unpack("<ii", C.string_at(buf, size))
        return size


class SlowHead(Fixture):
    def decode(self, tokens):
        time.sleep(.004)
        return super().decode(tokens)


class BrokenHead(Fixture):
    def decode(self, tokens):
        rows = super().decode(tokens)
        for row in rows:
            row[0] += 1
        return rows


class TestVeri(unittest.TestCase):
    def setUp(self):
        self.rt = Fixture()
        self.prompt = (2,3,4)
        row = s.prefill(self.rt, self.prompt)
        claim = []
        for _ in range(9):
            token = int(row.argmax())
            claim.append(token)
            row = self.rt.decode([token])[-1]
        self.claim = tuple(claim)
        self.reference, _ = s.serial(self.rt, self.prompt, self.claim)

    def test_exact_float_words_not_just_values(self):
        a = np.asarray([0.], dtype=np.float32)
        b = np.asarray([-0.], dtype=np.float32)
        self.assertFalse(s.exact(np, a, b))
        self.assertEqual(s.metrics(np, a, b)["different_words"], 1)

    def test_direct_native_buffer_capacity_and_branch(self):
        s.prefill(self.rt, self.prompt)
        cp = s.NativeCheckpoint(self.rt, 16)
        self.assertEqual((cp.size, cp.capacity), (8,16))
        expected = self.rt.decode([5])[-1]
        head = Fixture()
        cp.restore(head)
        self.assertEqual(head.position, len(self.prompt))
        self.assertTrue(s.exact(np, expected, head.decode([5])[-1]))
        with self.assertRaisesRegex(RuntimeError, "outside budget"):
            s.NativeCheckpoint(self.rt, 15)

    def test_parallel_coverage_partial_final_wave(self):
        rows, timing = s.parallel_verify(self.rt, [SlowHead(), SlowHead()],
                                         self.prompt, self.claim, 2, 32)
        self.assertTrue(s.exact(np, rows, self.reference))
        self.assertTrue(s.verdict(np, rows, self.claim)["accepted"])
        self.assertEqual(timing["jobs"], 5)
        self.assertEqual(timing["peak_retained_checkpoint_bytes"], 32)
        self.assertGreater(timing["overlapping_host_decode_pair_seconds"], 0)
        self.assertTrue(timing["prepared_boundary_agreement"])

    def test_parallel_identifies_changed_prediction(self):
        rows, timing = s.parallel_verify(self.rt, [BrokenHead(), Fixture()],
                                         self.prompt, self.claim, 2, 32)
        self.assertFalse(s.exact(np, rows, self.reference))
        self.assertFalse(timing["prepared_boundary_agreement"])

    def test_mutations_use_changed_prefix_oracle(self):
        for index in (0,4,8):
            claim = list(self.claim)
            claim[index] = s.alternative(np, self.reference[index], claim[index])
            expected, _ = s.serial(self.rt, self.prompt, claim)
            actual, _ = s.parallel_verify(self.rt, [Fixture(), Fixture()],
                                           self.prompt, claim, 3, 32)
            self.assertTrue(s.exact(np, actual, expected))
            self.assertIn(index, s.verdict(np, actual, claim)["mismatches"])

    def test_cross_context_branches(self):
        results = s.checkpoint_controls(self.rt, Fixture(), self.prompt, self.claim, 16)
        self.assertEqual(len(results), 4)
        self.assertTrue(all(b["numerical"]["exact"] for row in results for b in row["branches"]))

    def test_rollback_unavailable_not_pass(self):
        result = s.native_rollback_controls(self.rt, self.prompt, self.claim)
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_rollback_rejected_not_pass(self):
        self.rt.llama_memory_seq_rm = lambda *args: False
        result = s.native_rollback_controls(self.rt, self.prompt, self.claim)
        self.assertEqual(result["status"], "UNQUALIFIED")
        self.assertTrue(all(x["status"] == "REJECTED" for x in result["boundaries"]))

    def test_rollback_acceptance_not_proof_of_state(self):
        # Fake native API accepts and updates position, but leaves stale state.
        def remove(mem, seq, position, end):
            mem.position = position
            return True
        self.rt.llama_memory_seq_rm = remove
        self.rt.llama_memory_seq_pos_max = lambda mem, seq: mem.position-1
        result = s.native_rollback_controls(self.rt, self.prompt, self.claim)
        self.assertEqual(result["status"], "UNQUALIFIED")
        self.assertTrue(any(not x["sequential"]["exact"] for x in result["boundaries"]))

    def test_low_budget_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "outside budget"):
            s.parallel_verify(self.rt, [Fixture(), Fixture()],
                              self.prompt, self.claim, 2, 31)

    def test_no_live_by_default(self):
        self.assertEqual(s.main([]), 2)

    def test_integrated_fixture_cannot_certify_optimized_graph(self):
        class Resident(Fixture):
            architecture = "qwen4exp"
            runtime_info = {"fixture": True}
            load_seconds = 0
            vocab = None
            def __init__(self, *args, **kwargs):
                super().__init__()
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def render(self, *args):
                return "fixture"
            def tokenize(self, text):
                return [2, 3, 4]
            def decode(self, tokens, **kwargs):
                return super().decode(tokens)
            def llama_vocab_is_eog(self, vocab, token):
                return False
            def save_state_ram(self):
                cp = s.NativeCheckpoint(self, 16)
                return C.string_at(cp.buffer, cp.size)
        class Head(SlowHead):
            def __init__(self, rt):
                super().__init__()
            def close(self):
                pass

        module = ModuleType("tools.wec06b_python_model")
        module.PythonModel = Resident
        with tempfile.TemporaryDirectory() as td:
            file = Path(td)/"fixture.gguf"
            file.write_bytes(b"GGUF")
            args = s.parser().parse_args(["--live", "--tokens", "8", "--chunk", "2",
                                         "--gguf", str(file)])
            report = {}
            with patch.dict(sys.modules, {"tools.wec06b_python_model": module}),                  patch.object(s, "MODEL_HASH", hashlib.sha256(b"GGUF").hexdigest()),                  patch.object(s, "NativeHead", Head), patch.object(s, "log"):
                s.run_live(args, report, lambda: None)
            self.assertEqual(report["status"], "BLOCKED")
            self.assertFalse(report["gates"]["optimized_native_graph"])
            self.assertTrue(report["gates"]["full_replay_exact"])
            self.assertTrue(report["gates"]["mutations"])
            self.assertTrue(report["gates"]["independent_branches"])
            self.assertEqual(report["native_rollback"]["status"], "UNAVAILABLE")

    def test_missing_and_nonfinite_logits_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            s.verdict(np, self.reference[:-1], self.claim)
        rows = self.reference.copy()
        rows[0,0] = np.nan
        with self.assertRaisesRegex(RuntimeError, "nonfinite"):
            s.verdict(np, rows, self.claim)


if __name__ == "__main__":
    unittest.main()
