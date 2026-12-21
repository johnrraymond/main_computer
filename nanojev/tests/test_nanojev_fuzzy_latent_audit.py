import unittest
import numpy as np
from tools import nanojev_fuzzy_latent_audit as F

class FuzzyTests(unittest.TestCase):
    def test_every_coordinate_and_sparse_linear_update(self):
        g=F.Geometry(17,5,b"x"*32)
        base=np.arange(51,dtype=np.float32).reshape(3,17)/7
        obs=g.project(base)
        for j in range(17):
            changed=base.copy();changed[1,j]+=.01
            d=float(changed[1,j])-float(base[1,j])
            fast=g.update(obs,np.array([1]),np.array([j]),np.array([d]))
            np.testing.assert_allclose(fast,g.project(changed),rtol=1e-12,atol=1e-12)
            self.assertGreater(F.metrics(fast,obs)["max"],0)
        self.assertEqual(g.project(base).shape,(3,2,5))

    def test_collision_updates_and_bit_controls(self):
        x=np.array([[1.,-2.,3.,4.]],np.float32)
        g=F.Geometry(4,1,b"y"*32)
        st,co,d=F.realized_fault(x,np.array([0,1,3]),np.array([1,-1,1]),.001)
        changed=x.copy();changed[st,co]=(x[st,co].astype(np.float64)+d).astype(np.float32)
        np.testing.assert_allclose(g.update(g.project(x),st,co,d),g.project(changed),atol=1e-12)
        for bit in (0,10,20):
            st,co,d=F.realized_fault(x,np.array([1]),np.array([1]),0.,bit)
            new=np.float32(float(x[0,1])+d[0])
            self.assertEqual(int(new.view(np.uint32)^x[0,1].view(np.uint32)),1<<bit)

    def test_frozen_envelope_and_dispatch(self):
        limits=F.envelope([{"max":2e-6,"rms":1e-6},{"max":3e-6,"rms":1.5e-6}],2,1e-7)
        self.assertEqual(limits,{"max":6e-6,"rms":3e-6})
        self.assertTrue(F.score(np.ones(8)+1e-6,np.ones(8),limits)["accepted"])
        self.assertFalse(F.score(np.ones(8)+1e-4,np.ones(8),limits)["accepted"])
        self.assertEqual(limits,{"max":6e-6,"rms":3e-6})

    def test_actual_wire_frame_and_binding(self):
        x=np.zeros((2,2,4),np.float64)
        c=b"commit";q=F.challenge(c,b"k"*32,4)
        frame=F.pack(c,q,x)
        np.testing.assert_array_equal(F.unpack(c,q,frame,2,4),x)
        for bad in (frame+b"x",frame[:-1]):
            with self.assertRaises(ValueError):F.unpack(c,q,bad,2,4)
        with self.assertRaises(ValueError):F.unpack(b"altered",q,frame,2,4)
        with self.assertRaises(ValueError):F.unpack(c,F.challenge(c,b"z"*32,4),frame,2,4)
        x[0,0,0]=np.nan
        with self.assertRaises(ValueError):F.unpack(c,q,F.pack(c,q,x),2,4)

    def test_fault_design_and_holdout(self):
        a=list(F.fault_specs((3,16),[1,4],[.001],3,np.random.default_rng(7)))
        self.assertEqual(len(a),18)
        for count,amp,rep,ix,sign,bit in a:self.assertEqual(len(set(ix)),count)
        self.assertFalse(set(F.CALIBRATION)&set(F.HOLDOUT))

if __name__=="__main__":unittest.main()
