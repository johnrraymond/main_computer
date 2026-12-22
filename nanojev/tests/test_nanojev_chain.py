import unittest
import numpy as np
from tools.nanojev_chain_screen import challenge,scores,edit,N

class Chain(unittest.TestCase):
    def setUp(self):
        self.k=b'x'*32
        self.n=b'y'*16
        self.t=list(range(N))
    def vector(self,p):
        return challenge(self.k,self.n,[1,2],p)
    def test_terminal(self):
        other=self.t[:-1]+[17]
        self.assertFalse(np.array_equal(self.vector(self.t),self.vector(other)))
        self.assertTrue(np.array_equal(self.vector(self.t[:-1]),self.vector(other[:-1])))
    def test_domains(self):
        v=self.vector([])
        for key,nonce,prompt in [(self.k,self.n,[2,1]),(b'z'*32,self.n,[1,2]),(self.k,b'z'*16,[1,2])]:
            self.assertFalse(np.array_equal(v,challenge(key,nonce,prompt,[])))
    def test_paired_edit(self):
        h=np.stack([np.arange(N+1)]*2)
        x,y=edit(h,np.array([self.t]*2),63)
        self.assertEqual(x[0,64],64)
        self.assertEqual((y[0]!=self.t).sum(),1)
    def test_score(self):
        v=np.stack([self.vector(self.t[:i]) for i in range(N+1)])
        s=scores(v,-v,[1,2],self.n,self.k,self.t,np.ones(1024))
        np.testing.assert_allclose(s,1)
        with self.assertRaises(ValueError):
            scores(v[:-1],-v[:-1],[1,2],self.n,self.k,self.t,np.ones(1024))
