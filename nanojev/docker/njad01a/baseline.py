"""NJAD01D: export a real <=7 GB native Qwen4 text baseline, then benchmark it.
Ablation/pruning control, NOT a qualified affine distillation. No donor writes.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
import numpy as np

MODEL='qwen4:35b-a3b-q4_K_M'
TAG='nanojev-qwen4-baseline:7gb'
CAP=7_000_000_000
# Known donor GGML types: (elements per block, bytes per block).
QUANT={0:(1,4),1:(1,2),6:(32,22),12:(256,144),14:(256,210),30:(1,2)}
SCALARS={0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}
EXPERT=re.compile(r'blk\.(\d+)\.ffn_(gate|up|down)_exps\.weight\Z')
ROUTER=re.compile(r'blk\.(\d+)\.ffn_gate_inp\.weight\Z')
PLE=re.compile(r'(?:per_layer_token_embd\.(?:weight|scale)|blk\.\d+\.ple_.+)\Z')

@dataclass(frozen=True)
class KV:
    key:str
    kind:int
    raw:bytes
    value:object=None

@dataclass(frozen=True)
class Tensor:
    name:str
    shape:tuple
    kind:int
    offset:int
    @property
    def size(self):
        if self.kind not in QUANT: raise ValueError('Unsupported GGML type '+str(self.kind))
        b,n=QUANT[self.kind]
        if not self.shape or self.shape[0]%b: raise ValueError('Invalid quantized row: '+self.name)
        return math.prod(self.shape)//b*n

@dataclass
class Header:
    kv:dict
    tensors:list
    align:int
    data_start:int

def exact(f,n):
    out=f.read(n)
    if len(out)!=n: raise ValueError('Truncated GGUF')
    return out

def unpack(f,fmt): return struct.unpack('<'+fmt,exact(f,struct.calcsize('<'+fmt)))[0]
def pack(fmt,x): return struct.pack('<'+fmt,x)
def textbytes(s):
    b=s.encode('utf-8');return pack('Q',len(b))+b

def string(f):
    n=unpack(f,'Q')
    if n>64*1024*1024: raise ValueError('GGUF string exceeds safety limit')
    return exact(f,n).decode('utf-8')

def skip_value(f,typ,decode=False):
    if typ in SCALARS:
        fmt=SCALARS[typ]
        if decode:return unpack(f,fmt)
        f.seek(struct.calcsize('<'+fmt),1);return None
    if typ==8:
        if decode:return string(f)
        n=unpack(f,'Q');f.seek(n,1);return None
    if typ==9:
        item=unpack(f,'I');n=unpack(f,'Q')
        if n>10_000_000 or item not in (*SCALARS,8): raise ValueError('Unsupported GGUF metadata array')
        if item in SCALARS:f.seek(n*struct.calcsize('<'+SCALARS[item]),1)
        else:
            for _ in range(n):skip_value(f,item)
        return None
    raise ValueError('Unsupported GGUF metadata type '+str(typ))

def align(n,a):return (n+a-1)//a*a

def read_header(path):
    size=path.stat().st_size
    with path.open('rb') as f:
        if exact(f,4)!=b'GGUF' or unpack(f,'I')!=3:raise ValueError('Expected little-endian GGUF v3')
        nt,nk=unpack(f,'Q'),unpack(f,'Q')
        if not 0<nt<=100_000 or nk>100_000:raise ValueError('Invalid GGUF counts')
        kv={}
        for _ in range(nk):
            start=f.tell();key=string(f);typ=unpack(f,'I');value=skip_value(f,typ,True);end=f.tell()
            if key in kv or end>size or end>128*1024*1024:raise ValueError('Invalid GGUF metadata')
            f.seek(start);raw=exact(f,end-start);kv[key]=KV(key,typ,raw,value)
        tensors=[];names=set()
        for _ in range(nt):
            name=string(f);nd=unpack(f,'I')
            if not 1<=nd<=4 or name in names:raise ValueError('Invalid tensor header')
            shape=tuple(unpack(f,'Q') for _ in range(nd));kind=unpack(f,'I');off=unpack(f,'Q')
            if not all(shape):raise ValueError('Zero tensor dimension')
            tensors.append(Tensor(name,shape,kind,off));names.add(name)
        a=int(kv['general.alignment'].value) if 'general.alignment' in kv else 32
        if a<1 or a>4096 or a&(a-1):raise ValueError('Invalid GGUF alignment')
        data=align(f.tell(),a)
    end=0
    for t in sorted(tensors,key=lambda t:t.offset):
        if t.offset%a or t.offset<end or data+t.offset+t.size>size:raise ValueError('Invalid tensor bounds: '+t.name)
        end=t.offset+t.size
    return Header(kv,tensors,a,data)

def scalar(kv,key):
    if key not in kv:raise ValueError('Missing metadata '+key)
    return kv[key].value

def set_scalar(kv,key,value):
    old=kv[key]
    if old.kind not in SCALARS and old.kind!=8:raise ValueError('Not a scalar: '+key)
    data=textbytes(value) if old.kind==8 else pack(SCALARS[old.kind],value)
    kv[key]=KV(key,old.kind,textbytes(key)+pack('I',old.kind)+data,value)

def serialize(kv,tensors,a):
    out=bytearray(b'GGUF'+pack('I',3)+pack('Q',len(tensors))+pack('Q',len(kv)))
    for v in kv.values():out+=v.raw
    for t in tensors:
        out+=textbytes(t.name)+pack('I',len(t.shape))+b''.join(pack('Q',v) for v in t.shape)+pack('I',t.kind)+pack('Q',t.offset)
    out+=bytes(align(len(out),a)-len(out));return out

def layout(h,k):
    arch=scalar(h.kv,'general.architecture')
    if arch!='qwen4exp':raise ValueError('Expected qwen4exp architecture, got '+str(arch))
    n=int(scalar(h.kv,arch+'.expert_count'));used=int(scalar(h.kv,arch+'.expert_used_count'))
    if not used<=k<=n:raise ValueError('Expert count below active count or above donor')
    kv=dict(h.kv)
    # Current upstream qwen4exp loader treats the entire PLE metadata group as optional.
    for key in list(kv):
        if key.startswith(arch+'.ple.') or key==arch+'.embedding_length_per_layer_input':del kv[key]
    set_scalar(kv,arch+'.expert_count',k)
    if 'general.name' in kv:set_scalar(kv,'general.name',f'NanoJev Qwen4 native {k}-expert no-PLE control')
    if 'general.size_label' in kv:set_scalar(kv,'general.size_label',f'{k}E-ablation')
    out=[];offset=0;layers={};routers={};removed=[]
    for t in h.tensors:
        if PLE.fullmatch(t.name):removed.append(t.name);continue
        ex=EXPERT.fullmatch(t.name);rt=ROUTER.fullmatch(t.name)
        if ex or rt:
            layer=int((ex or rt)[1]);nd=3 if ex else 2
            if len(t.shape)!=nd or t.shape[-1]!=n or (rt and t.kind!=0):raise ValueError('Unexpected expert/router layout '+t.name)
            if ex:layers.setdefault(layer,{})[ex[2]]=t.shape
            else:routers[layer]=t.shape
            t=replace(t,shape=(*t.shape[:-1],k))
        elif 'ffn_' in t.name and ('_exps' in t.name or 'gate_inp' in t.name and 'shexp' not in t.name):
            raise ValueError('Unrecognized routed expert tensor '+t.name)
        offset=align(offset,h.align);t=replace(t,offset=offset);out.append(t);offset+=t.size
    blocks=int(scalar(h.kv,arch+'.block_count'))
    if set(layers)!=set(range(blocks)) or set(routers)!=set(layers) or any(set(s)!={'gate','up','down'} for s in layers.values()):raise ValueError('Incomplete routed expert layout')
    for i,g in layers.items():
        hidden,mid,_=g['gate']
        if g['up']!=(hidden,mid,n) or g['down']!=(mid,hidden,n) or routers[i]!=(hidden,n):raise ValueError('Incompatible expert/router shapes at layer '+str(i))
    if not removed or 'per_layer_token_embd.weight' not in removed:raise ValueError('Expected PLE tensor absent')
    head=serialize(kv,out,h.align)
    return head,out,len(head)+offset,removed

def choose_count(h,cap):
    n=int(scalar(h.kv,'qwen4exp.expert_count'));used=int(scalar(h.kv,'qwen4exp.expert_used_count'))
    # Keep expert counts in multiples of the active count for conventional kernel layouts.
    lo,hi=1,n//used;best=None
    while lo<=hi:
        mid=(lo+hi)//2;k=mid*used;result=layout(h,k)
        if result[2]<=cap:best=(k,result);lo=mid+1
        else:hi=mid-1
    if best is None:raise ValueError('Budget cannot accommodate even active experts')
    return best

def select_router_rows(rows,k):
    # Greedy angular coverage. This is a weight-only pruning heuristic, not actual routing frequency.
    norms=np.linalg.norm(rows.astype(np.float64),axis=1)
    if not np.isfinite(rows).all() or len(rows)<k:raise ValueError('Invalid router rows')
    u=rows.astype(np.float64)/np.maximum(norms[:,None],1e-12)
    sim=u@u.T
    chosen=[int(np.argmax(norms))];covered=sim[chosen[0]].copy()
    while len(chosen)<k:
        covered[chosen]=np.inf
        j=int(np.argmin(covered));chosen.append(j)
        covered=np.maximum(covered,sim[j])
    return sorted(chosen)

def copy_range(src,dst,offset,count):
    src.seek(offset)
    while count:
        n=min(count,8*1024*1024);dst.write(exact(src,n));count-=n

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def export(src,dst,cap,progress=print):
    h=read_header(src);k,(header,tensors,size,removed)=choose_count(h,cap)
    if dst.exists() or dst.with_suffix('.partial').exists():raise FileExistsError(str(dst))
    if shutil.disk_usage(dst.parent).free<size+128*1024*1024:raise OSError('Insufficient free disk space for candidate')
    before=src.stat();original={t.name:t for t in h.tensors};selected={}
    with src.open('rb') as f:
        for t in h.tensors:
            rt=ROUTER.fullmatch(t.name)
            if rt:
                f.seek(h.data_start+t.offset);rows=np.frombuffer(exact(f,t.size),dtype='<f4').reshape(t.shape[-1],t.shape[0]);selected[int(rt[1])]=select_router_rows(rows,k)
        tmp=dst.with_suffix('.partial')
        try:
            with tmp.open('xb') as out:
                out.write(header)
                for i,t in enumerate(tensors):
                    old=original[t.name];target=len(header)+t.offset
                    if out.tell()>target:raise ValueError('Writer layout mismatch')
                    out.write(bytes(target-out.tell()));m=EXPERT.fullmatch(t.name) or ROUTER.fullmatch(t.name)
                    if m:
                        stride=old.size//old.shape[-1]
                        for e in selected[int(m[1])]:copy_range(f,out,h.data_start+old.offset+stride*e,stride)
                    else:copy_range(f,out,h.data_start+old.offset,old.size)
                    if out.tell()!=target+t.size:raise ValueError('Writer tensor size mismatch')
                    if i%64==0:progress(f'NJAD01D export tensors {i+1}/{len(tensors)} bytes={out.tell()}',flush=True)
                out.flush()
            if tmp.stat().st_size!=size or size>cap:raise ValueError('Actual size mismatch')
            check=read_header(tmp)
            if check.tensors!=tensors or int(scalar(check.kv,'qwen4exp.expert_count'))!=k:raise ValueError('Written header mismatch')
            after=src.stat()
            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Donor changed during export')
            tmp.rename(dst)
        except BaseException:
            tmp.unlink(missing_ok=True);raise
    return dict(actual_file_bytes=dst.stat().st_size,actual_file_sha256=sha(dst),target_bytes=cap,retained_experts_per_layer=k,
                donor_experts_per_layer=int(scalar(h.kv,'qwen4exp.expert_count')),active_experts=int(scalar(h.kv,'qwen4exp.expert_used_count')),
                retained_expert_ids={str(i):v for i,v in selected.items()},removed_ple_tensors=removed,artifact=str(dst),
                primary_donor_bytes=before.st_size,primary_storage_ratio=before.st_size/dst.stat().st_size)

def save(path,r):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(r,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)

def ollama_paths(model):
    result=subprocess.check_output(['ollama','show',model,'--modelfile'],text=True,encoding='utf-8',timeout=60)
    paths=[Path(m[1].strip().strip('"')).resolve() for m in re.finditer(r'^FROM\s+([^\r\n]+)',result,re.M)]
    if not paths or not all(p.is_file() for p in paths):raise ValueError('Ollama model paths could not be resolved')
    return paths,result

def request(path,payload=None,timeout=60):
    req=urllib.request.Request('http://127.0.0.1:11434'+path,data=None if payload is None else json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=timeout) as r:return json.load(r)

def ensure_new_tag(tag):
    if not re.fullmatch(r'nanojev-qwen4-baseline:[a-z0-9_-]+',tag):raise ValueError('Use a dedicated nanojev-qwen4-baseline tag')
    names={m.get('name',m.get('model')) for m in request('/api/tags').get('models',[])}
    if tag in names:raise ValueError('Candidate tag already exists; choose another --tag or remove it explicitly')

def register(dst,tag,original,report):
    ensure_new_tag(tag)
    # Preserve text prompting metadata from donor; no FROM references to original blobs.
    directives=[line for line in original.splitlines() if re.match(r'^(TEMPLATE|RENDERER|PARSER|PARAMETER)\s',line) and not re.match(r'^PARAMETER\s+draft_',line)]
    # The observed donor template is single-line. Refuse multiline rather than miscopy.
    if any(line.startswith('TEMPLATE') and '"""' in line for line in directives):raise ValueError('Multiline donor template not supported by this importer')
    mf=dst.parent/'Modelfile';mf.write_text('FROM '+json.dumps(str(dst).replace('\\','/'))+'\n'+'\n'.join(directives)+'\n',encoding='utf-8')
    # Ollama may store a second physical copy. Never write directly to its blob store.
    subprocess.run(['ollama','create',tag,'-f',str(mf)],check=True,timeout=3600)
    report['candidate_tag']=tag
    paths,_=ollama_paths(tag);source_digest=report['actual_file_sha256']
    weights=[p for p in paths if p.stat().st_size==report['actual_file_bytes'] and sha(p)==source_digest]
    if len(paths)!=1 or len(weights)!=1:raise ValueError('Imported model is not the single exact exported weight file')
    report.update(candidate_tag=tag,installed_weight_paths=[str(p) for p in paths],installed_weight_bytes=sum(p.stat().st_size for p in paths),installed_weight_identity_verified=True)

