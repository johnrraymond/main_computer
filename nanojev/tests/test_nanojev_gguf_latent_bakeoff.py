import ctypes as ct
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from tools import nanojev_gguf_latent_engine as G
from tools import nanojev_gguf_latent_bakeoff as B


class GGUFTests(unittest.TestCase):
    def test_local_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);payload=b"GGUFtest";digest=B.L.sha(payload)
            manifest=root/"manifests/registry.ollama.ai/library/qwen4/35b-a3b-q4_K_M"
            manifest.parent.mkdir(parents=True)
            blob=root/"blobs"/("sha256-"+digest);blob.parent.mkdir();blob.write_bytes(payload)
            manifest.write_text(json.dumps({"layers":[{"mediaType":G.MODEL_MEDIA,"digest":"sha256:"+digest,"size":len(payload)}]}))
            path,identity=G.resolve_local_model(G.DEFAULT_MODEL,root)
            self.assertEqual(path,blob);self.assertEqual(identity["expected_blob_sha256"],digest)
            blob.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError,"MODEL_BLOB_SIZE"):G.resolve_local_model(G.DEFAULT_MODEL,root)
            self.assertEqual(G.resolve_local_model(G.DEFAULT_MODEL,explicit=blob)[0],blob)

    def test_identity_and_selected_rows(self):
        G.validate_identity("qwen35moe",35_000_000_000,4,5,[4,5])
        with self.assertRaisesRegex(ValueError,"30_TO_45B"):G.validate_identity("qwen3",600_000_000,4,5,[4,5])
        data=np.arange(20,dtype=np.float16).reshape(5,4)
        t=SimpleNamespace(shape=[4,5],data=data,tensor_type="mock")
        def dq(rows,kind):
            self.assertEqual(rows.shape,(3,4));return rows.astype(np.float32)
        np.testing.assert_array_equal(G.embedding_rows(t,[3,1,3],dq,4,5),data[[3,1,3]].astype(np.float32))
        with self.assertRaisesRegex(ValueError,"EMBEDDING_IDS"):G.embedding_rows(t,[5],dq,4,5)

    def test_native_batch_full_logits(self):
        freed=[];calls=[]
        class C:
            def llama_batch_init(self,n,dim,seq):
                return SimpleNamespace(n_tokens=0,embd=(ct.c_float*(n*dim))(),token=(ct.c_int32*n)(),
                    pos=(ct.c_int32*n)(),n_seq_id=(ct.c_int32*n)(),seq_id=[(ct.c_int32*1)() for _ in range(n)],
                    logits=(ct.c_int8*n)())
            def llama_decode(self,ctx,batch):
                calls.append((list(batch.pos),list(batch.logits),list(batch.embd),list(batch.token)))
                return 0
            def llama_synchronize(self,ctx):pass
            def llama_get_logits_ith(self,ctx,i):return (ct.c_float*5)(*range(i,i+5))
            def llama_batch_free(self,batch):freed.append(True)
        e=G.GGUFNative.__new__(G.GGUFNative);e.C=C();e.ctx=1;e.width=4;e.vocab=5;e.context_limit=16
        x=np.arange(12,dtype=np.float32).reshape(3,4)
        np.testing.assert_array_equal(e.decode(x,2,[0,2],True),[[0,1,2,3,4],[2,3,4,5,6]])
        self.assertEqual(calls[0][:2],([2,3,4],[1,0,1]));self.assertEqual(calls[0][2],list(x.ravel()))
        e.decode(np.array([1,3]),5,[1],False);self.assertEqual(calls[1][3],[1,3])
        self.assertEqual(len(freed),2)

    def test_teacher_and_generation_path(self):
        e=G.GGUFNative.__new__(G.GGUFNative);e.width=2;e.vocab=3;e.eos={2}
        e.reset=lambda:None
        e.lookup=lambda ids:np.asarray([[int(i),int(i)+1] for i in ids],np.float32)
        calls=[]
        def decode(x,past,positions,embeddings):
            calls.append((x.copy(),past,positions,embeddings))
            return np.tile(np.array([0.,2.,1.],np.float32),(len(positions),1))
        e.decode=decode
        x=e.lookup([0,2])
        e.teacher_selected(x,np.array([1,0,2]),[0,2]);self.assertEqual(calls[-1][2],[1,3])
        np.testing.assert_array_equal(calls[-1][0],e.lookup([0,2,1,0]))
        ids,logits,_=e.run(x,3)
        np.testing.assert_array_equal(ids,[1,1,1]);self.assertEqual(logits.shape,(3,3))
        self.assertEqual([c[3] for c in calls[-3:]],[True,False,False])

    def test_fixture_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"fixture.json"
            status=B.main(["--engine","fixture","--max-new-tokens","4","--audit-steps","1","--challenge-repeats","1","--fault-repeats","1","--output",str(f)])
            self.assertEqual(status,0);r=json.loads(f.read_text())
            self.assertEqual(r["status"],"FIXTURE_ONLY");self.assertEqual(r["width"],4096)
            self.assertEqual(r["banks"],2);self.assertTrue(r["rows"][0]["rounds"][0]["combined_honest"])
            self.assertFalse(r["security_qualified"]);self.assertFalse(r["economic_hardness_measured"])
            self.assertEqual(len(r["rows"][0]["rounds"][0]["output_faults"]),24)
            with patch.object(G,"GGUFNative",side_effect=ImportError("blocked test")):
                f=Path(td)/"blocked.json"
                self.assertEqual(B.main(["--gguf-probe-only","--output",str(f)]),2)
                r=json.loads(f.read_text());self.assertEqual(r["status"],"BLOCKED_OR_FAILED");self.assertFalse(r["rows"])

if __name__=="__main__":unittest.main()
