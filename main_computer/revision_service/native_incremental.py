"""BIN03A4B: durable stage scheduler, using the incumbent certified Docker runner.

A stage hit requires its exact recipe, successful Docker execution and all
recorded output bytes. A failed/abandoned attempt cannot become a hit. Stage
results survive an interrupted pair preparation. No publisher operations.
"""
from __future__ import annotations
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import uuid
from . import native_preparation as p
from .binaries import atomic_write, fingerprint, raw_manifest, sha
from .service import RevisionError

SCHEMA='mc.native-distribution.stage.v1'
CAMPAIGN='mc.native-distribution.incremental.v1'
MODULE='distribution_stage'
EXPECTED={
    'seh_new_laws':'LAW_SEH_NEW_LAWS_PASS',
    'seh_current':'SEH_CURRENT_SCOPED_LAWS_VERIFIED',
    'adversarial':'LEAN_ADVERSARIAL_LAWS_SCOPED_OK',
    'seh_wire':'PASS',
    'seh_native':'B01_B02_SCOPED_NATIVE_PASS',
    'stable-hub_new_laws':'SCOPED_LAWS_PASS',
    'stable-hub_source_laws':'B03_SCOPED_SOURCE_LAWS_VERIFIED',
    'stable-hub_emission':'SERVICE_ENTRY_EMITTED_NOT_CERTIFIED',
    'stable-hub_retain':'FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED',
    'stable-hub_build':'FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED',
}
SEH=('seh_new_laws','seh_current','adversarial','seh_wire','seh_native')
STABLE_HUB_PROOFS=('stable-hub_new_laws','stable-hub_source_laws','adversarial')
STABLE_HUB=(*STABLE_HUB_PROOFS,'stable-hub_emission')
# Reviewed independent proof orchestration / models, not inputs to the native
# SEH emitter/acceptance or SLH source-only emitter. Do not exclude arbitrary
# proof_*.py: native harnesses import several of those modules.
PROOF_ONLY=frozenset('tools/python3_to_bend2/'+s for s in (
    'SEHGoverningLaws.lean','StableHubGoverningLaws.lean','AdversarialHistory.lean',
    'EffectHistory.lean','law_stable_hub.py','proof_current_seh.py',
    'proof_stable_hub.py','proof_adversarial_lean.py',
))
# The governing-law SEH wrapper is also the single authority for its Python
# wire probe. Keep it in that stage; native SEH uses B01/B02 directly.
ORCHESTRATION=frozenset('tools/python3_to_bend2/'+s for s in (
    'distribution_campaign.py','distribution_stage.py','law_seh.py'))
HOST_RECIPE='main_computer/revision_service/native_incremental.py'
GUEST_RECIPE='tools/python3_to_bend2/distribution_stage.py'
AUDIT_RECIPE='main_computer/revision_service/native_retained_audit.py'


def require(ok, message):
    if not ok:raise ValueError(message)


def stage_inputs(root, stage, targets):
    if stage=='adversarial':
        # The adversarial campaign's inventory and witnesses span both services.
        inputs={**targets['seh'],**targets['stable-hub']}
    else:
        inputs=dict(targets[stage.split('_',1)[0]])
    if stage in ('seh_native','seh_wire','stable-hub_emission','stable-hub_retain'):
        # Native execution/emission has a narrower deployment dependency set
        # than the shared proof census. A change in Hub credit logic must not
        # rebuild the SEH relay merely because the adversarial gate sees it.
        from tools.python3_to_bend2.coolify import discover
        from tools.python3_to_bend2.deployment import SEH_FILES,SEH_DOCKERFILE
        name='seh' if stage.startswith('seh_') else 'stable_hub'
        actual=next(s for s in discover(root) if s.name==name)
        deployed=set(actual.modules)|set(actual.required)
        if name=='seh':
            # Actual native namespace plus the real Python reference listener.
            deployed.update((*SEH_FILES,SEH_DOCKERFILE,'main_computer/__init__.py','main_computer/slh/__init__.py'))
        import ast
        from tools.python3_to_bend2.coolify import imports,read_python
        index={rel[:-3].replace('/','.').removesuffix('.__init__'):rel for rel in inputs if rel.endswith('.py')}
        queue=['tools/python3_to_bend2/'+('b01_b02_acceptance.py' if name=='seh' else 'b03d_compile.py')]
        # The incumbent discover() already closes application imports while
        # handling the package initializer's lazy desktop router specially.
        # Do not expand its lazy __getattr__ into the unrelated desktop.
        visited=set()
        while queue:
            rel=queue.pop()
            if rel in visited or rel not in inputs or not (Path(root)/rel).is_file():continue
            visited.add(rel);deployed.add(rel)
            module=rel[:-3].replace('/','.').removesuffix('.__init__')
            package=module if rel.endswith('/__init__.py') else module.rpartition('.')[0]
            queue.extend(index[n] for n in imports(ast.parse(read_python(Path(root)/rel),filename=rel),package,index) if n in index and index[n].startswith('tools/python3_to_bend2/'))
        # Retain compiler/fixture inputs, explicit build configuration and
        # discovered runtime sources; exclude only the other service's proof
        # census roots and reference suites not used by this stage.
        inputs={k:v for k,v in inputs.items() if k in deployed or (
            not k.startswith(('main_computer/','tests/')) or k.startswith('tests/fixtures/python3_to_bend2/'))}
        exclusions=PROOF_ONLY|(ORCHESTRATION if stage!='seh_wire' else ORCHESTRATION-{'tools/python3_to_bend2/law_seh.py'})
        inputs={k:v for k,v in inputs.items() if k not in exclusions or k in deployed}
    # The host and guest implement the stage recipe and are separately pinned.
    # Never make a proof pass survive a change to its scheduler/adapter.
    # Host-side orchestration need not itself be a committed native source file.
    # Fixture repositories may substitute the stage adapter in tests.
    return inputs


