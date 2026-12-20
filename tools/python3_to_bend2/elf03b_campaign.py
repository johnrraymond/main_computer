"""Optimize the retained, admitted full SLH C objects without Bend regeneration.
Build in certified compiler Docker; accept/compare on host in the existing lab.
Separate immutable object checkpoints; baseline, driver and production untouched.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import tempfile
import time
import uuid
from . import elf01_accounting as e
from . import elf03a_qualification as a3

BASE='runtime/reports/elf03b'
LEVELS=('O2','Oz')
KNOWN_BASE='77cd9a537fb101d8f0a2cc59ea279311b50ebfa16f861d85bfafd5f6a229a1be'
KNOWN_19={'O2':'c55bd18fb6de07eabf148cc75927163ee4d29ece1df8e27a95d15a21b911665d', 'Oz':'6d4d6b9faa066d74affe0d44fa559c25a5473eac6096fdbf3b95e8c69c3f3642'}
GATES={'NATIVE_PAIR_OPAQUE_HTTP','SLH_CONCURRENT_HTTP','SLH_CROSS_HUB_MSK','SLH_FDB_RESTART_PERSISTENCE','SLH_HUB_RESTART_PERSISTENCE','SLH_NATIVE_START','SLH_REAL_FDB','SLH_WORKER_SESSION'}


def exports(nm,obj):
    return sorted({line.split()[0] for line in subprocess.check_output([str(nm),'-g','--defined-only','--format=posix',str(obj)],text=True).splitlines() if line.strip()})


def sizes(obj):
    elf=e.ELF(obj)
    return dict(object_bytes=elf.size,text_bytes=sum(s['size'] for s in elf.sections if s['type']!=8 and s['flags']&4),allocated_file_bytes=sum(s['size'] for s in elf.sections if s['type']!=8 and s['flags']&2),function_symbols=sum(s['type']==2 for s in elf.symbols))


def part_spec(binary,part,folder,level,baseline_sha,image):
    i=part['id'];row=binary['parts'][str(i)];recipe=row['recipe'];d=folder/f'part{i:03}'
    e.require(recipe['flags']==['-std=c11','-O0','-fno-lto','-c'] and recipe['source_sha256']==part['source_sha256'] and recipe['asset_sha256']==part['asset_sha256'],'Original part recipe drift')
    e.require(not ({'program.c','program.bend'} & set(part['asset_sha256'])),'Companion input name collision')
    inputs={'program.c':row['c_sha256'],'program.bend':part['source_sha256'],**part['asset_sha256']}
    for name,h in inputs.items():
        e.require(Path(name).name==name and name not in ('part.o','receipt.json','localize.txt'),'Invalid input filename')
        e.verify(d/name,h)
    e.verify(d/'part.o',row['object']['sha256'],row['object']['bytes'])
    return dict(partition=i,level=level,baseline_sha256=baseline_sha,baseline_object_sha256=row['object']['sha256'],baseline_object_bytes=row['object']['bytes'],inputs=inputs,compiler_sha256=recipe['cc'],localizer_sha256=recipe['localizer'],image_id=image,flags=['-std=c11','-'+level,'-fno-lto','-c'])


def validate_checkpoint(folder,spec):
    r=e.read(folder/'receipt.json')
    e.require(r.get('schema')=='py2bend.elf03b.object.v1' and r.get('status')=='OBJECT_READY_NOT_QUALIFIED' and r.get('spec')==spec,'Checkpoint identity mismatch: '+str(folder))
    obj=e.verify(folder/'part.o',r['sha256'],r['object_bytes'])
    e.require(sizes(obj)=={k:r[k] for k in ('object_bytes','text_bytes','allocated_file_bytes','function_symbols')},'Checkpoint size evidence mismatch')
    expected=sorted([f'b03v6_part{spec["partition"]}']+(['b03v_shared_scalar'] if spec['partition']==0 else []))
    e.require(r['exports']==r['baseline_exports']==expected,'Export evidence mismatch')
    if spec['baseline_sha256']==KNOWN_BASE and spec['partition']==19:
        e.require(r['sha256']==KNOWN_19[spec['level']],'Part019 differs from measured optimization')
    return r,obj


def compile_part(folder,source,spec,cc,localizer,nm,timeout):
    e.require(not folder.exists(),'Checkpoint already exists')
    e.require(e.digest(cc)==spec['compiler_sha256'] and e.digest(localizer)==spec['localizer_sha256'],'Compiler/localizer identity mismatch')
    baseline=source/'part.o';expected=exports(nm,baseline);base=sizes(baseline);started=time.monotonic()
    e.require(expected==sorted([f'b03v6_part{spec["partition"]}']+(['b03v_shared_scalar'] if spec['partition']==0 else [])),'Original export ABI mismatch')
    # Keep failed compiler logs in unique scratch directories; only complete
    # verified objects are renamed into the checkpoint namespace.
    tmp=Path(tempfile.mkdtemp(prefix=f'.part{spec["partition"]:03}-',dir=folder.parent))
    try:
        # Native compiler scratch on guest filesystem, as in the measured probe.
        with tempfile.TemporaryDirectory(prefix='elf03b-compile-') as work:
            scratch=Path(work)
            for name,h in spec['inputs'].items():
                if name!='program.bend':shutil.copy2(source/name,scratch/name);e.verify(scratch/name,h)
            cmd=[str(cc),*spec['flags'],'program.c','-o','part.o']
            print('ELF03B COMPILE',spec['level'],spec['partition'],flush=True)
            with (tmp/'stdout.log').open('wb') as stdout,(tmp/'stderr.log').open('wb') as stderr:
                subprocess.run(cmd,cwd=scratch,stdout=stdout,stderr=stderr,timeout=timeout,check=True)
            obj=scratch/'part.o';subprocess.run([str(localizer),'--redefine-sym',f'main=b03v6_part{spec["partition"]}',str(obj)],check=True)
            rest=set(exports(nm,obj))-set(expected)
            if rest:
                loc=scratch/'localize.txt';loc.write_text('\n'.join(sorted(rest))+'\n');subprocess.run([str(localizer),'--localize-symbols='+str(loc),str(obj)],check=True)
            actual=exports(nm,obj);e.require(actual==expected,'Export ABI changed')
            r=dict(schema='py2bend.elf03b.object.v1',status='OBJECT_READY_NOT_QUALIFIED',spec=spec,sha256=e.digest(obj),**sizes(obj),baseline=base,baseline_exports=expected,exports=actual,seconds=round(time.monotonic()-started,3),command=cmd)
            shutil.copyfile(obj,tmp/'part.o')
        for name,h in spec['inputs'].items():e.verify(source/name,h)
        e.verify(baseline,spec['baseline_object_sha256'],spec['baseline_object_bytes'])
        e.save(tmp/'receipt.json',r);validate_checkpoint(tmp,spec);tmp.rename(folder)
        return r,folder/'part.o'
    except (Exception,KeyboardInterrupt) as exc:
        e.save(tmp/'failure.json',dict(status='FAIL',diagnostic=f'{type(exc).__name__}: {exc}',spec=spec));raise


def link_command(folder,binary,expected,replacements,dest):
    cmd=list(binary['stages']['ELF_LINK']['command']);e.require(cmd.count('-o')==1 and cmd.index('-o')==len(cmd)-2,'Unexpected link recipe')
    e.require(Path(cmd[-1]).resolve()==folder/'linked.bin' and not dest.exists() and dest.resolve()!=folder/'linked.bin','Invalid derivative destination')
    inputs=[Path(v).resolve() for v in cmd[1:-2] if v.endswith('.o')]
    e.require(len(inputs)==len(expected) and set(inputs)==set(expected),'Link object inventory mismatch')
    e.require(Path(cmd[0]).name=='clang-19' and cmd[1:-2].count('-fno-lto')==1 and all(v in ('-fno-lto','-lpthread','-lm','-ldl') or v.endswith('.o') for v in cmd[1:-2]),'Unexpected link flags')
    e.require(set(replacements)==set(expected)-{folder/'driver.o'},'Every partition and only partitions must be replaced')
    e.require(len(set(replacements.values()))==len(replacements) and all(p.is_file() and p.resolve() not in expected for p in replacements.values()),'Invalid replacement objects')
    for p,h in expected.items():e.verify(p,h)
    return [str(replacements.get(Path(v).resolve(),v)) if v.endswith('.o') else v for v in cmd[:-1]]+[str(dest)]


def context(root,acceptance,sha,level):
    a,ev,binary,manifest,elf,expected=a3.identity(root,acceptance,sha)
    receipt=e.read(e.record(root,a['compiler_receipt']));image=receipt['image_id']
    e.require({p['id'] for p in manifest['parts']}==set(range(61)),'Unexpected partition numbering')
    specs=[part_spec(binary,p,elf.parent,level,sha,image) for p in sorted(manifest['parts'],key=lambda p:p['id'])]
    return binary,elf,expected,image,specs


def build_record(acceptance,sha,elf,expected,level,rows,dest,command):
    return dict(schema='py2bend.elf03b.build.v1',status='DERIVATIVE_LINKED_NOT_QUALIFIED',baseline_sha256=sha,acceptance_sha256=e.digest(acceptance),baseline_bytes=elf.stat().st_size,level=level,objects=rows,driver_sha256=expected[elf.parent/'driver.o'],sha256=e.digest(dest),bytes=dest.stat().st_size,text_bytes=sum(s['size'] for s in e.ELF(dest).sections if s['name']=='.text'),command=command,production_promotion=False,publication=False)


def inventory(out,specs):
    rows=[];replacements={}
    for spec in specs:
        p=out/f'part{spec["partition"]:03}';r,obj=validate_checkpoint(p,spec)
        rows.append(dict(partition=spec['partition'],receipt_sha256=e.digest(p/'receipt.json'),sha256=r['sha256'],object_bytes=r['object_bytes'],text_bytes=r['text_bytes'],seconds=r['seconds']))
        replacements[spec['partition']]=obj
    return rows,replacements


def validate_build(root,acceptance,sha,level,out,ctx=None):
    binary,elf,expected,image,specs=ctx or context(root,acceptance,sha,level)
    r=e.read(out/'build.json');e.require(r.get('schema')=='py2bend.elf03b.build.v1' and r.get('status')=='DERIVATIVE_LINKED_NOT_QUALIFIED' and r.get('baseline_sha256')==sha and r.get('acceptance_sha256')==e.digest(acceptance) and r.get('level')==level and r.get('publication') is False and r.get('production_promotion') is False,'Invalid build receipt')
    rows,_=inventory(out,specs);e.require(rows==r['objects'] and r['driver_sha256']==expected[elf.parent/'driver.o'],'Build inventory drift')
    for p,h in expected.items():e.verify(p,h)
    dest=e.verify(out/'slh-linux-x86_64',r['sha256'],r['bytes']);e.require(r['baseline_bytes']==elf.stat().st_size and r['bytes']<r['baseline_bytes'],'Invalid size result')
    return r,dest


def build(root,acceptance,sha,level,out,timeout,max_new):
    # Linux guest only. Advisory lock is released on process death; no stale lock cleanup.
    out.mkdir(parents=True,exist_ok=True)
    with (out/'build.lock').open('a+b') as lock:
        lock.seek(0,2)
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0)
        if os.name=='nt':
            import msvcrt;msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl;fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ctx=context(root,acceptance,sha,level);binary,elf,expected,image,specs=ctx
        e.require(os.environ.get('PY2BEND_IMAGE_ID')==image,'Certified compiler image required')
        cc=Path(binary['stages']['ELF_LINK']['command'][0]);localizer=Path(shutil.which('objcopy') or 'missing');nm=shutil.which('nm');e.require(nm,'nm unavailable')
        if (out/'build.json').is_file():
            r,_=validate_build(root,acceptance,sha,level,out,ctx);print('ELF03B ALREADY_LINKED',json.dumps(r),flush=True);return 0
        new=0;complete=0
        # Part019 first checks the already measured O2/Oz hash before investing in the rest.
        for spec in sorted(specs,key=lambda s:(s['partition']!=19,s['partition'])):
            i=spec['partition'];p=out/f'part{i:03}'
            if p.exists():r,_=validate_checkpoint(p,spec)
            elif max_new is not None and new>=max_new:continue
            else:
                r,_=compile_part(p,elf.parent/f'part{i:03}',spec,cc,localizer,nm,timeout);new+=1
            complete+=1;print('ELF03B OBJECT',level,f'{complete}/61',i,r['object_bytes'],r['sha256'],flush=True)
            e.save(out/'progress.json',dict(status='IN_PROGRESS',completed=complete,new_this_invocation=new,level=level,baseline_sha256=sha))
        if complete!=61:
            e.save(out/'progress.json',dict(status='CHECKPOINTED_INCOMPLETE',completed=complete,new_this_invocation=new,level=level,baseline_sha256=sha));print('ELF03B CHECKPOINTED',level,complete,flush=True);return 0
        rows,byid=inventory(out,specs);replacements={elf.parent/f'part{i:03}/part.o':p for i,p in byid.items()}
        dest=out/'slh-linux-x86_64'
        # Link to unique scratch path, commit receipt+binary together as far as possible.
        # A crash between rename and receipt can recover only by re-linking and comparing hashes.
        with tempfile.TemporaryDirectory(prefix='.link-',dir=out) as td:
            tmp=Path(td)/'slh-linux-x86_64';cmd=link_command(elf.parent,binary,expected,replacements,tmp)
            with (out/'link.stdout.log').open('wb') as stdout,(out/'link.stderr.log').open('wb') as stderr:
                subprocess.run(cmd,cwd=elf.parent,stdout=stdout,stderr=stderr,timeout=timeout,check=True)
            e.require(tmp.stat().st_size<elf.stat().st_size,'Full derivative is not smaller')
            e.verify(elf,sha)
            for p,h in expected.items():e.verify(p,h)
            for i,p in byid.items():e.verify(p,rows[i]['sha256'],rows[i]['object_bytes'])
            if dest.exists():e.verify(dest,e.digest(tmp),tmp.stat().st_size)
            else:tmp.rename(dest)
            r=build_record(acceptance,sha,elf,expected,level,rows,dest,cmd);e.save(out/'build.json',r)
        e.save(out/'progress.json',dict(status='DERIVATIVE_LINKED_NOT_QUALIFIED',completed=61,new_this_invocation=new,level=level,baseline_sha256=sha))
        print('ELF03B LINKED',level,r['bytes'],r['sha256'],out/'build.json',flush=True);return 0


def accept_one(root,acceptance,sha,level,base,out):
    from tools.native_managed import candidate as c,run as lab
    if level=='baseline':
        _,_,_,_,dest,_=a3.identity(root,acceptance,sha);r=dict(bytes=dest.stat().st_size,sha256=sha);build_sha=e.digest(acceptance)
    else:r,dest=validate_build(root,acceptance,sha,level,base/level);build_sha=e.digest(base/level/'build.json')
    out.mkdir(parents=True,exist_ok=False);stage=out/'artifacts';attempted=False
    report=dict(schema='py2bend.elf03b.operational.v1',status='FAIL',level=level,baseline_sha256=sha,sha256=r['sha256'],bytes=r['bytes'],build_sha256=build_sha,production_promotion=False,publication=False,gates={})
    e.save(out/'report.json',report)
    try:
        seh=c.pinned_seh(root);assets=c.stage_pair(stage,dest,seh,candidate_name='slh-linux-x86_64');e.require(assets['slh-linux-x86_64']==(r['bytes'],r['sha256']),'Staged ELF drift')
        staged=out/'inputs';report['inputs']=lab.stage_inputs(root,staged,'combined');data=e.read(staged/'input-manifest.json')
        provenance=dict(kind='LOCAL_UNPUBLISHED_ELF03B_COMPARISON',level=level,baseline_sha256=sha,slh_sha256=r['sha256'],build_report_sha256=build_sha,seh_origin=lab.TAG,peer_source_revision=lab.SOURCE)
        # Compare identical peer inputs, excluding the intentionally changed release identity.
        report['peer_input_identity']=data['source_and_peer_sha256'];data.update(release_assets=assets,artifact_provenance=provenance);lab.save(staged/'input-manifest.json',data)
        report['inputs']['input_manifest_sha256']=e.digest(staged/'input-manifest.json');report['artifact_provenance']=provenance;report['assets']=assets
        e.require(lab.command(['docker','info','--format','{{.OSType}}'],timeout=30).decode().strip()=='linux','Docker Linux required');image=lab.build_image(out);report['image']=image;e.save(out/'report.json',report)
        started=time.monotonic();attempted=True;result=lab.run_guest(out,image,staged,stage,'combined');report['wall_seconds']=round(time.monotonic()-started,3);report['gates']['combined']=result
        e.require(c.admit_guest('combined',result,assets,provenance,diagnostic=False),'Normal eight-gate acceptance failed')
        e.verify(dest,r['sha256'],r['bytes']);e.verify(seh,assets[seh.name][1],assets[seh.name][0]);e.verify(acceptance if level=='baseline' else base/level/'build.json',build_sha)
        report['status']='PASS'
    except (Exception,KeyboardInterrupt) as exc:
        report['diagnostic']=f'{type(exc).__name__}: {exc}'
        if isinstance(exc,KeyboardInterrupt):raise
    finally:
        if stage.exists() and (not attempted or report['gates'].get('combined',{}).get('cleanup_exit')==0):
            try:shutil.rmtree(stage)
            except OSError as exc:report.update(status='FAIL',cleanup_diagnostic=str(exc))
        e.save(out/'report.json',report);print('ELF03B ACCEPT',level,report['status'],out/'report.json',flush=True)
    return report


def summarize(samples,rounds):
    expected=['baseline','O2','Oz'];by={k:[] for k in expected}
    for r in samples:by[r['level']].append(r)
    complete=all(len(by[k])==rounds and all(r['status']=='PASS' for r in by[k]) for k in expected)
    if not complete:return dict(status='FAIL_OR_INCOMPLETE',variants={k:[r['status'] for r in v] for k,v in by.items()})
    first=samples[0];same=all(r['image']==first['image'] and r['peer_input_identity']==first['peer_input_identity'] and r['assets']['seh-linux-x86_64']==first['assets']['seh-linux-x86_64'] for r in samples)
    if not same:return dict(status='COMPARISON_INPUT_DRIFT')
    result={}
    for level,rs in by.items():
        e.require(len({(r['sha256'],r['bytes']) for r in rs})==1,'Variant artifact drift between rounds')
        gates=[r['gates']['combined']['guest']['gates'] for r in rs];e.require(all(set(g)==GATES and all(v['status']=='PASS' for v in g.values()) for g in gates),'Gate mismatch')
        totals=[sum(v['seconds'] for v in g.values()) for g in gates]
        result[level]=dict(bytes=rs[0]['bytes'],sha256=rs[0]['sha256'],gate_seconds_median={k:statistics.median(g[k]['seconds'] for g in gates) for k in sorted(GATES)},gate_total_seconds_samples=totals,gate_total_seconds_median=statistics.median(totals),lab_wall_seconds_samples=[r['wall_seconds'] for r in rs],slh_sampled_peak_hwm_kib=[max((int(p['proc_resource_sample']['VmHWM'].split()[0]) for p in r['gates']['combined']['guest'].get('processes',[]) if p.get('name','').startswith('smoke-hub') and p.get('proc_resource_sample',{}).get('VmHWM')),default=None) for r in rs])
    for level,row in result.items():
        row['size_delta_bytes']=row['bytes']-result['baseline']['bytes'];row['gate_total_ratio']=row['gate_total_seconds_median']/result['baseline']['gate_total_seconds_median']
    return dict(status='ELF03B_COMPARISON_REQUESTED_GATES_PASS',variants=result,scope='Repeated isolated acceptance gate timings and sampled SLH high-water RSS; not a throughput, CPU, controlled memory, or exhaustive equivalence benchmark. No automatic optimization-policy selection.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['build','accept','compare']);p.add_argument('--run-id',required=True);p.add_argument('--acceptance',required=True);p.add_argument('--sha256',required=True);p.add_argument('--level',choices=LEVELS);p.add_argument('--timeout',type=int,default=1800);p.add_argument('--max-new',type=int);p.add_argument('--rounds',type=int,default=3);a=p.parse_args(argv);root=e.ROOT
    try:
        e.require(re.fullmatch('[a-f0-9]{32}',a.run_id) and e.SHA.fullmatch(a.sha256) and a.timeout>0 and (a.max_new is None or a.max_new>0) and a.rounds>=2,'Invalid arguments')
        acceptance=e.resolve(root,a.acceptance);e.require(acceptance.is_relative_to(root/'runtime/reports/native-managed/candidates') and acceptance.name=='report.json','Invalid baseline receipt')
        base=e.resolve(root,Path(BASE)/a.run_id);e.require(base.is_relative_to(root/BASE),'Invalid output path')
        if a.action=='build':
            e.require(a.level in LEVELS,'Build level required')
            return build(root,acceptance,a.sha256,a.level,base/a.level,a.timeout,a.max_new)
        e.require(a.max_new is None,'--max-new only applies to build')
        if a.action=='accept':
            e.require(a.level in LEVELS,'Acceptance level required');r=accept_one(root,acceptance,a.sha256,a.level,base,base/a.level/'acceptance'/uuid.uuid4().hex);return 0 if r['status']=='PASS' else 1
        e.require(a.level is None,'Compare always uses both optimized variants')
        for level in LEVELS:validate_build(root,acceptance,a.sha256,level,base/level)
        out=base/'comparisons'/uuid.uuid4().hex;out.mkdir(parents=True);samples=[];receipts=[]
        result=dict(schema='py2bend.elf03b.comparison.v1',status='INCOMPLETE',baseline_sha256=a.sha256,rounds=a.rounds,production_promotion=False,publication=False,samples=receipts)
        e.save(out/'report.json',result)
        for i in range(a.rounds):
            variants=('baseline','O2','Oz');offset=i%3;order=variants[offset:]+variants[:offset]
            for level in order:
                trial=out/f'round{i+1:02}-{level}';r=accept_one(root,acceptance,a.sha256,level,base,trial);samples.append(r);receipts.append(dict(level=level,round=i+1,status=r['status'],path=str(trial/'report.json'),sha256=e.digest(trial/'report.json')));e.save(out/'report.json',result)
        result.update(summarize(samples,a.rounds));e.save(out/'report.json',result);print('ELF03B',result['status'],out/'report.json',flush=True);return 0 if result['status']=='ELF03B_COMPARISON_REQUESTED_GATES_PASS' else 1
    except (Exception,KeyboardInterrupt) as exc:print('ELF03B REFUSED',type(exc).__name__,str(exc),flush=True);return 2


if __name__=='__main__':raise SystemExit(main())
