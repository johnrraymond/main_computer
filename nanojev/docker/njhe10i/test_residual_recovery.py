import unittest
import numpy as np
import residual_recovery as r
from rewrite import artifact,evaluate,packed,causal,corrected_op,apply,fuse,ridge
from survey import schedule

class RecoveryTests(unittest.TestCase):
    def test_expansion_preserves_baseline_and_recovers_signal(self):
        rng=np.random.default_rng(45); x=rng.normal(size=(128,4)); e=rng.normal(size=(128,3)); p=artifact([1,2,3,4],.5); t=evaluate(x,p)+e@np.array([1.,-2.,.5])+.25
        w,b=r.residual_fit(e[:64],t[:64]-evaluate(x[:64],p),.001); q=r.extended(p,w,b)
        np.testing.assert_array_equal(q['w'][:4],p['w']); xx=np.c_[x[64:],e[64:]]
        np.testing.assert_allclose(evaluate(xx,q),t[64:],atol=.0002); np.testing.assert_allclose(packed(xx,q),evaluate(xx,q),atol=1e-10)
        self.assertEqual(schedule(q)['ct_ct'],0); self.assertEqual(schedule(q)['secret_depth'],0)
    def test_position_information(self):
        for n in range(1,20): self.assertAlmostEqual(float(r.position_weights(n).sum()),0.,places=6)
        self.assertGreater(float(r.position_weights(2)@np.array([0.,1.])),0.)
        self.assertNotEqual(float(r.position_weights(2)@np.array([0.,1.])),float(r.position_weights(2)@np.array([1.,0.])))
    def test_public_encoding_preserves_base_prefix(self):
        rng=np.random.default_rng(8); a=rng.normal(size=(37,5)); basis=np.eye(5)[:,:3]; extra=np.eye(5)[:,3:]
        x=r.encode_public(a,basis,extra,{'kind':'base'}); q=r.encode_public(a,basis,extra,{'kind':'combined','rank':2})
        np.testing.assert_array_equal(q[:48],x); self.assertEqual(len(q),48+32+32)
        # Padding empty bins cannot create a signal.
        self.assertTrue(np.isfinite(r.encode_public(a[:1],basis,extra,{'kind':'combined','rank':2})).all())
    def test_stage_repair_anchored_and_guarded(self):
        rng=np.random.default_rng(1); z=rng.normal(size=(64,4,8)); stages=np.stack([z,z*.8+.1,z*.6+.2]); t=z[:,0,0]+.4*z[:,0,1]; ix=np.arange(32); c=causal(4,'prefix'); ops=[]; zz=z[ix]
        for target in stages[1:,ix]:
            op=corrected_op(zz,target,c,1); ops.append(op); zz=apply(zz,op)
        w,b=ridge(stages[-1,ix].reshape(32,-1),t[ix],.1); w,b=fuse(ops,w.reshape(4,8),b); p=artifact(w,b); original=p['w'].copy()
        models=list(r.repair_candidates(p,stages,t,ix,(10.,),(.5,)))
        self.assertEqual(len(models),2); np.testing.assert_array_equal(p['w'],original)
        for _,q,meta in models:
            self.assertLess(meta['chain_replay_max_abs'],1e-9); self.assertEqual(schedule(q)['secret_depth'],0); np.testing.assert_allclose(packed(z,q),evaluate(z,q),atol=1e-9)
        with self.assertRaisesRegex(ValueError,'ORIGINAL_CHAIN_REPLAY_MISMATCH'):list(r.repair_candidates(artifact(w,b+1),stages,t,ix,(10.,),(.5,)))
    def test_route_requires_explicit_domain(self):
        x=np.array([[1.],[2.]]); models={'a':artifact([2.],0),'b':artifact([-1.],0)}
        np.testing.assert_array_equal(r.route_predict(x,[{'family':'a'},{'family':'b'}],models),[2.,-2.])
        with self.assertRaisesRegex(ValueError,'UNKNOWN_PUBLIC_DOMAIN'):r.route_predict(x,[{'family':'a'},{'family':'c'}],models)
    def test_selection_isolation(self):
        rows=sum(r.base.deck((1,2,3),4).values(),[]); n=len(rows); fit=np.arange(n//3); screen=np.arange(n//3,2*n//3); hold=np.arange(2*n//3,n); rng=np.random.default_rng(2)
        x=rng.normal(size=(n,16,2)); s=rng.normal(size=x.shape); c=rng.normal(size=x.shape); p=artifact(rng.normal(size=32),0.); t=evaluate(x,p)+s[:,0,0]; data=dict(x=x,spectral=s,context=c,stages=np.stack([x[fit]]*len(r.LAYERS)))
        # Synthetic chain is deliberately not the source artifact; should block R15.
        a=r.select(data,t,rows,p,fit,screen,np.arange(len(fit))); data['x'][hold]=1e6; data['spectral'][hold]=-1e6;t[hold]=1e6
        b=r.select(data,t,rows,p,fit,screen,np.arange(len(fit)))
        self.assertIn('R15',a[-1]);self.assertEqual(a[3],b[3]);self.assertEqual(set(a[1]),set(b[1]))
        for f in a[1]:
            self.assertEqual(a[1][f][1],b[1][f][1]);np.testing.assert_array_equal(a[1][f][2]['w'],b[1][f][2]['w'])
        for d in a[2]:np.testing.assert_array_equal(a[2][d]['w'],b[2][d]['w'])

if __name__=='__main__':unittest.main()
