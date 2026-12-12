"""Best-effort host sampling; no clock or power settings are changed."""
import subprocess, math
FIELDS=('memory.used','memory.free','temperature.gpu','clocks.current.graphics','clocks.current.memory','utilization.gpu','utilization.memory','power.draw','pstate')
KEYS=('used_bytes','free_bytes','temperature_c','graphics_mhz','memory_mhz','gpu_util_percent','memory_util_percent','power_w','pstate')

def parse(raw):
    fields=raw.strip().split(','); out={}
    if len(fields)!=len(KEYS): return dict(sample_error='GPU_FIELD_COUNT')
    for i,(k,v) in enumerate(zip(KEYS,fields)):
        v=v.strip()
        if k=='pstate': out[k]=v if v.startswith('P') and v[1:].isdigit() else None; continue
        try: n=float(v); out[k]=(int(n*1024**2) if i<2 else n) if math.isfinite(n) and n>=0 else None
        except ValueError: out[k]=None
    return out

def sample_gpu():
    try:
        raw=subprocess.check_output(['nvidia-smi','--id=0','--query-gpu='+','.join(FIELDS),'--format=csv,noheader,nounits'],text=True,timeout=5,stderr=subprocess.DEVNULL)
        return parse(raw)
    except (OSError,subprocess.SubprocessError) as exc:
        return dict(sample_error=type(exc).__name__)


def summarize(path):
    import json
    from statistics import median
    from pathlib import Path
    p=Path(path)
    if not p.is_file(): return dict(status='UNAVAILABLE',samples=0)
    groups={}; count=0; errors=0
    with p.open(encoding='utf-8') as f:
        for line in f:
            s=json.loads(line); count+=1
            if s.get('sample_error'): errors+=1; continue
            key=(s.get('case'),s.get('node'),s.get('phase')); g=groups.setdefault(key,[]); g.append(s)
    def stats(group,k):
        v=[x[k] for x in group if isinstance(x.get(k),(int,float)) and math.isfinite(x[k])]
        return dict(count=len(v),minimum=min(v),median=median(v),maximum=max(v)) if v else None
    return dict(status='AVAILABLE' if groups else 'UNAVAILABLE',samples=count,sample_errors=errors,groups=[dict(case=k[0],node=k[1],phase=k[2],samples=len(g),metrics={name:stats(g,name) for name in KEYS[:-1]},pstates=sorted({x['pstate'] for x in g if x.get('pstate')})) for k,g in groups.items()],note='Host sampling is approximate and may miss short stages; no causal thermal claim.')
