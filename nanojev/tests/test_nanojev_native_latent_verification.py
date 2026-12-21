"""Offline NJLV02 contracts; no downloads or real model execution."""
import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
import numpy as np
from tools import nanojev_native_latent_verification as L


class TestNativeLatent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=L.Fixture(20261219)
        cls.key=bytes(range(32)); cls.probe=bytes(reversed(range(32)))
        cls.rid=bytes(16); cls.prompt="The small blue bird."
        cls.ids=cls.e.tokenize(cls.prompt)

    def test_pinned_snapshot_identity_with_missing_commit_hash(self):
        snapshot=Path("cache")/"snapshots"/L.PIN
        cfg=dict(_commit_hash=None,model_type="qwen3",hidden_size=1024,num_hidden_layers=28,vocab_size=151936)
        accepted=L.validate_native_identity(SimpleNamespace(**cfg),snapshot)
        self.assertIsNone(accepted["config_commit_hash"])
        self.assertEqual(accepted["resolved_snapshot"],str(snapshot))
        self.assertEqual(L.validate_native_identity(SimpleNamespace(**{**cfg,"_commit_hash":L.PIN}),snapshot)["config_commit_hash"],L.PIN)
        for k,v in (("_commit_hash","wrong"),("model_type","other"),("hidden_size",512),
                    ("num_hidden_layers",27),("vocab_size",123)):
            with self.subTest(field=k):
                with self.assertRaisesRegex(ValueError,k):
                    L.validate_native_identity(SimpleNamespace(**{**cfg,k:v}),snapshot)
        with self.assertRaisesRegex(ValueError,"SNAPSHOT_REVISION"):
            L.validate_native_identity(SimpleNamespace(**cfg),snapshot.parent/"wrong")
        with self.assertRaisesRegex(ValueError,"SNAPSHOT_REVISION"):
            L.validate_native_identity(SimpleNamespace(**cfg),Path("unrelated")/L.PIN)

    def test_native_loaders_bound_to_exact_local_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            snapshot=Path(d)/"snapshots"/L.PIN
            snapshot.mkdir(parents=True)
            (snapshot/"config.json").write_text("{}")
            (snapshot/"model.safetensors").write_bytes(b"test-only")
            tok=SimpleNamespace(get_vocab=lambda:{"x":0},all_special_ids=[],bos_token_id=None,eos_token_id=1,chat_template="fixture")
            cfg=SimpleNamespace(_commit_hash=None,model_type="qwen3",hidden_size=1024,num_hidden_layers=28,vocab_size=151936)
            model=Mock()
            model.config=cfg;model.generation_config=SimpleNamespace(eos_token_id=1)
            model.to.return_value=model;model.eval.return_value=model;model.requires_grad_.return_value=model
            model.get_output_embeddings.return_value=SimpleNamespace(weight=SimpleNamespace(shape=(151936,1024)))
            model.parameters.return_value=[]
            fake_torch=SimpleNamespace(set_num_threads=Mock(),float32="float32",__version__="fixture")
            token_loader=Mock(return_value=tok);model_loader=Mock(return_value=model)
            snapshot_loader=Mock(return_value=str(snapshot))
            modules={"torch":fake_torch,
                "transformers":SimpleNamespace(AutoTokenizer=SimpleNamespace(from_pretrained=token_loader),AutoModelForCausalLM=SimpleNamespace(from_pretrained=model_loader)),
                "huggingface_hub":SimpleNamespace(snapshot_download=snapshot_loader)}
            sig=L.digest({"vocab":{"x":0},"special":[],"bos":None,"eos":1})
            tmpl=L.sha(json.dumps("fixture",ensure_ascii=False,sort_keys=True).encode("utf-8"))
            with patch.dict(sys.modules,modules),patch.object(L,"TOK",sig),patch.object(L,"TEMPLATE",tmpl):
                native=L.Native("cpu",1)
            snapshot_loader.assert_called_once_with(L.MODEL,revision=L.PIN,local_files_only=True)
            token_loader.assert_called_once_with(str(snapshot),local_files_only=True,trust_remote_code=False)
            model_loader.assert_called_once_with(str(snapshot),local_files_only=True,trust_remote_code=False,
                use_safetensors=True,dtype="float32",attn_implementation="eager")
            self.assertIsNone(native.identity["config_commit_hash"])
            self.assertEqual(native.identity["resolved_snapshot"],str(snapshot))
            self.assertEqual(native.identity["local_file_sha256"]["model.safetensors"],L.sha(b"test-only"))

    def test_four_transport_formats(self):
        for m in L.MODES:
            with self.subTest(mode=m):
                x=L.perturb(self.e.lookup(self.ids),self.key,.02) if m.startswith("dense") else None
                f=L.pack_request(m,self.ids,self.e.width,self.rid,x,self.key,.02)
                parsed=L.unpack_request(f,self.e.width,self.e.vocab)
                np.testing.assert_array_equal(L.worker_input(self.e,parsed),L.expected_input(self.e,m,self.ids,self.key,.02))
                with self.assertRaises(ValueError): L.unpack_request(f[:-1],self.e.width,self.e.vocab)

    def test_full_vocabulary_and_teacher_forced_alignment(self):
        x=L.perturb(self.e.lookup(self.ids),self.key,.02)
        ids,z,_=self.e.run(x,12)
        self.assertEqual(z.shape,(12,self.e.vocab))
        np.testing.assert_array_equal(ids,np.argmax(z,axis=1))
        f,again,_=self.e.run(x,12,ids)
        np.testing.assert_array_equal(f,ids);np.testing.assert_array_equal(z,again)
        zero=self.e.run(self.e.lookup(self.ids),12,ids)[1]
        p=L.projection(self.e.vocab,16,self.probe)
        s,r=L.extract(z,zero,p)
        self.assertEqual(s.shape,(12,16))
        self.assertGreater(r.max(),0)
        np.testing.assert_array_equal(L.extract(z,z,p)[0],np.zeros((12,16)))
        np.testing.assert_array_equal(p,L.projection(self.e.vocab,16,self.probe))
        self.assertFalse(np.array_equal(p,L.projection(self.e.vocab,16,bytes(32))))

    def test_response_validation_and_greedy(self):
        ids,z,_=self.e.run(self.e.lookup(self.ids),8)
        frame=L.pack_response(self.rid,ids,z)
        t,l=L.unpack_response(frame,self.rid,self.e.vocab,8)
        np.testing.assert_array_equal(t,ids);np.testing.assert_array_equal(l,z)
        self.assertEqual(len(frame),L.RES.size+len(ids)*(4+4*self.e.vocab))
        for bad in (frame[:-1],frame+b"x"):
            with self.assertRaises(ValueError): L.unpack_response(bad,self.rid,self.e.vocab,8)
        with self.assertRaises(ValueError): L.unpack_response(frame,bytes([1])*16,self.e.vocab,8)
        changed=t.copy();changed[0]=(int(t[0])+1)%self.e.vocab
        self.assertTrue(L.valid_greedy(t,l,set(),8))
        self.assertFalse(L.valid_greedy(changed,l,set(),8))

    def test_positive_and_null_challenges(self):
        for m in L.MODES:
            zero=L.run_trial(self.e,m,self.prompt,self.key,self.probe,0.,12,16,1e-5,1e-5)
            row=L.run_trial(self.e,m,self.prompt,self.key,self.probe,.02,12,16,1e-5,1e-5)
            self.assertTrue(zero["unmodified_signature_accept"] and zero["wrong_challenge_signature_accept"])
            self.assertTrue(row["honest_signature_accept"] and row["honest_full_logits_accept"] and row["honest_greedy_accept"])
            self.assertEqual(row["wrong_challenge_signature_accept"],m=="token32")
            self.assertEqual(row["unmodified_signature_accept"],m=="token32")
            self.assertFalse(row["changed_token_greedy_accept"])
            self.assertFalse(row["changed_logit_full_accept"])
            self.assertEqual(len(row["per_step_wrong_signature_accept"]),12)
            self.assertEqual(np.asarray(row["signature"]).shape,(12,16))
            self.assertLess(row["compact_signature_response_bytes_estimate"],row["full_response_bytes"])

    def test_offline_reextraction(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"evidence.npz"
            row=L.run_trial(self.e,"dense_fp32",self.prompt,self.key,self.probe,.02,4,16,1e-5,1e-5,evidence_path=path)
            replay=L.extract_evidence(path)
            self.assertEqual(replay["signature_sha256"],row["signature_sha256"])
            self.assertEqual(replay["evidence_sha256"],row["evidence"]["sha256"])
            np.testing.assert_array_equal(replay["signature"],row["signature"])

    def test_report_and_missing_native_prompts(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"report.json"
            rc=L.main(["--output",str(path),"--modes","dense_fp32","--relative","0",".02","--max-new-tokens","4"])
            self.assertEqual(rc,0)
            r=json.loads(path.read_text())
            self.assertEqual(r["status"],"MEASURED_RESEARCH_ONLY")
            self.assertFalse(r["production_admitted"])
            self.assertEqual(len(r["rows"]),4)
            block=Path(d)/"blocked.json"
            self.assertEqual(L.main(["--engine","native","--output",str(block)]),2)
            b=json.loads(block.read_text());self.assertEqual(b["rows"],[])
            self.assertEqual(b["status"],"BLOCKED_OR_FAILED")


if __name__=="__main__": unittest.main()
