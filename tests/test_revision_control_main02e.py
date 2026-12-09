"""Real incumbent hook, candidate index, unchanged ordinary Git configuration."""
from pathlib import Path
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import incumbent_hook
from main_computer.viewport_routes_revision_service import dispatch, ROOT
from test_revision_control_main02a import checkout
from test_revision_control_main02b import unlock
from test_revision_control_main02c import local, payload, intent
from test_revision_service_revctrl02b1 import git
from test_revision_service_revctrl02b2 import start, wait

SOURCE = Path(__file__).resolve().parents[1] / '.githooks' / 'pre-commit'
SECRET = b'fixture-protected-literal-7z'


def install(root, mode='tracked'):
    directory = root / ('.git/hooks' if mode == 'default' else '.githooks')
    directory.mkdir(exist_ok=True)
    hook = directory / 'pre-commit'
    hook.write_bytes(SOURCE.read_bytes())
    hook.chmod(0o700)
    if mode == 'tracked':
        git(root, 'config', 'core.hooksPath', '.githooks')
    elif mode == 'absolute':
        git(root, 'config', 'core.hooksPath', str(directory))
    return hook


def plan(s,p,paths,source='worktree'):
    return dispatch(s,'POST',ROOT+'/intents','',{'kind':'preserve_selected_work','project_id':p['id'],'expected_version':p['version'],'paths':paths,'source':source,'message':'Incumbent hook witness'})[1]['plan']


def snapshot(root):
    return (git(root,'rev-parse','HEAD'), (root/'.git/index').read_bytes(), (root/'.git/config').read_bytes())


@pytest.mark.parametrize('mode',['tracked','default','absolute','unconfigured'])
def test_actual_hook_pass_and_selected_index_only(checkout,mode):
    s,root,p=checkout;p=unlock(s,p);hook=install(root,mode)
    (root/'local.secrets').write_bytes(SECRET+b'\n')
    (root/'old.txt').write_bytes(SECRET);git(root,'add','old.txt')
    (root/'both.txt').write_bytes(b'clean selected bytes\n')
    before=snapshot(root);script=hook.read_bytes()
    pl=plan(s,p,['both.txt']);assert pl['evidence']['pre_commit_hook']['sha256']==incumbent_hook.INCUMBENT_SHA256
    op,_=start(s,pl);result=wait(s,op,timeout=150);assert result['state']=='succeeded',result
    assert result['receipt']['pre_commit_hook']['state']=='passed'
    assert result['receipt']['pre_commit_hook']['secret_source_present']
    assert git(root,'show','HEAD:both.txt')==b'clean selected bytes\n'
    assert git(root,'show',':old.txt')==SECRET
    assert git(root,'show','HEAD:old.txt')==b'original\n'
    assert (root/'.git/config').read_bytes()==before[2] and hook.read_bytes()==script


@pytest.mark.parametrize('source,path',[('worktree','both.txt'),('index','both.txt'),('worktree','café file.txt')])
def test_hook_blocks_exact_candidate_preserves_original(checkout,source,path):
    s,root,p=checkout;p=unlock(s,p);install(root)
    (root/'local.secrets').write_bytes(SECRET+b'\n')
    (root/path).write_bytes(b'prefix '+SECRET+b' suffix\n')
    if source=='index':
        git(root,'add','--',path);(root/path).write_bytes(b'clean later edit')
    before=snapshot(root);work=(root/path).read_bytes()
    pl=plan(s,p,[path],source);op,_=start(s,pl);result=wait(s,op,timeout=150)
    assert result['state']=='failed' and result['code']=='PRE_COMMIT_REFUSED',result
    assert snapshot(root)==before and (root/path).read_bytes()==work
    assert not (root/'.git/index.lock').exists()
    assert SECRET.decode() not in str(result) and SECRET.decode() not in str(pl)


