"""SHC01–05 compiler feature differential gate (not service certification).

Only fixed, compiler-owned fixtures are executed by the Python oracle. The
Bend compiler receives their source, never the oracle answer. Retain every
actual ELF, source, result and failure, and continue after a failed case.
No production imports, network use, Python runtime fallback or deployments.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

from . import translate, native_execution as native
from .build import build
from .project import ProjectLinker
from .json_decode import REJECTION
from .proof_gate import version_ready


CASES = (
    ('01_package_runtime_state', 'SHC01', {
        'pkg/__init__.py': 'from .counter import increment, BASE\nOFFSET=BASE**2\n',
        'pkg/counter.py': '''BASE=3
count=2
def increment(n:int)->int:
    global count
    count=count+n
    return count
''',
        'entry.py': '''from pkg import OFFSET, increment
from pkg.counter import increment as again
def main()->int:
    first=increment(2)
    second=again(3)
    return OFFSET+first*10+second
''',
    }, False),
    ('02_module_alias', 'SHC01', {'entry.py': '''items=[1,2]
alias=items
base=2
scale=base*4
def add(n:int)->int:
    alias.append(n)
    return len(items)
def main()->int:
    return add(3)+len(alias)+scale
'''}, False),
    ('03_tuple_exception_success', 'SHC02', {'entry.py': '''def work(x:int)->int:
    if x==0: raise ValueError('zero')
    return x
def main()->int:
    a=0
    try:
        a=work(2)
    except (ValueError,TypeError):
        a=7
    else:
        a=a+1
    finally:
        b=4
    return a+b
'''}, False),
    ('04_tuple_exception_failure', 'SHC02', {'entry.py': '''def work(x:int)->int:
    if x==0: raise TypeError('zero')
    return x
def main()->int:
    a=0
    try:
        a=work(0)
    except (ValueError,TypeError):
        a=7
    else:
        a=a+1
    finally:
        b=4
    return a+b
'''}, False),
    ('05_pure_outcome_with_io', 'SHC02+04', {'entry.py': '''import json
def check(x:int)->int:
    if x==0: raise ValueError('bad')
    return x
def codec(raw:str)->str:
    data=json.loads(raw)
    return json.dumps(data,sort_keys=True)
def main()->str:
    try:
        n=check(0)
    except (ValueError,TypeError):
        n=7
    return codec(str(n))
'''}, False),
    ('06_managed_lock', 'SHC03', {'entry.py': '''import threading
def main()->int:
    lock=threading.Lock()
    alias=lock
    value=1
    with alias:
        value+=2
    with lock:
        return value+4
'''}, False),
    ('07_helper_json', 'SHC04', {'entry.py': '''import json
def codec(raw:str)->str:
    data=json.loads(raw)
    return json.dumps(data,sort_keys=True)
def main()->str:
    return codec('{"b":2,"a":[3,true,null]}')
'''}, False),
    ('08_helper_json_rejection', 'SHC04', {'entry.py': '''import json
def codec(raw:str)->str:
    return json.dumps(json.loads(raw))
def main()->str:
    return codec('{"a":')
'''}, True),
    ('09_ordered_call_binding', 'SHC05', {'entry.py': '''def tick(xs:list[int],v:int)->int:
    xs.append(v)
    return len(xs)
def combine(a:int,/,b:int=2,*,c:int=3)->int:
    return a+10*b+c
def main()->int:
    xs=[0]
    v=combine(1,c=tick(xs,10),b=tick(xs,20))
    return v*100+xs[1]+xs[2]*2+combine(2)
'''}, False),
    ('10_closure_alias', 'SHC05', {'entry.py': '''def main()->int:
    items=[1,2]
    def push(x:int)->int:
        items.append(x)
        return x
    a=push(3)
    return a+len(items)
'''}, False),
    ('11_closure_text', 'SHC05', {'entry.py': '''def main()->str:
    prefix='first'
    def join(s:str)->str:
        return prefix+s
    prefix='second'
    return join('!')
'''}, False),
    ('12_dataclass_defaults', 'SHC05', {'entry.py': '''from dataclasses import dataclass
@dataclass
class Point:
    x:int
    y:int=7
def main()->int:
    p=Point(3)
    q=Point(y=5,x=2)
    return p.x+p.y+q.x+q.y
'''}, False),
)

ORACLE = r'''
import runpy, sys, json
from pathlib import Path
entry=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(entry.parent))
try:
    fn=runpy.run_path(str(entry),run_name='compiler_fixture')['main']
    print(fn())
except json.JSONDecodeError:
    print('ORACLE_JSON_DECODE_ERROR',file=sys.stderr)
    sys.exit(1)
'''
RUN_ELF = r'''
set -eu
expected=$2
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/program"
test "$(sha256sum "$work/program" | cut -d ' ' -f 1)" = "$expected"
chmod 700 "$work/program"
cd "$work"
"$work/program"
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def captured(proc):
    return {'exit': proc.returncode, 'stdout': proc.stdout.replace('\r\n','\n'),
            'stderr': proc.stderr.replace('\r\n','\n')}


def compare(oracle, actual, rejects):
    if rejects:
        return (oracle['exit']==1 and oracle['stdout']=='' and
                oracle['stderr'].strip()=='ORACLE_JSON_DECODE_ERROR' and
                actual['exit']==1 and actual['stdout']=='' and
                actual['stderr'].strip() in (REJECTION,'Error: '+REJECTION))
    return (oracle['exit']==0 and actual['exit']==0 and not oracle['stderr']
            and not actual['stderr'] and oracle['stdout']==actual['stdout'])


def run(folder, *, bend='bend', wsl=False, timeout=600, source_only=False):
    folder=Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=False)
    result={'schema':'py3-bend2.shc01-05-feature-gate.v1','cases':[],
            'status':'INCOMPLETE','scope':'FIXED_FEATURE_DIFFERENTIALS_NOT_FULL_PYTHON_OR_SERVICE_SEMANTICS'}
    path=folder/'report.json'
    def save():
        path.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    readiness=None if source_only else native.preflight(bend,wsl=wsl)
    result['toolchain']='NOT_REQUESTED' if readiness is None else readiness.detail
    for name,area,files,rejects in CASES:
        row={'case':name,'area':area,'status':'INCOMPLETE','source_sha256':{}}
        result['cases'].append(row)
        base=folder/name
        try:
            print('SHC_FEATURE '+name+' BEGIN',flush=True)
            for rel,text in files.items():
                file=base/rel;file.parent.mkdir(parents=True,exist_ok=True)
                file.write_bytes(text.encode('utf-8'));row['source_sha256'][rel]=sha(file.read_bytes())
            entry=base/'entry.py';project=base if len(files)>1 else None
            row['oracle']=captured(subprocess.run([sys.executable,'-I','-c',ORACLE,str(entry)],cwd=base,capture_output=True,text=True,encoding='utf-8',timeout=min(timeout,30)))
            o=row['oracle']
            if (rejects and not (o['exit']==1 and o['stderr'].strip()=='ORACLE_JSON_DECODE_ERROR')) or (not rejects and (o['exit'] or o['stderr'])):
                row['status']='ORACLE_FAILED'
            elif source_only or not version_ready(readiness,wsl=wsl):
                linker=ProjectLinker(base,entry) if project else None
                code=translate(linker.flatten() if linker else files['entry.py'],str(entry),show_return=True)
                if linker:linker.check_unchanged()
                (base/'program.bend').write_bytes(code.encode('utf-8'))
                row['bend_sha256']=sha(code.encode('utf-8'))
                row['status']='EMITTED_NATIVE_NOT_REQUESTED' if source_only else 'EMITTED_NATIVE_UNAVAILABLE'
            else:
                built=build(entry,base/'build',project_root=project,bend=bend,wsl=wsl,timeout=timeout,show_return=True,deployment='repository')
                row['build']=built
                if built['status']!='NATIVE_BUILT':
                    row['status']='BUILD_FAILED'
                else:
                    elf=base/'build'/built['binary_file'];data=elf.read_bytes()
                    if sha(data)!=built['binary_sha256']:raise ValueError('native artifact fingerprint mismatch')
                    if wsl:
                        proc=native._wsl(RUN_ELF,bend,built['binary_sha256'],source=data,timeout=timeout)
                    else:
                        proc=subprocess.run([str(elf)],cwd=base,capture_output=True,text=True,encoding='utf-8',timeout=timeout)
                    row['actual']=captured(proc)
                    row['status']='NATIVE_MATCH' if compare(o,row['actual'],rejects) else 'DIFFERENTIAL_FAILED'
            if any(sha((base/rel).read_bytes())!=expected for rel,expected in row['source_sha256'].items()):
                row['status']='INPUT_CHANGED'
        except Exception as exc:
            row['error']=str(exc);row['status']='ERROR'
        print('SHC_FEATURE '+name+' '+row['status'],flush=True)
        if row['status'] not in ('NATIVE_MATCH','EMITTED_NATIVE_NOT_REQUESTED','EMITTED_NATIVE_UNAVAILABLE'):
            print('SHC_FEATURE_DETAIL '+json.dumps(row,ensure_ascii=True),flush=True)
        save()
    statuses=[r['status'] for r in result['cases']]
    if all(s=='NATIVE_MATCH' for s in statuses):result['status']='NATIVE_DIFFERENTIAL_PASS'
    elif all(s=='EMITTED_NATIVE_NOT_REQUESTED' for s in statuses):result['status']='SOURCE_EMISSION_PASS_NATIVE_NOT_REQUESTED'
    elif all(s=='EMITTED_NATIVE_UNAVAILABLE' for s in statuses):result['status']='SOURCE_EMISSION_PASS_NATIVE_UNAVAILABLE'
    else:result['status']='FAILED_OR_INCOMPLETE'
    result['native_matches']=statuses.count('NATIVE_MATCH')
    result['total']=len(statuses)
    save()
    print('SHC_FEATURE_GATE '+result['status']+' '+str(result['native_matches'])+'/'+str(result['total']),flush=True)
    return result
