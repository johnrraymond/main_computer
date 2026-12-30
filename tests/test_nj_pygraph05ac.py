import pathlib
import unittest

import numpy as np

from tools.nj_pygraph.ple import (grouped_ple_shape,
                                  manual_ple_conv,
                                  manual_ple_conv_grouped)


def serial_conv(aux, weight):
    """Per-token reference: manual_ple_conv (FMA seq) over the
    10-row window ending at each token, zero history before 0."""
    count = aux.shape[0]
    ext = np.concatenate((np.zeros((9, 8192), np.float32), aux),
                         axis=0)
    rows = []
    for i in range(count):
        window_flat = ext[i:i + 10].T.reshape(-1)
        rows.append(manual_ple_conv(window_flat, weight))
    return np.stack(rows)


class Test05ACGroupedConv(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(20261229)
        # f16-representable weights, as the real ple_conv1d weight
        # arrives f16 -> f32; aux magnitudes in a plausible range.
        self.weight = rng.standard_normal(
            (8192, 4)).astype(np.float16).astype(np.float32) * 0.25
        self.aux = (rng.standard_normal((16, 8192))
                    .astype(np.float32))

    def test_grouped_conv_bit_exact_vs_serial_fma(self):
        # Covers zero-history head tokens (i < 9, taps partly zero)
        # and the filled window (i >= 9).
        grouped = manual_ple_conv_grouped(self.aux, self.weight)
        serial = serial_conv(self.aux, self.weight)
        self.assertEqual(grouped.shape, (16, 8192))
        self.assertTrue(np.array_equal(
            grouped.view(np.uint32), serial.view(np.uint32)),
            "grouped float64-rounded conv diverged from serial "
            "per-token FMA conv")

    def test_grouped_conv_short_chunk(self):
        aux = self.aux[:2]
        grouped = manual_ple_conv_grouped(aux, self.weight)
        serial = serial_conv(aux, self.weight)
        self.assertTrue(np.array_equal(
            grouped.view(np.uint32), serial.view(np.uint32)))

    def test_oracle_discriminates_f32_mul_add(self):
        # The live-falsified GGML-style f32 mul-add accumulation
        # must differ from the exact result on this data; if it
        # did not, the exactness test above could not distinguish
        # the proven accumulation from the falsified one.
        count = self.aux.shape[0]
        ext = np.concatenate(
            (np.zeros((9, 8192), np.float32), self.aux), axis=0)
        acc = np.zeros((count, 8192), np.float32)
        for k in range(4):
            acc = (acc + self.weight[:, k]
                   * ext[3 * k:3 * k + count]).astype(np.float32)
        exact = manual_ple_conv_grouped(self.aux, self.weight)
        self.assertFalse(np.array_equal(
            acc.view(np.uint32), exact.view(np.uint32)),
            "f32 mul-add accumulation matched exact conv; oracle "
            "does not discriminate")

    def test_oracle_discriminates_perturbed_tap(self):
        bad = self.weight.copy()
        bad[0, 3] = np.nextafter(bad[0, 3], np.float32(1.0))
        exact = manual_ple_conv_grouped(self.aux, self.weight)
        perturbed = manual_ple_conv_grouped(self.aux, bad)
        self.assertFalse(np.array_equal(
            perturbed.view(np.uint32), exact.view(np.uint32)))

    def test_grouped_conv_fail_closed_shapes(self):
        with self.assertRaises(RuntimeError):
            manual_ple_conv_grouped(np.zeros((4, 4096), np.float32),
                                    self.weight)
        with self.assertRaises(RuntimeError):
            manual_ple_conv_grouped(self.aux,
                                    np.zeros((8192, 3), np.float32))
        with self.assertRaises(RuntimeError):
            manual_ple_conv_grouped(np.zeros(8192, np.float32),
                                    self.weight)


class Test05ACGroupedShape(unittest.TestCase):
    def test_shape_moves_token_axis_to_dim2(self):
        op = {"op": "MUL", "index": 5, "shape": [2048, 4, 1, 1]}
        self.assertEqual(grouped_ple_shape(op, 128),
                         (2048, 4, 128, 1))
        op = {"op": "RESHAPE", "index": 6, "shape": [8192, 1]}
        self.assertEqual(grouped_ple_shape(op, 16), (8192, 1, 16, 1))

    def test_conv_placeholder_shape(self):
        op = {"op": "CONV_2D_DW", "index": 9,
              "shape": [8192, 1, 1, 1]}
        self.assertEqual(grouped_ple_shape(op, 128),
                         (8192, 1, 128, 1))

    def test_bad_count_fail_closed(self):
        op = {"op": "MUL", "index": 0, "shape": [2048, 4, 1, 1]}
        for bad in (0, 1, 257, 512, -1, "128", None, 128.0, True):
            with self.assertRaises(RuntimeError):
                grouped_ple_shape(op, bad)

    def test_existing_dim2_extent_fail_closed(self):
        op = {"op": "MUL", "index": 0, "shape": [2048, 4, 2, 1]}
        with self.assertRaises(RuntimeError):
            grouped_ple_shape(op, 128)
        op = {"op": "MUL", "index": 0, "shape": [2048, 4, 1, 2]}
        with self.assertRaises(RuntimeError):
            grouped_ple_shape(op, 128)


class Test05ACWiring(unittest.TestCase):
    def test_grouped_only_in_batched_branch(self):
        ple_src = pathlib.Path(
            "tools/nj_pygraph/ple.py").read_text(encoding="utf-8")
        self.assertIn("class GroupedPleGraph:", ple_src)
        self.assertIn("manual_ple_conv_grouped(aux, "
                      "self.conv_weight)", ple_src)
        # The falsified GGML conv accumulation is not present.
        self.assertNotIn("conv_ggml", ple_src)
        api_src = pathlib.Path(
            "tools/nj_pygraph/capture_api.py").read_text(
                encoding="utf-8")
        self.assertIn("ple_grouped = GroupedPleGraph(", api_src)
        self.assertIn("graphs.append(ple_grouped)", api_src)
        self.assertIn("if batched_mode:", api_src)
        self.assertIn("ple_grouped.run_grouped(", api_src)
        # Serial per-token reference retained and still called.
        self.assertIn("cur, ple_hist = apply_ple(cur, ple_hist,",
                      api_src)
        self.assertIn('"ple_grouped": True,', api_src)
        # Grouped path fails closed on nonzero incoming history.
        self.assertIn("grouped PLE nonzero incoming", api_src)


if __name__ == "__main__":
    unittest.main()
