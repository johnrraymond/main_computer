import unittest
import numpy as np
import residual_bakeoff as rc
from rewrite import artifact,evaluate,packed
from survey import schedule

class BakeoffTests(unittest.TestCase):
    def data(self):
        rows=sum(rc.base.deck((11,12,13,14),16).values(),[])
        rng=np.random.default_rng(123); g=np.array([r['gold'] for r in rows])
        x=rng.normal(size=(len(rows),12)); x[:,1]=g+rng.normal(0,.1,len(rows))
        t=.1*x[:,0]+2*x[:,1]+.3; h=np.column_stack((t,x[:,1],x[:,2]))
        p=artifact(np.array([.5]+[.001]*11),-.4)
        return rows,x,t,h,p,np.arange(256),np.arange(256,384),np.arange(384,512)
    def test_all_families_and_packed_fusion(self):
        rows,x,t,h,p,fit,screen,hold=self.data(); w=p['w'].copy(); b=p['b'].copy(); hidden=h.copy()
        name,m,records,winners=rc.choose(x,t,rows,p,fit,screen,h)
        self.assertEqual(set(winners),{'R00','R01','R02','R03','R04','R05','R06','R07','R08','R10'})
        self.assertEqual(len({r['id'] for r in records}),len(records))
        np.testing.assert_array_equal(p['w'],w); np.testing.assert_array_equal(p['b'],b); np.testing.assert_array_equal(h,hidden)
        for _,q in winners.values():
            sc=schedule(q); self.assertEqual(sc['secret_depth'],0); self.assertEqual(sc['ct_ct'],0)
            self.assertEqual(sc['coefficients'],schedule(p)['coefficients'])
            np.testing.assert_allclose(packed(x[hold],q),evaluate(x[hold],q),atol=1e-10)
        a=rc.score(evaluate(x[hold],p),t[hold],[rows[i] for i in hold]); c=rc.score(evaluate(x[hold],m),t[hold],[rows[i] for i in hold]);self.assertGreater(rc.base.pair_acc(c),rc.base.pair_acc(a)); self.assertLess(c['teacher_mae'],a['teacher_mae'])
    def test_holdout_does_not_change_selection(self):
        rows,x,t,h,p,fit,screen,hold=self.data(); n,m,_,w=rc.choose(x,t,rows,p,fit,screen,h)
        x[hold]=-1000; t[hold]=1000; h[hold]=333
        n2,m2,_,w2=rc.choose(x,t,rows,p,fit,screen,h)
        self.assertEqual(n,n2)
        for f in w:
            self.assertEqual(w[f][0],w2[f][0]); np.testing.assert_array_equal(w[f][1]['w'],w2[f][1]['w']); np.testing.assert_array_equal(w[f][1]['b'],w2[f][1]['b'])
    def test_weighted_pair_intercept(self):
        z=np.array([[-2.],[-1.],[1.],[2.],[-1.],[1.]])
        h=np.array([1.,1.,1.,1.,0.,0.]); r=3*z[:,0]+4*h
        w,b=rc.weighted_delta(z,r,np.arange(1.,7.),1e-9,h)
        np.testing.assert_allclose(w,[3.],atol=1e-8); self.assertAlmostEqual(b,4.,places=8)
    def test_replay_guard(self):
        rows,x,t,h,p,fit,screen,hold=self.data(); q=rc.score(evaluate(x[hold],p),t[hold],[rows[i] for i in hold]); rc.replay_check(q,q)
        with self.assertRaisesRegex(ValueError,'BASE_REPLAY_MISMATCH'): rc.replay_check(q,dict(q,teacher_mae=1000))
        self.assertAlmostEqual(q['residual_std'],np.std(t[hold]-evaluate(x[hold],p)))
if __name__=='__main__':unittest.main()
