"""Exploratory post-hoc orientation diagnostic on a completed NJLV22 report."""
import json,statistics,sys
from pathlib import Path

def evaluate(r):
    cal,test=([x['cases'] for x in r['rows'] if x['split']==s] for s in ('cal','test'))
    sign=1 if statistics.mean(x['honest']['mean']-x['wrong']['mean'] for x in cal)>0 else -1
    threshold=max(sign*x['wrong']['mean'] for x in cal)
    floor=min(sign*v for x in cal for v in x['honest']['trace'])
    end=min(sign*x['honest']['terminal'] for x in cal)
    def ok(z):
        return z['agree'] and z['valid_stop'] and sign*z['mean']>threshold and min(sign*v for v in z['trace'])>=floor and sign*z['terminal']>=end
    counts={k:dict(passed=sum(ok(x[k]) for x in test),
             also_honest=sum(ok(x[k]) and ok(x['honest']) for x in test)) for k in test[0]}
    return dict(exploratory=True,sign=sign,threshold=threshold,floor=floor,end=end,counts=counts)
if __name__=='__main__':
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text())),indent=2))
