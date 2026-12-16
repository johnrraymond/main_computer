"""Real local Git and filesystem; simulated expensive Docker campaign receipts.
No network, signing, publication or native service execution in these tests.
"""
from pathlib import Path
import json
import shutil
import subprocess
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import native_preparation as p
from main_computer.revision_service import official_binaries as o
from main_computer.revision_service.binaries import sha,raw_manifest

IMAGE={'image_id':'sha256:'+'a'*64,'context_sha256':'b'*64}


def write(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data if isinstance(data,bytes) else raw_manifest(data))
    return path


def git(root,*args):
    return subprocess.run(['git','-C',str(root),*args],check=True,capture_output=True,text=True).stdout.strip()


def commit(root):
    git(root,'add','--all');git(root,'commit','-m','fixture source revision')


def elf(marker):
    b=bytearray(64);b[:6]=b'\x7fELF\x02\x01';b[16:18]=(2).to_bytes(2,'little');b[18:20]=(62).to_bytes(2,'little');return bytes(b)+marker.encode()


def emit(root,native,run_id):
    work=root/'runtime/reports/native-distribution/campaigns'/run_id
    pins={native.entry:sha((root/native.entry).read_bytes())}
    data=elf(native.name+pins[native.entry]);h=sha(data)
    common={'status':native.good,'source_integrity':'PASS','production_promotion':False,'blockers':[],'input_sha256':pins}
    if native.name=='seh':
        entry={'status':'SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED','binary_file':'program.bin','binary_sha256':h}
        report={'status':'B01_B02_SCOPED_NATIVE_PASS','source_integrity':'PASS','production_promotion':False,
                'deployment_namespace':{'original_sha256':pins},'stages':{'actual_seh_service_entry':entry}}
        write(work/'law/native/report.json',report);write(work/'law/native/actual_seh/program.bin',data)
        stages={'native':{'status':'B01_B02_SCOPED_NATIVE_PASS'}}
    else:
        good='FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED'
        reports=root/'runtime/reports';target=reports/'python3_to_bend2_b03d'/run_id;full=reports/'python3_to_bend2_b03v6'/run_id
        bend=b'bend-source';bh=sha(bend);write(target/'actual_hub/program.bend',bend)
        entry={'profile':'STABLE_HUB_WITHOUT_TEMPORAL','entry_abi':'service-none-return-v1','source_sha256':pins,'bend_sha256':bh}
        write(target/'report.json',{'status':'SERVICE_ENTRY_EMITTED_NOT_CERTIFIED','source_integrity':'PASS','actual_entry':entry})
        binary=write(full/'full/linked.bin',data);guest=lambda path:'/workspace/'+path.relative_to(root).as_posix()
        fr=write(full/'report.json',{'status':good,'source_integrity':'PASS','production_promotion':False,'blockers':[],
            'input_sha256':bh,'source_sha256':pins,'stages':{'FULL_BINARY':{'status':'COMPLETE_ELF_BUILT_NOT_CERTIFIED','linked':{'file':guest(binary),'sha256':h}},'ACTUAL_BINARY_ENTRY_GUARD':{'status':'PASS','binary_sha256':h,'scope':'ACTUAL_SERVICE_ENTRY_TEMPORAL_EXCLUSION_NEGATIVE_ONLY'}}})
        v9={'status':good,'blockers':[],'target_run':guest(target),'target_source_sha256':bh,'full_build_report':guest(fr)}
        v9path=write(reports/'python3_to_bend2_b03v9'/run_id/'report.json',v9)
        stages={'current_source':json.loads((target/'report.json').read_bytes()),'native':{'status':good,'exit':0,'report_path':guest(v9path),'details':v9}}
    write(work/'law/report.json',{**common,'stages':stages})
    write(work/'campaign.json',{'schema':'mc.native-distribution.campaign.v1','run_id':run_id,'name':native.name,'image_id':IMAGE['image_id'],'status':'PASS','law_status':native.good,'production_promotion':False})
    write(root/'runtime/reports/py2bend_docker'/('run-'+run_id)/'report.json',{'module':'distribution_campaign','arguments':['--name',native.name,'--run-id',run_id],'status':'COMMAND_PASS','image_id':IMAGE['image_id'],'guest':{'exit_code':0},'production_promotion':False})