def qualify(root,model,tag,args,report,path):
    source=root/'tools/lra03c1c_model_qualification.py'
    spec=importlib.util.spec_from_file_location('lra03c1c',source);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    report['qualification']={'settings':{'num_ctx':args.num_ctx,'num_predict':args.num_predict,'think':args.think,'seed':args.seed},'results':[],'summary':{}}
    q=report['qualification']
    # Unload each tested tag, not unrelated models; benchmark sequentially.
    for m in (model,tag):
        try:
            for case in mod.CASES:
                result=mod.run_case(m,case,args);q['results'].append(result);save(path,report)
            try:
                ps=request('/api/ps')
                q.setdefault('ollama_residency_snapshot',{})[m]=[v for v in ps.get('models',[]) if m in (v.get('name'),v.get('model'))]
            except Exception as exc:q.setdefault('residency_errors',[]).append(str(exc))
        finally:
            try:request('/api/chat',{'model':m,'messages':[],'stream':False,'keep_alive':0},30)
            except Exception as exc:q.setdefault('unload_errors',[]).append(str(exc))
        rows=[r for r in q['results'] if r['model']==m]
        q['summary'][m]=dict(correct=sum(r.get('correct',0) for r in rows),total=sum(r.get('total',0) for r in rows),
                            completed=len(rows),valid_completed=sum(r.get('done') is True and 'final_content' in r for r in rows),
                            stopped=sum(r.get('done_reason')=='stop' for r in rows),strict_passed_cases=sum(r.get('strict_pass',False) for r in rows),
                            tokens_per_second=[r.get('eval_tokens_per_second') for r in rows],wall_seconds=sum(r['wall_seconds'] for r in rows))
        save(path,report)
    donor,candidate=q['summary'][model],q['summary'][tag]
    report['retention_on_smoke_battery']=candidate['correct']/donor['correct'] if donor['correct'] and donor['valid_completed']==len(mod.CASES) and candidate['valid_completed']==len(mod.CASES) else None
    report['full_model_99_percent_certified']=False # only 16 scored fields: insufficient for a general 99% claim
    return all(q['summary'][m]['valid_completed']==len(mod.CASES) for m in (model,tag))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[3]);p.add_argument('--model',default=MODEL);p.add_argument('--tag',default=TAG)
    p.add_argument('--blob',type=Path,help='Explicit primary GGUF (export-only)');p.add_argument('--export-only',action='store_true')
    p.add_argument('--num-ctx',type=int,default=16384);p.add_argument('--num-predict',type=int,default=8192);p.add_argument('--timeout',type=int,default=1800);p.add_argument('--seed',type=int,default=301);p.add_argument('--think',choices=('on','off'),default='on')
    args=p.parse_args();root=args.root.resolve()
    if args.blob and not args.export_only:p.error('--blob requires --export-only; normal run uses installed donor identity')
    if min(args.num_ctx,args.num_predict,args.timeout)<=0:p.error('Limits must be positive')
    out=root/'runtime/reports/nanojev-ad/NJAD01D'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S%fZ');out.mkdir(parents=True,exist_ok=False);path=out/'report.json'
    r=dict(schema='nanojev.ad01d.native_baseline.v1',status='RUNNING',model=args.model,target_bytes=CAP,scope='complete text-generation native pruning/PLE ablation control; no affine approximation; vision auxiliary excluded',production_modified=False,full_model_99_percent_certified=False)
    print('NJAD01D REPORT',path,flush=True);save(path,r)
    try:
        if args.blob:paths,original=[args.blob.resolve()],''
        else:paths,original=ollama_paths(args.model)
        source=max(paths,key=lambda p:p.stat().st_size)
        r['donor_paths']=[str(p) for p in paths];r['donor_all_blob_bytes']=sum(p.stat().st_size for p in paths)
        if not args.export_only:
            ensure_new_tag(args.tag)
            # Conservative disk preflight for staged and imported copies.
            if shutil.disk_usage(out).free<2*CAP+512*1024*1024:raise OSError('Need space for both GGUF export and possible Ollama copy; use --export-only for one copy')
        dst=out/'qwen4-baseline-7gb.gguf';r.update(export(source,dst,CAP));r['status']='EXPORTED_NOT_RUN';save(path,r)
        print('NJAD01D EXPORTED',dst,r['actual_file_bytes'],'bytes',flush=True)
        if not args.export_only:
            register(dst,args.tag,original,r);r['status']='IMPORTED_NOT_QUALIFIED';save(path,r)
            r['status']='BASELINE_MEASURED' if qualify(root,args.model,args.tag,args,r,path) else 'BASELINE_INFERENCE_INCOMPLETE'
        save(path,r);print('NJAD01D',r['status'],flush=True);return 0 if r['status'] in ('EXPORTED_NOT_RUN','BASELINE_MEASURED') else 1
    except Exception as exc:
        r.update(status='BLOCKED' if 'actual_file_bytes' in r else 'FAIL',error_type=type(exc).__name__,error=str(exc));save(path,r);print('NJAD01D',r['status'],exc,flush=True);return 1

if __name__=='__main__':raise SystemExit(main())
