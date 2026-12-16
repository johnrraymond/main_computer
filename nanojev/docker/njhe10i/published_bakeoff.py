"""Matched headless SC27M bakeoff of the frozen published affine release.
Optional service and standalone encrypted backends; no fitting or game edits.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, math, sys, time, uuid
from contextlib import nullcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
NANO = HERE.parents[1]
ROOT = REPO / 'runtime/reports/nanojev-he'
ARMS = ('neutral', 'plus', 'minus')


def need(ok, message):
    if not ok: raise RuntimeError(message)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''): h.update(block)
    return h.hexdigest()


def save(path, value):
    tmp = path.with_suffix('.tmp'); tmp.write_text(json.dumps(value, indent=2, allow_nan=False), encoding='utf-8'); tmp.replace(path)


class Sampler:
    def __init__(self, folder, N, profile, model, backend, worker=None, client=None, manifest=None):
        self.root, self.N, self.profile, self.model = folder, N, profile, model
        self.backend, self.worker, self.client, self.manifest = backend, worker, client, manifest
        self.scales = profile.scales; self.requests_per_pair = profile.requests
        self.calls = self.pairs = 0; self.seconds = self.encodingSeconds = 0.
        self.service_metrics = collections.Counter(); self.checkpoint = None

    def sample_many(self, prepared, phase):
        import numpy as np
        t = time.perf_counter(); items = [(q, e) for c, ctx in prepared for q, e in self.N.requests(c, ctx, phase, self.profile)]
        need(len(items) == len(prepared) * self.requests_per_pair, 'REQUEST_COVERAGE')
        keys = [(e['id'], e['channel'], e['W'], e['reverse'], e['arm']) for _, e in items]
        need(len(set(keys)) == len(keys), 'DUPLICATE_READOUT')
        self.encodingSeconds += time.perf_counter()-t
        if self.backend == 'service':
            rows = [{'id': str(i), 'prompt': q, 'arm': e['arm']} for i, (q,e) in enumerate(items)]
            values = []; t = time.perf_counter()
            for start in range(0, len(rows), 128):
                reply = self.client.score_encrypted(rows[start:start+128], checkpoint_sha256=self.manifest)
                cp = reply['model']; need(self.checkpoint is None or cp == self.checkpoint, 'SERVICE_CHECKPOINT_DRIFT'); self.checkpoint = cp
                result = reply['result']; values.extend(r['raw_margin'] for r in result['readouts'])
                for k,v in result.get('metrics', {}).items():
                    if isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v): self.service_metrics[k] += v
                self.service_metrics['http_batches'] += 1
            self.seconds += time.perf_counter()-t
        else:
            t = time.perf_counter(); cache = {}
            for q, _ in items:
                if q not in cache: cache[q] = self.model.features(q)
            x = np.stack([cache[q] for q,_ in items]); arms = np.array([ARMS.index(e['arm']) for _,e in items]); self.encodingSeconds += time.perf_counter()-t
            t = time.perf_counter()
            if self.backend == 'standalone': values = self.worker.score(x, arms)
            elif self.backend == 'clear':
                p = self.model.params; values = np.sum(x*p['weights'][arms],axis=1)+p['bias'][arms]
            else: raise RuntimeError('UNKNOWN_BACKEND')
            self.seconds += time.perf_counter()-t
        need(len(values)==len(items) and np.isfinite(values).all(), 'READOUT_VALUES')
        by = {c['id']: {} for c,_ in prepared}
        with (self.root/'predictions.jsonl').open('a',encoding='utf-8') as f:
            for (q,e),v in zip(items,values):
                v=float(v); m=-v if e['reverse'] else v
                by[e['id']].setdefault(e['channel'],{}).setdefault(e['W'],{}).setdefault(e['arm'],[]).append(m)
                self.N.J.jsonline(f,dict(e,prompt=q,promptSHA256=self.N.H.digest(q),rawMargin=v,marginX=m,source=self.backend))
        result=[]
        for c,_ in prepared:
            cell=by[c['id']];need(set(cell)==set(self.profile.channels),'CHANNEL_COVERAGE');out={}
            for ch,ws in cell.items():
                need(set(ws)==set(self.scales),'SCALE_COVERAGE');out[ch]={}
                for w,av in ws.items():
                    need(set(av)==set(ARMS) and all(len(v)==2 for v in av.values()),'DIRECTION_OR_ORIENTATION_COVERAGE')
                    out[ch][w]={a:float(np.mean(v)) for a,v in av.items()}
            result.append(out)
        self.calls += len(items); self.pairs += len(prepared);return result

    def diagnostics(self):
        return dict(requestsPerPair=self.requests_per_pair,physicalBackboneForwards=0,encryptedDuringGame=self.backend!='clear',clearFallbacks=0,pairedNeutralOnly=False,backend=self.backend,serviceMetrics=dict(self.service_metrics),serviceCheckpoint=self.checkpoint)


def audit(folder, model, expected_count):
    """After gameplay only: compare every actual readout to frozen clear scoring."""
    import numpy as np
    p=model.params; cache={}; count=outside=sign=0; maxerr=0.
    with (folder/'predictions.jsonl').open(encoding='utf-8') as f:
        for line in f:
            r=json.loads(line); q=r['prompt']; a=ARMS.index(r['arm'])
            if q not in cache:cache[q]=model.features(q)
            expected=float(cache[q]@p['weights'][a]+p['bias'][a]);got=r['rawMargin'];err=abs(expected-got)
            need(math.isfinite(expected) and math.isfinite(got),'AUDIT_NONFINITE');count+=1;maxerr=max(maxerr,err);outside+=int(err>1e-4+1e-5*abs(expected));sign+=int(np.sign(expected)!=np.sign(got))
    need(count==expected_count>0,'AUDIT_COVERAGE')
    return dict(readouts=count,maximum_absolute_error=maxerr,raw_sign_changes=sign,outside_prior_numerical_tolerance=outside)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--backend',choices=('standalone','service','both'),default='standalone');p.add_argument('--url',default='http://127.0.0.1:9765');p.add_argument('--release',type=Path,default=ROOT/'releases/njhe10j2-affine-20261215/payload');p.add_argument('--reference',type=Path);p.add_argument('--seeds',nargs='+',type=int,default=[62028812]);p.add_argument('--turns',type=int,default=3);p.add_argument('--pairs',type=int,default=2);p.add_argument('--threads',type=int,default=4);p.add_argument('--scenario',choices=('directed','peace','switch'),default='directed');p.add_argument('--timeout',type=float,default=900);p.add_argument('--online-base',action='store_true');a=p.parse_args(argv)
    if not (1<=a.turns<=10 and 1<=a.pairs<=4 and 1<=a.threads<=16 and 1<=len(a.seeds)<=5 and len(set(a.seeds))==len(a.seeds) and math.isfinite(a.timeout) and 1<=a.timeout<=3600):p.error('INVALID_BOUNDS')
    folder=ROOT/'NJHE11G'/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]);folder.mkdir(parents=True);path=folder/'report.json';r=dict(schema='nanojev.he.published-backend-bakeoff.v1',status='RUNNING',production_admitted=False,backend=a.backend,turns=a.turns,seeds=a.seeds,pairs=a.pairs,scenario=a.scenario,runs=[]);persist=lambda:save(path,r);persist();print('NJHE11G REPORT',path,flush=True)
    try:
        sys.path.insert(0,str(REPO));sys.path.insert(0,str(NANO));sys.path.insert(0,str(REPO/'docker/nanojev'))
        import affine_service as A
        meta,manifest=A.verify_release(a.release.resolve());r.update(release_manifest_sha256=manifest,model_sha256=A.MODEL_SHA,release_name=A.TAG)
        for name,digest in A.CODE_HASHES.items():need(sha(HERE/name)==digest,'LOCAL_RESEARCH_CODE_DRIFT:'+name)
        from release_assets.inference import Model
        from tools import nanojev_sc27m_matched_games as M
        J,N=M.J,M.N;profile,_,_=next(t for t in M.configurations('fp16') if t[0].name=='fast-3')
        need(json.loads(json.dumps(N.asdict(profile)))==meta['profile'],'PUBLISHED_PROFILE_DRIFT')
        ref=(a.reference or M.K.latest_reference()).resolve();reference,_,_,row,donor=M.K.load_evidence(ref);targets=reference['plan']['targetsPP'];need(donor['deltaSHA256']==meta['donor_sha256'],'PUBLISHED_DONOR_DRIFT')
        need(not (set(a.seeds)&{reference['plan']['seed'],meta['evaluation']['seed'],meta['evaluation']['calibration_seed'],*range(62028700,62028707)}),'SEED_REUSE')
        r.update(reference_sha256=sha(ref),profile=N.asdict(profile),native_law=M.S.B.S.law_hashes(),mathematical_sources=J.X.P.source_hashes()|J.X.source_hashes());persist()
        backends=['standalone','service'] if a.backend=='both' else [a.backend];client=None
        if 'service' in backends:
            from main_computer.providers.nanojev import NanoJevModelClient,HE_AFFINE_MODEL
            client=NanoJevModelClient(model=HE_AFFINE_MODEL,base_url=a.url,timeout_s=a.timeout)
            cat=client.discover_models();cp=next(m['checkpoint'] for m in cat['models'] if m['id']==HE_AFFINE_MODEL);need(cp['release_manifest_sha256']==manifest and cp['model_sha256']==A.MODEL_SHA,'SERVICE_RELEASE_DRIFT');r['service_catalog']=cat;persist()
        model=Model(a.release.resolve(),local_files_only=not a.online_base);model._load_embedding()
        if 'standalone' in backends:from engine_bakeoff import HEProcess
        for seed in a.seeds:
            a.seed=seed;out=folder/f'seed-{seed}';out.mkdir();g=J.Resident()
            try:initial=g.call('start',seed=seed,scenario=a.scenario)
            finally:g.close()
            save(out/'initial.json',initial);entry=dict(seed=seed,worlds=[],comparisons=[]);r['runs'].append(entry);worlds={};persist()
            for backend in ['clear',*backends]:
                label='affine-'+backend;print('NJHE11G WORLD',seed,label,flush=True)
                context=HEProcess(out/'standalone-engine',a.release.resolve()/'model.npz',a.timeout) if backend=='standalone' else nullcontext(None)
                with context as worker:
                    result=J.run_world(out/label,label,a,initial,None,None,row,targets,profile=(backend,profile.mode,profile.scales),sampler_factory=lambda _,target,*unused:Sampler(target,N,profile,model,backend,worker,client,manifest),selector=M.select)
                    need(result[0]['modelCalls']>0,'NO_MODEL_COVERAGE');result[0]['numerical_audit']=audit(out/label,model,result[0]['modelCalls']);save(out/label/'report.json',result[0]);worlds[backend]=result;entry['worlds'].append(result[0]);persist()
                if backend!='clear':
                    for control in ('clear','standalone') if backend=='service' and 'standalone' in worlds else ('clear',):
                        c=M.compare(worlds[control],result,initial);save(out/f'{control}-vs-{backend}.json',c);entry['comparisons'].append({k:v for k,v in c.items() if k!='rows'});persist()
        r['status']='BAKEOFF_COMPLETE_RESEARCH_ONLY';return 0
    except BaseException as e:r.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(e).__name__}: {e}');raise
    finally:persist();print('NJHE11G',r['status'],path,flush=True)

if __name__=='__main__':raise SystemExit(main())