@pytest.fixture
def env(tmp_path,monkeypatch):
    # Isolate the previously qualified two-target mechanics. SID02 tests restore
    # the real mandatory SLH gate and exercise its refusal independently.
    monkeypatch.setattr(p,'UNIMPLEMENTED',())
    monkeypatch.setattr(o,'UNIMPLEMENTED',())
    root=tmp_path/'main_computer';root.mkdir();git(root,'init','-b','main');git(root,'config','user.email','fixture@example.invalid');git(root,'config','user.name','Fixture')
    write(root/'.gitignore',b'runtime/reports/\nruntime/revision-service/\n')
    # Minimal real deployment and proof declarations, not a mocked scope.
    write(root/'tools/hub_control/common/deployment.py',b'HUB_GIT_ENTRY_MODULES = ("main_computer.stable_hub",)\nHUB_GIT_STATIC_PATHS = (".dockerignore",)\n')
    write(root/'tools/seh_control/git_deployment.py',b'SEH_ENTRY_MODULES = ("main_computer.seh.relay", "main_computer.slh.authenticator")\nSOURCES = ("main_computer/seh/relay.py", "main_computer/slh/authenticator.py")\n')
    write(root/'main_computer/slh/proof_systematic.py',b'PROJECTIONS = ()\nCONTEXT_PINS = ()\nLIFECYCLE = ()\n')
    for n in p.REGISTRY:write(root/n.entry,b'original\n')
    _,required=p.native_source_scope(root)
    for f in sorted(required):
        if not (root/f).exists():write(root/f,b'original\n')
    commit(root);svc=p.Preparation(root);calls=[]
    # Isolate discovery from real GitHub. This fixture models an empty official repository.
    monkeypatch.setattr(o.GitHubReleases,'latest_for_preparation',lambda self:None)
    monkeypatch.setattr(p,'certified_toolchain',lambda root,provision=False:dict(IMAGE))
    def launch(root,native,run_id):calls.append(native.name);emit(root,native,run_id)
    monkeypatch.setattr(p,'launch',launch)
    return root,svc,calls


def manual(svc):svc.policy.set_auto(False)


def test_default_receiver_and_no_side_effects(env):
    root,s,calls=env
    assert s.policy.status()['autoUpdate'] is True
    assert s.inventory()['artifacts']['seh']['state']=='NEEDS_BUILD'
    with pytest.raises(RevisionError,match='Disable Auto Update'):s.prepare()
    assert not s.repo.exists() and not calls


def test_prepare_copy_no_commit_or_push_and_reuse(env):
    root,s,calls=env;manual(s);r=s.prepare()
    assert calls==['seh','stable-hub'] and r['status']=='PREPARED_NOT_PUBLISHED'
    assert s.repo==root.parent/'mc_binaries';assert git(s.repo,'remote','get-url','origin')==o.REMOTE+'.git'
    assert subprocess.run(['git','-C',str(s.repo),'rev-parse','--verify','HEAD'],capture_output=True).returncode!=0
    folder=Path(r['directory']);assert {x.name for x in folder.iterdir()}=={'manifest.json','seh-linux-x86_64','stable-hub-linux-x86_64','seh-verification.json','stable-hub-verification.json'}
    assert not (folder/'manifest.sig').exists();assert s.verify()['digest']==r['digest']
    assert git(s.repo,'check-ignore',str(folder/'stable-hub-linux-x86_64'))
    assert s.inventory()['artifacts']['stable-hub']['state']=='CURRENT'
    second=s.prepare();assert second['digest']==r['digest'];assert second['actions']=={'seh':'REUSED_CURRENT','stable-hub':'REUSED_CURRENT'} and calls==['seh','stable-hub']


def test_dirty_source_refused_then_commit_invalidates(env):
    root,s,calls=env;manual(s);r=s.prepare();write(root/'main_computer/stable_hub.py',b'new\n')
    with pytest.raises(RevisionError,match='Commit or resolve'):s.prepare()
    assert json.loads((s.repo/'prepared.json').read_bytes())['digest']==r['digest'];assert calls==['seh','stable-hub']
    commit(root)
    with pytest.raises(RevisionError,match='no longer matches'):s.verify()
    q=s.prepare();assert q['digest']!=r['digest'] and calls==['seh','stable-hub','seh','stable-hub']


def test_unrelated_document_commit_preserves_verified_binaries(env):
    root,s,calls=env;manual(s);r=s.prepare();write(root/'README.md',b'docs\n');commit(root)
    assert s.verify()['digest']==r['digest']
    q=s.prepare();assert q['digest']==r['digest'];assert calls==['seh','stable-hub'];assert q['actions']=={'seh':'REUSED_CURRENT','stable-hub':'REUSED_CURRENT'}
    assert q['manifest']['artifacts']['seh']['source_revision']==r['manifest']['source_revision']
    assert q['manifest']['source_revision']==r['manifest']['source_revision']
    assert q['work']['binaries_copied']==0


def test_failed_second_build_preserves_previous_and_reuses_completed_first(env,monkeypatch):
    root,s,calls=env;manual(s);r=s.prepare();write(root/'main_computer/stable_hub.py',b'change\n');commit(root)
    original=p.launch
    def broken(root,native,run_id):
        if native.name=='stable-hub':p.refuse('PREPARATION_BUILD_FAILED','fixture failed')
        original(root,native,run_id)
    monkeypatch.setattr(p,'launch',broken)
    with pytest.raises(RevisionError,match='fixture failed'):s.prepare()
    assert json.loads((s.repo/'prepared.json').read_bytes())['digest']==r['digest']
    monkeypatch.setattr(p,'launch',original);q=s.prepare();assert q['actions']=={'seh':'REUSED_CURRENT','stable-hub':'BUILT'}


