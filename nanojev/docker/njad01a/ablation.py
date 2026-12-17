"""NJAD01D2: controlled, direct-GGUF ablation; one temporary weight file at a time."""
from __future__ import annotations
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import numpy as np
import baseline as b
import baseline_in_situ as direct

ARCH='qwen4exp'
PROBES=(('arithmetic','Two plus two equals',r'^(?:4|four)\b'),
        ('capital','The capital of France is',r'^Paris\b'),
        ('sequence','1, 2, 3, 4,',r'^5\b'))
CHAT=(('arithmetic','Answer with only the number: What is 2 + 2?',r'^4[.!]?$'),
      ('capital','Answer with only the city name: What is the capital of France?',r'^Paris[.!]?$'),
      ('sequence','Answer with only the next number: 1, 2, 3, 4, ?',r'^5[.!]?$'))


def layout(h,k,remove_ple):
    # Original layout performs architecture, router and expert shape checks.
    stripped,ts,size,removed=b.layout(h,k)
    if remove_ple:return stripped,ts,size,removed
    kv=dict(h.kv);b.set_scalar(kv,ARCH+'.expert_count',k)
    if 'general.name' in kv:b.set_scalar(kv,'general.name',f'NanoJev Qwen4 native {k}-expert PLE-preserved control')
    if 'general.size_label' in kv:b.set_scalar(kv,'general.size_label',f'{k}E-ple-ablation')
    changed={t.name:t for t in ts};out=[];offset=0
    for old in h.tensors:
        t=changed.get(old.name,old);t=replace(t,offset=b.align(offset,h.align));out.append(t);offset=t.offset+t.size
    head=b.serialize(kv,out,h.align)
    return head,out,len(head)+offset,[]


def selections(src,h,k):
    n=int(b.scalar(h.kv,ARCH+'.expert_count'));ids={}
    with src.open('rb') as f:
        for t in h.tensors:
            m=b.ROUTER.fullmatch(t.name)
            if m:
                if k==n:chosen=list(range(n))
                else:
                    f.seek(h.data_start+t.offset)
                    rows=np.frombuffer(b.exact(f,t.size),dtype='<f4').reshape(n,t.shape[0]);chosen=b.select_router_rows(rows,k)
                ids[int(m[1])]=chosen
    return ids


def segments(h,old,t,ids):
    m=b.EXPERT.fullmatch(t.name) or b.ROUTER.fullmatch(t.name)
    base=h.data_start+old.offset
    if m and old.shape[-1]!=t.shape[-1]:
        stride=old.size//old.shape[-1]
        return [(base+stride*i,stride) for i in ids[int(m[1])]]
    return [(base,old.size)]


