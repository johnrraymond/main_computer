"""NJHE10J: isolated native Space Captain campaigns with frozen NJHE10I scorers.
No game edits, donor emulation, fitting, production admission, or live session attachment.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, statistics, subprocess, sys, time, uuid
from pathlib import Path
import numpy as np
from rewrite import encode_tokens, evaluate, packed
HERE=Path(__file__).resolve().parent
NANO=HERE.parents[1]; ROOT=NANO.parent/'runtime/reports/nanojev-he'
DEFAULT_SEED=62028800

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def save(path,obj):
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)

def need(ok,msg):
    if not ok:raise ValueError(msg)

def select_artifacts(report,ids=()):
    need(report.get('schema')=='nanojev.he10i.weight-rewrite.v1' and report.get('fixture') is False and report.get('status')=='RESEARCH_COMPLETE_GAME_UNQUALIFIED','NEED_COMPLETED_REAL_NJHE10I')
    rows=[r for r in report['candidates'] if r.get('file') and r['id'] in report['confirmation'] and r['status']=='SCREENED']
    def rank(r):return (report['confirmation'][r['id']]['swap_corrected']['accuracy'],r['id'])
    if ids:
        need(len(set(ids))==len(ids),'DUPLICATE_CANDIDATE');need(set(ids)<={r['id'] for r in rows},'UNSAVED_CANDIDATE');return [next(r for r in rows if r['id']==i) for i in ids]
    affine=[r for r in rows if r['schedule']['ct_ct']==0];qualified=[r for r in rows if report['confirmation'][r['id']]['qualified']]
    need(bool(affine) and bool(qualified),'MISSING_AFFINE_OR_QUALIFIED_ARTIFACT')
    return list({r['id']:r for r in (max(affine,key=rank),max(qualified,key=rank))}.values())

def load_artifact(folder,r):
    name=r['file'];need(Path(name).name==name and '/' not in name and '\\' not in name,'ARTIFACT_PATH');path=folder/name
    need(path.is_file() and sha(path)==r['sha256'],'ARTIFACT_HASH:'+name)
    with np.load(path,allow_pickle=False) as z:p={k:z[k] for k in z.files}
    need(set(p)=={'w','b','u','q','powers','basis','bins'},'ARTIFACT_KEYS')
    bins=int(p['bins']);basis=p['basis'];w=p['w'];u=p['u'];q=p['q'];powers=p['powers']
    need(bins in (4,8,16) and bins==r['bins'] and basis.shape==(1024,r['rank']) and w.shape==(bins*r['rank'],) and p['b'].shape==() and u.shape==(len(q),len(w)) and powers.shape==q.shape and np.all(powers==2),'ARTIFACT_SHAPE')
    need(all(np.isfinite(v).all() for v in p.values()),'ARTIFACT_NONFINITE');return p

class Embeddings:
    def __init__(self,source):
        from huggingface_hub import snapshot_download
        from transformers import AutoTokenizer
        from safetensors import safe_open
        need(source['model']=='Qwen/Qwen3-0.6B','SOURCE_MODEL')
        self.path=Path(snapshot_download(source['model'],revision=source['revision'],local_files_only=True));need(self.path.name==source['revision'],'SOURCE_REVISION')
        for field in ('checkpoint_files','tokenizer_files'):
            need(bool(source[field]),'SOURCE_HASHES_MISSING')
            for name,digest in source[field].items():
                need(Path(name).name==name and sha(self.path/name)==digest,'SOURCE_HASH:'+name)
        self.tok=AutoTokenizer.from_pretrained(str(self.path),local_files_only=True,trust_remote_code=False)
        self.weight=None
        for name in source['checkpoint_files']:
            with safe_open(str(self.path/name),framework='pt',device='cpu') as f:
                if 'model.embed_tokens.weight' in f.keys():
                    need(self.weight is None,'DUPLICATE_EMBEDDING');self.weight=f.get_tensor('model.embed_tokens.weight')
        need(self.weight is not None and self.weight.ndim==2 and self.weight.shape[1]==1024,'EMBEDDING_SHAPE')
        self.cuda_source=source['device']=='cuda'
    def encode(self,prompt,p):
        import torch
        text=self.tok.apply_chat_template([{'role':'user','content':prompt}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
        ids=self.tok.encode(text,add_special_tokens=False);need(0<len(ids)<=32768,'PROMPT_LENGTH')
        x=self.weight[torch.tensor(ids,dtype=torch.long)];x=x.half() if self.cuda_source else x.float()
        return encode_tokens(x.float().numpy(),p['basis'],int(p['bins'])).reshape(-1)

class Sampler:
    def __init__(self,root,p,encoder,N,he_pairs):
        self.root=root;self.p=p;self.encoder=encoder;self.N=N;self.he_pairs=he_pairs;self.he_rows=[];self.he_meta=[]
        self.calls=self.pairs=0;self.seconds=self.encodingSeconds=0.;self.scales=(100,);self.requests_per_pair=2
        self.profile=N.Profile('njhe10j-neutral-paired',reverse=True,scales=self.scales,channels=('phase',),mode='combined')
    def sample(self,c,ctx,phase):
        req=list(self.N.requests(c,ctx,phase,self.profile));need(len(req)==2 and [e['reverse'] for _,e in req]==[False,True] and all(e['arm']=='neutral' for _,e in req),'PROMPT_CONTRACT')
        start=time.perf_counter();x=np.stack([self.encoder.encode(q,self.p) for q,e in req]);self.encodingSeconds+=time.perf_counter()-start
        start=time.perf_counter();y=evaluate(x,self.p);self.seconds+=time.perf_counter()-start
        need(np.isfinite(y).all(),'NONFINITE_SCORE');need(np.allclose(packed(x,self.p),y,rtol=1e-7,atol=1e-7),'PACKED_DIFFERENTIAL')
        m=float((y[0]-y[1])/2);self.calls+=2;self.pairs+=1
        if len(self.he_rows)<2*self.he_pairs:
            self.he_rows.extend(x);self.he_meta.append(dict(id=c['id'],clear_margin=m,mathProbabilityX=c['mathProbabilityX']))
        with (self.root/'research-pairs.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps(dict(id=c['id'],phase=phase,case=c,context=ctx,prompts=[q for q,e in req],readouts=y.tolist(),marginX=m),allow_nan=False)+'\n')
        return m
    def diagnostics(self):
        if self.he_rows:
            file=self.root/'he-sample.npz';np.savez(file,x=np.stack(self.he_rows),**{k:self.p[k] for k in ('w','b','u','q','powers')});save(self.root/'he-pairs.json',self.he_meta)
        return dict(requestsPerPair=2,physicalBackboneForwards=0,donorInterventions=0,pairedNeutralOnly=True,encryptedDuringGame=False,scope='unmodified native law, alternative neutral selection; not Fast-3 equivalence')

def choose_game(M,d,inc,phase,turn,sampler,row,limit,mode,targets):
    A,E,T=M.A,M.E,M.T;view=d['sc25View'];obs=d['sc25Observation'];scores=d['scores'];A.cases_for(view,d,obs);reps=E.family_representatives(view,d)
    need(reps[E.activity(view,inc)]==inc,'ANCHOR')
    def stage(name,anchor,indices):
        indices=sorted(set(indices));local=E.conditional_detail(d,anchor,indices);cases,_,_=T.supported_cases(view,local,obs,limit);results=[]
        for c in cases:
            c=dict(c,id=f'T{turn+1:02}-{name}-{c["id"]}');ctx=A.project(c,view,local,obs,A.forecasts(c,local));m=sampler.sample(c,ctx,phase)
            # Existing bounded decision composition, not a calibrated Fast-3 logit.
            v=M.S.D.C.bounded(c['mathProbabilityX'],m);results.append(dict(c,aggregate={'arms':{'neutral':v}}))
        chosen=A.choose(scores,anchor,results,'neutral');need(chosen in indices,'STAGE_AUTHORITY')
        with (sampler.root/'research-decisions.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps(dict(turn=turn,actor=obs['actor']['id'],phase=phase,stage=name,anchor=anchor,selected=chosen,pairs=results),allow_nan=False)+'\n')
        return chosen
    tactical=stage('strategic',inc,reps.values());family=E.activity(view,tactical);need(reps[family]==tactical,'FAMILY_ANCHOR')
    return stage('execution',tactical,[i for i in d['eligibleFinalists'] if E.activity(view,i)==family])

def he_replay(root,folders,timeout):
    # Isolated existing HE kernel, after clear games. It does not drive the trajectory.
    out=root/'he-replay';out.mkdir();req=[]
    import shutil
    for j,folder in enumerate(folders):
        sample=folder/'he-sample.npz'
        if not sample.is_file():continue
        dst=out/f'{j}.npz';shutil.copyfile(sample,dst);req.append(dict(id=str(folder.relative_to(root)),file=dst.name,sha256=sha(dst)))
    if not req:return dict(status='NO_GAME_READOUTS')
    save(out/'he-request.json',dict(candidates=req,repeats=1));name='njhe10j-'+uuid.uuid4().hex[:10]
    cmd=['docker','run','--rm','--name',name,'--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--mount',f'type=bind,source={HERE.parent/"njhe10"},target=/code,readonly','--mount',f'type=bind,source={out},target=/out','-e','OMP_NUM_THREADS=2','nanojev-njhe03-openfhe:1.5.1-ubuntu24.04','python','-u','/code/he.py','/out']
    try:rc=subprocess.run(cmd,timeout=timeout,check=False).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(['docker','rm','-f',name],timeout=30,check=False);return dict(status='TIMEOUT')
    except OSError as e:return dict(status='BLOCKED',error=str(e))
    if not (out/'he-report.json').is_file():return dict(status='MISSING_REPORT',exit_code=rc)
    data=json.loads((out/'he-report.json').read_text());trials=data['trials'];passed=rc==0 and len(trials)==len(req) and all(t['status']=='PASS' for t in trials)
    for t in trials:
        if t['status']!='PASS':continue
        meta=json.loads((root/t['id']/'he-pairs.json').read_text());y=t['terminal_margins'];need(len(y)==2*len(meta),'HE_PAIR_COUNT');m=[(y[i]-y[i+1])/2 for i in range(0,len(y),2)]
        t['pair_sign_agreement']=sum(int(np.sign(a)==np.sign(b['clear_margin'])) for a,b in zip(m,meta))/len(meta)
    return dict(status='PASS' if passed else 'FAILED',scope='actual HE on sampled real game prompts; clear closed-loop trajectory only',exit_code=rc,**data)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path);p.add_argument('--candidate',action='append',default=[]);p.add_argument('--seeds',nargs='+',type=int,default=[DEFAULT_SEED]);p.add_argument('--turns',type=int,default=1);p.add_argument('--pairs',type=int,default=2);p.add_argument('--scenario',default='directed',choices=['directed','peace','switch']);p.add_argument('--he-pairs',type=int,default=0);p.add_argument('--he-timeout',type=int,default=900);a=p.parse_args(argv)
    if not 1<=a.turns<=10 or not 1<=a.pairs<=4 or not 1<=len(set(a.seeds))==len(a.seeds)<=5 or not 0<=a.he_pairs<=8 or not 1<=a.he_timeout<=3600:p.error('INVALID_BOUNDS')
    if a.report:path=a.report.resolve()
    else:
        paths=sorted((ROOT/'NJHE10I').glob('run-*/report.json'),key=lambda f:f.stat().st_mtime,reverse=True)
        path=next((f for f in paths if json.loads(f.read_text(encoding='utf-8-sig')).get('status')=='RESEARCH_COMPLETE_GAME_UNQUALIFIED'),None)
        need(path is not None,'NO_COMPLETED_NJHE10I_REPORT')
    src=json.loads(path.read_text(encoding='utf-8-sig'));selected=select_artifacts(src,a.candidate)
    need(not (set(a.seeds)&{v for s in src['seeds'].values() for v in s}),'RESEARCH_SEED_REUSE')
    models=[(r,load_artifact(path.parent,r)) for r in selected];root=ROOT/'NJHE10J'/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]);root.mkdir(parents=True)
    report=dict(schema='nanojev.he10j.game-smoke.v1',status='RUNNING',production_admitted=False,source_report=str(path),source_sha256=sha(path),seeds=a.seeds,turns=a.turns,pair_limit=a.pairs,scenario=a.scenario,scope='isolated native game, clear frozen scorers, no donor or training; optional post-game encrypted replay',candidates=[dict(id=r['id'],sha256=r['sha256'],benchmark_qualified=src['confirmation'][r['id']]['qualified'],benchmark_accuracy=src['confirmation'][r['id']]['swap_corrected']['accuracy']) for r,_ in models],runs=[])
    persist=lambda:save(root/'report.json',report);persist();print('NJHE10J REPORT',root/'report.json',flush=True)
    try:
        sys.path.insert(0,str(NANO));from tools import nanojev_sc27m_matched_games as M
        J=M.J;report['game_sources']={m.__name__:sha(Path(m.__file__)) for m in (M,J,M.N,M.A,M.T,M.E)};report['native_law']=M.S.B.S.law_hashes();report['math_sources']=J.X.P.source_hashes()|J.X.source_hashes();encoder=Embeddings(src['source']);folders=[]
        for seed in a.seeds:
            a.seed=seed;folder=root/f'seed-{seed}';folder.mkdir();g=J.Resident()
            try:initial=g.call('start',seed=seed,scenario=a.scenario)
            finally:g.close()
            save(folder/'initial.json',initial);entry=dict(seed=seed,worlds=[],comparisons=[]);report['runs'].append(entry)
            control=J.run_world(folder/'math','math',a,initial,None,None,None,None);entry['worlds'].append(control[0]);persist()
            for r,model in models:
                target=folder/r['id'];need(target.parent==folder and Path(r['id']).name==r['id'],'CANDIDATE_ID')
                result=J.run_world(target,r['id'],a,initial,None,None,None,None,profile=('frozen-clear','combined',(100,)),sampler_factory=lambda reader,f,*unused:Sampler(f,model,encoder,M.N,a.he_pairs),selector=lambda *v:choose_game(M,*v))
                entry['worlds'].append(result[0]);comparison=J.compare_worlds(control,result,initial);save(target/'vs-math.json',comparison);entry['comparisons'].append(dict(candidate=r['id'],**{k:v for k,v in comparison.items() if k!='rows'}));folders.append(target);persist()
        coverage=all(w['modelCalls']>0 for e in report['runs'] for w in e['worlds'][1:]);report['he']=he_replay(root,folders,a.he_timeout) if a.he_pairs else dict(status='NOT_REQUESTED');report['status']='GAME_SMOKE_COMPLETE' if coverage else 'INCOMPLETE_NO_MODEL_COVERAGE';persist();return int(not coverage or (a.he_pairs and report['he']['status']!='PASS'))
    except BaseException as e:report.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(e).__name__}: {e}');raise
    finally:persist();print('NJHE10J',report['status'],root/'report.json',flush=True)

if __name__=='__main__':raise SystemExit(main())