def test_cache_tamper_refuses_freshness_and_rebuilds_only_affected(env):
    root,s,calls=env;manual(s);r=s.prepare()
    receipt=next((s.reports/'cache/seh').glob('*.json'));row=json.loads(receipt.read_bytes())
    write(s.reports/'campaigns'/row['run_id']/'law/native/actual_seh/program.bin',b'bad')
    with pytest.raises(RevisionError,match='Build evidence'):s.verify()
    q=s.prepare();assert q['actions']=={'seh':'BUILT','stable-hub':'REUSED_CURRENT'} and calls==['seh','stable-hub','seh']


def test_staged_tamper_detected(env):
    root,s,calls=env;manual(s);r=s.prepare();write(Path(r['directory'])/'stable-hub-verification.json',b'bad')
    with pytest.raises(RevisionError,match='Verification evidence differs'):s.verify()
    fixed=s.prepare();assert fixed['digest']==r['digest'] and fixed['work']['campaigns_executed']==0
    assert fixed['work']['restored']==['stable-hub-verification.json'];assert s.verify()['digest']==r['digest']


def test_wrong_destination_origin_refused_without_build(env):
    root,s,calls=env;manual(s);s.repo.mkdir();git(s.repo,'init','-b','main');git(s.repo,'remote','add','origin','https://github.com/other/mc_binaries.git')
    with pytest.raises(RevisionError,match='origin differs'):s.prepare()
    assert not calls and not (s.repo/'prepared.json').exists()


def test_nonempty_sibling_not_overwritten(env):
    root,s,calls=env;manual(s);write(s.repo/'important.txt',b'keep')
    with pytest.raises(RevisionError,match='nonempty'):s.prepare()
    assert (s.repo/'important.txt').read_bytes()==b'keep' and not calls


def test_source_changes_mid_build_never_stage(env,monkeypatch):
    root,s,calls=env;manual(s);original=p.launch
    def drift(root,native,run_id):
        original(root,native,run_id);write(root/'main_computer/stable_hub.py',b'drift')
    monkeypatch.setattr(p,'launch',drift)
    with pytest.raises(RevisionError):s.prepare()
    assert not (s.repo/'prepared.json').exists()


def test_receiver_mode_change_during_build_never_stage(env,monkeypatch):
    root,s,calls=env;manual(s);original=p.launch
    def receiver(root,native,run_id):
        original(root,native,run_id)
        if native.name=='stable-hub':s.policy.set_auto(True)
    monkeypatch.setattr(p,'launch',receiver)
    with pytest.raises(RevisionError,match='Disable Auto Update'):s.prepare()
    assert not (s.repo/'prepared.json').exists()


def test_legacy_report_not_silently_adopted(env):
    root,s,calls=env;manual(s);write(root/'runtime/reports/law-stable-hub/run-old/report.json',{'status':'LAW_STABLE_HUB_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN'})
    row=s.inventory()['artifacts']['stable-hub'];assert row['state']=='NEEDS_BUILD' and len(row['legacy_candidates'])==1


def test_legacy_publish_cannot_bypass_phase_boundary(env,monkeypatch):
    root,s,calls=env;manual(s)
    assert s.policy.status()['publisher_available'] is False
    with pytest.raises(RevisionError,match='BIN03B'):o.publish_staged(s.policy)


def test_toolchain_change_refuses_previous(env,monkeypatch):
    root,s,calls=env;manual(s);s.prepare();monkeypatch.setattr(p,'certified_toolchain',lambda root,provision=False:{**IMAGE,'image_id':'sha256:'+'c'*64})
    with pytest.raises(RevisionError,match='no longer matches'):s.verify()


def test_existing_clone_gets_payload_ignore_without_overwrite(env):
    root,s,calls=env;manual(s);s.repo.mkdir();git(s.repo,'init','-b','main');git(s.repo,'remote','add','origin',o.REMOTE+'.git')
    write(s.repo/'README.md',b'existing content')
    r=s.prepare();assert (s.repo/'README.md').read_bytes()==b'existing content'
    assert git(s.repo,'check-ignore',str(Path(r['directory'])/'seh-linux-x86_64'))


def test_slh_evidence_not_just_status_label(env,monkeypatch):
    root,s,calls=env;manual(s);original=p.launch
    def bad(root,native,run_id):
        original(root,native,run_id)
        if native.name=='stable-hub':
            path=root/'runtime/reports/python3_to_bend2_b03v6'/run_id/'report.json';row=json.loads(path.read_bytes());row['input_sha256']='0'*64;write(path,row)
    monkeypatch.setattr(p,'launch',bad)
    with pytest.raises(RevisionError,match='target source and full build differ'):s.prepare()
    assert not (s.repo/'prepared.json').exists()


