import inspect
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
from tools import nanojev_latent_redteam_bakeoff as R

class RedteamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=SimpleNamespace(relative=.001,max_new_tokens=12,audit_steps=1,audit_blocks=1,
                              widths=[16],challenge_repeats=3)
        cls.engine=R.L.Fixture(20261219)
        cls.key=b"a"*32
        cls.case=R.F.model_case(cls.engine,"A small tree.",cls.key,.001,12)
        cls.limits={"sketch":{"16":{"max":1e-7,"rms":1e-7}},"sparse":{"max":1e-7,"rms":1e-7},
                    "full":{"max":1e-7,"rms":1e-7}}

    def test_no_separate_sketch_source(self):
        c=self.case;vs=R.variants(self.engine,c,self.key,self.a)
        self.assertNotIn("sketch_source",R.Variant.__dataclass_fields__)
        self.assertNotIn("sketch_source",inspect.signature(R.variant).parameters)
        self.assertFalse(any("forged" in v.name for v in vs))
        v=next(v for v in vs if v.name=="one_logit_0.1")
        n=b"r"*32;s=b"s"*32;g=R.F.Geometry(self.engine.vocab,16,n)
        r=R.verify(c,v,g,n,s,1,1,self.limits,12,self.engine.eos,{})
        self.assertTrue(r["proof_valid"])
        self.assertFalse(r["tiers"]["sketch_only"])
        self.assertFalse(r["tiers"]["combined_full_greedy"])

    def test_independent_worker_scope_and_cost_charging(self):
        self.assertEqual(list(inspect.signature(R.independent_worker).parameters),
                         ["engine","request","candidate","budget","method"])
        c=self.case
        for method,count in [("zero_logits",0),("clean_teacher_forcing",1),("wrong_seed_teacher_forcing",1),
                             ("half_mark_extrapolation",2),("marked_teacher_forcing",1)]:
            with patch.object(R.A,"teacher_selected",wraps=R.A.teacher_selected) as f:
                w=R.independent_worker(self.engine,c["request"],"False.",12,method)
                self.assertEqual(f.call_count,count)
                self.assertEqual(sum(k.endswith("_full_model_ms") for k in w.timing),count)
            self.assertEqual(bytes(w.ids.tolist()).decode().strip(),"False.")
            nonce=b"n"*32;q=R.F.challenge(w.commit,nonce,16);sq=R.A.make_challenge(w.commit,b"s"*32,1,1)
            sketch,opening,timing=R.independent_offer(w,q,sq)
            np.testing.assert_array_equal(R.F.unpack(w.commit,q,sketch,len(w.ids),16),
                                          R.F.Geometry(self.engine.vocab,16,nonce).project(w.tree.logits))
            self.assertGreaterEqual(sum(timing.values()),0.)

    def test_candidate_reference_computed_after_commit(self):
        r=R.independent_campaign(self.engine,self.case,"False.",self.key,self.a,self.limits)
        self.assertTrue(r["rendered_matches_candidate"])
        self.assertFalse(r["native_language_test"])
        self.assertEqual(len(r["methods"]),5)
        a=next(m for m in r["methods"] if m["method"]=="marked_teacher_forcing")
        self.assertEqual(a["widths"][0]["accepted"]["sketch_only"],3)
        self.assertEqual(a["widths"][0]["accepted"]["combined_full_greedy"],0)
        for trial in a["widths"][0]["trials"]:
            self.assertGreaterEqual(trial["worker_combined_total_ms"],a["precommit_ms"])
            self.assertIsNotNone(trial["combined_cost_ratio_vs_matched_generation"])

    def test_wire_controls_and_known_nonce(self):
        tests=R.wire_attacks(self.case,16,12)
        self.assertTrue(all(v for k,v in tests.items() if k!="postcommit_sketch_byte_flip_parser_only"))
        self.assertFalse(tests["postcommit_sketch_byte_flip_parser_only"])
        g=R.F.Geometry(self.engine.vocab,4,b"x"*32)
        x,p=R.collision(self.case["actual"],g)
        self.assertIsNotNone(p)
        self.assertEqual(np.count_nonzero(x-self.case["actual"]),2)

    def test_holdout_deck(self):
        rows=R.F.prompts(R.DECK,(),100)
        self.assertEqual(len({r["prompt"] for r in rows}),100)
        self.assertFalse({r["prompt"] for r in rows}&set(R.CALIBRATION))
        self.assertEqual(sum("candidate" in r for r in rows),4)

if __name__=="__main__":unittest.main()
