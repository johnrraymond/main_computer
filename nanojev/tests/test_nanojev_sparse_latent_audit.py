"""Independent NJLV03 protocol and synthetic reference controls."""
import unittest
import hashlib
import numpy as np
from tools import nanojev_sparse_latent_audit as A


class SparseProtocolTests(unittest.TestCase):
    def setUp(self):
        self.logits=np.arange(15,dtype=np.float32).reshape(3,5)
        self.tree=A.Tree(self.logits,2)
        self.rid=b"r"*16
        self.request=b"test request"
        self.ids=np.array([1,2,3],dtype=np.uint32)
        self.commit=A.commit_frame(self.rid,self.request,self.ids,self.tree)
        self.nonce=b"n"*32
        self.challenge=A.make_challenge(self.commit,self.nonce,2,2)

    def test_odd_tree_partial_block_tamper(self):
        self.assertEqual(self.tree.count,9)
        self.assertEqual(len(self.tree.data(8)),4)
        for i in range(9):
            self.assertTrue(A.verify_proof(i,self.tree.data(i),self.tree.proof(i),self.tree.root,9))
            self.assertFalse(A.verify_proof(i,b"!" + self.tree.data(i)[1:],self.tree.proof(i),self.tree.root,9))
            self.assertFalse(A.verify_proof((i+1)%9,self.tree.data(i),self.tree.proof(i),self.tree.root,9))

    def test_transcript_binding_and_exact_openings(self):
        ids,root=A.parse_commit(self.commit,self.rid,self.request,5,3,2)
        np.testing.assert_array_equal(ids,self.ids)
        with self.assertRaises(ValueError):
            A.parse_commit(self.commit,self.rid,b"wrong request",5,3,2)
        frame=A.open_frame(self.commit,self.challenge,self.tree)
        selected,openings=A.parse_openings(self.commit,self.challenge,frame,root,3,5,2)
        self.assertEqual(len(openings),4)
        for (step,block),values in openings.items():
            np.testing.assert_array_equal(values,self.logits[step,block*2:(block+1)*2])
        mutated=bytearray(frame);mutated[A.OPEN.size+A.ENTRY.size]^=1
        for invalid in (mutated,frame[:-1],frame+b"x"):
            with self.assertRaises(ValueError):
                A.parse_openings(self.commit,self.challenge,invalid,root,3,5,2)
        wrong_nonce=A.make_challenge(self.commit,b"x"*32,2,2)
        with self.assertRaises(ValueError):
            A.parse_openings(self.commit,wrong_nonce,frame,root,3,5,2)
        with self.assertRaises(ValueError):
            A.schedule(self.commit,A.make_challenge(self.commit,self.nonce,4,2),3,3)

    def test_unopened_corruption_is_not_detected(self):
        # Deliberately find a nonce whose selection misses leaf zero. Model
        # values of all opened leaves can be honest while another leaf lies.
        for i in range(100):
            nonce=hashlib.sha256(str(i).encode()).digest()
            q=A.make_challenge(self.commit,nonce,1,1)
            if 0 not in A.schedule(self.commit,q,3,3) or 0 not in A.schedule(self.commit,q,3,3)[0]:
                break
        else:self.fail("could not construct a miss")
        changed=self.logits.copy();changed[0,0]+=1
        altered_tree=A.Tree(changed,2)
        altered_commit=A.commit_frame(self.rid,self.request,self.ids,altered_tree)
        self.assertNotEqual(altered_tree.root,self.tree.root)
        aq=A.make_challenge(altered_commit,nonce,1,1)
        s,v=A.parse_openings(altered_commit,aq,A.open_frame(altered_commit,aq,altered_tree),altered_tree.root,3,5,2)
        self.assertEqual(s,A.schedule(self.commit,q,3,3))
        for (t,b),actual in v.items():
            np.testing.assert_array_equal(actual,self.logits[t,b*2:(b+1)*2])

    def test_reference_and_full_coverage_controls(self):
        engine=A.L.Fixture(20261219)
        key=b"k"*32
        ids=engine.tokenize("Test")
        x=A.L.perturb(engine.lookup(ids),key,.02)
        emitted,logits,_=engine.run(x,5)
        np.testing.assert_array_equal(A.teacher_selected(engine,x,emitted,[0,2,4]),logits[[0,2,4]])
        for relative in (0.,.02):
            row=A.trial(engine,"token32_seed","Test",key,relative,5,64,[5],4,16,1e-5,1e-5,True,True,False)
            a=row["audits"][0]
            self.assertTrue(a["honest"]["accept"])
            self.assertTrue(a["honest"]["signature_all_match"])
            self.assertTrue(a["postcommit_opening_mutation_rejected"])
            self.assertTrue(row["full_sequential_control"]["honest_full_logits_match"])
            self.assertEqual(a["conditional_single_corrupt_block_detection_probability"],1)
            results={x["attack"]:x["accepted"] for x in a["attacks"]}
            self.assertEqual(results["wrong_challenge"],relative==0)
            self.assertEqual(results["unmodified"],relative==0)
            self.assertFalse(results["single_logit"])
            self.assertFalse(results["changed_token"])
            self.assertEqual(a["total_wire_bytes"],sum(a[f"{x}_bytes"] for x in ("request","commit","challenge","opening")))
            self.assertGreater(a["end_to_end_compute_ms"],a["requester_verifier_total_ms"])


if __name__=="__main__":
    unittest.main()