def test_dirty_cli_uses_incumbent_scoped_commit_push_command(env,monkeypatch,capsys,tmp_path):
    from tools import native_distribution as cli
    from tools.hub_control.common.deployment import _render_git_commit_push_command
    root,s,calls=env;manual(s)
    # More than the historical 12-path preview, plus shell quoting/pathspec cases.
    paths=['main_computer/stable_hub.py','deploy/py2bend/Dockerfile',
           'tools/python3_to_bend2/with space and apostrophe\'s [test].py']+[f'tools/python3_to_bend2/input-{i:02d}.py' for i in range(12)]
    for rel in paths:write(root/rel,b'changed\n')
    write(root/'README.md',b'unrelated staged work\n');git(root,'add','--','README.md')
    monkeypatch.setattr(cli,'ROOT',root)
    head=git(root,'rev-parse','HEAD');staged=git(root,'diff','--cached','--name-only')
    for command in ('inventory','prepare'):
        assert cli.main([command])==2
        output=capsys.readouterr()
        assert 'BIN03A_GIT_COMMIT_PUSH_COMMAND:\n' in output.err
        emitted=output.err.split('BIN03A_GIT_COMMIT_PUSH_COMMAND:\n',1)[1].splitlines()[0]
        report_path=Path(output.out.split('BIN03A REPORT ',1)[1].splitlines()[0])
        report=json.loads(report_path.read_bytes())
        assert report['code']=='PREPARATION_SOURCE_DIRTY' and report['status']=='BLOCKED'
        assert report['commit_push_command']==emitted
        # The command is the last standalone line, emitted exactly once.
        assert output.err.endswith('\n\nBIN03A_GIT_COMMIT_PUSH_COMMAND:\n'+emitted+'\n')
        assert output.err.count(emitted)==1
        assert '"commit_push_command"' not in output.err
        assert '"dirty_paths"' not in output.err
        assert 'After successful push, rerun: '+report['retry_command'] in output.err
        assert report['retry_command']=='python -m tools.native_distribution '+command
        assert {row['path'] for row in report['dirty_paths']}==set(paths)
        literal_paths=[':(literal)'+r if '[' in r else r for r in paths]
        assert emitted.endswith(_render_git_commit_push_command([{'path':(':(literal)'+row['path'] if '[' in row['path'] else row['path'])} for row in report['dirty_paths']],commit_message='Update native binary build source'))
        assert "git commit --only -m 'Update native binary build source' --" in emitted
        assert 'if ($LASTEXITCODE -eq 0) { git push origin HEAD }' in emitted
        assert "README.md" not in emitted
        assert "Set-Location -LiteralPath" in emitted
        assert git(root,'rev-parse','HEAD')==head and git(root,'diff','--cached','--name-only')==staged
        assert not calls and not s.repo.exists()
    # Execute the exact Git subcommands the emitted PowerShell guidance specifies,
    # against an isolated local bare origin. No actual GitHub operation.
    remote=tmp_path/'source-origin.git';git(tmp_path,'init','--bare',str(remote));git(root,'remote','add','origin',str(remote))
    git(root,'add','--',*literal_paths)
    git(root,'commit','--only','-m','Update native binary build source','--',*literal_paths)
    git(root,'push','origin','HEAD')
    assert set(git(root,'show','--pretty=','--name-only','HEAD').splitlines())==set(paths)
    assert git(root,'diff','--cached','--name-only')=='README.md'
    assert git(remote,'rev-parse','refs/heads/main')==git(root,'rev-parse','HEAD')
    assert s.inventory()['status']=='INVENTORIED'


def test_dirty_rename_includes_both_paths(env):
    root,s,calls=env
    write(root/'tools/python3_to_bend2/old.py',b'old');commit(root)
    git(root,'mv','tools/python3_to_bend2/old.py','tools/python3_to_bend2/new.py')
    with pytest.raises(p.PreparationSourceDirty) as caught:s.inventory()
    payload=caught.value.payload()
    assert {r['path'] for r in payload['dirty_paths']}=={'tools/python3_to_bend2/old.py','tools/python3_to_bend2/new.py'}
    assert "'tools/python3_to_bend2/old.py'" in payload['commit_push_command'] and "'tools/python3_to_bend2/new.py'" in payload['commit_push_command']
    assert not calls


def test_missing_required_source_does_not_emit_destructive_command(env,monkeypatch,capsys):
    from tools import native_distribution as cli
    root,s,calls=env;manual(s);(root/'deploy/py2bend/Dockerfile').unlink()
    monkeypatch.setattr(cli,'ROOT',root)
    assert cli.main(['prepare'])==2
    output=capsys.readouterr()
    report=json.loads(Path(output.out.split('BIN03A REPORT ',1)[1].splitlines()[0]).read_bytes())
    assert report['commit_push_command']==''
    assert 'BIN03A_GIT_COMMIT_PUSH_COMMAND:\n' not in output.err
    assert not calls and not s.repo.exists()


