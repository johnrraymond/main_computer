"""Persistent, content-verified cache of passed SC25B 20x prechecks.
Calibration targets are intentionally outside the cached evidence identity.
"""
from __future__ import annotations
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

SCHEMA='nanojev.sc25.precheck-cache.v1'
DIRS=('precheck-math','precheck-20x')
REQUIRED=('precheck-math/initial.json','precheck-math/records.jsonl',
          'precheck-20x/game/initial.json','precheck-20x/game/records.jsonl')
IDENTITY_FIELDS=('model','revision','tokenizer','device','dtype','torch')


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def runtime_identity(reader,args):
    identity=reader.identity
    if not isinstance(identity,dict) or not all(isinstance(identity.get(k),str) and identity[k] for k in IDENTITY_FIELDS):
        return None  # Unidentified/mock readers cannot share persistent receipts.
    torch=reader.torch
    deps={}
    for pkg in ('transformers','tokenizers','numpy','safetensors'):
        deps[pkg]=importlib.metadata.version(pkg)
    runtime=dict(python=platform.python_version(),platform=platform.platform(),machine=platform.machine(),
                 packages=deps,threads=torch.get_num_threads(),interopThreads=torch.get_num_interop_threads(),
                 float32MatmulPrecision=torch.get_float32_matmul_precision(),
                 deterministic=torch.are_deterministic_algorithms_enabled(),
                 node=subprocess.check_output(['node','--version'],text=True,timeout=10).strip())
    if identity['device']=='cuda':
        cuda=torch.cuda; p=cuda.get_device_properties(cuda.current_device())
        runtime['cuda']=dict(device=p.name,capability=[p.major,p.minor],memory=p.total_memory,
            cudaVersion=torch.version.cuda,allowTF32=torch.backends.cuda.matmul.allow_tf32)
    return dict(model=identity,runtime=runtime)


def binding(args,plan,report,reader,*,source_names,reference_row,design,supplemental):
    runtime=runtime_identity(reader,args)
    if runtime is None:return None
    # Deliberately excludes requested targets, duration, arms, manual control,
    # pair budget and tolerance: the precheck does not consume them.
    return json.loads(canonical(dict(schema=SCHEMA,seed=args.seed,scenario=args.scenario,rounds=3,width=4,
        dials={k:float(v) for k,v in plan['dials'].items()},referenceGain=20,
        referenceRow=reference_row,design=design,supplemental=supplemental,
        identity=runtime,nativeLaw=report['nativeLaw'],mathematicalSources=report['mathematicalSources'],
        precheckSources={k:report['runnerSources'][k] for k in source_names})))


def manifest(root):
    entries={}
    for name in DIRS:
        folder=root/name
        if folder.is_symlink() or not folder.is_dir():raise ValueError('Missing cache evidence directory '+name)
        for p in sorted(folder.rglob('*')):
            if p.is_symlink():raise ValueError('Symlink in precheck evidence')
            if p.is_file():entries[p.relative_to(root).as_posix()]=dict(size=p.stat().st_size,sha256=sha(p))
            elif not p.is_dir():raise ValueError('Nonregular precheck evidence')
    if not all(name in entries and entries[name]['size']>0 for name in REQUIRED):raise ValueError('Missing native precheck receipts')
    return entries


def initial_matches(root,initial):
    return all(json.loads((root/name).read_text(encoding='utf-8'))==initial for name in
               ('precheck-math/initial.json','precheck-20x/game/initial.json'))


def accepted(pre,control,validate):
    return (control['modelCalls']==0 and control['replayTransitions']==57
            and pre['modelCalls']==274 and bool(validate(pre,control)))


