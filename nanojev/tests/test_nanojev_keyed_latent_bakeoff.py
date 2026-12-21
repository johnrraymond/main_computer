import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from tools import nanojev_keyed_latent_bakeoff as K


class KeyedLatentTests(unittest.TestCase):
    def setUp(self):
        self.engine=K.L.Fixture(20261219)

    def test_seeded_fields_and_power(self):
        x=self.engine.lookup(np.arange(128))
        k,n,e,r=b"s"*32,b"n"*32,b"e"*32,b"r"*16
        a=K.compose(x,k,n,e,r,.001,16)
        b=K.compose(x,k,n,e,r,.001,16)
        c=K.compose(x,b"q"*32,n,e,r,.001,16)
        for i in (0,1,2):np.testing.assert_array_equal(a[i],b[i])
        np.testing.assert_array_equal(a[1],c[1])
        self.assertFalse(np.array_equal(a[0],c[0]))
        self.assertAlmostEqual(a[4]["realized_noise_to_signal"],16,delta=.02)
        self.assertAlmostEqual(a[4]["total_relative_rms"],.001,delta=.00002)
        self.assertAlmostEqual(a[4]["equal_noise_relative_rms"],a[4]["total_relative_rms"],delta=1e-7)
        z=K.compose(x,k,n,e,r,.001,0)
        np.testing.assert_array_equal(z[1],x)
        self.assertEqual(z[4]["noise_rms"],0.)

    def test_request_boundary(self):
        c=K.prepare(self.engine,"Name a fruit.",.001,4)
        mode,rid,marked,key,rel=K.L.unpack_request(c.private.request,self.engine.width,self.engine.vocab)
        self.assertEqual(mode,"dense_fp32");self.assertEqual(rid,c.private.rid)
        self.assertIsNone(key);self.assertEqual(rel,0.)
        np.testing.assert_array_equal(marked,c.private.marked)
        self.assertFalse(np.array_equal(marked,c.nuisance))
        with patch.object(K.F,"Geometry",side_effect=AssertionError("worker cannot project")):
            evidence=K.P.worker_generate(self.engine,c.private.request,4)
        self.assertEqual(set(evidence.__dataclass_fields__),{"commit","response","timings"})

    def test_key_discrimination_and_completion(self):
        a=SimpleNamespace(max_new_tokens=4,widths=[256,4096],wrong_keys=3,include_text=False)
        limits={"full":{"max":1e-7,"rms":1e-7},"sketch":{str(w):{"max":1e-7,"rms":1e-7} for w in a.widths}}
        r=K.evaluate(self.engine,"Name a color.",.001,4,a,limits)
        self.assertTrue(r["independent_greedy_match"])
        self.assertTrue(r["inconsistent_frame_rejected"])
        self.assertTrue(r["inconsistent_token_relation_rejected"])
        self.assertEqual(r["worker_fingerprint_bytes"],0)
        self.assertEqual(r["private_keys_transmitted"],0)
        for w in r["widths"]:
            self.assertTrue(w["legitimate"]["accepted"])
            self.assertEqual(w["unrelated_key_accepted"],0)
            self.assertEqual(w["unrelated_key_trials"],3)
            self.assertTrue(all(not s["accepted"] for s in w["negative_controls"].values()))
            self.assertGreater(w["expected_signal_rms"],0)
            self.assertTrue(w["qualified_control_region"])

    def test_cli_sweep_and_report_scope(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"report.json"
            rc=K.main(["--engine","fixture","--max-new-tokens","4","--max-prompts","1",
                "--relative",".001","--noise-ratios","0","4","--widths","256","4096","--wrong-keys","2","--output",str(path)])
            self.assertEqual(rc,0);r=json.loads(path.read_text())
            self.assertEqual(r["status"],"FIXTURE_ONLY")
            self.assertFalse(r["security_qualified"]);self.assertFalse(r["cryptographic_hiding_measured"])
            self.assertFalse(r["economic_hardness_measured"]);self.assertEqual(len(r["rows"]),2)
            self.assertEqual(len(r["calibration"]),4);self.assertEqual(len(r["summary"]),4)
            self.assertEqual(set(r["frozen_thresholds"]),{"0.001/0","0.001/4"})
            for d in r["summary"].values():
                self.assertEqual(d["unrelated_key_trials"],2);self.assertEqual(d["holdouts"],1)
            self.assertNotIn("nonce_hex",path.read_text())
            self.assertNotIn("signal_key_hex",path.read_text())


if __name__=="__main__":unittest.main()
