"""Hardware-adaptive runtime calibration: Taguchi screening, adaptive
sampling, independent confirmation. Optimizer is runtime-independent;
evaluators expose capabilities and structured observations."""
import hashlib, itertools, json, math, os, random, statistics, time
from pathlib import Path

L9=[(0,0,0,0),(0,1,1,1),(0,2,2,2),(1,0,1,2),(1,1,2,0),(1,2,0,1),(2,0,2,1),(2,1,0,2),(2,2,1,0)]

def orthogonal_array_l27():
    rows=list(itertools.product(range(3),repeat=3)); columns=[]
    for vector in itertools.product(range(3),repeat=3):
        if vector==(0,0,0): continue
        if next(v for v in vector if v)==1: columns.append(vector)
    return [[sum(a*b for a,b in zip(row,col))%3 for col in columns] for row in rows]

def design(factors):
    """Smallest economical design: L9 up to 4 factors, L27 beyond."""
    if len(factors)<=4: return [row[:len(factors)] for row in L9]
    return [row[:len(factors)] for row in orthogonal_array_l27()]

def thread_levels(logical=None):
    logical=logical or os.cpu_count() or 4
    cand=sorted({max(1,logical//4),max(1,logical//3),max(1,logical//2)})
    while len(cand)<3: cand.append(cand[-1]+1)
    return cand[:3]

def discover(logical=None,gpu_vram_gib=None,model_gib=None):
    logical=logical or os.cpu_count() or 4
    factors={"generation_threads":thread_levels(logical),
             "batch_threads":[min(logical,x*2) for x in thread_levels(logical)]}
    adjustment={"generation_threads":"RUNTIME_ADJUSTABLE",
                "batch_threads":"RUNTIME_ADJUSTABLE"}
    topology=cpu_topology()
    if topology.get("heterogeneous"):
        factors["affinity"]=["ANY","P","E"]; factors["poll"]=[0,50,100]
        adjustment["affinity"]="RUNTIME_ADJUSTABLE"; adjustment["poll"]="RUNTIME_ADJUSTABLE"
    if gpu_vram_gib:
        # Partial offload levels bounded by VRAM; reload-cost factor.
        factors["gpu_layers"]=[0,max(1,int(gpu_vram_gib)),99]
        adjustment["gpu_layers"]="MODEL_RELOAD_REQUIRED"
    return {"logical_processors":logical,"topology":topology,
            "factors":factors,"adjustment":adjustment}

def cost(observation,weights=None):
    weights=weights or {"prefill":0.3,"decode":0.7}
    return weights["prefill"]/observation["prefill_tps"]+weights["decode"]/observation["decode_tps"]

def optimize(evaluate,factors,reference,budget=30,seed=42,weights=None,progress=None):
    """evaluate(config)->observation with prefill_tps/decode_tps/correct.
    Returns selected config, observations, termination. Baseline retained
    unless a challenger confirms better by >5% median cost."""
    rng=random.Random(seed); observations=[]; seen={}
    confirm_reserve=12  # 3 finalists x3 + 3 reference
    search_budget=max(0,budget-confirm_reserve)
    def feasible(cfg):
        topo=cpu_topology()
        if "affinity" in cfg:
            cpus=affinity_cpus(topo,cfg["affinity"])
            if cfg.get("generation_threads",0)>len(cpus): return False
            if cfg.get("batch_threads",0)>len(cpus)*2: return False
        return True
    def run(config,phase):
        key=tuple(sorted(config.items()))
        obs=dict(evaluate(dict(config))); obs["config"]=dict(config); obs["phase"]=phase
        obs["cost"]=cost(obs,weights) if obs.get("correct",True) else math.inf
        observations.append(obs); seen.setdefault(key,[]).append(obs)
        if progress: progress({"stage":phase,"tested":len(observations),
                               "budget":budget,"config":dict(config),
                               "decode_tps":obs.get("decode_tps")})
        return obs
    ref_obs=[run(reference,"reference")]
    names=list(factors); rows=design(names)
    configs=[]
    for row in rows:
        cfg=dict(reference)
        for name,level in zip(names,row): cfg[name]=factors[name][level]
        configs.append(cfg)
    rng.shuffle(configs)
    for cfg in configs:
        if len(observations)>=search_budget: break
        if not feasible(cfg): continue
        run(cfg,"screening")
        if len(observations)%4==0 and len(observations)<search_budget:
            ref_obs.append(run(reference,"reference"))
    # Factor effects -> predicted best, plus strongest observed.
    candidates=[]
    valid=[o for o in observations if math.isfinite(o["cost"])]
    if valid:
        candidates.append(min(valid,key=lambda o:o["cost"])["config"])
        predicted=dict(reference)
        for name in names:
            by={}
            for o in valid:
                if name in o["config"]: by.setdefault(o["config"][name],[]).append(o["cost"])
            if by: predicted[name]=min(by,key=lambda v:statistics.median(by[v]))
        candidates.append(predicted)
    # Adaptive: replicate candidates and neighbors within budget.
    finalists=[]
    for cfg in candidates:
        if cfg not in finalists: finalists.append(cfg)
    for cfg in list(finalists):
        for name in names:
            levels=factors[name]
            if cfg.get(name) in levels:
                i=levels.index(cfg[name])
                for j in (i-1,i+1):
                    if 0<=j<len(levels):
                        nb=dict(cfg); nb[name]=levels[j]
                        if nb not in finalists: finalists.append(nb)
    for cfg in finalists:
        if len(observations)>=search_budget: break
        if not feasible(cfg): continue
        if tuple(sorted(cfg.items())) not in seen: run(cfg,"adaptive")
    # Confirmation: top 3 by median, 3 reps interleaved with reference.
    def median_cost(cfg,phase=None):
        obs=seen.get(tuple(sorted(cfg.items())),[])
        if phase: obs=[o for o in obs if o["phase"]==phase]
        if any(not o.get("correct",True) for o in obs): return math.inf
        vals=[o["cost"] for o in obs if math.isfinite(o["cost"])]
        return statistics.median(vals) if vals else math.inf
    ranked=sorted(finalists,key=median_cost)[:3]
    for _ in range(3):
        for cfg in ranked:
            if len(observations)>=budget: break
            run(cfg,"confirmation")
        if len(observations)<budget: ref_obs.append(run(reference,"reference"))
    conf_ref=[o for o in ref_obs if o["phase"]=="reference"][-3:]
    ref_median=statistics.median([o["cost"] for o in conf_ref if math.isfinite(o["cost"])]) if conf_ref else math.inf
    def confirmed(cfg):
        obs=[o for o in seen.get(tuple(sorted(cfg.items())),[]) if o["phase"]=="confirmation"]
        return len(obs)>=3 and all(o.get("correct",True) for o in obs)
    ranked=[c for c in ranked if confirmed(c)]
    best=min(ranked,key=lambda c:median_cost(c,"confirmation")) if ranked else reference
    selected=best if ranked and median_cost(best,"confirmation")<0.95*ref_median else reference
    return {"selected_configuration":selected,"reference_configuration":reference,
            "reference_median_cost":ref_median,"selected_median_cost":median_cost(selected,"confirmation") if selected!=reference else ref_median,
            "observations":observations,"termination_reason":"budget" if len(observations)>=budget else "confirmed",
            "baseline_retained":selected==reference,"seed":seed}

def fingerprint(parts):
    return hashlib.sha256(json.dumps(parts,sort_keys=True,default=str).encode()).hexdigest()

def persist(record,path):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp"); tmp.write_text(json.dumps(record,indent=2),encoding="utf-8")
    tmp.replace(path); return str(path.resolve())

class NativeEvaluator:
    """Teacher-forced prefill/decode on resident native model."""
    def __init__(self,model):
        self.model=model
        self.prompt=model.tokenize("The history of computing and mathematics. "*300)[:1024]
        self.continuation=model.tokenize(" Computing requires memory and processing. "*20)[:32]
    def evaluate(self,config):
        self.model.api.llama_set_n_threads(self.model.ctx,
            int(config["generation_threads"]),int(config["batch_threads"]))
        if "affinity" in config:
            topology=cpu_topology()
            cpus=affinity_cpus(topology,config["affinity"])
            with Threadpool(self.model,int(config["generation_threads"]),
                            int(config["batch_threads"]),cpus,int(config.get("poll",50))):
                return self._measure()
        return self._measure()
    def _measure(self):
        # warmup discarded, calling-thread affinity restored after
        restore=None
        if os.name=="nt":
            try:
                import ctypes as c
                kernel=c.WinDLL("kernel32",use_last_error=True)
                kernel.GetCurrentThread.restype=c.c_void_p
                kernel.GetCurrentProcess.restype=c.c_void_p
                kernel.SetThreadAffinityMask.argtypes=[c.c_void_p,c.c_size_t]
                kernel.SetThreadAffinityMask.restype=c.c_size_t
                kernel.GetProcessAffinityMask.argtypes=[c.c_void_p,c.POINTER(c.c_size_t),c.POINTER(c.c_size_t)]
                kernel.GetProcessAffinityMask.restype=c.c_int
                pm=c.c_size_t(); sm=c.c_size_t()
                kernel.GetProcessAffinityMask(kernel.GetCurrentProcess(),c.byref(pm),c.byref(sm))
                orig=kernel.SetThreadAffinityMask(kernel.GetCurrentThread(),pm.value)
                restore=lambda: kernel.SetThreadAffinityMask(kernel.GetCurrentThread(),orig)
            except Exception:
                restore=None
        try:
            self.model.reset(); self.model.prefill(self.prompt[:128])
            return self._measure_inner()
        finally:
            if restore: restore()
    def _measure_inner(self):
        self.model.reset(); start=time.perf_counter()
        self.model.prefill(self.prompt); prefill=time.perf_counter()-start
        start=time.perf_counter()
        for token in self.continuation: self.model.decode([token])
        decode=time.perf_counter()-start
        correct=False; detail={}
        try:
            prompt=self.prompt[:64]; targets=self.continuation[:8]
            batched=self.model.score(prompt,targets)
            b=[r["surprisal_nats"] for r in batched["tokens"]]
            # sequential reference: serial decode, same prompt prefill
            self.model.score_batch_size=1
            try:
                seq=[r["surprisal_nats"] for r in self.model.score(prompt,targets)["tokens"]]
            finally:
                del self.model.score_batch_size
            max_diff=max(abs(x-y) for x,y in zip(b,seq))
            shifted=self.model.score(prompt,targets[1:]+targets[:1])
            shift_diff=max(abs(x-r["surprisal_nats"]) for x,r in zip(b,shifted["tokens"]))
            detail={"max_diff_nats":max_diff,"misalignment_diff_nats":shift_diff}
            correct=max_diff<=0.5 and shift_diff>0.5
        except Exception as exc:
            detail={"error":str(exc)}
        return {"prefill_tps":len(self.prompt)/prefill,
                "decode_tps":len(self.continuation)/decode,"correct":correct,"correctness":detail}

def cpu_topology():
    """Efficiency classes on Windows; homogeneous fallback elsewhere."""
    logical=os.cpu_count() or 4
    if os.name!="nt":
        return {"logical_processors":logical,"classes":{0:list(range(logical))},"heterogeneous":False}
    try:
        import ctypes as c
        kernel=c.WinDLL("kernel32",use_last_error=True)
        query=kernel.GetLogicalProcessorInformationEx
        query.argtypes=[c.c_int,c.c_void_p,c.POINTER(c.c_uint32)]; query.restype=c.c_int
        size=c.c_uint32(0); query(0,None,c.byref(size))
        buf=c.create_string_buffer(size.value)
        if not query(0,buf,c.byref(size)): raise OSError("topology query failed")
        raw=buf.raw; offset=0; classes={}
        while offset<size.value:
            rel=int.from_bytes(raw[offset:offset+4],"little")
            length=int.from_bytes(raw[offset+4:offset+8],"little")
            if length<8 or offset+length>size.value: raise ValueError("topology record")
            if rel==0:
                eff=raw[offset+9]; groups=int.from_bytes(raw[offset+30:offset+32],"little")
                for g in range(groups):
                    pos=offset+32+g*16
                    mask=int.from_bytes(raw[pos:pos+8],"little")
                    group=int.from_bytes(raw[pos+8:pos+10],"little")
                    if group!=0: continue
                    classes.setdefault(eff,set()).update(i for i in range(64) if mask&(1<<i))
            offset+=length
        classes={k:sorted(v) for k,v in classes.items() if v}
        return {"logical_processors":logical,"classes":classes,
                "heterogeneous":len(classes)>1}
    except Exception as exc:
        return {"logical_processors":logical,"classes":{0:list(range(logical))},
                "heterogeneous":False,"error":str(exc)}

def affinity_cpus(topology,affinity):
    classes=topology.get("classes") or {}
    if affinity=="ANY" or not classes:
        return list(range(topology["logical_processors"]))
    keys=sorted(classes)
    return classes[keys[-1] if affinity=="P" else keys[0]]

class Threadpool:
    """Explicit ggml threadpool lifecycle; optional capability."""
    def __init__(self,model,gen_threads,batch_threads,cpus,poll=50):
        import ctypes as c
        from pathlib import Path
        self.c=c; self.model=model; self.attached=False
        self.gen_pool=None; self.batch_pool=None
        root=Path(os.environ["LOCALAPPDATA"])/"Programs/Ollama/lib/ollama"
        base=c.CDLL(str(root/"ggml-base.dll"))
        cpu_name=getattr(model,"runtime_info",{}).get("active_cpu_backend")
        if not cpu_name or cpu_name=="platform-default":
            raise RuntimeError("active CPU backend not recorded")
        cpu=c.CDLL(str(root/cpu_name)); llama=c.CDLL(str(root/"libllama.dll"))
        class Params(c.Structure):
            _fields_=[("cpumask",c.c_bool*512),("n_threads",c.c_int),
                      ("prio",c.c_int),("poll",c.c_uint32),
                      ("strict_cpu",c.c_bool),("paused",c.c_bool)]
        assert c.sizeof(Params)==528
        self.Params=Params
        self.init=base.ggml_threadpool_params_init
        self.init.argtypes=[c.POINTER(Params),c.c_int]; self.init.restype=None
        self.new=cpu.ggml_threadpool_new
        self.new.argtypes=[c.POINTER(Params)]; self.new.restype=c.c_void_p
        self.free=cpu.ggml_threadpool_free
        self.free.argtypes=[c.c_void_p]; self.free.restype=None
        self.attach=llama.llama_attach_threadpool
        self.attach.argtypes=[c.c_void_p]*3; self.attach.restype=None
        self.detach=llama.llama_detach_threadpool
        self.detach.argtypes=[c.c_void_p]; self.detach.restype=None
        def make(threads,paused=False):
            p=Params(); self.init(c.byref(p),threads)
            p.poll=poll; p.paused=paused; p.strict_cpu=False
            for cpu_id in cpus: p.cpumask[cpu_id]=True
            pool=self.new(c.byref(p))
            if not pool: raise RuntimeError("threadpool creation failed")
            return pool
        self.gen_pool=make(gen_threads,paused=gen_threads!=batch_threads)
        self.batch_pool=self.gen_pool if gen_threads==batch_threads else make(batch_threads)
    def __enter__(self):
        self.model.api.llama_synchronize(self.model.ctx)
        self.attach(self.model.ctx,self.gen_pool,self.batch_pool); self.attached=True
        return self
    def __exit__(self,*exc):
        if self.attached:
            self.model.api.llama_synchronize(self.model.ctx)
            self.detach(self.model.ctx); self.attached=False
        if self.batch_pool and self.batch_pool!=self.gen_pool: self.free(self.batch_pool)
        if self.gen_pool: self.free(self.gen_pool)

from contextlib import contextmanager
@contextmanager
def apply_config(model,config):
    """Complete selected config effective for enclosed work."""
    model.api.llama_set_n_threads(model.ctx,int(config["generation_threads"]),
                                  int(config["batch_threads"]))
    if "affinity" in config:
        cpus=affinity_cpus(cpu_topology(),config["affinity"])
        with Threadpool(model,int(config["generation_threads"]),
                        int(config["batch_threads"]),cpus,int(config.get("poll",50))):
            yield config
    else:
        yield config
