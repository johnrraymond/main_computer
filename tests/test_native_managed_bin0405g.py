"""Local candidate guards; fixture linkage is not full SLH certification."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import uuid

import pytest
from tools.native_managed import candidate as host, run as lab, guest
from tools.python3_to_bend2 import slh_local_candidate as c
from main_computer.revision_service import native_incremental as inc


def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data if isinstance(data,bytes) else json.dumps(data).encode())
    return path


def manifest():
    return {'schema':'fixture','abi':'mailbox','source_sha256':'a'*64,'parts':[
        {'id':0,'source_sha256':'b'*64,'bodies':['root'],'asset_sha256':{'native_scalar_effects.c':'c'*64,'bridge.c':'d'*64}},
        {'id':1,'source_sha256':'e'*64,'bodies':['worker'],'asset_sha256':{'native_scalar_effects.c':'f'*64,'bridge.c':'0'*64}}]}


def test_only_root_scalar_delta_is_eligible():
    old=manifest();new=copy.deepcopy(old);new['parts'][0]['asset_sha256']['native_scalar_effects.c']='1'*64
    assert c.partition_delta(old,new)==[0]
    assert old['parts'][0]['asset_sha256']['native_scalar_effects.c']=='c'*64

@pytest.mark.parametrize('case',['worker','bridge','body','abi','missing','no_change'])
def test_unplanned_rebuild_refused(case):
    old=manifest();new=copy.deepcopy(old)
    if case!='no_change':new['parts'][0]['asset_sha256']['native_scalar_effects.c']='1'*64
    if case=='worker':new['parts'][1]['asset_sha256']['native_scalar_effects.c']='2'*64
    if case=='bridge':new['parts'][0]['asset_sha256']['bridge.c']='3'*64
    if case=='body':new['parts'][0]['bodies']=['different']
    if case=='abi':new['abi']='different'
    if case=='missing':new['parts'][0]['asset_sha256'].pop('bridge.c')
    with pytest.raises(ValueError):c.partition_delta(old,new)


def test_retained_bytes_not_current_bytes_are_verified(tmp_path,monkeypatch):
    d=tmp_path/'runtime/reports/full/part001';d.mkdir(parents=True)
    files={n:write(d/n,b'old '+n.encode()) for n in ('program.bend','native_scalar_effects.c','program.c','part.o')}
    part={'id':1,'source_sha256':c.digest(files['program.bend']),'asset_sha256':{'native_scalar_effects.c':c.digest(files['native_scalar_effects.c'])}}
    tools={'bend':'a'*64,'cc':'b'*64,'localizer':'c'*64};image='sha256:'+'d'*64
    record={'recipe':c.stock_recipe(part,image,tools),'status':'PASS','c_sha256':c.digest(files['program.c']),'object':{'sha256':c.digest(files['part.o']),'bytes':files['part.o'].stat().st_size}}
    monkeypatch.setattr(c.link,'symbols',lambda p:{'b03v6_part1'})
    assert c.verified_part(tmp_path,d.parent,part,record,image,tools)['object']['sha256']==record['object']['sha256']
    files['program.c'].write_bytes(b'corrupted')
    with pytest.raises(ValueError,match='Retained bytes changed'):c.verified_part(tmp_path,d.parent,part,record,image,tools)


def sealed_fixture(root):
    run_id=uuid.uuid4().hex;folder=host.folder_for(root,run_id);image='sha256:'+'e'*64
    binary=write(folder/'artifacts/slh-linux-x86_64',b'local candidate');obj=write(folder/'full/part000/part.o',b'root object')
    plan=write(folder/'plan.json',{'image_id':image,'historical_elf':lab.ASSETS['slh-linux-x86_64'][1],'rebuild':[0],'reuse_count':1,'parts':[{},{}]})
    row={'schema':host.SCHEMA,'run_id':run_id,'action':'build','image_id':image,'status':host.BUILT,'production_promotion':False,'publication':False,'plan':inc.output_record(root,plan),'candidate':inc.output_record(root,binary),'root_object':inc.output_record(root,obj),'rebuilt':1,'reused':1,'linked_objects':2,'missing_component_control':{'exit':1}}
    report=write(folder/'report.json',row);docker=root/'runtime/reports/py2bend_docker/run-fixture';args=host.args_for('build',run_id)
    write(docker/'report.json',{'module':host.MODULE,'arguments':args,'status':'COMMAND_PASS','image_id':image,'production_promotion':False,'guest':{'status':'COMMAND_EXITED','module':host.MODULE,'args':args,'image_id':image,'exit_code':0},'container_state':{'ExitCode':0,'OOMKilled':False}})
    write(docker/'console.log',f'SLH LOCAL SEAL {run_id} {lab.fingerprint(report)[1]}\n'.encode())
    return run_id,folder,row,docker


def test_sealed_build_and_modified_candidate_refused(tmp_path):
    run_id,folder,row,_=sealed_fixture(tmp_path)
    assert host.sealed_report(tmp_path,run_id,'build')[0]==row
    (folder/'artifacts/slh-linux-x86_64').write_bytes(b'modified')
    with pytest.raises(ValueError,match='output missing or changed'):host.sealed_report(tmp_path,run_id,'build')


def test_seal_and_docker_state_required(tmp_path):
    run_id,folder,row,docker=sealed_fixture(tmp_path)
    (docker/'console.log').write_text('no seal')
    with pytest.raises(RuntimeError,match='seal mismatch'):host.sealed_report(tmp_path,run_id,'build')
    r=json.loads((docker/'report.json').read_text());r['container_state']['OOMKilled']=True;write(docker/'report.json',r)
    with pytest.raises(RuntimeError,match='not admitted'):host.sealed_report(tmp_path,run_id,'build')


def test_local_pair_uses_pinned_seh_and_not_published_slh(tmp_path,monkeypatch):
    run_id,folder,row,_=sealed_fixture(tmp_path)
    cache=tmp_path/'runtime/reports/native-managed'/lab.TAG/'receiver-state/binary-revisions/official/releases'/lab.DIGEST
    seh=write(cache/'seh-linux-x86_64',b'published seh');old=write(cache/'slh-linux-x86_64',b'published slh')
    monkeypatch.setattr(lab,'ASSETS',{seh.name:lab.fingerprint(seh),old.name:lab.fingerprint(old)})
    before=old.read_bytes();candidate,reference=host.local_assets(tmp_path,folder,row)
    assets=host.stage_pair(folder/'stage',candidate,reference)
    assert assets[candidate.name]==lab.fingerprint(candidate) and assets[seh.name]==lab.fingerprint(seh)
    assert assets[candidate.name]!=lab.ASSETS[old.name] and old.read_bytes()==before
    # The original published candidate cannot be substituted as a local build.
    candidate.write_bytes(before);row['candidate']=inc.output_record(tmp_path,candidate)
    with pytest.raises(RuntimeError,match='Published failing SLH'):host.local_assets(tmp_path,folder,row)


def test_acceptance_requires_exact_candidate_hash_and_provenance():
    assets={'seh-linux-x86_64':(10,'a'*64),'slh-linux-x86_64':(20,'b'*64)};prov={'kind':'LOCAL_UNPUBLISHED_SLH_CANDIDATE'}
    g={'status':'PASS','lane':'combined','gates':{name:{'status':'PASS'} for name in lab.expected_gates('combined')},'executable_sha256':{'seh':'a'*64,'slh':'b'*64},'release_assets':{n:list(v) for n,v in assets.items()},'artifact_provenance':prov}
    row={'status':'PASS','guest':g};assert host.admit_guest('combined',row,assets,prov)
    g['executable_sha256']['slh']='c'*64;assert not host.admit_guest('combined',row,assets,prov)
    g['executable_sha256']['slh']='b'*64;g.pop('artifact_provenance');assert not host.admit_guest('combined',row,assets,prov)


def test_guest_candidate_provenance_and_actual_copy(tmp_path,monkeypatch):
    inputs=tmp_path/'inputs';release=tmp_path/'release';work=tmp_path/'work';work.mkdir()
    seh=write(release/'seh-linux-x86_64',b'published');slh=write(release/'slh-linux-x86_64',b'candidate');prov={'kind':'LOCAL_UNPUBLISHED_SLH_CANDIDATE'}
    assets={p.name:guest.fingerprint(p) for p in (seh,slh)}
    write(inputs/'input-manifest.json',{'source_revision':'fixture','source_and_peer_sha256':{},'release_assets':assets,'artifact_provenance':prov})
    for k,v in [('INPUT',inputs),('RELEASE',release),('WORK',work),('REPORT',{})]:monkeypatch.setattr(guest,k,v)
    targets=guest.inputs('combined');assert guest.REPORT['artifact_provenance']==prov
    assert guest.fingerprint(targets['slh'])==assets[slh.name]
    slh.write_bytes(b'other')
    with pytest.raises(RuntimeError,match='asset mismatch'):guest.inputs('combined')


def test_fixture_link_reuses_worker_and_missing_component_refused(tmp_path,monkeypatch):
    cc=shutil.which('clang') or shutil.which('gcc')
    if not cc or not shutil.which('nm') or __import__('sys').platform!='linux':pytest.skip('Linux C fixture compiler required')
    folder=tmp_path/'runtime/reports/native-managed/candidates/fixture';partdir=folder/'full/part000';partdir.mkdir(parents=True)
    old=tmp_path/'runtime/reports/old';old.mkdir()
    def compile_obj(d,name,code):
        src=write(d/(name+'.c'),code.encode());obj=d/(name+'.o');subprocess.run([cc,'-c',str(src),'-o',str(obj)],check=True);return obj
    worker=compile_obj(old,'part','int b03v6_part1(void){return 7;}')
    driver=compile_obj(old,'driver','int b03v6_part0(void); int b03v6_part1(void); int main(void){return b03v6_part0()+b03v6_part1()==10?0:1;}')
    root_part={'id':0,'source_sha256':'a'*64,'asset_sha256':{'native_scalar_effects.c':'b'*64}};image='sha256:'+'e'*64;tools={'bend':'1'*64,'cc':'2'*64,'localizer':'3'*64}
    plan={'image_id':image,'tools':tools,'parts':[{'id':0},{'id':1,'object':inc.output_record(tmp_path,worker)}],'driver':inc.output_record(tmp_path,driver),'compiler_inputs':{},'service_inputs':{},'current_manifest':inc.output_record(tmp_path,write(folder/'manifest.json',b'{}')),'emission':inc.output_record(tmp_path,write(folder/'emission.bend',b'fixture'))}
    built=[]
    def root_object(directory,part,*args):
        built.append(part['id']);obj=compile_obj(partdir,'part','int b03v6_part0(void){return 3;} int b03v_shared_scalar(void){return 0;}')
        return {'status':'PASS','recipe':c.stock_recipe(part,image,tools),'object':{'sha256':c.digest(obj),'bytes':obj.stat().st_size}}
    def link_stage(d,report,label,cmd,**kwargs):
        p=subprocess.run(cmd,capture_output=True);report['stages'][label]={'status':'PASS' if p.returncode==0 else 'FAIL','command':cmd};return report['stages'][label]
    monkeypatch.setattr(c.v6,'build_object',root_object);monkeypatch.setattr(c.bake,'budget_stage',link_stage);monkeypatch.setattr(c,'compiler_inputs',lambda root:{})
    original=c.digest(worker);row=c.build(tmp_path,folder,plan,{'parts':[root_part]},'fixture-bend',cc)
    assert built==[0] and row['rebuilt']==1 and row['reused']==1 and c.digest(worker)==original
    assert subprocess.run([str(inc.output_path(tmp_path,row['candidate']))]).returncode==0 and row['missing_component_control']['exit']!=0


def test_actual_runtime_generator_changes_root_not_worker(tmp_path,monkeypatch):
    from tools.python3_to_bend2 import native_scalar
    # Real generator, real runtime templates. A runtime-only perturbation must
    # be visible in root companions and absent from worker companions.
    code='def PyNative.scalar(\ndef Service.raw(\n'
    before_root=c.link.scalar_assets(code,False);before_worker=c.link.scalar_assets(code,True)
    src=native_scalar.ROOT
    for p in src.iterdir():
        if p.is_file() and p.suffix in ('.h','.c'):shutil.copyfile(p,tmp_path/p.name)
    p=tmp_path/'service_objects.h';p.write_bytes(p.read_bytes()+b'\n/* fixture runtime change */\n')
    monkeypatch.setattr(native_scalar,'ROOT',tmp_path)
    after_root=c.link.scalar_assets(code,False);after_worker=c.link.scalar_assets(code,True)
    assert before_worker==after_worker
    assert {n for n in before_root if before_root[n]!=after_root[n]}=={'native_scalar_effects.c'}


def test_historical_stage_receipt_is_not_compared_with_current_inputs(tmp_path,monkeypatch):
    root=tmp_path;image='sha256:'+'c'*64;run_id=uuid.uuid4().hex
    recipe={'schema':inc.SCHEMA,'stage':'slh_retain','expected':c.FULL_STATUS,'toolchain':{'image_id':image},'inputs':{'changed.h':{'sha256':'a'*64}},'implementation':{},'dependencies':{}}
    key=inc.key_for(recipe);stage=inc.stage_dir(root,key,run_id)
    request=write(stage/'request.json',{'key':key,'run_id':run_id,'recipe':recipe})
    folder=root/'runtime/reports/full-run/full'
    head=bytearray(20);head[:6]=b'\x7fELF\x02\x01';head[16:18]=(2).to_bytes(2,'little');head[18:20]=(62).to_bytes(2,'little')
    binary=write(folder/'linked.bin',bytes(head)+b'old binary');emission=write(folder.parent/'program.bend',b'old emitted code')
    size,h=lab.fingerprint(binary);monkeypatch.setattr(c,'BASELINE_ELF',h);monkeypatch.setattr(c,'BASELINE_SIZE',size)
    m=write(folder/'manifest.json',{'source_sha256':c.digest(emission)})
    stages={name:{'status':status} for name,status in c.FULL_GATES.items()}
    stages['FULL_CLOSURE']['manifest_sha256']=c.digest(m);stages['FULL_BINARY']['linked']={'sha256':h}
    full=write(folder.parent/'report.json',{'status':c.FULL_STATUS,'source_integrity':'PASS','production_promotion':False,'blockers':[],'input_sha256':c.digest(emission),'stages':stages})
    outputs={n:inc.output_record(root,p) for n,p in {'report':full,'binary':binary,'partition_manifest':m,'retained_emission':emission}.items()}
    result=write(stage/'stage.json',{'schema':inc.SCHEMA,'key':key,'run_id':run_id,'request_sha256':c.digest(request),'stage':'slh_retain','status':'PASS','observed':c.FULL_STATUS,'source_integrity':'PASS','image_id':image,'production_promotion':False,'outputs':outputs})
    dr=root/'runtime/reports/py2bend_docker/run-old';args=inc.args_for(key,run_id)
    write(dr/'report.json',{'module':inc.MODULE,'arguments':args,'status':'COMMAND_PASS','image_id':image,'production_promotion':False,'guest':{'status':'COMMAND_EXITED','module':inc.MODULE,'args':args,'image_id':image,'exit_code':0},'container_state':{'ExitCode':0,'OOMKilled':False}})
    write(dr/'console.log',f'BIN03A4B STAGE_SEAL {key} {run_id} {c.digest(result)}\n'.encode())
    write(root/'changed.h',b'new runtime header')
    hit,report,manifest_record,old_folder=c.historical(root,image)
    assert old_folder==folder and hit['recipe']==recipe and report['status']==c.FULL_STATUS
    m.write_bytes(b'corrupted')
    with pytest.raises(ValueError,match='No sealed same-image retained build'):c.historical(root,image)
