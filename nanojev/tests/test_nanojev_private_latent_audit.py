import inspect
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
from tools import nanojev_private_latent_audit as P


class PrivateAuditTests(unittest.TestCase):
    def setUp(self):
        self.engine=P.L.Fixture(20261219)
        self.private=P.requester_prepare(self.engine,"Name a fruit.",.001)
        self.evidence=P.worker_generate(self.engine,self.private.request,4)

    def test_worker_boundary_dense_only(self):
        p=self.private
        self.assertEqual(list(inspect.signature(P.worker_generate).parameters),["engine","request","budget"])
        mode,rid,x,key,rel=P.L.unpack_request(p.request,self.engine.width,self.engine.vocab)
        self.assertEqual(mode,"dense_fp32")
        self.assertEqual(rid,p.rid);self.assertIsNone(key);self.assertEqual(rel,0.)
        np.testing.assert_array_equal(x,p.marked)
        self.assertFalse(np.array_equal(x,p.clean))
        self.assertEqual(len(p.request),P.L.REQ.size+p.marked.size*4)
        with patch.object(P.F,"Geometry",side_effect=AssertionError("worker must not project")):
            e=P.worker_generate(self.engine,p.request,4)
        self.assertEqual(set(e.__dataclass_fields__),{"commit","response","timings"})

    def test_commitment_and_response_binding(self):
        p=self.private;e=self.evidence
        ids,raw=P.open_evidence(p,e,self.engine.vocab,4,self.engine.eos)
        self.assertEqual(raw.shape,(4,self.engine.vocab))
        # Accidental corruption of one serialized evidence coordinate.
        corrupted=bytearray(e.response);corrupted[-4]^=1
        with self.assertRaisesRegex(ValueError,"LOGIT_COMMITMENT_MISMATCH"):
            P.open_evidence(p,replace(e,response=bytes(corrupted)),self.engine.vocab,4,self.engine.eos)
        inconsistent=ids.copy();inconsistent[0]=(int(ids[0])+1)%self.engine.vocab
        with self.assertRaisesRegex(ValueError,"COMPLETION_COMMITMENT_MISMATCH"):
            P.open_evidence(p,replace(e,response=P.L.pack_response(p.rid,inconsistent,raw)),self.engine.vocab,4,self.engine.eos)
        with self.assertRaisesRegex(ValueError,"COMMIT_HEADER"):
            P.open_evidence(replace(p,request=p.request+b"x"),e,self.engine.vocab,4,self.engine.eos)

    def test_private_fingerprint_and_full_reference(self):
        limits={"full":{"max":1e-7,"rms":1e-7},"sketch":{"max":1e-7,"rms":1e-7}}
        r=P.verify(self.engine,self.private,self.evidence,4,limits)
        self.assertTrue(r["watermark_qualified"])
        self.assertTrue(r["independent_greedy_all_match"])
        self.assertEqual(r["independent_greedy_steps"],4)
        self.assertEqual(r["worker_fingerprint_bytes"],0)
        self.assertEqual(r["private_keys_transmitted"],0)
        self.assertGreater(r["reference_fingerprint_rms"],0)
        self.assertEqual(r["total_wire_bytes"],len(self.private.request)+len(self.evidence.commit)+len(self.evidence.response))
        # Verify that clean input alone cannot qualify as a nonzero mark.
        unmarked=P.requester_prepare(self.engine,"Name a fruit.",0.)
        evidence=P.worker_generate(self.engine,unmarked.request,4)
        null=P.verify(self.engine,unmarked,evidence,4,limits)
        self.assertTrue(null["accepted_full_reference"])
        self.assertFalse(null["watermark_qualified"])

    def test_consistent_frame_is_not_sufficient_for_completion(self):
        p=self.private;e=self.evidence
        ids,raw=P.open_evidence(p,e,self.engine.vocab,4,self.engine.eos)
        # A laboratory transcript consistency control: change the final
        # reported token, and reframe the unchanged raw evidence consistently.
        # The earlier causal prefix is unchanged, so the complete native
        # independent greedy check must still reject it.
        changed=ids.copy();changed[-1]=(int(ids[-1])+1)%self.engine.vocab
        tree=P.A.Tree(raw,P.BLOCK)
        inconsistent=P.Evidence(P.A.commit_frame(p.rid,p.request,changed,tree),
                                P.L.pack_response(p.rid,changed,raw),e.timings)
        P.open_evidence(p,inconsistent,self.engine.vocab,4,self.engine.eos)
        limits={"full":{"max":1e-7,"rms":1e-7},"sketch":{"max":1e-7,"rms":1e-7}}
        r=P.verify(self.engine,p,inconsistent,4,limits)
        self.assertTrue(r["transcript_bound_to_full_raw_evidence"])
        self.assertFalse(r["independent_greedy_all_match"])
        self.assertFalse(r["accepted_full_reference"])
        self.assertFalse(r["watermark_qualified"])

    def test_cli_fixture_label_and_no_private_key(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"report.json"
            rc=P.main(["--engine","fixture","--max-new-tokens","4","--max-prompts","1","--output",str(f)])
            self.assertEqual(rc,0)
            report=json.loads(f.read_text())
            self.assertEqual(report["status"],"FIXTURE_ONLY")
            self.assertFalse(report["production_admitted"])
            self.assertFalse(report["security_qualified"])
            self.assertFalse(report["request_contains_seed"])
            self.assertFalse(report["worker_supplies_fingerprint"])
            self.assertNotIn("extractor_key",f.read_text())
            self.assertNotIn("nonce_hex",f.read_text())
            self.assertTrue(report["rows"][0]["watermark_qualified"])


if __name__=="__main__":unittest.main()
