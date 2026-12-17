"""Run an existing NJAD01D GGUF directly; never import/register weights."""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import urllib.request
import baseline as b


def find_server(explicit=None):
    if explicit:
        path=Path(explicit).resolve()
        if not path.is_file(): raise FileNotFoundError(path)
        return path
    found=shutil.which('llama-server')
    if found: return Path(found).resolve()
    ollama=shutil.which('ollama')
    roots=[]
    if ollama: roots.append(Path(ollama).resolve().parent)
    if os.environ.get('LOCALAPPDATA'):
        roots.append(Path(os.environ['LOCALAPPDATA'])/'Programs'/'Ollama')
    for root in roots:
        for folder in (root,root/'lib'/'ollama'):
            for name in ('llama-server.exe','llama-server'):
                if (folder/name).is_file():return folder/name
        if (root/'lib').is_dir():
            for name in ('llama-server.exe','llama-server'):
                for p in sorted((root/'lib').rglob(name)):
                    if p.is_file():return p
    raise FileNotFoundError('No local llama-server found; supply --server with a Qwen4-compatible executable. No import fallback.')


def check_artifact(donor, candidate):
    h=b.read_header(donor);k,(head,tensors,size,removed)=b.choose_count(h,b.CAP)
    c=b.read_header(candidate)
    if candidate.stat().st_size!=size or c.tensors!=tensors or c.data_start!=len(head):
        raise ValueError('Existing GGUF does not match expected NJAD01D layout')
    with candidate.open('rb') as f:
        if f.read(len(head))!=head:raise ValueError('Candidate metadata differs from expected export')
    return dict(actual_file_bytes=size,retained_experts_per_layer=k,removed_ple_tensors=removed,primary_donor_bytes=donor.stat().st_size,primary_storage_ratio=donor.stat().st_size/size,validation='exact expected header and file length; tensor payload checksum not verified')


def api(port,path,payload=None,timeout=10):
    req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,data=None if payload is None else json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=timeout) as response:return json.load(response)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));return s.getsockname()[1]


def command(server,weights,port,args):
    cmd=[str(server),'--model',str(weights),'--host','127.0.0.1','--port',str(port),'--ctx-size',str(args.num_ctx),'--parallel','1','--no-webui','--offline','--jinja']
    if args.gpu_layers is not None:cmd+=['--n-gpu-layers',str(args.gpu_layers)]
    return cmd


def score_response(raw,case,mod,elapsed):
    name,_,expected,structured=case
    ch=raw['choices'][0];msg=ch['message'];content=msg.get('content') or ''
    reason=ch.get('finish_reason');usage=raw.get('usage') or {};timing=raw.get('timings') or {}
    result=dict(case=name,final_content=content,reasoning_content=msg.get('reasoning_content') or '',done=reason is not None,done_reason=reason,wall_seconds=elapsed,eval_count=usage.get('completion_tokens'),eval_tokens_per_second=timing.get('predicted_per_second'),schema_constrained=False,expected_structured=structured)
    return mod.apply_score(result,expected)


