"""NJLV01 offline wire and reference-verification contracts. No live models."""
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from tools import nanojev_latent_verification_bakeoff as L


class TestLatent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine=L.Fixture(23)
        cls.ids=np.arange(32,dtype="<u4")
        cls.seed=bytes(range(32))
        cls.rid=bytes(16)

    def test_every_coordinate_perturbed_and_reproducible(self):
        x=self.engine.lookup(self.ids)
        y=L.perturb(x,self.seed,.02)
        self.assertTrue(np.all(x!=y))
        np.testing.assert_array_equal(y,L.perturb(x,self.seed,.02))
        self.assertFalse(np.array_equal(y,L.perturb(x,bytes(32),.02)))
        np.testing.assert_array_equal(x,L.perturb(x,self.seed,0))

    def test_wire_exact_lengths_and_roundtrip(self):
        for mode in L.MODES:
            with self.subTest(mode=mode):
                d=L.requester_data(self.engine,mode,self.ids,self.seed,.02,{})
                frame=L.pack_request(mode,self.ids,(1,2),self.rid,d,self.seed,.02)
                m,rid,lab,decoded,seed,amplitude=L.unpack_request(frame)
                self.assertEqual((m,rid,lab),(mode,self.rid,(1,2)))
                got=L.worker_input(self.engine,m,decoded,seed,amplitude,{})
                exp=L.expected_input(self.engine,mode,self.ids,self.seed,.02)
                np.testing.assert_array_equal(got,exp)
                sizes=[len(self.ids)*4,len(self.ids)*L.HIDDEN*4,len(self.ids)*L.HIDDEN*2,L.FEATURES*2,len(self.ids)*4+L.SEED_META.size]
                self.assertEqual(len(frame),L.REQ.size+sizes[L.MODES.index(mode)])
                with self.assertRaises(ValueError):
                    L.unpack_request(frame[:-1])

    def test_return_frame_shape_and_id(self):
        frame=L.pack_response(self.rid,[1.,2.,3.],np.arange(10))
        a,b=L.unpack_response(frame,self.rid,3,10)
        np.testing.assert_array_equal(a,[1.,2.,3.])
        np.testing.assert_array_equal(b,np.arange(10))
        self.assertEqual(len(frame),L.RES.size+24+40)
        for bad in (frame[:-1],frame+b"x"):
            with self.assertRaises(ValueError):
                L.unpack_response(bad,self.rid,3,10)
        with self.assertRaises(ValueError):
            L.unpack_response(frame,b"z"*16,3,10)
        with self.assertRaises(ValueError):
            L.unpack_response(frame,self.rid,3,9)
        with self.assertRaises(ValueError):
            L.pack_response(self.rid,[float("nan")],[])

    def test_controls_and_nonzero_challenges(self):
        for mode in L.MODES:
            with self.subTest(mode=mode):
                zero=L.one_trial(self.engine,mode,self.ids,self.seed,0,True)
                challenge=L.one_trial(self.engine,mode,self.ids,self.seed,.02,True,compression=True)
                self.assertTrue(zero["honest_accept"] and zero["wrong_challenge_accept"])
                self.assertTrue(challenge["honest_accept"])
                self.assertFalse(challenge["modified_score_accept"])
                self.assertEqual(challenge["wrong_challenge_accept"],mode=="token32")
                self.assertEqual(challenge["unmodified_accept"],mode=="token32")
                self.assertEqual(challenge["returned_trace_floats"],L.FEATURES)
                self.assertEqual(challenge["challenge_changed_fraction_at_scorer"]==0,mode=="token32")
                self.assertGreater(challenge["compression"]["total_bytes"],0)

    def test_cli_report_and_live_block(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"report.json"
            code=L.main(["--tokens","16","--relative","0",".02","--repeats","1","--output",str(path)])
            self.assertEqual(code,0)
            r=json.loads(path.read_text())
            self.assertEqual(r["status"],"MEASURED_RESEARCH_ONLY")
            self.assertEqual(len(r["rows"]),10)
            self.assertEqual(len(r["summary"]),10)
            self.assertFalse(r["production_admitted"])
            self.assertEqual(r["verification"],"FULL_REFERENCE_RECOMPUTATION_NOT_PROOF")
            blocked=Path(d)/"blocked.json"
            self.assertEqual(L.main(["--engine","affine","--output",str(blocked)]),2)
            b=json.loads(blocked.read_text())
            self.assertEqual(b["status"],"BLOCKED_OR_FAILED")
            self.assertEqual(b["rows"],[])
            missing=Path(d)/"missing.json"
            prompts=Path(d)/"prompts.jsonl"
            prompts.write_text('{"id":"x","prompt":"Choose A or B"}\n')
            self.assertEqual(L.main(["--engine","native","--release-dir",str(Path(d)/"absent"),"--prompts-jsonl",str(prompts),"--output",str(missing)]),2)
            self.assertIn("PINNED_ARTIFACT",json.loads(missing.read_text())["error"])


if __name__=="__main__":
    unittest.main()
