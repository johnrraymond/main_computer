"""NJHE10J2: native headless signed-inference engine substitution.
No game edits, HUD, neutral-only fallback, post-game substitution or production admission.
"""
from __future__ import annotations
import argparse, collections, json, math, os, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path
import numpy as np
from game_smoke import HERE,NANO,ROOT,Embeddings,load_artifact,select_artifacts,sha,save,need
from rewrite import encode_tokens
import directional as D

IMAGE='nanojev-njhe03-openfhe:1.5.1-ubuntu24.04'

def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def key(e):return (e['id'],e['channel'],int(e['W']),bool(e['reverse']),e['arm'])
def raw(e):return float(e['rawMargin']) if 'rawMargin' in e else float(e['logits'][0]-e['logits'][1])
def lines(path):
    if path.is_file():
        with path.open(encoding='utf-8-sig') as f:
            for line in f:
                if line.strip():yield json.loads(line)

def group_predictions(prepared,phase,N,profile,rows):
    wanted={}
    for c,ctx in prepared:
        for q,e in N.requests(c,ctx,phase,profile):
            k=key(e);need(k not in wanted,'DUPLICATE_REQUEST_KEY');wanted[k]=(q,e)
    found={}
    for r in rows:
        k=key(r);need(k in wanted and k not in found,'NATIVE_REQUEST_DRIFT')
        q,e=wanted[k];need(N.H.digest(q)==r['promptSHA256'],'NATIVE_PROMPT_HASH')
        found[k]=dict(prompt=q,rawMargin=raw(r),inputSHA256=r['inputSHA256'],labelTokenIDs=r['labelTokenIDs'],**e)
    need(set(found)==set(wanted),'NATIVE_REQUEST_COVERAGE')
    return list(found.values())

def capture_sampler(N,sink):
    class Capture(N.Sampler):
        def sample_many(self,prepared,phase):
            path=self.root/'predictions.jsonl';offset=path.stat().st_size if path.exists() else 0
            result=super().sample_many(prepared,phase)
            with path.open('rb') as f:f.seek(offset);rows=[json.loads(line) for line in f if line.strip()]
            new=group_predictions(prepared,phase,N,self.profile,rows)
            with sink.open('a',encoding='utf-8') as f:
                for r in new:f.write(json.dumps(dict(r,phase=phase),allow_nan=False)+'\n')
            return result
    return Capture

class ChoiceEncoder(Embeddings):
    def __init__(self,source,H):super().__init__(source);self.H=H
    def choice(self,q):return self.H.encode_choice(self.tok,q)
    def from_ids(self,ids,p):
        import torch
        need(0<len(ids)<=32768,'PROMPT_LENGTH');x=self.weight[torch.tensor(ids,dtype=torch.long)];x=x.half() if self.cuda_source else x.float()
        return encode_tokens(x.float().numpy(),p['basis'],int(p['bins'])).reshape(-1)

def calibration_rows(rows,encoder,p,H):
    by={}
    for r in rows:
        q=r['prompt']
        if q not in by:
            ids,labels=encoder.choice(q);by[q]=dict(ids=ids,labels=labels,digest=H.digest(ids),arms=[[],[],[]])
        entry=by[q];need(entry['digest']==r['inputSHA256'] and entry['labels']==r['labelTokenIDs'],'CALIBRATION_TOKEN_IDENTITY')
        a=D.ARMS.index(r['arm']);entry['arms'][a].append(raw(r))
    need(bool(by),'NO_CALIBRATION_PROMPTS');x=[];y=[]
    for entry in by.values():
        arms=entry['arms'];need(all(arms) and len({len(v) for v in arms})==1,'MISSING_SIGNED_CALIBRATION')
        x.append(encoder.from_ids(entry['ids'],p));y.append([float(np.mean(v)) for v in arms])
    return np.stack(x),np.array(y)

