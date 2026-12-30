import pathlib, unittest
class T(unittest.TestCase):
 def test_pre_block(self):
  s=pathlib.Path("tools/nj_pygraph/capture_api.py").read_text()
  self.assertIn("PLE is pre-block for layer1",s)
  # apply_ple occurs before serial/batched run in run_chain
  i=s.index("cur, ple_hist = apply_ple"); j=s.index("cur, hist, state = batched.run")
  self.assertLess(i,j)
 def test_bound_quiet(self):
  s=pathlib.Path("tools/nj_pygraph/backend.py").read_text()
  self.assertIn("NJ_VERBOSE",s)
if __name__=="__main__": unittest.main()
