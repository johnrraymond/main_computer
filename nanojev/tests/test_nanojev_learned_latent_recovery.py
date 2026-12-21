import tempfile
import unittest
from pathlib import Path
import json
import numpy as np
from tools import nanojev_learned_latent_recovery as R

class RecoveryTests(unittest.TestCase):
    def test_encoding_geometry(self):
        b=R.codebook(4,32,8)
        np.testing.assert_allclose(b@b.T,np.eye(8),atol=1e-6)
        e=np.random.default_rng(12).normal(size=(5,32)).astype(np.float32)
        k=np.ones(8)
        np.testing.assert_array_equal(R.encode(e,k,b,0),e)
        self.assertAlmostEqual(R.rms(R.encode(e,k,b,.02)-e)/R.rms(e),.02,places=6)
    def test_full_head_alignment(self):
        e=R.Toy(width=32,layers=2,vocab=64)
        p=e.lookup([1,2,3,4]);t,h=e.generate(p,4)
        np.testing.assert_allclose(e.hidden(p,t),h,atol=2e-5)
        self.assertEqual(R.reconstruct(e,h),t)
    def test_decoder_linear_sanity(self):
        k=np.array([[1,1],[1,-1],[-1,1],[-1,-1]])
        d=R.Decoder().fit(k,k)
        for key in k:np.testing.assert_array_equal(d.predict(key[None]),key)
    def test_trials_and_disjoint(self):
        e=R.Toy(width=32,layers=1,vocab=64)
        tr=[[1,2,3],[4,5,6]];ho=[[7,8,9],[10,11,12]];cal=[[13,14],[15,16]]
        for c in (None,cal):
            r=R.trial(e,tr,ho,4,.02,16,4,4,5,lambda *a:None,cal_prompts=c,candidate_width=6)
            self.assertTrue(r["holdout_challenge_values_disjoint"])
            self.assertEqual(r["requester_full_head_matches_worker"],4)
            self.assertLessEqual(r["joint_recovery_and_preservation"],r["honest_exact_recovery"])
            self.assertLessEqual(r["joint_recovery_and_preservation"],r["exact_completion_preserved"])
            self.assertEqual(r["total_payload_bytes_median"],7*32*4)
            self.assertFalse(r["security_qualified"])
            self.assertFalse(r["watermark_is_completion_bound"])
        with self.assertRaisesRegex(ValueError,"PROMPT_SPLIT_OVERLAP"):
            R.trial(e,tr,tr,4,.02,16,4,4,5,lambda *a:None)
    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"report.json"
            code=R.main(["--engine","fixture","--encoder","fixed","--bits","4","--relative",".02",
                         "--training-prompts","2","--holdout-prompts","2","--train-samples","8",
                         "--holdout-samples","4","--max-new-tokens","3","--output",str(out)])
            self.assertEqual(code,0)
            r=json.loads(out.read_text())
            self.assertEqual(r["status"],"FIXTURE_ONLY")
            self.assertFalse(r["privacy_backend_used"])
            self.assertEqual(len(r["rows"]),1)
            self.assertNotIn("private_key",out.read_text())
if __name__=="__main__":unittest.main()
