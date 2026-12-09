"""Local-only incremental SLH candidate from the sealed BIN03A retained build.

No production admission, publication, installer, or receiver writes. A fresh
partition plan is compared with the historical plan; only root scalar runtime
changes are authorized. Retained object/C bytes are never rewritten.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from .docker_guest import atomic_json
from . import b03v6_blocker_smoke as v6
from . import b03v_link_acceptance as link
from . import b03v_native_bakeoff as bake
from . import b03d_compile
from .distribution_stage import FULL_STATUS, FULL_GATES
from main_computer.revision_service import native_incremental as inc
from main_computer.revision_service import native_preparation as prep
from main_computer.revision_service.binaries import fingerprint

ROOT=Path(__file__).resolve().parents[2]
BASE='runtime/reports/native-managed/candidates'
BASELINE_ELF='050b824b704371bc606c62fec12f900e9e310876cf2fc9e8989a785ee5277a03'
BASELINE_SIZE=588297600
SCHEMA='mc.native-managed.slh-local-candidate.v1'
FLAGS=['-std=c11','-O0','-fno-lto','-c']
ALLOWED_ASSET='native_scalar_effects.c'

def require(ok,msg):
    if not ok:raise ValueError(msg)

def digest(path):return fingerprint(path)[1]
def read(path):return json.loads(Path(path).read_bytes())
def rel(root,path):return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()

def folder_for(root,run_id):
    require(re.fullmatch(r'[a-f0-9]{32}',run_id),'Invalid local candidate run ID')
    return prep.report_path(root,Path(root)/BASE/run_id)

def pinned_file(root,folder,name,h):
    require(Path(name).name==name and re.fullmatch(r'[a-f0-9]{64}',h),'Invalid retained file record')
    q=folder/name
    require(not folder.is_symlink() and folder.resolve().is_relative_to((root/'runtime/reports').resolve()),'Historical component directory escaped reports')
    require(not q.is_symlink() and q.resolve().is_relative_to(folder.resolve()) and q.is_file() and digest(q)==h,'Retained bytes changed: '+str(q))
    return q

def historical(root,image):
    """Use sealed stage outputs, not a filename, timestamp, or current recipe."""
    errors=[]
    for path in sorted((root/'runtime/reports/native-distribution/stage-runs').glob('*/*/stage.json')):
        try:
            request=read(path.parent/'request.json');recipe=request['recipe']
            if recipe.get('stage') not in ('slh_retain','slh_build') or recipe.get('toolchain',{}).get('image_id')!=image:continue
            ref=inc.make_ref(root,recipe,path.parent.name)
            hit=inc.inspect_stage(root,ref,recipe);files=hit['files']
            if fingerprint(files['binary'])!=(BASELINE_SIZE,BASELINE_ELF):continue
            full=read(files['report']);manifest=read(files['partition_manifest'])
            folder=files['partition_manifest'].parent
            require(files['binary']==folder/'linked.bin' and files['report'].parent==folder.parent,'Historical artifact layout differs')
            require(full['status']==FULL_STATUS and full['source_integrity']=='PASS' and full['production_promotion'] is False and full['blockers']==[],'Historical full build was incomplete')
            for name,status in FULL_GATES.items():require(full['stages'][name]['status']==status,'Historical gate incomplete: '+name)
            require(digest(files['partition_manifest'])==full['stages']['FULL_CLOSURE']['manifest_sha256'],'Historical manifest hash differs')
            require(full['stages']['FULL_BINARY']['linked']['sha256']==BASELINE_ELF,'Historical ELF hash differs')
            require(full['input_sha256']==manifest['source_sha256']==digest(files['retained_emission']),'Historical emission mismatch')
            return hit,full,manifest,folder
        except Exception as exc:errors.append(f'{path}: {type(exc).__name__}: {exc}')
    raise ValueError('No sealed same-image retained build for the published SLH. '+str(errors[-5:]))

def compiler_inputs(root):
    d=root/'tools/python3_to_bend2'
    return {rel(root,p):digest(p) for p in sorted(d.iterdir()) if p.is_file() and p.suffix in ('.py','.h','.c','.bend','.lean','.js')}

def without_assets(manifest):
    return {**manifest,'parts':[{k:v for k,v in part.items() if k!='asset_sha256'} for part in manifest['parts']]}

def partition_delta(old,current):
    require(without_assets(old)==without_assets(current),'Partition topology, bodies, source or ABI changed; runtime-only incremental build refused')
    changed=[]
    for before,after in zip(old['parts'],current['parts']):
        a,b=before['asset_sha256'],after['asset_sha256']
        require(set(a)==set(b),'Companion file inventory changed')
        delta=sorted(k for k in a if a[k]!=b[k])
        if delta:
            require(after['id']==0 and delta==[ALLOWED_ASSET],'Unexpected changed partition or companion: '+str(after['id'])+' '+str(delta))
            changed.append(after['id'])
    require(changed==[0],'Expected exactly the changed root scalar runtime; no implicit rebuild')
    return changed

def stock_recipe(part,image,tools):
    return {'source_sha256':part['source_sha256'],'asset_sha256':part['asset_sha256'],'part_id':part['id'],
            'image_id':image,'flags':FLAGS,**tools}

def verified_part(root,folder,part,record,image,tools):
    i=part['id'];d=folder/f'part{i:03}'
    recipe=record['recipe'];base=stock_recipe(part,image,tools)
    require(record['status']=='PASS' and {k:v for k,v in recipe.items() if k!='native_emitter'}==base,'Historical part recipe differs: '+str(i))
    files={'program.bend':part['source_sha256'],**part['asset_sha256'],'program.c':record['c_sha256'],'part.o':record['object']['sha256']}
    for name,h in files.items():pinned_file(root,d,name,h)
    obj=d/'part.o';require(obj.stat().st_size==record['object']['bytes'],'Historical object size differs')
    require(link.symbols(obj)=={f'b03v6_part{i}'}|({'b03v_shared_scalar'} if i==0 else set()),'Historical export drift: '+str(i))
    if 'native_emitter' in recipe:
        certpath=prep.report_path(root,record['emitter_validation_report']);cert=read(certpath)
        require(cert.get('status')=='PAIRED_BYTE_IDENTICAL_SCOPE_PASS' and cert.get('identity')==recipe['native_emitter'] and cert.get('production_promotion') is False,'Historical emitter certificate differs')
        if 'historical_certification' in cert:
            parent=prep.report_path(root,cert['historical_certification'])
            require(digest(parent)==cert['historical_certification_sha256'] and read(parent).get('status')=='PAIRED_BYTE_IDENTICAL_SCOPE_PASS','Historical emitter parent differs')
    return {'id':i,'object':inc.output_record(root,obj),'c_sha256':record['c_sha256'],'recipe':recipe}

def plan(root,folder,image):
    hit,full,old,old_folder=historical(root,image)
    inputs=compiler_inputs(root)
    # All service inputs must still match the original emission receipt. The
    # runtime-only correction does not authorize a new application source tree.
    old_entry=read(hit['files']['retained_emission_report'])['actual_entry']
    emitted=b03d_compile.run(root,folder/'emission',source_only=True,without_temporal=True,timeout=600)
    entry=emitted['actual_entry'];source=folder/'emission/actual_hub/program.bend'
    require(emitted['status']=='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED' and emitted['source_integrity']=='PASS' and entry['profile']=='STABLE_HUB_WITHOUT_TEMPORAL' and entry['entry_abi']=='service-none-return-v1','Current emission not admitted')
    require(entry['source_sha256']==old_entry['source_sha256'] and digest(source)==old['source_sha256']==entry['bend_sha256'],'Application or emitted Bend changed; separate build needed')
    text=source.read_bytes().decode('utf8');current=v6.plan_files(folder/'full',text,max_decls=2400,strategy='baseline')
    v6.verify_plan(folder/'full',text,current)
    current=read(folder/'full/manifest.json')
    changed=partition_delta(old,current)
    cc='/usr/bin/clang-19';bend=shutil.which('bend');objcopy=shutil.which('objcopy')
    require(bend and objcopy and Path(cc).is_file() and os.environ.get('CC')==cc,'Certified compiler executables missing')
    require(subprocess.check_output([bend,'version'],text=True).strip()=='bend 2.0.40','Unexpected Bend version')
    tools={'bend':digest(Path(bend).resolve()),'cc':digest(Path(cc).resolve()),'localizer':digest(Path(objcopy).resolve())}
    row=full['stages']['FULL_BINARY'];records=row['parts']
    require(set(records)=={str(p['id']) for p in old['parts']},'Historical component coverage differs')
    parts=[]
    for part in old['parts']:
        item=verified_part(root,old_folder,part,records[str(part['id'])],image,tools)
        item['action']='REBUILD' if part['id'] in changed else 'REUSE'
        parts.append(item)
        print('SLH LOCAL PLAN PART',part['id'],item['action'],flush=True)
    # Driver source and object have the same ABI, exact compiler and flags.
    driver=pinned_file(root,old_folder,'driver.c',old['driver_sha256'])
    driver_obj=pinned_file(root,old_folder,'driver.o',row['driver_object']['sha256'])
    expected=[cc,*FLAGS,str(driver),'-o',str(driver_obj)]
    require(row['stages']['DRIVER_OBJECT']['status']=='PASS' and row['stages']['DRIVER_OBJECT']['command']==expected,'Historical driver recipe differs')
    require(driver_obj.stat().st_size==row['driver_object']['bytes'],'Historical driver object size differs')
    require(compiler_inputs(root)==inputs and all(digest(root/k)==h for k,h in entry['source_sha256'].items()),'Inputs changed during planning')
    result={'historical_stage':hit['ref'],'historical_elf':BASELINE_ELF,'historical_manifest':inc.output_record(root,hit['files']['partition_manifest']),
            'current_manifest':inc.output_record(root,folder/'full/manifest.json'),'emission':inc.output_record(root,source),
            'compiler_inputs':inputs,'service_inputs':entry['source_sha256'],'tools':tools,'image_id':image,'parts':parts,
            'driver':inc.output_record(root,driver_obj),'rebuild':changed,'reuse_count':len(parts)-len(changed)}
    atomic_json(folder/'plan.json',result)
    print('SLH LOCAL PLAN',json.dumps({'rebuild':changed,'reuse_count':result['reuse_count'],'total':len(parts)}),flush=True)
    return result,current,bend,cc

def build(root,folder,plan,current,bend,cc):
    env=dict(os.environ)
    for k in ('BENDTT','PY3_SERVICE_SOURCE_ROOT','B03V6_REFUSE_REPLY','LD_LIBRARY_PATH'):env.pop(k,None)
    env['BENDRTS']='';env['BEND_NO_TELEMETRY']='1'
    budget=16*1024**3
    # Never ask the incumbent cache to implicitly rebuild a worker. Only the
    # admitted root is compiled, with the certified stock emitter.
    root_part=current['parts'][0];require(root_part['id']==0,'Missing root partition')
    row=v6.build_object(folder/'full',root_part,bend,cc,env,budget,None)
    require(row['status']=='PASS','Root object compilation failed: '+str(row.get('diagnostic',row['status'])))
    require(row['recipe']==stock_recipe(root_part,plan['image_id'],plan['tools']),'Fresh root recipe differs')
    root_obj=folder/'full/part000/part.o';fresh=inc.output_record(root,root_obj)
    require(fresh['sha256']==row['object']['sha256'] and fresh['size']==row['object']['bytes'],'Fresh object receipt differs')
    require(link.symbols(root_obj)=={'b03v6_part0','b03v_shared_scalar'},'Fresh root export drift')
    objects=[root_obj]+[inc.output_path(root,p['object']) for p in plan['parts'][1:]]
    driver=inc.output_path(root,plan['driver']);artifacts=folder/'artifacts';artifacts.mkdir()
    elf=artifacts/'slh-linux-x86_64';linkrow={'stages':{}}
    cmd=[cc,'-fno-lto',str(driver),*map(str,objects),'-lpthread','-lm','-ldl','-o',str(elf)]
    # Link logs live in a distinct folder, so budget_stage cannot overwrite
    # the campaign receipt or the retained full build report.
    linkfolder=folder/'link';linkfolder.mkdir()
    require(bake.budget_stage(linkfolder,linkrow,'ELF_LINK',cmd,cwd=linkfolder,env=env,budget=budget)['status']=='PASS','Local candidate link failed')
    require(len(objects)>1,'Missing-component control requires multiple partitions')
    negative=[x for x in cmd if x!=str(objects[-1])][:-1]+[str(linkfolder/'missing.bin')]
    neg=subprocess.run(negative,cwd=linkfolder,env=env,capture_output=True,text=True,timeout=120)
    require(neg.returncode!=0 and f'b03v6_part{len(objects)-1}' in neg.stderr,'Missing-component link control failed')
    require(compiler_inputs(root)==plan['compiler_inputs'] and all(digest(root/k)==h for k,h in plan['service_inputs'].items()),'Compiler/application input changed during build')
    inc.output_path(root,fresh);inc.output_path(root,plan['driver']);inc.output_path(root,plan['current_manifest']);inc.output_path(root,plan['emission'])
    for p in plan['parts'][1:]:inc.output_path(root,p['object'])
    size,sha=fingerprint(elf);prep.verify_blob(elf,{'size':size,'blob_sha256':sha,'platform':prep.PLATFORM})
    require(sha!=BASELINE_ELF,'Corrected candidate is identical to the failing published ELF')
    return {'candidate':inc.output_record(root,elf),'root_object':fresh,'root_recipe':row['recipe'],'linked_objects':len(objects),
            'rebuilt':1,'reused':len(objects)-1,'missing_component_control':{'exit':neg.returncode,'stderr':neg.stderr[-4000:]},'link':linkrow}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('plan','build'));p.add_argument('--run-id',required=True);a=p.parse_args(argv)
    image=os.environ.get('PY2BEND_IMAGE_ID','')
    require(sys.platform=='linux' and os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1' and re.fullmatch(r'sha256:[a-f0-9]{64}',image),'Certified Linux compiler guest required')
    folder=folder_for(ROOT,a.run_id);folder.mkdir(parents=True,exist_ok=False)
    report={'schema':SCHEMA,'run_id':a.run_id,'image_id':image,'action':a.action,'status':'FAIL','production_promotion':False,'publication':False}
    atomic_json(folder/'report.json',report)
    try:
        data,manifest,bend,cc=plan(ROOT,folder,image);report['plan']=inc.output_record(ROOT,folder/'plan.json')
        if a.action=='build':report.update(build(ROOT,folder,data,manifest,bend,cc));report['status']='LOCAL_ELF_BUILT_NOT_SERVICE_CERTIFIED'
        else:report['status']='PLAN_VERIFIED_NO_COMPILATION'
    except (Exception,KeyboardInterrupt) as exc:
        report['diagnostic']=f'{type(exc).__name__}: {exc}';print('SLH LOCAL FAIL',report['diagnostic'],flush=True)
    atomic_json(folder/'report.json',report)
    print('SLH LOCAL REPORT',str(folder/'report.json'),report['status'],flush=True)
    if report['status']=='FAIL':return 2
    print('SLH LOCAL SEAL',a.run_id,digest(folder/'report.json'),flush=True);return 0

if __name__=='__main__':raise SystemExit(main())
