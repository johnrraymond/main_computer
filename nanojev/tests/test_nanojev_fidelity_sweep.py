import unittest
import torch
from types import SimpleNamespace
from tools import nanojev_joint_recovery as J
from tools import nanojev_bounded_recovery as B
from tools import nanojev_fidelity_sweep as C

class SweepTests(unittest.TestCase):
    def test_zero_and_bound(self):
        torch.manual_seed(8)
        torch.set_num_threads(1)
        model,_,_=J.load(SimpleNamespace(engine="fixture",device="cpu"))
        model.eval().requires_grad_(False)
        channel=B.Bounded(96,4,.02,.01)
        ids=torch.tensor([[1,2,3,4]])
        tt,h,*_=J.generate(model,channel,ids,None,"clean",3,set())
        rr=C.assess(model,channel,[(ids,tt,h)],0.)
        s=C.summary(rr)
        self.assertEqual(s["preserved"],4)
        self.assertEqual(s["pooled"],1)
        self.assertEqual(s["max_relative"],0.)
        rr=C.assess(model,channel,[(ids,tt,h)],.05)
        self.assertLessEqual(C.summary(rr)["max_relative"],.05+1e-7)
        self.assertEqual(len(rr),4)
    def test_summary_joint(self):
        rr=[dict(preserved=True,pooled=False,joint=False,token_matches=3,tokens=3,max_relative=.01,mean_kl=.1),
            dict(preserved=False,pooled=True,joint=False,token_matches=1,tokens=3,max_relative=.02,mean_kl=.2)]
        s=C.summary(rr)
        self.assertEqual(s["joint"],0)
        self.assertEqual(s["preserved"],1)
        self.assertEqual(s["pooled"],1)
