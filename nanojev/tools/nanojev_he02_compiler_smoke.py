"""NJHE02: compile PyTorch affine heads to genuine ciphertext execution.
Requires the accepted NJHE01 helper. No production modifications.
"""
from __future__ import annotations
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import time
from tools import nanojev_he01_backbone_smoke as he
from tools import nanojev_he_compiler as compiler
from tools import nanojev_he_batch as batch


def run(args, report):
    import torch
    from torch import nn
    from tools import nanojev_gamer_v1_backbone_first as core
    start=time.perf_counter()
    if args.mode=='fixture':
        model,tok=he.fixture(); identity='NJHE01 contextual transformer fixture'
    else:
        from transformers import AutoModelForCausalLM, AutoTokenizer
        tok=AutoTokenizer.from_pretrained(args.model_id,revision=args.revision,local_files_only=True,trust_remote_code=False,use_fast=True)
        he.require(tok.is_fast,'FAST_TOKENIZER_REQUIRED')
        model=AutoModelForCausalLM.from_pretrained(args.model_id,revision=args.revision,local_files_only=True,trust_remote_code=False,torch_dtype=torch.float16 if args.device.startswith('cuda') else torch.float32)
        identity={'model_id':args.model_id,'requested_revision':args.revision,'resolved_revision':getattr(model.config,'_commit_hash',None)}
    model=model.to(args.device).eval(); model.requires_grad_(False)
    w=model.get_output_embeddings().weight.detach()[:3].double().cpu()
    dim=args.dim; he.require(0<dim<=w.shape[1] and w.shape[0]>=3,'DIMENSION')
    torch.manual_seed(702)
    direct=nn.Linear(dim,3,bias=False,dtype=torch.float64)
    with torch.no_grad(): direct.weight.copy_(w[:3,:dim])
    class ResidualHead(nn.Module):
        def __init__(self):
            super().__init__()
            self.first=nn.Linear(dim,8,dtype=torch.float64)
            self.final=nn.Linear(8,3,dtype=torch.float64)
            self.skip=nn.Linear(dim,3,dtype=torch.float64)
            self.identity=nn.Identity()
        def forward(self,x):
            return self.final(self.identity(self.first(x)))+self.skip(x)
    heads={'backbone_projection':direct.eval(),'synthetic_residual_head':ResidualHead().eval()}
    compiled={}
    report.update({'backbone':identity,'device':args.device,'hidden_dimension':int(w.shape[1]),'tested_dimensions':dim,'scheme':'Paillier additive HE','heads':{},'negative_tests':{},'cases':[]})
    for name,head in heads.items():
        plan,a,b,meta=compiler.compile_head(head,dim,he.SCALE)
        plan2,*_=compiler.compile_head(head,dim,he.SCALE)
        he.require(compiler.digest(plan)==compiler.digest(plan2),'COMPILER_NONDETERMINISTIC')
        compiled[name]=(plan,a,b,meta)
        report['heads'][name]={**meta,'input_dim':dim,'output_dim':plan['output_dim'],'scale':plan['scale'],'deterministic':True}
        print('NJHE02 COMPILE PASS',name,meta['source_ops'],flush=True)
    for name,head in {'relu':nn.Sequential(nn.Linear(dim,3),nn.ReLU()),'tanh':nn.Sequential(nn.Linear(dim,3),nn.Tanh()),'shape_mismatch':nn.Sequential(nn.Linear(dim+1,3))}.items():
        try: compiler.compile_head(head.eval(),dim)
        except compiler.CompileError as exc: report['negative_tests'][name]=str(exc)
        else: raise RuntimeError('COMPILER_ACCEPTED_UNSUPPORTED_'+name)
    n,private=he.keypair()
    report.update({'key_bits':n.bit_length(),'private_key_sent_to_evaluator':False,'plaintext_activations_sent_to_evaluator':False})
    signatures=[]; samples=[]
    for prompt_index,prompt in enumerate(he.PROMPTS):
        prepared=core.prepare_prompt(tok,prompt)
        hidden=core.frozen_context(model,prepared,device=args.device)
        last=int(prepared['eligible'].nonzero()[-1].item())
        x=hidden[last,:dim].detach().double().cpu()
        he.require(x.shape==(dim,) and bool(torch.isfinite(x).all()),'ACTIVATION_SHAPE_OR_NONFINITE')
        q=torch.round(x*he.SCALE)
        he.require(bool((q.abs()<=compiler.LIMIT).all()),'ACTIVATION_RANGE')
        qx=q.to(torch.int64).tolist(); signatures.append(qx); samples.append((x,qx))
        encrypt_start=time.perf_counter()
        xs=[str(he.encrypt(n,v)) for v in qx]
        encryption_seconds=time.perf_counter()-encrypt_start
        for name,head in heads.items():
            plan,a,b,meta=compiled[name]; s=plan['scale']
            native=head(x).detach(); fused=a@x+b
            he.require(bool(torch.allclose(native,fused,atol=1e-10,rtol=1e-10)),'NATIVE_COMPILER_DIFFERENTIAL')
            expected=[sum(u*v for u,v in zip(qx,row))+bias for row,bias in zip(plan['weights'],plan['bias'])]
            request={'n':str(n),'ciphertexts':xs,'plan':plan,'plan_sha256':meta['plan_sha256']}
            if prompt_index==0 and name=='backbone_projection':
                for label,bad in [('tampered_digest',{**request,'plan_sha256':'0'*64}),('plaintext_field',{**request,'plaintext':qx})]:
                    try: compiler.evaluate_public(bad)
                    except compiler.CompileError as exc: report['negative_tests'][label]=str(exc)
                    else: raise RuntimeError('INVALID_REQUEST_ACCEPTED_'+label)
            t=time.perf_counter()
            proc=subprocess.run([sys.executable,'-m','tools.nanojev_he02_compiler_smoke','--evaluate'],input=json.dumps(request),text=True,capture_output=True,timeout=max(120,dim*2))
            public_seconds=time.perf_counter()-t
            he.require(proc.returncode==0,'EVALUATOR_FAILED: '+proc.stderr[-2000:])
            reply=json.loads(proc.stdout)
            he.require(set(reply)=={'plan_sha256','ciphertexts'} and reply['plan_sha256']==meta['plan_sha256'] and len(reply['ciphertexts'])==plan['output_dim'],'REPLY_SCHEMA')
            got=[he.decrypt(n,private,int(c)) for c in reply['ciphertexts']]
            he.require(got==expected,'INTEGER_DIFFERENTIAL')
            actual=torch.tensor(got,dtype=torch.float64)/s**2
            err=(actual-native).abs()
            bound=(a.abs().sum(dim=1)+x.abs().sum())/(2*s)+dim/(4*s**2)+0.5/s**2+(native-fused).abs()
            he.require(bool((err<=bound+1e-10).all()),'ERROR_BOUND')
            case={'prompt_index':prompt_index,'head':name,'native':native.tolist(),'decrypted':actual.tolist(),'integer_exact':True,'native_fused_max_error':float((native-fused).abs().max()),'max_absolute_error':float(err.max()),'max_analytic_error_bound':float(bound.max()),'public_evaluation_seconds':round(public_seconds,3),'shared_input_encryption_seconds':round(encryption_seconds,3)}
            report['cases'].append(case); print('NJHE02 CASE PASS',json.dumps(case),flush=True)
    he.require(signatures[0]!=signatures[1],'DISTINCT_ACTIVATIONS')
    if not args.no_batch:
        report['batch_saturation']=batch.run_saturation(args,n,private,samples,heads,compiled)
        he.require(report['batch_saturation']['maximum_confirmed_batch']>0,'BATCH_NO_STABLE_CAPACITY')
    report.update({'distinct_prompt_activations':True,'elapsed_seconds':round(time.perf_counter()-start,3),'status':'PASS_FIXTURE' if args.mode=='fixture' else 'PASS_LIVE_COMPILER'})


