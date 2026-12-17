"""Standalone token-ID affine pilot; requires NumPy, not GGUF or donor weights."""
import argparse
import json
import numpy as np

class Affine:
    def __init__(self,path):
        with np.load(path,allow_pickle=False) as p:
            self.embedding=p['embedding'];self.operator=p['operator'];self.head=p['head'];self.bias=p['bias']
        v,r=self.embedding.shape
        if self.operator.shape!=(r,r) or self.head.shape!=(v,r) or self.bias.shape!=(v,): raise ValueError('ARTIFACT_SHAPE')
    def logits(self,token):
        if not 0<=token<len(self.embedding): raise ValueError('TOKEN_ID_OUT_OF_RANGE')
        return self.head@(self.embedding[token]@self.operator)+self.bias
    def next_token(self,token): return int(np.argmax(self.logits(token)))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('artifact');p.add_argument('--token',type=int,required=True);p.add_argument('--steps',type=int,default=8);a=p.parse_args()
    if a.steps<1: p.error('steps must be positive')
    m=Affine(a.artifact);ids=[a.token]
    for _ in range(a.steps): ids.append(m.next_token(ids[-1]))
    print(json.dumps(dict(scope='restricted affine token-ID diagnostic; not Qwen generation',token_ids=ids)))
