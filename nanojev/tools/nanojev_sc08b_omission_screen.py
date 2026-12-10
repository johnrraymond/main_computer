"""Targeted one-slot nomination trial. Existing runway and 75/25 scores only."""
from __future__ import annotations
import numpy as np
from tools import nanojev_sc08b_screening as N
Q=N.Q
METHODS=('v3','uncovered-runway','aligned-sustained')

def nominate(keys,selection,local,f,method):
    old=list(selection['indices']); out=old[:]
    Q.need(method in METHODS,'UNKNOWN_METHOD')
    if method=='v3':return out
    slot=next((j for j,i in enumerate(old) if i and selection['reason'][str(i)]=='sustained-capabilities' and not N.conditional(keys[i])),None)
    if slot is None:return out
    comp=.75*np.asarray(f['utility'])+.25*np.mean([f[k] for k in Q.FEATURES],axis=0)
    available=[i for i in range(1,len(keys)) if i not in old and not N.conditional(keys[i])]
    if not available:return out
    if method=='aligned-sustained':
        i=max(available,key=lambda i:(comp[i],-i))
        if comp[i]>comp[out[slot]]+N.EPS:out[slot]=i
    else:
        rv=np.array([np.min(np.mean(h,axis=1),axis=0) for h in local]); covered=rv[old].max(axis=0)
        # Only nominate a currently unaddressed, improvable local bottleneck.
        # Preserve every other nomination, including the conditional opportunity.
        for j in sorted(range(rv.shape[1]),key=lambda j:(rv[0,j],j)):
            if covered[j]>rv[0,j]+N.EPS:continue
            possible=[i for i in available if rv[i,j]>rv[0,j]+N.EPS]
            if possible:
                out[slot]=max(possible,key=lambda i:(rv[i,j],comp[i],-i));break
    Q.need(len(out)==len(old) and 0 in out and len(set(out))==len(out),'BUDGET_DRIFT')
    Q.need(all(i in out for i in old if N.conditional(keys[i])),'CONDITIONAL_DRIFT')
    return out
