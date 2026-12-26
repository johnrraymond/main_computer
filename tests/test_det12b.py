import unittest
import tempfile
from pathlib import Path
import json
import types
import sys
from unittest.mock import patch
from types import SimpleNamespace
from tools.det12_metrics import crossing, summarize_t95, detection_time
from tools.det12 import fixture, main, commit, calibration
from tools.det12_runtime import ReplayScorer
from tools.det12_strategies import Trial, progressive, POLICIES
from tools.det12_resume import open_journal


def row(i, policy="A0_serial", time=1., hit=True, attack="single", subject="s"):
    return dict(capture_id=str(i),trial=0,policy=policy,attack=attack,subject=subject,
                planted=[] if attack=="honest" else [1],seconds=2.,horizon_seconds=2.,
                events=[dict(audit=True,flag=1 if hit else None,elapsed=time)])


class Tests(unittest.TestCase):
    def test_quantiles_include_misses(self):
        self.assertEqual(crossing(list(range(1,96)),100,.95),95)
        self.assertIsNone(crossing(list(range(1,95)),100,.95))
        self.assertIsNone(crossing([],0,.95))

    def test_confirmation_and_horizon(self):
        r=row(0,time=3)
        self.assertIsNone(detection_time(r))
        r["events"][0].update(elapsed=1.,audit=False)
        self.assertIsNone(detection_time(r))
        r["events"][0].update(audit=True,flag=0)
        self.assertIsNone(detection_time(r))
        r["events"][0]["flag"]=1
        self.assertEqual(detection_time(r),1.)

    def test_minimax_and_false_positive(self):
        rs=[row(i,subject="easy") for i in range(96)]+[row(i+96,hit=False,subject="hard") for i in range(4)]
        rs+=[row(100,attack="honest",hit=False)]
        s=summarize_t95(rs)
        arm=s["policies"]["A0_serial"]
        self.assertEqual(arm["T95"],1)
        self.assertIsNone(arm["minimax_T_target"])
        self.assertIsNone(s["fastest_observed_minimax"])
        self.assertFalse(s["qualification"])
        rs[-1]["events"][0]["flag"]=1
        self.assertIsNone(summarize_t95(rs)["fastest_observed"])

    def test_fallback_all_policies(self):
        rs=fixture();r=rs[0];ref=r["capture"]["1"]["logprobs_nats"]
        for policy in POLICIES:
            claims,truth=commit(ref,"single",.3,14)
            t=Trial(claims,ReplayScorer(r),12.,calibration(rs,r),14)
            progressive(policy,t,.25,3.)
            self.assertIn(t.flag,truth,policy)
            self.assertAlmostEqual(t.seconds,sum(e["seconds"] for e in t.events))

    def test_resume_partial_tail(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); settings={"resume":False,"output":d,"seed":1}
            trace,_,_=open_journal(p,settings,fixture(),False)
            trace.write_text(json.dumps(row(0))+"\n"+'{"partial":',encoding="utf-8")
            _,rows,done=open_journal(p,{**settings,"resume":True},fixture(),True)
            self.assertEqual(len(rows),1);self.assertEqual(len(done),1)
            self.assertEqual(len(trace.read_text().splitlines()),1)
            with self.assertRaises(RuntimeError):open_journal(p,{**settings,"seed":2},fixture(),True)

    def test_state_probe_mock_valid_and_corrupted(self):
        from tools.det12_state_bench import run_bench
        class Row(tuple):
            def copy(self): return Row(self)
            def tobytes(self): return bytes(self)
        class Model:
            n_vocab=250; runtime_info={"mock":True}; position=0
            def __init__(self, corrupt=False): self.corrupt=corrupt;self.reset()
            def reset(self): self.prefix=[];self.position=0
            def tokenize(self,text): return [7]
            def prefill(self,ids): self.prefix.extend(ids);self.position=len(self.prefix);return Row(self.prefix)
            def decode(self,ids):
                self.prefix.extend(ids);self.position=len(self.prefix);return [Row(self.prefix)]
            def save_state_ram(self): return bytes(self.prefix)
            def load_state_ram(self,data):
                self.prefix=list(data)
                if self.corrupt: self.prefix[0]=8
                return len(data)
        fake=types.ModuleType("tools.wec06b_python_model")
        fake.token_stats=lambda row,token:{"log_probability":-float(sum(row)+token)}
        with patch.dict(sys.modules,{"tools.wec06b_python_model":fake}):
            for corrupt in (False,True):
                with tempfile.TemporaryDirectory() as d:
                    args=SimpleNamespace(output=d,population="dev",framings=["F0"],limit=1)
                    self.assertEqual(run_bench(Model(corrupt),fixture(),args),int(corrupt))
                    result=json.loads((Path(d)/"state-bench.json").read_text())
                    self.assertFalse(result["checkpoint_policy_enabled"])

    def test_resume_completed_smoke(self):
        with tempfile.TemporaryDirectory() as d:
            args=["--smoke","--output",d,"--policies","A0_serial","E1_exponential_binary"]
            self.assertEqual(main(args),0)
            trace=Path(d)/"trials.jsonl";old=trace.read_bytes()
            self.assertEqual(main(args+["--resume"]),0)
            self.assertEqual(old,trace.read_bytes())
            self.assertIn("time_to_detection",json.loads((Path(d)/"summary.json").read_text()))


if __name__=="__main__": unittest.main()