def test_unmerged_source_requires_resolution_not_commit_command(env):
    root,s,calls=env
    target='main_computer/stable_hub.py'
    git(root,'checkout','-b','conflict-branch');write(root/target,b'branch version\n');commit(root)
    git(root,'checkout','main');write(root/target,b'main version\n');commit(root)
    proc=subprocess.run(['git','-C',str(root),'merge','conflict-branch'],capture_output=True)
    assert proc.returncode!=0
    with pytest.raises(p.PreparationSourceDirty) as caught:s.inventory()
    payload=caught.value.payload()
    assert payload['commit_push_command']==''
    assert payload['dirty_paths']==[{'status':'UU','path':target}]
    assert not calls


# Regression against the exact reported failure: unrelated work must not enter
# either the commit command or the build key (including already staged paths).
UNRELATED = (
    'contracts/mcel_promise_evidence.v1.json',
    'contracts/src/MotherNativeMintRules.sol',
    'contracts/test/MotherNativeMintRules.t.sol',
    'docker/gofer-atomic/atomic_auth.go',
    'main_computer/auth_windows_acl.py',
    'main_computer/bootstrap/software_rollback.py',
    'main_computer/revision_service/native_preparation.py',
    'main_computer/revision_service/official_binaries.py',
    'main_computer/web/applications/scripts/mcel-revision-control-ports.js',
    'main_computer/viewport_server.py',
    'tests/test_install_software_rollback.py',
    'tools/install_recovery_smoke.py',
)


def test_unrelated_projects_do_not_block_or_rebuild(env):
    root,s,calls=env;manual(s);original=s.prepare()
    for path in UNRELATED:write(root/path,b'# unrelated\n')
    git(root,'add','--',UNRELATED[0])
    state=s.inventory();assert all(row['state']=='CURRENT' for n,row in state['artifacts'].items() if n in p.NAMES)
    assert s.verify()['digest']==original['digest']
    assert s.prepare()['actions']=={'seh':'REUSED_CURRENT','stable-hub':'REUSED_CURRENT'}
    assert calls==['seh','stable-hub']
    commit(root)
    assert s.prepare()['actions']=={'seh':'REUSED_CURRENT','stable-hub':'REUSED_CURRENT'}
    assert calls==['seh','stable-hub']


def test_only_actual_native_inputs_in_command(env):
    root,s,calls=env
    for path in UNRELATED:write(root/path,b'# unrelated\n')
    relevant=('deploy/py2bend/Dockerfile','deploy/py2bend/smoke.sh','tools/python3_to_bend2/distribution_campaign.py','main_computer/seh/relay.py','main_computer/slh/proof_systematic.py','tests/test_stable_hub_fdb_atomic_accounting.py')
    for path in relevant:
        f=root/path;write(f,f.read_bytes()+b'\n# change\n')
    with pytest.raises(p.PreparationSourceDirty) as caught:s.inventory()
    report=caught.value.payload()
    assert {row['path'] for row in report['dirty_paths']}==set(relevant)
    assert not any(path in report['commit_push_command'] for path in UNRELATED)
    assert not calls


def test_new_transitive_import_is_enrolled(env):
    root,s,calls=env
    path='main_computer/new_native_dependency.py';write(root/path,b'VALUE=3\n')
    write(root/'main_computer/stable_hub.py',b'from main_computer.new_native_dependency import VALUE\n')
    with pytest.raises(p.PreparationSourceDirty) as caught:s.inventory()
    assert {row['path'] for row in caught.value.changes}=={path,'main_computer/stable_hub.py'}
    commit(root);old=p.source_snapshot(root)['input_sha256']
    write(root/path,b'VALUE=4\n');commit(root)
    assert p.source_snapshot(root)['input_sha256']!=old


def test_receipt_outside_scope_is_not_admitted(env,monkeypatch):
    root,s,calls=env;manual(s);path='contracts/src/MotherNativeMintRules.sol';write(root/path,b'not a build input\n');commit(root)
    original=p.launch
    def bad(root,native,run_id):
        original(root,native,run_id)
        receipt=root/'runtime/reports/native-distribution/campaigns'/run_id/'law/report.json'
        data=json.loads(receipt.read_bytes());data['input_sha256'][path]=sha((root/path).read_bytes());write(receipt,data)
    monkeypatch.setattr(p,'launch',bad)
    with pytest.raises(RevisionError,match='outside the committed native scope'):s.prepare()
    assert not (s.repo/'prepared.json').exists()


