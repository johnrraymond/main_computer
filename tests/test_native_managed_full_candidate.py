"""Full-build admission fixture; not a native service certification."""
import json
import pytest
from tools.native_managed import full_candidate as f, candidate as c, run as lab

LAW='run-'+'a'*16
DOCKER='run-'+'b'*16


def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(v if isinstance(v,bytes) else json.dumps(v).encode())
    return p


def fixture(root):
    base=root/'runtime/reports'
    guest=lambda p:'/workspace/'+p.relative_to(root).as_posix()
    source_file=write(root/'main_computer/stable_hub.py',b'fixture source')
    pins={'main_computer/stable_hub.py':lab.fingerprint(source_file)[1]}
    target=base/'python3_to_bend2_b03d'/('law-slh-'+'c'*16)
    bend=write(target/'actual_hub/program.bend',b'fixture bend');h=lab.fingerprint(bend)[1]
    source={'status':'SERVICE_ENTRY_EMITTED_NOT_CERTIFIED','source_integrity':'PASS','actual_entry':{'profile':'STABLE_HUB_WITHOUT_TEMPORAL','entry_abi':'service-none-return-v1','source_sha256':pins,'bend_sha256':h}}
    sp=write(target/'report.json',source)
    fp=base/'python3_to_bend2_b03v6'/('v9-'+'d'*16)/'report.json'
    elf=write(fp.parent/'full/linked.bin',b'\x7fELF fixture');size,sha=lab.fingerprint(elf)
    manifest=write(fp.parent/'full/manifest.json',{'schema':'py2bend.b03v6-partitions.v2','abi':'scheduler-mailbox-v1','source_sha256':h,'parts':[{'id':0},{'id':1}]})
    stages={k:{'status':v} for k,v in f.GATES.items()}
    stages['FULL_CLOSURE'].update(parts=2,manifest_sha256=lab.fingerprint(manifest)[1])
    stages['FULL_BINARY'].update(parts={'0':{'status':'PASS'},'1':{'status':'PASS'}},missing_component={'exit':1},linked={'file':guest(elf),'bytes':size,'sha256':sha})
    stages['ACTUAL_BINARY_ENTRY_GUARD'].update(binary_sha256=sha,scope='ACTUAL_SERVICE_ENTRY_TEMPORAL_EXCLUSION_NEGATIVE_ONLY',stage={'exit_code':1},stdout='',stderr='ERR:RuntimeError:Temporal configured but excluded from native deployment profile')
    full={'schema':'py2bend.b03v6-blocker-smoke.v1','status':f.FULL_GOOD,'source_integrity':'PASS','production_promotion':False,'blockers':[],'stages':stages,'input_sha256':h,'source_sha256':pins}
    write(fp,full)
    vp=base/'python3_to_bend2_b03v9'/('run-'+'e'*16)/'report.json'
    summary={'completed':2,'total':2,'new':2,'reused':0,'stock':0,'selective':2}
    v9={'status':f.FULL_GOOD,'full_status':f.FULL_GOOD,'production_promotion':False,'blockers':[],'full_build_report':guest(fp),'target_run':guest(target),'target_source_sha256':h,'full_object_summary':summary}
    write(vp,v9)
    lp=base/'law-slh'/LAW/'report.json'
    law={'schema':'py2bend.law-slh.v1','status':f.LAW_GOOD,'source_integrity':'PASS','production_promotion':False,'blockers':[],'input_sha256':pins,'stages':{'inventory':{'status':'PASS'},'new_laws':{'status':'SCOPED_LAWS_PASS'},'current_source':source,'native':{'status':f.FULL_GOOD,'exit':0,'report_path':guest(vp),'details':v9}}}
    write(lp,law)
    dp=base/'py2bend_docker'/DOCKER/'report.json';image='sha256:'+'f'*64
    d={'schema':'py2bend.docker.run.v1','module':'law_slh','arguments':[],'status':'COMMAND_PASS','production_promotion':False,'container_removed':True,'attach_exit':0,'image_id':image,'guest':{'module':'law_slh','args':[],'status':'COMMAND_EXITED','exit_code':0,'image_id':image,'production_promotion':False},'container_state':{'ExitCode':0,'OOMKilled':False,'Running':False}}
    write(dp,d)
    console=write(dp.parent/'console.log',('LAW_SLH SUMMARY '+json.dumps({'status':f.LAW_GOOD,'blockers':[],'report':guest(lp)})+'\nB03V9 FULL_RESULT '+json.dumps({'status':f.FULL_GOOD,'report':guest(fp),'objects':summary})+'\n').encode())
    return locals()


def test_full_admission_and_renamed_staging(tmp_path):
    x=fixture(tmp_path);a=f.admit(tmp_path,LAW,DOCKER,x['sha']);assert a['row']['candidate']['sha256']==x['sha']
    seh=write(tmp_path/'seh-linux-x86_64',b'fixture seh')
    assets=c.stage_pair(tmp_path/'staging',x['elf'],seh,candidate_name='slh-linux-x86_64')
    assert assets['slh-linux-x86_64']==lab.fingerprint(x['elf'])
    assert not (tmp_path/'staging/linked.bin').exists()


@pytest.mark.parametrize('bad', ['elf','source_file','bend','manifest','console','docker','missing','guard','sha'])
def test_full_admission_refuses_drift(tmp_path,bad):
    x=fixture(tmp_path)
    if bad in ('elf','source_file','bend','manifest','console'):x[bad].write_bytes(b'changed')
    if bad=='docker':x['d']['guest']['exit_code']=1;write(x['dp'],x['d'])
    if bad=='missing':x['stages']['FULL_BINARY']['missing_component']['exit']=0;write(x['fp'],x['full'])
    if bad=='guard':x['stages']['ACTUAL_BINARY_ENTRY_GUARD']['binary_sha256']='0'*64;write(x['fp'],x['full'])
    with pytest.raises((ValueError,RuntimeError)):
        f.admit(tmp_path,LAW,DOCKER,'0'*64 if bad=='sha' else x['sha'])