def recipe(root,stage,targets,toolchain,dependencies=None):
    require(stage in EXPECTED,'Unknown stage.')
    # Read these exact implementation files from the actual code tree. They
    # are also checked against the mounted tree by the guest before/after.
    impl={rel:fingerprint(Path(root)/rel)[1] for rel in (HOST_RECIPE,GUEST_RECIPE,AUDIT_RECIPE)
          if (Path(root)/rel).is_file()}
    require(set(impl)=={HOST_RECIPE,GUEST_RECIPE,AUDIT_RECIPE},'Incremental stage implementation files missing.')
    return {'schema':SCHEMA,'stage':stage,'expected':EXPECTED[stage],'toolchain':toolchain,
            'inputs':stage_inputs(root,stage,targets),'implementation':impl,
            'dependencies':dependencies or {}}


def key_for(r):return sha(raw_manifest(r))

def stage_dir(root,key,run_id):
    require(isinstance(key,str) and p.DIGEST.fullmatch(key) and isinstance(run_id,str) and p.RUN_ID.fullmatch(run_id),'Invalid stage identity.')
    return p.report_path(root,Path(root)/'runtime/reports/native-distribution/stage-runs'/key/run_id)


def args_for(key,run_id):return ['--key',key,'--run-id',run_id]


def verify_inputs(root,r):
    require(r.get('schema')==SCHEMA and r.get('stage') in EXPECTED and r.get('expected')==EXPECTED[r['stage']],'Invalid stage recipe.')
    require(set(r.get('implementation',{}))=={HOST_RECIPE,GUEST_RECIPE,AUDIT_RECIPE},'Incomplete stage implementation identity.')
    require(isinstance(r.get('inputs'),dict) and r['inputs'],'Missing stage input map.')
    for rel,h in {**{k:v['sha256'] for k,v in r['inputs'].items()},**r['implementation']}.items():
        require(isinstance(rel,str) and not PurePosixPath(rel).is_absolute() and '..' not in PurePosixPath(rel).parts and '\\' not in rel and p.DIGEST.fullmatch(h),'Malformed stage input.')
        path=Path(root)/rel
        require(not path.is_symlink() and path.resolve().is_relative_to(Path(root).resolve()) and fingerprint(path)[1]==h,'Stage input changed: '+rel)


def output_record(root,path):
    q=p.report_path(root,path);size,h=fingerprint(q)
    return {'path':q.relative_to(Path(root).resolve()).as_posix(),'size':size,'sha256':h}


def output_path(root,row):
    require(set(row)=={'path','size','sha256'} and isinstance(row['size'],int) and row['size']>0 and p.DIGEST.fullmatch(row['sha256']),'Invalid stage output record.')
    q=p.report_path(root,row['path']);require(fingerprint(q)==(row['size'],row['sha256']),'Stage output missing or changed: '+row['path']);return q


