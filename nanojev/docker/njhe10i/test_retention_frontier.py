import unittest
import numpy as np
from retention_frontier import sweep, score

class RetentionTests(unittest.TestCase):
    def test_nested_ablation_and_fit_isolation(self):
        rng=np.random.default_rng(4); n=80; rows=[]
        for i in range(n): rows.append(dict(seed=i//20,pair=i//2,reverse=bool(i%2),gold=1 if i%2==0 else -1,family='reserve'))
        blocks=[rng.normal(size=(n,2,4)),rng.normal(size=(n,2,2))]; w=np.zeros(12); w[0]=2.; w[9]=.5; b=.2
        x=np.concatenate([v.reshape(n,-1) for v in blocks],axis=1); t=x@w+b
        fit=np.arange(40); screen=np.arange(40,60); fresh=np.arange(60,80)
        a=sweep(blocks,w,b,t,rows,fit,screen,fresh,1)
        for name in {r['order'] for r in a}:
            rs=[r for r in a if r['order']==name and r['method']=='frozen_ablation']; self.assertEqual(rs[0]['active_features'],0); self.assertEqual(rs[-1]['active_features'],12); self.assertAlmostEqual(rs[-1]['retained_centered_variance'],1.); self.assertAlmostEqual(rs[-1]['evaluations']['fresh_exploratory']['teacher_mae'],0.); self.assertTrue(all(x['retained_centered_variance']<=y['retained_centered_variance']+1e-12 for x,y in zip(rs,rs[1:])))
        t[fresh]+=1000; c=sweep(blocks,w,b,t,rows,fit,screen,fresh,1)
        self.assertEqual([r['evaluations']['screen'] for r in a],[r['evaluations']['screen'] for r in c])
        self.assertTrue(all(r['ct_ct']==r['secret_depth']==0 for r in a))
    def test_pair_sign(self):
        rows=[dict(seed=1,pair=1,reverse=False,gold=1,family='reserve'),dict(seed=1,pair=1,reverse=True,gold=-1,family='reserve')]
        self.assertEqual(score(np.array([2.,1.]),np.array([1.,-1.]),rows)['domain_accuracy'],1.)
        self.assertEqual(score(np.array([0.,0.]),np.array([1.,-1.]),rows)['domain_accuracy'],0.)

if __name__=='__main__': unittest.main()
