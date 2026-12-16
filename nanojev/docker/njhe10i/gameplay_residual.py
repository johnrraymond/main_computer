"""NJHE12A: native gameplay outcome training, reusable shared affine residual pack.
Research only. The source release, directional differences, planner, and game law are immutable.
"""
from __future__ import annotations
import argparse, hashlib, json, math, sys, threading, time, uuid
from pathlib import Path
import numpy as np
from game_smoke import ROOT, NANO, HERE, need, sha, save
import directional as D
from published_bakeoff import Sampler
from release_assets.inference import Model, load_npz
from publish_affine import verify_manifest, MODEL_SHA, ORIGINAL_SHA

SCHEMA='nanojev.he12a.gameplay-residual.v1'
OBJECTIVE='capital-first-relative-log-v1'
TRAIN=list(range(62029100,62029104)); TEST=list(range(62029120,62029122))

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def finite(a):return np.isfinite(a).all()

def fit(x,y,ridge=100.):
    """Zero intercept: paired reverse orientation cancels shared bias."""
    x=np.asarray(x,float);y=np.asarray(y,float)
    need(x.ndim==2 and y.shape==(len(x),) and len(x)>=2 and finite(x) and finite(y) and ridge>0,'FIT_SHAPE')
    scale=np.maximum(np.sqrt(np.mean(x*x,axis=0)),1e-6);z=x/scale
    w=(z.T@np.linalg.solve(z@z.T+ridge*np.eye(len(z)),y) if len(z)<z.shape[1] else np.linalg.solve(z.T@z+ridge*np.eye(z.shape[1]),z.T@y))/scale
    need(finite(w),'FIT_NONFINITE');return w

def fuse(base,delta):
    D.validate(base);delta=np.asarray(delta,float)
    need(len(base['q'])==0 and delta.shape==(base['weights'].shape[1],) and finite(delta),'AFFINE_RESIDUAL_SHAPE')
    out={k:v.copy() for k,v in base.items()};out['weights']+=delta[None,:];D.validate(out)
    # The same correction on every arm preserves both signed contrasts.
    need(np.allclose(out['weights'][1:]-out['weights'][0],base['weights'][1:]-base['weights'][0],rtol=1e-10,atol=1e-10),'CONTRAST_DRIFT')
    return out

def write_pack(folder,base,delta,binding,training):
    folder.mkdir();np.savez(folder/'residual.npz',delta=np.asarray(delta,float));np.savez(folder/'model.npz',**fuse(base,delta))
    meta=dict(schema=SCHEMA,production_admitted=False,binding=binding,training=training,objective=OBJECTIVE,shared_all_arms=True,files={k:sha(folder/k) for k in ('residual.npz','model.npz')})
    save(folder/'manifest.json',meta);return meta

def load_pack(folder,base,binding):
    meta=read(folder/'manifest.json');need(meta['schema']==SCHEMA and meta['binding']==binding and meta['shared_all_arms'] is True and meta['objective']==OBJECTIVE,'PACK_BINDING')
    need(set(meta['files'])=={'residual.npz','model.npz'} and all(sha(folder/k)==v for k,v in meta['files'].items()),'PACK_HASH')
    residual=load_npz(folder/'residual.npz');need(set(residual)=={'delta'},'RESIDUAL_KEYS')
    p=fuse(base,residual['delta']);stored=load_npz(folder/'model.npz');need(set(p)==set(stored) and all(np.array_equal(p[k],stored[k]) for k in p),'PACK_FUSION_DRIFT');return p

def load_trained_model(release,pack):
    """Public research loader: a validated pack over the exact immutable release."""
    release=Path(release);pack=Path(pack);verify_manifest(release);model=Model(release)
    binding=read(pack/'manifest.json')['binding']
    need(binding['model_sha256']==sha(release/'model.npz')==MODEL_SHA and binding['encoder_sha256']==sha(release/'source-candidate.npz')==ORIGINAL_SHA and binding['release_sha256']==sha(release/'SHA256_MANIFEST.json'),'PACK_SOURCE_MISMATCH')
    model.params=load_pack(pack,model.params,binding);return model


