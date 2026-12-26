import math
import tempfile
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from tools.det12 import fixture, calibration, commit, main, summarize
from tools.det12_runtime import ReplayScorer, NativeScorer
from tools.det12_strategies import Trial, POLICIES, split


class Tests(unittest.TestCase):
    def test_partition(self):
        for n in range(1,35):
            for k in (2,3):
                parts=split(0,n,k)
                self.assertEqual([i for a,b in parts for i in range(a,b)],list(range(n)))
                self.assertTrue(all(a<b for a,b in parts))

    def test_honest_and_exhaustive(self):
        records=fixture();r=records[0];ref=r["capture"]["1"]["logprobs_nats"]
        for policy in POLICIES:
            for attack in ("honest","single","alternating"):
                with self.subTest(policy=policy,attack=attack):
                    claims,truth=commit(ref,attack,.3,9)
                    t=Trial(claims,ReplayScorer(r),1000,calibration(records,r),77)
                    POLICIES[policy](t)
                    if truth: self.assertIn(t.flag,truth)
                    else:
                        self.assertIsNone(t.flag)
                        self.assertEqual(len(t.audited),len(ref))
                    self.assertAlmostEqual(t.seconds,sum(e["seconds"] for e in t.events))

    def test_exponential_schedule(self):
        r=fixture()[0];t=Trial(r["capture"]["1"]["logprobs_nats"],ReplayScorer(r),1,[],1)
        POLICIES["B1_exponential"](t)
        self.assertEqual([e["hi"]-e["lo"] for e in t.events if not e["audit"]][:5],[1,2,4,8,16])

    def test_cantor_first_omission(self):
        r=fixture()[0];t=Trial(r["capture"]["1"]["logprobs_nats"],ReplayScorer(r),100,[],2)
        POLICIES["D1_cantor"](t)
        first=t.events[:2]
        self.assertFalse(any(e["audit"] for e in first))
        self.assertLess(len({i for e in first for i in range(e["lo"],e["hi"])}),t.n)

    def test_budget_no_future_evidence(self):
        row=dict(policy="x",attack="single",subject="x",planted=[1],serial_seconds=1.,seconds=2.,
                 events=[dict(lo=1,hi=2,audit=True,elapsed=2.,flag=1)])
        result=summarize([row],[1.,2.])
        self.assertEqual(result["1.0"]["x"]["detection"],0)
        self.assertEqual(result["2.0"]["x"]["detection"],1)

    def test_calibration_excludes_task(self):
        rs=fixture()
        self.assertEqual(len(calibration(rs,rs[0])),sum(len(r["completion_token_ids"]) for r in rs[1:]))

    def test_native_prefix_alignment_and_lane_isolation(self):
        class Model:
            batch_size=64
            def reset(self): self.prefix=[]
            def prefill(self,ids):
                self.prefix.extend(ids);return tuple(self.prefix)
            def decode(self,ids,all_logits=False):
                rows=[]
                for i in ids:
                    self.prefix.append(i);rows.append(tuple(self.prefix))
                return rows if all_logits else rows[-1:]
        fake=types.ModuleType("tools.wec06b_python_model")
        fake.token_stats=lambda row,token:{"log_probability":-float(sum(row)*10+token)}
        with patch.dict(sys.modules,{"tools.wec06b_python_model":fake}):
            s=NativeScorer(Model(),[10],[1,2,3,4,5])
            full,_,_,_=s(0,5,4)
            first,_,_,_=s(0,2,1)
            second,_,prompt,replay=s(2,5,4)
            self.assertEqual(full,first+second)
            self.assertEqual((prompt,replay),(0,0))
            audit,_,prompt,replay=s(3,5,1,True)
            self.assertEqual(audit,full[3:])
            self.assertEqual((prompt,replay),(1,3))
            self.assertEqual(full,[-101.,-112.,-133.,-164.,-205.])

    def test_smoke(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"report"
            self.assertEqual(main(["--smoke","--output",str(path)]),0)
            self.assertTrue((path/"summary.json").is_file())


if __name__=="__main__":
    unittest.main()
