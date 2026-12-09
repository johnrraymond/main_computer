"""Retire independent history scanning; retain exact publication governance."""
from pathlib import Path
import importlib.util
import json
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service.remote_ops import RemoteOperations
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_service.remote_ops import digest,canonical
from main_computer.viewport_routes_revision_service import ROOT,dispatch
from test_revision_control_main02a import checkout
from test_revision_control_main02b import bare,change,intent,unlock,payload
from test_revision_control_main02c import local,payload as gitea_payload
from test_revision_service_revctrl02b1 import git
from test_revision_service_revctrl02b2 import start,wait


def test_scanner_source_removed():
    root=Path(__file__).resolve().parents[1]
    assert not (root/'main_computer/revision_publication_scan.py').exists()
    assert not (root/'main_computer/revision_office_security.py').exists()
    assert 'def scan(' not in (root/'main_computer/revision_remote.py').read_text()
    assert 'detect_secrets' in (root/'main_computer/git_tools.py').read_text()
    assert (root/'.githooks/pre-commit').is_file()


def test_prior_plan_refused_and_policy_retired(bare):
    s,root,p,remote=bare;p=unlock(s,p);change(root,'ordinary publication\n')
    plan=intent(s,p,payload(s,p));e=plan['evidence']
    assert e['publication_contract']=='incumbent-security-v1' and 'security' not in e
    assert e['content_inspection']=='not_performed_by_revision_control'
    path=ROOT+'/repositories/'+p['id']+'/publication-policy'
    pol=dispatch(s,'GET',path,'',None)[1]['policy'];assert pol=={'version':1,'state':'retired','authority':'incumbent_git_security'}
    with pytest.raises(RevisionError) as ex:
        dispatch(s,'POST',path,'',{'expected_version':p['version'],'expected_policy_version':1,'blocked_names':['file.txt'],'deny_patterns':{}})
    assert ex.value.code=='PUBLICATION_POLICY_RETIRED'
    # Emulate a persisted plan approved under the old scanning contract.
    old=dict(plan);old.pop('digest');old['evidence']={k:v for k,v in e.items() if k not in ('publication_contract','content_inspection')};old['evidence']['security']={'status':'passed'}
    old['evidence']['policy_digest']=digest({'version':0,'blocked_names':[],'deny_patterns':{}})
    d=digest(old);a=SelectedRevisions(s)
    with a.db(write=True) as db:db.execute('UPDATE revision_plans SET digest=?,payload=? WHERE id=?',(d,canonical(old),old['id']))
    prior=git(remote,'rev-parse','HEAD');op,_=start(s,{**old,'digest':d});result=wait(s,op)
    assert result['state']=='failed' and result['code']=='STALE_PLAN',result
    assert git(remote,'rev-parse','HEAD')==prior
    # New exact plan still publishes normally.
    plan=intent(s,p,payload(s,p));op,_=start(s,plan);result=wait(s,op)
    assert result['state']=='succeeded' and result['receipt']['verified'],result
    assert result['receipt']['content_inspection']=='not_performed_by_revision_control'
    assert git(remote,'rev-parse','HEAD').strip().decode()==plan['evidence']['new_oid']


def test_large_outgoing_history_no_scanner(local):
    s,root,p,remote,_=local;p=unlock(s,p)
    # Git fast-import builds a realistic history without per-commit process starts.
    import subprocess
    old=git(root,'rev-parse','HEAD').strip().decode()
    data=bytearray()
    for i in range(180):
        data.extend(f'commit refs/heads/main\ncommitter Fixture <fixture@example.invalid> 1700000000 +0000\ndata 4\nnext\n'.encode())
        if i==0:data.extend(f'from {old}\n'.encode())
        data.extend(f'M 100644 inline counter.txt\ndata {len(str(i))}\n{i}\n\n'.encode())
    data.extend(b'done\n')
    subprocess.run(['git','-C',str(root),'fast-import','--quiet'],input=data,check=True,capture_output=True)
    git(root,'reset','--hard','HEAD')
    plan=intent(s,p,gitea_payload(s,p));e=plan['evidence'];assert len(e['outgoing_commits'])==180 and 'security' not in e
    assert not (s.state_root/'publication-object-evidence.sqlite3').exists()
    assert not (s.state_root/'publication-scan-progress').exists()
    op,_=start(s,plan);result=wait(s,op);assert result['state']=='succeeded' and result['receipt']['verified'],result
    assert git(remote,'rev-parse','HEAD').strip().decode()==e['new_oid']
