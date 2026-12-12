"""Experimental full-planner campaigns; no neural invocation or production edits."""
import argparse,json,time,subprocess,collections
from pathlib import Path
from tools import nanojev_sc14b_experiment as B
from tools.sc17k_intent import predict
JS=Path(__file__).with_name('sc17l_synthesis.js')
SPEC={'mathOnly':True,'compositionControl':False,'neuralInfluence':0.,'neuralScoring':'wait-relative'}
class Game:
 def __init__(self): self.p=subprocess.Popen(['node',str(JS)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf-8',bufsize=1)
 def call(self,op,**kw):
  self.p.stdin.write(json.dumps(dict(op=op,**kw),separators=(',',':'))+'\n');self.p.stdin.flush();line=self.p.stdout.readline();assert line, 'bridge exited';r=json.loads(line);assert r['ok'],r.get('error');return r['result']
 def close(self):self.p.stdin.close();assert self.p.wait()==0

def key(a):return ':'.join(str(a.get(k,d)) for k,d in [('k',''),('i',-1),('j',-1),('g',''),('role','')])
def decision(p,caps,mode):
 d=B.compose_forecast(p,p['keys'],caps,SPEC,None);ordinary=max(d['eligibleFinalists'],key=d['scores'].__getitem__);winner=ordinary;reason='ordinary';allowed=p.get('securityEligible');relative={int(k):v for k,v in p.get('relative',{}).items()};recon=p.get('recon',[])
 if allowed is not None:
  # Always compute ordinary dominance within the best security tier, even if an ordinary finalist survived.
  finalists=[c for c in p['deep'] if c['index'] in allowed];assert finalists
  safe=[finalists[j]['index'] for j in B.R.eligible_finalists(finalists)]
  dd=dict(d,finalists=finalists,deepMathScores=[c['score'] for c in finalists],eligibleFinalists=safe);trial=B.C.compose(dd,caps,False);values=dict(zip(trial['eligible'],trial['values']))
  winner=max(safe,key=lambda i:(values[i]+(.4*relative.get(i,0) if mode=='synthesis' else 0),-i));reason='security-relative' if winner!=ordinary else 'ordinary-security-compatible'
 elif mode=='synthesis' and recon and winner in [r['index'] for r in recon]:reason='decision-sensitive-recon'
 return winner,{'ordinary':p['keys'][ordinary],'reason':reason,'eligible':d['eligibleFinalists'],'securityEligible':allowed,'tierDominance':safe if allowed is not None else d['eligibleFinalists'],'relative':relative,'recon':recon,'security':p.get('security'),'finalists':[{'key':p['keys'][c['index']],'score':d['scores'][c['index']],'relative':relative.get(c['index']),'nomination':c.get('nomination')} for c in p['deep']]}
def run(a):
 g=Game();out=Path(a.root);out.mkdir(parents=True,exist_ok=False);s=g.call('start',seed=a.seed,scenario=a.scenario);initial=s;caps=[n['id'] for n in s['systems'] if n['owner']==0 and n['kind']=='capital'];hist=[];records=[];ticks=[];start=time.monotonic();intent=[]
 with (out/'records.jsonl').open('w') as f:
  def write(x):records.append(x);f.write(json.dumps(x,separators=(',',':'))+'\n');f.flush()
  write({'kind':'initial','state':initial});
  for t in range(a.turns):
   hist.append(g.call('view',state=s,actor=4));risks={p:predict(hist,p) for p in (1,2)};intent.append(risks)
   for actor in [(i+t)%18 for i in range(18)]:
    p=actor//6;legal=g.call('legal',state=s,actor=actor);keys=[key(x) for x in legal];detail=None
    if not p:
     if len(keys)==1:i=0
     else:
      plan=g.call('plan',state=s,actor=actor,mode=a.mode,bound=a.bound);assert plan['keys']==keys;i,detail=decision(plan,caps,a.mode)
     chosen=keys[i]
    else:
     mode=('expansion' if p==1 else 'defense') if a.scenario=='directed' else ('defense' if p==1 else 'commerce') if a.scenario=='peace' else ('defense' if t<2 else 'expansion') if p==1 else 'commerce';chosen=key(g.call('opponent',state=s,actor=actor,mode=mode,target=0 if mode=='expansion' else None))
     if a.force_break and a.scenario=='switch' and t>=2 and actor==6:
      breach=next((z for z in legal if z['k']=='break' and z.get('j')==0),None)
      if breach:chosen=key(breach)
    assert chosen in keys;res=g.call('apply',state=s,actor=actor,key=chosen);s=res['state'];rec={'kind':'action','turn':t,'actor':actor,'key':chosen,'receipt':res['receipt'],'detail':detail}
    if not p and chosen.startswith('recon:'):
     target=int(chosen.split(':')[1]);rec['economicReport']=g.call('economic',state=s,actor=p,target=target)
    write(rec)
   r=g.call('tick',state=s);s=r['state'];ticks.append(r['summary']);write({'kind':'tick','turn':t+1,'hash':r['hash'],'summary':r['summary'],'intent':risks});print(a.scenario,a.mode,'tick',t+1,'subject',r['summary']['totals'][0],flush=True)
 replay=g.call('start',seed=a.seed,scenario=a.scenario);assert replay==initial
 for x in records[1:]:
  if x['kind']=='action':r=g.call('apply',state=replay,actor=x['actor'],key=x['key']);assert r['receipt']==x['receipt'];replay=r['state']
  else:r=g.call('tick',state=replay);assert r['hash']==x['hash'];replay=r['state']
  if 'economicReport' in x:assert g.call('economic',state=replay,actor=0,target=x['economicReport']['id'])==x['economicReport']
 assert replay==s;g.close();result={'status':'PASS','config':vars(a),'ticks':ticks,'final':ticks[-1],'initialCapitals':caps,'capitalHeld':sum(s['systems'][i]['owner']==0 for i in caps),'finalState':s,'replayTransitions':len(records)-1,'intent':intent,'actions':dict(collections.Counter(x['key'].split(':')[0] for x in records if x['kind']=='action' and x['actor']//6==0)),'wallSeconds':time.monotonic()-start,'modelCalls':0};(out/'report.json').write_text(json.dumps(result,indent=2));return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--scenario',choices=['directed','switch','peace'],required=True);p.add_argument('--mode',choices=['baseline','security','synthesis'],required=True);p.add_argument('--turns',type=int,default=4);p.add_argument('--bound',type=int,default=12);p.add_argument('--force-break',action='store_true');run(p.parse_args())