def docker_stage(root,key,run_id,image):
    expected=args_for(key,run_id);matches=[]
    for path in (Path(root)/'runtime/reports/py2bend_docker').glob('run-*/report.json'):
        try:row=p.json_read(path,4*1024**2)
        except (OSError,ValueError,RevisionError):continue
        if row.get('module')==MODULE and row.get('arguments')==expected:matches.append((path,row))
    require(len(matches)==1,'Missing/ambiguous stage Docker receipt.')
    path,row=matches[0];guest=row.get('guest',{});state=row.get('container_state',{})
    require(row.get('status')=='COMMAND_PASS' and row.get('image_id')==image and row.get('production_promotion') is False
            and guest.get('status')=='COMMAND_EXITED' and guest.get('module')==MODULE and guest.get('args')==expected
            and guest.get('image_id')==image and guest.get('exit_code')==0 and state.get('ExitCode')==0 and state.get('OOMKilled') is False,
            'Stage Docker execution did not pass with the certified image.')
    # A successful container exit alone is insufficient to recover an
    # interrupted host run: bind the actual result bytes printed by the guest.
    seal=f'BIN03A4B STAGE_SEAL {key} {run_id} {fingerprint(stage_dir(root,key,run_id)/"stage.json")[1]}'
    count=0
    with (path.parent/'console.log').open(encoding='utf-8',errors='replace') as f:
        for line in f:
            if line.rstrip('\r\n')==seal:count+=1
    require(count==1,'Stage result does not match the guest completion seal.')
    return output_record(root,path)


def inspect_stage(root,ref,expected_recipe=None):
    """Verify a completed stage and its output bytes; no execution."""
    require(set(ref)=={'key','run_id','request_sha256','stage_sha256','docker'},'Malformed stage reference.')
    folder=stage_dir(root,ref['key'],ref['run_id']);request=p.json_read(folder/'request.json');r=request['recipe'];result=p.json_read(folder/'stage.json')
    require(request=={'run_id':ref['run_id'],'key':ref['key'],'recipe':r} and key_for(r)==ref['key'],'Stage recipe identity mismatch.')
    if expected_recipe is not None:require(r==expected_recipe,'Stage inputs or upstream receipt changed.')
    require(fingerprint(folder/'request.json')[1]==ref['request_sha256'] and fingerprint(folder/'stage.json')[1]==ref['stage_sha256'],'Stage receipt changed.')
    require(result.get('schema')==SCHEMA and result.get('run_id')==ref['run_id'] and result.get('key')==ref['key'] and result.get('request_sha256')==ref['request_sha256']
        and result.get('status')=='PASS' and result.get('stage')==r['stage'] and result.get('observed')==r['expected'] and result.get('source_integrity')=='PASS'
        and result.get('image_id')==r['toolchain']['image_id'] and result.get('production_promotion') is False,'Stage did not pass.')
    require(docker_stage(root,ref['key'],ref['run_id'],r['toolchain']['image_id'])==ref['docker'],'Stage Docker receipt changed.')
    require(isinstance(result.get('outputs'),dict) and 'report' in result['outputs'],'Stage has no report output.')
    files={name:output_path(root,row) for name,row in result['outputs'].items()}
    report=p.json_read(files['report'])
    require(report.get('status')==r['expected'],'Underlying stage report status differs.')
    if 'binary' in files:
        p.verify_blob(files['binary'],{'size':result['outputs']['binary']['size'],'blob_sha256':result['outputs']['binary']['sha256'],'platform':p.PLATFORM})
    # Include the actual generated proof bundle/model bytes, not just the
    # verdict-bearing report, where the stage enrolled those output files.
    for record in result.get('proof_outputs',[]):output_path(root,record)
    return {'recipe':r,'result':result,'files':files,'ref':ref}


def make_ref(root,r,run_id):
    key=key_for(r);d=stage_dir(root,key,run_id)
    return {'key':key,'run_id':run_id,'request_sha256':fingerprint(d/'request.json')[1],
            'stage_sha256':fingerprint(d/'stage.json')[1],'docker':docker_stage(root,key,run_id,r['toolchain']['image_id'])}


def find_stage(root,r):
    key=key_for(r);base=Path(root)/'runtime/reports/native-distribution/stage-runs'/key
    for path in sorted(base.glob('*/stage.json'),reverse=True):
        try:
            ref=make_ref(root,r,path.parent.name);return inspect_stage(root,ref,r)
        except (OSError,ValueError,KeyError,TypeError,RevisionError):continue
    return None