def test_changed_hook_and_unknown_hooks_refused(checkout):
    s,root,p=checkout;p=unlock(s,p);hook=install(root)
    (root/'both.txt').write_bytes(b'new content\n');before=snapshot(root)
    pl=plan(s,p,['both.txt']);hook.write_bytes(b'#!/bin/sh\nexit 0\n')
    op,_=start(s,pl);result=wait(s,op);assert result['state']=='failed' and result['code']=='HOOK_POLICY_UNSUPPORTED'
    assert snapshot(root)==before
    hook.write_bytes(SOURCE.read_bytes());(hook.parent/'commit-msg').write_text('exit 0\n')
    with pytest.raises(RevisionError) as exc:plan(s,p,['both.txt'])
    assert exc.value.code=='HOOK_POLICY_UNSUPPORTED'


def test_missing_secrets_file_is_reported_not_scan_claim(checkout):
    s,root,p=checkout;p=unlock(s,p);install(root)
    (root/'both.txt').write_bytes(b'new content\n');pl=plan(s,p,['both.txt']);op,_=start(s,pl);result=wait(s,op,timeout=150)
    assert result['state']=='succeeded',result
    assert result['receipt']['pre_commit_hook']['state']=='passed' and not result['receipt']['pre_commit_hook']['secret_source_present']


def test_publication_after_hook_preserves_normal_push(local):
    s,root,p,remote,state=local;p=unlock(s,p);install(root)
    (root/'local.secrets').write_bytes(SECRET+b'\n');(root/'both.txt').write_bytes(b'approved change\n')
    pl=plan(s,p,['both.txt']);op,_=start(s,pl);result=wait(s,op,timeout=150);assert result['state']=='succeeded',result
    new=git(root,'rev-parse','HEAD');before=snapshot(root)
    pp=intent(s,p,payload(s,p));op,_=start(s,pp);result=wait(s,op,timeout=150)
    assert result['state']=='succeeded',result
    assert result['receipt']['verified'] and git(remote,'rev-parse','HEAD')==new
    assert snapshot(root)==before


def test_staged_clean_candidate_is_not_rejected_for_later_worktree_edit(checkout):
    s,root,p=checkout;p=unlock(s,p);install(root)
    (root/'local.secrets').write_bytes(SECRET+b'\n')
    (root/'both.txt').write_bytes(b'clean stage\n');git(root,'add','both.txt')
    (root/'both.txt').write_bytes(SECRET)
    pl=plan(s,p,['both.txt'],'index');op,_=start(s,pl);result=wait(s,op,timeout=150)
    assert result['state']=='succeeded',result
    assert result['receipt']['pre_commit_hook']['state']=='passed'
    assert git(root,'show','HEAD:both.txt')==b'clean stage\n'
    assert (root/'both.txt').read_bytes()==SECRET


def test_unborn_commit_cannot_bypass_incumbent_hook(checkout):
    s,root,p=checkout;p=unlock(s,p);install(root)
    git(root,'symbolic-ref','HEAD','refs/heads/unborn')
    git(root,'read-tree','--empty')
    (root/'local.secrets').write_bytes(SECRET+b'\n')
    (root/'both.txt').write_bytes(SECRET)
    before=(root/'.git/index').read_bytes()
    pl=plan(s,p,['both.txt']);op,_=start(s,pl);result=wait(s,op,timeout=150)
    assert result['state']=='failed' and result['code']=='PRE_COMMIT_REFUSED',result
    assert s.git.state(root)['head_state']=='unborn' and (root/'.git/index').read_bytes()==before


def test_precise_commit_uses_same_hook(checkout):
    from urllib.parse import urlencode
    s,root,p=checkout;p=unlock(s,p);install(root)
    (root/'local.secrets').write_bytes(SECRET+b'\n')
    (root/'both.txt').write_bytes(SECRET+b'\n')
    path=ROOT+'/repositories/'+p['id']+'/precise-diff'
    d=dispatch(s,'GET',path,urlencode({'path':'both.txt'}))[1]
    body={'kind':'preserve_precise_work','project_id':p['id'],'expected_version':p['version'],
          'path':'both.txt','before_sha256':d['before_sha256'],'after_sha256':d['after_sha256'],
          'choices':[{'edit':0}],'message':'Precise hook witness'}
    before=snapshot(root)
    pl=dispatch(s,'POST',ROOT+'/intents','',body)[1]['plan'];op,_=start(s,pl);result=wait(s,op,timeout=150)
    assert result['state']=='failed' and result['code']=='PRE_COMMIT_REFUSED',result
    assert snapshot(root)==before