def load(cache,identity,root,validate):
    """Return validated evidence plus metadata, or a miss. No forward calls."""
    key=digest(identity); bucket=cache/key
    try:
        pointer=json.loads((bucket/'current.json').read_text(encoding='utf-8'))
        generation=pointer['generation']
        if not isinstance(generation,str) or len(generation)!=32 or any(c not in '0123456789abcdef' for c in generation):raise ValueError('Invalid cache generation')
        entry=bucket/generation
        if bucket.is_symlink() or entry.is_symlink():raise ValueError('Symlinked cache entry')
        raw=(entry/'evidence.json').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=pointer['sha256']:raise ValueError('Evidence hash mismatch')
        data=json.loads(raw)
        if data['binding']!=identity or data['key']!=key:raise ValueError('Cache identity mismatch')
        if data['files']!=manifest(entry):raise ValueError('Native receipt hash mismatch')
        pre,control,initial=data['precheck'],data['control'],data['initial']
        if not initial_matches(entry,initial) or not accepted(pre,control,validate):raise ValueError('Cached precheck failed current gate')
        # Stage copies before placing them in a fresh run; immutable generations
        # remain available even if another process refreshes the pointer.
        with tempfile.TemporaryDirectory(prefix='.precheck-copy-',dir=root) as temp:
            staged=Path(temp)
            for name in DIRS:shutil.copytree(entry/name,staged/name)
            if manifest(staged)!=data['files']:raise ValueError('Copied receipt hash mismatch')
            if any((root/name).exists() for name in DIRS):raise RuntimeError('Run precheck directories already exist')
            for name in DIRS:(staged/name).rename(root/name)
        return (pre,control,initial),dict(status='HIT',key=key,generation=generation,entry=str(entry))
    except FileNotFoundError:
        reason='NO_COMPLETE_ENTRY'
    except (OSError,ValueError,KeyError,TypeError,AttributeError,RuntimeError) as exc:
        reason=f'{type(exc).__name__}: {exc}'
    # A partial copy is never overwritten or treated as fresh evidence.
    if any((root/name).exists() for name in DIRS):raise RuntimeError('PRECHECK_CACHE_PARTIAL_COPY')
    return None,dict(status='MISS',key=key,reason=reason)


def store(cache,identity,root,pre,control,initial,validate):
    """Publish only a complete passed receipt; keep old generations intact."""
    if not accepted(pre,control,validate) or not initial_matches(root,initial):raise ValueError('Cannot cache unpassed precheck')
    key=digest(identity); bucket=cache/key;bucket.mkdir(parents=True,exist_ok=True)
    if bucket.is_symlink():raise ValueError('Symlinked cache bucket')
    generation=uuid.uuid4().hex; entry=bucket/generation
    files=manifest(root)
    with tempfile.TemporaryDirectory(prefix='.precheck-write-',dir=bucket) as temp:
        staged=Path(temp)/generation;staged.mkdir()
        for name in DIRS:shutil.copytree(root/name,staged/name)
        if manifest(staged)!=files:raise ValueError('Cache copy hash mismatch')
        data=dict(binding=identity,key=key,precheck=pre,control=control,initial=initial,files=files)
        raw=canonical(data);(staged/'evidence.json').write_bytes(raw)
        staged.rename(entry)
        pointer=Path(temp)/'current.json';pointer.write_bytes(canonical(dict(generation=generation,sha256=hashlib.sha256(raw).hexdigest())))
        os.replace(pointer,bucket/'current.json')
    return dict(status='STORED',key=key,generation=generation,entry=str(entry))


def get_or_run(cache,identity,root,reader,produce,validate,*,refresh=False):
    """Reuse a passed matching receipt or execute the existing producer once.
    Cache I/O failure is reported; an otherwise passing live gate is not lost.
    """
    start=reader.calls
    if identity is None:info=dict(status='BYPASS',reason='UNIDENTIFIED_RUNTIME')
    elif refresh:
        key=digest(identity);info=dict(status='MISS',key=key,reason='FORCED_REFRESH')
        pointer=cache/key/'current.json'
        # A forced rerun revokes the active pointer, but never deletes the
        # previous evidence. A failed refreshed gate cannot reactivate it.
        try:pointer.rename(pointer.with_name('retired-'+uuid.uuid4().hex+'.json'))
        except FileNotFoundError:pass
    else:
        hit,info=load(cache,identity,root,validate)
        if hit is not None:
            if reader.calls!=start:raise RuntimeError('CACHE_HIT_INFERENCE_DRIFT')
            return *hit,0,info
    print('SC25 PRECHECK CACHE',info['status'],info.get('reason',''),flush=True)
    pre,control,initial=produce(); actual=reader.calls-start
    if actual!=pre['modelCalls']:raise RuntimeError('PRECHECK_CALL_ACCOUNTING_DRIFT')
    if identity is not None and accepted(pre,control,validate):
        try:info['publication']=store(cache,identity,root,pre,control,initial,validate)
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:info['publication']=dict(status='NOT_STORED',reason=f'{type(exc).__name__}: {exc}')
    return pre,control,initial,actual,info
