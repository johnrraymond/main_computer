"""GS04: closed-loop, unconditioned A/AB campaigns with matched CPU controls."""
from __future__ import annotations
import argparse, collections, hashlib, json, os, shutil, subprocess, time, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs03p6 as X
J,V,T,Q,P,A,S,D=X.J,X.V,X.T,X.Q,X.P,X.A,X.S,X.D
G,H,M,B=D.G,D.H,D.M,D.B
JS=Path(__file__).with_name('sc08b_gs04.js')
POLICIES=('exact','mobilization','random','A','AB')
SCHEMA='nanojev.gs04.closed-loop.v1'
SEED=62027001
HORIZON=4

def log(*a):print('GS04',*a,flush=True)
def rpc(state,actor,out):
    req={'state':state,'actor':actor,'horizon':HORIZON}
    p=subprocess.run(['node',str(JS),str(H.LAB)],input=json.dumps(req,allow_nan=False),capture_output=True,encoding='utf-8',cwd=H.ROOT,timeout=180)
    if p.returncode:
        A.write(out/'projection-failure.json',req);raise RuntimeError(p.stderr)
    return json.loads(p.stdout)

def fit_one(x,y,groups):
    # Identical arithmetic to P.fit_scalar; retain only the fitted transform.
    train=np.concatenate(groups);w=np.concatenate([np.full(len(j),1/len(j)) for j in groups]);w/=w.sum();mu=w@x[train];sd=np.maximum(np.sqrt(w@((x[train]-mu)**2)),1e-5);z=np.clip((x[train]-mu)/sd,-20,20);scale=max(np.sqrt(z.shape[1]),1);sw=np.sqrt(w*len(groups));u=z.astype(np.float64)/scale*sw[:,None];b=w@y[train];c=u.T@np.linalg.solve(u@u.T+np.eye(len(u)),(y[train]-b)*sw);return mu,sd,c,scale,b

def predict(x,fit):
    mu,sd,c,scale,b=fit;return np.clip((x-mu)/sd,-20,20)@c/scale+b

def fit_frozen(plan,deck,raw,native,sr,report):
    feature=sr['representations']['lora']['selectedByDev'];x=A.feature(raw,feature);y=np.array([r['target'] for r in deck]);fits={};ps=[]
    for mode in V.MODES:
        groups,removed=Q.fit_groups(deck,mode)
        if mode=='pairwise':
            rv,_=Q.fit_groups(deck,'reverse');by={deck[j[0]]['group']:j for j in rv};groups=[j+by.get(deck[j[0]]['group'],[]) for j in groups]
        A.need(len(groups)==3 and sum(map(len,groups))==28 and removed==0,'P5_COMPONENT_FIT_DRIFT')
        fits[mode]=fit_one(x,y,groups);p=predict(x,fits[mode]);A.need(np.allclose(p,P.fit_scalar(x,y,groups),atol=1e-10,rtol=1e-10),'RIDGE_PARITY_DRIFT');ps.append(V.align(deck,plan,mode,p))
    combined=V.rank_matrix(deck,*ps).mean(1);br=V.rank_matrix(deck,combined)[:,0];wide=V.align(deck,plan,'matched_scalar',native)
    ab=V.rank_matrix(deck,wide,br).mean(1);expected={d['group']:d['selected'] for d in report['decisions']}
    for (_,g),idx in V.groups(deck,'original').items():
        for name,p in [('A/wide-context',wide),('B/lora-combined',br),('AB/equal',ab)]:
            A.need(deck[idx[J.stable_top(p[idx])]]['key']==expected[g][name],'FROZEN_SELECTION_DRIFT '+g+' '+name)
    return feature,fits

def prompt_set(view,policy,cid):
    cs=view['candidates'];keys=[c['key'] for c in cs];A.need(len(keys)==len(set(keys)) and keys[0].startswith('wait:'),'LEGAL_SET_DRIFT')
    if len(cs)==1:return [],None
    A.need(all(all(f is not None for f in c['forecasts'][m]) for c in cs for m in ('one','responsive')),'INCOMPLETE_OBSERVATION_PROJECTIONS')
    wait=cs[0];rows=[];anchor=None
    if policy=='AB':anchor,_,_=Q.schedule({'id':cid,'keys':keys});ref=next(c for c in cs if c['key']==anchor)
    for i,c in enumerate(cs):
        rows.append((i,'matched_scalar',P.formulation(view,c,wait,'matched_scalar')[0]))
        if policy=='AB':
            rows.append((i,'component_probability',P.formulation(view,c,wait,'component_probability')[0]))
            rows.append((i,'trajectory',Q.trajectory_prompt(view,c,wait)[0]))
            if c['key']!=anchor:rows.append((i,'pairwise',Q.pair_prompt(view,c,ref)[0]))
    return rows,anchor