def run_stage(root,r):
    key=key_for(r);run_id=uuid.uuid4().hex;folder=stage_dir(root,key,run_id);folder.mkdir(parents=True,exist_ok=False)
    atomic_write(folder/'request.json',raw_manifest({'run_id':run_id,'key':key,'recipe':r}))
    memory,cpus=('20g','2') if r['stage'].startswith('stable-hub_') else ('8g','4')
    cmd=[sys.executable,'-u','-m','tools.python3_to_bend2.docker_toolchain','--memory',memory,'--cpus',cpus,'run','module',MODULE,*args_for(key,run_id)]
    print('BIN03A4B STAGE_EXECUTE',r['stage'],key,run_id,flush=True)
    result=subprocess.run(cmd,cwd=root,check=False)
    if result.returncode:
        detail=''
        try:detail=p.json_read(folder/'stage.json').get('diagnostic','')
        except (OSError,ValueError,RevisionError):pass
        p.refuse('PREPARATION_STAGE_FAILED',f"{r['stage']} did not pass; report: {folder/'stage.json'}; {detail}")
    return inspect_stage(root,make_ref(root,r,run_id),r)


def get_stage(root,r):
    hit=find_stage(root,r)
    if hit:
        print('BIN03A4B STAGE_REUSED',r['stage'],hit['ref']['key'],flush=True);return hit,'REUSED'
    return run_stage(root,r),'EXECUTED'


def graph(root,native,targets,toolchain,refs,stage):
    p.require_native_target(native)
    deps={}
    if stage in ('stable-hub_retain','stable-hub_build'):
        deps['stable-hub_emission']=refs['stable-hub_emission']
    if stage=='stable-hub_build':
        deps.update({k:refs[k] for k in STABLE_HUB_PROOFS})
    return recipe(root,stage,targets,toolchain,deps)


def preview(root,native,targets,toolchain):
    p.require_native_target(native)
    refs={};rows={}
    for name in SEH if native.name=='seh' else STABLE_HUB:
        r=graph(root,native,targets,toolchain,refs,name);hit=find_stage(root,r)
        rows[name]={'state':'REUSE' if hit else 'EXECUTE','key':key_for(r)}
        if hit:refs[name]=hit['ref']
    if native.name=='stable-hub':
        rows['stable-hub_retain']={'state':'VERIFY_RETAINED_ELF_BEFORE_ANY_REBUILD'}
        if 'stable-hub_emission' in refs:
            r=graph(root,native,targets,toolchain,refs,'stable-hub_retain');hit=find_stage(root,r)
            rows['stable-hub_retain']={'state':'REUSE' if hit else 'VERIFY_RETAINED_ELF_BEFORE_ANY_REBUILD','key':key_for(r)}
        rows['stable-hub_build']={'state':'EXPLICIT_AUTHORIZATION_REQUIRED_IF_RETENTION_FAILS'}
    return rows


def complete(root,native,run_id,*,allow_stable_hub_rebuild=False):
    """Run only missing stages. Do not promote failed retention to a build."""
    p.require_native_target(native)
    root=Path(root).resolve();snapshot,targets=p.source_snapshot(root,details=True);toolchain=p.certified_toolchain(root)
    target=p.target_snapshot(snapshot,targets[native.name]);work=p.report_path(root,root/'runtime/reports/native-distribution/campaigns'/run_id);work.mkdir(parents=True,exist_ok=False)
    result={'schema':CAMPAIGN,'run_id':run_id,'name':native.name,'toolchain':toolchain,'source_revision':snapshot['source_revision'],
        'input_sha256':target['input_sha256'],'status':'INCOMPLETE','production_promotion':False,'stages':{},'actions':{},'native_stage':None}
    refs=result['stages'];actions=result['actions']
    def save():atomic_write(work/'campaign.json',raw_manifest(result))
    def check():
        require(p.source_snapshot(root)==snapshot and p.certified_toolchain(root)==toolchain,'Source/toolchain changed during incremental campaign.')
        p.Preparation(root).manual()
    def stage(name):
        check();r=graph(root,native,targets,toolchain,refs,name);hit,action=get_stage(root,r);check()
        refs[name]=hit['ref'];actions[name]=action;save();return hit
    save();print('BIN03A4B STAGE_PLAN',native.name,json.dumps(preview(root,native,targets,toolchain)),flush=True)
    try:
        if native.name=='seh':
            for name in SEH:stage(name)
            result['native_stage']='seh_native'
        else:
            for name in STABLE_HUB:stage(name)
            # Prefer a previously completed actual full build with this exact
            # recipe, then try equivalent retained ELF. Never retry a failed
            # proof as if it were a compiler invalidation.
            build_recipe=graph(root,native,targets,toolchain,refs,'stable-hub_build')
            existing=find_stage(root,build_recipe)
            if existing:
                refs['stable-hub_build']=existing['ref'];actions['stable-hub_build']='REUSED';result['native_stage']='stable-hub_build'
            else:
                try:stage('stable-hub_retain');result['native_stage']='stable-hub_retain'
                except RevisionError as exc:
                    if exc.code!='PREPARATION_STAGE_FAILED':raise
                    result['retention_refusal']=str(exc);save()
                    if not allow_stable_hub_rebuild:
                        p.refuse('PREPARATION_STABLE_HUB_REBUILD_AUTHORIZATION_REQUIRED',str(exc)+'; Stable Hub native compilation not started. Review diagnostic before using prepare --allow-stable-hub-rebuild.')
                    stage('stable-hub_build');result['native_stage']='stable-hub_build'
        check();result['status']='PASS';save();print('BIN03A4B CAMPAIGN_PASS',native.name,json.dumps(actions),flush=True)
    except BaseException:
        save();raise


