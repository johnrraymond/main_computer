"""Local fixture and mirrored-metric invariants; no model or Docker required."""
import unittest
import numpy as np
from host import antisym, quality, split, SEEDS, deck, projected

class Bakeoff(unittest.TestCase):
    def test_mirrored_bias(self):
        rows=deck([SEEDS[0]],2)[SEEDS[0]];gold=np.array([r['gold'] for r in rows]);y=3+gold
        q=quality(y,rows);self.assertEqual(q['accuracy'],.5);self.assertEqual(q['pair_accuracy'],0);self.assertEqual(q['swap_corrected']['pair_accuracy'],1)
        np.testing.assert_array_equal(antisym(y,rows),gold)
    def test_independent_pairs(self):
        d=deck(SEEDS,2);rows=sum([d[s] for s in SEEDS],[]);spl=split(rows);sets=[{rows[i]['pair'] for i in ix} for ix in spl.values()]
        self.assertEqual(sum(map(len,sets)),len(set.union(*sets)));self.assertEqual(sum(map(len,spl.values())),len(rows))
    def test_projection_no_confirmation_fit(self):
        rng=np.random.default_rng(71);x=rng.normal(size=(20,12));tr=np.arange(8);z,k=projected(x,tr,'pca',128);x[10:]+=100;zz,kk=projected(x,tr,'pca',128);self.assertLessEqual(k,7);self.assertEqual(k,kk);np.testing.assert_allclose(z[:10],zz[:10])
if __name__=='__main__':unittest.main()
