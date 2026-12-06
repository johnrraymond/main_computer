from collections import Counter
from pathlib import Path
import importlib.util
import json
import random
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('affix_smoke', ROOT/'tools'/'nanojev_sc08_set1_affix_smoke.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
D = json.loads((ROOT/'fixtures'/'sc08_set1'/'dictionary.json').read_text(encoding='utf-8'))['affixes']
F = json.loads((ROOT/'fixtures'/'sc08_set1'/'one_affix.json').read_text(encoding='utf-8'))

class AffixTests(unittest.TestCase):
    def test_seed_roundtrip(self):
        rng = random.Random(741)
        for seed in [bytes(100), bytes([255])*100] + [rng.getrandbits(800).to_bytes(100,'big') for _ in range(12)]:
            self.assertEqual(m.decode(m.encode(seed,D),D),seed)
        self.assertEqual(m.encode(bytes.fromhex(F['seed_hex']),D),F['affix_words'])

    def test_description_evaluated_not_forced_success(self):
        seed = bytes.fromhex(F['seed_hex']); source = F['affix_words']
        raw = m.evaluate(' '.join(source),source,seed,D,[])
        self.assertTrue(raw['exact_seed_recovered'])
        self.assertEqual(raw['one_word_neighbors']['worse_than_source'],88*575)
        desc = m.evaluate(F['description'],source,seed,D,[])
        self.assertFalse(desc['exact_seed_recovered'])
        self.assertEqual(desc['matched_word_occurrences'],68)
        self.assertEqual(desc['ordered_subsequence_matches'],17)
        self.assertEqual(sum(desc['one_word_neighbors'][k] for k in ['better_than_source','tied_with_source','worse_than_source']),88*575)

    def test_neighbor_delta_matches_brute_force(self):
        source = ['god','god','stuff']; obs = ['god','stuff','we']
        a,b=Counter(obs),Counter(source); scores=Counter()
        for i,old in enumerate(source):
            for new in ['god','stuff','we']:
                if new == old: continue
                mutated=source.copy(); mutated[i]=new
                delta=m.overlap(a,Counter(mutated))-m.overlap(a,b)
                self.assertEqual(delta,int(b[new]<a[new])-int(b[old]<=a[old]))

if __name__ == '__main__': unittest.main()