def metrics(s,p,caps):
    owned=[n for n in s['systems'] if n['owner']==p];pol=s['polities'][p]
    return dict(capitals=sum(s['systems'][i]['owner']==p for i in caps),territory=len(owned),population=sum(n['population'] for n in owned),fleet=sum(n['fleet'] for n in owned),technology=pol['technology'],legitimacy=pol['legitimacy'],food=sum(n['stock']['food'] for n in owned),energy=sum(n['stock']['energy'] for n in owned))

WEIGHTS=dict(territory=2.,population=2.,fleet=1.,technology=1.,legitimacy=1.,food=.5,energy=.5)
def value(s,caps):
    own=metrics(s,0,caps);others=[metrics(s,p,[]) for p in range(1,len(s['polities']))]
    # Relative log capability; declared smoke-test objective, not a proof of optimal strategy.
    v=sum(w*(math.log1p(own[k])-sum(math.log1p(o[k]) for o in others)/len(others)) for k,w in WEIGHTS.items())
    return v

def outcome(s,caps,min_caps):
    return dict(value=value(s,caps),minimum_capitals=min_caps,metrics=metrics(s,0,caps),state_sha256=digest(s))

def branch(g,G,s,actor,key,caps,scenario,horizon):
    """Native transitions, identical deterministic continuation policy for both alternatives."""
    state=s;root_turn=s['t'];low=sum(state['systems'][i]['owner']==0 for i in caps);receipts=[]
    def apply(a,k,view):
        nonlocal state,low
        need(k in view['keys'],'BRANCH_ILLEGAL');res=g.call('apply',state=state,actor=a,key=k,keys=view['keys'],scores=[float(v==k) for v in view['keys']],stateHash=view['stateHash']);state=res['state'];G.B.validate_state(state);low=min(low,sum(state['systems'][i]['owner']==0 for i in caps));receipts.append(dict(actor=a,key=k,receipt=res['receipt'],state_sha256=digest(state)))
    apply(actor,key,g.call('legal',state=state,actor=actor))
    for _ in range(horizon):
        while len(state['acted'])<len(state['actors']):
            a=(len(state['acted'])+state['t'])%len(state['actors']);view=g.call('legal',state=state,actor=a)
            k=G.key(g.call('opponent',state=state,actor=a,mode='defense',target=None)) if a<6 else G.opponent(g,state,a,scenario,state['t'],view['orders'])
            apply(a,k,view)
        res=g.call('tick',state=state);need(res['summary'].get('invariants') is True,'BRANCH_TICK');state=res['state'];G.B.validate_state(state);low=min(low,sum(state['systems'][i]['owner']==0 for i in caps));receipts.append(dict(tick=res['summary'],state_sha256=digest(state)))
    need(state['t']==root_turn+horizon,'BRANCH_HORIZON');return dict(**outcome(state,caps,low),receipts=receipts)

def target(x,y,p,base):
    # Capital preservation takes precedence over relative resources; equal outcomes carry no label.
    diff=(x['minimum_capitals']-y['minimum_capitals']);u=x['value']-y['value']
    if diff:signal=float(np.sign(diff))
    elif abs(u)<1e-9:return None
    else:signal=math.tanh(u/.15)
    desired=.5+.15*signal
    raw=2*math.atanh(float(np.clip((desired-p)/.5,-.95,.95)))
    return float(np.clip(raw-base,-2.,2.)),signal

class Capture(Sampler):
    def __init__(self,*args,surface,**kw):super().__init__(*args,**kw);self.surface=surface
    def sample_many(self,prepared,phase):
        values=super().sample_many(prepared,phase)
        self.surface.pending.extend((c,ctx,phase,v) for (c,ctx),v in zip(prepared,values));return values