def blend_scores(view,policy,rows,anchor,features,native,feature,fits):
    n=len(view['candidates']);keys=[c['key'] for c in view['candidates']];wide=np.zeros(n);components={m:np.full(n,.5) for m in V.MODES}
    for k,(i,m,p) in enumerate(rows):
        if m=='matched_scalar':wide[i]=native[k]
        else:components[m][i]=predict(A.feature(features[k:k+1],feature),fits[m])[0]
    if policy=='A':return J.stable_scores(wide),{'wide':wide.tolist()}
    A.need(anchor in keys,'MISSING_PAIR_ANCHOR');b=np.column_stack([V.ranks(components[m]) for m in V.MODES]).mean(1);br=V.ranks(b);scores=(V.ranks(wide)+V.ranks(br))/2
    return J.stable_scores(scores),{'wide':wide.tolist(),'B':br.tolist(),'components':{m:v.tolist() for m,v in components.items()}}

class Capture:
    def __init__(self,head,identity,context,feature,fits):
        from tools import nanojev_ai15_native as N
        from tools import nanojev_qwen_c0_compressive_train as C
        self.h=head;self.N=N;self.C=C;self.context=context;self.feature=feature;self.fits=fits;self.calls=0;self.cache={}
        A.need(head.identity==identity['head'],'HEAD_IDENTITY_DRIFT');h=hashlib.sha256();torch=head.torch
        for name,t in head.model.state_dict().items():
            h.update(name.encode());h.update(str(t.dtype).encode());h.update(str(tuple(t.shape)).encode());h.update(t.detach().cpu().contiguous().reshape(-1).view(torch.uint8).numpy().tobytes())
        A.need(h.hexdigest()==identity['modelTensorSHA256'] and N.tok_signature(head.tok)==identity['tokenizer'] and str(next(head.model.parameters()).dtype)==identity['dtype'] and context==identity['context'],'LIVE_TENSOR_OR_TOKENIZER_DRIFT')
    def cost(self,rows):return len({p for _,_,p in rows}-self.cache.keys())
    def score(self,view,policy,rows,anchor):
        h=self.h;new=list(dict.fromkeys(p for _,_,p in rows if p not in self.cache));start=self.calls;xx=[];hashes=[]
        for p in new:
            self.calls+=1;v,ih=A.capture_features(h.torch,h.model,h.tok,p,h.a.device,self.context,self.N.native_ids);xx.append(v);hashes.append(ih)
        if new:
            ss=self.C.eval_heads(h.torch,h.net,np.stack(xx)[:,0],None,0.,1.,h.a.device,1)[0]
            for p,v,ih,s in zip(new,xx,hashes,ss):self.cache[p]=(v,ih,float(s))
        f=np.stack([self.cache[p][0] for _,_,p in rows]);s=np.array([self.cache[p][2] for _,_,p in rows]);scores,detail=blend_scores(view,policy,rows,anchor,f,s,self.feature,self.fits)
        return scores,detail,self.calls-start,[self.cache[p][1] for _,_,p in rows]

def control_scores(view,policy,seed,tag):
    keys=[c['key'] for c in view['candidates']]
    if policy=='exact':
        A.need(all(D.expected(c,'responsive',view['weights']) is not None for c in view['candidates']),'INCOMPLETE_EXACT_PROJECTIONS')
        return J.stable_scores([D.expected(c,'responsive',view['weights']) for c in view['candidates']])
    idx=G.C.control_index(keys,'random',seed,tag);return np.array([float(i==idx) for i in range(len(keys))])

