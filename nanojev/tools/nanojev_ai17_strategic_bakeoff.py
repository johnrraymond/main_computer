"""Space Captain strategic decision qualification. Shadow only, no authority writes.
Default CPU; deterministic, resumable per-prompt observations and per-arm checkpoints.
Synthetic outcome projections are NOT live game trajectory measurements.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, math, os, random, statistics, time
from pathlib import Path
from types import SimpleNamespace
import urllib.request
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
SCHEMA='nanojev.ai17.strategic-bakeoff.v1'
FAMILIES={
 'engagement':('Choose an encounter posture',('continue engagement','disengage','hold defensive position'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'boarding':('Resolve a deployed boarding commitment',('maintain commitment','recall personnel','abandon personnel'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'navigation':('Select a strategic destination',('travel to contested system','travel to supply port','travel to safe rally point'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'negotiation':('Respond to a proposed exchange',('accept terms','counteroffer','refuse and preserve autonomy'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'cooperation':('Choose a response to a possible ally',('join cooperative operation','request limited commitment','remain independent'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'evidence':('Act under uncertain intelligence',('act on report','seek independent corroboration','defer action'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'opportunity':('Choose a campaign opportunity',('seize opportunity now','reserve capacity for later','support allied opportunity'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'resources':('Choose a resource commitment',('allocate to mission','allocate to repair and protection','retain reserve'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'commitment':('Respond to an outstanding promise',('honor existing commitment','renegotiate commitment','accept consequences of breach'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
 'goal':('Select the next strategic objective',('pursue primary goal','protect threatened ally','consolidate current position'),('mission progress','ship survival','crew survival','resource reserve','future cooperation')),
}
# Bounded explicit preferences: not a universal optimality claim. 2 worlds per
# action, five independent outcome components, probability and risk rule.
LABELS='ABC'; SPLITS=('train','dev','test')

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def file_sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(v,sort_keys=True,allow_nan=False),encoding='utf-8');os.replace(tmp,p)
def log(*x):print('AI17',*x,flush=True)
def checked(p,key,fn):
 if p.exists():
  v=read(p)
  if v['key']!=key or v['sha']!=digest(v['data']):raise ValueError('CACHE_DRIFT:'+str(p))
  return v['data']
 v=fn();write(p,{'key':key,'sha':digest(v),'data':v});return v

def probability(c):
 p=c['belief']/100; good,bad=c.get('likelihoods',[100,100]);return p*good/(p*good+(1-p)*bad)

def utilities(c):
 """Teacher only: explicit expected or worst-case weighted projected outcomes."""
 x=np.array(c['outcomes'],dtype=float);w=np.array(c['weights'],dtype=float)
 u=x@w/w.sum();p=probability(c)
 return (p*u[:,0]+(1-p)*u[:,1] if c['rule']=='expected' else u.min(axis=1)).tolist()
def target(c):return int(np.argmax(utilities(c)))
def prompt(c):
 title,names,axes=FAMILIES[c['family']];order=c['order']; w=c['weights']; p=c['belief']
 if c['surface']==0:
  s=f'Space Captain strategic decision: {title}. Captain objective weights ({", ".join(axes)}) = {w}. Probability of favorable external response = {p} percent. Decision rule: {c["rule"]}. Each option lists projected outcomes for favorable and unfavorable response, in the same metric order; larger is better. Choose the legal option maximizing weighted expected outcome for expected, or weighted worst outcome for worst-case.'
  for i,name in enumerate(order):s+=f'\n{LABELS[i]}: {names[name]}; favorable {c["outcomes"][i][0]}; unfavorable {c["outcomes"][i][1]}.'
 elif c['surface']==1:
  s=f'Captain decision briefing — {title}. Compare alternatives using the stated objective only. Weights: '+', '.join(f'{a}={b}' for a,b in zip(axes,w))+f'. Favorable world probability {p}/100; unfavorable is the complement. Criterion {c["rule"]}: maximize the probability-weighted weighted payoff if expected; otherwise maximize the lesser weighted payoff.'
  for i,name in enumerate(order):s+=f'\nOption {LABELS[i]} ({names[name]}): '+ '; '.join(f'{a} favorable={x}, unfavorable={y}' for a,x,y in zip(axes,*c['outcomes'][i]))
 else:
  # Held-out surface: column order and explicit unfavorable-first presentation.
  s=f'Orders assessment / {title}. The bad external response has chance {100-p}%. The other response has chance {p}%. Use {c["rule"]} utility: probability-weighted mean across worlds for expected, or minimum world utility for worst-case. Captain priorities: '+ '; '.join(f'{axes[j]} weight {w[j]}' for j in reversed(range(5)))+'. All listed alternatives are legal.'
  for i,name in enumerate(order):s+=f'\n{LABELS[i]} {names[name]}: '+ '; '.join(f'{axes[j]} bad {c["outcomes"][i][1][j]}, good {c["outcomes"][i][0][j]}' for j in reversed(range(5)))
 if c['family']=='evidence':
  g,b=c['likelihoods'];s+=f'\nThe stated probability is PRIOR to an observed report. That report has likelihood {g}% if the response is favorable and {b}% otherwise. Update by Bayes before applying the criterion.'
 if c['family']=='boarding':s+='\nBoarders are deployed and transporter contact is valid. Recall takes 24 seconds; abandonment takes 12 seconds and loses the committed crew. Direct withdrawal is unavailable until the commitment resolves.'
 return s+'\nRespond with exactly A, B, or C.'

def deck(seed,groups):
 """Independent parameter families and paired interventions, two presentations.
 All choices are legal abstract strategic intentions; boarding starts deployed.
 No fabricated physical simulation, and no outcome labels in prompts.
 """
 rng=random.Random(seed);out={s:[] for s in SPLITS};used=set()
 for split,n in zip(SPLITS,groups):
  for family in FAMILIES:
   for g in range(n):
    # Half the groups vary objective, half belief. Balance reversal and stable
    # pairs by rejection; no fixed-label or belief-only shortcut.
    want_flip=g%2==0; change='belief' if g%4<2 else 'jacket'
    for attempt in range(10000):
     outcomes=[[[rng.randrange(0,101) for _ in range(5)] for _ in range(2)] for _ in range(3)]
     if family=='boarding':
      # Abandonment cannot recover deployed crew; recall has recovery
      # opportunity. Values are hypothetical normalized future scores.
      outcomes[2][0][2]=outcomes[2][1][2]=0
      outcomes[1][0][2]=rng.randrange(65,101);outcomes[1][1][2]=rng.randrange(0,65)
     w=[rng.randrange(1,10) for _ in range(5)];p=rng.randrange(15,86)
     rule='expected' if change=='belief' or g%3 else 'worst-case'
     w2=[rng.randrange(1,10) for _ in range(5)] if change=='jacket' else w
     p2=(100-p if p!=50 else 75) if change=='belief' else p
     if (w,p)==(w2,p2):continue
     likelihoods=[rng.randrange(15,86),rng.randrange(15,86)] if family=='evidence' else [100,100]
     a=dict(outcomes=outcomes,weights=w,belief=p,rule=rule,likelihoods=likelihoods);b=dict(outcomes=outcomes,weights=w2,belief=p2,rule=rule,likelihoods=likelihoods)
     margins=[sorted(utilities(z))[-1]-sorted(utilities(z))[-2] for z in (a,b)]
     if min(margins)<1.5 or (target(a)!=target(b))!=want_flip:continue
     sig=digest(outcomes)
     if sig in used:continue
     used.add(sig);break
    else:raise RuntimeError('DECK_BALANCE_EXHAUSTED')
    group=f'{split}-{family}-{g:04d}'
    for t,base in enumerate((a,b)):
     order=list(range(3));rng.shuffle(order)
     for v in range(2):
      perm=order if v==0 else order[1:]+order[:1]
      c=dict(base, family=family,group=group,intervention=change,variant=t,orientation=v,order=list(perm),outcomes=[outcomes[j] for j in perm],surface=(2 if split=='test' else v),id=f'{group}-{t}-{v}',source='synthetic-projections-v1')
      c['prompt']=prompt(c);out[split].append(c)
 return out

def raw(c):
 w=np.array(c['weights'],np.float32)/10; p=c['belief']/100
 return np.array([np.concatenate((w,[p,float(c['rule']=='worst-case'),*[v/100 for v in c.get('likelihoods',[100,100])]],np.array(z).reshape(-1)/100)) for z in c['outcomes']],dtype=np.float32)

def summary(cases,rows,deadline=5000):
 def one(indices):
  hits=[];reg=[];times=[];invalid=0;canonical={};pair=collections.defaultdict(list)
  for i in indices:
   c=cases[i];r=rows[i];u=utilities(c);k=r['choice'];ok=type(k) is int and 0<=k<3
   correct=ok and k==target(c);hits.append(correct);invalid+=not ok
   reg.append((max(u)-u[k]) if ok else 100.);times.append(r['ms']);canonical[c['group'],c['variant'],c['orientation']]=c['order'][k] if ok else None;pair[c['group']].append(bool(correct))
  keys={(g,t) for g,t,o in canonical};invariance=[canonical.get((g,t,0)) is not None and canonical.get((g,t,0))==canonical.get((g,t,1)) for g,t in keys]
  return dict(n=len(indices),accuracy=sum(hits)/len(hits),correct=sum(hits),invalid=invalid,mean_regret=float(np.mean(reg)),p50_ms=float(np.percentile(times,50)),p95_ms=float(np.percentile(times,95)),p99_ms=float(np.percentile(times,99)),max_ms=max(times),deadline_misses=sum(t>deadline for t in times),orientation_consistency=sum(invariance)/len(invariance),counterfactual_group_exact=sum(all(v) and len(v)==4 for v in pair.values())/len(pair),groups=len(pair))
 return {'ALL':one(range(len(cases))),**{f:one([i for i,c in enumerate(cases) if c['family']==f]) for f in FAMILIES if any(c['family']==f for c in cases)}}

def exact_control(c):return target(c)
def infer_timed(fn):
 t=time.perf_counter();v=fn();return v,(time.perf_counter()-t)*1000

def paired_ci(cases,rows,reference,seed):
 groups=collections.defaultdict(list)
 for c,r,b in zip(cases,rows,reference):groups[c['group']].append(int(r['choice']==target(c))-int(b['choice']==target(c)))
 v=np.asarray([np.mean(x) for x in groups.values()]);rng=np.random.default_rng(seed);samples=v[rng.integers(0,len(v),size=(2000,len(v)))].mean(1)
 return {'delta':float(v.mean()),'ci95':[float(x) for x in np.percentile(samples,[2.5,97.5])],'groups':len(v)}

def gate(m,deadline):
 r=m['ALL'];return r['accuracy']>=.90 and r['orientation_consistency']>=.90 and r['counterfactual_group_exact']>=.70 and r['invalid']==0 and r['p95_ms']<=deadline and min(x['accuracy'] for k,x in m.items() if k!='ALL')>=.80

def train_head(name,train,dev,tx,dx,run,a):
 import torch
 from torch import nn
 torch.manual_seed(a.seed);torch.set_num_threads(a.threads)
 X=torch.tensor(tx,dtype=torch.float32);D=torch.tensor(dx,dtype=torch.float32)
 Y=torch.tensor([target(c) for c in train]);Z=torch.tensor([target(c) for c in dev]);width=X.shape[-1]
 # A shared action scorer for structured and hybrid, global 3-choice reader
 # for text-only. Same shared scorer sees each raw candidate independently.
 structured=X.ndim==3
 def make():return nn.Sequential(nn.Linear(width,96),nn.Tanh(),nn.Linear(96,48),nn.Tanh(),nn.Linear(48,1 if structured else 3))
 def forward(net,x):
  y=net(x);return y.squeeze(-1) if structured else y
 def prediction(net,x):return forward(net,x).argmax(-1)
 p=run/'heads'/f'{name}.pt';meta=run/'heads'/f'{name}.json';key=digest({'arm':name,'x':digest(np.asarray(tx).tolist()),'d':digest(np.asarray(dx).tolist()),'train':[c['id'] for c in train],'dev':[c['id'] for c in dev],'epochs':a.epochs,'seed':a.seed,'width':width,'targets_train':Y.tolist(),'targets_dev':Z.tolist()})
 net=make();start=time.perf_counter()
 if p.exists() and meta.exists():
  m=read(meta)
  if m['key']!=key or m['sha']!=file_sha(p):raise ValueError('HEAD_DRIFT:'+name)
  net.load_state_dict(torch.load(p,map_location='cpu',weights_only=True));return net.eval(),forward,m
 opt=torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.0001);best=None;history=[];gen=torch.Generator().manual_seed(a.seed)
 for ep in range(a.epochs):
  net.train()
  for ix in torch.randperm(len(X),generator=gen).split(64):
   opt.zero_grad();loss=nn.functional.cross_entropy(forward(net,X[ix]),Y[ix]);loss.backward();opt.step()
  net.eval()
  with torch.no_grad():
   y=prediction(net,D);acc=float((y==Z).float().mean());loss=float(nn.functional.cross_entropy(forward(net,D),Z))
  history.append({'epoch':ep+1,'accuracy':acc,'loss':loss})
  if best is None or (acc,-loss)>best[:2]:best=(acc,-loss,{k:v.detach().clone() for k,v in net.state_dict().items()},ep+1)
  if (ep+1)%10==0:log('FIT',name,ep+1,a.epochs,round(acc,4))
 net.load_state_dict(best[2]);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');torch.save(net.state_dict(),tmp);os.replace(tmp,p)
 m={'key':key,'sha':file_sha(p),'dev_accuracy':best[0],'epoch':best[3],'training_seconds':time.perf_counter()-start,'history':history};write(meta,m);return net.eval(),forward,m

def score_head(net,forward,x):
 import torch
 with torch.inference_mode():return int(forward(net,torch.as_tensor(x,dtype=torch.float32).unsqueeze(0)).argmax(-1).item())

class Qwen:
 def __init__(self,a,adapter=None):
  from tools import nanojev_ai15_native as N
  self.N=N;self.ctx=N.open_vocab(SimpleNamespace(device=a.device,threads=a.threads));self.v=self.ctx.__enter__();self.torch=self.v.torch;self.model=self.v.model;self.tok=self.v.tok;self.a=a
  self.labels=[N.tok_ids(self.tok,x) for x in LABELS]
  if any(len(x)!=1 for x in self.labels) or len({x[0] for x in self.labels})!=3:raise ValueError('LABEL_TOKENIZER_DRIFT')
  self.labels=[x[0] for x in self.labels];self.identity=dict(self.v.identity,threads=a.threads,readout='AI17 multilayer final/mean; next-token constrained A/B/C')
 def close(self):
  self.ctx.__exit__(None,None,None);self.v=None;self.model=None;self.N.release()
 def ids(self,c,entry):
  ids,bounds=self.N.chat_bounds(self.tok,c['prompt']);return self.N.A.augmented(ids,entry['ids'],entry['side'],bounds,separator=self.N.tok_ids(self.tok,'\n\n'))[0]
 def observation(self,c,entry,feature=False):
  torch=self.torch
  if self.a.device=='cuda':torch.cuda.synchronize()
  t=time.perf_counter();ids=self.ids(c,entry);x=torch.tensor([ids],device=self.a.device)
  if len(ids)>self.model.config.max_position_embeddings:raise ValueError('CONTEXT_LIMIT')
  with torch.inference_mode():
   if feature:
    decoder=self.model.get_decoder() if hasattr(self.model,'get_decoder') else self.model.model
    o=decoder(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,return_dict=True,output_hidden_states=True)
    h=o.last_hidden_state;mid=o.hidden_states[len(o.hidden_states)//2];vec=torch.cat((mid[0,-1],h[0,-1],h[0].mean(0))).float().cpu().tolist();logits=self.model.get_output_embeddings()(h[:,-1:])[0,0,self.labels]
   else:
    o=self.model(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,logits_to_keep=1);logits=o.logits[0,-1,self.labels];vec=None
   z=logits.float().cpu().tolist()
  if self.a.device=='cuda':torch.cuda.synchronize()
  return {'choice':int(np.argmax(z)),'logits':z,'feature':vec,'ms':(time.perf_counter()-t)*1000,'tokens':len(ids)}

def bank_load(a,q):
 if a.no_prefunk:return [{'ids':[],'side':0,'address':digest({'ids':[],'side':0})}]
 from tools import nanojev_ai16 as B
 p=Path(a.ai16_plan);plan=read(p);report=read(p.parent/'report.json')
 if report.get('plan_sha256')!=B.plan_sha(plan):raise ValueError('AI16_PLAN_HASH_MISMATCH')
 B.verify_plan_receipts(plan)
 bank=plan['bank'];special=set(q.tok.all_special_ids)
 if not bank or bank[0]['ids'] or any(x['address']!=B.address(x['ids'],x['side']) or special.intersection(x['ids']) or any(not 0<=i<len(q.tok) for i in x['ids']) for x in bank):raise ValueError('AI16_BANK_INVALID')
 if plan.get('source_identities',{}).get('vocabulary',{}).get('tokenizer')!=q.identity['tokenizer']:raise ValueError('AI16_BANK_TOKENIZER_MISMATCH')
 return bank

def row_cache(run,q,c,b,feature=False):
 key={'identity':q.identity,'prompt':digest(c['prompt']),'address':b['address'],'feature':feature}
 return checked(run/'observations'/c['id']/(b['address']+('-feature' if feature else '')+'.json'),key,lambda:q.observation(c,b,feature))

def prefunk_fit(x,y):
 # AI16 ridge/nearest mechanism, fitted only on training outcome matrix.
 from tools import nanojev_ai16 as B
 return B.fit_probe(x,y)
def prefunk_resolve(probe,features,seed):
 from tools import nanojev_ai16 as B
 return B.resolve_features(probe,features,seed)[0]

def clef_call(a,c,health):
 """Use the existing tactical-v6 adapter; abstract no-op controls, never dispatch.
 Requires an explicitly supplied running local /captain/evaluate endpoint.
 """
 from itertools import combinations
 p=c['prompt'];text=p.rsplit('\nRespond with exactly',1)[0];questions=[]
 for k,(i,j) in enumerate(combinations(range(3),2)):
  def item(n):return f'{FAMILIES[c["family"]][1][c["order"][n]]}: favorable {c["outcomes"][n][0]}, unfavorable {c["outcomes"][n][1]}'
  questions.append({'id':f'{c["id"]}-{k}','optionA':f'beta-c{i}','optionB':f'beta-c{j}','optionAText':item(i),'optionBText':item(j),'semanticMode':'machine-grounded-tactical-control-v1','text':'Which option better serves the stated captain objectives and decision criterion?'})
 payload={'schema':'game.captainDecisionRequest.v6','checkpoint':{'family':'tinystories-clef','checkpointId':health['checkpointId'],'sha256':health['checkpointSha256']},'semanticContext':{'mode':'compact-shared-context-v2','text':text},'execution':{'evidenceMode':'auto'},'battle':{'mode':'battle-2','trigger':'bridge-encounter','captainId':'beta','observation':{'id':'beta','positionM':[0,0],'velocityMps':[0,0],'speedMps':0,'hull':1,'subsystems':{},'simulationSeconds':0}},'tacticalControls':[{'id':f'beta-c{i}','actionType':'helm','maneuver':'coast','rangeM':None,'weapon':'hold','defense':'none','warp':'none'} for i in range(3)],'questions':questions,'diagnostics':{'clientRequestId':c['id']}}
 def call():
  req=urllib.request.Request(a.clef_url,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
  with urllib.request.urlopen(req,timeout=a.clef_timeout) as f:r=json.load(f)
  if r.get('schema')!='game.captainDecisionResponse.v6' or len(r.get('answers',[]))!=3:raise ValueError('CLEF_RESPONSE_SCHEMA')
  scores=[0.,0.,0.]
  for q,ans in zip(questions,r['answers']):
   if ans.get('choice') not in (q['optionA'],q['optionB']):raise ValueError('CLEF_INVALID_CHOICE')
   m=float(ans.get('margin',0));
   if not math.isfinite(m) or abs(m)>1:raise ValueError('CLEF_MARGIN')
   scores[int(ans['choice'][-1])]+=1+m
  return int(np.argmax(scores))
 started=time.perf_counter()
 try:k,ms=infer_timed(call);return {'choice':k,'ms':ms}
 except Exception as e:return {'choice':None,'ms':(time.perf_counter()-started)*1000,'error':str(e)}

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--device',choices=['cpu','cuda'],default='cpu');p.add_argument('--threads',type=int,default=4);p.add_argument('--seed',type=int,default=17041226);p.add_argument('--groups',type=int,nargs=3,default=[20,5,10]);p.add_argument('--epochs',type=int,default=80);p.add_argument('--grounded-groups',type=int,default=100,help='Additional training groups per family for expanded grounded arm (0 disables)');p.add_argument('--deadline-ms',type=float,default=5000);p.add_argument('--output',type=Path);p.add_argument('--ai16-plan',type=Path,default=ROOT/'runtime/reports/nanojev_ai16/cfd11cd9206243f6aad048b3b35b49fd-s1602026-b8/plan.json');p.add_argument('--no-prefunk',action='store_true');p.add_argument('--structured-only',action='store_true');p.add_argument('--plan-only',action='store_true');p.add_argument('--clef-url');p.add_argument('--clef-timeout',type=float,default=30);p.add_argument('--adapt-backbone',action='store_true');p.add_argument('--wide',action='store_true',help='Evaluate the original AI16 numerical checkpoint on candidate utility questions');a=p.parse_args(argv)
 if min(a.groups)<2 or a.threads<1 or a.epochs<1 or a.grounded_groups<0 or a.deadline_ms<=0:raise ValueError('BAD_CONFIG')
 if (a.adapt_backbone or a.wide) and a.structured_only:raise ValueError('BACKBONE_REQUIRES_QWEN')
 if a.clef_url:
  from urllib.parse import urlsplit
  u=urlsplit(a.clef_url)
  if u.scheme!='http' or u.hostname not in ('127.0.0.1','localhost') or u.path!='/captain/evaluate':raise ValueError('CLEF_LOOPBACK_ADAPTER_REQUIRED')
 config=dict(schema=SCHEMA,seed=a.seed,groups=a.groups,epochs=a.epochs,grounded_groups=a.grounded_groups,threads=a.threads,device=a.device,deadline_ms=a.deadline_ms,no_prefunk=a.no_prefunk,structured_only=a.structured_only,adapt=a.adapt_backbone,wide=a.wide,clef_url=a.clef_url,clef_timeout=a.clef_timeout,ai16_plan=str(a.ai16_plan),runner_sha=file_sha(__file__))
 run=a.output or ROOT/'runtime/reports/nanojev_ai17_strategic'/digest(config)[:16];run.mkdir(parents=True,exist_ok=True)
 # Atomic cache writes; exclusive process lock avoids concurrent writers.
 from tools.nanojev_ai17_strategic_lock import exclusive
 with exclusive(run/'writer.lock'):
  if (run/'config.json').exists() and read(run/'config.json')!=config:raise ValueError('RUN_CONFIG_DRIFT')
  write(run/'config.json',config);cases=checked(run/'deck.json',{'seed':a.seed,'groups':a.groups},lambda:deck(a.seed,a.groups));log('REPORT',run/'report.json');log('PLAN',{s:len(cases[s]) for s in SPLITS})
  if a.plan_only:return 0
  if (run/'report.json').exists() and read(run/'report.json').get('status')=='COMPLETE':
   for pth in (run/'selection-lock.json',run/'test-predictions.json'):
    z=read(pth)
    if z['sha']!=digest(z['data']):raise ValueError('COMPLETED_EVIDENCE_DRIFT:'+str(pth))
   log('COMPLETE_REUSED',run/'report.json');return 0
  return execute(a,run,cases,config) or 0


def head_inputs(cases,observations,name):
 if name.startswith('structured'):return np.array([raw(c) for c in cases])
 f=np.array([observations[c['id']]['feature'] for c in cases],np.float32)
 f=f/np.maximum(np.linalg.norm(f,axis=-1,keepdims=True),1e-8)*math.sqrt(f.shape[-1])
 if name=='text':return f
 return np.concatenate((np.array([raw(c) for c in cases]),np.repeat(f[:,None,:],3,axis=1)),axis=-1)

def rows_head(cases,obs,name,net,forward):
 rows=[]
 for c in cases:
  k,ms=infer_timed(lambda:score_head(net,forward,head_inputs([c],obs,name)[0]));rows.append({'choice':k,'ms':ms+(obs[c['id']]['ms'] if not name.startswith('structured') else 0)})
 return rows

def baseline_rows(cases,seed):
 rng=random.Random(seed);out={n:[] for n in ('random','constant','exact_teacher')}
 for c in cases:
  for name,fn in [('random',lambda:rng.randrange(3)),('constant',lambda:0),('exact_teacher',lambda:exact_control(c))]:
   k,ms=infer_timed(fn);out[name].append({'choice':k,'ms':ms})
 return out

def base_observations(run,q,cases,bank):
 result={}
 for i,c in enumerate(cases):
  result[c['id']]=row_cache(run,q,c,bank[0],True)
  if i%20==0 or i+1==len(cases):log('QWEN_FEATURE',c['id'],i+1,len(cases))
 return result

def bank_rows(run,q,cases,bank,obs):
 result={}
 for i,c in enumerate(cases):
  result[c['id']]=[obs[c['id']]]+[row_cache(run,q,c,b) for b in bank[1:]]
  if i%10==0 or i+1==len(cases):log('BANK',c['id'],i+1,len(cases),len(bank))
 return result

def fit_prefunk(a,run,q,train,dev,obs,bank):
 ids={c['group'] for c in train if int(c['group'].rsplit('-',1)[1])<min(4,a.groups[0])}
 subset=[c for c in train if c['group'] in ids];matrix=bank_rows(run,q,subset,bank,obs)
 y=[[float(v['choice']==target(c)) for v in matrix[c['id']]] for c in subset]
 x=[obs[c['id']]['feature'] for c in subset]
 probe=checked(run/'prefunk.json',{'bank':[b['address'] for b in bank],'training_ids':[c['id'] for c in subset],'features':digest(x),'outcomes':digest(y)},lambda:prefunk_fit(x,y))
 return probe

def selected_bank_rows(a,run,q,cases,obs,bank,probe,split):
 picks=prefunk_resolve(probe,[obs[c['id']]['feature'] for c in cases],a.seed)
 lock=checked(run/f'{split}-address-lock.json',{'prompts':[digest(c['prompt']) for c in cases],'probe':digest(probe),'bank':[b['address'] for b in bank]},lambda:picks)
 if lock!=picks:raise ValueError('ADDRESS_LOCK_DRIFT')
 result={m:[] for m in ('random','global','nearest','ridge')}
 for i,c in enumerate(cases):
  _,selms=infer_timed(lambda:prefunk_resolve(probe,[obs[c['id']]['feature']],a.seed))
  for m in result:
   k=lock[m][i];v=obs[c['id']] if k==0 else row_cache(run,q,c,bank[k]);extra=0 if k==0 else v['ms']
   ms=(v['ms'] if m in ('random','global') else obs[c['id']]['ms']+selms+extra)
   result[m].append({'choice':v['choice'],'ms':ms,'address':k})
  if i%20==0 or i+1==len(cases):log('PREFUNK',split,i+1,len(cases))
 return {'prefunk_'+m:r for m,r in result.items()}

def tree_sha(path):return digest({str(p.relative_to(path)).replace('\\','/'):file_sha(p) for p in sorted(path.rglob('*')) if p.is_file()})

def train_lora(a,run,q,train,dev):
 """Optional isolated rank-8 adapter, selected on DEV only. Never merge."""
 import torch
 from peft import LoraConfig,get_peft_model,get_peft_model_state_dict,set_peft_model_state_dict
 from torch.nn import functional as F
 folder=run/'lora';meta=folder/'receipt.json';base=q.model
 if meta.exists():
  m=read(meta)
  if m['base']!=q.identity or m['sha']!=tree_sha(folder/'selected'):raise ValueError('LORA_RECEIPT_DRIFT')
  return m
 torch.manual_seed(a.seed);model=get_peft_model(base,LoraConfig(r=8,lora_alpha=16,lora_dropout=0,target_modules=['q_proj','v_proj'],task_type='CAUSAL_LM',bias='none'))
 params=[(n,p) for n,p in model.named_parameters() if p.requires_grad]
 if not params or any('lora_' not in n for n,p in params):raise ValueError('LORA_BASE_NOT_FROZEN')
 opt=torch.optim.AdamW([p for n,p in params],lr=2e-4);empty={'ids':[],'side':0};rng=random.Random(a.seed)
 subset=[c for c in train if int(c['group'].rsplit('-',1)[1])<min(4,a.groups[0])]
 best=None;hist=[];started=time.perf_counter()
 def logits(c):
  ids=q.ids(c,empty);x=torch.tensor([ids],device=a.device);return model(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,logits_to_keep=1).logits[0,-1,q.labels].float()
 try:
  for epoch in range(2):
   model.train();order=list(subset);rng.shuffle(order)
   for i,c in enumerate(order):
    opt.zero_grad();loss=F.cross_entropy(logits(c)[None,:],torch.tensor([target(c)],device=a.device));loss.backward();torch.nn.utils.clip_grad_norm_([p for n,p in params],1.);opt.step()
    if i%10==0 or i+1==len(order):log('LORA_TRAIN',epoch+1,i+1,len(order),round(float(loss.detach()),5))
   model.eval();hits=0
   with torch.no_grad():
    for c in dev:hits+=int(int(logits(c).argmax())==target(c))
   acc=hits/len(dev);hist.append({'epoch':epoch+1,'dev_accuracy':acc});log('LORA_DEV',epoch+1,acc)
   if best is None or acc>best[0]:best=(acc,{k:v.detach().cpu().clone() for k,v in get_peft_model_state_dict(model).items()},epoch+1)
  set_peft_model_state_dict(model,best[1]);folder.mkdir(parents=True,exist_ok=True);model.save_pretrained(folder/'selected',safe_serialization=True)
  m={'base':q.identity,'sha':tree_sha(folder/'selected'),'dev_accuracy':best[0],'epoch':best[2],'history':hist,'training_seconds':time.perf_counter()-started,'trainable_parameters':sum(p.numel() for n,p in params),'training_ids':[c['id'] for c in subset]};write(meta,m)
  return m
 finally:q.model=model.unload();q.model.eval().requires_grad_(False)

def lora_rows(a,run,q,cases,receipt):
 from peft import PeftModel
 q.model=PeftModel.from_pretrained(q.model,run/'lora'/'selected',is_trainable=False).eval()
 original=q.identity;q.identity=dict(original,lora_sha=receipt['sha']);bank=[{'ids':[],'side':0,'address':'lora-'+receipt['sha']}]
 try:
  rows=[]
  for i,c in enumerate(cases):
   v=row_cache(run,q,c,bank[0]);rows.append({'choice':v['choice'],'ms':v['ms']})
   if i%20==0 or i+1==len(cases):log('LORA_EVAL',c['id'],i+1,len(cases))
  return rows
 finally:q.model=q.model.unload().eval().requires_grad_(False);q.identity=original


def retention(a,run,q,receipt):
 """Historical AI16 native vocabulary witnesses; not a new retention holdout."""
 from peft import PeftModel
 A=q.N.A;plan=read(a.ai16_plan);selected=[]
 for pop in ('math','game'):
  rows=sorted((c for c in plan['confirmation'] if c['population']==pop),key=lambda c:c['prompt_sha256'])
  if len(rows)<8:raise ValueError('RETENTION_DECK_INCOMPLETE')
  selected.extend(rows[::max(1,len(rows)//8)][:8])
 def collect(arm,model):
  v=q.N.Vocabulary(SimpleNamespace(device=a.device,threads=a.threads),q.torch,q.tok,model);result=[]
  for c in selected:
   key={'prompt':c['prompt_sha256'],'base':q.identity,'adapter':receipt['sha'] if arm=='lora' else None}
   pred=checked(run/'retention'/arm/(c['prompt_sha256']+'.json'),key,lambda:v.predict(A.public(c),[],0)['vocabulary']);result.append({'raw':pred,'correct':bool(A.score(c,pred,'vocabulary')['correct'])})
  return result
 before=collect('base',q.model);q.model=PeftModel.from_pretrained(q.model,run/'lora'/'selected',is_trainable=False).eval()
 try:after=collect('lora',q.model)
 finally:q.model=q.model.unload().eval().requires_grad_(False)
 result={'n':len(selected),'before_correct':sum(r['correct'] for r in before),'after_correct':sum(r['correct'] for r in after),'regressions':sum(b['correct'] and not z['correct'] for b,z in zip(before,after)),'corrections':sum(not b['correct'] and z['correct'] for b,z in zip(before,after)),'raw_matches':sum(b['raw']==z['raw'] for b,z in zip(before,after)),'historical_only':True}
 # An adapter that regresses an already correct native witness is not selected.
 result['admitted']=result['regressions']==0 and result['before_correct']>0
 write(run/'retention'/'summary.json',result);log('RETENTION',result);return result

def wide_cases(cases):
 from tools import nanojev_ai15 as A
 out=[]
 for c in cases:
  base=c['prompt'].rsplit('\nRespond with exactly',1)[0]
  for i in range(3):
   p=base+f'\nCompute the numeric weighted utility (0 to 100) of option {LABELS[i]} under the stated criterion. Return only that number.'
   out.append({'id':c['id']+'-'+LABELS[i],'population':'game','prompt':p,'prompt_sha256':A.textsha(p)})
 return out

def wide_rows(a,run,dev,test,split):
 from tools import nanojev_ai15_native as N
 from tools import nanojev_ai16 as B
 plan=read(a.ai16_plan);report=read(a.ai16_plan.parent/'report.json')
 if report.get('plan_sha256')!=B.plan_sha(plan):raise ValueError('AI16_PLAN_HASH_MISMATCH')
 B.verify_plan_receipts(plan)
 ref=plan['source_identities']['wide'];source={'survey':wide_cases(dev),'confirmation':wide_cases(test)}
 aa=SimpleNamespace(device=a.device,threads=a.threads,gamer_run=Path(ref['run']))
 with N.open_wide(aa,source) as model:
  strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
  if strip(model.identity)!=strip(ref):raise ValueError('WIDE_LINEAGE_MISMATCH')
  checked(run/'wide-identity.json',model.identity,lambda:model.identity)
  cases=source['survey' if split=='dev' else 'confirmation'];result=[]
  for i in range(0,len(cases),3):
   vals=[];ms=0
   for c in cases[i:i+3]:
    def call():
     if a.device=='cuda':model.torch.cuda.synchronize()
     t=time.perf_counter();v=model.predict(c,[],0)['wide']
     if a.device=='cuda':model.torch.cuda.synchronize()
     return {'value':float(v),'ms':(time.perf_counter()-t)*1000}
    r=checked(run/'wide'/f'{c["id"]}.json',{'identity':model.identity,'prompt':c['prompt_sha256']},call);vals.append(r['value']);ms+=r['ms']
   result.append({'choice':int(np.argmax(vals)),'ms':ms,'values':vals})
   if (i//3)%10==0 or i+3==len(cases):log('WIDE',split,i//3+1,len(cases)//3)
  return result

def execute(a,run,cases,config):
 import torch
 torch.set_num_threads(a.threads);os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
 train,dev,test=[cases[s] for s in SPLITS];obs={};nets={};training={};devrows=baseline_rows(dev,a.seed);q=None;probe=None;bank=[];lora=None;blocks={};clef_health=None
 def fit(name,training_cases=None):
  training_cases=train if training_cases is None else training_cases
  net,forward,m=train_head(name,training_cases,dev,head_inputs(training_cases,obs,name),head_inputs(dev,obs,name),run,a);nets[name]=(net,forward);training[name]=m;devrows[name]=checked(run/'dev-heads'/f'{name}.json',{'checkpoint':m['sha'],'cases':[digest(c) for c in dev]},lambda:rows_head(dev,obs,name,net,forward));log('DEV',name,summary(dev,devrows[name])['ALL'])
 fit('structured')
 if a.grounded_groups:
  extra=checked(run/'extra-grounded.json',{'seed':a.seed+501,'groups':a.grounded_groups},lambda:deck(a.seed+501,[a.grounded_groups,0,0])['train'])
  def canonical_outcomes(c):return digest([c['outcomes'][c['order'].index(i)] for i in range(3)])
  if {canonical_outcomes(c) for c in extra}&{canonical_outcomes(c) for c in train+dev+test}:raise ValueError('EXPANDED_DECK_OVERLAP')
  extra=[dict(c,id='expanded-'+c['id'],group='expanded-'+c['group']) for c in extra]
  fit('structured_expanded',train+extra)
 if a.wide:
  try:devrows['wide_native']=wide_rows(a,run,dev,test,'dev')
  except Exception as e:blocks['wide_native']=str(e);log('BLOCKED','wide_native',str(e))
 try:
  if not a.structured_only:
   try:
    q=Qwen(a);bank=bank_load(a,q);identity={'qwen':q.identity,'bank':[b['address'] for b in bank]};checked(run/'model-identity.json',identity,lambda:identity)
    obs.update(base_observations(run,q,train+dev,bank));devrows['vocabulary_constrained']=[{'choice':obs[c['id']]['choice'],'ms':obs[c['id']]['ms']} for c in dev]
    fit('text');fit('hybrid')
    if len(bank)>1:
     probe=fit_prefunk(a,run,q,train,dev,obs,bank);devrows.update(selected_bank_rows(a,run,q,dev,obs,bank,probe,'dev'))
    if a.adapt_backbone and not any(gate(summary(dev,devrows[n]),a.deadline_ms) for n in ('text','vocabulary_constrained')+tuple(n for n in devrows if n.startswith('prefunk_'))):
     try:
      lora=train_lora(a,run,q,train,dev);devrows['lora']=lora_rows(a,run,q,dev,lora);training['lora']=dict(lora,retention=retention(a,run,q,lora))
      for c in train[:3]:
       if not np.allclose(q.observation(c,bank[0],True)['logits'],obs[c['id']]['logits'],rtol=1e-5,atol=1e-5):raise ValueError('BASE_ADAPTER_UNLOAD_PARITY_FAILED')
     except Exception as e:blocks['lora']=str(e);log('BLOCKED','lora',str(e));lora=None;devrows.pop('lora',None)
   except Exception as e:
    blocks['qwen']=str(e);log('BLOCKED','qwen',str(e))
    if q:q.close();q=None
    for n in list(devrows):
     if n not in ('random','constant','exact_teacher','structured','structured_expanded','wide_native'):devrows.pop(n)
  if a.clef_url:
   try:
    with urllib.request.urlopen(a.clef_url.rsplit('/captain/evaluate',1)[0]+'/health',timeout=5) as f:h=json.load(f)
    if h.get('ok') is not True or not h.get('checkpointId') or not h.get('checkpointSha256'):raise ValueError('CLEF_HEALTH_INVALID')
    clef_health={k:h[k] for k in ('checkpointId','checkpointSha256')};checked(run/'clef-identity.json',clef_health,lambda:clef_health)
    def eval_clef(cs):
     rows=[]
     for i,c in enumerate(cs):
      rows.append(checked(run/'clef'/f'{c["id"]}.json',{'checkpoint':clef_health,'prompt':digest(c['prompt'])},lambda:clef_call(a,c,clef_health)))
      if i%20==0 or i+1==len(cs):log('CLEF',c['id'],i+1,len(cs))
     return rows
    devrows['clef_v6']=eval_clef(dev)
   except Exception as e:blocks['clef_v6']=str(e);log('BLOCKED','clef_v6',str(e));clef_health=None
  devmetrics={n:summary(dev,r,a.deadline_ms) for n,r in devrows.items()}
  if blocks:
   # Do not consume the independent deck if a requested arm is unavailable.
   write(run/'report.json',{'schema':SCHEMA,'status':'BLOCKED_PREHOLDOUT','blocked':blocks,'dev':devmetrics,'training':training});log('BLOCKED_PREHOLDOUT',blocks);return 1
  arms=[n for n in devrows if n not in ('exact_teacher','random','constant','prefunk_random') and (n!='lora' or training['lora']['retention']['admitted'])];rank=sorted(arms,key=lambda n:(not gate(devmetrics[n],a.deadline_ms),-devmetrics[n]['ALL']['accuracy'],devmetrics[n]['ALL']['mean_regret'],devmetrics[n]['ALL']['p95_ms']))
  # All compared arms, and DEV-selected candidate, are locked before TEST.
  dkey={'config':config,'deck':digest(cases),'arms':sorted(arms),'training':{n:m.get('sha') for n,m in training.items()},'retention':training.get('lora',{}).get('retention'),'bank':[b['address'] for b in bank] if q else [],'prefunk':digest(probe) if q and probe else None,'clef':clef_health}
  sealed=checked(run/'selection-lock.json',dkey,lambda:{'selected':rank[0],'dev_rank':rank,'dev_metrics':devmetrics,'blocked':blocks})
  log('SELECTION_SEALED',sealed['selected'],sealed['dev_rank'])
  # Per-cell raw model observations and all predictions sealed before scoring.
  testrows=baseline_rows(test,a.seed);testrows['structured']=rows_head(test,obs,'structured',*nets['structured'])
  if 'structured_expanded' in nets:testrows['structured_expanded']=rows_head(test,obs,'structured_expanded',*nets['structured_expanded'])
  if q:
   obs.update(base_observations(run,q,test,bank));testrows['vocabulary_constrained']=[{'choice':obs[c['id']]['choice'],'ms':obs[c['id']]['ms']} for c in test]
   for n in ('text','hybrid'):testrows[n]=rows_head(test,obs,n,*nets[n])
   if probe:testrows.update(selected_bank_rows(a,run,q,test,obs,bank,probe,'test'))
   if lora:testrows['lora']=lora_rows(a,run,q,test,lora)
  if clef_health:testrows['clef_v6']=eval_clef(test)
  if a.wide:
   # Seal model selections before sweeping the oracle; close Qwen before Wide.
   testrows=checked(run/'test-qwen-predictions.json',{'selection':digest(sealed),'ids':[c['id'] for c in test]},lambda:testrows)
   qidentity=q.identity if q else None;pre_oracle=None
   if q and probe:
    mat=bank_rows(run,q,test,bank,obs);hits=sum(any(r['choice']==target(c) for r in mat[c['id']]) for c in test);pre_oracle={'correct':hits,'n':len(test),'accuracy':hits/len(test),'not_a_deployable_selector':True}
   if q:q.close();q=None
   testrows['wide_native']=wide_rows(a,run,dev,test,'test')
  else:qidentity=q.identity if q else None;pre_oracle=None
  predictions=checked(run/'test-predictions.json',{'selection':digest(sealed),'ids':[c['id'] for c in test]},lambda:testrows)
  metrics={n:summary(test,r,a.deadline_ms) for n,r in predictions.items()};oracle=pre_oracle
  if 'wide_native' in predictions:
   for g,m in metrics['wide_native'].items():
    pairs=[(c,r) for c,r in zip(test,predictions['wide_native']) if g=='ALL' or c['family']==g];m['candidate_numeric_mae']=float(np.mean([abs(v-u) for c,r in pairs for v,u in zip(r['values'],utilities(c))]))
  if q and probe:
   mat=bank_rows(run,q,test,bank,obs);hits=sum(any(r['choice']==target(c) for r in mat[c['id']]) for c in test);oracle={'correct':hits,'n':len(test),'accuracy':hits/len(test),'not_a_deployable_selector':True}
  chosen=sealed['selected'];result={'schema':SCHEMA,'status':'PARTIAL_BLOCKED' if blocks else 'COMPLETE','qualification':'PASS_SYNTHETIC_DECISION_GATE' if gate(metrics[chosen],a.deadline_ms) else 'FAIL_SYNTHETIC_DECISION_GATE','selected_on_dev':chosen,'deadline_ms':a.deadline_ms,'counts':{s:len(cases[s]) for s in SPLITS},'training':training,'dev':sealed['dev_metrics'],'test':metrics,'bank_oracle':oracle,'paired_vs_constant':{n:paired_ci(test,r,predictions['constant'],a.seed) for n,r in predictions.items() if n not in ('constant','exact_teacher')},'blocked':blocks,'limitations':['synthetic projected outcomes, not production game trajectories','timings are sequential warmed inference; no renderer/network/queue except optional CLEF HTTP','constrained vocabulary next-token A/B/C, not free-generation accuracy','structured and text learning target explicit teacher utility; no claim of general strategic intelligence','holdout shares decision families, new parameter sets and rendering surface','no authority promotion or existing checkpoint writes'],'requested_arms':{'structured_only':a.structured_only,'prefunk':not a.no_prefunk,'wide':a.wide,'adapt_backbone':a.adapt_backbone,'clef':bool(a.clef_url)},'source':{'runner_sha256':config['runner_sha'],'qwen':qidentity,'clef':clef_health}}
  write(run/'report.json',result)
  for n,m in metrics.items():log('HEAD_COMPLETE',n,m['ALL'])
  log('BANK_ORACLE',oracle);log(result['status'],result['qualification'],chosen);return 0
 finally:
  if q:q.close()

if __name__=='__main__':raise SystemExit(main())
