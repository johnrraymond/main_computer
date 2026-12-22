import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from tools import nanojev_signed_completion as C

class Receipts(unittest.TestCase):
    def setUp(self):
        self.g,self.m=[Ed25519PrivateKey.generate() for _ in range(2)]
        self.keys=(self.g.public_key(),self.m.public_key())
        self.r=C.issue(bytes(32),[12,42],3)
        self.ids=(1,2,3)
        self.p=self.packet(self.ids)
    def packet(self,t):
        msg=self.r.message(t)
        return C.pack_ids(t,3)+self.g.sign(b'G'+msg)+self.m.sign(b'M'+msg)
    def test_once(self):
        q=C.Pending(self.r,*self.keys)
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(list(pool.map(q.accept,[self.p]*32)).count(self.ids),1)
    def test_context(self):
        for change in [dict(nonce=b'x'*32),dict(model=b'x'*32),dict(prompt=(42,12)),dict(budget=2)]:
            self.assertIsNone(C.Pending(replace(self.r,**change),*self.keys).accept(self.p))
    def test_keys(self):
        with self.assertRaises(ValueError):C.Pending(self.r,*[self.keys[0]]*2)
        self.assertIsNone(C.Pending(self.r,*self.keys[::-1]).accept(self.p))
    def test_bytes(self):
        q=C.Pending(self.r,*self.keys)
        for j in range(len(self.p)):
            b=bytearray(self.p)
            b[j]^=1
            self.assertIsNone(q.accept(bytes(b)))
        for p in (b'',self.p[:-1],self.p+b'forged text',self.p[:-64]):
            self.assertIsNone(q.accept(p))
        self.assertEqual(q.accept(self.p),self.ids)
    def test_stopping(self):
        for t in [(),(1,),(-1,2,3),(1,2,C.VOCAB),(C.EOS[0],1,2),(True,2,3),(1,2,3,4)]:
            with self.assertRaises(ValueError): self.r.message(t)
        t=(1,C.EOS[0])
        self.assertEqual(C.Pending(self.r,*self.keys).accept(self.packet(t)),t)
