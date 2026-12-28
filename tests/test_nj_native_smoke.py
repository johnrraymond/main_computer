import unittest
from tools.nj_native_smoke import VOCAB, cases_for, compare, gate, token_list

def response(pred, digests=None, counts=True):
    return dict(predicted=list(pred),row_sha256=digests or ["0"*64]*len(pred),
                axis2_graph_builds=int(counts),indexed_graph_builds=int(counts))

class PacketTests(unittest.TestCase):
    def setUp(self):
        self.claim=[10,20,30,40]
        self.cases=cases_for(self.claim)
        self.oracle={k:response(self.claim) for k in self.cases}
    def run_gate(self, candidate=None, production=None, vt=(1,1), wt=(2,2)):
        return gate(self.cases,self.oracle,candidate or self.oracle,
                    production or [response(self.claim)],wt,vt)
    def test_exact_and_economic(self):
        self.assertTrue(self.run_gate()["accepted"])
    def test_wrong_hash_even_same_token(self):
        cand=dict(self.oracle);cand["honest"]=response(self.claim,["1"*64]*4)
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_false_rejection(self):
        cand=dict(self.oracle);cand["honest"]=response([0,20,30,40])
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_mutated_accepted(self):
        cand=dict(self.oracle);cand["mutation_0"]=response(self.cases["mutation_0"])
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_slow(self):
        self.assertFalse(self.run_gate(vt=(3,3))["accepted"])
    def test_no_native_path(self):
        cand={k:response(self.claim,counts=False) for k in self.cases}
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_production_differs(self):
        self.assertFalse(self.run_gate(production=[response([0,20,30,40])])["accepted"])
    def test_wrong_length(self):
        with self.assertRaises(RuntimeError):compare(self.claim,response(self.claim),response([1]))
    def test_token_validation(self):
        for x in [[True,2],[-1,2],[VOCAB,2],[1.0,2]]:
            with self.assertRaises(RuntimeError):token_list(x,2)
    def test_cases_only_change_one(self):
        for name,packet in self.cases.items():
            diff=[i for i,(a,b) in enumerate(zip(self.claim,packet)) if a!=b]
            self.assertEqual(diff,[] if name=="honest" else [int(name.split("_")[1])])
    def test_hash_absent(self):
        r=response(self.claim);r["row_sha256"]=[]
        with self.assertRaises(RuntimeError):compare(self.claim,response(self.claim),r)
if __name__=="__main__":unittest.main()