def evaluate_model(server,weights,label,args,mod,out,report,report_path):
    port=free_port();cmd=command(server,weights,port,args);start=time.monotonic()
    entry=dict(weights=str(weights),weight_bytes=weights.stat().st_size,command=cmd,status='STARTING',results=[]);report['models'][label]=entry;b.save(report_path,report)
    print('NJAD01D DIRECT',label,weights,flush=True)
    with (out/(label+'.server.log')).open('wb') as log:
        proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,cwd=str(server.parent))
        try:
            while True:
                if proc.poll() is not None:raise RuntimeError(f'{label}: server exited {proc.returncode}; see {label}.server.log')
                if time.monotonic()-start>args.load_timeout:raise TimeoutError(f'{label}: server readiness timeout')
                try:
                    if api(port,'/health',timeout=2).get('status')=='ok':break
                except (OSError,ValueError):pass
                time.sleep(1)
            entry['load_seconds']=time.monotonic()-start;entry['status']='READY';b.save(report_path,report)
            models=api(port,'/v1/models');model_id=models['data'][0]['id'];entry['reported_model_id']=model_id
            for case in mod.CASES:
                name,prompt,_,_=case
                print('NJAD01D DIRECT',label,name,'START',flush=True)
                # Same unconstrained chat protocol for both models; do not silently compare with Ollama's constrained JSON mode.
                payload=dict(model=model_id,messages=[dict(role='user',content=prompt)],stream=False,temperature=0,seed=args.seed,max_tokens=args.num_predict)
                t=time.monotonic();raw=api(port,'/v1/chat/completions',payload,args.timeout)
                row=score_response(raw,case,mod,time.monotonic()-t);entry['results'].append(row);b.save(report_path,report)
                print('NJAD01D DIRECT',label,name,f"{row['correct']}/{row['total']}",row['done_reason'],flush=True)
            rows=entry['results'];entry.update(status='MEASURED' if all(r['done_reason']=='stop' for r in rows) else 'INCOMPLETE',correct=sum(r['correct'] for r in rows),total=sum(r['total'] for r in rows));b.save(report_path,report)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=15)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--artifact',type=Path,required=True);p.add_argument('--server',type=Path);p.add_argument('--model',default=b.MODEL);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[3]);p.add_argument('--candidate-only',action='store_true');p.add_argument('--num-ctx',type=int,default=16384);p.add_argument('--num-predict',type=int,default=8192);p.add_argument('--gpu-layers',type=int);p.add_argument('--seed',type=int,default=301);p.add_argument('--timeout',type=int,default=1800);p.add_argument('--load-timeout',type=int,default=900)
    args=p.parse_args()
    if min(args.num_ctx,args.num_predict,args.timeout,args.load_timeout)<=0:p.error('limits must be positive')
    candidate=args.artifact.resolve();out=candidate.parent;path=out/'direct_report.json'
    if not candidate.is_file():p.error('existing exported GGUF not found; no export performed')
    if path.exists():p.error('direct_report.json already exists; preserve or rename it before rerunning')
    report=dict(schema='nanojev.ad01d.direct.v1',status='RUNNING',artifact=str(candidate),model_registration=False,additional_weight_copy=False,full_model_99_percent_certified=False,models={},scope='text-only native pruned baseline; two-case unconstrained smoke battery, direct GGUF runtime, not affine distillation',settings=dict(num_ctx=args.num_ctx,num_predict=args.num_predict,seed=args.seed,gpu_layers=args.gpu_layers,chat_template='runtime GGUF template',schema_constrained=False));b.save(path,report);print('NJAD01D DIRECT REPORT',path,flush=True)
    try:
        paths,_=b.ollama_paths(args.model);donor=max(paths,key=lambda x:x.stat().st_size);report.update(check_artifact(donor,candidate));server=find_server(args.server);report['server']=str(server);b.save(path,report)
        spec=importlib.util.spec_from_file_location('qualification',args.root/'tools/lra03c1c_model_qualification.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        evaluate_model(server,candidate,'candidate',args,mod,out,report,path)
        if not args.candidate_only:
            evaluate_model(server,donor,'donor',args,mod,out,report,path)
            d=report['models']['donor'];c=report['models']['candidate'];report['retention_on_smoke_battery']=c['correct']/d['correct'] if d['correct'] and d['status']==c['status']=='MEASURED' else None
        report['status']='DIRECT_SMOKE_MEASURED' if all(x['status']=='MEASURED' for x in report['models'].values()) else 'DIRECT_SMOKE_INCOMPLETE'
    except KeyboardInterrupt:report['status']='INTERRUPTED';b.save(path,report);return 130
    except Exception as exc:report.update(status='BLOCKED',error_type=type(exc).__name__,error=str(exc));print('NJAD01D DIRECT BLOCKED',exc,flush=True)
    b.save(path,report);print('NJAD01D DIRECT',report['status'],flush=True);return 0 if report['status']=='DIRECT_SMOKE_MEASURED' else 1

if __name__=='__main__':raise SystemExit(main())
