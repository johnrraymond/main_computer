"""B06B: exact-token sequential Wide memoization; no approximate reuse.
Cache namespaces bind the loaded weights, execution environment and readout source.
"""
from __future__ import annotations
import hashlib, json, math, os, platform, sqlite3, subprocess, sys, time, zlib
from pathlib import Path
from contextlib import contextmanager
from tools import nanojev_sc08_set1_honest_smoke as H

SCHEMA='sc08b.sequential-cache.v1'

def native_ids(*args,**kwargs):
    from tools import nanojev_ai15_native as N
    return N.native_ids(*args,**kwargs)

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')

def digest(x):return hashlib.sha256(canonical(x)).hexdigest()

def tensor_digest(module):
    # Hash actual loaded weights/buffers, including the base model, not just its model ID.
    h=hashlib.sha256()
    state=dict(module.state_dict())
    # Include derived non-persistent buffers too, under distinct names.
    state.update({'buffer:'+name:v for name,v in module.named_buffers()})
    for name,t in sorted(state.items()):
        x=t.detach().cpu().contiguous();h.update(canonical([name,str(x.dtype),list(x.shape)]));h.update(b'\0')
        h.update(memoryview(x.reshape(-1).view(__import__('torch').uint8).numpy()));h.update(b'\0')
    return h.hexdigest()

def runtime(head):
    t=head.torch;cuda=head.a.device.startswith('cuda');b=t.backends
    result={'python':sys.version,'platform':platform.platform(),'machine':platform.machine(),'processor':platform.processor(),
            'torch':t.__version__,'build':t.__config__.show(),'threads':t.get_num_threads(),'interopThreads':t.get_num_interop_threads(),
            'defaultDtype':str(t.get_default_dtype()),'matmulPrecision':t.get_float32_matmul_precision(),
            'deterministic':t.are_deterministic_algorithms_enabled(),'deterministicWarnOnly':t.is_deterministic_algorithms_warn_only_enabled(),
            'mkldnnEnabled':b.mkldnn.enabled,'cpuCapability':t.backends.cpu.get_cpu_capability(),
            'environment':{k:os.environ.get(k) for k in ('CUBLAS_WORKSPACE_CONFIG','CUDA_VISIBLE_DEVICES','NVIDIA_TF32_OVERRIDE','TORCH_ALLOW_TF32_CUBLAS_OVERRIDE','OMP_NUM_THREADS','MKL_NUM_THREADS','MKL_CBWR','PYTORCH_CUDA_ALLOC_CONF','CUDA_MODULE_LOADING')},
            'modelTraining':head.model.training,'headTraining':head.net.training,
            'attentionImplementation':getattr(head.model.config,'_attn_implementation',None)}
    import transformers, numpy
    result.update(transformers=transformers.__version__,numpy=numpy.__version__)
    try:
        import peft
        result['peft']=peft.__version__
    except ImportError:result['peft']=None
    if cuda:
        p=t.cuda.get_device_properties(head.a.device)
        # Require a stable driver/device identity rather than sharing a cache across unknown machines.
        try:
            driver=subprocess.check_output(['nvidia-smi','--query-gpu=uuid,driver_version','--format=csv,noheader'],text=True,timeout=10).strip()
        except (OSError,subprocess.SubprocessError):raise H.Blocked('CACHE_GPU_DRIVER_IDENTITY_UNAVAILABLE')
        result.update(cuda=t.version.cuda,cudnn=b.cudnn.version(),gpu=str(p),driver=driver,
                      allowTF32=b.cuda.matmul.allow_tf32,cudnnTF32=b.cudnn.allow_tf32,
                      cudnnDeterministic=b.cudnn.deterministic,cudnnBenchmark=b.cudnn.benchmark,
                      flashSDPA=b.cuda.flash_sdp_enabled(),memEfficientSDPA=b.cuda.mem_efficient_sdp_enabled(),mathSDPA=b.cuda.math_sdp_enabled(),
                      cudnnSDPA=b.cuda.cudnn_sdp_enabled() if hasattr(b.cuda,'cudnn_sdp_enabled') else None,
                      fp16ReducedReduction=b.cuda.matmul.allow_fp16_reduced_precision_reduction,
                      bf16ReducedReduction=b.cuda.matmul.allow_bf16_reduced_precision_reduction)
    return result

def namespace(head):
    if getattr(head,'sc08_batch',None)!=1 or head.model.training or head.net.training:raise H.Blocked('CACHE_REQUIRES_FROZEN_SEQUENTIAL_HEAD')
    if any(p.requires_grad for m in (head.model,head.net) for p in m.parameters()):raise H.Blocked('CACHE_REQUIRES_FROZEN_WEIGHTS')
    from tools import nanojev_qwen_c0_compressive_train as C
    from tools import nanojev_ai15_native as N
    from tools import nanojev_ai15 as A
    import inspect
    sources={m.__name__:H.sha(Path(m.__file__).read_bytes()) for m in (N,C,A)}
    sources['cache']=H.sha(Path(__file__).read_bytes())
    sources['batch_iterator']=H.sha(Path(inspect.getfile(C.batched)).read_bytes())
    for label,obj in [('model',head.model),('head',head.net)]:
        path=Path(inspect.getfile(type(obj)));sources[label]=H.sha(path.read_bytes())
    return {'schema':SCHEMA,'head':head.identity,'context':head.max_length,'runtime':runtime(head),'sources':sources,
            'host':platform.node(),'modelConfig':json.loads(json.dumps(head.model.config.to_dict(),default=str)),
            'modelWeights':tensor_digest(head.model),'numericWeights':tensor_digest(head.net),'readout':'Wide.predict sequential, full native ids, original activation and score'}