class HEProcess:
    def __init__(self,root,model_path,timeout):
        self.root=root;self.timeout=timeout;self.seq=0;self.proc=None;self.log=None;self.name='njhe10j2-'+uuid.uuid4().hex[:12];root.mkdir();shutil.copyfile(model_path,root/'model.npz');self.model_hash=sha(root/'model.npz');save(root/'config.json',dict(model_sha256=self.model_hash))
    def wait(self,path):
        # A Docker Desktop bind-mounted rename can be visible on Windows
        # before the file is openable. Existence is not a readiness receipt.
        end=time.monotonic()+self.timeout;retries=0;last=None
        while True:
            try:
                result=read(path)
            except (FileNotFoundError,PermissionError) as exc:
                last=exc
                if isinstance(exc,PermissionError):
                    retries+=1
                    if retries==1:print('NJHE10J2 HE RESPONSE ACCESS RETRY',path,flush=True)
                elif self.proc.poll() is not None:
                    raise RuntimeError('HE_PROCESS_EXIT:'+str(self.proc.returncode)+' '+str(self.root/'docker.log')) from exc
                remaining=end-time.monotonic()
                if remaining<=0:raise TimeoutError('HE_RESPONSE_TIMEOUT:'+str(path)+' last='+repr(last)) from last
                time.sleep(min(.05,remaining))
            else:
                if retries:print('NJHE10J2 HE RESPONSE ACCESS RECOVERED',path,'retries',retries,flush=True)
                return result
    def __enter__(self):
        try:
            self.log=(self.root/'docker.log').open('wb')
            cmd=['docker','run','--pull','never','--rm','--name',self.name,'--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--mount',f'type=bind,source={HERE},target=/code,readonly','--mount',f'type=bind,source={self.root},target=/out','-e','OMP_NUM_THREADS=2',IMAGE,'python','-u','/code/live_he.py','/out']
            self.proc=subprocess.Popen(cmd,stdout=self.log,stderr=subprocess.STDOUT);self.ready=self.wait(self.root/'ready.json');need(self.ready['status']=='READY' and self.ready['model_sha256']==self.model_hash,'HE_READY_IDENTITY');return self
        except BaseException:self.close();raise
    def score(self,x,arms):
        seq=self.seq;path=self.root/f'{seq:06}.npz';tmp=path.with_suffix('.tmp')
        with tmp.open('wb') as f:np.savez(f,x=x,arms=arms)
        tmp.replace(path);r=self.wait(self.root/f'{seq:06}.json')
        need(r['status']=='PASS','HE_BATCH_FAILED:'+str(r.get('error')));need(r['sequence']==seq and r['input_sha256']==sha(path) and r['model_sha256']==self.model_hash,'HE_RESPONSE_IDENTITY')
        y=np.asarray(r['values'],float);need(y.shape==(len(x),) and np.isfinite(y).all(),'HE_RESPONSE_VALUES');self.seq+=1;print('NJHE10J2 HE BATCH',self.root.name,self.seq,'readouts',len(y),'eval_s',round(r['evaluate_seconds'],3),flush=True);return y
    def close(self):
        try:
            if self.proc is not None and self.proc.poll() is None:
                (self.root/'stop').touch()
                try:self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:subprocess.run(['docker','rm','-f',self.name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,check=False)
                    finally:
                        if self.proc.poll() is None:self.proc.kill();self.proc.wait(timeout=10)
        finally:
            if self.log is not None:self.log.close();self.log=None
    def __exit__(self,*exc):self.close()
    def audit(self,p):
        """AFTER the trajectory: clear shadow comparison, never used in decisions."""
        count=0;maxerr=0.;sign=0;excess=0;times=collections.Counter()
        for i in range(self.seq):
            path=self.root/f'{i:06}.npz';r=self.wait(self.root/f'{i:06}.json');need(r['input_sha256']==sha(path) and r['model_sha256']==self.model_hash,'HE_AUDIT_IDENTITY')
            with np.load(path,allow_pickle=False) as z:expected=D.score(z['x'],z['arms'],p)
            got=np.asarray(r['values']);err=abs(got-expected);count+=len(got);maxerr=max(maxerr,float(err.max()));sign+=int(np.sum(np.sign(got)!=np.sign(expected)));excess+=int(np.sum(err>1e-4+1e-5*abs(expected)))
            for k in ('encrypt_seconds','evaluate_seconds','decrypt_seconds','packing_seconds','ciphertexts'):times[k]+=r[k]
        need(count>0,'NO_ENCRYPTED_READOUTS')
        return dict(status='MEASURED',scope='after-game numerical differential only',readouts=count,batches=self.seq,maximum_absolute_error=maxerr,raw_sign_changes=sign,outside_prior_numerical_tolerance=excess,**dict(times),setup=self.ready)

class TranslatedSampler:
    def __init__(self,root,N,profile,encoder,original,p,worker=None):
        self.root=root;self.N=N;self.profile=profile;self.encoder=encoder;self.original=original;self.p=p;self.worker=worker;self.scales=profile.scales;self.requests_per_pair=profile.requests;self.calls=self.pairs=0;self.seconds=self.encodingSeconds=0.
    def sample_many(self,prepared,phase):
        start=time.perf_counter();items=[];cache={};by={c['id']:{} for c,_ in prepared}
        for c,ctx in prepared:
            for q,e in self.N.requests(c,ctx,phase,self.profile):
                if q not in cache:
                    ids,labels=self.encoder.choice(q);cache[q]=(self.encoder.from_ids(ids,self.original),self.N.H.digest(ids),labels)
                x,digest,labels=cache[q];items.append((q,e,x,digest,labels))
        need(len(items)==len(prepared)*self.requests_per_pair,'SIGNED_REQUEST_COUNT');x=np.stack([r[2] for r in items]);arms=np.array([D.ARMS.index(r[1]['arm']) for r in items]);self.encodingSeconds+=time.perf_counter()-start
        start=time.perf_counter();y=self.worker.score(x,arms) if self.worker is not None else D.score(x,arms,self.p);self.seconds+=time.perf_counter()-start
        need(len(y)==len(items) and np.isfinite(y).all(),'TRANSLATED_READOUT')
        with (self.root/'predictions.jsonl').open('a',encoding='utf-8') as f:
            for (q,e,_,digest,labels),v in zip(items,y):
                m=float(-v if e['reverse'] else v);by[e['id']].setdefault(e['channel'],{}).setdefault(e['W'],{}).setdefault(e['arm'],[]).append(m)
                self.N.J.jsonline(f,dict(e,rawMargin=float(v),marginX=m,inputSHA256=digest,labelTokenIDs=labels,promptSHA256=self.N.H.digest(q),source='decrypted-ckks' if self.worker is not None else 'clear-translated'))
        self.calls+=len(items);self.pairs+=len(prepared);result=[]
        for c,ctx in prepared:
            cell=by[c['id']];need(set(cell)==set(self.profile.channels),'CHANNEL_COVERAGE');m={}
            for ch,ws in cell.items():
                need(set(ws)==set(self.scales),'SCALE_COVERAGE');m[ch]={}
                for w,av in ws.items():
                    need(set(av)==set(D.ARMS) and all(len(v)==2 for v in av.values()),'ORIENTATION_OR_DONOR_COVERAGE');m[ch][w]={a:float(np.mean(v)) for a,v in av.items()}
            result.append(m);(self.root/'contexts').mkdir(exist_ok=True);self.N.H.save(self.root/'contexts'/f'{c["id"]}.json',dict(case=c,context=ctx,phase=phase,channels=m))
        return result
    def diagnostics(self):return dict(requestsPerPair=self.requests_per_pair,physicalBackboneForwards=0,encryptedDuringGame=self.worker is not None,directionalResponse='calibrated approximation of real donor interventions',pairedNeutralOnly=False,donorResponseReadouts=2*self.calls//3,donorInterventions=0,clearFallbacks=0,profile=self.N.asdict(self.profile))

def compare_readouts(a,b):
    """Only compare identical prompt/token identities; preserve repeated observations."""
    def collect(path):
        d=collections.defaultdict(list)
        for r in lines(path):d[(r['promptSHA256'],r['inputSHA256'],tuple(r['labelTokenIDs']),r['channel'],r['W'],r['reverse'],r['arm'])].append(raw(r))
        return d
    A=collect(a);B=collect(b);matched=[];contrasts={}
    for k in A.keys()&B.keys():
        for occurrence,(v,w) in enumerate(zip(A[k],B[k])):
            matched.append((v,w));contrasts.setdefault((*k[:-1],occurrence),{})[k[-1]]=(v,w)
    by={arm:[] for arm in D.ARMS[1:]}
    for cell in contrasts.values():
        if set(cell)==set(D.ARMS):
            for arm in by:by[arm].append((cell[arm][0]-cell['neutral'][0],cell[arm][1]-cell['neutral'][1]))
    def stats(rows):
        if not rows:return dict(count=0,mae=None,sign_agreement=None)
        x,y=np.asarray(rows).T;return dict(count=len(rows),mae=float(np.mean(abs(x-y))),sign_agreement=float(np.mean(np.sign(x)==np.sign(y))))
    return dict(reference_readouts=sum(map(len,A.values())),candidate_readouts=sum(map(len,B.values())),shared=stats(matched),directional_contrasts={k:stats(v) for k,v in by.items()})

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path);p.add_argument('--reference',type=Path);p.add_argument('--candidate',action='append',default=[]);p.add_argument('--seeds',nargs='+',type=int,default=[62028811]);p.add_argument('--calibration-seeds',nargs='+',type=int,default=[62028810]);p.add_argument('--turns',type=int,default=3);p.add_argument('--calibration-turns',type=int,default=3);p.add_argument('--pairs',type=int,default=2);p.add_argument('--threads',type=int,default=4);p.add_argument('--scenario',choices=('directed','peace','switch'),default='directed');p.add_argument('--profile',choices=('fast-3','reference-5'),default='fast-3');p.add_argument('--he-timeout',type=int,default=900);p.add_argument('--ridge',type=float,default=10.);p.add_argument('--math-control',action='store_true');a=p.parse_args(argv);a.device='cuda'
    if not (1<=a.turns<=10 and 1<=a.calibration_turns<=10 and 1<=a.pairs<=4 and 1<=a.threads<=16 and 1<=a.he_timeout<=3600 and math.isfinite(a.ridge) and a.ridge>0 and 1<=len(a.seeds)<=5 and 1<=len(a.calibration_seeds)<=5 and len(set(a.seeds+a.calibration_seeds))==len(a.seeds+a.calibration_seeds)):p.error('INVALID_BOUNDS_OR_SEED_REUSE')
    root=ROOT/'NJHE10J2'/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]);root.mkdir(parents=True);path=root/'report.json';r=dict(schema='nanojev.he10j2.engine-bakeoff.v1',status='RUNNING',production_admitted=False,seeds=a.seeds,calibration_seeds=a.calibration_seeds,turns=a.turns,calibration_turns=a.calibration_turns,pairs_per_stage=a.pairs,scenario=a.scenario,calibration=[],candidates=[],runs=[],scope='live headless native games; native donor responses approximated by frozen calibrated translated scorers; no clear fallback; local HE lab not network isolation');persist=lambda:save(path,r);persist();print('NJHE10J2 REPORT',path,flush=True)
    try:
        sys.path.insert(0,str(NANO));from tools import nanojev_sc27m_matched_games as M
        J,N=M.J,M.N;profile,spec,width=next(t for t in M.configurations('fp16') if t[0].name==a.profile);need(profile.directed and profile.reverse and set(profile.channels)==set(M.S.CHANNELS),'PROFILE_DIRECTIONAL_CONTRACT');r.update(profile=N.asdict(profile),reference_executor=N.asdict(spec),requests_per_pair=profile.requests,ridge=a.ridge)
        r['sources']={str(f.name):sha(f) for f in [Path(__file__),HERE/'directional.py',HERE/'live_he.py',HERE/'rewrite.py',HERE/'game_smoke.py',Path(M.__file__),Path(J.__file__),Path(N.__file__)]};r['native_law']=M.S.B.S.law_hashes();r['math_sources']=J.X.P.source_hashes()|J.X.source_hashes();persist()
        srcpath=a.report.resolve() if a.report else next((f for f in sorted((ROOT/'NJHE10I').glob('run-*/report.json'),key=lambda f:f.stat().st_mtime,reverse=True) if read(f).get('status')=='RESEARCH_COMPLETE_GAME_UNQUALIFIED'),None);need(srcpath is not None,'NO_NJHE10I_REPORT');src=read(srcpath);selected=select_artifacts(src,a.candidate);models=[(row,load_artifact(srcpath.parent,row)) for row in selected];r.update(source_report=str(srcpath),source_sha256=sha(srcpath));ref=(a.reference or M.K.latest_reference()).resolve();reference,_,_,row,donor=M.K.load_evidence(ref);targets=reference['plan']['targetsPP'];need(not(set(a.seeds+a.calibration_seeds)&({v for s in src['seeds'].values() for v in s}|{reference['plan']['seed']})),'SEED_REUSE');r.update(reference=str(ref),reference_sha256=sha(ref),donor_sha256=donor['deltaSHA256'],donor_layer=donor['layer'],donor_strength=donor['strength']);persist()
        # Fail before costly calibration if the known local HE image is unavailable.
        preflight=subprocess.run(['docker','image','inspect',IMAGE],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,timeout=30,check=False);need(preflight.returncode==0,'HE_IMAGE_UNAVAILABLE:'+preflight.stderr.strip());r['he_image']=IMAGE;persist()
        reader=N.load(a,reference,donor,'fp32');need(reader.identity['model']==src['source']['model'] and reader.identity['revision']==src['source']['revision'],'MODEL_IDENTITY_MISMATCH');lock=threading.Lock();encoder=ChoiceEncoder(src['source'],M.H)
        def initial(folder,seed):
            folder.mkdir();g=J.Resident()
            try:s=g.call('start',seed=seed,scenario=a.scenario)
            finally:g.close()
            save(folder/'initial.json',s);return s
        def native(folder,args,s,sampler=N.Sampler):
            before=reader.calls;result=J.run_world(folder,folder.name,args,s,reader,lock,row,targets,profile=(spec.precision,profile.mode,profile.scales),sampler_factory=lambda *v:sampler(*v,profile,width,spec),selector=M.select);need(reader.calls-before==result[0]['modelCalls']>0,'NATIVE_CALL_ACCOUNTING');reader.assert_frozen();return result
        sink=root/'signed-calibration.jsonl';Capture=capture_sampler(N,sink)
        # Fresh native donor calls, entirely separate seeds from the bakeoff.
        for seed in a.calibration_seeds:
            args=argparse.Namespace(**vars(a));args.seed=seed;args.turns=a.calibration_turns;folder=root/f'calibrate-{seed}';s=initial(folder,seed);print('NJHE10J2 CALIBRATE',seed,flush=True);v=native(folder/'native',args,s,Capture);r['calibration'].append(dict(seed=seed,world=v[0]));persist()
        rows=list(lines(sink));need(len(rows)==sum(c['world']['modelCalls'] for c in r['calibration']),'CALIBRATION_COVERAGE');r['calibration_sha256']=sha(sink)
        adapted=[]
        for i,(original,p0) in enumerate(models):
            x,y=calibration_rows(rows,encoder,p0,M.H);m,stats=D.fit(x,y,p0,a.ridge);need(np.allclose(D.score(x[:8],np.arange(min(8,len(x)))%3,m),D.packed_clear(x[:8],np.arange(min(8,len(x)))%3,m),atol=1e-7,rtol=1e-7),'PACKING_DIFFERENTIAL');f=root/f'candidate-{i}.npz';np.savez(f,**m);name=f'candidate-{i}';rec=dict(name=name,source_id=original['id'],source_artifact_sha256=original['sha256'],adapted_artifact=f.name,adapted_sha256=sha(f),benchmark_accuracy=src['confirmation'][original['id']]['swap_corrected']['accuracy'],benchmark_qualified=src['confirmation'][original['id']]['qualified'],calibration=stats,coefficients=sum(v.size for k,v in m.items() if k!='powers'),nonzero_quadratic_terms=int(np.count_nonzero(m['q'])),block_size=D.block_size(m['weights'].shape[1]));r['candidates'].append(rec);adapted.append((name,p0,m,f,rec));persist()
        del rows
        for seed in a.seeds:
            a.seed=seed;folder=root/f'seed-{seed}';s=initial(folder,seed);entry=dict(seed=seed,worlds=[],comparisons=[]);r['runs'].append(entry);persist()
            def record(result):entry['worlds'].append(result[0]);persist()
            def compare(A,B,kind):
                name=A[0]['level']+'-vs-'+B[0]['level'];c=M.compare(A,B,s);c['comparison_kind']=kind
                if A[0]['modelCalls'] and B[0]['modelCalls']:c['matched_readouts']=compare_readouts(folder/A[0]['level']/'predictions.jsonl',folder/B[0]['level']/'predictions.jsonl')
                save(folder/(name+'.json'),c);entry['comparisons'].append({k:v for k,v in c.items() if k!='rows'});persist()
            if a.math_control:base=J.run_world(folder/'math','math',a,s,None,None,None,None);record(base)
            ref_result=native(folder/'native',a,s);record(ref_result)
            if a.math_control:compare(base,ref_result,'math-versus-native')
            for name,p0,m,f,rec in adapted:
                def world(label,worker):
                    print('NJHE10J2 WORLD',seed,label,flush=True);need(sha(f)==rec['adapted_sha256'],'ADAPTED_ARTIFACT_DRIFT')
                    result=J.run_world(folder/label,label,a,s,None,None,row,targets,profile=('ckks' if worker is not None else 'frozen-clear',profile.mode,profile.scales),sampler_factory=lambda _,target,*unused:TranslatedSampler(target,N,profile,encoder,p0,m,worker),selector=M.select);need(result[0]['modelCalls']>0,'NO_TRANSLATED_COVERAGE');return result
                clear=world(name+'-clear',None);record(clear);compare(ref_result,clear,'translation-effect')
                with HEProcess(folder/(name+'-he-engine'),f,a.he_timeout) as worker:
                    encrypted=world(name+'-encrypted',worker);audit=worker.audit(m);need(audit['readouts']==encrypted[0]['modelCalls'],'LIVE_HE_CALL_ACCOUNTING');encrypted[0]['he']=audit;save(folder/encrypted[0]['level']/'report.json',encrypted[0]);record(encrypted)
                compare(clear,encrypted,'encryption-effect');compare(ref_result,encrypted,'end-to-end-effect')
        r['status']='BAKEOFF_COMPLETE_RESEARCH_ONLY'
    except KeyboardInterrupt:r.update(status='INTERRUPTED');return 1
    except Exception as e:r.update(status='BLOCKED',error=f'{type(e).__name__}: {e}');raise
    finally:persist();print('NJHE10J2',r['status'],path,flush=True)
    return 0
if __name__=='__main__':raise SystemExit(main())