def legacy_fixture(root,native,*,missing=None,image=None):
    """Retain the actual historical layout and console-to-Docker binding.

    Synthetic complete pins exercise the positive path; real legacy reports
    may lack this coverage and must not be stamped current automatically.
    """
    run_id='1'*32 if native.name=='seh' else '2'*32
    emit(root,native,run_id)
    work=root/'runtime/reports/native-distribution/campaigns'/run_id
    target=root/'runtime/reports'/('law-'+native.name)/'run-legacy'
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.move(work/'law',target)
    report=target/'report.json';row=json.loads(report.read_bytes())
    _,graphs=p.source_snapshot(root,details=True)
    row['input_sha256']={rel:info['sha256'] for rel,info in graphs[native.name].items() if rel!=missing}
    if native.name=='seh':
        row['schema']='py2bend.law-seh.v1'
        for name,status in {'new_laws':'SCOPED_LAWS_PASS','current_seh':'SEH_CURRENT_SCOPED_LAWS_VERIFIED','adversarial':'LEAN_ADVERSARIAL_LAWS_SCOPED_OK','python_wire':'PASS','native':'B01_B02_SCOPED_NATIVE_PASS'}.items():
            path=target/name/'report.json'
            if name!='native':write(path,{'status':status})
            row['stages'][name]={'status':status,'expected':status,'report':'/workspace/'+path.relative_to(root).as_posix()}
    write(report,row)
    image=image or IMAGE['image_id']
    dr=root/'runtime/reports/py2bend_docker'/('run-legacy-'+native.name)
    write(dr/'report.json',{'module':native.law,'arguments':[],'image_id':image,'status':'COMMAND_PASS','production_promotion':False,
       'guest':{'module':native.law,'args':[],'image_id':image,'status':'COMMAND_EXITED','exit_code':0},
       'container_state':{'ExitCode':0,'OOMKilled':False}})
    write(dr/'console.log',('LAW_'+native.name.upper().replace('-','_')+' SUMMARY '+json.dumps({'report':'/workspace/'+report.relative_to(root).as_posix(),'status':native.good,'blockers':[]})+'\n').encode())
    return report


def test_complete_legacy_adoption_no_build(env):
    root,s,calls=env;manual(s)
    for n in p.REGISTRY:legacy_fixture(root,n)
    state=s.inventory();assert state['planned_campaigns']==[]
    assert all(x['state']=='ADOPTABLE' for n,x in state['artifacts'].items() if n in p.NAMES)
    assert not s.repo.exists() and not calls and not (s.reports/'cache').exists()
    q=s.prepare(no_build=True);assert q['actions']=={'seh':'ADOPTED_LEGACY','stable-hub':'ADOPTED_LEGACY'}
    assert q['work']['campaigns_executed']==0 and q['work']['binaries_copied']==2 and not calls
    assert s.verify()['digest']==q['digest']
    again=s.prepare(no_build=True);assert again['work']['campaigns_executed']==again['work']['binaries_copied']==0
    assert again['digest']==q['digest'] and not calls


def test_legacy_incomplete_pin_coverage_refused(env):
    root,s,calls=env;manual(s)
    legacy_fixture(root,p.REGISTRY[0],missing='tools/hub_control/common/deployment.py')
    row=s.inventory()['artifacts']['seh'];assert row['state']=='NEEDS_BUILD'
    assert row['legacy_candidates'][0]['code']=='PREPARATION_LEGACY_COVERAGE_INCOMPLETE'
    assert 'tools/hub_control/common/deployment.py' in row['legacy_candidates'][0]['reason']
    with pytest.raises(RevisionError,match='No-build preparation refused'):s.prepare(no_build=True)
    assert not calls and not s.repo.exists()


def test_legacy_wrong_image_refused(env):
    root,s,calls=env;manual(s);legacy_fixture(root,p.REGISTRY[0],image='sha256:'+'f'*64)
    row=s.inventory()['artifacts']['seh'];assert row['state']=='NEEDS_BUILD'
    assert row['legacy_candidates'][0]['code']=='PREPARATION_LEGACY_DOCKER_UNBOUND'
    assert not calls


def test_legacy_evidence_changed_after_adoption(env):
    root,s,calls=env;manual(s);paths=[legacy_fixture(root,n) for n in p.REGISTRY]
    s.prepare(no_build=True)
    binary=paths[0].parent/'native/actual_seh/program.bin';write(binary,elf('corrupt'))
    assert s.inventory()['artifacts']['seh']['state']=='NEEDS_BUILD'
    assert s.inventory()['artifacts']['stable-hub']['state']=='CURRENT'
    with pytest.raises(RevisionError):s.prepare(no_build=True)
    assert not calls


def test_legacy_changed_pin_refused(env):
    root,s,calls=env;manual(s);legacy_fixture(root,p.REGISTRY[0])
    path=root/'main_computer/seh/relay.py';write(path,b'changed\n');commit(root)
    row=s.inventory()['artifacts']['seh'];assert row['state']=='NEEDS_BUILD'
    assert row['legacy_candidates'][0]['code']=='PREPARATION_EVIDENCE_STALE'