class Experience:
    def __init__(self,folder,g,M,profile,model,row,args):
        self.folder=folder;self.g=g;self.M=M;self.profile=profile;self.model=model;self.row=row;self.args=args;self.pending=[];self.x=[];self.y=[];self.records=[];self.visited=0
    def start(self,s):self.caps=[n['id'] for n in s['systems'] if n['owner']==0 and n['kind']=='capital'];need(bool(self.caps),'CAPITALS')
    def review(self,state,actor,view,proposed,allowed,observe):
        pending=self.pending;self.pending=[]
        if not pending:return proposed
        need(actor<6 and all(c['actor']==actor for c,_,_,_ in pending),'SAMPLE_ACTOR_DRIFT');self.visited+=1
        # Rotate the selected sample within each decision instead of always using the first pair.
        offset=(self.args.seed+self.visited)%len(pending);pending=pending[offset:]+pending[:offset]
        for c,ctx,phase,channels in pending[:self.args.labels_per_decision]:
            xkey,ykey=view['keys'][c['xIndex']],view['keys'][c['yIndex']]
            need(xkey==c['x'] and ykey==c['y'] and xkey in allowed and ykey in allowed,'BRANCH_PAIR_AUTHORITY')
            a=branch(self.g,self.M.J.G,state,actor,xkey,self.caps,self.args.scenario,self.args.horizon);b=branch(self.g,self.M.J.G,state,actor,ykey,self.caps,self.args.scenario,self.args.horizon)
            # Effective raw plus margin as in J.evaluate's Fast-3 path.
            enabled=self.M.S.active(self.row,phase);gain=self.row.get('phaseGains',{}).get(phase,self.row['gain']);m=[]
            for w in self.profile.scales:
                contrast=[float(self.row[phase if ch=='phase' else ch])*(self.row['channelGains'].get(phase if ch=='phase' else ch,gain) if self.row.get('channelGains') else gain)*(channels[ch][w]['plus']-channels[ch][w]['neutral']) for ch in enabled]
                m.append(channels['phase'][w]['neutral']+(sum(contrast)/len(contrast) if contrast else 0.))
            label=target(a,b,c['mathProbabilityX'],float(np.mean(m)))
            rec=dict(seed=self.args.seed,turn=state['t'],actor=actor,pair=c['id'],phase=phase,root_sha256=digest(state),x=xkey,y=ykey,outcome_x=a,outcome_y=b,target=label)
            if label is not None:
                # Only phase neutral contributes to shared score correction; directional differences cancel.
                prompts=[(q,e) for q,e in self.M.N.requests(c,ctx,phase,self.profile) if e['channel']=='phase' and e['arm']=='neutral'];need(len(prompts)==2*len(self.profile.scales),'PAIR_FEATURE_COVERAGE')
                feat=np.mean([(-1 if e['reverse'] else 1)*self.model.features(q) for q,e in prompts],axis=0)
                self.x.append(feat);self.y.append(label[0]);rec['row']=len(self.y)-1
            self.records.append(rec)
            with (self.folder/'experience.jsonl').open('a',encoding='utf-8') as f:self.M.J.jsonline(f,rec)
        return proposed
    def committed(self,record,state,**kw):pass
    def finish(self):need(not self.pending,'PENDING_EXPERIENCE');return dict(sampled=len(self.records),labeled=len(self.y),counterfactual=True,live_actions_unchanged=True)

def world(M,args,folder,initial,profile,row,targets,model,worker=None,surface=None):
    backend='standalone' if worker else 'clear';factory=(lambda _,dest,*unused:Capture(dest,M.N,profile,model,backend,worker,surface=surface)) if surface else (lambda _,dest,*unused:Sampler(dest,M.N,profile,model,backend,worker))
    r=M.J.run_world(folder,folder.name,args,initial,None,None,row,targets,profile=(backend,profile.mode,profile.scales),sampler_factory=factory,selector=M.select,surface=surface)
    need(r[0]['modelCalls']>0,'NO_GAME_READOUTS');return r

def shard(folder,x,y,binding,seed,experience):
    np.savez(folder/'observations.npz',x=np.asarray(x,float).reshape(-1,2048),y=np.asarray(y,float));meta=dict(schema=SCHEMA,binding=binding,seed=seed,count=len(y),observations_sha256=sha(folder/'observations.npz'),experience_sha256=sha(experience));save(folder/'shard.json',meta);return folder/'shard.json'