def validate_campaign(root,native,run_id,expected_image,*,expected_toolchain=None):
    p.require_native_target(native)
    root=Path(root).resolve();path=p.report_path(root,root/'runtime/reports/native-distribution/campaigns'/run_id/'campaign.json');r=p.json_read(path)
    require(r.get('schema')==CAMPAIGN and r.get('run_id')==run_id and r.get('name')==native.name and r.get('status')=='PASS' and r.get('production_promotion') is False,'Incomplete incremental campaign.')
    tc=r['toolchain'];require(tc['image_id']==expected_image and (expected_toolchain is None or tc==expected_toolchain),'Campaign toolchain differs.')
    snapshot,targets=p.source_snapshot(root,details=True);require(r['input_sha256']==p.target_snapshot(snapshot,targets[native.name])['input_sha256'],'Campaign source inputs changed.')
    final=r['native_stage'];required=SEH if native.name=='seh' else (*STABLE_HUB,final)
    require(final in (('seh_native',) if native.name=='seh' else ('stable-hub_retain','stable-hub_build')) and set(r['stages'])==set(required),'Incomplete or unexpected campaign stage coverage.')
    hits={}
    for name in required:
        expected=graph(root,native,targets,tc,r['stages'],name);hits[name]=inspect_stage(root,r['stages'][name],expected)
    last=hits[final];binary=last['files']['binary'];blob=last['result']['outputs']['binary'];native_report=last['files']['report']
    if native.name=='seh':
        rr=p.json_read(native_report);entry=rr['stages']['actual_seh_service_entry']
        require(entry['binary_sha256']==blob['sha256'] and entry['status']=='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED','SEH ELF receipt differs.')
        stages={'actual_seh_service_entry':{'status':entry['status'],'binary_sha256':blob['sha256']}}
    else:
        rr=p.json_read(native_report);full=rr['stages']['FULL_BINARY'];guard=rr['stages']['ACTUAL_BINARY_ENTRY_GUARD']
        require(full['linked']['sha256']==blob['sha256'] and full['status']=='COMPLETE_ELF_BUILT_NOT_CERTIFIED' and guard['status']=='PASS' and guard['binary_sha256']==blob['sha256'],'Stable Hub ELF receipt differs.')
        stages={'FULL_BINARY':{'status':full['status'],'linked':{'sha256':blob['sha256']}},'ACTUAL_BINARY_ENTRY_GUARD':{'status':'PASS','scope':guard.get('scope')}}
    docker_hash=sha(raw_manifest({name:hit['ref']['docker']['sha256'] for name,hit in hits.items()}))
    public={'schema':'mc.native-distribution.evidence.v1','name':native.name,'entry':native.entry,'status':rr['status'],'production_promotion':False,'admission':'scoped-native-testing-only','law_status':native.good,
        'law_report_sha256':fingerprint(path)[1],'native_report_sha256':fingerprint(native_report)[1],'image_id':expected_image,'stages':stages,'blob_sha256':blob['sha256'],'size':blob['size'],
        'provenance':'incremental-certified-stage-receipts','law_report_kind':'incremental-stage-aggregate','native_stage':final,'stage_receipts':{k:v['ref']['stage_sha256'] for k,v in hits.items()},'stage_docker_receipts_sha256':docker_hash}
    return binary,public,docker_hash