def campaign(root,plan,policy,turns,capture,budget):
    root.mkdir(parents=True,exist_ok=True);binding=A.digest([plan,policy]);init=G.rpc({'op':'start','seed':plan['seed'],'scenario':'heldout','fixture':{}},root);M.sealed(root/'initial.json',binding,init);state=init['state'];initial=G.snapshot(state,init['summary']);history=[];actions=[];folder=root/'checkpoints';folder.mkdir(exist_ok=True)
    def consume(i,item):
        nonlocal state
        t,j=divmod(i-1,19);A.need(item['step']==i and item['previous']==A.digest(state) and item['stateDigest']==A.digest(item['state']),'CHAIN_DRIFT')
        if j==18:
            A.need(item['kind']=='tick' and item['measurement']['summary']['turn']==t+1 and item['measurement']['summary']['invariants'] and item['measurement']['summary']['metrics']['invalid']==0,'TICK_DRIFT');history.append(item['measurement'])
        else:
            a=(j+t)%18;d=item['decision'];A.need(item['kind']=='action' and d['actor']==a and d['turn']==t+1 and d['policy']==(policy if a//6==0 else ('institutional' if a//6==1 else 'mobilization')) and d['receipt']['invariants'] and d['receipt']['key']==d['selected'] and d['selected']==d['legalKeys'][int(np.argmax(d['scores']))],'DECISION_DRIFT');actions.append(d)
        state=item['state']
    files=sorted(folder.glob('step-*.json'));A.need(len(files)<=turns*19,'TARGET_BELOW_EXISTING_PROGRESS')
    for i,f in enumerate(files,1):A.need(f.name==f'step-{i:08d}.json','SEQUENCE_DRIFT');consume(i,M.sealed(f,binding))
    def save(status,reason=None):
        r={'schema':SCHEMA,'status':status,'reason':reason,'policy':policy,'spec':{'id':policy,'scenario':'heldout','seed':plan['seed'],'turns':turns,'policies':{'0':policy,'1':'institutional','2':'mobilization'}},'initial':initial,'trajectory':history,'actions':actions,'actionsComplete':len(actions),'turnsComplete':len(history),'modelCalls':sum(d['modelCalls'] for d in actions),'numericCandidateEvaluations':sum(d['numericCandidateEvaluations'] for d in actions)};A.write(root/'report.json',r);return r
    for step in range(len(files),turns*19):
        t,j=divmod(step,19);started=time.monotonic();prev=A.digest(state)
        if j==18:
            r=G.rpc({'op':'tick','state':state},root);new=r['state'];item={'kind':'tick','measurement':G.snapshot(new,r['summary'])}
        else:
            actor=(j+t)%18;pol=policy if actor//6==0 else ('institutional' if actor//6==1 else 'mobilization');tag=f't{t:02d}-a{actor:02d}';calls=0;detail={};rows=[];tokenhash=[];anchor=None
            if pol in ('A','AB','exact'):
                view=rpc(state,actor,root);keys=[c['key'] for c in view['candidates']]
                try:
                    if len(keys)==1:scores=np.array([0.])
                    elif pol=='exact':scores=control_scores(view,pol,plan['randomSeed'],tag)
                    else:
                        rows,anchor=prompt_set(view,pol,A.digest([prev,actor]));cost=capture.cost(rows)
                        if capture.calls+cost>budget:return save('BUDGET_PAUSE',f'next complete legal set requires {cost} calls')
                        scores,detail,calls,tokenhash=capture.score(view,pol,rows,anchor)
                except ValueError as e:
                    if 'INCOMPLETE_' not in str(e):raise
                    A.write(root/'blocked-projection.json',{'state':state,'actor':actor,'view':view,'error':str(e)});return save('BLOCKED_PROJECTION',str(e))
            else:
                view=G.rpc({'op':'gs-control','state':state,'actor':actor,'policy':pol},root);keys=view['rootKeys'];scores=control_scores({'candidates':[{'key':k} for k in keys]},pol,plan['randomSeed'],tag) if pol=='random' else np.array(view['scores'],float)
            scores=J.stable_scores(scores);idx=int(np.argmax(scores));r=G.rpc({'op':'apply','state':state,'actor':actor,'key':keys[idx],'keys':keys,'scores':scores.tolist(),'stateHash':view['stateHash']},root);new=r['state'];rec={'actor':actor,'turn':t+1,'policy':pol,'source':'inferred' if pol in ('A','AB') and rows else 'control','selected':keys[idx],'legalKeys':keys,'scores':scores.tolist(),'receipt':r['receipt'],'modelCalls':calls,'numericCandidateEvaluations':len(keys),'decisionSeconds':time.monotonic()-started,'selectedPlan':None,'observationHash':view['observationHash'],'anchor':anchor,'components':detail,'prompts':[list(row) for row in rows],'tokenHashes':tokenhash};item={'kind':'action','decision':rec}
        item.update(step=step+1,previous=prev,stateDigest=A.digest(new),state=new);M.sealed(folder/f'step-{step+1:08d}.json',binding,item);consume(step+1,item)
        if j==18:save('RUNNING');log('TURN',policy,t+1,'calls',sum(d['modelCalls'] for d in actions),'seat0',history[-1]['summary']['totals'][0])
    return save('COMPLETE')

def summarize(root,plan,reports,turns,calls):
    rows=[]
    for r in reports:
        if r['trajectory']:
            done=[a for a in r['actions'] if a['turn']<=r['turnsComplete']];v=G.local_vector(dict(r,actions=done),0);actions=[a for a in done if a['actor']//6==0];v['minCapitalCount']=min(s['local'][0]['capitalCount'] for s in [r['initial'],*r['trajectory']]);v['ordersByRole']={role:dict(collections.Counter(a['receipt']['order']['k'] for a in actions if a['actor']%6==i)) for i,role in enumerate(D.ROLES)};v['worldMetrics']=r['trajectory'][-1]['summary']['metrics']
        else:v=None
        rows.append({'policy':r['policy'],'status':r['status'],'reason':r['reason'],'turnsComplete':r['turnsComplete'],'actionsComplete':r['actionsComplete'],'modelCalls':r['modelCalls'],'finalCompletedTurn':v})
    status='COMPLETE' if len(rows)==len(POLICIES) and all(x['status']=='COMPLETE' for x in rows) else 'PARTIAL'
    A.write(root/'summary-report.json',{'schema':SCHEMA,'status':status,'qualification':'CLOSED_LOOP_PILOT_NOT_SUPERIORITY_OR_PRODUCTION_ADMISSION','planHash':A.digest(plan),'targetTurns':turns,'newCallsThisInvocation':calls,'worlds':rows,'limitations':['Single fresh seed, same focal seat and two fixed opponents; no role rotation or long-term generalization.','All decisions conditional on two observation hypotheses and responsive continuation, not true-state future labels.','A and AB frozen numerical policies; no affixes. Exact control uses matched responsive scalar. No extra training.','Partial turns excluded from final metrics; modelCalls count committed decisions, invocation calls count attempted inference.']});log(status,root/'summary-report.json')

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--turns',type=int,default=2);p.add_argument('--max-new-calls',type=int,default=400);p.add_argument('--stage',choices=('cpu','run'),default='run');a=p.parse_args(argv)
    A.need(1<=a.turns<=15 and 1<=a.max_new_calls<=4000,'INVALID_BUDGET');root=a.root.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];A.need(all(root!=s and root not in s.parents and s not in root.parents for s in src),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*src,root):st.enter_context(H.lock(s))
        try:
            pp,deck,sr,gp,_,report=X.validate(*src);features,native=T.read_cache(src[0],pp,deck);feature,fits=fit_frozen(pp,deck,features['lora'],native,sr,report);del features,native
            identity=A.read(src[0]/'capture-identity.json');plan={'schema':SCHEMA,'seed':SEED,'randomSeed':SEED+1,'horizon':HORIZON,'policies':list(POLICIES),'priorPlan':A.digest(pp),'priorReportSHA':A.sha(src[0]/'full-report.json'),'captureIdentity':identity,'feature':feature,'sources':{**pp['sources'],'GS04':A.sha(__file__),'GS04-js':A.sha(JS)}};A.seal(root/'plan.json',plan);log('FROZEN_P5_PARITY_PASS')
            reports=[]
            for pol in POLICIES[:3]:reports.append(campaign(root/'worlds'/pol,plan,pol,a.turns,None,0));summarize(root,plan,reports,a.turns,0)
            if a.stage=='cpu':return 0
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';A.need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE');ctx,_=B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                A.need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');capture=Capture(head,identity,pp['context'],feature,fits)
                for pol in POLICIES[3:]:
                    reports.append(campaign(root/'worlds'/pol,plan,pol,a.turns,capture,a.max_new_calls));summarize(root,plan,reports,a.turns,capture.calls)
            return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
