import unittest
from types import SimpleNamespace
import torch
from tools import nanojev_joint_recovery as J


class JointTests(unittest.TestCase):
    def setUp(self):
        torch.manual_seed(10)
        torch.set_num_threads(1)
        self.a = SimpleNamespace(engine="fixture", device="cpu", lr=.0005, length=8,
                                 classes=4, batch=2, accumulate=2, steps=3, checkpoint=True,
                                 weight=3.5, kl=1., new_tokens=3, modes=["prompt","every"], repeats=1)
        self.model, _, _ = J.load(self.a)
        self.channel = J.Channel(96, 4, .02)

    def test_frozen_and_gradients(self):
        before = [p.detach().clone() for p in self.model.parameters()]
        old = [p.detach().clone() for p in self.channel.parameters()]
        J.train(self.model, self.channel, torch.arange(40), self.a, lambda h: None)
        self.assertTrue(all(torch.equal(p,q) for p,q in zip(before,self.model.parameters())))
        self.assertTrue(all(not torch.equal(p,q) for p,q in zip(old,self.channel.parameters())))
        self.assertFalse(self.model.model.is_gradient_checkpointing)

    def test_payload_and_head(self):
        ids = torch.tensor([[1,2,3,4]])
        rows = J.evaluate(self.model, self.channel, [ids], self.a, set())
        self.assertEqual([r["exchanges"] for r in rows], [1,3])
        self.assertEqual([r["payload_bytes"] for r in rows], [7*96*4,9*96*4+8])
        for row in rows:
            self.assertTrue(row["head_match"])
            self.assertEqual(row["strict_joint"], row["all_positions"] and row["preserved"])
        self.assertEqual(J.summarize(rows)["prompt"]["samples"],1)

    def test_eos(self):
        args = (self.model, self.channel, torch.tensor([[1,2,3]]), None, "clean", 3)
        tokens, *_ = J.generate(*args, set())
        result, states, *_ = J.generate(*args, {tokens[0]})
        self.assertEqual(result, tokens[:1])
        self.assertEqual(len(states),1)

    def test_clean_control(self):
        ids = torch.tensor([[1,2,3,4]])
        self.a.modes = ["prompt"]
        with torch.no_grad():
            self.channel.combine.weight[:,96:].zero_()
        row = J.evaluate(self.model,self.channel,[ids],self.a,set())[0]
        self.assertTrue(row["preserved"] and row["control_match"])


if __name__ == "__main__":
    unittest.main()