def test_no_copy_repeat_and_missing_binary_repair(env,monkeypatch):
    root,s,calls=env;manual(s);q=s.prepare();folder=Path(q['directory'])
    original=shutil.copyfile;copies=[]
    def track(src,dst,*args,**kwargs):copies.append(Path(src).name);return original(src,dst,*args,**kwargs)
    monkeypatch.setattr(shutil,'copyfile',track)
    pointer=s.repo/'prepared.json';timestamp=pointer.stat().st_mtime_ns
    same=s.prepare(no_build=True);assert same['work']['binaries_copied']==0 and not copies
    assert pointer.stat().st_mtime_ns==timestamp
    (folder/'stable-hub-linux-x86_64').unlink();restored=s.prepare(no_build=True)
    assert restored['work']['copied']==['stable-hub-linux-x86_64'] and len(copies)==1
    assert calls==['seh','stable-hub'] and restored['digest']==q['digest']
    (folder/'seh-linux-x86_64').write_bytes(b'corrupt');copies.clear()
    restored=s.prepare(no_build=True);assert restored['work']['restored']==['seh-linux-x86_64'] and len(copies)==1
    assert s.verify()['digest']==q['digest']


def test_target_exclusive_deployment_input_does_not_rebuild_other_service(env):
    root,s,calls=env;manual(s)
    path='deploy/hub-exclusive.txt';write(root/path,b'one')
    f=root/'tools/hub_control/common/deployment.py'
    write(f,f.read_bytes().replace(b'(".dockerignore",)',b'(".dockerignore", "deploy/hub-exclusive.txt")'))
    commit(root);first=s.prepare();state=s.inventory();assert state['planned_campaigns']==[]
    write(root/path,b'two');commit(root)
    plan=s.inventory();assert plan['planned_campaigns']==['stable-hub']
    assert plan['artifacts']['seh']['state']=='CURRENT'
    q=s.prepare();assert q['actions']=={'seh':'REUSED_CURRENT','stable-hub':'BUILT'}
    assert calls==['seh','stable-hub','stable-hub'] and q['digest']!=first['digest']


def test_shared_proof_import_keeps_both_targets_invalidated(env):
    root,s,calls=env;manual(s)
    path='main_computer/native_shared_proof_import.py';write(root/path,b'VALUE=1\n')
    write(root/'main_computer/stable_hub.py',b'from main_computer.native_shared_proof_import import VALUE\n')
    commit(root);s.prepare();write(root/path,b'VALUE=2\n');commit(root)
    assert s.inventory()['planned_campaigns']==['seh','stable-hub']


def test_legacy_compact_seh_summary_cannot_point_at_other_receipt(env):
    root,s,calls=env;manual(s);report=legacy_fixture(root,p.REGISTRY[0]);row=json.loads(report.read_bytes())
    row['stages']['native']['report']='/workspace/runtime/reports/other/report.json';write(report,row)
    result=s.inventory()['artifacts']['seh'];assert result['state']=='NEEDS_BUILD'
    assert 'native' in result['legacy_candidates'][0]['reason'];assert not calls


def test_legacy_partial_seh_diagnostic_identifies_stage(env):
    root,s,calls=env;manual(s);report=legacy_fixture(root,p.REGISTRY[0]);row=json.loads(report.read_bytes())
    row['status']='LAW_SEH_NEW_LAWS_PASS';row['stages']={'new_laws':row['stages']['new_laws']};write(report,row)
    result=s.inventory()['artifacts']['seh'];reason=result['legacy_candidates'][0]['reason']
    assert 'LAW_SEH_NEW_LAWS_PASS' in reason and 'SCOPED_LAWS_PASS' in reason;assert not calls


def add_slh_nested_pin(root,report,path,value):
    law=json.loads(report.read_bytes());n=law['stages']['native'];v9=n['details'];fullpath=p.report_path(root,v9['full_build_report']);full=json.loads(fullpath.read_bytes())
    full['stages']['SOURCE_LAWS']={'status':'B03_SCOPED_SOURCE_LAWS_VERIFIED','stages':{'source_audit':{'status':'STATIC_CLOSURE_INVENTORIED','source_sha256':{path:value}},'source_integrity':{'status':'PASS'}}}
    write(fullpath,full)


def test_legacy_nested_slh_source_pins_recovered(env):
    root,s,calls=env;manual(s);path='tools/hub_control/common/deployment.py';report=legacy_fixture(root,p.REGISTRY[1],missing=path)
    add_slh_nested_pin(root,report,path,sha((root/path).read_bytes()))
    result=s.inventory()['artifacts']['stable-hub'];assert result['state']=='ADOPTABLE';assert not calls


def test_legacy_nested_stale_slh_pin_refused(env):
    root,s,calls=env;manual(s);path='tools/hub_control/common/deployment.py';report=legacy_fixture(root,p.REGISTRY[1],missing=path)
    add_slh_nested_pin(root,report,path,'0'*64)
    result=s.inventory()['artifacts']['stable-hub'];assert result['state']=='NEEDS_BUILD'
    assert result['legacy_candidates'][0]['code']=='PREPARATION_EVIDENCE_STALE';assert not calls


