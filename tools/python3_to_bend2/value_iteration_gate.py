"""Independent source-bound iteration fixtures, not production module acceptance."""
from pathlib import Path
import json
from .value_module_gate import run as run_module
from . import native_execution as native
from .proof_gate import version_ready

SOURCE='''def loop(xs):
    total=0
    for x in xs:
        if x == 0:
            continue
        if x < 0:
            break
        total=total+x
    else:
        total=total+100
    return total

def find(data,key):
    for k,v in data.items():
        if k == key:
            return v
    return None

def filtered(xs):
    return [x+1 for x in xs if x>0 if x<5]

def mapping(d):
    return {k:v for k,v in d.items() if v>0}

def scope(xs):
    x=7
    result=[x for x in xs if x>0]
    return x,result

def duplicates(xs):
    return len({x for x in xs if x>0})

def nested(xs):
    total=0
    for x in xs:
        for y in x:
            if y==0: break
            total=total+y
        else:
            total=total+100
    return total

def unpack(xs):
    for a,b in xs:
        return a+b
    return 0

def generator(xs):
    return tuple(x+1 for x in xs if x>0)
'''
CASES=[
    *[('loop',(x,)) for x in [[],[0],[1,2,0],[1,0,2,-1,9],[-1],None]],
    *[('find',(d,k)) for d,k in [({'a':1,'b':2},'a'),({'a':1,'b':2},'b'),({},'a'),({'a':1},'x'),(None,'a')]],
    *[('filtered',(x,)) for x in [[],[-1,0,1,5,2,4],[4,3,2,1],None]],
    *[('mapping',(x,)) for x in [{},{'a':1,'b':-1,'c':2},{'z':0,'a':3},None]],
    *[('scope',(x,)) for x in [[],[-1,1,2]]],
    *[('duplicates',(x,)) for x in [[],[1,1,2,0,-1],None]],
    *[('nested',(x,)) for x in [[],[[],[1,2],[3,0,9]],[[],[0]]]],
    *[('unpack',(x,)) for x in [[],[[1,2]],[[1]],[[1,2,3]]]],
    *[('generator',(x,)) for x in [[],[-1,1,2]]],
]

def run(folder,*,bend='bend',wsl=False,timeout=600,source_only=False):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    path=folder/'fixture.py';path.write_bytes(SOURCE.encode('utf8'))
    ready=False if source_only else version_ready(native.preflight(bend,wsl=wsl),wsl=wsl)
    try:
        row=run_module(path,'value_iteration_fixture.py',folder,bend=bend,wsl=wsl,timeout=timeout,source_only=source_only,ready=ready,cases_override=CASES)
        if not source_only and not ready:row['status']='BLOCKED_BY_TOOLCHAIN'
    except Exception as exc:
        row={'status':'ITERATION_GATE_ERROR','cases':len(CASES),'native_matches':0,'error':str(exc)}
    (folder/'value_module.json').write_text(json.dumps(row,indent=2,ensure_ascii=True)+'\n',encoding='utf8')
    print(f'SHC_VALUE_ITERATION {row["status"]} {row["native_matches"]}/{row["cases"]}',flush=True)
    return row