def verify_payload(src,dst,h,header,ts,size,ids,full=False):
    c=b.read_header(dst)
    if c.tensors!=ts or c.data_start!=len(header) or dst.stat().st_size!=size:raise ValueError('GGUF layout or size mismatch')
    originals={t.name:t for t in h.tensors};checked=0;count=0
    with src.open('rb') as f,dst.open('rb') as g:
        if b.exact(g,len(header))!=header:raise ValueError('GGUF metadata mismatch')
        for t in ts:
            pos=c.data_start+t.offset
            for off,n in segments(h,originals[t.name],t,ids):
                if full:windows=((i,min(8*1024*1024,n-i)) for i in range(0,n,8*1024*1024))
                else:windows=[(i,min(64,n-i)) for i in sorted({0,max(0,n//2-32),max(0,n-64)})]
                for i,length in windows:
                    f.seek(off+i);g.seek(pos+i)
                    if b.exact(f,length)!=b.exact(g,length):raise ValueError(f'Payload mismatch: {t.name} at {i}')
                    checked+=length;count+=1
                pos+=n
    return dict(validation='full tensor payload comparison' if full else 'exact header/size and sampled byte comparison per retained segment',verified_payload_bytes=checked,verification_windows=count)


def export(src,dst,h,k,remove_ple,ids,full=False):
    head,ts,size,removed=layout(h,k,remove_ple);tmp=dst.with_suffix('.partial')
    if dst.exists() or tmp.exists():raise FileExistsError(dst)
    if shutil.disk_usage(dst.parent).free<size+128*1024*1024:raise OSError(f'Need {size+128*1024*1024} free bytes to export {dst.name}')
    originals={t.name:t for t in h.tensors};before=src.stat();start=time.monotonic()
    try:
        with src.open('rb') as f,tmp.open('xb') as g:
            g.write(head)
            for i,t in enumerate(ts):
                target=len(head)+t.offset
                if g.tell()>target:raise ValueError('Overlapping output tensor')
                g.write(bytes(target-g.tell()))
                for off,n in segments(h,originals[t.name],t,ids):b.copy_range(f,g,off,n)
                if g.tell()!=target+t.size:raise ValueError('Tensor length mismatch')
                if i%64==0 or i+1==len(ts):print(f'NJAD01D2 EXPORT {dst.stem} {i+1}/{len(ts)} {g.tell()/1e9:.3f} GB',flush=True)
        verification=verify_payload(src,tmp,h,head,ts,size,ids,full)
        after=src.stat()
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Donor changed during export')
        tmp.rename(dst)
    finally:tmp.unlink(missing_ok=True)
    return dict(actual_file_bytes=size,retained_experts_per_layer=k,removed_ple_tensors=removed,export_seconds=time.monotonic()-start,**verification)


def matches(text,pattern):return bool(re.match(pattern,text.strip(),re.I))


def probe(port,model_id,name,prompt,pattern,kind,args):
    t=time.monotonic()
    if kind=='raw':
        raw=direct.api(port,'/completion',dict(prompt=prompt,n_predict=8,temperature=0,seed=args.seed,stream=False),args.timeout)
        content=raw.get('content') or '';reasoning='';finish=raw.get('stop_type');speed=(raw.get('timings') or {}).get('predicted_per_second')
    else:
        raw=direct.api(port,'/v1/chat/completions',dict(model=model_id,messages=[dict(role='user',content=prompt)],temperature=0,seed=args.seed,max_tokens=args.probe_tokens,stream=False,chat_template_kwargs={'enable_thinking':False}),args.timeout)
        choice=raw['choices'][0];msg=choice['message'];content=msg.get('content') or '';reasoning=msg.get('reasoning_content') or '';finish=choice.get('finish_reason');speed=(raw.get('timings') or {}).get('predicted_per_second')
    return dict(case=name,kind=kind,prompt=prompt,expected_pattern=pattern,content=content,reasoning_content=reasoning,finish_reason=finish,correct=matches(content,pattern),wall_seconds=time.monotonic()-t,eval_tokens_per_second=speed)


def run_model(server,weights,label,args,mod,out,entry,save):
    port=direct.free_port();cmd=direct.command(server,weights,port,args)
    entry.update(command=cmd,weight_bytes=weights.stat().st_size,status='STARTING',probes=[],results=[]);save();start=time.monotonic()
    with (out/(label+'.server.log')).open('wb') as log:
        proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,cwd=str(server.parent))
        try:
            while True:
                if proc.poll() is not None:raise RuntimeError(f'{label}: server exited {proc.returncode}')
                if time.monotonic()-start>args.load_timeout:raise TimeoutError(f'{label}: load timeout')
                try:
                    if direct.api(port,'/health',timeout=2).get('status')=='ok':break
                except (OSError,ValueError):pass
                time.sleep(1)
            entry['load_seconds']=time.monotonic()-start;entry['status']='READY';save()
            model_id=direct.api(port,'/v1/models')['data'][0]['id']
            for kind,cases in [('raw',PROBES),('chat',CHAT)]:
                for name,prompt,pattern in cases:
                    print(f'NJAD01D2 {label} {kind} {name} START',flush=True)
                    try:row=probe(port,model_id,name,prompt,pattern,kind,args)
                    except Exception as exc:
                        entry.setdefault('probe_errors',[]).append(dict(kind=kind,case=name,error_type=type(exc).__name__,error=str(exc)));save();print('NJAD01D2 PROBE BLOCKED',label,kind,name,exc,flush=True);continue
                    entry['probes'].append(row);save()
                    print(f'NJAD01D2 {label} {kind} {name} {"PASS" if row["correct"] else "FAIL"} {row["wall_seconds"]:.1f}s {row["content"][:80]!r}',flush=True)
                entry[kind+'_correct']=sum(r['correct'] for r in entry['probes'] if r['kind']==kind);save()
            entry['raw_gate']=entry['raw_correct']>=2 if sum(r['kind']=='raw' for r in entry['probes'])==len(PROBES) else None;entry['chat_gate']=entry['chat_correct']>=2 if sum(r['kind']=='chat' for r in entry['probes'])==len(CHAT) else None
            if not entry['raw_gate'] or not entry['chat_gate']:
                entry['status']='COHERENCE_GATE_INCOMPLETE' if entry['raw_gate'] is None or entry['chat_gate'] is None else 'COHERENCE_GATE_FAILED';save();return
            entry['status']='COHERENCE_GATE_PASSED';save()
            if not args.engineering:return
            for case in mod.CASES:
                name,prompt,_,_=case;print(f'NJAD01D2 {label} engineering {name} START',flush=True);t=time.monotonic()
                raw=direct.api(port,'/v1/chat/completions',dict(model=model_id,messages=[dict(role='user',content=prompt)],stream=False,temperature=0,seed=args.seed,max_tokens=args.num_predict),args.timeout)
                row=direct.score_response(raw,case,mod,time.monotonic()-t);entry['results'].append(row);save();print(f'NJAD01D2 {label} engineering {name} {row["correct"]}/{row["total"]} {row["done_reason"]}',flush=True)
            entry.update(status='ENGINEERING_MEASURED' if all(r['done_reason']=='stop' for r in entry['results']) else 'ENGINEERING_INCOMPLETE',correct=sum(r['correct'] for r in entry['results']),total=sum(r['total'] for r in entry['results']));save()
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=15)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()


def interpret(models):
    # These are thresholded smoke probes, not a measurement of retained intelligence.
    donor=models.get('donor',{});p=models.get('ple_removed_only',{});e=models.get('experts_pruned_only',{});both=models.get('combined_7gb',{})
    # If chat control fails but raw generation works, report raw-only attribution.
    chat_valid=donor.get('chat_gate') is True
    def gate(x):
        if x.get('raw_gate') is None or (chat_valid and x.get('chat_gate') is None):return None
        return x['raw_gate'] and (x['chat_gate'] if chat_valid else True)
    if gate(donor) is not True:return 'DONOR_CONTROL_NOT_ESTABLISHED'
    if any(gate(x) is None for x in (p,e,both)):return 'INCOMPLETE_ABLATION'
    if gate(p) and gate(e):return 'COMBINED_FAILURE_ONLY' if not gate(both) else 'ALL_ARMS_PASS_COHERENCE'
    if not gate(p) and not gate(e):return 'BOTH_SINGLE_ABLATIONS_FAIL'
    return 'PLE_REMOVAL_ALONE_FAILS' if not gate(p) else 'EXPERT_PRUNING_ALONE_FAILS'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--artifact',type=Path,required=True);p.add_argument('--server',type=Path);p.add_argument('--model',default=b.MODEL);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[3]);p.add_argument('--num-ctx',type=int,default=4096);p.add_argument('--gpu-layers',type=int,default=99);p.add_argument('--probe-tokens',type=int,default=64);p.add_argument('--num-predict',type=int,default=512);p.add_argument('--seed',type=int,default=301);p.add_argument('--timeout',type=int,default=180);p.add_argument('--load-timeout',type=int,default=900);p.add_argument('--engineering',action='store_true',help='also run engineering battery on coherence-passing arms');p.add_argument('--full-payload-verify',action='store_true',help='compare every tensor byte (slow); default samples each retained segment')
    args=p.parse_args()
    if min(args.num_ctx,args.probe_tokens,args.num_predict,args.timeout,args.load_timeout)<=0:p.error('positive limits required')
    candidate=args.artifact.resolve()
    if not candidate.is_file():p.error('existing 7 GB artifact required')
    out=args.root/'runtime'/'reports'/'nanojev-ad'/'NJAD01D2'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));out.mkdir(parents=True,exist_ok=False);path=out/'report.json'
    report=dict(schema='nanojev.ad01d2.v1',status='RUNNING',model_registration=False,full_model_99_percent_certified=False,existing_candidate=str(candidate),models={},settings=dict(num_ctx=args.num_ctx,gpu_layers=args.gpu_layers,probe_tokens=args.probe_tokens,engineering=args.engineering,num_predict=args.num_predict,seed=args.seed,full_payload_verify=args.full_payload_verify),scope='native text-only ablation; three raw and three chat probes per arm; not intelligence certification')
    def save():b.save(path,report)
    save();print('NJAD01D2 REPORT',path,flush=True)
    try:
        paths,_=b.ollama_paths(args.model);donor=max(paths,key=lambda x:x.stat().st_size);h=b.read_header(donor);n=int(b.scalar(h.kv,ARCH+'.expert_count'));k=int(direct.check_artifact(donor,candidate)['retained_experts_per_layer']);server=direct.find_server(args.server);report.update(donor=str(donor),server=str(server));save()
        mod=None
        if args.engineering:
            spec=importlib.util.spec_from_file_location('qualification',args.root/'tools/lra03c1c_model_qualification.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        for label,count,remove,weights in [('donor',n,False,donor),('ple_removed_only',n,True,None),('experts_pruned_only',k,False,None),('combined_7gb',k,True,candidate)]:
            entry=report['models'][label]=dict(retained_experts_per_layer=count,ple_removed=remove,status='PENDING');save();temporary=None
            try:
                if label!='donor':
                    ids=selections(donor,h,count);head,ts,size,removed=layout(h,count,remove);entry.update(projected_file_bytes=size,retained_expert_ids=ids,removed_ple_tensors=removed);save()
                    if weights is None:
                        temporary=out/(label+'.gguf');weights=temporary;entry.update(export(donor,weights,h,count,remove,ids,args.full_payload_verify));save()
                    else:entry.update(verify_payload(donor,weights,h,head,ts,size,ids,args.full_payload_verify));save()
                run_model(server,weights,label,args,mod,out,entry,save)
            except Exception as exc:entry.update(status='BLOCKED',error_type=type(exc).__name__,error=str(exc));print('NJAD01D2 BLOCKED',label,exc,flush=True);save()
            finally:
                if temporary is not None and temporary.exists():
                    temporary.unlink();entry['temporary_artifact_deleted']=True;save()
            if label=='donor' and not entry.get('raw_gate'):break
        report['diagnostic_basis']='raw_and_chat' if report['models'].get('donor',{}).get('chat_gate') else 'raw_only_chat_control_not_established';report['diagnosis']=interpret(report['models']);report['status']='ABLATION_MEASURED' if report['diagnosis'] not in ('DONOR_CONTROL_NOT_ESTABLISHED','INCOMPLETE_ABLATION') else 'ABLATION_INCOMPLETE'
    except KeyboardInterrupt:report['status']='INTERRUPTED';save();return 130
    except Exception as exc:report.update(status='BLOCKED',error_type=type(exc).__name__,error=str(exc))
    save();print('NJAD01D2',report['status'],report.get('diagnosis',report.get('error')),flush=True);return 0 if report['status']=='ABLATION_MEASURED' else 1

if __name__=='__main__':raise SystemExit(main())
