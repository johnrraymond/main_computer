import unittest
import numpy as np
from tools.nanojev_pair_consistency import residual, screen, replace_position

class PairTests(unittest.TestCase):
    def setUp(self):
        self.a=np.eye(4)
        self.b=-self.a
        self.w=np.ones(4)

    def test_equal_norm(self):
        np.testing.assert_array_equal(residual(self.a,self.b,self.w),np.zeros(4))

    def test_one_common_shift(self):
        c=self.a.copy()
        c[1:]=0
        np.testing.assert_array_equal(residual(self.a+c,self.b+c,self.w),[1,0,0,0])

    def test_bad(self):
        for x in [self.a[:1],self.a*np.nan]:
            with self.assertRaises(ValueError):residual(x,self.b,self.w)

    def test_edit(self):
        a,b,k=replace_position(self.a,self.b,[1,1,2,3],0)
        self.assertEqual(k,2)
        self.assertTrue(np.array_equal(a[0],self.a[2]))
        self.assertTrue(np.array_equal(b[0],self.b[2]))

    def test_permutation_invariance(self):
        def check(a,b):
            return screen(a,b,self.w,np.eye(4),0,.1,.000001)
        self.assertEqual(check(self.a,self.b),check(self.a[::-1],self.b[::-1]))

    def test_position_swap(self):
        from tools.nanojev_pair_consistency import position_score
        before=position_score(self.a,self.b,np.eye(4))
        after=position_score(self.a[::-1],self.b[::-1],np.eye(4))
        self.assertTrue((before==1).all() and (after==0).all())