def main():
    if sys.argv[1:]==['--evaluate']:
        print(json.dumps(compiler.evaluate_public(json.load(sys.stdin)))); return 0
    if sys.argv[1:]==['--evaluate-batch']:
        print(json.dumps(batch.evaluate_batch(json.load(sys.stdin)))); return 0
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('fixture','live','full-backbone'),required=True); p.add_argument('--device',default='cpu')
    p.add_argument('--model-id',default='Qwen/Qwen3-0.6B'); p.add_argument('--revision'); p.add_argument('--dim',type=int,default=16); p.add_argument('--output',type=Path)
    p.add_argument('--no-batch',action='store_true')
    p.add_argument('--batch-max',type=int,default=64); p.add_argument('--batch-seconds',type=float,default=120)
    p.add_argument('--batch-repeats',type=int,default=2); p.add_argument('--batch-workers',type=int,default=min(4,__import__('os').cpu_count() or 1))
    p.add_argument('--batch-ram-reserve-mib',type=int,default=1024)
    from tools import nanojev_he_qwen_smoke as full
    full.add_arguments(p)
    args=p.parse_args(); root=Path(__file__).resolve().parents[2]
    if args.mode=='full-backbone':
        if args.revision is None: args.revision=full.REVISION
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        folder=root/'runtime'/'reports'/'nanojev-he'/'NJHE03'/stamp
        if args.output: folder=args.output.resolve().parent
        folder.mkdir(parents=True,exist_ok=True)
        report={'schema':'nanojev.he03.v1','mode':args.mode,'status':'FAIL','production_modified':False}
        try: full.full_run(args,report,folder)
        except Exception as exc:
            import traceback
            report['error']=f'{type(exc).__name__}: {exc}'; report['traceback']=traceback.format_exc()
            report['status']='FRONTIER_COMPILE_OR_HARNESS_FAILURE'
        path=args.output or folder/'report.json'; full.write_json(path,report)
        print('NJHE03',report['status'],path,flush=True)
        if report.get('error'): print(report['error'],file=sys.stderr)
        return 0 if report['status'] in ('PASS_FULL_ENCRYPTED_BACKBONE','COMPILED_NOT_ENCRYPTED') else 1
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path=args.output or root/'runtime'/'reports'/'nanojev-he'/'NJHE02'/stamp/'report.json'
    report={'schema':'nanojev.he02.v1','mode':args.mode,'status':'FAIL','production_modified':False,'scope':'FX affine graph compiler; public weights; partial backbone activation; synthetic residual head, not trained production head or encrypted backbone'}
    try: run(args,report)
    except Exception as exc: report['error']=f'{type(exc).__name__}: {exc}'
    path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print('NJHE02',report['status'],path,flush=True)
    if 'error' in report: print(report['error'],file=sys.stderr); return 1
    return 0

if __name__=='__main__': sys.exit(main())
