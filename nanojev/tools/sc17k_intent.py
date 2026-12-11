def features(hist,p):
 v=hist[-1]; t=v['t']; nodes=v['systems']; n=[x for x in nodes if x['owner']==p]; own=[x for x in nodes if x['owner']==0];
 border={l['a'] for l in v['links'] if nodes[l['b']]['owner']==0}|{l['b'] for l in v['links'] if nodes[l['a']]['owner']==0}
 bn=[x for x in n if x['id'] in border]; known=[x for x in bn if x['verified'] and x['fleet'] is not None];
 pair=lambda a,b:':'.join(map(str,sorted((a,b))))
 def pact(w,a,b):return w['pacts'].get(pair(a,b),0)>w['t']
 def offers(w,a,b=None):return sum(z['from']==a and z['until']>w['t'] and (b is None or k==pair(a,b)) for k,z in w['offers'].items())
 def cap(w):return sum(x['capacity'] for x in w['systems'] if x['owner']==p)
 def territory(w):return sum(x['owner']==p for x in w['systems'])
 capf=[t,len(n),sum(x['capacity'] for x in n),len(bn),len(known),max([x['fleet'] for x in known],default=0),sum(x['fleet'] for x in known),sum(t-x['observedAt'] for x in known),sum(x['fleet'] for x in own),sum(x['fleet'] for x in own if x['kind']=='capital'),int(pact(v,0,p)),sum(pact(v,p,q) for q in range(3) if q!=p)]
 prev=hist[-2] if len(hist)>1 else v
 # Changes in public ownership and diplomacy, and directly reported fleet changes. A blockade is not evidence of a particular perpetrator.
 gains=lambda w,z:sum(a['owner']==p and b['owner']!=p for a,b in zip(w['systems'],z['systems']))
 loss=lambda w,z:sum(a['owner']!=p and b['owner']==p for a,b in zip(w['systems'],z['systems']))
 fresh=[]
 for a,b in zip(v['systems'],prev['systems']):
  if a['owner']==p==b['owner'] and a['verified'] and b['verified'] and a['observedAt'] is not None and b['observedAt'] is not None and a['observedAt']>b['observedAt']:fresh.append(a['fleet']-b['fleet'])
 beh=[offers(v,p),offers(v,p,0),sum(offers(w,p)>0 for w in hist),sum(offers(w,p,0)>0 for w in hist),sum(pact(w,0,p) for w in hist),sum(gains(w,z) for z,w in zip(hist,hist[1:])),sum(loss(w,z) for z,w in zip(hist,hist[1:])),gains(v,prev),loss(v,prev),cap(v)-cap(hist[0]),sum(x['blockaded'] for x in n),sum(x['blockaded'] for x in own),sum(x['observedAt'] is not None and not x['verified'] for x in n),sum(any(x['owner']==p and x['observedAt'] is not None and not x['verified'] for x in w['systems']) for w in hist),len(fresh),sum(fresh),sum(x>0 for x in fresh),sum(x<0 for x in fresh)]
 return capf,capf+beh


import json, math
from pathlib import Path
params=json.loads(Path(__file__).with_name('sc17k_intent_parameters.json').read_text())['behavior']
def predict(history,p):
    x=features(history,p)[1]
    def logits(m):
        z=[(a-b)/c for a,b,c in zip(x,m['mean'],m['scale'])]
        assert len(z)==len(x)==len(m['mean'])
        return [sum(a*b for a,b in zip(w,z))+b for w,b in zip(m['coef'],m['intercept'])]
    a=logits(params['intent']); e=[math.exp(y-max(a)) for y in a]; probs=dict(zip(params['intent']['classes'],[y/sum(e) for y in e])); z=logits(params['risk'])[0];risk=1/(1+math.exp(-max(-700,min(700,z))))
    return {'intent':probs,'directRisk':risk,'scope':'frozen SC17J; advisory only; turn-start history'}