def validate_result(score,activation):
    if not isinstance(score,(float,int)) or isinstance(score,bool) or not math.isfinite(score):raise ValueError('CACHE_NONFINITE_SCORE')
    if not isinstance(activation,list) or not activation or not all(isinstance(x,(float,int)) and not isinstance(x,bool) and math.isfinite(x) for x in activation):raise ValueError('CACHE_INVALID_ACTIVATION')

class ExactCache:
    def __init__(self,root,identity):
        self.identity=identity;self.key=digest(identity);self.root=Path(root)/self.key;self.root.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.root/'entries.sqlite3',timeout=30)
        self.stats={'hits':0,'misses':0,'writes':0,'freshChecks':0,'savedForwardCalls':0,'lookupSeconds':0.,'freshSeconds':0.}
        try:
            self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('CREATE TABLE IF NOT EXISTS identity (key TEXT PRIMARY KEY, payload BLOB NOT NULL)')
            self.db.execute('CREATE TABLE IF NOT EXISTS results (key TEXT PRIMARY KEY, payload BLOB NOT NULL, sha TEXT NOT NULL)')
            with self.db:self.db.execute('INSERT OR IGNORE INTO identity VALUES (?,?)',(self.key,canonical(identity)))
            if self.db.execute('SELECT key,payload FROM identity').fetchall()!=[(self.key,canonical(identity))]:raise H.Blocked('CACHE_NAMESPACE_DRIFT')
        except BaseException:self.db.close();raise
    def __enter__(self):return self
    def __exit__(self,*exc):self.db.close()
    def get(self,ids):
        key=digest(ids);start=time.monotonic()
        row=self.db.execute('SELECT payload,sha FROM results WHERE key=?',(key,)).fetchone()
        self.stats['lookupSeconds']+=time.monotonic()-start
        if row is None:self.stats['misses']+=1;return None
        try:
            raw=zlib.decompress(row[0]);r=json.loads(raw)
            if hashlib.sha256(raw).hexdigest()!=row[1] or r['ids']!=ids or r['namespace']!=self.key:raise ValueError('identity or digest')
            validate_result(r['score'],r['activation'])
        except Exception as e:raise H.Blocked('CACHE_ENTRY_CORRUPTION '+key) from e
        self.stats['hits']+=1;return r['score'],r['activation']
    def put(self,ids,result):
        score,activation=result;validate_result(score,activation);key=digest(ids)
        raw=canonical({'namespace':self.key,'ids':ids,'score':score,'activation':activation});sha=hashlib.sha256(raw).hexdigest()
        with self.db:
            cur=self.db.execute('INSERT OR IGNORE INTO results VALUES (?,?,?)',(key,zlib.compress(raw),sha))
            row=self.db.execute('SELECT sha FROM results WHERE key=?',(key,)).fetchone()
            if row!=(sha,):raise H.Blocked('CACHE_CONFLICT_NONDETERMINISTIC_RESULT '+key)
        self.stats['writes']+=cur.rowcount
    def qualify(self,ids,reference):
        H.write(self.root/'qualification.json',{'payload':{'namespace':self.key,'status':'PASS_SAMPLED_EXACT','inputHashes':[digest(i) for i in ids],'resultHash':digest(reference)},'hash':digest({'namespace':self.key,'status':'PASS_SAMPLED_EXACT','inputHashes':[digest(i) for i in ids],'resultHash':digest(reference)})})
    def require_qualification(self):
        try:
            r=json.loads((self.root/'qualification.json').read_text(encoding='utf-8'));p=r['payload']
            if r['hash']!=digest(p) or p['namespace']!=self.key or p['status']!='PASS_SAMPLED_EXACT' or not p['inputHashes']:raise ValueError('invalid receipt')
        except (OSError,ValueError,KeyError) as e:raise H.Blocked('CACHE_NOT_QUALIFIED_FOR_EXECUTION_NAMESPACE '+self.key) from e

@contextmanager
def bind(head,cache,*,require_qualified=True,verify_first_hit=True):
    """Keep original Wide.predict as the only miss/check authority. Restore on exit."""
    if getattr(head,'sc08_batch',None)!=1:raise H.Blocked('CACHE_BATCH_FORBIDDEN')
    if require_qualified:cache.require_qualification()
    original=head.predict;checked=False
    def fresh(case,body,side):
        start=time.monotonic();r=original(case,body,side);result=(float(r['wide']),list(head.last_activation));validate_result(*result)
        cache.stats['freshSeconds']+=time.monotonic()-start;return result
    def predict(case,body,side):
        nonlocal checked
        ids=native_ids(head.tok,case['prompt'],body,side,special=True,max_length=head.max_length)
        row=cache.get(ids)
        if row is None:row=fresh(case,body,side);cache.put(ids,row)
        elif verify_first_hit and not checked:
            observed=fresh(case,body,side);cache.stats['freshChecks']+=1
            if canonical(observed)!=canonical(row):raise H.Blocked('CACHE_LIVE_CANARY_MISMATCH '+digest(ids))
            checked=True
        else:cache.stats['savedForwardCalls']+=1
        head.last_activation=list(row[1]);return {'wide':row[0]}
    head.predict=predict
    try:yield cache.stats
    finally:head.predict=original
