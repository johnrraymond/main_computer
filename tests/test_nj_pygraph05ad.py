import pathlib
import unittest

import numpy as np

from tools.nj_pygraph.backend import (CHANNELS, D, H, HISTORY, QKVZ,
                                     STATE_SIZE)
from tools.nj_pygraph.recurrent import (lean_history_state,
                                       lean_readback_plan)

ROOT = pathlib.Path(__file__).resolve().parents[1]


def reference(qkvz_flat, result_flat, n, incoming):
    qkvz = qkvz_flat.reshape(n, QKVZ)
    states = (result_flat[n * D * H:]
              .reshape(n, STATE_SIZE)[::-1].copy())
    history = np.concatenate(
        (incoming, qkvz[:, :CHANNELS].T), axis=1)[:, -HISTORY:]
    return history, states[-1]


class Test05ADLeanReadback(unittest.TestCase):
    def buffers(self, n):
        rng = np.random.default_rng(20261229 + n)
        qkvz = rng.standard_normal(n * QKVZ).astype(np.float32)
        result = rng.standard_normal(
            n * D * H + n * STATE_SIZE).astype(np.float32)
        incoming = rng.standard_normal(
            (CHANNELS, HISTORY)).astype(np.float32)
        return qkvz, result, incoming

    def check(self, n):
        qkvz, result, incoming = self.buffers(n)
        cols, state = lean_history_state(qkvz, result, n)
        history = np.concatenate(
            (incoming, cols), axis=1)[:, -HISTORY:]
        want_history, want_state = reference(
            qkvz, result, n, incoming)
        self.assertTrue(np.array_equal(
            history.view(np.uint32), want_history.view(np.uint32)))
        self.assertTrue(np.array_equal(
            state.view(np.uint32), want_state.view(np.uint32)))

    def test_count2_history_clamp(self):
        plan = lean_readback_plan(2)
        self.assertEqual(plan["history_offsets"], (0, QKVZ))
        self.check(2)

    def test_count3(self):
        self.assertEqual(lean_readback_plan(3)["history_offsets"],
                         (0, QKVZ, 2 * QKVZ))
        self.check(3)

    def test_count128(self):
        plan = lean_readback_plan(128)
        self.assertEqual(plan["history_offsets"],
                         (125 * QKVZ, 126 * QKVZ, 127 * QKVZ))
        self.assertEqual(plan["state_offset"], 128 * D * H)
        self.check(128)

    def test_bad_counts_fail_closed(self):
        for n in (0, -1, True, 2.0, "128"):
            with self.assertRaises(Exception):
                lean_readback_plan(n)

    def test_short_buffers_fail_closed(self):
        qkvz, result, _ = self.buffers(4)
        with self.assertRaises(Exception):
            lean_history_state(qkvz[:-1], result, 4)
        with self.assertRaises(Exception):
            lean_history_state(qkvz, result[:-1], 4)

    def test_oracle_discriminates_shifted_offsets(self):
        # One-column history shift and one-state shift are the exact
        # failure modes; both must differ from the reference.
        n = 16
        qkvz, result, incoming = self.buffers(n)
        want_history, want_state = reference(
            qkvz, result, n, incoming)
        cols = np.stack(
            [qkvz[i * QKVZ:(i * QKVZ) + CHANNELS]
             for i in range(n - HISTORY - 1, n - 1)], axis=1)
        shifted_history = np.concatenate(
            (incoming, cols), axis=1)[:, -HISTORY:]
        self.assertFalse(np.array_equal(
            shifted_history.view(np.uint32),
            want_history.view(np.uint32)))
        shifted_state = result[n * D * H + STATE_SIZE:
                               n * D * H + 2 * STATE_SIZE]
        self.assertFalse(np.array_equal(
            shifted_state.view(np.uint32),
            want_state.view(np.uint32)))

    def test_wiring_lean_batched_only(self):
        capture = (ROOT / "tools/nj_pygraph/capture_api.py").read_text()
        self.assertEqual(capture.count("lean=True"), 1)
        self.assertIn('"lean_readback": True', capture)
        recurrent = (ROOT / "tools/nj_pygraph/recurrent.py").read_text()
        self.assertIn("require(not (lean and audit)", recurrent)
        self.assertIn("lean=False", recurrent)
        # Serial/audit full-readback path retained.
        self.assertIn('a["qkvz"][:,:CHANNELS].T', recurrent)
        self.assertIn('a["states"][-1].copy()', recurrent)


if __name__ == "__main__":
    unittest.main()