def test_inert_document_does_not_invalidate_but_reference_test_does(env):
    root,s,calls=env;manual(s);before=p.source_snapshot(root)
    write(root/'tools/python3_to_bend2/EXPORT.md',b'notes only\n');assert p.source_snapshot(root)==before
    commit(root);assert p.source_snapshot(root)['input_sha256']==before['input_sha256']
    path='tests/test_stable_hub_financial_privacy.py';write(root/path,b'changed acceptance test\n')
    with pytest.raises(p.PreparationSourceDirty) as err:s.inventory()
    assert {x['path'] for x in err.value.changes}=={path};assert not calls


def test_audit_retained_identical_source_without_admission_or_build(env,monkeypatch):
    from main_computer.revision_service import native_retained_audit as a
    root,s,calls=env;manual(s);report=legacy_fixture(root,p.REGISTRY[1],missing='tools/hub_control/common/deployment.py')
    emissions=[]
    def emit(root,name,folder):
        emissions.append(name);return write(folder/'program.bend',b'bend-source'),{'status':'SERVICE_ENTRY_EMITTED_NOT_CERTIFIED'}
    monkeypatch.setattr(a,'emit_current',emit)
    # The fixture lacks real component recipes; audit must not bless it.
    result=s.audit_retained();r=result['artifacts']['stable-hub'];assert result['status']=='RETAINED_AUDIT_COMPLETE'
    assert r['admission']=='NOT_ADMITTED';assert r['candidates'][0]['emission']['status']=='BYTE_IDENTICAL'
    assert r['candidates'][0]['components']['status']=='NOT_ESTABLISHED';assert emissions==['stable-hub']
    assert not calls and not s.repo.exists() and not (s.reports/'cache').exists()
    assert result['native_compilation_executed'] is False and result['proof_gates_executed'] is False


def test_emission_comparison_rejects_tampered_retained_program(tmp_path):
    from main_computer.revision_service.native_retained_audit import compare_emission
    old=write(tmp_path/'old.bend',b'old');current=write(tmp_path/'current.bend',b'new')
    assert compare_emission(current,old,sha(b'old'))['status']=='EMITTED_SOURCE_CHANGED'
    with pytest.raises(ValueError,match='historical SHA-256'):compare_emission(current,old,sha(b'new'))


def test_component_recipe_audit_checks_bytes_and_image(tmp_path,monkeypatch):
    from main_computer.revision_service import native_retained_audit as a
    from tools.python3_to_bend2 import b03v6_blocker_smoke as v6
    root=tmp_path;fullpath=root/'runtime/reports/example/report.json';folder=fullpath.parent/'full';source=write(root/'current.bend',b'program');d=folder/'part000'
    program=write(d/'program.bend',b'part');asset=write(d/'native_scalar_effects.c',b'runtime');c=write(d/'program.c',b'c');obj=write(d/'part.o',b'object');driver=write(folder/'driver.c',b'driver');driver_obj=write(folder/'driver.o',b'driver object');binary=write(folder/'linked.bin',elf('stable-hub'))
    part={'id':0,'source_sha256':sha(program.read_bytes()),'asset_sha256':{'native_scalar_effects.c':sha(asset.read_bytes())}}
    mf=write(folder/'manifest.json',{'parts':[part],'driver_sha256':sha(driver.read_bytes())})
    recipe={'part_id':0,'source_sha256':part['source_sha256'],'asset_sha256':part['asset_sha256'],'image_id':IMAGE['image_id'],'flags':['-std=c11','-O0','-fno-lto','-c'],'bend':'1'*64,'cc':'2'*64,'localizer':'3'*64}
    record={'status':'PASS','recipe':recipe,'c_sha256':sha(c.read_bytes()),'object':{'sha256':sha(obj.read_bytes())}}
    full={'stages':{'FULL_CLOSURE':{'manifest_sha256':sha(mf.read_bytes())},'FULL_BINARY':{'parts':{'0':record},'driver_object':{'sha256':sha(driver_obj.read_bytes())},'linked':{'sha256':sha(binary.read_bytes())}}}}
    observed=[];monkeypatch.setattr(v6,'verify_plan',lambda folder,code,manifest:observed.append(code))
    assert a.check_stable_hub_components(root,fullpath,full,source,IMAGE['image_id'])['parts_checked']==1
    assert observed==['program']
    write(obj,b'corrupt')
    with pytest.raises(ValueError,match='component bytes differ'):a.check_stable_hub_components(root,fullpath,full,source,IMAGE['image_id'])
    write(obj,b'object');recipe['image_id']='sha256:'+'f'*64
    with pytest.raises(ValueError,match='component recipe differs'):a.check_stable_hub_components(root,fullpath,full,source,IMAGE['image_id'])
