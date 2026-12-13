"""Bounded NJHE08A1: upstream transciphering pilot, exact combined SC26A receipt."""
from __future__ import annotations
import argparse, hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile, time, uuid
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; NANO=HERE.parents[1];sys.path.insert(0,str(NANO))
from docker.njhe08a import host as A, wire as W

KINDS=('aes','hera','rubato')
GIB=1024**3

def digest(b):return hashlib.sha256(b).hexdigest()
def save(p,x):
    p=Path(p); tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(p)
def choose_wire(explicit=None):
    if explicit:return Path(explicit).resolve()
    for p in sorted((A.HE/'NJHE08A').glob('*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:r=A.load(p)
        except (OSError,ValueError):continue
        if r.get('status')=='PASS_SMOKE_WIRE_SCREEN':return p
    raise ValueError('NO_PASSED_NJHE08A_REPORT')

def fixture(wire_report):
    r=A.load(wire_report);W.need(r.get('schema')=='nanojev.he08a.game_smoke_wire.v1' and r.get('status')=='PASS_SMOKE_WIRE_SCREEN','WIRE_REPORT_STATUS')
    mp=wire_report.parent/'wire-measurements.json';W.need(A.sha(mp)==r['measurements_sha256'],'WIRE_RECEIPT_HASH');m=A.load(mp)
    p=Path(r['source_report']);W.need(A.sha(p)==r['source_report_sha256'],'SMOKE_REPORT_HASH');d=A.replay(p)
    W.need(d['predictions_sha256']==r['predictions_sha256'],'PREDICTIONS_HASH')
    # One complete lowest-cost real request as liveness screen. No synthetic fallback.
    groups=[]
    for c in d['contexts']:
        pair=c['pair']
        for idx in pair['shared_input_groups']:
            rs=[pair['readouts'][j] for j in idx];v=rs[0];q=v['prompt'];groups.append((len(q.encode('utf-8')),c['pair_id'],v['inputSHA256'],q,rs,c))
    W.need(len(groups)==r['unique_input_groups']==len(m['groups']),'GROUP_COVERAGE')
    W.need(len(groups)>0,'NO_NEURAL_WORK')
    size,ident,ih,q,rs,c=min(groups,key=lambda g:g[:3]);v=rs[0];tok=A.tokenizer();ids,labels=A.H.encode_choice(tok,q)
    W.need(labels==v['labelTokenIDs'] and A.H.digest(ids)==ih and A.H.digest(q)==v['promptSHA256'],'EXACT_TOKEN_BINDING')
    W.need(all(z['prompt']==q and z['labelTokenIDs']==labels and z['inputSHA256']==ih for z in rs),'SHARED_INPUT_DRIFT')
    levels=[z['level'] for z in rs];W.need(len(set(levels))==len(levels) and set(levels)<={-1,0,1},'ARM_ABI');mask=sum(1<<(v+1) for v in levels)
    payload=W.META.pack(len(ids),mask,*labels)+W.pack_ids(ids)
    W.need(W.unpack_ids(payload[W.META.size:],len(ids))==ids,'PAYLOAD_ROUNDTRIP')
    hits=[g for g in m['groups'] if g['pair_id']==ident and g['input_sha256']==ih and g['prompt_sha256']==v['promptSHA256']]
    W.need(any(g['plaintext_utf8_bytes']==size and g['tokens']==len(ids) and g['budget_bytes']==10*size for g in hits),'WIRE_GROUP_BINDING')
    meta=dict(source_report=str(p),source_report_sha256=A.sha(p),wire_report=str(wire_report),wire_report_sha256=A.sha(wire_report),predictions_sha256=d['predictions_sha256'],source_drift=d['source_drift'],model_identity=d['identity'],comparison=c['pair_id'],stage=c['stage'],prompt_sha256=v['promptSHA256'],input_sha256=ih,tokens=len(ids),readouts=len(rs),plaintext_utf8_bytes=size,budget_bytes=10*size,payload_sha256=digest(payload),payload_bytes=len(payload),pilot_groups=1,total_groups=len(groups),selection='shortest complete actual group, tie by pair and input identity')
    return payload,meta

def aes_frame(payload,key,iv):
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    padded=payload+b'\0'*((-len(payload))%16);enc=Cipher(algorithms.AES(key),modes.CTR(iv)).encryptor();return iv+enc.update(padded)+enc.finalize(),padded

def docker_run(kind,stage,log,timeout,revision,budget):
    image='rust:1.88-bookworm' if kind=='aes' else 'golang:1.23-bookworm';script='aes_run.sh' if kind=='aes' else 'rtf_run.sh';name='njhe08a1-'+kind+'-'+uuid.uuid4().hex[:12]
    cmd=['docker','run','--rm','--name',name,'--memory','12g','--cpus','4','--mount',f'type=bind,source={stage},target=/out','--mount',f'type=bind,source={HERE},target=/adapter,readonly','-e',f'NJHE_KIND={kind}','-e',f'NJHE_BUDGET={budget}','-e',f'NJHE_TEST_TIMEOUT={max(1,timeout-60)}','-e',f'NJHE_REVISION={revision or ""}',image,'bash','/adapter/'+script]
    t=time.perf_counter();print('NJHE08A1',kind,'upstream build + full game payload conversion; log',log,flush=True)
    with log.open('w',encoding='utf-8') as f:
        try:done=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=timeout,check=False);status='EXITED';rc=done.returncode
        except subprocess.TimeoutExpired:
            subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60,check=False);status='TIMEOUT';rc=None
    return dict(container_status=status,exit_code=rc,total_wall_seconds=time.perf_counter()-t,image=image,command=cmd)

