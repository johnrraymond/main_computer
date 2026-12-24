import unittest
from tools import bc04_scene_bakeoff as b
class BakeoffTests(unittest.TestCase):
    def test_all_cells_compile_deterministic(self):
        for level in (1,2):
            for domain in ('craft','surface'):
                for name in b.GENERATORS:
                    row=b.run_cell(name,level,domain)
                    self.assertTrue(row['deterministic'],(level,domain,name))
                    self.assertGreater(row['objects'],0)
    def test_capability_gap_visible(self):
        base=b.run_cell('dsl-baseline',2,'craft'); wfc=b.run_cell('wave-function-collapse',2,'craft')
        self.assertFalse(base['capabilities']['negative_space'])
        self.assertTrue(wfc['capabilities']['negative_space'])
if __name__=='__main__': unittest.main()
class AuthoredTests(unittest.TestCase):
    def test_intent_authoring_with_fake_model(self):
        fake=lambda msgs,a: ('{"density":2,"seed_offset":7,"landmark":true}',{'eval_count':21,'prompt_eval_count':60})
        intent,ev=b.author_intent('wave-function-collapse',2,'craft',42,invoke=fake)
        self.assertEqual(intent['density'],2); self.assertEqual(ev['eval_count'],21)
        self.assertLess(ev['intent_bytes'],200)