def merge(paths,binding,holdout):
    xs=[];ys=[];seeds=set();receipts=[]
    for path in paths:
        m=read(path);need(m['schema']==SCHEMA and m['binding']==binding and m['seed'] not in seeds|set(holdout),'SHARD_BINDING_OR_SEED_REUSE');seeds.add(m['seed']);p=path.parent/'observations.npz';need(sha(p)==m['observations_sha256'] and sha(path.parent/'clear'/'experience.jsonl')==m['experience_sha256'],'SHARD_HASH');z=load_npz(p);x,y=z['x'],z['y'];need(x.shape==(m['count'],2048) and y.shape==(len(x),) and finite(x) and finite(y),'SHARD_SHAPE');xs.append(x);ys.append(y);receipts.append(dict(seed=m['seed'],sha256=sha(path),count=len(y)))
    need(bool(xs),'NO_SHARDS');return np.concatenate(xs),np.concatenate(ys),receipts

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--release',type=Path,default=ROOT/'releases/njhe10j2-affine-20261215/payload');p.add_argument('--reference',type=Path);p.add_argument('--train-seeds',type=int,nargs='*',default=TRAIN);p.add_argument('--test-seeds',type=int,nargs='+',default=TEST);p.add_argument('--train-turns',type=int,default=8);p.add_argument('--turns',type=int,default=6);p.add_argument('--pairs',type=int,default=2);p.add_argument('--labels-per-decision',type=int,default=1);p.add_argument('--horizon',type=int,default=2);p.add_argument('--threads',type=int,default=4);p.add_argument('--ridge',type=float,default=100.);p.add_argument('--scenario',choices=('directed','peace','switch'),default='directed');p.add_argument('--he-timeout',type=int,default=900);p.add_argument('--skip-native',action='store_true');p.add_argument('--skip-he',action='store_true');p.add_argument('--worker-only',action='store_true');p.add_argument('--shard',type=Path,action='append',default=[]);p.add_argument('--parent-pack',type=Path);a=p.parse_args(argv);a.device='cuda'
    need(1<=a.train_turns<=30 and 1<=a.turns<=30 and 1<=a.pairs<=4 and 1<=a.labels_per_decision<=4 and 1<=a.horizon<=4 and 1<=a.threads<=16 and math.isfinite(a.ridge) and a.ridge>0 and len(set(a.train_seeds+a.test_seeds))==len(a.train_seeds+a.test_seeds),'INVALID_PLAN')
    root=ROOT/'NJHE12A'/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]);root.mkdir(parents=True);path=root/'report.json';r=dict(schema=SCHEMA,status='RUNNING',production_admitted=False,plan={k:v for k,v in vars(a).items() if isinstance(v,(str,int,float,bool,list)) and k!='shard'},training=[],evaluation=[],objective_weights=WEIGHTS,limits=['native counterfactual outcomes under fixed defensive continuation for focal actors; not optimal-policy ground truth','shared affine correction leaves signed contrasts unchanged','worker hashes bind bytes, not worker honesty','ridge fit targets approximate the nonlinear multi-scale selector; gameplay determines success','research only; no production admission']);persist=lambda:save(path,r);persist();print('NJHE12A REPORT',path,flush=True)
    try:
        sys.path.insert(0,str(NANO));from tools import nanojev_sc27m_matched_games as M
        from engine_bakeoff import HEProcess
        verify_manifest(a.release);model=Model(a.release);base={k:v.copy() for k,v in model.params.items()};need(sha(a.release/'model.npz')==MODEL_SHA and sha(a.release/'source-candidate.npz')==ORIGINAL_SHA,'SOURCE_IDENTITY')
        profile,spec,width=next(t for t in M.configurations('fp16') if t[0].name=='fast-3');need(json.loads(json.dumps(M.N.asdict(profile)))==model.meta['profile'],'PROFILE_DRIFT');ref=(a.reference or M.K.latest_reference()).resolve();reference,_,_,row,donor=M.K.load_evidence(ref);targets=reference['plan']['targetsPP'];need(donor['deltaSHA256']==model.meta['donor_sha256'],'DONOR_DRIFT')
        excluded={reference['plan']['seed'],model.meta['evaluation']['seed'],model.meta['evaluation']['calibration_seed'],*range(62028700,62028900)};need(not set(a.train_seeds+a.test_seeds)&excluded,'SEED_REUSE')
        parent_delta=np.zeros(base['weights'].shape[1]);ancestor_seeds=[];parent_hash=None
        if a.parent_pack:
            parent=load_trained_model(a.release,a.parent_pack);parent_meta=read(a.parent_pack/'manifest.json');parent_delta=load_npz(a.parent_pack/'residual.npz')['delta'];model.params=parent.params;parent_hash=sha(a.parent_pack/'manifest.json');ancestor_seeds=parent_meta['training']['used_seeds'];excluded.update(ancestor_seeds);need(not set(a.train_seeds+a.test_seeds)&excluded,'PARENT_SEED_REUSE')
        prior={k:v.copy() for k,v in model.params.items()}
        binding=dict(parent_pack_sha256=parent_hash,model_sha256=MODEL_SHA,encoder_sha256=ORIGINAL_SHA,release_sha256=sha(a.release/'SHA256_MANIFEST.json'),reference_sha256=sha(ref),law=M.S.B.S.law_hashes(),math_sources=M.J.X.P.source_hashes()|M.J.X.source_hashes(),trainer_sha256=sha(Path(__file__)),runner_sources={Path(f).name:sha(Path(f)) for f in (M.__file__,M.N.__file__,M.J.__file__,HERE/'published_bakeoff.py',HERE/'directional.py',HERE/'release_assets/inference.py')},scenario=a.scenario,horizon=a.horizon,train_turns=a.train_turns,pairs=a.pairs,labels_per_decision=a.labels_per_decision,objective=OBJECTIVE,weights=WEIGHTS);binding=json.loads(json.dumps(binding));r['binding']=binding;persist();model._load_embedding()
        def initial(seed,folder):
            folder.mkdir();g=M.J.Resident()
            try:s=g.call('start',seed=seed,scenario=a.scenario)
            finally:g.close()
            save(folder/'initial.json',s);return s
        shards=list(a.shard)
        for seed in a.train_seeds:
            args=argparse.Namespace(**vars(a));args.seed=seed;args.turns=a.train_turns;folder=root/f'worker-{seed}';s=initial(seed,folder);g=M.J.Resident();surface=Experience(folder/'clear',g,M,profile,model,row,args)
            try:result=world(M,args,folder/'clear',s,profile,row,targets,model,surface=surface)
            finally:g.close()
            exp=folder/'clear'/'experience.jsonl';need(exp.is_file(),'NO_EXPERIENCE');sp=shard(folder,surface.x,surface.y,binding,seed,exp);shards.append(sp);r['training'].append(dict(seed=seed,world=result[0],shard=str(sp),labels=len(surface.y)));persist();print('NJHE12A WORKER',seed,'labels',len(surface.y),flush=True)
        if a.worker_only:need(bool(shards),'NO_WORKER_SHARDS');r['status']='WORKER_SHARDS_COMPLETE';return 0
        x,y,receipts=merge(shards,binding,set(a.test_seeds)|excluded);need(len(x)>=16,'INSUFFICIENT_LABELED_PAIRS');delta=fit(x,y,a.ridge);need(np.linalg.norm(delta)>0,'EMPTY_RESIDUAL');pack=root/'residual-pack';meta=write_pack(pack,base,parent_delta+delta,binding,dict(shards=receipts,labels=len(y),ridge=a.ridge,used_seeds=sorted(set(ancestor_seeds)|{v['seed'] for v in receipts}|set(a.test_seeds)),fit_mae=float(np.mean(abs(x@delta-y))),zero_residual_mae=float(np.mean(abs(y)))));trained=load_pack(pack,base,binding);r['pack']=dict(path=str(pack),manifest_sha256=sha(pack/'manifest.json'),**meta);persist();print('NJHE12A PACK',pack,'labels',len(y),flush=True)
        reader=None;lock=threading.Lock();deltas=[];capital_regressions=0;he_ok=None
        if not a.skip_native:reader=M.N.load(a,reference,donor,'fp32')
        for seed in a.test_seeds:
            a.seed=seed;folder=root/f'eval-{seed}';s=initial(seed,folder);caps=[n['id'] for n in s['systems'] if n['owner']==0 and n['kind']=='capital'];entry=dict(seed=seed,worlds={},comparisons={});r['evaluation'].append(entry);results={};persist()
            def record(label,result):
                results[label]=result;w=result[0];final=result[2][-1];entry['worlds'][label]=dict(w,strategic_value=value(final,caps),strategic_metrics=metrics(final,0,caps),inference_ms_per_readout=1000*w['inferenceSeconds']/w['modelCalls'],encoding_ms_per_readout=1000*w['encodingSeconds']/w['modelCalls']);persist()
            for label,params in [('baseline',base),*([('parent',prior)] if parent_hash else []),('trained',trained)]:
                model.params=params;print('NJHE12A EVAL',seed,label,flush=True);record(label,world(M,a,folder/label,s,profile,row,targets,model))
            model.params=base
            if reader is not None:
                before=reader.calls;v=M.J.run_world(folder/'native','native',a,s,reader,lock,row,targets,profile=(spec.precision,profile.mode,profile.scales),sampler_factory=lambda *v:M.N.Sampler(*v,profile,width,spec),selector=M.select);need(reader.calls-before==v[0]['modelCalls']>0,'NATIVE_ACCOUNTING');reader.assert_frozen();record('native',v)
            b,t=entry['worlds']['baseline'],entry['worlds']['trained'];entry['delta_vs_native']=t['strategic_value']-entry['worlds']['native']['strategic_value'] if 'native' in entry['worlds'] else None;deltas.append(t['strategic_value']-b['strategic_value']);capital_regressions+=int(t['capitalLossCheckpoints']>b['capitalLossCheckpoints']);entry['strategic_delta']=deltas[-1];entry['delta_vs_parent']=t['strategic_value']-entry['worlds']['parent']['strategic_value'] if parent_hash else None
            c=M.compare(results['baseline'],results['trained'],s);save(folder/'baseline-vs-trained.json',c);entry['comparisons']['baseline-vs-trained']={k:v for k,v in c.items() if k!='rows'};persist()
            if seed==a.test_seeds[0] and not a.skip_he:
                he_ok=True
                for label,params,artifact in [('baseline',base,a.release/'model.npz'),('trained',trained,pack/'model.npz')]:
                    model.params=params
                    with HEProcess(folder/(label+'-he-engine'),artifact,a.he_timeout) as worker:
                        v=world(M,a,folder/(label+'-he'),s,profile,row,targets,model,worker);audit=worker.audit(params);need(audit['readouts']==v[0]['modelCalls'],'HE_COVERAGE');v[0]['he']=audit;record(label+'-he',v);entry['worlds'][label+'-he']['crypto_ms_per_readout']=1000*sum(audit[k] for k in ('encrypt_seconds','evaluate_seconds','decrypt_seconds','packing_seconds'))/audit['readouts'];persist()
                    c=M.compare(results[label],v,s);save(folder/(label+'-he-comparison.json'),c);entry['comparisons'][label+'-he']={k:v for k,v in c.items() if k!='rows'};he_ok &= bool(c['actionDifferences']==0 and c['maxTrajectoryDistance']==0 and audit['outside_prior_numerical_tolerance']==0 and audit['raw_sign_changes']==0);persist()
                model.params=base
        r['assessment']=dict(mean_strategic_delta=float(np.mean(deltas)),wins=sum(v>1e-9 for v in deltas),ties=sum(abs(v)<=1e-9 for v in deltas),losses=sum(v<-1e-9 for v in deltas),capital_regressions=capital_regressions,he_equivalence=he_ok,native_comparison=not a.skip_native,strategic_improvement=bool(np.mean(deltas)>1e-9 and not capital_regressions),same_affine_shape=trained['weights'].shape==base['weights'].shape,scoring_coefficients=int(trained['weights'].size+trained['bias'].size),secret_depth=0,ct_ct=0);r['status']='RESIDUAL_PACK_EVALUATED_RESEARCH_ONLY';return 0
    except BaseException as e:r.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(e).__name__}: {e}');raise
    finally:persist();print('NJHE12A',r['status'],path,flush=True)

if __name__=='__main__':raise SystemExit(main())