def markers(log):
    result=[]
    with log.open(encoding='utf-8',errors='replace') as f:
        for line in f:
            if line.startswith('NJHE_RESULT '):result.append(json.loads(line.removeprefix('NJHE_RESULT ')))
    return result

def trial(kind,payload,meta,root,timeout,revision=None,*,runner=None):
    out=root/kind;out.mkdir();r=dict(kind=kind,status='BLOCKED_UPSTREAM_EXECUTION',private_ingress_qualified=False,security_audit='NOT_PERFORMED',authentication='NOT_IMPLEMENTED',embedding_status='NOT_IMPLEMENTED',cerium_handoff='NOT_IMPLEMENTED',response_bytes=None,recurring_total_bytes=None,request_budget_bytes=meta['budget_bytes'],setup_bytes=None,worker_seconds=None,peak_ram_bytes=None,peak_vram_bytes=None,scope='payload recovery only; no model inference; same container lab, not security isolation')
    with tempfile.TemporaryDirectory(prefix='stage-',dir=out) as tmp:
        stage=Path(tmp);log=out/'live.log';padded=None
        try:
            if kind=='aes':
                key,iv=os.urandom(16),os.urandom(16);start=time.perf_counter();frame,padded=aes_frame(payload,key,iv);r.update(requester_seconds=time.perf_counter()-start,request_bytes=len(frame),request_ratio=len(frame)/meta['plaintext_utf8_bytes'],output_scheme='TFHE LWE bits')
                (stage/'aes_key.hex').write_text(key.hex(),encoding='ascii');(stage/'request.bin').write_bytes(frame)
                if len(frame)>meta['budget_bytes']:r['status']='REJECT_INGRESS_SIZE';return r
            else:
                (stage/'payload.bin').write_bytes(payload);r['output_scheme']='RtF CKKS approximate bytes'
            if shutil.disk_usage(NANO.parent).free<12*GIB:raise ValueError('HOST_DISK_RESERVE_12GIB')
            r.update((runner or docker_run)(kind,stage,log,timeout,revision,meta['budget_bytes']))
            for name in ('upstream-commit.txt','dependencies.sha256','timing-ns.txt','setup-bytes.txt','internal-bytes.txt','container-peak-bytes.txt'):
                if (stage/name).is_file():shutil.copyfile(stage/name,out/name)
            if (stage/'container-peak-bytes.txt').is_file():r['peak_ram_bytes']=int((stage/'container-peak-bytes.txt').read_text());r['peak_ram_scope']='whole container including build and setup'
            if (stage/'upstream-commit.txt').is_file():r['upstream_commit']=(stage/'upstream-commit.txt').read_text().strip()
            if (stage/'request.bin').is_file():r['request_sha256']=A.sha(stage/'request.bin');r['request_bytes']=(stage/'request.bin').stat().st_size;r['request_ratio']=r['request_bytes']/meta['plaintext_utf8_bytes']
            if kind=='aes':
                if (stage/'setup-bytes.txt').is_file():r['setup_bytes']=int((stage/'setup-bytes.txt').read_text())
                if (stage/'internal-bytes.txt').is_file():r['internal_ciphertext_bytes']=int((stage/'internal-bytes.txt').read_text())
                if (stage/'timing-ns.txt').is_file():
                    ts={a:int(b)/1e9 for a,b in (line.split() for line in (stage/'timing-ns.txt').read_text().splitlines())};r['stage_seconds']=ts;r['worker_seconds']=ts.get('worker')
                if r['exit_code']==0 and r.get('worker_seconds') is not None and (stage/'recovered-u16.txt').is_file():
                    recovered=b''.join(struct.pack('>H',int(v)) for v in (stage/'recovered-u16.txt').read_text().split());r['recovered_sha256']=digest(recovered[:len(payload)]);r['incorrect_bytes']=sum(a!=b for a,b in zip(recovered,padded))+abs(len(recovered)-len(padded));r['status']='PASS_PAYLOAD_RECOVERY_ONLY' if recovered==padded else 'FAIL_BYTE_RECOVERY'
            else:
                ms=markers(log)
                if len(ms)==1 and r['exit_code']==0:
                    result=ms[0];W.need(result['kind']==kind and result['payload_bytes']==len(payload) and result['budget_bytes']==meta['budget_bytes'],'ADAPTER_RESULT_BINDING');r['adapter_result']=result
                    for k in ('requester_seconds','worker_seconds','setup_seconds','output_level','max_abs_error','incorrect_bytes','half_bootstraps','internal_ciphertext_size_estimate'): 
                        if k in result:r[k]=result[k]
                    r['status']=result['status']
                    if r['status'] in ('PASS_PAYLOAD_RECOVERY_ONLY','FAIL_BYTE_RECOVERY'):
                        W.need((stage/'request.bin').is_file() and r['request_bytes']==result['request_bytes'] and result.get('worker_seconds',-1)>=0 and result.get('half_bootstraps')==1,'ADAPTER_WIRE_BINDING');actual=(stage/'recovered.bin').read_bytes();r['recovered_sha256']=digest(actual);r['incorrect_bytes']=sum(a!=b for a,b in zip(actual,payload))+abs(len(actual)-len(payload));
                        if actual!=payload or result['max_abs_error']>=1/512:r['status']='FAIL_BYTE_RECOVERY'
            if r.get('request_bytes',0)>meta['budget_bytes']:r['status']='REJECT_INGRESS_SIZE'
            if r.get('container_status')=='TIMEOUT':r['status']='BLOCKED_TIMEOUT'
        except Exception as exc:r.update(status='BLOCKED_ADAPTER',error=f'{type(exc).__name__}: {exc}')
    # Transient staging contains only generated test secrets/fixtures; clean it on exit.
    return r

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--wire-report');ap.add_argument('--technique',choices=('all',*KINDS),default='all');ap.add_argument('--timeout',type=int,default=1800);ap.add_argument('--aes-revision');ap.add_argument('--rtf-revision');ap.add_argument('--plan-only',action='store_true');args=ap.parse_args(argv)
    if args.timeout<60:ap.error('timeout >= 60 seconds')
    for rev in (args.aes_revision,args.rtf_revision):
        if rev and not re.fullmatch('[0-9a-f]{40}',rev):ap.error('revision must be a full commit hash')
    root=A.HE/'NJHE08A1'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True)
    r=dict(schema='nanojev.he08a1.game_smoke_transciphering.v1',status='RUNNING',production_modified=False,model_calls=0,new_game_campaigns=0,he_gpu_calls=0,private_ingress_qualified=[],security_audit='NOT_PERFORMED',requester_specification=None,fixture=None,candidates=[],sources={p.name:A.sha(p) for p in HERE.iterdir() if p.is_file()},limits=dict(bandwidth_expansion=10,container_ram_gib=12,cpus=4,timeout_per_candidate_seconds=args.timeout),scope='one complete actual combined SC26A input; exact canonical token payload; no synthetic benchmarks; no model execution')
    try:
        payload,meta=fixture(choose_wire(args.wire_report));r['fixture']=meta;save(root/'report.json',r)
        if args.plan_only:r['status']='PASS_EXACT_FIXTURE_PLAN_ONLY'
        else:
            for kind in KINDS if args.technique=='all' else (args.technique,):
                x=trial(kind,payload,meta,root,args.timeout,args.aes_revision if kind=='aes' else args.rtf_revision);r['candidates'].append(x);save(root/'report.json',r);print('NJHE08A1',kind,x['status'],'bytes',x.get('request_bytes'),'worker seconds',x.get('worker_seconds'),flush=True)
            r['status']='FRONTIER_EMBEDDING_AND_HANDOFF' if any(x['status']=='PASS_PAYLOAD_RECOVERY_ONLY' for x in r['candidates']) else 'FRONTIER_NO_PAYLOAD_RECOVERY'
    except Exception as exc:r.update(status='BLOCKED_SMOKE_INGRESS',error=f'{type(exc).__name__}: {exc}')
    save(root/'report.json',r);print('NJHE08A1',r['status'],'REPORT',root/'report.json',flush=True);return int(r['status'].startswith('BLOCKED') or r['status']=='FRONTIER_NO_PAYLOAD_RECOVERY')

if __name__=='__main__':raise SystemExit(main())
