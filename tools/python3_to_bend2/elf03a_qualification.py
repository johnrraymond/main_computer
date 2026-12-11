"""Relink one optimized part019 into the admitted SLH; use existing isolated lab.
Run build inside certified compiler Docker; run accept on Windows host.
Never replace baseline, claim a law-build receipt for a derivative, or promote.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from . import elf01_accounting as e
from . import elf02_expansion as x

BASE='runtime/reports/elf03a'
PART=19
LEVEL='-Oz'


def link_command(folder,binary,expected,replacement,dest):
    cmd=list(binary['stages']['ELF_LINK']['command'])
    e.require(cmd.count('-o')==1 and cmd.index('-o')==len(cmd)-2,'Unexpected link recipe')
    i=cmd.index('-o')
    e.require(Path(cmd[-1]).resolve()==folder/'linked.bin','Link output drift')
    inputs=[Path(v).resolve() for v in cmd[1:i] if v.endswith('.o')]
    e.require(len(inputs)==len(expected) and set(inputs)==set(expected),'Link object inventory mismatch')
    e.require(Path(cmd[0]).name=='clang-19' and cmd[1:i].count('-fno-lto')==1 and all(v in ('-fno-lto','-lpthread','-lm','-ldl') or v.endswith('.o') for v in cmd[1:i]),'Unexpected link flags')
    target=folder/f'part{PART:03}/part.o'
    e.require(target in expected and dest.resolve()!= (folder/'linked.bin').resolve() and not dest.exists(),'Invalid derivative output')
    e.require(replacement.resolve() not in expected and replacement.is_file(),'Invalid replacement object')
    for p,h in expected.items():e.verify(p,h)
    return [str(replacement) if v.endswith('.o') and Path(v).resolve()==target else v for v in cmd[:-1]]+[str(dest)]


def identity(root,acceptance,sha):
    a,ev,binary,manifest,elf=e.accept(root,acceptance,sha)
    e.require(len(manifest['parts'])==61 and PART in {p['id'] for p in manifest['parts']},'Unexpected qualified partition inventory')
    expected={elf.parent/f'part{p["id"]:03}/part.o':binary['parts'][str(p['id'])]['object']['sha256'] for p in manifest['parts']}
    expected[elf.parent/'driver.o']=binary['driver_object']['sha256']
    return a,ev,binary,manifest,elf,expected


def build(root,acceptance,sha,object_sha,out,timeout):
    a,ev,binary,manifest,elf,expected=identity(root,acceptance,sha)
    e.require(os.environ.get('PY2BEND_IMAGE_ID')==e.read(e.record(root,a['compiler_receipt']))['image_id'],'Certified compiler image required')
    # The prior experiment reproduced O0 byte-identically and measured this Oz
    # object; regenerate only Oz and require its independently supplied hash.
    probe=x.probe(root,acceptance,sha,out,[PART],[LEVEL],timeout,retain=True)
    e.save(out/'probe.json',probe)
    e.require(probe['status']=='ELF02_PROBES_MEASURED','Oz probe incomplete')
    variant=probe['partitions'][0]['variants'][0]
    obj=e.verify(out/'part019-Oz.o',object_sha,variant['object_bytes'])
    e.require(variant['sha256']==object_sha,'Oz result differs from measured object')
    dest=out/'slh-linux-x86_64'
    cmd=link_command(elf.parent,binary,expected,obj,dest)
    with (out/'link.stdout.log').open('wb') as stdout,(out/'link.stderr.log').open('wb') as stderr:
        subprocess.run(cmd,cwd=elf.parent,stdout=stdout,stderr=stderr,timeout=timeout,check=True)
    candidate=e.ELF(dest);e.require(candidate.size<elf.stat().st_size,'Derivative did not reduce ELF size')
    for p,h in expected.items():e.verify(p,h)
    e.verify(elf,sha)
    return dict(schema='py2bend.elf03a.build.v1',status='DERIVATIVE_LINKED_NOT_QUALIFIED',baseline_sha256=sha,acceptance_sha256=e.digest(acceptance),baseline_bytes=elf.stat().st_size,object_sha256=object_sha,object_bytes=obj.stat().st_size,partition=PART,level=LEVEL,sha256=e.digest(dest),bytes=candidate.size,text_bytes=sum(s['size'] for s in candidate.sections if s['name']=='.text'),command=cmd,unchanged_objects=len(expected)-1,production_promotion=False,publication=False)


def validate_build(root,acceptance,sha,object_sha,out):
    a,ev,binary,manifest,elf,expected=identity(root,acceptance,sha)
    r=e.read(out/'build.json')
    e.require(r.get('schema')=='py2bend.elf03a.build.v1' and r.get('status')=='DERIVATIVE_LINKED_NOT_QUALIFIED' and r.get('baseline_sha256')==sha and r.get('acceptance_sha256')==e.digest(acceptance) and r.get('object_sha256')==object_sha and r.get('partition')==PART and r.get('level')==LEVEL and r.get('production_promotion') is False and r.get('publication') is False,'Derivative build evidence mismatch')
    obj=e.verify(out/'part019-Oz.o',object_sha,r['object_bytes']);dest=e.verify(out/'slh-linux-x86_64',r['sha256'],r['bytes'])
    e.require(r['bytes']<elf.stat().st_size and r['unchanged_objects']==len(expected)-1,'Derivative inventory mismatch')
    for p,h in expected.items():e.verify(p,h)
    return r,dest


def operational(root,acceptance,sha,object_sha,out):
    # Host-only imports; do not nest Docker inside compiler guest.
    from tools.native_managed import candidate as c, run as lab
    r,dest=validate_build(root,acceptance,sha,object_sha,out)
    run=out/'acceptance';run.mkdir(exist_ok=False)
    report=dict(schema='py2bend.elf03a.operational.v1',status='FAIL',build_sha256=e.digest(out/'build.json'),baseline_sha256=sha,sha256=r['sha256'],bytes=r['bytes'],production_promotion=False,publication=False,gates={})
    stage=run/'artifacts';attempted=False
    try:
        seh=c.pinned_seh(root);assets=c.stage_pair(stage,dest,seh,candidate_name='slh-linux-x86_64')
        e.require(assets['slh-linux-x86_64']==(r['bytes'],r['sha256']),'Staged derivative mismatch')
        staged=run/'inputs';report['inputs']=lab.stage_inputs(root,staged,'combined')
        data=e.read(staged/'input-manifest.json')
        provenance=dict(kind='LOCAL_UNPUBLISHED_OPTIMIZED_SLH_DERIVATIVE',baseline_sha256=sha,slh_sha256=r['sha256'],optimized_object_sha256=object_sha,build_report_sha256=report['build_sha256'],seh_origin=lab.TAG,peer_source_revision=lab.SOURCE)
        data.update(release_assets=assets,artifact_provenance=provenance);lab.save(staged/'input-manifest.json',data)
        report['inputs']['input_manifest_sha256']=e.digest(staged/'input-manifest.json');report['artifact_provenance']=provenance;report['assets']=assets
        e.require(lab.command(['docker','info','--format','{{.OSType}}'],timeout=30).decode().strip()=='linux','Docker Linux engine required')
        image=lab.build_image(run);report['image']=image;lab.save(run/'report.json',report)
        attempted=True;result=lab.run_guest(run,image,staged,stage,'combined');report['gates']['combined']=result
        e.require(c.admit_guest('combined',result,assets,provenance,diagnostic=False),'Normal eight-gate derivative acceptance failed')
        validate_build(root,acceptance,sha,object_sha,out);e.verify(seh,assets[seh.name][1],assets[seh.name][0]);e.verify(out/'build.json',report['build_sha256'])
        report['status']='ELF03A_OPTIMIZED_PART_REQUESTED_GATES_PASS'
    except (Exception,KeyboardInterrupt) as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:
        if stage.exists() and (not attempted or report['gates'].get('combined',{}).get('cleanup_exit')==0):
            try:shutil.rmtree(stage)
            except OSError as exc:report.update(status='FAIL',cleanup_diagnostic=str(exc))
        lab.save(run/'report.json',report);print('ELF03A',report['status'],run/'report.json',flush=True)
    return 0 if report['status']=='ELF03A_OPTIMIZED_PART_REQUESTED_GATES_PASS' else 1


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['build','accept']);p.add_argument('--run-id',required=True);p.add_argument('--acceptance',required=True);p.add_argument('--sha256',required=True);p.add_argument('--object-sha256',required=True);p.add_argument('--timeout',type=int,default=1800);a=p.parse_args(argv)
    root=e.ROOT
    try:
        e.require(re.fullmatch('[a-f0-9]{32}',a.run_id) and e.SHA.fullmatch(a.sha256) and e.SHA.fullmatch(a.object_sha256) and a.timeout>0,'Invalid run or hash')
        acceptance=e.resolve(root,a.acceptance);e.require(acceptance.is_relative_to(root/'runtime/reports/native-managed/candidates') and acceptance.name=='report.json','Invalid baseline receipt')
        out=e.resolve(root,Path(BASE)/a.run_id);e.require(out.is_relative_to(root/BASE),'Invalid output directory')
        if a.action=='accept':return operational(root,acceptance,a.sha256,a.object_sha256,out)
        out.mkdir(parents=True,exist_ok=False)
        try:r=build(root,acceptance,a.sha256,a.object_sha256,out,a.timeout)
        except (Exception,KeyboardInterrupt) as exc:r=dict(status='FAIL',diagnostic=f'{type(exc).__name__}: {exc}',production_promotion=False)
        e.save(out/'build.json',r);print('ELF03A',json.dumps(r),flush=True);print('ELF03A BUILD REPORT',out/'build.json',flush=True)
        return 0 if r['status']=='DERIVATIVE_LINKED_NOT_QUALIFIED' else 1
    except (Exception,KeyboardInterrupt) as exc:print('ELF03A REFUSED',type(exc).__name__,str(exc),flush=True);return 2


if __name__=='__main__':raise SystemExit(main())
